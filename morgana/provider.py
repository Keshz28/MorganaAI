"""The thin seam around the model provider.

Backend: the Claude Agent SDK, which drives the locally installed Claude Code
CLI and bills against the user's Claude subscription — no API credits needed.

Everything else in Morgana calls ModelProvider.stream_turn() and never touches
the SDK directly. Swapping backends (e.g. back to the raw Anthropic API) means
rewriting this one file and nothing else.

Notes on this backend:
- The SDK is async; Morgana's REPL is sync. A dedicated event loop runs on a
  background thread and the sync API submits coroutines to it.
- Conversation state for the current session lives in the CLI session that
  ClaudeSDKClient keeps open. The brain still records a transcript (needed by
  later tiers), but the SDK is the source of truth within a session.
- Built-in Claude Code tools are disabled (tools=[]). Tier 2 registers
  Morgana's own tools explicitly.
"""

import asyncio
import os
import threading
import uuid
from dataclasses import dataclass
from typing import Callable

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    ClaudeSDKError,
    CLINotFoundError,
    PermissionResultAllow,
    PermissionResultDeny,
    ResultMessage,
    StreamEvent,
    TextBlock,
    ToolUseBlock,
)


class ProviderError(Exception):
    """The model couldn't be reached or errored. The message is safe to show the user."""


@dataclass
class TurnResult:
    """What came back from one turn with the model."""

    text: str = ""
    stop_reason: str | None = None


class ModelProvider:
    def __init__(
        self,
        model: str,
        system_prompt: str,
        registry: list | None = None,
        gate=None,
        config: dict | None = None,
    ):
        # The CLI must use the user's Claude subscription login. If an
        # ANTHROPIC_API_KEY is lying around in the environment, the CLI would
        # bill it instead — strip it so subscription auth always wins.
        os.environ.pop("ANTHROPIC_API_KEY", None)

        self._config = config
        # Running session totals — the face's diagnostics panel reads these.
        self.usage = {"tokens": 0, "output_tokens": 0, "cost": 0.0, "turns": 0}
        self._loop = asyncio.new_event_loop()
        threading.Thread(target=self._loop.run_forever, daemon=True).start()

        # Morgana's own tools (Tier 2) ride in as an in-process MCP server.
        # Tools behind the Tier 6 gate are excluded from allowed_tools, so
        # every use routes through the permission callback below — one gate
        # for typed, spoken, and heartbeat-initiated actions alike.
        mcp_servers: dict = {}
        allowed_tools: list[str] = []
        if registry:
            from .tools import SERVER_NAME, sdk_config

            mcp_servers, allowed_tools = sdk_config(registry, config)
            if gate:
                gated_full = {f"mcp__{SERVER_NAME}__{name}" for name in gate.gated}
                allowed_tools = [t for t in allowed_tools if t not in gated_full]

        async def can_use_tool(tool_name: str, tool_input: dict, _context):
            short = tool_name.split("__")[-1]
            if gate is None or short not in gate.gated:
                return PermissionResultAllow()
            # gate.confirm blocks on the console; keep the event loop free.
            allowed, reason = await asyncio.to_thread(gate.confirm, short, tool_input)
            if allowed:
                return PermissionResultAllow()
            return PermissionResultDeny(message=reason)

        options = ClaudeAgentOptions(
            model=model,
            system_prompt=system_prompt,
            tools=[],  # no built-in Claude Code tools — only Morgana's registry
            mcp_servers=mcp_servers,
            allowed_tools=allowed_tools,
            can_use_tool=can_use_tool,
            max_turns=15,  # room for several tool calls before answering
            include_partial_messages=True,  # stream text as it's generated
            # Isolate Morgana from the user's Claude Code environment. Left at
            # SDK defaults, every turn silently pulls in the user's
            # ~/.claude/settings.json + CLAUDE.md (setting_sources), *and*
            # every claude.ai-connected MCP server (Vercel, Gmail, Figma,
            # Drive, Netlify, ...) plus all installed skills and subagents —
            # turning a one-sentence question into 150K+ tokens. Morgana is a
            # standalone assistant with her own tool registry; she gets none
            # of that. strict_mcp_config is the one that actually blocks the
            # account-level MCP servers — setting_sources alone does not.
            setting_sources=[],
            strict_mcp_config=True,
            agents=None,
            plugins=[],
            # A brand-new session id every launch. Without this the CLI resumes
            # the previous run's transcript, so Morgana carries stale framing
            # across restarts ("still no internet, sir") and quietly re-bills
            # the old context. Real cross-session persistence is the Tier 4
            # long-term memory, not raw transcript resumption.
            session_id=str(uuid.uuid4()),
        )
        self._client = ClaudeSDKClient(options)
        try:
            self._call(self._client.connect(), timeout=60)
        except CLINotFoundError as e:
            raise ProviderError(
                "Claude Code CLI not found — install it and sign in, then try again."
            ) from e
        except (ClaudeSDKError, OSError) as e:
            raise ProviderError(f"Couldn't start the model backend: {e}") from e

    def _call(self, coro, timeout: float):
        """Run a coroutine on the background loop from sync code."""
        future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        return future.result(timeout)

    def stream_turn(
        self,
        user_text: str,
        on_text: Callable[[str], None],
        on_tool: Callable[[str, dict], None] | None = None,
    ) -> TurnResult:
        """Send one user turn; stream text deltas to on_text as they arrive.

        on_tool (optional) is called with (tool_name, tool_input) whenever the
        model decides to use a tool — so the interface can show what's happening.

        Raises ProviderError with a plain-language message on failure —
        callers show it and offer a clean next turn, never a stack trace.
        """
        try:
            return self._call(self._turn(user_text, on_text, on_tool), timeout=300)
        except ProviderError:
            raise
        except (ClaudeSDKError, OSError, TimeoutError) as e:
            raise ProviderError(
                f"I hit a problem talking to the model: {e}. Try again in a moment."
            ) from e

    async def _turn(
        self,
        user_text: str,
        on_text: Callable[[str], None],
        on_tool: Callable[[str, dict], None] | None,
    ) -> TurnResult:
        await self._client.query(user_text)
        result = TurnResult()
        streamed = ""  # text delivered via deltas (may span several assistant messages)
        full_texts: list[str] = []  # authoritative text per assistant message
        async for message in self._client.receive_response():
            if isinstance(message, StreamEvent):
                event = message.event
                if event.get("type") == "content_block_delta":
                    delta = event.get("delta", {})
                    if delta.get("type") == "text_delta":
                        streamed += delta.get("text", "")
                        on_text(delta.get("text", ""))
            elif isinstance(message, AssistantMessage):
                for block in message.content:
                    if isinstance(block, TextBlock) and block.text:
                        full_texts.append(block.text)
                    elif isinstance(block, ToolUseBlock) and on_tool:
                        on_tool(block.name.removeprefix("mcp__morgana__"), block.input)
            elif isinstance(message, ResultMessage):
                result.stop_reason = message.subtype
                usage = message.usage or {}
                if isinstance(usage, dict):
                    self.usage["tokens"] += (
                        usage.get("input_tokens", 0)
                        + usage.get("cache_creation_input_tokens", 0)
                        + usage.get("cache_read_input_tokens", 0)
                        + usage.get("output_tokens", 0)
                    )
                    self.usage["output_tokens"] += usage.get("output_tokens", 0)
                self.usage["cost"] += message.total_cost_usd or 0.0
                self.usage["turns"] += 1
                if self._config:
                    from . import audit

                    audit.log(
                        self._config,
                        "turn",
                        f"stop={message.subtype} turns={message.num_turns} "
                        f"duration={message.duration_ms}ms cost=${message.total_cost_usd or 0:.4f}",
                    )
                if message.is_error:
                    raise ProviderError(
                        f"The model backend reported an error: {message.result or message.subtype}"
                    )
        result.text = streamed or "\n".join(full_texts)
        if not streamed and result.text:
            # Streaming produced nothing (partial events off) — deliver at once.
            on_text(result.text)
        return result

    def close(self) -> None:
        try:
            self._call(self._client.disconnect(), timeout=10)
        except Exception:
            pass  # shutting down anyway
