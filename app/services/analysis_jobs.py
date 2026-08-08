import time
from app.db.database import SessionLocal
from app.models.analysis import Analysis, Opportunity, AnalysisJob
from app.models.ai_request import AIRequest
from app.models.search import Search, SearchCompany
from app.services.analysis import analyze_company
from app.services.consumption import increment_quick_consumption, increment_deep_consumption


async def process_analysis_job(
    job_id: int,
    company_id: int,
    company_data: dict,
    analysis_type: str,
    user_profile: str,
    user_id: int,
):
    db = SessionLocal()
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
        db.commit()
        db.refresh(analysis)

        for opp in result.get("opportunities", []):
            db.add(Opportunity(
                analysis_id=analysis.id,
                title=opp["title"],
                description=opp["description"],
                priority=opp["priority"],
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
        db.commit()

        if analysis_type == "quick":
            increment_quick_consumption(db, user_id)
        else:
            increment_deep_consumption(db, user_id)

        job = db.query(AnalysisJob).filter(AnalysisJob.id == job_id).first()
        job.status = "completed"
        job.analysis_id = analysis.id
        db.commit()
    except Exception as e:
        db.rollback()
        job = db.query(AnalysisJob).filter(AnalysisJob.id == job_id).first()
        if job:
            job.status = "failed"
            job.error_message = str(e)[:500]
            db.commit()
    finally:
        db.close()
