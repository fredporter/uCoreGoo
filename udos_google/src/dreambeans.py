"""Deterministic DreamBeans briefing synthesis over a supplied snapshot.

Pure functions only: no filesystem, no network, no database and no task writes.
uCore owns the Google connection and reads Calendar/Mail; uFlow owns tasks and
receipts. This module synthesises a briefing from whatever snapshot the caller
supplies and returns receipt *metadata* for a later uFlow delivery.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List, Tuple

SCHEMA = "dreambeans.briefing/1"
LOCAL_STATE = "not_persisted"
REMOTE_STATE = "not_applicable"
BUCKETS = ("today", "next", "watch")

CALENDAR = "calendar"
MAIL = "mail"
GOAL = "goal"

SNAPSHOT_REMEDY = (
    "POST {date, timezone, profile, accounts: [{provider, account, kind, records}], goals} "
    "to /api/google/dreambeans/briefing. This package reads no mailbox and no calendar itself."
)


def canonical(value: Any) -> str:
    """Return a stable JSON rendering of ``value``."""

    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _canonical_snapshot(snapshot: Dict[str, Any]) -> Any:
    """Return the snapshot with every order-insensitive list sorted.

    Accounts are ordered by ``(provider, account, kind)`` and records by their
    canonical JSON, with the canonical form of the whole entry as a tie-breaker so
    the ordering is total. uCore may deliver the same Calendar and Mail records in
    a different order on a retry; that is the same snapshot, so it must produce
    the same receipt digest.
    """

    if not isinstance(snapshot, dict):
        return snapshot

    normalised: Dict[str, Any] = dict(snapshot)

    raw_accounts = snapshot.get("accounts")
    if isinstance(raw_accounts, list):
        accounts: List[Any] = []
        for entry in raw_accounts:
            if not isinstance(entry, dict):
                accounts.append(entry)
                continue
            ordered = dict(entry)
            records = entry.get("records")
            if isinstance(records, list):
                ordered["records"] = sorted(records, key=canonical)
            accounts.append(ordered)
        normalised["accounts"] = sorted(accounts, key=_account_key)

    goals = snapshot.get("goals")
    if isinstance(goals, list):
        normalised["goals"] = sorted(goals, key=canonical)

    return normalised


def _account_key(entry: Any) -> Tuple[str, str, str, str]:
    """Return the sort key that makes one snapshot account order-insensitive."""

    if not isinstance(entry, dict):
        return ("", "", "", canonical(entry))
    return (
        str(entry.get("provider") or ""),
        str(entry.get("account") or ""),
        str(entry.get("kind") or ""),
        canonical(entry),
    )


def snapshot_digest(snapshot: Dict[str, Any]) -> str:
    """Return the digest a uFlow receipt can quote for this snapshot.

    The digest identifies snapshot *content*, not array order, so a retry that
    reorders the same records quotes the same digest.
    """

    payload = canonical(_canonical_snapshot(snapshot))
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def needs_snapshot() -> Dict[str, Any]:
    """Return the honest answer when no snapshot has been supplied."""

    return {
        "status": "needs_snapshot",
        "mode": "snapshot",
        "remedy": SNAPSHOT_REMEDY,
        "briefing": {bucket: [] for bucket in BUCKETS},
        "item_count": 0,
        "local_state": LOCAL_STATE,
        "remote_state": REMOTE_STATE,
    }

def _provenance(provider: str, account: str, kind: str, remote_id: str) -> Dict[str, str]:
    return {
        "provider": provider,
        "account": account,
        "kind": kind,
        "remote_id": remote_id,
    }


def _text(kind: str, record: Dict[str, Any]) -> str:
    if kind == CALENDAR:
        title = str(record.get("title") or "Untitled event").strip()
        start = str(record.get("start") or "").strip()
        return f"{start} {title}".strip()
    if kind == MAIL:
        subject = str(record.get("subject") or "(no subject)").strip()
        sender = str(record.get("from") or "").strip()
        return f"{subject} — {sender}" if sender else subject
    return str(record.get("text") or "").strip()


def _bucket(kind: str, record: Dict[str, Any], date: str) -> str | None:
    if kind == CALENDAR:
        record_date = str(record.get("date") or date)
        if record_date > date:
            return "next"
        if record_date == date:
            return "today"
        return None
    if kind == MAIL:
        return "watch" if record.get("unread", True) else None
    return "today"


def _item(
    kind: str, record: Dict[str, Any], date: str, provenance: Dict[str, str]
) -> Dict[str, Any]:
    return {
        "text": _text(kind, record),
        "date": str(record.get("date") or date),
        "source": kind,
        "provenance": provenance,
        "duplicates": 1,
    }

def _collect(
    snapshot: Dict[str, Any], date: str
) -> Tuple[Dict[str, List[Dict[str, Any]]], int]:
    """Fold the snapshot into buckets keyed by (provider, account, kind, remote_id)."""

    profile = str(snapshot.get("profile") or "")
    collected: Dict[str, Dict[Tuple[str, str, str, str], Dict[str, Any]]] = {
        bucket: {} for bucket in BUCKETS
    }

    for entry in snapshot.get("accounts", []) or []:
        if not isinstance(entry, dict):
            continue
        provider = str(entry.get("provider") or "unknown")
        account = str(entry.get("account") or "")
        kind = str(entry.get("kind") or "")
        for record in entry.get("records", []) or []:
            if not isinstance(record, dict):
                continue
            bucket = _bucket(kind, record, date)
            if bucket is None:
                continue
            remote_id = str(record.get("remote_id") or "")
            key = (provider, account, kind, remote_id)
            existing = collected[bucket].get(key)
            if existing is not None:
                existing["duplicates"] += 1
                continue
            collected[bucket][key] = _item(
                kind, record, date, _provenance(provider, account, kind, remote_id)
            )

    for goal in snapshot.get("goals", []) or []:
        text = str(goal).strip()
        if not text:
            continue
        goal_id = "goal:" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
        key = ("local", profile, GOAL, goal_id)
        existing = collected["today"].get(key)
        if existing is not None:
            existing["duplicates"] += 1
            continue
        collected["today"][key] = {
            "text": text,
            "date": date,
            "source": GOAL,
            "provenance": _provenance("local", profile, GOAL, goal_id),
            "duplicates": 1,
        }

    briefing: Dict[str, List[Dict[str, Any]]] = {}
    item_count = 0
    for bucket in BUCKETS:
        keys = sorted(collected[bucket], key=lambda key: (key[1], key[2], key[3]))
        briefing[bucket] = [collected[bucket][key] for key in keys]
        item_count += len(briefing[bucket])

    return briefing, item_count


def build_briefing(snapshot: Dict[str, Any], date: str | None = None) -> Dict[str, Any]:
    """Return a deterministic briefing for one snapshot."""

    if not isinstance(snapshot, dict):
        raise ValueError("Snapshot must be a JSON object")

    resolved = str(date or snapshot.get("date") or "").strip()
    if not resolved:
        raise ValueError("Snapshot must declare a date (YYYY-MM-DD)")

    briefing, item_count = _collect(snapshot, resolved)
    profile = str(snapshot.get("profile") or "")

    return {
        "status": "success",
        "mode": "snapshot",
        "date": resolved,
        "timezone": str(snapshot.get("timezone") or ""),
        "profile": profile,
        "briefing": briefing,
        "item_count": item_count,
        "local_state": LOCAL_STATE,
        "remote_state": REMOTE_STATE,
        "receipt": {
            "schema": SCHEMA,
            "snapshot_digest": snapshot_digest(snapshot),
            "item_count": item_count,
            "profile": profile,
        },
    }
