import logging
import re
from typing import Any, Optional

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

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

PROVIDER = "gemini"
_client: Optional[genai.Client] = None


def _get_client() -> genai.Client:
    global _client
    if _client is None:
        _client = genai.Client(api_key=settings.GEMINI_API_KEY.get_secret_value())
    return _client


def _find_retry_delay(obj: Any) -> Optional[float]:
    """O 429 do Gemini traz um RetryInfo com "retryDelay": "31s" nos detalhes."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key == "retryDelay" and isinstance(value, str):
                m = re.match(r"^\s*([\d.]+)s\s*$", value)
                if m:
                    return float(m.group(1))
            found = _find_retry_delay(value)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for item in obj:
            found = _find_retry_delay(item)
            if found is not None:
                return found
    return None


def _build_config(max_output_tokens: int, web_search: bool, json_schema: Optional[dict]):
    kwargs: dict = {"max_output_tokens": max_output_tokens}
    if web_search:
        kwargs["tools"] = [types.Tool(google_search=types.GoogleSearch())]
    if json_schema is not None:
        kwargs["response_mime_type"] = "application/json"
        kwargs["response_json_schema"] = json_schema
    return types.GenerateContentConfig(**kwargs)


async def _call(model: str, prompt: str, config) -> Any:
    try:
        return await _get_client().aio.models.generate_content(
            model=model, contents=prompt, config=config
        )
    except genai_errors.ClientError as e:
        if e.code == 429:
            raise AIRateLimitError(f"HTTP 429 {e.status}", retry_after=_find_retry_delay(e.details)) from e
        raise AIRequestError(f"HTTP {e.code} {e.status}") from e
    except genai_errors.ServerError as e:
        raise AIUnavailableError(f"HTTP {e.code} {e.status}") from e
    except Exception as e:  # erros de rede do httpx, timeouts do cliente HTTP
        if "timeout" in type(e).__name__.lower():
            raise AITimeoutError(type(e).__name__) from e
        if "connect" in type(e).__name__.lower():
            raise AIUnavailableError(type(e).__name__) from e
        raise


async def generate(
    *,
    prompt: str,
    model: str,
    max_output_tokens: int,
    web_search: bool,
    json_schema: Optional[dict],
    timeout: float,
) -> AIResult:
    # `timeout` é aplicado por client.py (asyncio.wait_for), igual pros dois.
    try:
        response = await _call(model, prompt, _build_config(max_output_tokens, web_search, json_schema))
    except AIRequestError:
        # JSON estruturado junto com ferramentas (busca) só existe na família
        # Gemini 3 e ainda é Preview. Se o modelo recusar a combinação (400,
        # que não é cobrado), repete uma vez pedindo o JSON só pelo prompt.
        if not (web_search and json_schema is not None):
            raise
        logger.warning("Gemini recusou JSON estruturado com busca; repetindo sem o schema.")
        response = await _call(model, prompt, _build_config(max_output_tokens, web_search, None))

    candidates = response.candidates or []
    if not candidates:
        feedback = getattr(response, "prompt_feedback", None)
        raise AIInvalidResponseError(f"sem candidatos (prompt_feedback={feedback})")
    candidate = candidates[0]
    finish = getattr(candidate.finish_reason, "name", str(candidate.finish_reason))
    if finish != "STOP":
        raise AIInvalidResponseError(f"finish_reason={finish}")

    text = response.text or ""

    usage = response.usage_metadata
    input_tokens = ((getattr(usage, "prompt_token_count", 0) or 0)
                    + (getattr(usage, "tool_use_prompt_token_count", 0) or 0))
    # O "pensamento" do modelo é cobrado como saída.
    output_tokens = ((getattr(usage, "candidates_token_count", 0) or 0)
                     + (getattr(usage, "thoughts_token_count", 0) or 0))

    grounding = candidate.grounding_metadata
    queries = len(getattr(grounding, "web_search_queries", None) or []) if grounding else 0
    entry_point = getattr(grounding, "search_entry_point", None) if grounding else None
    suggestions_html = getattr(entry_point, "rendered_content", None) if entry_point else None

    return AIResult(
        text=text,
        provider=PROVIDER,
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        search_queries=queries,
        search_suggestions_html=suggestions_html or None,
    )
