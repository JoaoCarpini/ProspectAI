from sqlalchemy.orm import Session
from app.models.consumption import Consumption
from app.models.user import User, Plan
from datetime import date


def get_current_consumption(db: Session, user_id: int) -> Consumption:
    today = date.today()
    month_reference = today.replace(day=1)

    consumption = db.query(Consumption).filter(
        Consumption.user_id == user_id,
        Consumption.month_reference == month_reference
    ).first()

    if not consumption:
        consumption = Consumption(
            user_id=user_id,
            month_reference=month_reference,
            utility_analyses=0
        )
        db.add(consumption)
        db.commit()
        db.refresh(consumption)

    return consumption

def check_quick_limit(db: Session, user: User) -> bool:
    plan = db.query(Plan).filter(Plan.id == user.plan_id).first()
    consumption = get_current_consumption(db, user.id)
    return consumption.quick_analyses_used < plan.quick_analyses_limit

def check_deep_limit(db: Session, user: User) -> bool:
    plan = db.query(Plan).filter(Plan.id == user.plan_id).first()
    consumption = get_current_consumption(db, user.id)
    return consumption.deep_analyses_used < plan.deep_analyses_limit

def increment_quick_consumption(db: Session, user_id: int):
    consumption = get_current_consumption(db, user_id)
    consumption.quick_analyses_used += 1
    db.commit()

def increment_deep_consumption(db: Session, user_id: int):
    consumption = get_current_consumption(db, user_id)
    consumption.deep_analyses_used += 1
    db.commit()