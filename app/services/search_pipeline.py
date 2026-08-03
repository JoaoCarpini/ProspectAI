from app.services.foursquare import search_companies, FOURSQUARE_MAX_LIMIT
from app.services.company_validation import validate_companies

# 1 chamada inicial + no máximo estas extras, pra tentar compensar o que a
# validação por IA filtra sem entrar num loop indefinido quando a região
# realmente não tem empresas suficientes do segmento pesquisado.
MAX_EXTRA_FOURSQUARE_CALLS = 3


def _page_limit(needed: int) -> int:
    # Pede uma margem sobre o que ainda falta pra compensar resultados que a
    # validação por IA vai descartar, sem estourar o limite por request da
    # Foursquare.
    return min(FOURSQUARE_MAX_LIMIT, max(needed * 2, needed + 10))


async def fetch_and_validate_companies(segment: str, city: str, state: str, amount: int) -> list[dict]:
    """Busca empresas na Foursquare com margem extra sobre `amount` para
    compensar o filtro da validação por IA (validate_companies), paginando
    se necessário, e devolve NO MÁXIMO `amount` resultados válidos — nunca
    mais que o solicitado. `amount` é sempre um teto, nunca um mínimo
    forçado: se a região não tiver empresas suficientes do segmento, devolve
    o que houver disponível, sem erro.
    """
    if amount <= 0:
        return []

    collected: list[dict] = []
    seen_place_ids = set()
    cursor = None
    calls_made = 0
    max_calls = 1 + MAX_EXTRA_FOURSQUARE_CALLS

    while len(collected) < amount and calls_made < max_calls:
        remaining = amount - len(collected)
        raw, cursor = await search_companies(
            segment, city, state, limit=_page_limit(remaining), cursor=cursor
        )
        calls_made += 1

        if not raw:
            break

        validated = await validate_companies(segment, raw)
        for company in validated:
            place_id = company.get("google_place_id")
            if place_id and place_id in seen_place_ids:
                continue
            if place_id:
                seen_place_ids.add(place_id)
            # "categories" só existe pra dar contexto extra à validação por
            # IA (ver company_validation.py) — o model Company não tem essa
            # coluna, então não deve seguir adiante pro save no banco.
            collected.append({k: v for k, v in company.items() if k != "categories"})
            if len(collected) >= amount:
                break

        if not cursor:
            break

    return collected[:amount]
