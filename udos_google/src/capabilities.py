"""Capability inventory: what each surface really does today.

The inventory is the contract this package advertises. ``implemented`` means a
real, local or provider-backed path exists; ``simulated`` means a deterministic
stand-in with no outbound effect; ``unavailable`` means the surface is not
implemented here at all. Every non-``implemented`` surface carries a remedy.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict, Tuple

IMPLEMENTED = "implemented"
SIMULATED = "simulated"
UNAVAILABLE = "unavailable"

STATES: Tuple[str, ...] = (IMPLEMENTED, SIMULATED, UNAVAILABLE)
MODES: Tuple[str, ...] = ("simulated", "live")
SURFACES: Tuple[str, ...] = (
    "editor_links",
    "chat_gemini",
    "chat_gems",
    "grounded_search",
    "image",
    "notebook",
    "dreambeans",
    "drive",
)

REMEDY_API_KEY = (
    "Provide GEMINI_API_KEY (or GOOGLE_API_KEY) through the uCore secret store "
    "and restart the host; this package never accepts credentials in a request body."
)
REMEDY_SIMULATED = "Omit mode, or send mode=\"simulated\", to use the deterministic stand-in."


class ProviderUnavailable(RuntimeError):
    """A caller asked for a live path this package cannot reach."""

    def __init__(self, provider: str, remedy: str, *, code: str = "provider_unconfigured"):
        super().__init__(f"{provider}: {remedy}")
        self.provider = provider
        self.remedy = remedy
        self.code = code

    def as_dict(self) -> Dict[str, Any]:
        """Return the HTTP payload for a 409 response."""

        return {
            "status": "unavailable",
            "code": self.code,
            "provider": self.provider,
            "remedy": self.remedy,
            "message": str(self),
        }


@dataclass(frozen=True)
class SurfaceCapability:
    """One advertised surface and the evidence behind its state."""

    surface: str
    state: str
    reason: str
    remedy: str = ""

    def as_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _keyed(surface: str, api_key_ready: bool, live_reason: str, simulated_reason: str) -> SurfaceCapability:
    """A surface that is live only when a Gemini/Google API key is present."""

    if api_key_ready:
        return SurfaceCapability(surface, IMPLEMENTED, live_reason)
    return SurfaceCapability(surface, SIMULATED, simulated_reason, REMEDY_API_KEY)


def build_inventory(*, api_key_ready: bool) -> Dict[str, Dict[str, Any]]:
    """Return the per-surface inventory in declared order."""

    entries = [
        SurfaceCapability(
            "editor_links",
            IMPLEMENTED,
            "Builds docs.google.com editor links locally; no document bytes leave the host.",
        ),
        _keyed(
            "chat_gemini",
            api_key_ready,
            "Live Gemini generateContent call.",
            "Deterministic echo reply; no model call is made.",
        ),
        SurfaceCapability(
            "chat_gems",
            SIMULATED,
            "Google Gems has no public API; this target returns the same deterministic echo.",
            "Use the gemini target for a live model call.",
        ),
        _keyed(
            "grounded_search",
            api_key_ready,
            "Live Gemini grounded search with real citations.",
            "Deterministic summary with no citations; no web search is performed.",
        ),
        _keyed(
            "image",
            api_key_ready,
            "Live Imagen request returning provider bytes.",
            "Deterministic asset id and metadata; no image bytes are produced.",
        ),
        _keyed(
            "notebook",
            api_key_ready,
            "Live Gemini code execution.",
            "Deterministic placeholder output; nothing is executed on the host.",
        ),
        SurfaceCapability(
            "dreambeans",
            IMPLEMENTED,
            "Deterministic briefing synthesis over a caller-supplied Calendar/Gmail snapshot; "
            "nothing is persisted and no task is created.",
            "POST a snapshot to /api/google/dreambeans/briefing.",
        ),
        SurfaceCapability(
            "drive",
            UNAVAILABLE,
            "Remote Drive transfer is not implemented; only an unregistered local ledger exists.",
            "Use uCore Connections for Drive; this package writes nothing to Drive.",
        ),
    ]

    return {entry.surface: entry.as_dict() for entry in entries}


def require_mode(mode: str) -> str:
    """Validate a caller-supplied ``mode`` and return it."""

    if mode not in MODES:
        raise ValueError(f"Unsupported mode: {mode} (expected one of {', '.join(MODES)})")
    return mode


def simulate(reason: str) -> Dict[str, Any]:
    """Return the fields every simulated payload carries."""

    return {"mode": SIMULATED, "simulated": True, "reason": reason}
