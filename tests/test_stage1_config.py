"""Etapa 1: configuração."""
import pytest

from app.core.config import Settings, check_ai_keys, settings


def _cfg(**env):
    base = dict(DATABASE_URL="sqlite://", SECRET_KEY="x", FOURSQUARE_API_KEY="x",
                MERCADOPAGO_ACCESS_TOKEN="x", MERCADOPAGO_WEBHOOK_SECRET="x",
                ANTHROPIC_API_KEY=None, GEMINI_API_KEY=None)
    base.update(env)
    return Settings(_env_file=None, **base)


def test_padrao_e_tudo_anthropic(monkeypatch):
    for var in ("AI_PROVIDER_FILTER", "AI_PROVIDER_QUICK", "AI_PROVIDER_DEEP"):
        monkeypatch.delenv(var, raising=False)
    cfg = _cfg(ANTHROPIC_API_KEY="k")
    assert (cfg.AI_PROVIDER_FILTER, cfg.AI_PROVIDER_QUICK, cfg.AI_PROVIDER_DEEP) == ("anthropic",) * 3
    check_ai_keys(cfg)  # não levanta


def test_gemini_sem_chave_falha_com_nome_da_variavel_e_sem_valor():
    cfg = _cfg(ANTHROPIC_API_KEY="sk-segredo-que-nao-pode-aparecer", AI_PROVIDER_QUICK="gemini")
    with pytest.raises(RuntimeError) as exc:
        check_ai_keys(cfg)
    assert "GEMINI_API_KEY" in str(exc.value)
    assert "sk-segredo" not in str(exc.value)


def test_chave_nunca_aparece_em_repr_nem_em_erro_de_validacao():
    cfg = _cfg(ANTHROPIC_API_KEY="sk-segredo-123", GEMINI_API_KEY="AIza-segredo-456")
    assert "sk-segredo-123" not in repr(cfg)
    assert "AIza-segredo-456" not in repr(cfg)
    with pytest.raises(Exception) as exc:
        _cfg(ANTHROPIC_API_KEY="sk-segredo-123", AI_PROVIDER_QUICK="openai")
    assert "sk-segredo-123" not in str(exc.value)


def test_busca_na_rapida_automatica(monkeypatch):
    monkeypatch.setattr(settings, "AI_PROVIDER_QUICK", "anthropic")
    assert settings.quick_uses_web_search is False  # comportamento antigo
    monkeypatch.setattr(settings, "AI_PROVIDER_QUICK", "gemini")
    assert settings.quick_uses_web_search is True
    monkeypatch.setattr(settings, "AI_QUICK_WEB_SEARCH", False)
    assert settings.quick_uses_web_search is False


def test_app_sobe_no_padrao_e_recusa_gemini_com_busca_sem_tabela(monkeypatch):
    import main
    main.check_search_suggestions_table()  # padrão: nada a checar
    monkeypatch.setattr(settings, "AI_PROVIDER_DEEP", "gemini")
    main.check_search_suggestions_table()  # tabela existe no banco de teste
    from app.db.database import engine
    with engine.begin() as conn:
        conn.exec_driver_sql("DROP TABLE analysis_search_suggestions")
    with pytest.raises(RuntimeError, match="migrations/2026-12-29"):
        main.check_search_suggestions_table()


def test_requirements_tem_google_genai():
    from pathlib import Path
    req = Path(__file__).resolve().parent.parent / "requirements.txt"
    assert "google-genai==" in req.read_text()
