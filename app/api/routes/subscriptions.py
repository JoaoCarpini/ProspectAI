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


@router.post("/checkout")
def create_checkout(
    request: CheckoutRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    plan = db.query(Plan).filter(Plan.id == request.plan_id).first()
    if not plan:
        raise HTTPException(status_code=404, detail="Plano não encontrado")

    # plan.price está em centavos (confirmado nos dados reais: 47990 = R$ 479,90).
    transaction_amount = float(plan.price) / 100

    sdk = mercadopago.SDK(settings.MERCADOPAGO_ACCESS_TOKEN)
    preapproval_data = {
        "reason": f"Devign Prospector — Plano {plan.name}",
        "auto_recurring": {
            "frequency": 1,
            "frequency_type": "months",
            "transaction_amount": transaction_amount,
            "currency_id": "BRL",
        },
        "payer_email": current_user.email,
        "back_url": f"{settings.FRONTEND_URL}/dashboard/assinatura/sucesso",
        "external_reference": f"{current_user.id}:{plan.id}",
    }

    try:
        result = sdk.preapproval().create(preapproval_data)
        result.raise_for_status()
    except (MercadoPagoError, requests.exceptions.RequestException) as e:
        logger.error(
            "Falha ao criar preapproval no Mercado Pago (user_id=%s, plan_id=%s): %s",
            current_user.id, plan.id, e,
        )
        raise HTTPException(
            status_code=502,
            detail="Não foi possível iniciar a assinatura no momento. Tente novamente em instantes.",
        )

    subscription = result["response"]
    current_user.mercadopago_subscription_id = subscription["id"]
    current_user.subscription_status = "pending"
    db.commit()

    return {"init_point": subscription["init_point"]}
