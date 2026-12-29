import logging

from app.core.config import settings
from app.services.ai import generate
from app.services.ai.jsonutil import extract_json

logger = logging.getLogger(__name__)

# Schema do JSON estruturado do Gemini (o Claude recebe o formato no prompt).
FILTER_JSON_SCHEMA = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "index": {"type": "integer"},
            "nome": {"type": "string"},
            "valido": {"type": "boolean"},
        },
        "required": ["index", "valido"],
    },
}


def _route():
    """Modelo mais leve que o das análises: é uma checagem simples de
    relevância. O provedor vem de AI_PROVIDER_FILTER."""
    provider = settings.AI_PROVIDER_FILTER
    if provider == "gemini":
        return provider, settings.GEMINI_MODEL_FILTER, settings.GEMINI_MAX_OUTPUT_TOKENS_FILTER
    return provider, settings.ANTHROPIC_MODEL_FILTER, None


async def validate_companies(segment: str, companies: list[dict]) -> list[dict]:
    """Filtra, via IA, resultados da Foursquare em três critérios: (1) não
    correspondem ESPECIFICAMENTE ao segmento pesquisado, não só à categoria
    genérica do nome (ex: busca por "clínica odontológica" retornando uma
    clínica de estética ou um plano de saúde só porque tem "clínica" no
    nome), (2) o tipo do negócio é ambíguo/não confirmado pelo nome (ex:
    "Dona Balbina Clinicas" não diz de quê), ou (3) parecem cadastro
    genérico/placeholder mesmo batendo com o segmento (ex: nome = "clinica
    estetica", igual à própria categoria, sem marca/identidade real).
    Filosofia: em caso de dúvida razoável, exclui — melhor menos resultados
    com alta confiança do que arriscar mostrar algo errado. Quando a
    Foursquare já retorna uma categoria clara pro lugar (ex: "Japanese
    Restaurant"), isso conta como sinal forte a favor da validade mesmo se
    o nome sozinho for ambíguo (ex: "Nanimo Koi", "Kitai").

    Faz UMA chamada por busca com a lista inteira, não uma por empresa, para
    manter o custo baixo. Qualquer falha nessa etapa (timeout, erro de API,
    resposta mal formada) faz fallback silencioso para os resultados
    originais sem filtrar — a busca nunca deve quebrar por causa disso.
    """
    if not companies:
        return companies

    def _format_entry(i: int, c: dict) -> str:
        name = c.get("name") or "Sem nome"
        location = f"{c.get('city') or ''}, {c.get('state') or ''}"
        categories = c.get("categories") or []
        category_text = f" — categoria Foursquare: {', '.join(categories)}" if categories else " — categoria Foursquare: não informada"
        return f"{i}. {name} — {location}{category_text}"

    listed = "\n".join(_format_entry(i, c) for i, c in enumerate(companies))

    prompt = f"""O usuário buscou empresas do segmento "{segment}". Abaixo está uma lista de resultados retornados por uma API de locais, numerados a partir de 0.

{listed}

REGRA GERAL — EM CASO DE DÚVIDA, EXCLUA: se houver qualquer dúvida razoável sobre se um resultado corresponde ao segmento pesquisado, marque "valido": false. Só marque "valido": true quando houver certeza razoável de correspondência. É melhor devolver menos resultados com alta confiança do que arriscar incluir algo errado.

USE A CATEGORIA DA FOURSQUARE COMO SINAL FORTE — MAS SÓ PROS CRITÉRIOS 1 E 2: cada resultado vem com a categoria que a própria Foursquare atribuiu ao lugar. Se essa categoria já indica claramente o segmento certo (ex: categoria "Japanese Restaurant" para uma busca por "restaurante japonês"), trate isso como evidência forte a favor dos critérios 1 (segmento específico) e 2 (tipo identificável) — mesmo que o nome sozinho seja estrangeiro, estilizado ou não deixe o segmento óbvio (ex: "Nanimo Koi", "Kitai" não soam obviamente japoneses em português, mas a categoria confirma). Quando a categoria vier como "não informada", julgue só pelo nome, com o mesmo cuidado de sempre.

IMPORTANTE: a categoria NUNCA compensa o critério 3 (qualidade do cadastro). A categoria bater com o segmento é esperado até nos piores cadastros genéricos — é justamente o caso onde nome = categoria (ex: nome "clinica estetica" pra busca "clínica de estética" quase sempre vem com categoria Foursquare tipo "Skin Care Service" ou similar, batendo perfeitamente). Isso NÃO é sinal de qualidade, é só confirmação de que o lugar é do segmento certo — o critério 3 continua avaliando exclusivamente se o NOME tem marca/identidade própria, independente do quão bem a categoria bate.

Avalie CADA resultado nestes três critérios — só marque "valido": true se TODOS forem satisfeitos:

1. SEGMENTO ESPECÍFICO (não só a categoria genérica do nome): o resultado precisa corresponder ESPECIFICAMENTE ao segmento buscado, não só à categoria ampla que uma palavra do segmento sugere. Exemplo: para "clínica odontológica", só vale se for especificamente de odontologia/dentista — NÃO vale ser clínica de qualquer outra especialidade (estética, plano de saúde/convênio, fisioterapia, clínica médica geral etc.), mesmo que a palavra "clínica" apareça no nome.

2. TIPO IDENTIFICÁVEL, SEM ADIVINHAR: se o nome não deixar claro qual é o tipo/especialidade específica do negócio (ex: "Dona Balbina Clinicas" — clínica de quê, exatamente?), marque "valido": false por padrão — nome próprio bonito não é o mesmo que confirmação de especialidade. Use seu conhecimento geral sobre marcas/redes conhecidas quando reconhecer o nome (ex: se reconhecer que determinado nome é uma marca conhecida de plano de saúde, rede de outro ramo, etc., use esse conhecimento para excluir, mesmo que a categoria aparente pelo nome parecesse compatível).

3. QUALIDADE DO CADASTRO: o nome parece um negócio real e identificável, não um cadastro genérico/placeholder de baixa qualidade. Marque "valido": false quando o nome:
   - For idêntico ou quase idêntico ao termo de busca genérico (ex: nome = "clinica estetica" para uma busca por "clínica de estética" — isso é só a categoria repetida, não uma marca real).
   - Não tiver marca/nome próprio nenhum — só descreve a categoria do negócio, sem nada que o identifique.
   - Tiver sinais de cadastro incompleto (nome todo em minúsculas sem parecer estilo proposital, nome muito curto e genérico igual à própria categoria).

Exemplos de julgamento:
- Busca "clínica odontológica" + nome "Clínica Odontológica Moreira" → válido (tipo específico claro no próprio nome: odontológica).
- Busca "clínica odontológica" + nome "Clínica Helianthus" → inválido (tem nome próprio, mas nada indica que seja especificamente odontológica — dúvida razoável, critério 1/2).
- Busca "clínica odontológica" + nome "Dona Balbina Clinicas" → inválido (não especifica tipo nenhum).
- Busca "clínica de estética" + nome "Estúdio Bella Estética" → válido (nome próprio + tipo específico claro: estética).
- Busca "clínica de estética" + nome "clinica estetica" (mesmo com categoria Foursquare "Skin Care Service" confirmando o segmento) → inválido (critério 3: nome é só a categoria genérica repetida, sem marca — a categoria bater não muda isso).
- Busca "clínica de estética" + nome "clinica de estetica Perfil" → inválido (mesmo raciocínio: é o nome genérico da categoria com uma palavra solta atrás, sem marca real nenhuma).

Responda APENAS em JSON válido, sem markdown, sem texto extra: uma lista com exatamente {len(companies)} itens, na mesma ordem da lista acima, no formato:
[{{"index": 0, "nome": "...", "valido": true}}, {{"index": 1, "nome": "...", "valido": false}}]
"""

    try:
        provider, model, max_tokens = _route()
        if max_tokens is None:
            max_tokens = min(4000, 300 + len(companies) * 60)

        ai = await generate(
            provider=provider,
            prompt=prompt,
            model=model,
            max_output_tokens=max_tokens,
            timeout=settings.AI_TIMEOUT_FILTER,
            json_schema=FILTER_JSON_SCHEMA,
        )

        verdicts = extract_json(ai.text, list)

        if not isinstance(verdicts, list) or len(verdicts) != len(companies):
            raise ValueError("Resposta de validação com formato ou tamanho inesperado")

        valid_indexes = {
            v["index"]
            for v in verdicts
            if isinstance(v, dict) and v.get("valido") is True and isinstance(v.get("index"), int)
        }

        return [company for i, company in enumerate(companies) if i in valid_indexes]

    except Exception as exc:
        # Fallback de sempre: qualquer falha (limite, timeout, JSON ruim,
        # provedor fora) devolve a lista sem filtro. A busca nunca quebra.
        logger.warning(
            "[validate_companies] falha na validação por IA (%s), retornando resultados sem filtro",
            getattr(exc, "code", type(exc).__name__),
        )
        return companies
