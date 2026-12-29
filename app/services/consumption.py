from datetime import date, datetime
from typing import Optional

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.consumption import Consumption
from app.models.user import Plan, User


def _month_reference(day: Optional[date] = None) -> date:
    return (day or date.today()).replace(day=1)


def get_current_consumption(db: Session, user_id: int, day: Optional[date] = None) -> Consumption:
    month_reference = _month_reference(day)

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
        try:
            db.commit()
        except IntegrityError:
            # Outro pedido simultâneo criou a linha do mês primeiro
            # (UNIQUE user_id + month_reference): usa a dele.
            db.rollback()
            return db.query(Consumption).filter(
                Consumption.user_id == user_id,
                Consumption.month_reference == month_reference
            ).one()
        db.refresh(consumption)

    return consumption


def _column(analysis_type: str):
    return Consumption.deep_analyses_used if analysis_type == "deep" else Consumption.quick_analyses_used


def reserve_analysis_credit(db: Session, user: User, analysis_type: str) -> bool:
    """Reserva 1 crédito NO PEDIDO, de forma atômica.

    Antes, o limite era conferido no pedido mas o consumo só subia quando o
    job terminava: 30 pedidos em paralelo passavam todos com consumo 0. Agora
    um único UPDATE condicional ("soma 1 só se ainda estiver abaixo do
    limite") decide; o banco trava a linha, então dois pedidos simultâneos
    não passam com o mesmo crédito. Se o job falhar, refund_analysis_credit
    devolve. Não faz commit: o chamador grava a reserva junto com o job.
    """
    plan = db.query(Plan).filter(Plan.id == user.plan_id).first()
    if not plan:
        return False
    limit = plan.deep_analyses_limit if analysis_type == "deep" else plan.quick_analyses_limit
    consumption = get_current_consumption(db, user.id)
    column = _column(analysis_type)
    result = db.execute(
        update(Consumption)
        .where(Consumption.id == consumption.id, column < limit)
        .values({column.key: column + 1})
        .execution_options(synchronize_session=False)
    )
    return result.rowcount == 1


def refund_analysis_credit(db: Session, user_id: int, analysis_type: str, reserved_at: Optional[datetime] = None) -> None:
    """Devolve o crédito reservado ao mês em que foi reservado (nunca abaixo
    de zero). Não faz commit: vai junto com a mudança de status do job."""
    month_reference = _month_reference(reserved_at.date() if reserved_at else None)
    column = _column(analysis_type)
    db.execute(
        update(Consumption)
        .where(
            Consumption.user_id == user_id,
            Consumption.month_reference == month_reference,
            column > 0,
        )
        .values({column.key: column - 1})
        .execution_options(synchronize_session=False)
    )
