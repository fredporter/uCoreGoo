"""Provider availability: every surface has a state, and live paths fail loudly."""

from __future__ import annotations

import asyncio
import json
import os
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch

from udos_google.src.capabilities import (
    IMPLEMENTED,
    SIMULATED,
    STATES,
    SURFACES,
    ProviderUnavailable,
    build_inventory,
)
from udos_google.src.routes import GoogleBridgeRoutes, _failure
from udos_google.src.service import GoogleBridgeService

NO_CREDENTIALS = {
    "GEMINI_API_KEY": "",
    "GOOGLE_API_KEY": "",
    "GOOGLE_CLIENT_ID": "",
    "GOOGLE_CLIENT_SECRET": "",
    "GOOGLE_REFRESH_TOKEN": "",
}


class CredentialFreeCase(unittest.TestCase):
    """A host with no Google OAuth client and no API key."""

    def setUp(self):
        self.state = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {"UDOS_HOME": self.state, **NO_CREDENTIALS}))


class TestCapabilityInventory(CredentialFreeCase):
    def test_every_surface_has_a_state_reason_and_remedy(self):
        inventory = build_inventory(api_key_ready=False)

        self.assertEqual(set(inventory), set(SURFACES))
        for name, capability in inventory.items():
            self.assertEqual(capability["surface"], name)
            self.assertIn(capability["state"], STATES)
            self.assertTrue(capability["reason"], f"{name} has no reason")
            if capability["state"] != IMPLEMENTED:
                self.assertTrue(capability["remedy"], f"{name} has no remedy")

    def test_without_a_key_model_surfaces_are_simulated(self):
        inventory = build_inventory(api_key_ready=False)

        for surface in ("chat_gemini", "grounded_search", "image", "notebook"):
            self.assertEqual(inventory[surface]["state"], SIMULATED, surface)
        self.assertEqual(inventory["chat_gems"]["state"], SIMULATED)
        self.assertEqual(inventory["drive"]["state"], IMPLEMENTED)
        self.assertEqual(inventory["editor_links"]["state"], IMPLEMENTED)

    def test_with_a_key_model_surfaces_become_implemented(self):
        inventory = build_inventory(api_key_ready=True)

        for surface in ("chat_gemini", "grounded_search", "image", "notebook"):
            self.assertEqual(inventory[surface]["state"], IMPLEMENTED, surface)
        # Gems has no public API, so a key cannot make it live.
        self.assertEqual(inventory["chat_gems"]["state"], SIMULATED)

    def test_health_reports_the_inventory_not_a_bare_ok(self):
        routes = GoogleBridgeRoutes(GoogleBridgeService())

        health = routes.health()
        self.assertEqual(health["status"], "degraded")
        self.assertFalse(health["api_key_ready"])
        self.assertFalse(health["oauth_ready"])
        self.assertEqual(health["oauth"], "delegated")
        self.assertEqual(health["delegated_to"], "uCore Connections")
        self.assertEqual(health["capabilities"], build_inventory(api_key_ready=False))
        self.assertEqual(
            health["live_surfaces"],
            sorted(
                name for name, cap in health["capabilities"].items() if cap["state"] == IMPLEMENTED
            ),
        )

    def test_a_key_marks_the_host_ok(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}):
            routes = GoogleBridgeRoutes(GoogleBridgeService())
            health = routes.health()

        self.assertEqual(health["status"], "ok")
        self.assertTrue(health["api_key_ready"])
        self.assertEqual(health["capabilities"], build_inventory(api_key_ready=True))


class TestProviderUnavailable(CredentialFreeCase):
    def test_sync_live_without_a_key_is_unavailable(self):
        service = GoogleBridgeService()

        for call in (
            lambda: service.chat_message("gemini", "hello", mode="live"),
            lambda: service.grounded_search("hello", mode="live"),
            lambda: service.generate_image("hello", mode="live"),
            lambda: service.execute_notebook_cell("1 + 1", mode="live"),
        ):
            with self.assertRaises(ProviderUnavailable) as caught:
                call()
            payload = caught.exception.as_dict()
            self.assertEqual(payload["status"], "unavailable")
            self.assertEqual(payload["code"], "provider_unconfigured")
            self.assertTrue(payload["provider"])
            self.assertTrue(payload["remedy"])

    def test_async_live_without_a_key_is_unavailable(self):
        service = GoogleBridgeService()

        for coroutine in (
            service.async_chat("gemini", "hello", mode="live"),
            service.async_grounded_search("hello", mode="live"),
            service.async_generate_image("hello", mode="live"),
            service.async_execute_notebook_cell("1 + 1", mode="live"),
        ):
            with self.assertRaises(ProviderUnavailable):
                asyncio.run(coroutine)

    def test_gems_has_no_live_path_even_with_a_key(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}):
            service = GoogleBridgeService()
            with self.assertRaises(ProviderUnavailable) as caught:
                service.chat_message("gems", "hello", mode="live")

        self.assertIn("no public API", caught.exception.remedy)

    def test_unknown_mode_and_provider_are_value_errors(self):
        service = GoogleBridgeService()

        with self.assertRaises(ValueError):
            service.chat_message("gemini", "hello", mode="fast")
        with self.assertRaises(ValueError):
            service.chat_message("unknown", "hello")
        with self.assertRaises(ValueError):
            service.generate_image("hello", style_preset="not-a-preset")


class TestFailureMapping(unittest.TestCase):
    """A server fault is never reported as a client fault."""

    def test_a_value_error_is_the_only_400(self):
        response = _failure(ValueError("unknown provider: nope"))

        self.assertEqual(response.status, 400)
        self.assertEqual(json.loads(response.body)["code"], "invalid_request")

    def test_provider_unavailable_is_409(self):
        response = _failure(ProviderUnavailable("gemini", "Provide GEMINI_API_KEY"))

        self.assertEqual(response.status, 409)
        self.assertEqual(json.loads(response.body)["code"], "provider_unconfigured")

    def test_an_unexpected_exception_is_never_mapped_to_400(self):
        for defect in (
            RuntimeError("internal fault"),
            KeyError("missing"),
            ZeroDivisionError("boom"),
        ):
            with self.assertRaises(type(defect)):
                _failure(defect)


class TestHttpErrorContract(unittest.IsolatedAsyncioTestCase):
    """The HTTP contract uCore and uCodePlus consume."""

    async def asyncSetUp(self):
        from aiohttp import web
        from aiohttp.test_utils import TestClient, TestServer

        from udos_google.routes import register_routes

        self.state = TemporaryDirectory()
        self.env = patch.dict(os.environ, {"UDOS_HOME": self.state.name, **NO_CREDENTIALS})
        self.env.start()

        app = web.Application()
        register_routes(app)
        self.client = TestClient(TestServer(app))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()
        self.env.stop()
        self.state.cleanup()

    async def test_live_chat_without_a_key_is_409(self):
        async with self.client.post(
            "/api/google/chat", json={"provider": "gemini", "prompt": "hi", "mode": "live"}
        ) as response:
            body = await response.json()

        self.assertEqual(response.status, 409)
        self.assertEqual(body["status"], "unavailable")
        self.assertEqual(body["code"], "provider_unconfigured")
        self.assertEqual(body["provider"], "gemini")
        self.assertTrue(body["remedy"])

    async def test_unknown_provider_is_400_not_500(self):
        async with self.client.post(
            "/api/google/chat", json={"provider": "nope", "prompt": "hi"}
        ) as response:
            body = await response.json()

        self.assertEqual(response.status, 400)
        self.assertEqual(body["code"], "invalid_request")

    async def test_an_unexpected_failure_is_500_not_a_client_error(self):
        from udos_google.src.routes import get_routes

        with self.assertLogs(level="ERROR") as logged:
            with patch.object(
                get_routes().service,
                "async_chat",
                side_effect=RuntimeError("internal fault"),
            ):
                async with self.client.post(
                    "/api/google/chat", json={"provider": "gemini", "prompt": "hi"}
                ) as response:
                    text = await response.text()

        self.assertEqual(response.status, 500)
        self.assertNotIn("invalid_request", text)
        # The failure is reported as a server fault, not silently swallowed.
        self.assertTrue(any("internal fault" in entry for entry in logged.output))

    async def test_live_search_and_image_without_a_key_are_409(self):
        for path, payload in (
            ("/api/google/grounded-search", {"query": "hi", "mode": "live"}),
            ("/api/google/image/generate", {"prompt": "hi", "mode": "live"}),
            ("/api/google/code/execute", {"code": "1 + 1", "mode": "live"}),
        ):
            async with self.client.post(path, json=payload) as response:
                body = await response.json()
            self.assertEqual(response.status, 409, path)
            self.assertEqual(body["code"], "provider_unconfigured", path)

    async def test_simulated_chat_keeps_the_consumed_fields(self):
        async with self.client.post(
            "/api/google/chat", json={"provider": "gemini", "prompt": "hi", "session_id": "s"}
        ) as response:
            body = await response.json()

        self.assertEqual(response.status, 200)
        self.assertEqual(body["status"], "success")
        self.assertTrue(body["simulated"])
        self.assertEqual(body["mode"], "simulated")
        for field in ("provider", "session_id", "reply", "turns"):
            self.assertIn(field, body)

    async def test_simulated_search_and_image_keep_the_consumed_fields(self):
        async with self.client.post(
            "/api/google/grounded-search", json={"query": "hi"}
        ) as response:
            search = await response.json()
        self.assertEqual(response.status, 200)
        self.assertEqual(search["status"], "success")
        self.assertEqual(search["citations"], [])
        self.assertIn("summary", search)

        async with self.client.post(
            "/api/google/image/generate", json={"prompt": "hi", "style_preset": "mono_chrome"}
        ) as response:
            image = await response.json()
        self.assertEqual(response.status, 200)
        self.assertEqual(image["status"], "success")
        self.assertTrue(image["asset_id"])
        self.assertEqual(image["style_preset"], "mono_chrome")

    async def test_unknown_style_preset_is_400(self):
        async with self.client.post(
            "/api/google/image/generate", json={"prompt": "hi", "style_preset": "nope"}
        ) as response:
            body = await response.json()

        self.assertEqual(response.status, 400)
        self.assertEqual(body["code"], "invalid_request")

    async def test_simulated_code_execution_keeps_the_consumed_fields(self):
        async with self.client.post(
            "/api/google/code/execute", json={"code": "print(1)", "language": "python"}
        ) as response:
            body = await response.json()

        self.assertEqual(response.status, 200)
        self.assertEqual(body["status"], "success")
        self.assertIn("output", body)
        self.assertIn("outcome", body)

    async def test_oauth_readiness_is_delegated_and_rejects_posted_secrets(self):
        async with self.client.post("/api/google/oauth/readiness", json={}) as response:
            delegated = await response.json()
        self.assertEqual(response.status, 200)
        self.assertEqual(delegated["status"], "delegated")
        self.assertFalse(delegated["ready"])
        self.assertEqual(delegated["delegated_to"], "uCore Connections")

        async with self.client.post(
            "/api/google/oauth/readiness", json={"GOOGLE_REFRESH_TOKEN": "not-ours"}
        ) as response:
            rejected = await response.json()
        self.assertEqual(response.status, 400)
        self.assertEqual(rejected["code"], "secrets_not_accepted")
        self.assertNotIn("not-ours", str(rejected))

    async def test_health_and_contract_are_200_with_the_inventory(self):
        async with self.client.get("/api/google/health") as response:
            health = await response.json()
        self.assertEqual(response.status, 200)
        self.assertEqual(health["status"], "degraded")
        self.assertEqual(set(health["capabilities"]), set(SURFACES))

        async with self.client.get("/api/google/contract") as response:
            contract = await response.json()
        self.assertEqual(response.status, 200)
        self.assertEqual(contract["contract"]["token_ownership"], "ucore_secret_store")
        self.assertNotIn("drive.file", str(contract))


if __name__ == "__main__":
    unittest.main()
