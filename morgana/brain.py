"""The agent core — Morgana's brain.

One shared core, many ways in and out: a typed turn, a spoken turn (Tier 3),
and a heartbeat-initiated turn (Tier 5) all call run_turn(). If agent logic
ever needs to exist twice, something has gone wrong.
"""

import threading
from typing import Callable

from .provider import ModelProvider, ProviderError


class Morgana:
    def __init__(self, provider: ModelProvider, config: dict):
        self.provider = provider
        self.config = config
        # Transcript of this session's turns. The provider's session holds the
        # live conversation state; this record feeds later tiers (memory, logs).
        self.history: list[dict] = []
        # Turns can arrive from several doors at once (voice, typed, the face
        # UI). One brain, one conversation — serialize them.
        self._turn_lock = threading.Lock()

    def run_turn(
        self,
        user_text: str,
        on_text: Callable[[str], None],
        on_tool: Callable[[str, dict], None] | None = None,
    ) -> str:
        """One full turn: user text in, streamed reply out, transcript updated."""
        with self._turn_lock:
            try:
                result = self.provider.stream_turn(user_text, on_text, on_tool)
            except ProviderError:
                # Nothing recorded for a failed turn — the next attempt starts clean.
                raise
            self.history.append({"role": "user", "content": user_text})
            self.history.append({"role": "assistant", "content": result.text})
            return result.text
