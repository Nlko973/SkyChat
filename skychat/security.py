import secrets


def token_matches(provided: str | None, expected: str) -> bool:
    return bool(provided) and secrets.compare_digest(provided, expected)

