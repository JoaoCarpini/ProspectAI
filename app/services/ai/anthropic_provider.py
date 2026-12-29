import logging
from typing import Optional

import anthropic

from app.core.config import settings
from app.services.ai.errors import (
    AIInvalidResponseError,
    AIRateLimitError,
    AIRequestError,
    AITimeoutError,
    AIUnavailableError,
)
from app.services.ai.result import AIResult

logger = logging.getLogger(__name__)

PROVIDER = "anthropic"
WEB_SEARCH_TOOL = {"type": "web_search_20260209", "name": "web_search", "max_uses": 3}
# Com busca na web o servidor pode pausar o turno ("pause_turn") e pedir pra
# continuar. Antes era um `while True`: qualquer outro motivo de parada repetia
# a chamada paga sem teto. Agora há um limite.
MAX_CONTINUATIONS = 3

_client: Optional[anthropic.AsyncAnthropic] = None


def _get_client() -> anthropic.AsyncAnthropic:
    global _client
    if _client is None:
        # max_retries=0: a política de nova tentativa fica em client.py, igual
        # pros dois provedores (o SDK tentaria 2x sozinho por padrão).
        _client = anthropic.AsyncAnthropic(
            api_key=settings.ANTHROPIC_API_KEY.get_secret_value(),
            max_retries=0,
        )
    return _client


def _retry_after(exc: anthropic.APIStatusError) -> Optional[float]:
    try:
        value = exc.response.headers.get("retry-after")
        return float(value) if value is not None else None
    except (AttributeError, TypeError, ValueError):
        return None


async def generate(
    *,
    prompt: str,
    model: str,
    max_output_tokens: int,
    web_search: bool,
    json_schema: Optional[dict],
    timeout: float,
) -> AIResult:
    # json_schema não é usado aqui: o formato vem descrito no próprio prompt,
    # como sempre foi, e a validação acontece depois, igual pros dois.
    messages = [{"role": "user", "content": prompt}]
    kwargs = {"model": model, "max_tokens": max_output_tokens, "messages": messages, "timeout": timeout}
    if web_search:
        kwargs["tools"] = [WEB_SEARCH_TOOL]

    client = _get_client()
    input_tokens = output_tokens = searches = 0
    texts: list[str] = []

    for _ in range(MAX_CONTINUATIONS + 1):
        try:
            response = await client.messages.create(**kwargs)
        except anthropic.RateLimitError as e:
            raise AIRateLimitError(str(e), retry_after=_retry_after(e)) from e
        except anthropic.APITimeoutError as e:
            raise AITimeoutError(str(e)) from e
        except anthropic.APIConnectionError as e:
            raise AIUnavailableError(str(e)) from e
        except anthropic.APIStatusError as e:
            if e.status_code >= 500:
                raise AIUnavailableError(f"HTTP {e.status_code}") from e
            raise AIRequestError(f"HTTP {e.status_code}") from e

        usage = response.usage
        input_tokens += getattr(usage, "input_tokens", 0) or 0
        output_tokens += getattr(usage, "output_tokens", 0) or 0
        stu = getattr(usage, "server_tool_use", None)
        searches += getattr(stu, "web_search_requests", 0) or 0
        texts.extend(b.text for b in response.content if getattr(b, "type", None) == "text")

        if response.stop_reason in ("end_turn", "stop_sequence"):
            return AIResult(
                text="\n".join(texts),
                provider=PROVIDER,
                model=model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                search_queries=searches,
            )
        if response.stop_reason == "pause_turn":
            messages.append({"role": "assistant", "content": response.content})
            continue
        # max_tokens, refusal, tool_use inesperado: não adianta repetir.
        raise AIInvalidResponseError(f"stop_reason={response.stop_reason}")

    raise AIInvalidResponseError("a busca na web não terminou depois de várias continuações")
