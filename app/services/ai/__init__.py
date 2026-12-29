"""Camada única de IA do ProspectAI.

Cada tipo de chamada (filtro da busca, análise rápida, análise profunda)
escolhe o provedor pela sua variável AI_PROVIDER_*. O resto do código só fala
com `generate()` daqui e nunca com o SDK de um provedor diretamente.
"""
from app.services.ai.client import generate
from app.services.ai.errors import (
    AIError,
    AIInvalidResponseError,
    AIRateLimitError,
    AIRequestError,
    AITimeoutError,
    AIUnavailableError,
)
from app.services.ai.result import AIResult

__all__ = [
    "generate",
    "AIResult",
    "AIError",
    "AIInvalidResponseError",
    "AIRateLimitError",
    "AIRequestError",
    "AITimeoutError",
    "AIUnavailableError",
]
