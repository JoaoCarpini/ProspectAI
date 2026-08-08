import hashlib
import hmac


def parse_x_signature(header_value: str) -> tuple[str | None, str | None]:
    """Extrai (ts, v1) do header x-signature, formato 'ts=<ts>,v1=<hash>'."""
    parts = {}
    for chunk in header_value.split(","):
        if "=" not in chunk:
            continue
        key, _, value = chunk.partition("=")
        parts[key.strip()] = value.strip()
    return parts.get("ts"), parts.get("v1")


def compute_signature(data_id: str, request_id: str, ts: str, secret: str) -> str:
    manifest = f"id:{data_id};request-id:{request_id};ts:{ts};"
    return hmac.new(secret.encode(), manifest.encode(), hashlib.sha256).hexdigest()


def is_valid_signature(x_signature: str, x_request_id: str, data_id: str, secret: str) -> bool:
    if not x_signature or not data_id:
        return False

    ts, v1 = parse_x_signature(x_signature)
    if not ts or not v1:
        return False

    expected = compute_signature(data_id, x_request_id or "", ts, secret)
    return hmac.compare_digest(expected, v1)
