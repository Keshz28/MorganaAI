"""Scheduled checks — the small units the heartbeat runs.

Each check is a function (config, params) -> str | None:
  return None when there's nothing worth the user's attention (the normal
  case — quiet by default), or a short plain message when there is.

Adding a check: write one function here, add it to CHECKS, and list it in
config.yaml under heartbeat.checks with a cadence and importance. No changes
to the heartbeat loop itself.
"""

import json
from datetime import datetime

import psutil

from .config import PROJECT_ROOT

_DUE_FORMATS = ("%Y-%m-%d %H:%M", "%Y-%m-%d")


def due_tasks(config: dict, params: dict) -> str | None:
    """Tasks whose due time has arrived. Dates in other formats are ignored
    (the model writes 'YYYY-MM-DD HH:MM' when the user gives a real time)."""
    path = PROJECT_ROOT / config["paths"]["data_dir"] / "tasks.json"
    if not path.exists():
        return None
    now = datetime.now()
    due = []
    for task in json.loads(path.read_text(encoding="utf-8-sig")):
        if task["done"] or not task.get("due"):
            continue
        for fmt in _DUE_FORMATS:
            try:
                when = datetime.strptime(task["due"], fmt)
            except ValueError:
                continue
            if when <= now:
                due.append(f"#{task['id']} {task['title']} (due {task['due']})")
            break
    if not due:
        return None
    return "Task(s) due: " + "; ".join(due)


def disk_space(config: dict, params: dict) -> str | None:
    """Warn when the system drive passes a fullness threshold."""
    threshold = params.get("threshold_percent", 90)
    usage = psutil.disk_usage("C:\\")
    if usage.percent < threshold:
        return None
    return f"Disk is {usage.percent:.0f}% full ({usage.free / 1e9:.0f} GB free)."


def battery_low(config: dict, params: dict) -> str | None:
    """Warn when on battery and below a charge threshold."""
    threshold = params.get("threshold_percent", 20)
    battery = psutil.sensors_battery()
    if battery is None or battery.power_plugged or battery.percent > threshold:
        return None
    return f"Battery at {battery.percent:.0f}% and not charging."


def job_radar(config: dict, params: dict) -> str | None:
    """Surface newly posted IT/freelance jobs from the open job boards."""
    from . import jobs

    new = jobs.find_new(config)
    if not new:
        return None
    top = new[: params.get("announce_count", 4)]
    lines = [f"{j['title']} @ {j['company'] or j['source']} ({j['location']})" for j in top]
    more = f" (+{len(new) - len(top)} more)" if len(new) > len(top) else ""
    return f"{len(new)} new IT job(s): " + "; ".join(lines) + more


def application_replies(config: dict, params: dict) -> str | None:
    """Notice replies to job applications Morgana has sent (Stage 4)."""
    from . import applications

    replies = applications.check_replies(config)
    if not replies:
        return None
    return "Reply to your application: " + "; ".join(replies)


CHECKS = {
    "due_tasks": due_tasks,
    "disk_space": disk_space,
    "battery_low": battery_low,
    "job_radar": job_radar,
    "application_replies": application_replies,
}
