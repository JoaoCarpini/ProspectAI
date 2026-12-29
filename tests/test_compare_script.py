"""Etapa 3.5: o script de comparação roda sem banco gravado e sem API real."""
import asyncio

from scripts import compare_quick
from tests.conftest import make_company_in_search, make_user
from tests.fakes import VALID_ANALYSIS


def test_estimativa_fica_abaixo_de_1_dolar_para_10_empresas():
    text = compare_quick.estimate(10, gemini_search=True)
    total = float(text.rsplit("US$ ", 1)[1].split()[0])
    assert total < 1.0


def test_script_compara_sem_gravar_nada(db, monkeypatch, tmp_path):
    user = make_user(db)
    make_company_in_search(db, user)
    calls = []

    async def fake(company, analysis_type="quick", user_profile="agencia_full"):
        provider = compare_quick.settings.AI_PROVIDER_QUICK
        calls.append((provider, compare_quick.settings.AI_QUICK_WEB_SEARCH))
        model = "claude-sonnet-4-6" if provider == "anthropic" else "gemini-3.8-flash"
        return {**VALID_ANALYSIS, "ai_provider": provider, "ai_model": model,
                "input_tokens": 1000, "output_tokens": 800, "search_queries": 2 if provider == "gemini" else 0,
                "search_suggestions_html": None}
    monkeypatch.setattr(compare_quick, "analyze_company", fake)
    monkeypatch.chdir(tmp_path)
    assert asyncio.run(compare_quick.main(["--limit", "10", "--yes"])) == 0
    assert calls == [("anthropic", False), ("gemini", True)]
    report = next(tmp_path.glob("comparacao-rapida-*.md")).read_text()
    assert "Clínica Exemplo" in report and "priority_score: 0.0" in report

    from app.models.analysis import Analysis
    assert db.query(Analysis).count() == 0
