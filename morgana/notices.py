"""Notices — the single place proactive findings land.

Rules baked in from the start:
- Catch-up-on-return: a notice is HELD until dismissed, never fire-and-forget.
  If the interface was closed when something was noticed, it's shown at the
  next startup.
- Dismissible: every notice has an id and can be cleared.
- Quiet by default: most notices are importance "log" (a calm list you glance
  at); only "interrupt" ones actively poke the user, and Tier 5 downgrades
  even those during quiet hours.

Stored as human-readable JSON in data/notices.json.
"""

import json
from datetime import datetime
from pathlib import Path

from .config import PROJECT_ROOT


def _store_path(config: dict) -> Path:
    return PROJECT_ROOT / config["paths"]["data_dir"] / "notices.json"


def _load(config: dict) -> list[dict]:
    path = _store_path(config)
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _save(config: dict, items: list[dict]) -> None:
    path = _store_path(config)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")


def add(config: dict, check: str, message: str, importance: str, key: str | None = None) -> dict | None:
    """Record a notice. A `key` deduplicates: while an undismissed notice with
    the same key exists, the same finding is not recorded again (no nagging)."""
    items = _load(config)
    if key and any(n.get("key") == key and not n["dismissed"] for n in items):
        return None
    notice = {
        "id": max((n["id"] for n in items), default=0) + 1,
        "time": datetime.now().isoformat(timespec="seconds"),
        "check": check,
        "message": message,
        "importance": importance,
        "key": key,
        "dismissed": False,
    }
    items.append(notice)
    _save(config, items)
    return notice


def pending(config: dict) -> list[dict]:
    return [n for n in _load(config) if not n["dismissed"]]


def dismiss(config: dict, notice_id: int) -> str:
    items = _load(config)
    for n in items:
        if n["id"] == int(notice_id):
            if n["dismissed"]:
                return f"Notice #{notice_id} was already dismissed."
            n["dismissed"] = True
            _save(config, items)
            return f"Dismissed notice #{notice_id}: {n['message']}"
    return f"No notice with id #{notice_id}."


def dismiss_all(config: dict) -> str:
    items = _load(config)
    count = sum(1 for n in items if not n["dismissed"])
    for n in items:
        n["dismissed"] = True
    _save(config, items)
    return f"Dismissed {count} notice(s)."


def tools(config: dict):
    from .tools import Tool

    def list_notices() -> str:
        items = pending(config)
        if not items:
            return "No pending notices."
        return "\n".join(
            f"#{n['id']} [{n['importance']}] {n['time']} ({n['check']}): {n['message']}"
            for n in items
        )

    def dismiss_notice(notice_id: int = 0, all: bool = False) -> str:
        if all:
            return dismiss_all(config)
        if not notice_id:
            return "Give a notice id, or set all=true to clear everything."
        return dismiss(config, notice_id)

    return [
        Tool(
            name="list_notices",
            description=(
                "List pending proactive notices — things Morgana's background checks "
                "noticed and are holding for the user. Use when they ask what's new, "
                "what you noticed, or about alerts."
            ),
            schema={},
            func=list_notices,
        ),
        Tool(
            name="dismiss_notice",
            description=(
                "Acknowledge and clear a proactive notice by id, or all of them with "
                "all=true. Use when the user says dismiss/clear/acknowledge a notice."
            ),
            schema={"notice_id": int, "all": bool},
            func=dismiss_notice,
        ),
    ]
