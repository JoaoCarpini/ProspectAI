from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.db.database import get_db
from app.models.search import Search, SearchCompany
from app.models.company import Company
from app.models.analysis import Analysis
from app.models.user import User
from app.services.search_pipeline import fetch_and_validate_companies
from app.core.security import decode_access_token
from fastapi.security import OAuth2PasswordBearer
from pydantic import BaseModel

router = APIRouter()
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


class SearchRequest(BaseModel):
    segment: str
    city: str
    state: str
    amount: int = 10


def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
    payload = decode_access_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Token inválido")
    user = db.query(User).filter(User.id == int(payload.get("sub"))).first()
    if not user:
        raise HTTPException(status_code=401, detail="Usuário não encontrado")
    return user


@router.get("/")
def list_searches(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    searches = db.query(Search).filter(
        Search.user_id == current_user.id
    ).order_by(Search.search_data.desc()).all()

    result = []
    for search in searches:
        total_companies = db.query(SearchCompany).filter(
            SearchCompany.search_id == search.id
        ).count()
        result.append({
            "id": search.id,
            "segmento": search.segment,
            "cidade": search.city,
            "estado": search.state,
            "quantidade": search.amount,
            "data": search.search_data,
            "total_empresas": total_companies,
        })

    return result


@router.get("/{search_id}/companies")
def list_search_companies(
    search_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    search = db.query(Search).filter(
        Search.id == search_id,
        Search.user_id == current_user.id
    ).first()
    if not search:
        raise HTTPException(status_code=404, detail="Pesquisa não encontrada")

    search_companies = db.query(SearchCompany).filter(
        SearchCompany.search_id == search_id
    ).all()

    result = []
    for sc in search_companies:
        company = sc.company
        analysis = db.query(Analysis).filter(
            Analysis.company_id == company.id
        ).order_by(Analysis.analyzed_at.desc()).first()

        result.append({
            "id": company.id,
            "name": company.name,
            "website": company.website,
            "phone": company.phone,
            "instagram": company.instagram,
            "city": company.city,
            "state": company.state,
            "analyzed": analysis is not None,
            "scores": {
                "digital": analysis.digital_score,
                "technology": analysis.technology_score,
                "branding": analysis.branding_score,
                "opportunity": analysis.opportunity_score,
                "buyer": analysis.buyer_score,
                "priority": analysis.priority_score,
            } if analysis else None,
        })

    return result


@router.post("/")
async def create_search(
    request: SearchRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    results = await fetch_and_validate_companies(request.segment, request.city, request.state, request.amount)

    search = Search(
        user_id=current_user.id,
        segment=request.segment,
        city=request.city,
        state=request.state,
        amount=request.amount
    )
    db.add(search)
    db.commit()
    db.refresh(search)

    saved_companies = []
    for company_data in results:
        existing = db.query(Company).filter(
            Company.google_place_id == company_data["google_place_id"]
        ).first()

        if not existing:
            company = Company(**company_data)
            db.add(company)
            db.commit()
            db.refresh(company)
            already_seen = False
        else:
            company = existing
            previously_found = db.query(SearchCompany).join(
                Search, Search.id == SearchCompany.search_id
            ).filter(
                SearchCompany.company_id == company.id,
                Search.user_id == current_user.id
            ).first()
            already_seen = previously_found is not None

        search_company = SearchCompany(search_id=search.id, company_id=company.id)
        db.add(search_company)
        db.commit()

        saved_companies.append({
            "id": company.id,
            "name": company.name,
            "website": company.website,
            "phone": company.phone,
            "instagram": company.instagram,
            "city": company.city,
            "state": company.state,
            "already_seen": already_seen,
        })

    return {
        "search_id": search.id,
        "segment": search.segment,
        "city": search.city,
        "total_found": len(saved_companies),
        "companies": saved_companies
    }