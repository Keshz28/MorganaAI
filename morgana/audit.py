"""The audit trail — a plain log of what Morgana did and why.

One line per event in data/audit.log: which tools ran, what the heartbeat
surfaced, what was asked for confirmation and how it was answered, and
per-turn usage so a runaway loop is visible immediately. When something
surprises you, this file is how you find out what happened.
"""

import threading
from datetime import datetime
from pathlib import Path

from .config import PROJECT_ROOT

_lock = threading.Lock()


def log(config: dict, event: str, detail: str) -> None:
    path = PROJECT_ROOT / config["paths"]["data_dir"] / "audit.log"
    stamp = datetime.now().isoformat(timespec="seconds")
    line = f"{stamp} | {event:<12} | {detail}\n"
    with _lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(line)
