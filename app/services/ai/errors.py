"""Erros de IA independentes de provedor.

Cada erro tem um `code` curto (que o frontend reconhece) e uma
`user_message` que pode ir pra tela do cliente sem expor detalhe interno.
"""
from typing import Optional

NO_CHARGE = "Nenhum crédito foi descontado."


class AIError(Exception):
    code = "ai_error"
    user_message = f"Não foi possível concluir a análise agora. {NO_CHARGE}"

    def __init__(self, detail: str = ""):
        # `detail` é só pra log; nunca vai pra tela.
        super().__init__(detail or self.code)
        self.detail = detail


class AIRateLimitError(AIError):
    code = "rate_limited"
    user_message = (
        "O serviço de IA atingiu o limite de uso neste momento. "
        f"Tente de novo em alguns minutos. {NO_CHARGE}"
    )

    def __init__(self, detail: str = "", retry_after: Optional[float] = None):
        super().__init__(detail)
        self.retry_after = retry_after


class AITimeoutError(AIError):
    code = "timeout"
    user_message = f"A análise demorou mais que o esperado e foi interrompida. {NO_CHARGE}"


class AIUnavailableError(AIError):
    code = "ai_unavailable"
    user_message = f"O serviço de IA está instável agora. Tente de novo em instantes. {NO_CHARGE}"


class AIInvalidResponseError(AIError):
    code = "invalid_response"
    user_message = f"A IA devolveu uma resposta fora do formato esperado. {NO_CHARGE}"


class AIRequestError(AIError):
    """Erro 4xx que não é limite (chave inválida, modelo inexistente etc.)."""
    code = "ai_error"
