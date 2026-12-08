import hmac

from fastapi import Header, HTTPException, status

from tempus.config import settings


def require_key(x_tempus_key: str = Header(default="")) -> None:
    """Shared-secret auth for n8n, the CLI and (later) the Android app."""
    if not hmac.compare_digest(x_tempus_key, settings().api_key):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid or missing X-Tempus-Key")
