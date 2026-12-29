"""Etapa 2: análises rápida e profunda nos dois provedores."""
import pytest
from google.genai import types

from app.core.config import settings
from app.services import analysis
from app.services.ai import AIInvalidResponseError, AIResult, gemini_provider
from app.services.ai import anthropic_provider
from tests.conftest import run
from tests.fakes import (FakeAnthropicClient, FakeGeminiClient, analysis_json,
                         anthropic_message, gemini_response)

COMPANY = {"name": "Clínica Exemplo", "segment": "clínica", "city": "Porto Ferreira", "state": "SP"}


@pytest.fixture
def gemini(monkeypatch):
    def install(*outcomes):
        fake = FakeGeminiClient(outcomes)
        monkeypatch.setattr(gemini_provider, "_get_client", lambda: fake)
        return fake
    return install


@pytest.fixture
def claude(monkeypatch):
    def install(*outcomes):
        fake = FakeAnthropicClient(outcomes)
        monkeypatch.setattr(anthropic_provider, "_get_client", lambda: fake)
        return fake
    return install


def test_rapida_no_claude_continua_igual(claude):
    fake = claude(anthropic_message(analysis_json()))
    result = run(analysis.analyze_company(COMPANY, "quick"))
    call = fake.calls[0]
    assert call["model"] == "claude-sonnet-4-6"
    assert "tools" not in call  # rápida no Claude não busca, como antes
    assert "pesquise na web" not in call["messages"][0]["content"].lower()
    assert result["ai_provider"] == "anthropic"
    assert result["priority_score"] == 75
    assert result["opportunities"][0]["priority"] == "high"  # normalizado


def test_profunda_no_claude_usa_web_search(claude):
    fake = claude(anthropic_message(analysis_json(), searches=2))
    result = run(analysis.analyze_company(COMPANY, "deep"))
    assert fake.calls[0]["tools"][0]["name"] == "web_search"
    assert result["search_queries"] == 2


def test_rapida_no_gemini_com_busca_e_mesmo_formato(monkeypatch, gemini):
    monkeypatch.setattr(settings, "AI_PROVIDER_QUICK", "gemini")
    fake = gemini(gemini_response(analysis_json(), queries=["clinica exemplo porto ferreira"],
                                  suggestions="<div>sugestões</div>", tool_tokens=300, thoughts=40))
    result = run(analysis.analyze_company(COMPANY, "quick"))

    call = fake.calls[0]
    assert call["model"] == settings.GEMINI_MODEL_ANALYSIS
    cfg = call["config"]
    assert cfg.tools and cfg.tools[0].google_search is not None
    assert cfg.response_mime_type == "application/json"
    assert cfg.response_json_schema == analysis.ANALYSIS_JSON_SCHEMA
    assert "pesquise na web" in call["contents"].lower()

    assert set(result) >= set(analysis.AnalysisOut.model_fields)
    assert result["ai_provider"] == "gemini"
    assert result["input_tokens"] == 100 + 300   # prompt + o que a busca trouxe
    assert result["output_tokens"] == 50 + 40    # resposta + pensamento
    assert result["search_queries"] == 1
    assert result["search_suggestions_html"] == "<div>sugestões</div>"


def test_rapida_no_gemini_sem_busca_quando_desligada(monkeypatch, gemini):
    monkeypatch.setattr(settings, "AI_PROVIDER_QUICK", "gemini")
    monkeypatch.setattr(settings, "AI_QUICK_WEB_SEARCH", False)
    fake = gemini(gemini_response(analysis_json()))
    run(analysis.analyze_company(COMPANY, "quick"))
    assert not fake.calls[0]["config"].tools


def test_profunda_no_gemini(monkeypatch, gemini):
    monkeypatch.setattr(settings, "AI_PROVIDER_DEEP", "gemini")
    fake = gemini(gemini_response(analysis_json(), queries=["a", "b"]))
    result = run(analysis.analyze_company(COMPANY, "deep"))
    assert fake.calls[0]["config"].tools[0].google_search is not None
    assert result["search_queries"] == 2


def test_texto_antes_do_json_e_cerca_markdown_sao_aceitos():
    text = "Pesquisei e encontrei o site.\n```json\n" + analysis_json() + "\n```"
    assert analysis.parse_analysis(text).buyer_score == 60


@pytest.mark.parametrize("bad", [
    analysis_json(priority_score=105),
    analysis_json(digital_score="alto"),
    analysis_json(opportunities=[{"title": "x", "description": "y", "priority": "alta"}]),
    '{"digital_score": 1}',
    "não consegui analisar",
])
def test_resposta_fora_da_regra_vira_erro_de_formato(bad):
    with pytest.raises(AIInvalidResponseError):
        analysis.parse_analysis(bad)


def test_mais_de_cinco_oportunidades_sao_cortadas():
    opps = [{"title": f"t{i}", "description": "d", "priority": "low"} for i in range(8)]
    assert len(analysis.parse_analysis(analysis_json(opportunities=opps)).opportunities) == 5
