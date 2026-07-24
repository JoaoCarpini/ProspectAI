from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.db.database import get_db
from app.models.search import Search, SearchCompany
from app.models.company import Company
from app.models.user import User
from app.services.foursquare import search_companies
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


@router.post("/")
async def create_search(
    request: SearchRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    results = await search_companies(request.segment, request.city, request.state, request.amount)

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
        else:
            company = existing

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
        })

    return {
        "search_id": search.id,
        "segment": search.segment,
        "city": search.city,
        "total_found": len(saved_companies),
        "companies": saved_companies
    }