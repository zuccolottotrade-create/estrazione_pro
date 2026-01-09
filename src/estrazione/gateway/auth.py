from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional

from .errors import GatewayAuthError


@dataclass(frozen=True)
class AuthConfig:
    mode: str
    bearer_token: Optional[str] = None
    api_key_header: Optional[str] = None
    api_key_value: Optional[str] = None


def build_auth_headers(cfg: AuthConfig) -> Dict[str, str]:
    mode = (cfg.mode or "").strip().lower()

    if mode == "bearer":
        if not cfg.bearer_token:
            raise GatewayAuthError("Auth mode 'bearer' richiede GATEWAY_BEARER_TOKEN.")
        return {"Authorization": f"Bearer {cfg.bearer_token}"}

    if mode == "api_key":
        if not cfg.api_key_header or not cfg.api_key_value:
            raise GatewayAuthError(
                "Auth mode 'api_key' richiede GATEWAY_API_KEY_HEADER e GATEWAY_API_KEY_VALUE."
            )
        return {cfg.api_key_header: cfg.api_key_value}

    if mode in ("none", ""):
        return {}

    raise GatewayAuthError(f"Auth mode non supportato: {cfg.mode!r}")
