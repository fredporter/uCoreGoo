from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from udos_google.src.contracts import default_google_contract
from udos_google.src.routes import GoogleBridgeRoutes
from udos_google.src.service import GoogleBridgeService


class TestGoogleBridge(unittest.TestCase):
    def setUp(self):
        state = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict("os.environ", {"UDOS_HOME": state}))

    def test_contract_and_health(self):
        contract = default_google_contract()
        self.assertEqual(contract.capability_key, "google_ai_bridge")
        self.assertEqual(contract.token_ownership, "ucore_secret_store")
        self.assertEqual(contract.delegated_to, "uCore Connections")
        self.assertIn("gemini", contract.chat_targets)
        self.assertNotIn("https://www.googleapis.com/auth/drive.file", contract.oauth_scopes)

        routes = GoogleBridgeRoutes(GoogleBridgeService(contract))
        health = routes.health()
        self.assertEqual(health["status"], "degraded")
        self.assertIn(health["capabilities"]["chat_gemini"]["state"], ("simulated", "implemented"))
        self.assertEqual(routes.get_contract()["contract"]["capability_key"], "google_ai_bridge")
        self.assertFalse(health["oauth_ready"])

    def test_oauth_readiness_is_delegated_to_ucore(self):
        routes = GoogleBridgeRoutes(GoogleBridgeService())

        readiness = routes.oauth_readiness()
        self.assertEqual(readiness["status"], "delegated")
        self.assertFalse(readiness["ready"])
        self.assertEqual(readiness["delegated_to"], "uCore Connections")
        self.assertTrue(readiness["remedy"])

        oauth_contract = routes.oauth_contract()
        self.assertTrue(oauth_contract["pkce_required"])
        self.assertIn("https://oauth2.googleapis.com/token", oauth_contract["oauth_endpoints"])
        self.assertNotIn(
            "https://www.googleapis.com/auth/drive.file", oauth_contract["oauth_scopes"]
        )

    def test_chat_and_sync_thin_slice(self):
        routes = GoogleBridgeRoutes(GoogleBridgeService())
        chat_one = routes.chat("gemini", "hello", session_id="s1")
        chat_two = routes.chat("gems", "next", session_id="s1")
        sync_one = routes.sync_drive("doc-1", "first", vault_path="vault://docs/doc-1.md")
        sync_two = routes.sync_drive("doc-1", "second", vault_path="vault://docs/doc-1.md")

        self.assertEqual(chat_one["status"], "success")
        self.assertTrue(chat_one["simulated"])
        self.assertEqual(chat_one["mode"], "simulated")
        self.assertEqual(chat_one["provider"], "gemini")
        self.assertEqual(chat_one["session_id"], "s1")
        self.assertEqual(chat_one["turns"], 2)

        self.assertEqual(chat_two["status"], "success")
        self.assertTrue(chat_two["simulated"])
        self.assertEqual(chat_two["provider"], "gems")
        self.assertEqual(chat_two["session_id"], "s1")
        self.assertEqual(chat_two["turns"], 4)

        self.assertEqual(sync_one["status"], "locally_recorded")
        self.assertEqual(sync_one["remote_upload"], "pending")
        self.assertEqual(sync_one["record"]["mode"], "thin_mirror")
        self.assertEqual(sync_one["record"]["revision"], 1)

        self.assertEqual(sync_two["status"], "locally_recorded")
        self.assertEqual(sync_two["remote_upload"], "pending")
        self.assertEqual(sync_two["record"]["revision"], 2)
        self.assertNotEqual(sync_one["record"]["checksum"], sync_two["record"]["checksum"])

        listed = routes.list_drive_records()
        self.assertEqual(listed["status"], "success")
        self.assertEqual(listed["count"], 1)

        fetched = routes.get_drive_record("doc-1")
        self.assertEqual(fetched["status"], "success")
        self.assertEqual(fetched["record"]["revision"], 2)

        missing = routes.get_drive_record("missing")
        self.assertEqual(missing["status"], "missing")

    def test_api_key_and_advanced_routes(self):
        routes = GoogleBridgeRoutes(GoogleBridgeService())

        # Test API key readiness
        api_ready = routes.service.api_key_readiness({"GEMINI_API_KEY": "fake-key"})
        self.assertTrue(api_ready["ready"])
        self.assertEqual(api_ready["key_source"], "provided")

        # Test Grounded Search: simulated payload, no fabricated citation
        search_res = routes.grounded_search("WebAssembly in Rust", session_id="s_grounded")
        self.assertEqual(search_res["status"], "success")
        self.assertTrue(search_res["simulated"])
        self.assertEqual(search_res["model"], "gemini-2.0-flash")
        self.assertEqual(search_res["citations"], [])
        self.assertIn("WebAssembly", search_res["summary"])

        # Test Image Generation (Nano Banana / Imagen 3)
        img_res = routes.generate_image("A retro teletext city", style_preset="mono_teletext")
        self.assertEqual(img_res["status"], "success")
        self.assertTrue(img_res["simulated"])
        self.assertEqual(img_res["model"], "imagen-3.0-generate-002")
        self.assertEqual(img_res["style_preset"], "mono_teletext")
        self.assertTrue(img_res["asset_id"].startswith("simulated_"))
        self.assertEqual(
            img_res["asset_id"],
            routes.generate_image("A retro teletext city", style_preset="mono_teletext")["asset_id"],
        )

    def test_vault_scan_and_sync(self):
        import tempfile
        import os
        routes = GoogleBridgeRoutes(GoogleBridgeService())

        with tempfile.TemporaryDirectory() as tmp_vault:
            # Create sample files (.md and .yaml)
            doc1 = os.path.join(tmp_vault, "note1.md")
            with open(doc1, "w") as f:
                f.write("# Hello World\nTesting local vault mirror.")
            doc2 = os.path.join(tmp_vault, "config.yaml")
            with open(doc2, "w") as f:
                f.write("theme: mono\nmode: teletext")

            scan_res = routes.scan_vault(tmp_vault)
            self.assertEqual(scan_res["status"], "success")
            self.assertEqual(scan_res["scanned"], 2)
            self.assertEqual(scan_res["updated"], 2)

            # Check that ledger contains them
            records = routes.list_drive_records()["records"]
            paths = [r["vault_path"] for r in records]
            self.assertIn("vault://note1.md", paths)
            self.assertIn("vault://config.yaml", paths)

            # Test vault sync status
            status_res = routes.get_vault_status(tmp_vault)
            self.assertEqual(status_res["status"], "success")
            self.assertEqual(status_res["mirrored_count"], 2)
            self.assertEqual(status_res["modified_count"], 0)
            self.assertEqual(status_res["unmirrored_count"], 0)

    def test_notebook_code_execution(self):
        routes = GoogleBridgeRoutes(GoogleBridgeService())
        res = routes.execute_code("print(1 + 1)", language="python")
        self.assertEqual(res["status"], "success")
        self.assertTrue(res["simulated"])
        self.assertEqual(res["language"], "python")
        self.assertEqual(res["outcome"], "OUTCOME_NOT_EXECUTED")
        self.assertFalse(res["live_execution"])
        self.assertIn("no code was executed", res["output"])

    def test_gdoc_markdown_roundtrip(self):
        service = GoogleBridgeService()
        sample_md = (
            "---\n"
            "title: Neural Research Notebook\n"
            "type: notebook\n"
            "runtime: gemini\n"
            "---\n\n"
            "# Neural Research Notebook\n"
            "Testing bidirectional offline conversion.\n\n"
            "```python\n"
            "import math\n"
            "print(math.pi)\n"
            "```\n"
        )
        gdoc_payload = service.convert_markdown_to_gdoc(sample_md)
        self.assertEqual(gdoc_payload["title"], "Neural Research Notebook")
        self.assertEqual(gdoc_payload["metadata"]["type"], "notebook")
        self.assertEqual(len(gdoc_payload["body"]["content"]), 3)

        converted_md = service.convert_gdoc_to_markdown(gdoc_payload)
        self.assertIn("title: Neural Research Notebook", converted_md)
        self.assertIn("type: notebook", converted_md)
        self.assertIn("import math", converted_md)

    def test_aiohttp_route_registration(self):
        from aiohttp import web
        from udos_google.routes import register_routes

        app = web.Application()
        register_routes(app)

        registered_paths = [route.resource.canonical for route in app.router.routes()]
        self.assertIn("/api/google/health", registered_paths)
        self.assertIn("/api/google/chat", registered_paths)
        self.assertIn("/api/google/grounded-search", registered_paths)
        self.assertIn("/api/google/image/generate", registered_paths)
        self.assertIn("/api/google/code/execute", registered_paths)
        # The runtime no longer exchanges file data with Drive. Editors are
        # opened through a browser link, so the transfer routes stay absent.
        self.assertFalse(any(path.startswith("/api/google/drive") for path in registered_paths))
        self.assertIn("google_office_open", app)


class TestGoogleOffice(unittest.TestCase):
    def test_editor_links_carry_the_account_without_file_data(self):
        from udos_google.src.office import open_office

        link = open_office(Path("Report.xlsx"), b"", "spreadsheets", "me@example.com")

        self.assertEqual(link, "https://docs.google.com/spreadsheets/?authuser=me%40example.com")

    def test_shortcuts_resolve_to_the_cloud_file(self):
        from udos_google.src.office import open_office

        shortcut = b'{"url": "https://docs.google.com/document/d/abc_123/edit"}'
        link = open_office(Path("Report.gdoc"), shortcut, "document")

        self.assertEqual(link, "https://docs.google.com/document/d/abc_123/edit")

    def test_other_domains_are_rejected(self):
        from udos_google.src.office import open_office

        with self.assertRaises(ValueError):
            open_office(Path("Report.gdoc"), b"https://example.com/document/d/abc/edit", "document")


if __name__ == "__main__":
    unittest.main()



