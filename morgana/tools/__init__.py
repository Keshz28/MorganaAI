"""Morgana's tool registry — the hands.

Every capability is one self-contained Tool registered here. Adding a new
capability means writing one tool function and adding it to REGISTRY — never
touching the core loop.

Each tool declares `consequential`: whether it sends, spends, deletes, or
changes a setting. Consequential tools must pass the Tier 6 confirmation gate
before running; read-only tools flow freely.
"""

from dataclasses import dataclass, field
from typing import Any, Callable

from claude_agent_sdk import create_sdk_mcp_server, tool as sdk_tool

SERVER_NAME = "morgana"


@dataclass
class Tool:
    name: str
    description: str  # written for a reader: says WHEN to use it, not just what it is
    schema: dict[str, Any]  # param name -> python type (SDK builds the JSON schema)
    func: Callable[..., str]  # sync, typed kwargs in, plain-text result out
    consequential: bool = False  # True => Tier 6 confirmation gate applies


def _wrap(t: Tool, config: dict | None):
    """Adapt a sync Tool into an SDK MCP tool handler.

    Failures are returned to the model as plain-language text (is_error), so
    the assistant can reason about them instead of the harness crashing.
    Every run — success or failure — lands in the audit log.
    """
    from .. import audit

    @sdk_tool(t.name, t.description, t.schema)
    async def handler(args: dict):
        try:
            result = t.func(**args)
            if config:
                audit.log(config, "tool-run", f"{t.name} {args} -> ok ({len(result)} chars)")
            return {"content": [{"type": "text", "text": result}]}
        except Exception as e:  # noqa: BLE001 — any tool failure goes to the model
            if config:
                audit.log(config, "tool-error", f"{t.name} {args} -> {e}")
            return {
                "content": [{"type": "text", "text": f"Tool error: {e}"}],
                "is_error": True,
            }

    return handler


def build_registry(config: dict) -> list[Tool]:
    """Assemble all tools. Import here so each module stays self-contained."""
    from .. import applications, memory, notices
    from . import apply, jobs_tools, notes, system, tasks

    return [
        *tasks.tools(config),
        *notes.tools(config),
        *system.tools(config),
        *memory.tools(config),
        *notices.tools(config),
        *jobs_tools.tools(config),
        *apply.tools(config),
        *applications.tools(config),
    ]


def sdk_config(registry: list[Tool], config: dict | None = None):
    """Return (mcp_servers, allowed_tools) for ClaudeAgentOptions."""
    server = create_sdk_mcp_server(
        name=SERVER_NAME, version="1.0.0", tools=[_wrap(t, config or {}) for t in registry]
    )
    allowed = [f"mcp__{SERVER_NAME}__{t.name}" for t in registry]
    return {SERVER_NAME: server}, allowed
