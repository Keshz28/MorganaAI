"""Tasks & reminders — Morgana's first capability.

Stored as human-readable JSON in data/tasks.json so the user can always open
and inspect it. The Tier 5 heartbeat reads the same file to surface due items.
"""

import json
from datetime import datetime
from pathlib import Path

from ..config import PROJECT_ROOT


def _store_path(config: dict) -> Path:
    return PROJECT_ROOT / config["paths"]["data_dir"] / "tasks.json"


def _load(config: dict) -> list[dict]:
    path = _store_path(config)
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _save(config: dict, items: list[dict]) -> None:
    path = _store_path(config)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")


def tools(config: dict):
    from . import Tool

    def add_task(title: str, due: str = "") -> str:
        items = _load(config)
        task_id = max((t["id"] for t in items), default=0) + 1
        items.append(
            {
                "id": task_id,
                "title": title,
                "due": due or None,
                "done": False,
                "created": datetime.now().isoformat(timespec="seconds"),
            }
        )
        _save(config, items)
        return f"Task #{task_id} added: {title}" + (f" (due {due})" if due else "")

    def list_tasks(include_done: bool = False) -> str:
        items = _load(config)
        if not include_done:
            items = [t for t in items if not t["done"]]
        if not items:
            return "No open tasks."
        lines = []
        for t in items:
            status = "[done]" if t["done"] else "[open]"
            due = f" (due {t['due']})" if t.get("due") else ""
            lines.append(f"{status} #{t['id']} {t['title']}{due}")
        return "\n".join(lines)

    def complete_task(task_id: int) -> str:
        items = _load(config)
        for t in items:
            if t["id"] == int(task_id):
                if t["done"]:
                    return f"Task #{task_id} was already done."
                t["done"] = True
                _save(config, items)
                return f"Task #{task_id} marked done: {t['title']}"
        return f"No task with id #{task_id} exists."

    return [
        Tool(
            name="add_task",
            description=(
                "Add a task or reminder to the user's list. Use when the user asks to "
                "remember to do something, set a reminder, or add a to-do. 'due' is an "
                "optional date/time — write it as 'YYYY-MM-DD HH:MM' or 'YYYY-MM-DD' "
                "so reminders can fire; resolve words like 'tomorrow' to a real date."
            ),
            schema={"title": str, "due": str},
            func=add_task,
        ),
        Tool(
            name="list_tasks",
            description=(
                "List the user's open tasks and reminders. Use when they ask what's on "
                "their list, what's due, or what they have to do. Set include_done=true "
                "to also show completed tasks."
            ),
            schema={"include_done": bool},
            func=list_tasks,
        ),
        Tool(
            name="complete_task",
            description=(
                "Mark a task as done by its numeric id. Use when the user says they "
                "finished or completed something on their list."
            ),
            schema={"task_id": int},
            func=complete_task,
        ),
    ]
