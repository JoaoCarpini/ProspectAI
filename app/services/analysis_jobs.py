import logging
import time
from datetime import datetime, timedelta

from sqlalchemy import update

from app.core.config import settings
from app.db.database import SessionLocal
from app.models.ai_request import AIRequest
from app.models.analysis import Analysis, AnalysisJob, AnalysisSearchSuggestion, Opportunity
from app.models.search import Search, SearchCompany
from app.services.ai import AIError
from app.services.analysis import analyze_company
from app.models.consumption import Consumption
from app.services.consumption import get_current_consumption, refund_analysis_credit

logger = logging.getLogger(__name__)

GENERIC_ERROR = "Não foi possível concluir a análise. Nenhum crédito foi descontado."


def format_job_error(code: str, message: str) -> str:
    """O código vai junto da mensagem em analysis_jobs.error_message
    ("[rate_limited] ..."), sem precisar de coluna nova no banco."""
    return f"[{code}] {message}"


def parse_job_error(error_message: str | None) -> tuple[str | None, str | None]:
    if not error_message:
        return None, None
    if error_message.startswith("[") and "] " in error_message:
        code, message = error_message[1:].split("] ", 1)
        return code, message
    return None, error_message


def fail_job(db, job: AnalysisJob, code: str, message: str) -> bool:
    """processing -> failed e devolução do crédito, na mesma transação.

    O UPDATE só acontece se o job ainda estiver em "processing", então o
    crédito nunca é devolvido duas vezes (ex.: o job falha e a varredura de
    jobs presos passa por ele ao mesmo tempo)."""
    changed = db.execute(
        update(AnalysisJob)
        .where(AnalysisJob.id == job.id, AnalysisJob.status == "processing")
        .values(status="failed", error_message=format_job_error(code, message)[:500],
                updated_at=datetime.utcnow())
        .execution_options(synchronize_session=False)
    ).rowcount
    if changed:
        refund_analysis_credit(db, job.user_id, job.analysis_type, job.created_at)
    db.commit()
    return bool(changed)


def sweep_stale_jobs(db, user_id: int) -> int:
    """Jobs presos em "processing" (ex.: o container reiniciou no meio)
    viram falha e devolvem o crédito. Roda a cada novo pedido do usuário."""
    limit = datetime.utcnow() - timedelta(minutes=settings.ANALYSIS_JOB_STALE_MINUTES)
    stale = db.query(AnalysisJob).filter(
        AnalysisJob.user_id == user_id,
        AnalysisJob.status == "processing",
        AnalysisJob.created_at < limit,
    ).all()
    count = 0
    for job in stale:
        if fail_job(db, job, "timeout", "A análise ficou parada e foi cancelada. Nenhum crédito foi descontado."):
            count += 1
    return count


async def process_analysis_job(
    job_id: int,
    company_id: int,
    company_data: dict,
    analysis_type: str,
    user_profile: str,
    user_id: int,
):
    # O crédito já foi reservado no pedido (reserve_analysis_credit). Aqui só
    # há dois finais: completed (crédito fica gasto) ou failed (crédito volta).
    db = SessionLocal()
    try:
        job = db.query(AnalysisJob).filter(AnalysisJob.id == job_id).first()
        if not job:
            return
        try:
            start_time = time.time()
            result = await analyze_company(company_data, analysis_type=analysis_type, user_profile=user_profile)
            execution_time = int((time.time() - start_time) * 1000)

            last_search = db.query(SearchCompany).join(
                Search, Search.id == SearchCompany.search_id
            ).filter(
                SearchCompany.company_id == company_id,
                Search.user_id == user_id
            ).order_by(Search.search_data.desc()).first()

            if not last_search:
                raise ValueError(f"Nenhuma busca encontrada para company_id={company_id} e user_id={user_id}")

            analysis = Analysis(
                company_id=company_id,
                search_id=last_search.search_id,
                digital_score=result["digital_score"],
                technology_score=result["technology_score"],
                branding_score=result["branding_score"],
                opportunity_score=result["opportunity_score"],
                buyer_score=result["buyer_score"],
                priority_score=result["priority_score"],
                resume=result["resume"],
                ai_provider=result["ai_provider"],
                ai_model=result["ai_model"],
                analysis_type=analysis_type,
                user_profile=user_profile,
            )
            db.add(analysis)
            db.flush()

            for opp in result.get("opportunities", []):
                db.add(Opportunity(
                    analysis_id=analysis.id,
                    title=opp["title"],
                    description=opp["description"],
                    priority=opp["priority"],
                ))

            if result.get("search_suggestions_html"):
                db.add(AnalysisSearchSuggestion(
                    analysis_id=analysis.id,
                    rendered_html=result["search_suggestions_html"],
                ))

            db.add(AIRequest(
                analysis_id=analysis.id,
                provider=result["ai_provider"],
                model=result["ai_model"],
                input_tokens=result["input_tokens"],
                output_tokens=result["output_tokens"],
                requests_status="success",
                execution_time_ms=execution_time,
            ))

            completed = db.execute(
                update(AnalysisJob)
                .where(AnalysisJob.id == job_id, AnalysisJob.status == "processing")
                .values(status="completed", analysis_id=analysis.id, updated_at=datetime.utcnow())
                .execution_options(synchronize_session=False)
            ).rowcount
            if not completed:
                # A varredura deu o job como preso e devolveu o crédito, mas a
                # análise acabou chegando: entrega e cobra de novo.
                consumption = get_current_consumption(db, user_id, job.created_at.date())
                column = Consumption.deep_analyses_used if analysis_type == "deep" else Consumption.quick_analyses_used
                db.execute(update(Consumption).where(Consumption.id == consumption.id)
                           .values({column.key: column + 1}).execution_options(synchronize_session=False))
                db.execute(update(AnalysisJob).where(AnalysisJob.id == job_id)
                           .values(status="completed", analysis_id=analysis.id, error_message=None)
                           .execution_options(synchronize_session=False))
            # Tudo numa transação: análise, oportunidades, sugestões, custo e status.
            db.commit()
        except AIError as e:
            db.rollback()
            logger.warning("Job %s falhou na IA: %s (%s)", job_id, e.code, e.detail)
            fail_job(db, job, e.code, e.user_message)
        except Exception:
            db.rollback()
            # O erro cru vai pro log, nunca pra tela do cliente.
            logger.exception("Job %s falhou", job_id)
            fail_job(db, job, "internal_error", GENERIC_ERROR)
    finally:
        db.close()
