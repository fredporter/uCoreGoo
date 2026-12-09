"""DreamBeans: deterministic synthesis, account isolation, retry and receipts."""

from __future__ import annotations

import copy
import inspect
import json
import os
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch

from udos_google.src import dreambeans
from udos_google.src.dreambeans import build_briefing, snapshot_digest
from udos_google.src.routes import GoogleBridgeRoutes
from udos_google.src.service import GoogleBridgeService

SNAPSHOT = {
    "date": "2026-12-09",
    "timezone": "Europe/London",
    "profile": "work",
    "accounts": [
        {
            "provider": "google",
            "account": "work@example.com",
            "kind": "calendar",
            "records": [
                {
                    "remote_id": "evt-1",
                    "title": "Standup",
                    "date": "2026-12-09",
                    "start": "09:00",
                },
                {
                    "remote_id": "evt-2",
                    "title": "Planning",
                    "date": "2026-12-10",
                    "start": "10:00",
                },
            ],
        },
        {
            "provider": "google",
            "account": "work@example.com",
            "kind": "mail",
            "records": [
                {
                    "remote_id": "msg-1",
                    "subject": "Invoice",
                    "from": "billing@example.com",
                    "unread": True,
                }
            ],
        },
    ],
    "goals": ["Ship the qualification doc"],
}


class TestDreamBeansBriefing(unittest.TestCase):
    def setUp(self):
        self.state = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {"UDOS_HOME": self.state}))

    def test_get_asks_for_a_snapshot_instead_of_inventing_one(self):
        routes = GoogleBridgeRoutes(GoogleBridgeService())

        answer = routes.dreambean_briefing()

        self.assertEqual(answer["status"], "needs_snapshot")
        self.assertTrue(answer["remedy"])
        self.assertEqual(answer["briefing"], {"today": [], "next": [], "watch": []})
        self.assertNotIn("Complete offline document production milestone", json.dumps(answer))
        self.assertNotIn("Review daily priorities", json.dumps(answer))
        self.assertEqual(answer["local_state"], "not_persisted")
        self.assertEqual(answer["remote_state"], "not_applicable")

    def test_briefing_is_byte_identical_on_retry(self):
        first = build_briefing(copy.deepcopy(SNAPSHOT))
        second = build_briefing(copy.deepcopy(SNAPSHOT))

        self.assertEqual(json.dumps(first, sort_keys=True), json.dumps(second, sort_keys=True))
        self.assertEqual(first["receipt"]["snapshot_digest"], second["receipt"]["snapshot_digest"])
        self.assertEqual(first["receipt"]["snapshot_digest"], snapshot_digest(SNAPSHOT))

    def test_a_reordered_snapshot_yields_the_same_digest_and_briefing(self):
        reordered = copy.deepcopy(SNAPSHOT)
        reordered["accounts"].reverse()
        for entry in reordered["accounts"]:
            entry["records"].reverse()

        self.assertNotEqual(reordered, SNAPSHOT)  # the order really did change
        reordered_briefing = build_briefing(reordered)
        original_briefing = build_briefing(SNAPSHOT)

        self.assertEqual(
            reordered_briefing["receipt"]["snapshot_digest"],
            original_briefing["receipt"]["snapshot_digest"],
        )
        self.assertEqual(
            json.dumps(reordered_briefing, sort_keys=True),
            json.dumps(original_briefing, sort_keys=True),
        )

    def test_goal_order_does_not_change_the_digest(self):
        first = copy.deepcopy(SNAPSHOT)
        first["goals"] = ["Ship the qualification doc", "Review the drive boundary"]
        second = copy.deepcopy(first)
        second["goals"] = list(reversed(first["goals"]))

        self.assertEqual(snapshot_digest(first), snapshot_digest(second))
        self.assertEqual(
            build_briefing(first)["briefing"], build_briefing(second)["briefing"]
        )

    def test_different_content_still_changes_the_digest(self):
        changed = copy.deepcopy(SNAPSHOT)
        changed["accounts"][0]["records"][0]["title"] = "Retro"

        self.assertNotEqual(snapshot_digest(changed), snapshot_digest(SNAPSHOT))

    def test_the_snapshot_date_chooses_the_bucket(self):
        briefing = build_briefing(SNAPSHOT)

        self.assertEqual(
            [item["text"] for item in briefing["briefing"]["today"]],
            ["Ship the qualification doc", "09:00 Standup"],
        )
        self.assertEqual([item["text"] for item in briefing["briefing"]["next"]], ["10:00 Planning"])
        self.assertEqual(
            [item["text"] for item in briefing["briefing"]["watch"]],
            ["Invoice — billing@example.com"],
        )
        self.assertEqual(briefing["item_count"], 4)

    def test_two_accounts_never_merge_the_same_remote_id(self):
        snapshot = {
            "date": "2026-12-09",
            "profile": "work",
            "accounts": [
                {
                    "provider": "google",
                    "account": "one@example.com",
                    "kind": "calendar",
                    "records": [{"remote_id": "evt-1", "title": "Standup", "start": "09:00"}],
                },
                {
                    "provider": "google",
                    "account": "two@example.com",
                    "kind": "calendar",
                    "records": [{"remote_id": "evt-1", "title": "Standup", "start": "09:00"}],
                },
            ],
        }

        items = build_briefing(snapshot)["briefing"]["today"]

        self.assertEqual(len(items), 2)
        self.assertEqual(
            sorted(item["provenance"]["account"] for item in items),
            ["one@example.com", "two@example.com"],
        )
        self.assertEqual({item["duplicates"] for item in items}, {1})

    def test_a_duplicate_within_one_account_counts_once(self):
        snapshot = copy.deepcopy(SNAPSHOT)
        record = snapshot["accounts"][0]["records"][0]
        snapshot["accounts"][0]["records"].append(dict(record))

        items = build_briefing(snapshot)["briefing"]["today"]

        standups = [item for item in items if item["text"] == "09:00 Standup"]
        self.assertEqual(len(standups), 1)
        self.assertEqual(standups[0]["duplicates"], 2)

    def test_every_item_carries_provenance(self):
        briefing = build_briefing(SNAPSHOT)

        for bucket in ("today", "next", "watch"):
            for item in briefing["briefing"][bucket]:
                provenance = item["provenance"]
                self.assertEqual(set(provenance), {"provider", "account", "kind", "remote_id"})
                self.assertTrue(provenance["account"])
                self.assertTrue(provenance["remote_id"])

    def test_local_and_remote_state_never_claim_a_sync(self):
        briefing = build_briefing(SNAPSHOT)
        text = json.dumps(briefing).lower()

        self.assertEqual(briefing["local_state"], "not_persisted")
        self.assertEqual(briefing["remote_state"], "not_applicable")
        self.assertNotIn("pending", text)
        self.assertNotIn("synced", text)

    def test_receipt_is_metadata_only(self):
        briefing = build_briefing(SNAPSHOT)

        receipt = briefing["receipt"]
        self.assertEqual(receipt["schema"], "dreambeans.briefing/1")
        self.assertEqual(receipt["item_count"], briefing["item_count"])
        self.assertEqual(receipt["profile"], "work")
        self.assertTrue(receipt["snapshot_digest"].startswith("sha256:"))
        for key in ("task", "tasks", "task_id", "run_id"):
            self.assertNotIn(key, briefing)

    def test_a_snapshot_without_a_date_is_rejected(self):
        with self.assertRaises(ValueError):
            build_briefing({"profile": "work", "accounts": []})

    def test_the_module_performs_no_io_and_no_network(self):
        source = inspect.getsource(dreambeans)

        for forbidden in (
            "import socket",
            "import urllib",
            "import http",
            "import requests",
            "import aiohttp",
            "import pathlib",
            "from pathlib",
            "open(",
            "os.environ",
        ):
            self.assertNotIn(forbidden, source, f"dreambeans.py contains {forbidden}")

        build_briefing(SNAPSHOT)
        self.assertEqual(os.listdir(self.state), [])


class TestDreamBeansRoutes(unittest.IsolatedAsyncioTestCase):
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

    async def test_get_briefing_is_200_with_needs_snapshot(self):
        async with self.client.get("/api/google/dreambeans/briefing") as response:
            body = await response.json()

        self.assertEqual(response.status, 200)
        self.assertEqual(body["status"], "needs_snapshot")
        self.assertEqual(body["briefing"], {"today": [], "next": [], "watch": []})

    async def test_post_briefing_synthesises_the_snapshot(self):
        async with self.client.post(
            "/api/google/dreambeans/briefing", json={"snapshot": SNAPSHOT}
        ) as response:
            body = await response.json()

        self.assertEqual(response.status, 200)
        self.assertEqual(body["status"], "success")
        self.assertEqual(body["item_count"], 4)
        self.assertEqual(body["receipt"]["snapshot_digest"], snapshot_digest(SNAPSHOT))

    async def test_post_briefing_without_a_date_is_400(self):
        async with self.client.post(
            "/api/google/dreambeans/briefing", json={"snapshot": {"accounts": []}}
        ) as response:
            body = await response.json()

        self.assertEqual(response.status, 400)
        self.assertEqual(body["code"], "invalid_request")


if __name__ == "__main__":
    unittest.main()
