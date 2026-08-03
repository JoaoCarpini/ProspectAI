import httpx
import os
import re
import unicodedata
from dotenv import load_dotenv

load_dotenv()

FOURSQUARE_API_KEY = os.getenv("FOURSQUARE_API_KEY")
FOURSQUARE_BASE_URL = "https://places-api.foursquare.com/places/search"

# Confirmado direto na API: "limit" acima de 50 responde 400.
FOURSQUARE_MAX_LIMIT = 50

_CURSOR_PATTERN = re.compile(r"[?&]cursor=([^&>]+)")

# A Foursquare Places API degrada para um fallback genérico de "lugares
# populares próximos" (às vezes até zero resultados) quando a query contém
# essas preposições — confirmado isolando a variável em pares como
# "clínica de estética" (quebra) vs "clinica estetica" (funciona). Removê-las
# não afeta o "segment" salvo no banco, só o texto mandado pra API externa.
_STOPWORDS_PATTERN = re.compile(r"\b(de|da|do|das|dos)\b", re.IGNORECASE)

# A busca por texto/"near" da Foursquare não restringe estritamente por
# estado — ela pode retornar lugares de uma cidade/bairro de mesmo nome em
# outro estado (ex: existe localidade "São Paulo" registrada em MG, o que
# vazava resultados de SP-only searches). Por isso filtramos por estado
# nós mesmos, comparando o "region" que a Foursquare devolve pra cada lugar
# contra o estado pedido — normalizado, pra cobrir tanto sigla (SP) quanto
# nome por extenso (São Paulo), já que não há garantia de qual formato a
# API retorna.
_BR_STATE_ABBREVIATIONS = {
    "acre": "AC", "alagoas": "AL", "amapa": "AP", "amazonas": "AM",
    "bahia": "BA", "ceara": "CE", "distrito federal": "DF",
    "espirito santo": "ES", "goias": "GO", "maranhao": "MA",
    "mato grosso": "MT", "mato grosso do sul": "MS", "minas gerais": "MG",
    "para": "PA", "paraiba": "PB", "parana": "PR", "pernambuco": "PE",
    "piaui": "PI", "rio de janeiro": "RJ", "rio grande do norte": "RN",
    "rio grande do sul": "RS", "rondonia": "RO", "roraima": "RR",
    "santa catarina": "SC", "sao paulo": "SP", "sergipe": "SE",
    "tocantins": "TO",
}


def _normalize_state(value: str | None) -> str:
    if not value:
        return ""
    ascii_value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    normalized = ascii_value.strip().lower()
    if normalized in _BR_STATE_ABBREVIATIONS:
        return _BR_STATE_ABBREVIATIONS[normalized]
    return ascii_value.strip().upper()


def _build_search_query(segment: str) -> str:
    cleaned = _STOPWORDS_PATTERN.sub("", segment)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or segment


def _extract_next_cursor(link_header: str | None) -> str | None:
    if not link_header or 'rel="next"' not in link_header:
        return None
    match = _CURSOR_PATTERN.search(link_header)
    return match.group(1) if match else None


async def search_companies(
    segment: str, city: str, state: str, limit: int = 10, cursor: str | None = None
) -> tuple[list[dict], str | None]:
    """Busca uma única página de resultados na Foursquare (no máximo
    FOURSQUARE_MAX_LIMIT por chamada). Retorna a lista de empresas e o
    cursor da próxima página (None se não houver mais páginas) — quem
    precisar de mais resultados do que cabem numa página é responsável por
    paginar chamando de novo com esse cursor (ver app/services/search_pipeline.py).
    """
    headers = {
        "Authorization": f"Bearer {FOURSQUARE_API_KEY}",
        "Accept": "application/json",
        "X-Places-Api-Version": "2025-06-17"
    }

    params = {
        "query": _build_search_query(segment),
        "near": f"{city}, {state}, Brasil",
        "limit": min(limit, FOURSQUARE_MAX_LIMIT),
        "fields": "fsq_place_id,name,location,tel,website,social_media,categories"
    }
    if cursor:
        params["cursor"] = cursor

    async with httpx.AsyncClient() as client:
        response = await client.get(FOURSQUARE_BASE_URL, headers=headers, params=params)
        response.raise_for_status()
        data = response.json()

    companies = []
    for place in data.get("results", []):
        location = place.get("location", {})
        place_state = location.get("region") or state
        if _normalize_state(place_state) != _normalize_state(state):
            continue

        social = place.get("social_media", {})
        categories = [c.get("name") for c in place.get("categories", []) if c.get("name")]
        companies.append({
            "name": place.get("name"),
            "google_place_id": place.get("fsq_place_id"),
            "phone": place.get("tel"),
            "website": place.get("website"),
            "instagram": social.get("instagram"),
            "city": location.get("locality") or city,
            "state": place_state,
            "segment": segment,
            # Categoria(s) que a própria Foursquare atribuiu ao lugar (ex:
            # "Japanese Restaurant") — usado como sinal extra na validação
            # por IA (app/services/company_validation.py); removido do dict
            # antes de persistir no banco (Company não tem essa coluna), ver
            # app/services/search_pipeline.py.
            "categories": categories,
        })

    next_cursor = _extract_next_cursor(response.headers.get("link"))

    return companies, next_cursor