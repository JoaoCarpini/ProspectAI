from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.db.database import get_db
from app.models.analysis import Analysis, Opportunity
from app.models.company import Company
from app.models.user import User
from app.models.ai_request import AIRequest
from app.services.analysis import analyze_company
from app.api.routes.searches import get_current_user
from app.services.consumption import check_analysis_limit, increment_consumption
import time

router = APIRouter()


@router.post("/{company_id}")
async def create_analysis(
    company_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    if not check_analysis_limit(db, current_user):
        raise HTTPException(status_code=429, detail="Limite de análises do plano atingido para este mês")

    company = db.query(Company).filter(Company.id == company_id).first()
    if not company:
        raise HTTPException(status_code=404, detail="Empresa não encontrada")

    company_data = {
        "name": company.name,
        "segment": company.segment,
        "city": company.city,
        "state": company.state,
        "website": company.website,
        "phone": company.phone,
        "instagram": company.instagram,
    }

    start_time = time.time()
    result = await analyze_company(company_data)
    execution_time = int((time.time() - start_time) * 1000)

    analysis = Analysis(
        company_id=company.id,
        search_id=db.query(Analysis).filter(Analysis.company_id == company.id).count() + 1,
        digital_score=result["digital_score"],
        technology_score=result["technology_score"],
        branding_score=result["branding_score"],
        opportunity_score=result["opportunity_score"],
        buyer_score=result["buyer_score"],
        priority_score=result["priority_score"],
        resume=result["resume"],
        ai_provider=result["ai_provider"],
        ai_model=result["ai_model"],
    )
    db.add(analysis)
    db.commit()
    db.refresh(analysis)

    for opp in result.get("opportunities", []):
        opportunity = Opportunity(
            analysis_id=analysis.id,
            title=opp["title"],
            description=opp["description"],
            priority=opp["priority"],
        )
        db.add(opportunity)

    ai_request = AIRequest(
        analysis_id=analysis.id,
        provider=result["ai_provider"],
        model=result["ai_model"],
        input_tokens=result["input_tokens"],
        output_tokens=result["output_tokens"],
        requests_status="success",
        execution_time_ms=execution_time,
    )
    db.add(ai_request)
    db.commit()

    increment_consumption(db, current_user.id)

    return {
        "analysis_id": analysis.id,
        "company": company.name,
        "scores": {
            "digital": analysis.digital_score,
            "technology": analysis.technology_score,
            "branding": analysis.branding_score,
            "opportunity": analysis.opportunity_score,
            "buyer": analysis.buyer_score,
            "priority": analysis.priority_score,
        },
        "resume": analysis.resume,
        "opportunities": result.get("opportunities", [])
    }