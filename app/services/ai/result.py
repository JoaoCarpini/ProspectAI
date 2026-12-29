from dataclasses import dataclass
from typing import Optional


@dataclass
class AIResult:
    text: str
    provider: str  # "anthropic" | "gemini"
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    # Quantas buscas na web o modelo fez (no Gemini 3+ cada uma é cobrada).
    search_queries: int = 0
    # HTML das "Search Suggestions" do Google. Os termos da Gemini API exigem
    # que ele seja mostrado junto do resultado que usou a busca.
    search_suggestions_html: Optional[str] = None
