"""Etapa 4: 429, timeout e JSON inválido, sem descontar crédito."""
import asyncio
from datetime import datetime, timedelta

import anthropic
import httpx
import pytest
from fastapi.testclient import TestClient
from google.genai import errors as genai_errors

from app.api.routes.searches import get_current_user
from app.core.config import settings
from app.models.analysis import AnalysisJob
from app.services import analysis_jobs
from app.services.ai import (AIInvalidResponseError, AIRateLimitError, AITimeoutError,
                             AIUnavailableError, anthropic_provider, client, gemini_provider)
from tests.conftest import make_company_in_search, make_user, run, used
from tests.fakes import (FakeAnthropicClient, FakeGeminiClient, analysis_json,
                         anthropic_message, gemini_response)

ARGS = dict(provider="gemini", prompt="p", model="m", max_output_tokens=10, timeout=5)


# ── camada de IA ──────────────────────────────────────────────────────────

def _gemini_429(delay="12s"):
    return genai_errors.ClientError(429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED",
        "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": delay}]}})


def test_gemini_429_tenta_de_novo_uma_vez_respeitando_o_tempo_pedido(monkeypatch):
    fake = FakeGeminiClient([_gemini_429("12s"), gemini_response("ok")])
    monkeypatch.setattr(gemini_provider, "_get_client", lambda: fake)
    waits = []

    async def fake_sleep(s):
        waits.append(s)
    result = run(client.generate(**ARGS, sleep=fake_sleep))
    assert result.text == "ok" and waits == [12.0] and len(fake.calls) == 2


def test_gemini_429_com_espera_longa_nao_segura_o_job(monkeypatch):
    fake = FakeGeminiClient([_gemini_429("3600s")])
    monkeypatch.setattr(gemini_provider, "_get_client", lambda: fake)
    with pytest.raises(AIRateLimitError):
        run(client.generate(**ARGS, sleep=lambda s: asyncio.sleep(0)))
    assert len(fake.calls) == 1


def test_429_duas_vezes_vira_erro(monkeypatch):
    fake = FakeGeminiClient([_gemini_429("1s"), _gemini_429("1s")])
    monkeypatch.setattr(gemini_provider, "_get_client", lambda: fake)

    async def no_sleep(s):
        pass
    with pytest.raises(AIRateLimitError):
        run(client.generate(**ARGS, sleep=no_sleep))


def test_claude_429_mapeado(monkeypatch):
    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    resp = httpx.Response(429, headers={"retry-after": "7"}, request=req)
    err = anthropic.RateLimitError("rate", response=resp, body=None)
    fake = FakeAnthropicClient([err, anthropic_message("ok")])
    monkeypatch.setattr(anthropic_provider, "_get_client", lambda: fake)
    waits = []

    async def fake_sleep(s):
        waits.append(s)
    run(client.generate(**{**ARGS, "provider": "anthropic"}, sleep=fake_sleep))
    assert waits == [7.0]


def test_timeout(monkeypatch):
    async def slow(**kwargs):
        await asyncio.sleep(10)
    monkeypatch.setattr(gemini_provider, "generate", slow)
    with pytest.raises(AITimeoutError):
        run(client.generate(**{**ARGS, "timeout": 0.05}))


def test_erro_500_tenta_uma_vez_e_desiste(monkeypatch):
    err = genai_errors.ServerError(503, {"error": {"code": 503, "status": "UNAVAILABLE"}})
    fake = FakeGeminiClient([err, err])
    monkeypatch.setattr(gemini_provider, "_get_client", lambda: fake)

    async def no_sleep(s):
        pass
    with pytest.raises(AIUnavailableError):
        run(client.generate(**ARGS, sleep=no_sleep))
    assert len(fake.calls) == 2


def test_gemini_resposta_cortada_vira_erro_de_formato(monkeypatch):
    fake = FakeGeminiClient([gemini_response('{"digital', finish="MAX_TOKENS")])
    monkeypatch.setattr(gemini_provider, "_get_client", lambda: fake)
    with pytest.raises(AIInvalidResponseError):
        run(client.generate(**ARGS))


def test_gemini_recusa_schema_com_busca_e_repete_sem_schema(monkeypatch):
    bad = genai_errors.ClientError(400, {"error": {"code": 400, "status": "INVALID_ARGUMENT"}})
    fake = FakeGeminiClient([bad, gemini_response("ok")])
    monkeypatch.setattr(gemini_provider, "_get_client", lambda: fake)
    run(client.generate(**ARGS, web_search=True, json_schema={"type": "object"}))
    assert fake.calls[0]["config"].response_json_schema is not None
    assert fake.calls[1]["config"].response_json_schema is None


def test_claude_nao_repete_chamada_paga_sem_teto(monkeypatch):
    # Antes: while True. Agora: max_tokens para na hora; pause_turn tem teto.
    fake = FakeAnthropicClient([anthropic_message("{", stop_reason="max_tokens")])
    monkeypatch.setattr(anthropic_provider, "_get_client", lambda: fake)
    with pytest.raises(AIInvalidResponseError):
        run(client.generate(**{**ARGS, "provider": "anthropic"}))
    assert len(fake.calls) == 1

    fake = FakeAnthropicClient([anthropic_message("", stop_reason="pause_turn")] * 10)
    monkeypatch.setattr(anthropic_provider, "_get_client", lambda: fake)
    with pytest.raises(AIInvalidResponseError):
        run(client.generate(**{**ARGS, "provider": "anthropic"}))
    assert len(fake.calls) == anthropic_provider.MAX_CONTINUATIONS + 1


def test_claude_pause_turn_soma_tokens_e_continua(monkeypatch):
    fake = FakeAnthropicClient([
        anthropic_message("Pesquisando...", stop_reason="pause_turn", input_tokens=10, output_tokens=5),
        anthropic_message(analysis_json(), input_tokens=20, output_tokens=7),
    ])
    monkeypatch.setattr(anthropic_provider, "_get_client", lambda: fake)
    result = run(client.generate(**{**ARGS, "provider": "anthropic"}))
    assert (result.input_tokens, result.output_tokens) == (30, 12)
    assert fake.calls[1]["messages"][-1]["role"] == "assistant"


# ── job de análise: o crédito só fica gasto quando dá certo ───────────────

@pytest.fixture
def api(db):
    import main
    user = make_user(db, quick_limit=2, deep_limit=1)
    company = make_company_in_search(db, user)
    main.app.dependency_overrides[get_current_user] = lambda: user
    with TestClient(main.app) as c:
        yield c, user, company
    main.app.dependency_overrides.clear()


def _patch_analysis(monkeypatch, outcome):
    async def fake(company, analysis_type="quick", user_profile="agencia_full"):
        if isinstance(outcome, Exception):
            raise outcome
        return outcome
    monkeypatch.setattr(analysis_jobs, "analyze_company", fake)


GOOD = {**__import__("json").loads(analysis_json()), "opportunities": [
    {"title": "Site", "description": "d", "priority": "high"}],
    "ai_provider": "gemini", "ai_model": "gemini-3.8-flash", "input_tokens": 1, "output_tokens": 1,
    "search_queries": 1, "search_suggestions_html": "<div>chips</div>"}


def test_sucesso_desconta_um_credito_e_entrega_sugestoes(api, db, monkeypatch):
    c, user, company = api
    _patch_analysis(monkeypatch, GOOD)
    job = c.post(f"/analyses/{company.id}", json={"analysis_type": "quick"}).json()
    body = c.get(f"/analyses/jobs/{job['job_id']}").json()
    assert body["status"] == "completed"
    assert body["search_suggestions_html"] == "<div>chips</div>"
    assert used(db, user.id) == 1


@pytest.mark.parametrize("error", [
    AIRateLimitError("429"), AITimeoutError("t"), AIInvalidResponseError("json"),
    AIUnavailableError("503"), RuntimeError("bug interno com detalhe sensível"),
])
def test_qualquer_erro_falha_o_job_sem_descontar_credito(api, db, monkeypatch, error):
    c, user, company = api
    _patch_analysis(monkeypatch, error)
    job = c.post(f"/analyses/{company.id}", json={"analysis_type": "quick"}).json()
    body = c.get(f"/analyses/jobs/{job['job_id']}").json()
    assert body["status"] == "failed"
    assert "Nenhum crédito foi descontado" in body["error"]
    assert "sensível" not in body["error"]  # erro cru não vai pra tela
    assert body["error_code"] == getattr(error, "code", "internal_error")
    assert used(db, user.id) == 0


def test_limite_da_ia_tem_codigo_proprio_pro_front(api, db, monkeypatch):
    c, user, company = api
    _patch_analysis(monkeypatch, AIRateLimitError("429"))
    job = c.post(f"/analyses/{company.id}", json={"analysis_type": "deep"}).json()
    assert c.get(f"/analyses/jobs/{job['job_id']}").json()["error_code"] == "rate_limited"
    assert used(db, user.id, "deep") == 0


def test_job_preso_devolve_o_credito(api, db, monkeypatch):
    c, user, company = api
    from app.services.consumption import reserve_analysis_credit
    assert reserve_analysis_credit(db, user, "quick")
    stuck = AnalysisJob(company_id=company.id, user_id=user.id, analysis_type="quick", status="processing",
                        created_at=datetime.utcnow() - timedelta(minutes=settings.ANALYSIS_JOB_STALE_MINUTES + 1))
    db.add(stuck)
    db.commit()
    assert used(db, user.id) == 1
    assert analysis_jobs.sweep_stale_jobs(db, user.id) == 1
    assert used(db, user.id) == 0
    assert analysis_jobs.sweep_stale_jobs(db, user.id) == 0  # nunca devolve duas vezes
    assert used(db, user.id) == 0
