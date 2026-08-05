import anthropic
import os
import json
from dotenv import load_dotenv

load_dotenv()

client = anthropic.AsyncAnthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))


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


async def analyze_company(company: dict, analysis_type: str = "quick", user_profile: str = "agencia_full") -> dict:
    profile_context = PROFILE_CONTEXTS.get(user_profile, PROFILE_CONTEXTS["agencia_full"])

    web_search_instruction = (
        "Antes de analisar, pesquise na web sobre esta empresa para enriquecer sua análise com dados reais.\n\n"
        if analysis_type == "deep"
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

{"Pesquise sobre a empresa na web e gere" if analysis_type == "deep" else "Gere"} uma análise com os seguintes scores de 0 a 100:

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

    messages = [{"role": "user", "content": prompt}]
    response_text = ""

    create_kwargs = {
        "model": "claude-sonnet-4-6",
        "max_tokens": 2000,
        "messages": messages,
    }

    if analysis_type == "deep":
        create_kwargs["tools"] = [{
            "type": "web_search_20260209",
            "name": "web_search",
            "max_uses": 3
        }]

    while True:
        response = await client.messages.create(**create_kwargs)

        print("stop_reason:", response.stop_reason)
        print("content types:", [block.type for block in response.content])

        for block in response.content:
            if hasattr(block, 'type') and block.type == "text":
                print("text content:", repr(block.text))
                response_text += block.text

        if response.stop_reason == "end_turn":
            break

        messages.append({"role": "assistant", "content": response.content})

    if not response_text:
        raise ValueError("A IA não retornou texto na resposta")

    clean_text = response_text.strip()
    if clean_text.startswith("```"):
        clean_text = clean_text.split("```")[1]
        if clean_text.startswith("json"):
            clean_text = clean_text[4:]
    clean_text = clean_text.strip()

    result = json.loads(clean_text)

    result["ai_provider"] = "anthropic"
    result["ai_model"] = "claude-sonnet-4-6"
    result["input_tokens"] = response.usage.input_tokens
    result["output_tokens"] = response.usage.output_tokens

    return result
