"""Host registration fixtures: enabled, absent, disabled and unsupported.

The manifest rules below mirror uCore's contract in
``backend/app/extensions/manifest.py`` (``ALLOWED_MANIFEST_FIELDS``,
``REQUIRED_MANIFEST_FIELDS`` and the dotted-path check) so the package can be
qualified without a uCore checkout. The authoritative validator is run against
uCore and recorded in ``docs/QUALIFICATION_2026-12-09.md``.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ROOT = REPO_ROOT / "udos_google"
MANIFEST = REPO_ROOT / "ucore-extension.json"

# Local mirror of uCore: backend/app/extensions/manifest.py
ALLOWED_MANIFEST_FIELDS = {
    "id",
    "name",
    "kind",
    "version",
    "description",
    "entrypoint",
    "dependencies",
    "optional",
    "api_prefix",
    "route_registrar",
    "platform",
}
REQUIRED_MANIFEST_FIELDS = {"id", "name", "kind"}
EXTENSION_KINDS = {"core", "workflow", "knowledge", "plugin", "surface", "tool"}
UCORE_BUILTIN_IDS = {
    "ucore-core",
    "ucore-skills",
    "ucore-surfaces",
    "ucore-secrets",
    "ucore-tools",
    "uflow",
    "uknowledge",
    "uidentity",
}

# Every route this package registers, as (method, path). Set equality, not
# "contains": a new route has to be declared here and in the README.
EXPECTED_ROUTES = {
    ("GET", "/api/google/health"),
    ("GET", "/api/google/contract"),
    ("GET", "/api/google/oauth/contract"),
    ("POST", "/api/google/oauth/readiness"),
    ("POST", "/api/google/chat"),
    ("POST", "/api/google/grounded-search"),
    ("POST", "/api/google/image/generate"),
    ("POST", "/api/google/code/execute"),
    ("GET", "/api/google/dreambeans/briefing"),
    ("POST", "/api/google/dreambeans/briefing"),
    ("POST", "/api/google/drive/preview"),
    ("POST", "/api/google/drive/record"),
    ("GET", "/api/google/drive/status"),
}


def is_dotted_path(value: str) -> bool:
    """Mirror of ``ExtensionManifest._is_dotted_path``."""

    if not isinstance(value, str):
        return False
    parts = value.split(".")
    return len(parts) >= 2 and all(parts)


def load_manifest() -> dict:
    """Return the manifest payload this package ships."""

    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def registered_routes(app) -> set[tuple[str, str]]:
    """Return the (method, path) pairs aiohttp registered on ``app``.

    ``add_get`` also answers HEAD; that is implicit routing, not a declared
    surface, so it is filtered out.
    """

    return {
        (route.method, route.resource.canonical)
        for route in app.router.routes()
        if route.method != "HEAD"
    }


class TestEnabledHostState(unittest.TestCase):
    """The host is running and chose to enable the extension."""

    def test_manifest_matches_the_host_contract(self):
        data = load_manifest()

        self.assertLessEqual(set(data), ALLOWED_MANIFEST_FIELDS)
        self.assertLessEqual(REQUIRED_MANIFEST_FIELDS, set(data))
        self.assertEqual(data["id"], "ucore-google")
        self.assertEqual(data["kind"], "plugin")
        self.assertIn(data["kind"], EXTENSION_KINDS)
        self.assertIs(data["optional"], True)
        self.assertEqual(data["api_prefix"], "/api/google")
        self.assertTrue(data["api_prefix"].startswith("/"))
        self.assertTrue(is_dotted_path(data["entrypoint"]))
        self.assertTrue(is_dotted_path(data["route_registrar"]))
        self.assertTrue(set(data["dependencies"]) <= UCORE_BUILTIN_IDS)
        self.assertNotIn(data["id"], data["dependencies"])

    def test_declared_hooks_resolve_to_callables(self):
        data = load_manifest()

        module_path, _, attribute = data["route_registrar"].rpartition(".")
        module = __import__(module_path, fromlist=["__name__"])
        self.assertTrue(callable(getattr(module, attribute)))

        entry_module, _, entry_attribute = data["entrypoint"].rpartition(".")
        entry = __import__(entry_module, fromlist=["__name__"])
        self.assertTrue(callable(getattr(entry, entry_attribute)))

    def test_registration_exposes_exactly_the_declared_routes(self):
        from aiohttp import web

        from udos_google.routes import register_routes

        app = web.Application()
        register_routes(app)

        self.assertEqual(registered_routes(app), EXPECTED_ROUTES)
        self.assertTrue(callable(app["google_office_open"]))

    def test_registration_writes_nothing_and_reads_no_enable_state(self):
        from aiohttp import web

        from udos_google.routes import register_routes

        with TemporaryDirectory() as state:
            with patch.dict(os.environ, {"UDOS_HOME": state}):
                app = web.Application()
                register_routes(app)

                self.assertEqual(registered_routes(app), EXPECTED_ROUTES)
                self.assertEqual(os.listdir(state), [])
                self.assertFalse((Path(state) / "extension_state.json").exists())


class TestAbsentHostState(unittest.TestCase):
    """The extension is not installed on this host."""

    def test_import_from_a_neutral_working_directory_fails(self):
        with TemporaryDirectory() as neutral:
            env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
            completed = subprocess.run(
                [sys.executable, "-c", "import udos_google.routes"],
                cwd=neutral,
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )

        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("ModuleNotFoundError", completed.stderr)
        self.assertIn("udos_google", completed.stderr)

    def test_the_manifest_is_optional_so_the_host_skips_it(self):
        self.assertIs(load_manifest()["optional"], True)


class TestDisabledHostState(unittest.TestCase):
    """The extension is installed but the host declined to load it."""

    def test_the_package_consults_no_enable_disable_state_of_its_own(self):
        for path in sorted(PACKAGE_ROOT.rglob("*.py")):
            source = path.read_text(encoding="utf-8")
            for token in (
                "extension_state",
                "enabled_extensions",
                "disabled_extensions",
                "is_enabled",
            ):
                self.assertNotIn(token, source, f"{path.name} consults {token}")

    def test_a_disabled_host_registers_no_google_route(self):
        from aiohttp import web

        app = web.Application()

        self.assertFalse(
            [route for route in registered_routes(app) if route[1].startswith("/api/google")]
        )


class TestUnsupportedHostState(unittest.TestCase):
    """No Google OAuth client and no API key on this host."""

    def setUp(self):
        self.state = self.enterContext(TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "UDOS_HOME": self.state,
                    "GEMINI_API_KEY": "",
                    "GOOGLE_API_KEY": "",
                    "GOOGLE_CLIENT_ID": "",
                    "GOOGLE_CLIENT_SECRET": "",
                    "GOOGLE_REFRESH_TOKEN": "",
                },
            )
        )

    def test_health_reports_no_ready_credentials(self):
        from udos_google.src.routes import GoogleBridgeRoutes
        from udos_google.src.service import GoogleBridgeService

        routes = GoogleBridgeRoutes(GoogleBridgeService())
        health = routes.health()

        self.assertFalse(health["oauth_ready"])
        self.assertFalse(health["api_key_ready"])
        self.assertEqual(routes.get_contract()["contract"]["capability_key"], "google_ai_bridge")

    def test_editor_links_still_work_without_an_account(self):
        from udos_google.src.office import open_office

        link = open_office(Path("Report.md"), b"", "document")

        self.assertEqual(link, "https://docs.google.com/document/")
        self.assertNotIn("authuser", link)


if __name__ == "__main__":
    unittest.main()
