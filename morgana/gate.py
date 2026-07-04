"""The confirmation gate — consequential actions never run on assumed permission.

Sits between the model choosing a tool and the tool running (wired into the
provider's permission callback), so it covers typed, spoken, and
heartbeat-initiated actions alike.

Rules:
- Which tools are gated lives in config.yaml (safety.require_confirmation),
  plus anything the registry marks consequential — never hardcoded.
- Confirmation is per-action: approving one run approves nothing else.
- Never blocks forever: if nobody answers within the timeout, the action is
  denied and a note is left (safe default for heartbeat-initiated work).
- Every ask and its outcome goes to the audit log.
"""

import threading

from . import audit, notices


class Gate:
    def __init__(self, config: dict, registry: list):
        self.config = config
        safety = config.get("safety", {})
        from_config = set(safety.get("require_confirmation", []))
        from_registry = {t.name for t in registry if t.consequential}
        self.gated = from_config | from_registry
        self.timeout = safety.get("confirmation_timeout_seconds", 60)

    def confirm(self, tool_name: str, args: dict) -> tuple[bool, str]:
        """Ask the user, blocking up to the timeout. Returns (allowed, reason)."""
        audit.log(self.config, "gate-ask", f"{tool_name} {args}")
        answer = self._ask_console(
            f"\n[GATE] Morgana wants to run '{tool_name}' with {args}.\n"
            f"       Allow this once? [y/N] ",
            self.timeout,
        )
        if answer is None:
            audit.log(self.config, "gate-timeout", f"{tool_name} — denied by default")
            notices.add(
                self.config,
                "gate",
                f"Wanted to run '{tool_name}' but nobody answered within "
                f"{self.timeout}s — did nothing.",
                "log",
            )
            return False, "No answer within the timeout, so the action was not taken."
        if answer.strip().lower() in ("y", "yes"):
            audit.log(self.config, "gate-allow", tool_name)
            return True, ""
        audit.log(self.config, "gate-deny", tool_name)
        return False, "The user declined this action."

    @staticmethod
    def _ask_console(prompt: str, timeout: float) -> str | None:
        """input() with a timeout. None means nobody answered."""
        result: dict = {}

        def reader() -> None:
            try:
                result["answer"] = input(prompt)
            except EOFError:
                result["answer"] = ""

        thread = threading.Thread(target=reader, daemon=True)
        thread.start()
        thread.join(timeout)
        return result.get("answer")
