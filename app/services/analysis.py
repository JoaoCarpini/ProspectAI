import anthropic
import os
import json
from dotenv import load_dotenv

load_dotenv()

client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))


async def analyze_company(company: dict) -> dict:
    prompt = f"""
Você é um especialista em análise de potencial comercial de empresas para agências de marketing e software houses.

Antes de analisar, pesquise na web sobre esta empresa para enriquecer sua análise com dados reais.

Analise a seguinte empresa:

**Nome:** {company.get('name')}
**Segmento:** {company.get('segment')}
**Cidade:** {company.get('city')}, {company.get('state')}
**Site:** {company.get('website') or 'Não informado'}
**Telefone:** {company.get('phone') or 'Não informado'}
**Instagram:** {company.get('instagram') or 'Não informado'}

Pesquise sobre a empresa na web e gere uma análise com os seguintes scores de 0 a 100:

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

    while True:
        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=2000,
            tools=[{
                "type": "web_search_20260209",
                "name": "web_search",
                "max_uses": 3
            }],
            messages=messages
        )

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