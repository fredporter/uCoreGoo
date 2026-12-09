"""Service layer for Google bridge scaffolding."""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any, Dict

from .capabilities import (
    IMPLEMENTED,
    REMEDY_API_KEY,
    REMEDY_SIMULATED,
    ProviderUnavailable,
    build_inventory,
    require_mode,
)
from .contracts import GoogleBridgeContract, default_google_contract


class GoogleBridgeService:
    """Service for Wave G route stubs and readiness."""

    def __init__(self, contract: GoogleBridgeContract | None = None):
        self.contract = contract or default_google_contract()
        self._chat_sessions: dict[str, list[dict[str, str]]] = {}
        self._drive_mirror: dict[str, dict[str, Any]] = {}
        self._load_mirror_ledger()

    def _ledger_path(self) -> Path:
        udos_home = os.environ.get("UDOS_HOME", str(Path.home() / "Code" / ".udos"))
        d = Path(udos_home) / "google"
        try:
            d.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        return d / "drive_mirror.json"

    def _load_mirror_ledger(self) -> None:
        p = self._ledger_path()
        if p.is_file():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    self._drive_mirror.update(data)
            except Exception:
                pass

    def _save_mirror_ledger(self) -> None:
        p = self._ledger_path()
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(self._drive_mirror, indent=2), encoding="utf-8")
        except OSError:
            pass

    def get_contract(self) -> Dict[str, Any]:
        """Return the Google bridge contract."""

        return self.contract.as_dict()

    def oauth_readiness(self) -> Dict[str, Any]:
        """Report that Google authorization is owned by uCore Connections."""

        return {
            "status": "delegated",
            "ready": False,
            "delegated_to": self.contract.delegated_to,
            "token_ownership": self.contract.token_ownership,
            "pkce_required": self.contract.oauth_pkce_required,
            "oauth_scopes": list(self.contract.oauth_scopes),
            "remedy": (
                "Authorize Google in uCore System -> Profiles -> Manage Google OAuth. "
                "This package stores no Google token and performs no PKCE exchange."
            ),
        }

    def api_key_readiness(self, secrets: Dict[str, str] | None = None) -> Dict[str, Any]:
        """Evaluate Gemini/Google API key availability from the host environment."""

        provided = secrets or {}
        supplied = str(
            provided.get("GEMINI_API_KEY") or provided.get("GOOGLE_API_KEY") or ""
        ).strip()
        key = supplied or self._api_key()
        return {
            "ready": bool(key),
            "key_present": bool(key),
            "key_source": "provided" if supplied else ("env" if key else "none"),
        }

    def _api_key(self) -> str:
        """Return the configured Gemini/Google API key, if the host supplied one."""

        return (
            os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
        ).strip()

    def _live_remedy(self, provider: str) -> str:
        """Explain how a caller reaches the live path for one provider."""

        if provider == "gems":
            return "Google Gems has no public API. " + REMEDY_SIMULATED
        if self.api_key_readiness()["ready"]:
            return (
                "Use the HTTP route, which performs the live Gemini request when a key "
                "is present; the synchronous helper is simulated only."
            )
        return REMEDY_API_KEY

    def _validate_preset(self, style_preset: str) -> None:
        """Reject image presets the contract does not declare."""

        presets = tuple(getattr(self.contract, "image_presets", ()))
        if style_preset not in presets:
            raise ValueError(
                f"Unsupported style preset: {style_preset} "
                f"(expected one of {', '.join(presets)})"
            )

    def health(self) -> Dict[str, Any]:
        """Return the advertised capability inventory and provider state."""

        api_key = self.api_key_readiness()
        inventory = build_inventory(api_key_ready=api_key["ready"])
        return {
            "status": "ok" if api_key["ready"] else "degraded",
            "reachability": "local",
            "service": "udos-google",
            "capability": self.contract.capability_key,
            "oauth_ready": False,
            "oauth": "delegated",
            "delegated_to": self.contract.delegated_to,
            "token_ownership": self.contract.token_ownership,
            "api_key_ready": api_key["ready"],
            "live_surfaces": sorted(
                name for name, cap in inventory.items() if cap["state"] == IMPLEMENTED
            ),
            "capabilities": inventory,
            "supported_models": list(getattr(self.contract, "supported_models", ())),
            "image_presets": list(getattr(self.contract, "image_presets", ())),
        }

    def chat_message(
        self,
        provider: str,
        prompt: str,
        session_id: str = "default",
        mode: str = "simulated",
    ) -> Dict[str, Any]:
        """Session-aware simulated chat for the Gemini/Gems targets."""

        require_mode(mode)
        if provider not in self.contract.chat_targets:
            raise ValueError(f"Unsupported provider: {provider}")
        if mode == "live":
            raise ProviderUnavailable(provider, self._live_remedy(provider))

        session = self._chat_sessions.setdefault(session_id, [])
        session.append({"role": "user", "content": prompt})

        response_prefix = "Gemini" if provider == "gemini" else "Gems"
        response_text = f"{response_prefix} simulated response: {prompt.strip()}"
        session.append({"role": "assistant", "content": response_text})

        return {
            "status": "success",
            "mode": "simulated",
            "simulated": True,
            "provider": provider,
            "session_id": session_id,
            "reply": response_text,
            "turns": len(session),
            "reason": "No model call was made for this reply.",
        }

    def grounded_search(
        self,
        query: str,
        session_id: str = "default",
        mode: str = "simulated",
    ) -> Dict[str, Any]:
        """Return a deterministic summary; no web search is performed."""

        require_mode(mode)
        if mode == "live":
            raise ProviderUnavailable("gemini", self._live_remedy("gemini"))

        return {
            "status": "success",
            "mode": "simulated",
            "simulated": True,
            "query": query,
            "session_id": session_id,
            "model": "gemini-2.0-flash",
            "summary": f"Simulated grounded summary for: {query.strip()}",
            "citations": [],
            "live_grounded": False,
            "reason": "No web search was performed, so no citation is reported.",
        }

    def generate_image(
        self,
        prompt: str,
        style_preset: str = "mono_teletext",
        aspect_ratio: str = "1:1",
        mode: str = "simulated",
    ) -> Dict[str, Any]:
        """Return deterministic image metadata; no image bytes are produced."""

        require_mode(mode)
        self._validate_preset(style_preset)
        if mode == "live":
            raise ProviderUnavailable("imagen", self._live_remedy("imagen"))

        digest = hashlib.sha256(
            f"{style_preset}|{aspect_ratio}|{prompt}".encode("utf-8")
        ).hexdigest()
        return {
            "status": "success",
            "mode": "simulated",
            "simulated": True,
            "prompt": prompt,
            "style_preset": style_preset,
            "aspect_ratio": aspect_ratio,
            "model": "imagen-3.0-generate-002",
            "format": "png",
            "mime_type": "image/png",
            "live_generated": False,
            "asset_id": f"simulated_{digest[:16]}",
            "reason": "No image bytes were produced.",
        }

    async def async_chat(
        self,
        provider: str,
        prompt: str,
        session_id: str = "default",
        mode: str = "simulated",
    ) -> Dict[str, Any]:
        """Call Gemini live when asked and configured, otherwise stay simulated."""

        require_mode(mode)
        if provider not in self.contract.chat_targets:
            raise ValueError(f"Unsupported provider: {provider}")
        if mode == "simulated" or provider != "gemini":
            if mode == "live":
                raise ProviderUnavailable(provider, self._live_remedy(provider))
            return self.chat_message(provider, prompt, session_id=session_id)

        key = self._api_key()
        if not key:
            raise ProviderUnavailable("gemini", REMEDY_API_KEY)

        try:
            import aiohttp
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={key}"
            payload = {
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.7},
            }
            timeout = aiohttp.ClientTimeout(total=15)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(url, json=payload) as resp:
                    if resp.status != 200:
                        raise ProviderUnavailable(
                            "gemini",
                            f"Gemini returned HTTP {resp.status}. {REMEDY_SIMULATED}",
                            code="provider_error",
                        )
                    data = await resp.json()
        except ProviderUnavailable:
            raise
        except Exception as exc:  # network, DNS, timeout, malformed body
            raise ProviderUnavailable(
                "gemini",
                f"The live Gemini call failed ({exc}). {REMEDY_SIMULATED}",
                code="provider_error",
            ) from exc

        candidates = data.get("candidates", [])
        if not candidates:
            raise ProviderUnavailable(
                "gemini",
                "Gemini returned no candidate. " + REMEDY_SIMULATED,
                code="provider_error",
            )

        text = candidates[0].get("content", {}).get("parts", [{}])[0].get("text", "")
        session_turns = self._chat_sessions.setdefault(session_id, [])
        session_turns.append({"role": "user", "content": prompt})
        session_turns.append({"role": "assistant", "content": text})
        return {
            "status": "success",
            "mode": "live",
            "simulated": False,
            "provider": "gemini",
            "model": "gemini-2.0-flash",
            "session_id": session_id,
            "reply": text,
            "turns": len(session_turns),
            "live_api": True,
        }

    async def async_grounded_search(
        self,
        query: str,
        session_id: str = "default",
        mode: str = "simulated",
    ) -> Dict[str, Any]:
        """Call Gemini with Google Search grounding when asked and configured."""

        require_mode(mode)
        if mode == "simulated":
            return self.grounded_search(query, session_id=session_id)

        key = self._api_key()
        if not key:
            raise ProviderUnavailable("gemini", REMEDY_API_KEY)

        try:
            import aiohttp
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={key}"
            payload = {
                "contents": [{"role": "user", "parts": [{"text": query}]}],
                "tools": [{"google_search": {}}],
            }
            timeout = aiohttp.ClientTimeout(total=20)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(url, json=payload) as resp:
                    if resp.status != 200:
                        raise ProviderUnavailable(
                            "gemini",
                            f"Grounded search returned HTTP {resp.status}. {REMEDY_SIMULATED}",
                            code="provider_error",
                        )
                    data = await resp.json()
        except ProviderUnavailable:
            raise
        except Exception as exc:
            raise ProviderUnavailable(
                "gemini",
                f"The live grounded search failed ({exc}). {REMEDY_SIMULATED}",
                code="provider_error",
            ) from exc

        candidates = data.get("candidates", [])
        if not candidates:
            raise ProviderUnavailable(
                "gemini",
                "Grounded search returned no candidate. " + REMEDY_SIMULATED,
                code="provider_error",
            )

        cand = candidates[0]
        text = cand.get("content", {}).get("parts", [{}])[0].get("text", "")
        meta = cand.get("groundingMetadata", {})
        citations = []
        for idx, chunk in enumerate(meta.get("groundingChunks", []), 1):
            web = chunk.get("web", {})
            citations.append(
                {
                    "index": idx,
                    "title": web.get("title", ""),
                    "uri": web.get("uri", ""),
                    "snippet": web.get("snippet", ""),
                }
            )
        return {
            "status": "success",
            "mode": "live",
            "simulated": False,
            "query": query,
            "session_id": session_id,
            "model": "gemini-2.0-flash",
            "summary": text,
            "citations": citations,
            "web_search_queries": meta.get("webSearchQueries", []),
            "live_grounded": True,
        }

    async def async_generate_image(
        self,
        prompt: str,
        style_preset: str = "mono_teletext",
        aspect_ratio: str = "1:1",
        mode: str = "simulated",
    ) -> Dict[str, Any]:
        """Call Imagen when asked and configured, otherwise stay simulated."""

        require_mode(mode)
        self._validate_preset(style_preset)
        if mode == "simulated":
            return self.generate_image(
                prompt, style_preset=style_preset, aspect_ratio=aspect_ratio
            )

        key = self._api_key()
        if not key:
            raise ProviderUnavailable("imagen", REMEDY_API_KEY)

        try:
            import aiohttp
            url = f"https://generativelanguage.googleapis.com/v1beta/models/imagen-3.0-generate-002:predict?key={key}"
            payload = {
                "instances": [{"prompt": f"Style: {style_preset}. {prompt}"}],
                "parameters": {
                    "sampleCount": 1,
                    "aspectRatio": aspect_ratio,
                    "outputMimeType": "image/png",
                },
            }
            timeout = aiohttp.ClientTimeout(total=25)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(url, json=payload) as resp:
                    if resp.status != 200:
                        raise ProviderUnavailable(
                            "imagen",
                            f"Imagen returned HTTP {resp.status}. {REMEDY_SIMULATED}",
                            code="provider_error",
                        )
                    data = await resp.json()
        except ProviderUnavailable:
            raise
        except Exception as exc:
            raise ProviderUnavailable(
                "imagen",
                f"The live Imagen call failed ({exc}). {REMEDY_SIMULATED}",
                code="provider_error",
            ) from exc

        predictions = data.get("predictions", [])
        if not predictions:
            raise ProviderUnavailable(
                "imagen",
                "Imagen returned no prediction. " + REMEDY_SIMULATED,
                code="provider_error",
            )

        encoded = predictions[0].get("bytesBase64Encoded", "")
        digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
        return {
            "status": "success",
            "mode": "live",
            "simulated": False,
            "prompt": prompt,
            "style_preset": style_preset,
            "aspect_ratio": aspect_ratio,
            "model": "imagen-3.0-generate-002",
            "format": "png",
            "mime_type": "image/png",
            "live_generated": True,
            "bytes_present": bool(encoded),
            "asset_id": f"imagen_{digest[:16]}",
        }


    def drive_sync(
        self,
        document_id: str,
        content: str,
        vault_path: str | None = None,
    ) -> Dict[str, Any]:
        """Mirror a vault document into a deterministic drive sync record."""

        previous = self._drive_mirror.get(document_id)
        revision = 1 if previous is None else int(previous.get("revision", 0)) + 1
        checksum = hashlib.sha256(content.encode("utf-8")).hexdigest()
        now = int(time.time())

        record = {
            "document_id": document_id,
            "vault_path": vault_path or f"vault://docs/{document_id}.md",
            "checksum": checksum,
            "revision": revision,
            "synced_at": now,
            "mode": "thin_mirror",
        }
        self._drive_mirror[document_id] = record
        self._save_mirror_ledger()

        return {
            "status": "locally_recorded",
            "remote_upload": "pending",
            "record": record,
        }

    def capture_daily_bean(self, payload: Dict[str, Any] | None = None) -> Dict[str, Any]:
        """Capture workspace state into a Daily Bean record for morning briefing."""
        udos_home = os.environ.get("UDOS_HOME", str(Path.home() / "Code" / ".udos"))
        bean_dir = Path(udos_home) / "dreambeans"
        try:
            bean_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass

        import datetime
        today_str = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
        bean_data = payload or {
            "date": today_str,
            "status": "active",
            "goals": [
                "Complete offline document production milestone",
                "Verify standalone product release readiness",
            ],
            "context": {
                "active_surfaces": ["dashboard", "notebook", "workflow"],
            },
        }

        record = {
            "status": "success",
            "date": today_str,
            "bean": bean_data,
            "path": str(bean_dir / f"{today_str}.yaml"),
        }
        return record

    def generate_dreambean_briefing(self, date: str | None = None) -> Dict[str, Any]:
        """Generate structured morning briefing from workspace state and DreamBeans."""
        bean_record = self.capture_daily_bean()
        bean = bean_record.get("bean", {})
        goals = bean.get("goals", [])
        projects = bean.get("projects", [])

        today_items = [f"Goal: {g}" for g in goals] or ["Review daily priorities"]
        next_items = [
            f"{p.get('name')}: {p.get('next_step')}"
            for p in projects
            if p.get("next_step")
        ] or ["Advance offline notebook and standalone releases"]
        watch_items = [
            "Maintain offline-first document boundaries",
            "Verify local storage path policies",
        ]

        return {
            "status": "success",
            "date": bean.get("date"),
            "briefing": {
                "today": today_items,
                "next": next_items,
                "watch": watch_items,
            },
        }

    def sync_vault_directory(self, vault_dir: str | Path | None = None) -> Dict[str, Any]:
        """Scan local vault directory and synchronize mirror records."""
        root = Path(vault_dir).expanduser() if vault_dir else (Path.home() / "Vault")
        if not root.exists() or not root.is_dir():
            return {
                "status": "skipped",
                "reason": "directory_not_found",
                "path": str(root),
                "scanned": 0,
                "synced": 0,
            }

        scanned = 0
        updated = 0
        unchanged = 0

        for ext in ("*.md", "*.yaml"):
            for file_path in root.rglob(ext):
                if file_path.name.startswith("."):
                    continue
                scanned += 1
                rel_path = str(file_path.relative_to(root))
                try:
                    content = file_path.read_text(encoding="utf-8", errors="replace")
                    checksum = hashlib.sha256(content.encode("utf-8")).hexdigest()
                    existing = self._drive_mirror.get(rel_path)
                    if existing and existing.get("checksum") == checksum:
                        unchanged += 1
                        continue

                    self.drive_sync(
                        document_id=rel_path,
                        content=content,
                        vault_path=f"vault://{rel_path}",
                    )
                    updated += 1
                except Exception:
                    continue

        return {
            "status": "success",
            "vault_path": str(root),
            "scanned": scanned,
            "updated": updated,
            "unchanged": unchanged,
            "total_records": len(self._drive_mirror),
        }

    def get_drive_record(self, document_id: str) -> Dict[str, Any] | None:
        """Return the latest mirrored record for one document."""

        return self._drive_mirror.get(document_id)

    def list_drive_records(self) -> list[Dict[str, Any]]:
        """Return all mirrored drive sync records."""

        return [self._drive_mirror[key] for key in sorted(self._drive_mirror.keys())]

    def execute_notebook_cell(
        self,
        code: str,
        language: str = "python",
        mode: str = "simulated",
    ) -> Dict[str, Any]:
        """Return a deterministic placeholder; nothing is executed on the host."""

        require_mode(mode)
        if mode == "live":
            raise ProviderUnavailable("gemini", self._live_remedy("gemini"))

        return {
            "status": "success",
            "mode": "simulated",
            "simulated": True,
            "language": language,
            "code": code,
            "output": (
                f"Simulated {language} cell: no code was executed on this host "
                f"({len(code)} characters submitted)."
            ),
            "outcome": "OUTCOME_NOT_EXECUTED",
            "live_execution": False,
            "reason": "Code execution requires a live Gemini key and an explicit mode=live request.",
        }

    async def async_execute_notebook_cell(
        self,
        code: str,
        language: str = "python",
        mode: str = "simulated",
    ) -> Dict[str, Any]:
        """Run a cell through Gemini code execution when asked and configured."""

        require_mode(mode)
        if mode == "simulated":
            return self.execute_notebook_cell(code, language=language)

        key = self._api_key()
        if not key:
            raise ProviderUnavailable("gemini", REMEDY_API_KEY)

        try:
            import aiohttp
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={key}"
            payload = {
                "contents": [
                    {
                        "role": "user",
                        "parts": [{"text": f"Execute this {language} code and return the output:\n```{language}\n{code}\n```"}],
                    }
                ],
                "tools": [{"code_execution": {}}],
            }
            timeout = aiohttp.ClientTimeout(total=30)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(url, json=payload) as resp:
                    if resp.status != 200:
                        raise ProviderUnavailable(
                            "gemini",
                            f"Code execution returned HTTP {resp.status}. {REMEDY_SIMULATED}",
                            code="provider_error",
                        )
                    data = await resp.json()
        except ProviderUnavailable:
            raise
        except Exception as exc:
            raise ProviderUnavailable(
                "gemini",
                f"The live code execution failed ({exc}). {REMEDY_SIMULATED}",
                code="provider_error",
            ) from exc

        candidates = data.get("candidates", [])
        if not candidates:
            raise ProviderUnavailable(
                "gemini",
                "Code execution returned no candidate. " + REMEDY_SIMULATED,
                code="provider_error",
            )

        parts = candidates[0].get("content", {}).get("parts", [])
        output_texts = []
        outcome = "OUTCOME_OK"
        for part in parts:
            if "text" in part:
                output_texts.append(part["text"])
            if "codeExecutionResult" in part:
                outcome = part["codeExecutionResult"].get("outcome", "OUTCOME_OK")
                output_texts.append(part["codeExecutionResult"].get("output", ""))
        return {
            "status": "success",
            "mode": "live",
            "simulated": False,
            "language": language,
            "code": code,
            "output": "\n".join(output_texts).strip(),
            "outcome": outcome,
            "live_execution": True,
        }

    def convert_markdown_to_gdoc(self, content: str) -> Dict[str, Any]:
        """Convert a local uDOS Markdown document into Google Docs JSON structure."""
        import re

        frontmatter: Dict[str, Any] = {}
        body = content

        if content.startswith("---"):
            match = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", content, re.DOTALL)
            if match:
                fm_raw, body = match.groups()
                for line in fm_raw.splitlines():
                    if ":" in line:
                        k, v = line.split(":", 1)
                        frontmatter[k.strip()] = v.strip().strip("'\"")

        title = frontmatter.get("title") or "Untitled Document"
        lines = body.splitlines()
        elements = []

        i = 0
        while i < len(lines):
            line = lines[i]
            if line.startswith("# "):
                elements.append({"type": "heading_1", "text": line[2:].strip()})
            elif line.startswith("## "):
                elements.append({"type": "heading_2", "text": line[3:].strip()})
            elif line.startswith("### "):
                elements.append({"type": "heading_3", "text": line[4:].strip()})
            elif line.startswith("```"):
                lang = line[3:].strip()
                code_lines = []
                i += 1
                while i < len(lines) and not lines[i].startswith("```"):
                    code_lines.append(lines[i])
                    i += 1
                elements.append({"type": "code_block", "language": lang, "text": "\n".join(code_lines)})
            elif line.startswith("- ") or line.startswith("* "):
                elements.append({"type": "bullet_item", "text": line[2:].strip()})
            elif line.strip():
                elements.append({"type": "paragraph", "text": line.strip()})
            i += 1

        return {
            "title": title,
            "metadata": frontmatter,
            "body": {"content": elements},
            "format": "gdoc_offline_mirror",
            "revision": 1,
        }

    def convert_gdoc_to_markdown(self, payload: Dict[str, Any]) -> str:
        """Convert Google Docs JSON structure back into a uDOS Markdown document."""
        meta = payload.get("metadata", {})
        title = payload.get("title", "Untitled Document")
        if "title" not in meta:
            meta["title"] = title

        fm_lines = ["---"]
        for k, v in meta.items():
            fm_lines.append(f"{k}: {v}")
        fm_lines.append("---")
        fm_lines.append("")

        body_elements = payload.get("body", {}).get("content", [])
        body_lines = []

        for el in body_elements:
            el_type = el.get("type", "paragraph")
            text = el.get("text", "")
            if el_type == "heading_1":
                body_lines.append(f"# {text}\n")
            elif el_type == "heading_2":
                body_lines.append(f"## {text}\n")
            elif el_type == "heading_3":
                body_lines.append(f"### {text}\n")
            elif el_type == "code_block":
                lang = el.get("language", "")
                body_lines.append(f"```{lang}\n{text}\n```\n")
            elif el_type == "bullet_item":
                body_lines.append(f"- {text}")
            else:
                body_lines.append(f"{text}\n")

        return "\n".join(fm_lines) + "\n".join(body_lines)

    def get_vault_sync_status(self, vault_dir: str | Path | None = None) -> Dict[str, Any]:
        """Compare local vault files with Drive mirror ledger and return status breakdown."""
        root = Path(vault_dir).expanduser() if vault_dir else (Path.home() / "Vault")
        if not root.exists() or not root.is_dir():
            return {
                "status": "skipped",
                "reason": "directory_not_found",
                "path": str(root),
                "total_files": 0,
                "mirrored_count": 0,
                "modified_count": 0,
                "unmirrored_count": 0,
                "files": {},
            }

        files_status: Dict[str, Dict[str, Any]] = {}
        mirrored = 0
        modified = 0
        unmirrored = 0

        for ext in ("*.md", "*.yaml"):
            for file_path in root.rglob(ext):
                if file_path.name.startswith("."):
                    continue
                rel_path = str(file_path.relative_to(root))
                try:
                    content = file_path.read_text(encoding="utf-8", errors="replace")
                    checksum = hashlib.sha256(content.encode("utf-8")).hexdigest()
                    existing = self._drive_mirror.get(rel_path)
                    if existing is None:
                        unmirrored += 1
                        files_status[rel_path] = {
                            "status": "unmirrored",
                            "revision": 0,
                            "checksum": checksum,
                        }
                    elif existing.get("checksum") == checksum:
                        mirrored += 1
                        files_status[rel_path] = {
                            "status": "mirrored",
                            "revision": existing.get("revision", 1),
                            "checksum": checksum,
                        }
                    else:
                        modified += 1
                        files_status[rel_path] = {
                            "status": "modified_locally",
                            "revision": existing.get("revision", 1),
                            "checksum": checksum,
                        }
                except Exception:
                    continue

        return {
            "status": "success",
            "vault_path": str(root),
            "total_files": len(files_status),
            "mirrored_count": mirrored,
            "modified_count": modified,
            "unmirrored_count": unmirrored,
            "files": files_status,
        }

