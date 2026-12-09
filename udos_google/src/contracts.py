"""Contracts for Google bridge readiness."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class GoogleBridgeContract:
    """Canonical contract for the Google bridge surfaces this package owns."""

    capability_key: str = "google_ai_bridge"
    token_ownership: str = "ucore_secret_store"
    delegated_to: str = "uCore Connections"
    oauth_scopes: Tuple[str, ...] = (
        "openid",
        "https://www.googleapis.com/auth/userinfo.email",
    )
    oauth_endpoints: Tuple[str, ...] = (
        "https://accounts.google.com/o/oauth2/v2/auth",
        "https://oauth2.googleapis.com/token",
    )
    oauth_pkce_required: bool = True
    chat_targets: Tuple[str, ...] = ("gemini", "gems")
    supported_models: Tuple[str, ...] = (
        "gemini-2.0-flash",
        "gemini-1.5-flash",
        "gemini-1.5-pro",
        "imagen-3.0-generate-002",
    )
    api_key_secrets: Tuple[str, ...] = (
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
    )
    image_presets: Tuple[str, ...] = (
        "mono_teletext",
        "mono_blueprint",
        "mono_botanical",
        "mono_chrome",
        "mono_editorial",
    )

    def as_dict(self) -> Dict[str, Any]:
        """Serialize contract to a dictionary."""

        return asdict(self)


def default_google_contract() -> GoogleBridgeContract:
    """Return the default Google bridge contract."""

    return GoogleBridgeContract()
