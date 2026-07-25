from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.db.database import get_db
from app.models.user import User
from app.models.company import Company
from app.models.user_company import UserCompany
from app.models.note import Note
from app.models.consumption import Consumption
from app.api.routes.searches import get_current_user
from app.models.user import Plan
from pydantic import BaseModel
from datetime import date

router = APIRouter()


class NoteCreate(BaseModel):
    content: str


class StatusUpdate(BaseModel):
    status: str


@router.post("/companies/{company_id}/favorite")
def toggle_favorite(
    company_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    company = db.query(Company).filter(Company.id == company_id).first()
    if not company:
        raise HTTPException(status_code=404, detail="Empresa não encontrada")

    user_company = db.query(UserCompany).filter(
        UserCompany.user_id == current_user.id,
        UserCompany.company_id == company_id
    ).first()

    if not user_company:
        user_company = UserCompany(
            user_id=current_user.id,
            company_id=company_id,
            favorited=True
        )
        db.add(user_company)
    else:
        user_company.favorited = not user_company.favorited

    db.commit()
    return {"favorited": user_company.favorited}


@router.post("/companies/{company_id}/notes")
def create_note(
    company_id: int,
    note_data: NoteCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    company = db.query(Company).filter(Company.id == company_id).first()
    if not company:
        raise HTTPException(status_code=404, detail="Empresa não encontrada")

    note = Note(
        user_id=current_user.id,
        company_id=company_id,
        content=note_data.content
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    return {"id": note.id, "content": note.content, "created_at": note.created_at}


@router.get("/companies/{company_id}/notes")
def get_notes(
    company_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    notes = db.query(Note).filter(
        Note.user_id == current_user.id,
        Note.company_id == company_id
    ).all()
    return [{"id": n.id, "content": n.content, "created_at": n.created_at} for n in notes]


@router.patch("/companies/{company_id}/status")
def update_status(
    company_id: int,
    status_data: StatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    valid_statuses = ["nova", "analisada", "contatada", "favorita", "descartada"]
    if status_data.status not in valid_statuses:
        raise HTTPException(status_code=400, detail=f"Status inválido. Use: {valid_statuses}")

    user_company = db.query(UserCompany).filter(
        UserCompany.user_id == current_user.id,
        UserCompany.company_id == company_id
    ).first()

    if not user_company:
        user_company = UserCompany(
            user_id=current_user.id,
            company_id=company_id,
            status=status_data.status
        )
        db.add(user_company)
    else:
        user_company.status = status_data.status

    db.commit()
    return {"status": user_company.status}


@router.get("/me")
def get_profile(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    plan = db.query(Plan).filter(Plan.id == current_user.plan_id).first()
    today = date.today()
    month_reference = today.replace(day=1)
    consumption = db.query(Consumption).filter(
        Consumption.user_id == current_user.id,
        Consumption.month_reference == month_reference
    ).first()

    analyses_used = consumption.utility_analyses if consumption else 0

    return {
        "id": current_user.id,
        "name": current_user.name,
        "email": current_user.email,
        "plan": plan.name if plan else None,
        "analyses_limit": plan.monthly_analysis_limit if plan else 0,
        "analyses_used": analyses_used,
        "analyses_remaining": (plan.monthly_analysis_limit - analyses_used) if plan else 0
    }