"""Route handlers for the Google bridge plugin."""

from __future__ import annotations

from typing import Any, Dict

from .capabilities import ProviderUnavailable
from .service import GoogleBridgeService

CREDENTIAL_FIELDS = (
    "GOOGLE_CLIENT_ID",
    "GOOGLE_CLIENT_SECRET",
    "GOOGLE_REFRESH_TOKEN",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
)


class GoogleBridgeRoutes:
    """Container for the Google bridge route handlers."""

    def __init__(self, service: GoogleBridgeService):
        self.service = service

    def get_contract(self) -> Dict[str, Any]:
        """Handle GET /api/google/contract."""

        return {
            "status": "success",
            "contract": self.service.get_contract(),
        }

    def health(self) -> Dict[str, Any]:
        """Handle GET /api/google/health."""

        return self.service.health()

    def oauth_contract(self) -> Dict[str, Any]:
        """Handle GET /api/google/oauth/contract."""

        contract = self.service.get_contract()
        return {
            "status": "success",
            "token_ownership": contract["token_ownership"],
            "delegated_to": contract["delegated_to"],
            "pkce_required": contract["oauth_pkce_required"],
            "oauth_endpoints": list(contract["oauth_endpoints"]),
            "oauth_scopes": list(contract["oauth_scopes"]),
        }

    def oauth_readiness(self) -> Dict[str, Any]:
        """Handle POST /api/google/oauth/readiness.

        Authorization is owned by uCore Connections; there is no local token
        store to report on, and credentials posted here are rejected by the
        HTTP handler.
        """

        return self.service.oauth_readiness()

    def chat(
        self,
        provider: str,
        prompt: str,
        session_id: str = "default",
        mode: str = "simulated",
    ) -> Dict[str, Any]:
        """Handle POST /api/google/chat."""

        return self.service.chat_message(provider, prompt, session_id=session_id, mode=mode)

    def grounded_search(
        self,
        query: str,
        session_id: str = "default",
        mode: str = "simulated",
    ) -> Dict[str, Any]:
        """Handle POST /api/google/grounded-search."""

        return self.service.grounded_search(query, session_id=session_id, mode=mode)

    def generate_image(
        self,
        prompt: str,
        style_preset: str = "mono_teletext",
        aspect_ratio: str = "1:1",
        mode: str = "simulated",
    ) -> Dict[str, Any]:
        """Handle POST /api/google/image/generate."""

        return self.service.generate_image(
            prompt, style_preset=style_preset, aspect_ratio=aspect_ratio, mode=mode
        )

    def execute_code(
        self,
        code: str,
        language: str = "python",
        mode: str = "simulated",
    ) -> Dict[str, Any]:
        """Handle POST /api/google/code/execute."""

        return self.service.execute_notebook_cell(code, language=language, mode=mode)

    def dreambean_briefing(
        self,
        snapshot: Dict[str, Any] | None = None,
        date: str | None = None,
    ) -> Dict[str, Any]:
        """Handle GET/POST /api/google/dreambeans/briefing."""

        return self.service.dreambean_briefing(snapshot, date=date)

    def drive_preview(self, account: str, vault_path: str | None = None) -> Dict[str, Any]:
        """Handle POST /api/google/drive/preview — read-only."""

        return self.service.drive_preview(account, vault_path)

    def drive_record(
        self,
        account: str,
        document_id: str,
        content: str,
        vault_path: str | None = None,
    ) -> Dict[str, Any]:
        """Handle POST /api/google/drive/record — local record only."""

        return self.service.drive_record(
            account, document_id, content, vault_path=vault_path
        )

    def drive_status(self, account: str | None = None) -> Dict[str, Any]:
        """Handle GET /api/google/drive/status — read-only."""

        return self.service.drive_status(account)


# ── Global default instance and aiohttp registration ────────────────

_default_routes: GoogleBridgeRoutes | None = None


def get_routes() -> GoogleBridgeRoutes:
    """Return the singleton GoogleBridgeRoutes instance."""

    global _default_routes
    if _default_routes is None:
        _default_routes = GoogleBridgeRoutes(GoogleBridgeService())
    return _default_routes


def _failure(exc: Exception) -> Any:
    """Map a handler failure onto the documented HTTP status.

    Only a ``ValueError`` is a client fault, and only a ``ProviderUnavailable`` is
    a 409. Anything else is a defect in this package, so it is re-raised and
    aiohttp answers 500: a server fault must never be dressed up as
    ``invalid_request`` and blamed on the caller.
    """

    from aiohttp import web

    if isinstance(exc, ProviderUnavailable):
        return web.json_response(exc.as_dict(), status=409)
    if isinstance(exc, ValueError):
        return web.json_response(
            {"status": "error", "code": "invalid_request", "message": str(exc)},
            status=400,
        )
    raise exc


async def _json_body(request: Any) -> tuple[Dict[str, Any] | None, Any]:
    """Return (body, error_response) for a JSON request."""

    from aiohttp import web

    try:
        body = await request.json()
    except Exception:
        return None, web.json_response(
            {"status": "error", "code": "invalid_json", "message": "Invalid JSON body"},
            status=400,
        )
    if body is None:
        return {}, None
    if not isinstance(body, dict):
        return None, web.json_response(
            {
                "status": "error",
                "code": "invalid_json",
                "message": "JSON body must be an object",
            },
            status=400,
        )
    return body, None


async def handle_google_health(_request: Any) -> Any:
    """GET /api/google/health."""

    from aiohttp import web

    return web.json_response(get_routes().health())


async def handle_google_contract(_request: Any) -> Any:
    """GET /api/google/contract."""

    from aiohttp import web

    return web.json_response(get_routes().get_contract())


async def handle_google_oauth_contract(_request: Any) -> Any:
    """GET /api/google/oauth/contract."""

    from aiohttp import web

    return web.json_response(get_routes().oauth_contract())


async def handle_google_oauth_readiness(request: Any) -> Any:
    """POST /api/google/oauth/readiness.

    The body is never read for credentials: authorization belongs to uCore
    Connections, so a body carrying secrets is rejected rather than trusted.
    """

    from aiohttp import web

    body, error = await _json_body(request)
    if error is not None:
        return error

    posted = sorted(field for field in CREDENTIAL_FIELDS if field in (body or {}))
    if posted:
        readiness = get_routes().oauth_readiness()
        return web.json_response(
            {
                "status": "rejected",
                "code": "secrets_not_accepted",
                "delegated_to": readiness["delegated_to"],
                "message": (
                    "This package does not accept credentials in a request body: "
                    + ", ".join(posted)
                ),
                "remedy": readiness["remedy"],
            },
            status=400,
        )

    return web.json_response(get_routes().oauth_readiness())


async def handle_google_chat(request: Any) -> Any:
    """POST /api/google/chat."""

    from aiohttp import web

    body, error = await _json_body(request)
    if error is not None:
        return error
    try:
        res = await get_routes().service.async_chat(
            body.get("provider", "gemini"),
            body.get("prompt", ""),
            session_id=body.get("session_id", "default"),
            mode=body.get("mode", "simulated"),
        )
    except (ProviderUnavailable, ValueError) as exc:
        return _failure(exc)
    return web.json_response(res)


async def handle_google_grounded_search(request: Any) -> Any:
    """POST /api/google/grounded-search."""

    from aiohttp import web

    body, error = await _json_body(request)
    if error is not None:
        return error
    try:
        res = await get_routes().service.async_grounded_search(
            body.get("query", ""),
            session_id=body.get("session_id", "default"),
            mode=body.get("mode", "simulated"),
        )
    except (ProviderUnavailable, ValueError) as exc:
        return _failure(exc)
    return web.json_response(res)


async def handle_google_image_generate(request: Any) -> Any:
    """POST /api/google/image/generate."""

    from aiohttp import web

    body, error = await _json_body(request)
    if error is not None:
        return error
    try:
        res = await get_routes().service.async_generate_image(
            body.get("prompt", ""),
            style_preset=body.get("style_preset", "mono_teletext"),
            aspect_ratio=body.get("aspect_ratio", "1:1"),
            mode=body.get("mode", "simulated"),
        )
    except (ProviderUnavailable, ValueError) as exc:
        return _failure(exc)
    return web.json_response(res)


async def handle_google_code_execute(request: Any) -> Any:
    """POST /api/google/code/execute."""

    from aiohttp import web

    body, error = await _json_body(request)
    if error is not None:
        return error
    try:
        res = await get_routes().service.async_execute_notebook_cell(
            body.get("code", ""),
            language=body.get("language", "python"),
            mode=body.get("mode", "simulated"),
        )
    except (ProviderUnavailable, ValueError) as exc:
        return _failure(exc)
    return web.json_response(res)


async def handle_google_drive_preview(request: Any) -> Any:
    """POST /api/google/drive/preview — read-only collection preview."""

    from aiohttp import web

    body, error = await _json_body(request)
    if error is not None:
        return error
    try:
        res = get_routes().drive_preview(body.get("account", ""), body.get("vault_path"))
    except ValueError as exc:
        return _failure(exc)
    return web.json_response(res)


async def handle_google_drive_record(request: Any) -> Any:
    """POST /api/google/drive/record — local record; no Drive transfer."""

    from aiohttp import web

    body, error = await _json_body(request)
    if error is not None:
        return error
    try:
        res = get_routes().drive_record(
            body.get("account", ""),
            body.get("document_id", ""),
            body.get("content", ""),
            vault_path=body.get("vault_path"),
        )
    except ValueError as exc:
        return _failure(exc)
    return web.json_response(res)


async def handle_google_drive_status(request: Any) -> Any:
    """GET /api/google/drive/status — read-only."""

    from aiohttp import web

    try:
        res = get_routes().drive_status(request.query.get("account"))
    except ValueError as exc:
        return _failure(exc)
    return web.json_response(res)


async def handle_dreambeans_briefing(_request: Any) -> Any:
    """GET /api/google/dreambeans/briefing."""

    from aiohttp import web

    return web.json_response(get_routes().dreambean_briefing())


async def handle_dreambeans_briefing_post(request: Any) -> Any:
    """POST /api/google/dreambeans/briefing — synthesise a supplied snapshot."""

    from aiohttp import web

    body, error = await _json_body(request)
    if error is not None:
        return error
    snapshot = body.get("snapshot") if isinstance(body.get("snapshot"), dict) else body
    try:
        res = get_routes().dreambean_briefing(snapshot, date=body.get("date"))
    except ValueError as exc:
        return _failure(exc)
    return web.json_response(res)


def register_routes(app: Any) -> None:
    """Register Google bridge plugin routes on a uCore application."""

    from .office import open_office

    app["google_office_open"] = open_office
    app.router.add_get("/api/google/health", handle_google_health)
    app.router.add_get("/api/google/contract", handle_google_contract)
    app.router.add_get("/api/google/oauth/contract", handle_google_oauth_contract)
    app.router.add_post("/api/google/oauth/readiness", handle_google_oauth_readiness)
    app.router.add_post("/api/google/chat", handle_google_chat)
    app.router.add_post("/api/google/grounded-search", handle_google_grounded_search)
    app.router.add_post("/api/google/image/generate", handle_google_image_generate)
    app.router.add_post("/api/google/code/execute", handle_google_code_execute)
    app.router.add_get("/api/google/dreambeans/briefing", handle_dreambeans_briefing)
    app.router.add_post("/api/google/dreambeans/briefing", handle_dreambeans_briefing_post)
    app.router.add_post("/api/google/drive/preview", handle_google_drive_preview)
    app.router.add_post("/api/google/drive/record", handle_google_drive_record)
    app.router.add_get("/api/google/drive/status", handle_google_drive_status)
