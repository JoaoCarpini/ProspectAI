import logging

import mercadopago
import requests
from fastapi import APIRouter, Depends, HTTPException
from mercadopago.errors import MercadoPagoError
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.routes.searches import get_current_user
from app.core.config import settings
from app.db.database import get_db
from app.models.user import Plan, User

router = APIRouter()
logger = logging.getLogger(__name__)


class CheckoutRequest(BaseModel):
    plan_id: int


MP_UNAVAILABLE = "Não foi possível falar com o Mercado Pago no momento. Tente novamente em instantes."


def _mp_call(fn, *args):
    """Chama o SDK do MP e devolve result["response"], ou levanta 502."""
    try:
        result = fn(*args)
        result.raise_for_status()
    except (MercadoPagoError, requests.exceptions.RequestException) as e:
        logger.error("Falha na chamada ao Mercado Pago (%s): %s", getattr(fn, "__name__", fn), e)
        raise HTTPException(status_code=502, detail=MP_UNAVAILABLE)
    return result["response"]


def _lock_user(db: Session, user: User) -> User:
    # Trava a linha do usuário até o commit: dois cliques simultâneos em
    # "Assinar" não criam duas assinaturas.
    return db.query(User).filter(User.id == user.id).with_for_update().one()


@router.post("/checkout")
def create_checkout(
    request: CheckoutRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    plan = db.query(Plan).filter(Plan.id == request.plan_id).first()
    if not plan:
        raise HTTPException(status_code=404, detail="Plano não encontrado")
    if not plan.active or not plan.price or plan.price <= 0:
        raise HTTPException(status_code=400, detail="Este plano não pode ser assinado")

    user = _lock_user(db, current_user)
    sdk = mercadopago.SDK(settings.MERCADOPAGO_ACCESS_TOKEN)

    # Antes: cada clique sobrescrevia mercadopago_subscription_id sem cancelar
    # a assinatura anterior. Quem pagasse pelo link antigo ficava no Free (o
    # webhook via um ID "estranho"), e quem trocava de plano pagava duas.
    old_id = user.mercadopago_subscription_id
    if old_id and user.subscription_status in ("authorized", "pending", "cancel_requested"):
        old = _mp_call(sdk.preapproval().get, old_id)
        old_status = old.get("status")
        if old_status == "authorized":
            if user.subscription_status == "pending":
                # O link anterior foi pago e o webhook ainda não chegou.
                raise HTTPException(
                    status_code=409,
                    detail="Seu pagamento anterior foi aprovado e está sendo confirmado. Aguarde alguns minutos.",
                )
            raise HTTPException(
                status_code=409,
                detail="Você já tem uma assinatura ativa. Para trocar de plano, cancele a atual primeiro.",
            )
        if old_status not in ("cancelled", "finished"):
            # Pendente (ou pausada): cancela no MP antes de criar outra, pra
            # o link antigo não poder mais ser pago.
            _mp_call(sdk.preapproval().update, old_id, {"status": "cancelled"})
            logger.info("Preapproval anterior %s (status=%s) cancelado antes de novo checkout do user_id=%s.",
                        old_id, old_status, user.id)

    # plan.price está em centavos (confirmado nos dados reais: 47990 = R$ 479,90).
    transaction_amount = float(plan.price) / 100

    preapproval_data = {
        "reason": f"Devign Prospector — Plano {plan.name}",
        "auto_recurring": {
            "frequency": 1,
            "frequency_type": "months",
            "transaction_amount": transaction_amount,
            "currency_id": "BRL",
        },
        "payer_email": user.email,
        "back_url": f"{settings.FRONTEND_URL}/dashboard/assinatura/sucesso",
        "external_reference": f"{user.id}:{plan.id}",
    }

    subscription = _mp_call(sdk.preapproval().create, preapproval_data)
    user.mercadopago_subscription_id = subscription["id"]
    user.subscription_status = "pending"
    db.commit()

    return {"init_point": subscription["init_point"]}


@router.post("/cancel")
def cancel_subscription(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Cancela a assinatura no Mercado Pago. O rebaixamento pro Free continua
    vindo do webhook "cancelled", que é quem confirma o cancelamento."""
    user = _lock_user(db, current_user)
    if not user.mercadopago_subscription_id or user.subscription_status not in ("authorized", "pending"):
        raise HTTPException(status_code=409, detail="Você não tem assinatura ativa para cancelar")

    sdk = mercadopago.SDK(settings.MERCADOPAGO_ACCESS_TOKEN)
    _mp_call(sdk.preapproval().update, user.mercadopago_subscription_id, {"status": "cancelled"})
    user.subscription_status = "cancelled" if user.subscription_status == "pending" else "cancel_requested"
    db.commit()
    return {"status": user.subscription_status}
