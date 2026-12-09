"""Local, account-scoped Drive/Vault record store.

This module never talks to Google Drive. It records what the host has staged
locally, keyed by ``(account, document_id)``, and always reports
``remote_state: "not_attempted"`` — never ``pending`` and never ``synced``.
uCore Connections owns authorization, remote transfer and revocation; this
package stores no credentials and cannot disconnect a connection.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any, Dict, List

LOCAL_STATE = "recorded"
REMOTE_STATE = "not_attempted"
STORE_SCHEMA = "google.drive_records/1"
VAULT_EXTENSIONS = ("*.md", "*.yaml")

DISCONNECT_REMEDY = (
    "Revoke the Google grant in uCore Connections; this package stores no "
    "credential and cannot disconnect a connection."
)


def default_vault_root() -> Path:
    """Return the user-document vault the workspace contract declares."""

    return Path.home() / "Documents" / "Vault"


def store_path() -> Path:
    """Return the record-store path under ``$UDOS_HOME``."""

    udos_home = os.environ.get("UDOS_HOME") or str(Path.home() / "Code" / ".udos")
    return Path(udos_home) / "google" / "drive_records.json"


def _checksum(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


class DriveRecordStore:
    """Account-scoped local records with monotonic revisions."""

    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path is not None else store_path()
        self._records: Dict[str, Dict[str, Any]] = {}
        self._load()

    # ── persistence ─────────────────────────────────────────────────

    def _load(self) -> None:
        """Read the store if it exists; never create it."""

        if not self.path.is_file():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        records = data.get("records") if isinstance(data, dict) else None
        if isinstance(records, dict):
            for key, record in records.items():
                if isinstance(record, dict):
                    self._records[key] = record

    def _save(self) -> None:
        """Write the store; only ``record`` reaches this path."""

        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"schema": STORE_SCHEMA, "records": self._records}
        self.path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")

    # ── validation ──────────────────────────────────────────────────

    @staticmethod
    def _require_account(account: str) -> str:
        value = str(account or "").strip()
        if not value:
            raise ValueError("An explicit account is required for every Drive/Vault record")
        return value

    @staticmethod
    def _require_document(document_id: str) -> str:
        value = str(document_id or "").strip()
        if not value:
            raise ValueError("A document_id is required")
        return value

    @staticmethod
    def _key(account: str, document_id: str) -> str:
        return f"{account}\u001f{document_id}"

    # ── operations ──────────────────────────────────────────────────

    def record(
        self,
        account: str,
        document_id: str,
        content: str,
        vault_path: str | None = None,
    ) -> Dict[str, Any]:
        """Record local content; the revision only moves when the bytes change."""

        account = self._require_account(account)
        document_id = self._require_document(document_id)
        checksum = _checksum(content)
        key = self._key(account, document_id)
        previous = self._records.get(key)

        if previous is None:
            revision, changed = 1, True
        elif previous.get("checksum") == checksum:
            revision, changed = int(previous.get("revision", 1)), False
        else:
            revision, changed = int(previous.get("revision", 0)) + 1, True

        record = {
            "account": account,
            "document_id": document_id,
            "vault_path": vault_path or f"vault://{document_id}",
            "checksum": checksum,
            "revision": revision,
            "local_state": LOCAL_STATE,
            "remote_state": REMOTE_STATE,
        }
        if changed:
            self._records[key] = record
            self._save()

        return {
            "status": "recorded",
            "account": account,
            "document_id": document_id,
            "changed": changed,
            "local_state": LOCAL_STATE,
            "remote_state": REMOTE_STATE,
            "record": record,
        }

    def get(self, account: str, document_id: str) -> Dict[str, Any] | None:
        """Return one record, scoped to its account."""

        account = self._require_account(account)
        document_id = self._require_document(document_id)
        return self._records.get(self._key(account, document_id))

    def status(self, account: str | None = None) -> Dict[str, Any]:
        """Return the record store as it stands; read-only."""

        records: List[Dict[str, Any]] = [
            record for record in self._records.values()
        ]
        if account is not None:
            wanted = self._require_account(account)
            records = [record for record in records if record.get("account") == wanted]
        records.sort(key=lambda record: (record.get("account", ""), record.get("document_id", "")))
        return {
            "status": "success",
            "store": "local_records",
            "schema": STORE_SCHEMA,
            "local_state": LOCAL_STATE,
            "remote_state": REMOTE_STATE,
            "accounts": sorted({record.get("account", "") for record in records}),
            "count": len(records),
            "records": records,
        }

    def preview(self, account: str, vault_dir: str | Path | None = None) -> Dict[str, Any]:
        """Compare a collection with the records for one explicit account.

        Read-only: nothing is written, uploaded or deleted.
        """

        account = self._require_account(account)
        root = Path(vault_dir).expanduser() if vault_dir else default_vault_root()
        base = {
            "account": account,
            "path": str(root),
            "local_state": LOCAL_STATE,
            "remote_state": REMOTE_STATE,
        }
        if not root.is_dir():
            return {
                "status": "skipped",
                "reason": "directory_not_found",
                **base,
                "count": 0,
                "counts": {"new": 0, "changed": 0, "unchanged": 0},
                "actions": [],
            }

        counts = {"new": 0, "changed": 0, "unchanged": 0}
        actions: List[Dict[str, Any]] = []
        for pattern in VAULT_EXTENSIONS:
            for file_path in sorted(root.rglob(pattern)):
                if file_path.name.startswith("."):
                    continue
                relative = str(file_path.relative_to(root))
                try:
                    content = file_path.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                checksum = _checksum(content)
                existing = self._records.get(self._key(account, relative))
                if existing is None:
                    action, revision = "new", 1
                elif existing.get("checksum") == checksum:
                    action, revision = "unchanged", int(existing.get("revision", 1))
                else:
                    action, revision = "changed", int(existing.get("revision", 0)) + 1
                counts[action] += 1
                actions.append(
                    {
                        "document_id": relative,
                        "vault_path": f"vault://{relative}",
                        "action": action,
                        "revision": revision,
                        "checksum": checksum,
                    }
                )

        return {
            "status": "success",
            **base,
            "count": len(actions),
            "counts": counts,
            "actions": actions,
        }

    def disconnect(self, account: str) -> Dict[str, Any]:
        """Report the honest answer to a host-side disconnect.

        uCore owns the credential; this call touches no credential store and
        deletes no record, so it cannot pretend to have disconnected anything.
        """

        account = self._require_account(account)
        retained = sum(
            1 for record in self._records.values() if record.get("account") == account
        )
        return {
            "status": "noop",
            "account": account,
            "local_state": LOCAL_STATE,
            "remote_state": REMOTE_STATE,
            "credentials_touched": False,
            "records_retained": retained,
            "remedy": DISCONNECT_REMEDY,
        }
