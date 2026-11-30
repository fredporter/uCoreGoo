"""Construct browser links for Google editors without exchanging file data."""

import json
import re
from urllib.parse import urlencode

SHORTCUTS = {
    ".gdoc": "document", ".gsheet": "spreadsheets", ".sheets": "spreadsheets",
    ".gslides": "presentation", ".slides": "presentation",
}

def editor_url(editor, file_id, account=""):
    from urllib.parse import urlencode

    if not isinstance(file_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", file_id):
        raise ValueError("Invalid Google file ID")
    query = "?" + urlencode({"authuser": account}) if account else ""
    return f"https://docs.google.com/{editor}/d/{file_id}/edit{query}"


def shortcut_id(editor, content):
    from urllib.parse import urlsplit

    text = content.decode("utf-8-sig").strip()
    if text.startswith("{"):
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError("Invalid Google shortcut")
        if data.get("doc_id"):
            return data["doc_id"]
        text = data.get("url", "")
    if not isinstance(text, str):
        raise ValueError("Invalid Google shortcut URL")
    parsed = urlsplit(text)
    match = re.fullmatch(rf"/{editor}/(?:u/\d+/)?d/([A-Za-z0-9_-]+)(?:/.*)?", parsed.path)
    if parsed.scheme != "https" or parsed.netloc != "docs.google.com" or not match:
        raise ValueError("Choose a Google editor shortcut containing a file ID or editor URL")
    return match[1]


def open_office(target, content, editor, account=""):
    if target.suffix.lower() in SHORTCUTS:
        return editor_url(editor, shortcut_id(editor, content), account)
    query = "?" + urlencode({"authuser": account}) if account else ""
    return f"https://docs.google.com/{editor}/{query}"
