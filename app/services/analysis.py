import logging
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

from app.core.config import settings
from app.services.ai import AIInvalidResponseError, generate
from app.services.ai.jsonutil import extract_json

logger = logging.getLogger(__name__)


PROFILE_CONTEXTS = {
    "trafego_pago": "Foque especialmente em presença em anúncios pagos, landing pages, funil de conversão e uso de plataformas como Google Ads e Meta Ads. Avalie se a empresa parece investir em tráfego pago e identifique oportunidades de otimização de campanhas e conversão.",
    "developer": "Foque especialmente em sistemas desatualizados, falta de automação, performance do site, uso de APIs e integrações entre sistemas. Avalie a maturidade tecnológica da empresa e identifique oportunidades de modernização técnica.",
    "design": "Foque especialmente em identidade visual inconsistente, qualidade dos materiais visuais e falta de branding consolidado. Avalie a percepção visual da marca nos canais digitais e identifique oportunidades de melhoria de design e identidade visual.",
    "marketing_conteudo": "Foque especialmente em blog, SEO de conteúdo, redes sociais, frequência de publicações e engajamento da audiência. Avalie a estratégia de conteúdo da empresa e identifique oportunidades de marketing de conteúdo.",
    "seo": "Foque especialmente em ranqueamento orgânico, Google Meu Negócio, uso de palavras-chave relevantes e autoridade de domínio. Avalie a presença da empresa em buscas orgânicas e identifique oportunidades de otimização para motores de busca.",
    "automacao": "Foque especialmente em processos manuais aparentes, falta de CRM, agendamento e fluxos que poderiam ser automatizados. Avalie o nível de automação operacional da empresa e identifique oportunidades de automação de processos.",
    "consultoria": "Foque especialmente na maturidade do negócio, gaps estratégicos e potencial de crescimento. Avalie o negócio de forma ampla, como um consultor estratégico, e identifique oportunidades de melhoria organizacional e de posicionamento.",
    "agencia_full": "Faça uma análise completa cobrindo presença digital, tecnologia, automação, branding, conteúdo, SEO e maturidade estratégica do negócio, sem focar em nenhum aspecto específico.",
}


class OpportunityOut(BaseModel):
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    priority: Literal["high", "medium", "low"]

    @field_validator("priority", mode="before")
    @classmethod
    def _normalize_priority(cls, v):
        return v.strip().lower() if isinstance(v, str) else v

    @field_validator("title")
    @classmethod
    def _fit_title(cls, v: str) -> str:
        return v.strip()[:255]  # coluna opportunities.title é varchar(255)


class AnalysisOut(BaseModel):
    """O que é uma resposta válida da IA. Conferido ANTES de gravar e de cobrar:
    os mesmos limites do banco (score inteiro de 0 a 100, prioridade
    high/medium/low), pra um 105 ou "alta" não derrubar o job depois."""
    digital_score: int = Field(ge=0, le=100)
    technology_score: int = Field(ge=0, le=100)
    branding_score: int = Field(ge=0, le=100)
    opportunity_score: int = Field(ge=0, le=100)
    buyer_score: int = Field(ge=0, le=100)
    priority_score: int = Field(ge=0, le=100)
    resume: str = Field(min_length=1)
    opportunities: list[OpportunityOut] = Field(default_factory=list)

    @field_validator("opportunities")
    @classmethod
    def _max_five(cls, v):
        return v[:5]


_SCORE = {"type": "integer", "minimum": 0, "maximum": 100}
# Schema escrito à mão (sem $ref) pro JSON estruturado do Gemini.
ANALYSIS_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "digital_score": _SCORE,
        "technology_score": _SCORE,
        "branding_score": _SCORE,
        "opportunity_score": _SCORE,
        "buyer_score": _SCORE,
        "priority_score": _SCORE,
        "resume": {"type": "string"},
        "opportunities": {
            "type": "array",
            "maxItems": 5,
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "description": {"type": "string"},
                    "priority": {"type": "string", "enum": ["high", "medium", "low"]},
                },
                "required": ["title", "description", "priority"],
            },
        },
    },
    "required": [
        "digital_score", "technology_score", "branding_score", "opportunity_score",
        "buyer_score", "priority_score", "resume", "opportunities",
    ],
}


def _route(analysis_type: str):
    """Qual provedor, modelo e limites atendem este tipo de análise."""
    if analysis_type == "deep":
        provider, web_search, timeout = settings.AI_PROVIDER_DEEP, True, settings.AI_TIMEOUT_DEEP
    else:
        provider, web_search, timeout = settings.AI_PROVIDER_QUICK, settings.quick_uses_web_search, settings.AI_TIMEOUT_QUICK
    if provider == "gemini":
        model, max_tokens = settings.GEMINI_MODEL_ANALYSIS, settings.GEMINI_MAX_OUTPUT_TOKENS_ANALYSIS
    else:
        model, max_tokens = settings.ANTHROPIC_MODEL_ANALYSIS, settings.ANTHROPIC_MAX_TOKENS_ANALYSIS
    return provider, model, max_tokens, web_search, timeout


def parse_analysis(text: str) -> AnalysisOut:
    data = extract_json(text, dict)
    if data is None:
        raise AIInvalidResponseError("nenhum objeto JSON na resposta")
    try:
        return AnalysisOut.model_validate(data)
    except ValidationError as e:
        raise AIInvalidResponseError(f"JSON fora do formato: {e.error_count()} erro(s)") from e


async def analyze_company(company: dict, analysis_type: str = "quick", user_profile: str = "agencia_full") -> dict:
    profile_context = PROFILE_CONTEXTS.get(user_profile, PROFILE_CONTEXTS["agencia_full"])
    provider, model, max_tokens, web_search, timeout = _route(analysis_type)

    web_search_instruction = (
        "Antes de analisar, pesquise na web sobre esta empresa para enriquecer sua análise com dados reais.\n\n"
        if web_search
        else ""
    )

    prompt = f"""
Você é um especialista em análise de potencial comercial de empresas para agências de marketing e software houses.

{web_search_instruction}{profile_context}

Analise a seguinte empresa:

**Nome:** {company.get('name')}
**Segmento:** {company.get('segment')}
**Cidade:** {company.get('city')}, {company.get('state')}
**Site:** {company.get('website') or 'Não informado'}
**Telefone:** {company.get('phone') or 'Não informado'}
**Instagram:** {company.get('instagram') or 'Não informado'}

{"Pesquise sobre a empresa na web e gere" if web_search else "Gere"} uma análise com os seguintes scores de 0 a 100:

- **digital_score**: presença digital geral
- **technology_score**: uso aparente de tecnologia e sistemas
- **branding_score**: identidade visual e consistência de marca
- **opportunity_score**: potencial de melhoria identificado
- **buyer_score**: capacidade aparente de investimento
- **priority_score**: score final de prioridade para prospecção

Também gere:
- **resume**: resumo executivo da análise (máximo 3 parágrafos)
- **opportunities**: lista de até 5 oportunidades identificadas, cada uma com título, descrição e prioridade (high, medium, low)

IMPORTANTE: Use linguagem como "possível oportunidade identificada" e "aparentemente". Não afirme certezas absolutas.

Responda APENAS em JSON válido, sem markdown, sem texto extra, no seguinte formato:
{{
  "digital_score": 0,
  "technology_score": 0,
  "branding_score": 0,
  "opportunity_score": 0,
  "buyer_score": 0,
  "priority_score": 0,
  "resume": "texto",
  "opportunities": [
    {{
      "title": "título",
      "description": "descrição",
      "priority": "high"
    }}
  ]
}}
"""

    ai = await generate(
        provider=provider,
        prompt=prompt,
        model=model,
        max_output_tokens=max_tokens,
        timeout=timeout,
        web_search=web_search,
        json_schema=ANALYSIS_JSON_SCHEMA,
    )
    logger.info(
        "Análise %s via %s/%s: %s tokens de entrada, %s de saída, %s busca(s) na web",
        analysis_type, ai.provider, ai.model, ai.input_tokens, ai.output_tokens, ai.search_queries,
    )

    parsed = parse_analysis(ai.text)
    result = parsed.model_dump()
    result["ai_provider"] = ai.provider
    result["ai_model"] = ai.model
    result["input_tokens"] = ai.input_tokens
    result["output_tokens"] = ai.output_tokens
    result["search_queries"] = ai.search_queries
    result["search_suggestions_html"] = ai.search_suggestions_html
    return result
