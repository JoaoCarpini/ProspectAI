import json
from typing import Any, Optional

_decoder = json.JSONDecoder()


def extract_json(text: str, expected: type) -> Optional[Any]:
    """Acha o JSON da resposta da IA, mesmo com cerca ```json ou texto antes.

    Percorre o texto pegando cada valor JSON de nível mais alto e devolve o
    ÚLTIMO do tipo esperado (dict ou list). Com busca na web o modelo às vezes
    escreve algo antes do JSON; o JSON final é o que vale.
    """
    if not text:
        return None
    found = None
    i = 0
    opener = "{" if expected is dict else "["
    while True:
        i = text.find(opener, i)
        if i == -1:
            break
        try:
            value, end = _decoder.raw_decode(text, i)
        except json.JSONDecodeError:
            i += 1
            continue
        if isinstance(value, expected):
            found = value
        i = end
    return found
