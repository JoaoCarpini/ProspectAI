from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session, aliased
from app.db.database import get_db
from app.models.analysis import Analysis, AnalysisJob
from app.models.company import Company
from app.models.search import Search, SearchCompany
from app.models.user import User
from app.api.routes.searches import get_current_user
from app.services.analysis_jobs import process_analysis_job
from app.services.consumption import check_quick_limit, check_deep_limit
from typing import Literal
from pydantic import BaseModel

router = APIRouter()


class AnalysisRequest(BaseModel):
    analysis_type: Literal["quick", "deep"] = "quick"
    user_profile: Literal[
        "trafego_pago",
        "developer",
        "design",
        "marketing_conteudo",
        "seo",
        "automacao",
        "consultoria",
        "agencia_full",
    ] = "agencia_full"
    force: bool = False


@router.get("/ranking")
def get_ranking(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    company_ids = db.query(SearchCompany.company_id).join(
        Search, Search.id == SearchCompany.search_id
    ).filter(
        Search.user_id == current_user.id
    ).distinct()

    latest_per_company = db.query(
        Analysis,
        func.row_number().over(
            partition_by=Analysis.company_id,
            order_by=Analysis.analyzed_at.desc()
        ).label("rn")
    ).filter(
        Analysis.company_id.in_(company_ids)
    ).subquery()

    LatestAnalysis = aliased(Analysis, latest_per_company)

    analyses = db.query(LatestAnalysis).filter(
        latest_per_company.c.rn == 1
    ).order_by(LatestAnalysis.priority_score.desc()).all()

    result = []
    for analysis in analyses:
        company = analysis.company
        result.append({
            "company_id": company.id,
            "company_name": company.name,
            "scores": {
                "digital": analysis.digital_score,
                "technology": analysis.technology_score,
                "branding": analysis.branding_score,
                "opportunity": analysis.opportunity_score,
                "buyer": analysis.buyer_score,
                "priority": analysis.priority_score,
            },
            "resume": analysis.resume,
            "analysis_type": analysis.analysis_type,
            "analyzed_at": analysis.analyzed_at,
        })

    return result


@router.post("/{company_id}")
def create_analysis(
    company_id: int,
    request: AnalysisRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    existing_completed = db.query(AnalysisJob).filter(
        AnalysisJob.company_id == company_id,
        AnalysisJob.user_id == current_user.id,
        AnalysisJob.analysis_type == request.analysis_type,
        AnalysisJob.status == "completed"
    ).first()

    if existing_completed and not request.force:
        raise HTTPException(status_code=409, detail="Empresa já analisada — consulte o resultado existente")

    if request.analysis_type == "quick":
        if not check_quick_limit(db, current_user):
            raise HTTPException(status_code=429, detail="Limite de análises rápidas atingido")
    else:
        if not check_deep_limit(db, current_user):
            raise HTTPException(status_code=429, detail="Limite de análises profundas atingido")

    company = db.query(Company).filter(Company.id == company_id).first()
    if not company:
        raise HTTPException(status_code=404, detail="Empresa não encontrada")

    found_by_user = db.query(SearchCompany).join(
        Search, Search.id == SearchCompany.search_id
    ).filter(
        SearchCompany.company_id == company_id,
        Search.user_id == current_user.id
    ).first()

    if not found_by_user:
        raise HTTPException(status_code=404, detail="Empresa não encontrada nas suas buscas")

    company_data = {
        "name": company.name,
        "segment": company.segment,
        "city": company.city,
        "state": company.state,
        "website": company.website,
        "phone": company.phone,
        "instagram": company.instagram,
    }

    job = AnalysisJob(
        company_id=company.id,
        user_id=current_user.id,
        analysis_type=request.analysis_type,
        user_profile=request.user_profile,
        status="processing",
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    background_tasks.add_task(
        process_analysis_job,
        job.id,
        company.id,
        company_data,
        request.analysis_type,
        request.user_profile,
        current_user.id,
    )

    return {"job_id": job.id, "status": "processing"}


@router.get("/jobs/{job_id}")
def get_analysis_job(
    job_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    job = db.query(AnalysisJob).filter(
        AnalysisJob.id == job_id,
        AnalysisJob.user_id == current_user.id
    ).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job não encontrado")

    if job.status == "processing":
        return {"job_id": job.id, "status": "processing"}

    if job.status == "failed":
        return {"job_id": job.id, "status": "failed", "error": job.error_message}

    analysis = job.analysis
    return {
        "job_id": job.id,
        "status": "completed",
        "analysis_id": analysis.id,
        "company": analysis.company.name,
        "analysis_type": analysis.analysis_type,
        "scores": {
            "digital": analysis.digital_score,
            "technology": analysis.technology_score,
            "branding": analysis.branding_score,
            "opportunity": analysis.opportunity_score,
            "buyer": analysis.buyer_score,
            "priority": analysis.priority_score,
        },
        "resume": analysis.resume,
        "opportunities": [
            {"title": o.title, "description": o.description, "priority": o.priority}
            for o in analysis.opportunities
        ],
    }