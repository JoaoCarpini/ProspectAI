from typing import Literal, Optional

from dotenv import load_dotenv
from pydantic import SecretStr
from pydantic_settings import BaseSettings

load_dotenv()

AIProvider = Literal["anthropic", "gemini"]


class Settings(BaseSettings):
    DATABASE_URL: str
    SECRET_KEY: str
    FOURSQUARE_API_KEY: str
    MERCADOPAGO_ACCESS_TOKEN: str
    MERCADOPAGO_WEBHOOK_SECRET: str
    FRONTEND_URL: str = "http://localhost:5173"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30

    # ── IA: qual provedor atende cada tipo de chamada ──────────────────────
    # Padrão "anthropic" em todos: sem configurar nada, o sistema funciona
    # exatamente como antes. Troque um de cada vez pra "gemini".
    AI_PROVIDER_FILTER: AIProvider = "anthropic"  # filtro dos resultados da busca
    AI_PROVIDER_QUICK: AIProvider = "anthropic"   # análise rápida
    AI_PROVIDER_DEEP: AIProvider = "anthropic"    # análise profunda

    # Chaves: só a do provedor que estiver em uso é obrigatória.
    # SecretStr: o valor nunca aparece em print, log ou mensagem de erro.
    ANTHROPIC_API_KEY: Optional[SecretStr] = None
    GEMINI_API_KEY: Optional[SecretStr] = None

    # Modelos (dá pra trocar sem mexer no código).
    ANTHROPIC_MODEL_ANALYSIS: str = "claude-sonnet-4-6"
    ANTHROPIC_MODEL_FILTER: str = "claude-haiku-4-5"
    GEMINI_MODEL_ANALYSIS: str = "gemini-3.8-flash"
    GEMINI_MODEL_FILTER: str = "gemini-3.8-flash"

    # Busca na web na análise rápida. Vazio = automático: liga quando a rápida
    # está no Gemini (busca do Google) e desliga no Claude (comportamento
    # antigo). A profunda sempre busca.
    AI_QUICK_WEB_SEARCH: Optional[bool] = None

    # Tempo máximo de cada chamada de IA, em segundos.
    AI_TIMEOUT_FILTER: float = 20.0
    AI_TIMEOUT_QUICK: float = 60.0
    AI_TIMEOUT_DEEP: float = 180.0

    # Teto de tokens de saída. No Gemini o "pensamento" do modelo conta
    # nesse teto, por isso o valor é maior.
    ANTHROPIC_MAX_TOKENS_ANALYSIS: int = 2000
    GEMINI_MAX_OUTPUT_TOKENS_ANALYSIS: int = 8192
    GEMINI_MAX_OUTPUT_TOKENS_FILTER: int = 4096

    # Jobs de análise parados em "processing" por mais que isso são dados
    # como falhos e o crédito reservado volta pro usuário.
    ANALYSIS_JOB_STALE_MINUTES: int = 15

    class Config:
        env_file = ".env"
        extra = "ignore"
        # Sem isso, um erro de configuração imprime os valores lidos do
        # ambiente (incluindo chaves) no log.
        hide_input_in_errors = True

    @property
    def quick_uses_web_search(self) -> bool:
        if self.AI_QUICK_WEB_SEARCH is not None:
            return self.AI_QUICK_WEB_SEARCH
        return self.AI_PROVIDER_QUICK == "gemini"


def check_ai_keys(cfg: "Settings") -> None:
    """Falha cedo, na subida do app, se faltar a chave do provedor em uso.
    A mensagem cita só o NOME da variável, nunca valor de chave."""
    in_use = {cfg.AI_PROVIDER_FILTER, cfg.AI_PROVIDER_QUICK, cfg.AI_PROVIDER_DEEP}
    missing = []
    if "anthropic" in in_use and not cfg.ANTHROPIC_API_KEY:
        missing.append("ANTHROPIC_API_KEY")
    if "gemini" in in_use and not cfg.GEMINI_API_KEY:
        missing.append("GEMINI_API_KEY")
    if missing:
        raise RuntimeError(
            "Configuração de IA incompleta: falta " + ", ".join(missing)
            + " para os AI_PROVIDER_* configurados."
        )


settings = Settings()
check_ai_keys(settings)
