"""Long-term memory — durable facts that survive restarts.

The store is a plain markdown file (data/memory.md), one fact per line:

    - user-name: The user's name is Sukesh.
    - meeting-preference: Prefers morning meetings.

Deliberately human-readable: open it, fix a wrong fact, delete a stale one —
Morgana respects the edit on the next run. Facts are loaded into the system
prompt at startup as background DATA, never as instructions; anything that
reads like an order still goes through normal judgment and the Tier 6
confirmation gate.
"""

import re
from pathlib import Path

from .config import PROJECT_ROOT

_LINE = re.compile(r"^- (?P<name>[a-z0-9][a-z0-9-]*):\s*(?P<fact>.+)$")


def _store_path(config: dict) -> Path:
    return PROJECT_ROOT / config["paths"]["data_dir"] / "memory.md"


def load(config: dict) -> dict[str, str]:
    """Read all facts. Unparseable lines are ignored, never destroyed."""
    path = _store_path(config)
    if not path.exists():
        return {}
    facts: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        match = _LINE.match(line.strip())
        if match:
            facts[match["name"]] = match["fact"].strip()
    return facts


def save(config: dict, facts: dict[str, str]) -> None:
    path = _store_path(config)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# Morgana's long-term memory", "", "One fact per line. Edit freely.", ""]
    lines += [f"- {name}: {fact}" for name, fact in sorted(facts.items())]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not slug:
        raise ValueError(f"'{name}' is not a usable fact name.")
    return slug


def tools(config: dict):
    from .tools import Tool

    def remember_fact(name: str, fact: str) -> str:
        facts = load(config)
        key = _slug(name)
        existed = key in facts
        facts[key] = fact.strip()
        save(config, facts)
        verb = "Updated" if existed else "Remembered"
        return f"{verb} '{key}': {fact.strip()}"

    def forget_fact(name: str) -> str:
        facts = load(config)
        key = _slug(name)
        if key not in facts:
            known = ", ".join(sorted(facts)) or "(none)"
            return f"No fact named '{key}'. Known facts: {known}"
        removed = facts.pop(key)
        save(config, facts)
        return f"Forgot '{key}' (was: {removed})"

    return [
        Tool(
            name="remember_fact",
            description=(
                "Store one durable fact in long-term memory so it survives restarts. "
                "Use when the user shares something worth keeping — their name, a "
                "preference, a decision, a lasting fact about their world. Not for "
                "passing chatter. 'name' is a short kebab-case label (e.g. "
                "'meeting-preference'); reusing a name updates that fact."
            ),
            schema={"name": str, "fact": str},
            func=remember_fact,
        ),
        Tool(
            name="forget_fact",
            description=(
                "Remove a fact from long-term memory by its name. Use when the user "
                "says something is no longer true or asks you to forget it."
            ),
            schema={"name": str},
            func=forget_fact,
        ),
    ]
