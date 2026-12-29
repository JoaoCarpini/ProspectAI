"""Respostas simuladas dos SDKs (formato real dos objetos, sem rede)."""
import json
from types import SimpleNamespace

VALID_ANALYSIS = {
    "digital_score": 40, "technology_score": 30, "branding_score": 55,
    "opportunity_score": 80, "buyer_score": 60, "priority_score": 75,
    "resume": "Aparentemente a empresa tem presença digital fraca.",
    "opportunities": [
        {"title": "Site novo", "description": "Possível oportunidade identificada.", "priority": "High"},
    ],
}


def analysis_json(**overrides):
    data = dict(VALID_ANALYSIS)
    data.update(overrides)
    return json.dumps(data, ensure_ascii=False)


def gemini_response(text, *, finish="STOP", queries=(), suggestions=None,
                    prompt_tokens=100, tool_tokens=0, out_tokens=50, thoughts=20):
    from google.genai import types
    grounding = None
    if queries or suggestions:
        grounding = types.GroundingMetadata(
            web_search_queries=list(queries),
            search_entry_point=types.SearchEntryPoint(rendered_content=suggestions) if suggestions else None,
        )
    return types.GenerateContentResponse(
        candidates=[types.Candidate(
            content=types.Content(role="model", parts=[types.Part(text=text)]),
            finish_reason=getattr(types.FinishReason, finish),
            grounding_metadata=grounding,
        )],
        usage_metadata=types.GenerateContentResponseUsageMetadata(
            prompt_token_count=prompt_tokens,
            tool_use_prompt_token_count=tool_tokens,
            candidates_token_count=out_tokens,
            thoughts_token_count=thoughts,
        ),
    )


class FakeGeminiClient:
    """Imita client.aio.models.generate_content guardando as chamadas."""

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []
        self.aio = SimpleNamespace(models=SimpleNamespace(generate_content=self._generate))

    async def _generate(self, *, model, contents, config):
        self.calls.append({"model": model, "contents": contents, "config": config})
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def anthropic_message(text, stop_reason="end_turn", input_tokens=100, output_tokens=50, searches=0):
    return SimpleNamespace(
        content=[SimpleNamespace(type="text", text=text)] if text else [],
        stop_reason=stop_reason,
        usage=SimpleNamespace(
            input_tokens=input_tokens, output_tokens=output_tokens,
            server_tool_use=SimpleNamespace(web_search_requests=searches),
        ),
    )


class FakeAnthropicClient:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []
        self.messages = SimpleNamespace(create=self._create)

    async def _create(self, **kwargs):
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome
