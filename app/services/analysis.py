import anthropic
import os
import json
from dotenv import load_dotenv

load_dotenv()

client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))


async def analyze_company(company: dict) -> dict:
    prompt = f"""
Você é um especialista em análise de potencial comercial de empresas para agências de marketing e software houses.

Analise a seguinte empresa e gere um diagnóstico completo:

**Nome:** {company.get('name')}
**Segmento:** {company.get('segment')}
**Cidade:** {company.get('city')}, {company.get('state')}
**Site:** {company.get('website') or 'Não informado'}
**Telefone:** {company.get('phone') or 'Não informado'}
**Instagram:** {company.get('instagram') or 'Não informado'}

Com base nessas informações, gere uma análise com os seguintes scores de 0 a 100:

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

    message = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=1000,
        messages=[{"role": "user", "content": prompt}]
    )

    response_text = ""
    for block in message.content:
        if hasattr(block, 'type') and block.type == "text":
            response_text += block.text

    if not response_text:
        raise ValueError("A IA não retornou texto na resposta")

    result = json.loads(response_text)

    result = json.loads(response_text)
    result["ai_provider"] = "anthropic"
    result["ai_model"] = "claude-sonnet-4-6"
    result["input_tokens"] = message.usage.input_tokens
    result["output_tokens"] = message.usage.output_tokens

    return result