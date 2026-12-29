"""Etapa 3: filtro dos resultados da busca, com o fallback de sempre."""
import json

import pytest

from app.core.config import settings
from app.services import company_validation
from app.services.ai import AIRateLimitError, gemini_provider
from tests.conftest import run
from tests.fakes import FakeGeminiClient, gemini_response

COMPANIES = [
    {"name": "Clínica Odontológica Moreira", "city": "PF", "state": "SP", "categories": ["Dentist"]},
    {"name": "clinica estetica", "city": "PF", "state": "SP", "categories": []},
]


@pytest.fixture
def gemini_filter(monkeypatch):
    monkeypatch.setattr(settings, "AI_PROVIDER_FILTER", "gemini")

    def install(*outcomes):
        fake = FakeGeminiClient(outcomes)
        monkeypatch.setattr(gemini_provider, "_get_client", lambda: fake)
        return fake
    return install


def test_filtro_no_gemini_mantem_so_os_validos(gemini_filter):
    verdicts = [{"index": 0, "nome": "a", "valido": True}, {"index": 1, "nome": "b", "valido": False}]
    fake = gemini_filter(gemini_response(json.dumps(verdicts)))
    result = run(company_validation.validate_companies("clínica odontológica", COMPANIES))
    assert [c["name"] for c in result] == ["Clínica Odontológica Moreira"]
    call = fake.calls[0]
    assert call["model"] == settings.GEMINI_MODEL_FILTER
    assert not call["config"].tools  # o filtro nunca busca na web
    assert call["config"].response_json_schema == company_validation.FILTER_JSON_SCHEMA


@pytest.mark.parametrize("outcome", [
    gemini_response('[{"index": 0, "valido": true}]'),  # tamanho errado
    gemini_response("não sei"),                           # sem JSON
    AIRateLimitError("429", retry_after=999),             # limite (não espera)
])
def test_qualquer_falha_devolve_sem_filtro(gemini_filter, outcome, monkeypatch):
    if isinstance(outcome, Exception):
        async def boom(*a, **k):
            raise outcome
        monkeypatch.setattr(gemini_provider, "generate", boom)
    else:
        gemini_filter(outcome)
    assert run(company_validation.validate_companies("clínica", COMPANIES)) == COMPANIES


def test_filtro_no_claude_continua_com_o_haiku(monkeypatch):
    from app.services.ai import anthropic_provider
    from tests.fakes import FakeAnthropicClient, anthropic_message
    fake = FakeAnthropicClient([anthropic_message('[{"index":0,"valido":true},{"index":1,"valido":true}]')])
    monkeypatch.setattr(anthropic_provider, "_get_client", lambda: fake)
    assert len(run(company_validation.validate_companies("clínica", COMPANIES))) == 2
    assert fake.calls[0]["model"] == "claude-haiku-4-5"
