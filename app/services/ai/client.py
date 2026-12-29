import asyncio
import logging
from typing import Optional

from app.services.ai.errors import AIRateLimitError, AITimeoutError, AIUnavailableError
from app.services.ai.result import AIResult

logger = logging.getLogger(__name__)

# Uma única nova tentativa, só pra erros passageiros (limite por minuto,
# instabilidade). Esperas maiores que isso viram erro direto pro usuário, em
# vez de segurar o job.
MAX_RETRY_WAIT_SECONDS = 30.0
DEFAULT_RETRY_WAIT_SECONDS = 5.0


def _provider_module(provider: str):
    if provider == "anthropic":
        from app.services.ai import anthropic_provider
        return anthropic_provider
    if provider == "gemini":
        from app.services.ai import gemini_provider
        return gemini_provider
    raise ValueError(f"Provedor de IA desconhecido: {provider!r}")


async def generate(
    *,
    provider: str,
    prompt: str,
    model: str,
    max_output_tokens: int,
    timeout: float,
    web_search: bool = False,
    json_schema: Optional[dict] = None,
    sleep=asyncio.sleep,
) -> AIResult:
    module = _provider_module(provider)
    for attempt in (1, 2):
        try:
            return await asyncio.wait_for(
                module.generate(
                    prompt=prompt,
                    model=model,
                    max_output_tokens=max_output_tokens,
                    web_search=web_search,
                    json_schema=json_schema,
                    timeout=timeout,
                ),
                timeout=timeout,
            )
        except asyncio.TimeoutError as e:
            raise AITimeoutError(f"{provider}: passou de {timeout}s") from e
        except AIRateLimitError as e:
            wait = e.retry_after if e.retry_after is not None else DEFAULT_RETRY_WAIT_SECONDS
            if attempt == 2 or wait > MAX_RETRY_WAIT_SECONDS:
                raise
            logger.warning("%s: limite de uso (429); nova tentativa em %.0fs", provider, wait)
            await sleep(wait)
        except AIUnavailableError:
            if attempt == 2:
                raise
            logger.warning("%s: serviço instável; nova tentativa em %.0fs", provider, DEFAULT_RETRY_WAIT_SECONDS)
            await sleep(DEFAULT_RETRY_WAIT_SECONDS)
    raise AssertionError("inalcançável")
