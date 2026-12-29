import logging
from datetime import date

import mercadopago
import requests
from fastapi import APIRouter, Depends, HTTPException, Request
from mercadopago.errors import MercadoPagoError
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.database import get_db
from app.models.consumption import Consumption
from app.models.user import Plan, User
from app.models.webhook_event import WebhookEvent
from app.services.mercadopago_signature import is_valid_signature

router = APIRouter()
logger = logging.getLogger(__name__)

# Tolerância de arredondamento entre o transaction_amount que a API do MP
# devolve e plan.price/100 — plan.price é armazenado em centavos.
AMOUNT_TOLERANCE_REAIS = 0.05


@router.post("/mercadopago")
async def mercadopago_webhook(request: Request, db: Session = Depends(get_db)):
    try:
        body = await request.json()
    except Exception:
        body = {}

    data_id = request.query_params.get("data.id") or str((body.get("data") or {}).get("id") or "")
    notification_id = body.get("id")

    # Log verboso de propósito nas primeiras notificações reais, pra confirmar
    # o formato exato do payload antes de travar o parsing. Vale revisitar
    # depois (reduzir verbosidade) uma vez confirmado em produção.
    logger.info(
        "Webhook Mercado Pago recebido: data_id=%s notification_id=%s type=%s action=%s query=%s",
        data_id, notification_id, body.get("type"), body.get("action"), dict(request.query_params),
    )

    # ── Camada 1: validação HMAC do header x-signature (defesa primária) ──
    x_signature = request.headers.get("x-signature", "")
    x_request_id = request.headers.get("x-request-id", "")

    if not is_valid_signature(x_signature, x_request_id, data_id, settings.MERCADOPAGO_WEBHOOK_SECRET):
        logger.warning(
            "Webhook Mercado Pago com assinatura inválida (data_id=%s, notification_id=%s) — rejeitado.",
            data_id, notification_id,
        )
        raise HTTPException(status_code=401)

    if not data_id:
        logger.warning("Webhook Mercado Pago com assinatura válida mas sem data.id — nada a processar.")
        return {"status": "ignored"}

    # ── Camada 2: revalidação via API (defesa secundária, redundante à 1) ──
    # Nunca confiamos em status/valores do payload em si — só no ID, usado
    # aqui pra consultar a API oficial e agir só com base nessa resposta.
    sdk = mercadopago.SDK(settings.MERCADOPAGO_ACCESS_TOKEN)
    try:
        result = sdk.preapproval().get(data_id)
        result.raise_for_status()
    except (MercadoPagoError, requests.exceptions.RequestException) as e:
        # Falha ao falar com o MP é transiente (rede/instabilidade do lado
        # deles) — devolvemos 5xx de propósito pra entrar no retry deles,
        # diferente das anomalias de negócio abaixo (essas sim sempre 200,
        # porque retry não resolve external_reference inválido etc.).
        logger.error("Falha ao revalidar preapproval %s via API do Mercado Pago: %s", data_id, e)
        raise HTTPException(status_code=502, detail="Falha temporária ao revalidar notificação.")

    preapproval = result["response"]
    status = preapproval.get("status")
    external_reference = preapproval.get("external_reference") or ""
    subscription_id = str(preapproval.get("id") or data_id)
    transaction_amount = (preapproval.get("auto_recurring") or {}).get("transaction_amount")

    # ── Camada 3: idempotência ──────────────────────────────────────────────
    idempotency_key = str(notification_id) if notification_id is not None else f"{subscription_id}:{status}"
    inserted = db.execute(
        pg_insert(WebhookEvent)
        .values(mp_notification_id=idempotency_key)
        .on_conflict_do_nothing(index_elements=["mp_notification_id"])
    )
    db.commit()
    if inserted.rowcount == 0:
        logger.info("Notificação %s já processada anteriormente — ignorando.", idempotency_key)
        return {"status": "already_processed"}

    # ── Camada 4: cross-check de identidade ─────────────────────────────────
    try:
        user_id_str, plan_id_str = external_reference.split(":")
        user_id, plan_id = int(user_id_str), int(plan_id_str)
    except (ValueError, AttributeError):
        logger.error(
            "external_reference inválido/ausente no preapproval %s: %r — não é possível processar.",
            subscription_id, external_reference,
        )
        return {"status": "external_reference_invalido"}

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        logger.error(
            "Webhook Mercado Pago referencia user_id=%s inexistente (preapproval=%s).",
            user_id, subscription_id,
        )
        return {"status": "usuario_nao_encontrado"}

    if user.mercadopago_subscription_id and user.mercadopago_subscription_id != subscription_id:
        if status == "cancelled":
            # Esperado: o checkout cancela a assinatura pendente anterior antes
            # de criar outra. Não mexe no plano atual.
            logger.info(
                "Preapproval antigo %s do user_id=%s cancelado (o atual é %s) — nada a fazer.",
                subscription_id, user.id, user.mercadopago_subscription_id,
            )
            return {"status": "assinatura_antiga_cancelada"}
        logger.warning(
            "ANOMALIA: user_id=%s já tem mercadopago_subscription_id=%s salvo, mas este webhook é do "
            "preapproval=%s. Não aplicando a mudança automaticamente — requer investigação.",
            user.id, user.mercadopago_subscription_id, subscription_id,
        )
        return {"status": "anomalia_subscription_id_conflitante"}

    plan = db.query(Plan).filter(Plan.id == plan_id).first()
    if not plan:
        logger.error(
            "external_reference do preapproval %s aponta pra plan_id=%s inexistente.",
            subscription_id, plan_id,
        )
        return {"status": "plano_nao_encontrado"}

    # ── Camada 5: teto de valor (sanity check) ──────────────────────────────
    if status == "authorized":
        expected_amount = float(plan.price) / 100
        if transaction_amount is None or abs(float(transaction_amount) - expected_amount) > AMOUNT_TOLERANCE_REAIS:
            logger.warning(
                "ANOMALIA: preapproval=%s cobra transaction_amount=%s, mas plan_id=%s (%s) custa %.2f. "
                "Não aplicando a mudança automaticamente — requer investigação.",
                subscription_id, transaction_amount, plan.id, plan.name, expected_amount,
            )
            return {"status": "anomalia_valor_divergente"}

    # ── Lógica de negócio (só chega aqui se passou por todas as camadas) ────
    if status == "authorized":
        user.mercadopago_subscription_id = subscription_id
        user.subscription_status = "authorized"
        user.plan_id = plan.id

        today = date.today()
        month_reference = today.replace(day=1)
        consumption = db.query(Consumption).filter(
            Consumption.user_id == user.id,
            Consumption.month_reference == month_reference,
        ).first()
        if consumption:
            consumption.quick_analyses_used = 0
            consumption.deep_analyses_used = 0

        db.commit()
        logger.info("Assinatura %s autorizada: user_id=%s agora no plano %s.", subscription_id, user.id, plan.name)

    elif status == "cancelled":
        free_plan = db.query(Plan).filter(func.lower(Plan.name) == "free").first()
        if not free_plan:
            logger.error(
                "Plano 'free' não encontrado no banco — não é possível rebaixar user_id=%s.", user.id,
            )
            return {"status": "plano_free_nao_encontrado"}

        user.mercadopago_subscription_id = subscription_id
        user.subscription_status = "cancelled"
        user.plan_id = free_plan.id
        db.commit()
        logger.info("Assinatura %s cancelada: user_id=%s rebaixado pro plano free.", subscription_id, user.id)

    else:
        logger.info(
            "Preapproval %s com status=%s não tratado explicitamente — nenhuma mudança aplicada.",
            subscription_id, status,
        )

    return {"status": "processed"}
