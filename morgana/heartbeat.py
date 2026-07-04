"""The heartbeat — Morgana acting without being spoken to.

A background thread, separate from the conversation loop, that wakes on an
interval and runs whatever checks are due. Design rules from the spec:

- Quiet by default: checks return None almost always; findings land in the
  notices store. Only "interrupt" importance pokes the user, and never during
  quiet hours (those are held and shown on return instead).
- Survives restarts: each check's next-due time persists in
  data/schedule.json, so a restart resumes the schedule instead of resetting
  timers or firing everything at once.
- No pile-ups: checks run sequentially in this one thread; a slow check
  delays the next round rather than stacking runs.
- Never blocks on a human: checks are read-only observers. Anything
  consequential a check might one day trigger goes through the Tier 6 gate,
  which defaults to "do nothing and leave a note" when nobody answers.
- Relocatable: nothing here cares which machine it runs on — moving to an
  always-on host later is a copy, not a rewrite.

The kill switch (Tier 6) pauses this loop via pause()/resume().
"""

import json
import threading
from datetime import datetime, time as dtime, timedelta
from pathlib import Path
from typing import Callable

from . import notices
from .checks import CHECKS
from .config import PROJECT_ROOT


def _schedule_path(config: dict) -> Path:
    return PROJECT_ROOT / config["paths"]["data_dir"] / "schedule.json"


def in_quiet_hours(config: dict, now: datetime | None = None) -> bool:
    quiet = config["heartbeat"].get("quiet_hours")
    if not quiet:
        return False
    start = dtime.fromisoformat(quiet["start"])
    end = dtime.fromisoformat(quiet["end"])
    t = (now or datetime.now()).time()
    if start <= end:
        return start <= t < end
    return t >= start or t < end  # window crosses midnight


class Heartbeat(threading.Thread):
    def __init__(self, config: dict, on_interrupt: Callable[[str], None]):
        super().__init__(daemon=True, name="morgana-heartbeat")
        self.config = config
        self.on_interrupt = on_interrupt  # how an urgent notice reaches the user
        self.paused = threading.Event()  # set = paused (the Tier 6 kill switch)
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._schedule = self._load_schedule()

    # ---- schedule persistence ----

    def _load_schedule(self) -> dict[str, str]:
        path = _schedule_path(self.config)
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8-sig"))
        return {}

    def _save_schedule(self) -> None:
        path = _schedule_path(self.config)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self._schedule, indent=2), encoding="utf-8")

    # ---- the loop ----

    def run(self) -> None:
        interval = self.config["heartbeat"]["interval_seconds"]
        while not self._stop.is_set():
            if not self.paused.is_set():
                self._beat()
            self._wake.wait(timeout=interval)
            self._wake.clear()

    def _beat(self) -> None:
        now = datetime.now()
        for check_cfg in self.config["heartbeat"].get("checks", []):
            name = check_cfg["name"]
            func = CHECKS.get(name)
            if func is None:
                continue  # unknown check in config — skip, don't crash
            every = timedelta(minutes=float(check_cfg["every_minutes"]))

            due_str = self._schedule.get(name)
            if due_str is None:
                # First time this check exists: schedule it, don't fire on boot.
                self._schedule[name] = (now + every).isoformat(timespec="seconds")
                self._save_schedule()
                continue
            if datetime.fromisoformat(due_str) > now:
                continue

            # Persist next-due BEFORE running, so a crash mid-check can't refire.
            self._schedule[name] = (now + every).isoformat(timespec="seconds")
            self._save_schedule()

            try:
                finding = func(self.config, check_cfg)
            except Exception as e:  # noqa: BLE001 — a broken check must not kill the loop
                finding = None
                notices.add(self.config, name, f"Check failed: {e}", "log", key=f"{name}-error")
            if not finding:
                continue

            importance = check_cfg.get("importance", "log")
            notice = notices.add(self.config, name, finding, importance, key=f"{name}:{finding}")
            if notice is None:
                continue  # already holding an identical undismissed notice
            if importance == "interrupt" and not in_quiet_hours(self.config, now):
                self.on_interrupt(finding)
            # log importance (or quiet hours): stays in the calm list, shown on return

    # ---- controls ----

    def pause(self) -> None:
        self.paused.set()

    def resume(self) -> None:
        self.paused.clear()
        self._wake.set()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
