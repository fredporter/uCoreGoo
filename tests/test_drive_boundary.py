"""Drive/Vault boundary: account scope, revisions, preview, disconnect, no network."""

from __future__ import annotations

import inspect
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from udos_google.src import drive as drive_module
from udos_google.src.capabilities import build_inventory
from udos_google.src.contracts import default_google_contract
from udos_google.src.drive import DriveRecordStore, default_vault_root
from udos_google.src.routes import GoogleBridgeRoutes
from udos_google.src.service import GoogleBridgeService


class TestDriveRecordStore(unittest.TestCase):
    def setUp(self):
        self.state = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {"UDOS_HOME": self.state}))
        self.store = DriveRecordStore(Path(self.state) / "records.json")

    def test_records_are_scoped_by_account(self):
        one = self.store.record("one@example.com", "note.md", "first")
        two = self.store.record("two@example.com", "note.md", "first")

        self.assertEqual(one["record"]["revision"], 1)
        self.assertEqual(two["record"]["revision"], 1)
        self.assertNotEqual(one["record"]["account"], two["record"]["account"])
        self.assertEqual(self.store.status()["count"], 2)
        self.assertEqual(self.store.get("one@example.com", "note.md")["checksum"], one["record"]["checksum"])
        self.assertIsNone(self.store.get("three@example.com", "note.md"))
        self.assertEqual(self.store.status("two@example.com")["count"], 1)

    def test_the_revision_only_moves_when_the_content_changes(self):
        first = self.store.record("one@example.com", "note.md", "first")
        retry = self.store.record("one@example.com", "note.md", "first")
        changed = self.store.record("one@example.com", "note.md", "second")

        self.assertTrue(first["changed"])
        self.assertFalse(retry["changed"])
        self.assertEqual(retry["record"]["revision"], 1)
        self.assertTrue(changed["changed"])
        self.assertEqual(changed["record"]["revision"], 2)
        self.assertNotEqual(
            retry["record"]["checksum"],
            changed["record"]["checksum"],
        )

    def test_an_account_is_required(self):
        with self.assertRaises(ValueError):
            self.store.record("", "note.md", "first")
        with self.assertRaises(ValueError):
            self.store.preview("")
        with self.assertRaises(ValueError):
            self.store.disconnect("")

    def test_state_vocabulary_never_claims_a_remote_copy(self):
        payload = self.store.record("one@example.com", "note.md", "first")
        status = self.store.status()

        self.assertEqual(payload["local_state"], "recorded")
        self.assertEqual(payload["remote_state"], "not_attempted")
        for value in (payload, status):
            text = json.dumps(value).lower()
            self.assertNotIn("pending", text)
            self.assertNotIn("synced", text)
            self.assertNotIn("remote_upload", text)

    def test_status_is_read_only(self):
        store_path = self.store.path

        status = self.store.status()

        self.assertEqual(status["status"], "success")
        self.assertEqual(status["count"], 0)
        self.assertFalse(store_path.exists())
        self.assertEqual(os.listdir(self.state), [])

    def test_records_persist_under_udos_home(self):
        self.store.record("one@example.com", "note.md", "first")

        self.assertTrue(self.store.path.exists())
        payload = json.loads(self.store.path.read_text(encoding="utf-8"))
        self.assertEqual(payload["schema"], "google.drive_records/1")
        reloaded = DriveRecordStore(self.store.path)
        self.assertEqual(reloaded.status()["count"], 1)

    def test_disconnect_touches_no_credential_store(self):
        self.store.record("one@example.com", "note.md", "first")

        answer = self.store.disconnect("one@example.com")

        self.assertEqual(answer["status"], "noop")
        self.assertFalse(answer["credentials_touched"])
        self.assertEqual(answer["records_retained"], 1)
        self.assertTrue(answer["remedy"])
        self.assertEqual(sorted(os.listdir(self.state)), ["records.json"])


class TestCollectionPreview(unittest.TestCase):
    def setUp(self):
        self.state = self.enterContext(TemporaryDirectory())
        self.vault = Path(self.state) / "Vault"
        self.vault.mkdir()
        (self.vault / "note.md").write_text("# Note\n", encoding="utf-8")
        (self.vault / "config.yaml").write_text("theme: mono\n", encoding="utf-8")
        self.store = DriveRecordStore(Path(self.state) / "records.json")

    def test_preview_is_read_only_and_reports_actions(self):
        before = sorted(os.listdir(self.vault))

        first = self.store.preview("one@example.com", self.vault)
        self.assertEqual(first["status"], "success")
        self.assertEqual(first["counts"], {"new": 2, "changed": 0, "unchanged": 0})
        self.assertEqual(first["remote_state"], "not_attempted")
        self.assertEqual(sorted(os.listdir(self.vault)), before)
        self.assertFalse(self.store.path.exists())

        self.store.record("one@example.com", "note.md", "# Note\n")
        second = self.store.preview("one@example.com", self.vault)
        self.assertEqual(second["counts"], {"new": 1, "changed": 0, "unchanged": 1})

        (self.vault / "note.md").write_text("# Note changed\n", encoding="utf-8")
        third = self.store.preview("one@example.com", self.vault)
        self.assertEqual(third["counts"], {"new": 1, "changed": 1, "unchanged": 0})
        actions = {action["document_id"]: action for action in third["actions"]}
        self.assertEqual(actions["note.md"]["action"], "changed")
        self.assertEqual(actions["note.md"]["revision"], 2)

    def test_preview_is_account_scoped(self):
        self.store.record("one@example.com", "note.md", "# Note\n")

        one = self.store.preview("one@example.com", self.vault)
        two = self.store.preview("two@example.com", self.vault)

        self.assertEqual(one["counts"]["unchanged"], 1)
        self.assertEqual(two["counts"], {"new": 2, "changed": 0, "unchanged": 0})

    def test_a_missing_collection_is_skipped_not_invented(self):
        answer = self.store.preview("one@example.com", Path(self.state) / "absent")

        self.assertEqual(answer["status"], "skipped")
        self.assertEqual(answer["reason"], "directory_not_found")
        self.assertEqual(answer["count"], 0)

    def test_the_default_root_is_the_documents_vault(self):
        home = Path(self.state) / "home"
        with patch.dict(os.environ, {"HOME": str(home)}):
            self.assertEqual(default_vault_root(), home / "Documents" / "Vault")
            answer = self.store.preview("one@example.com")

        self.assertEqual(answer["status"], "skipped")
        self.assertEqual(answer["path"], str(home / "Documents" / "Vault"))


class TestDriveBoundaryContract(unittest.TestCase):
    def test_no_advertised_scope_covers_drive(self):
        contract = default_google_contract()

        self.assertNotIn("https://www.googleapis.com/auth/drive.file", contract.oauth_scopes)
        self.assertFalse(any("drive" in scope for scope in contract.oauth_scopes))
        drive_capability = build_inventory(api_key_ready=True)["drive"]
        self.assertEqual(drive_capability["state"], "implemented")
        self.assertIn("remote", drive_capability["reason"].lower())

    def test_the_store_cannot_make_network_calls(self):
        source = inspect.getsource(drive_module)

        for forbidden in ("aiohttp", "socket", "urllib", "requests", "https://"):
            self.assertNotIn(forbidden, source, f"drive.py contains {forbidden}")

        with TemporaryDirectory() as state:
            store = DriveRecordStore(Path(state) / "records.json")
            with patch("socket.create_connection", side_effect=AssertionError("network")):
                store.record("one@example.com", "note.md", "first")
                store.preview("one@example.com", Path(state))
                store.status()
                store.disconnect("one@example.com")

    def test_health_creates_no_state_directory(self):
        with TemporaryDirectory() as state:
            with patch.dict(os.environ, {"UDOS_HOME": state}):
                routes = GoogleBridgeRoutes(GoogleBridgeService())
                routes.health()
                self.assertEqual(routes.drive_status()["count"], 0)
                self.assertEqual(os.listdir(state), [])


class TestDriveRoutes(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from aiohttp import web
        from aiohttp.test_utils import TestClient, TestServer

        from udos_google.routes import register_routes

        self.state = TemporaryDirectory()
        self.env = patch.dict(os.environ, {"UDOS_HOME": self.state.name})
        self.env.start()

        app = web.Application()
        register_routes(app)
        self.client = TestClient(TestServer(app))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()
        self.env.stop()
        self.state.cleanup()

    async def test_record_preview_and_status_over_http(self):
        async with self.client.post(
            "/api/google/drive/record",
            json={"account": "one@example.com", "document_id": "note.md", "content": "first"},
        ) as response:
            recorded = await response.json()
        self.assertEqual(response.status, 200)
        self.assertEqual(recorded["local_state"], "recorded")
        self.assertEqual(recorded["remote_state"], "not_attempted")

        async with self.client.get("/api/google/drive/status") as response:
            status = await response.json()
        self.assertEqual(response.status, 200)
        self.assertEqual(status["count"], 1)
        self.assertEqual(status["accounts"], ["one@example.com"])

        async with self.client.post(
            "/api/google/drive/preview", json={"account": "one@example.com"}
        ) as response:
            preview = await response.json()
        self.assertEqual(response.status, 200)
        self.assertEqual(preview["remote_state"], "not_attempted")

    async def test_drive_without_an_account_is_400(self):
        for path, payload in (
            ("/api/google/drive/preview", {}),
            ("/api/google/drive/record", {"document_id": "note.md", "content": "x"}),
        ):
            async with self.client.post(path, json=payload) as response:
                body = await response.json()
            self.assertEqual(response.status, 400, path)
            self.assertEqual(body["code"], "invalid_request", path)

    async def test_only_the_local_boundary_is_registered(self):
        paths = {
            route.resource.canonical for route in self.client.server.app.router.routes()
        }

        self.assertEqual(
            {path for path in paths if path.startswith("/api/google/drive")},
            {
                "/api/google/drive/preview",
                "/api/google/drive/record",
                "/api/google/drive/status",
            },
        )


if __name__ == "__main__":
    unittest.main()
