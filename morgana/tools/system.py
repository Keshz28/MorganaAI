"""System status — read-only PC checks (JARVIS's 'all systems nominal').

Consequential system control (opening apps, changing settings) comes later
and will sit behind the Tier 6 confirmation gate.
"""

import platform
from datetime import datetime

import psutil


def tools(config: dict):
    from . import Tool

    def system_status() -> str:
        vm = psutil.virtual_memory()
        disk = psutil.disk_usage("C:\\" if platform.system() == "Windows" else "/")
        lines = [
            f"Time: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
            f"CPU: {psutil.cpu_percent(interval=0.5):.0f}% in use",
            f"Memory: {vm.percent:.0f}% used ({vm.used / 1e9:.1f} of {vm.total / 1e9:.1f} GB)",
            f"Disk: {disk.percent:.0f}% used ({disk.free / 1e9:.0f} GB free)",
        ]
        battery = psutil.sensors_battery()
        if battery is not None:
            state = "charging" if battery.power_plugged else "on battery"
            lines.append(f"Battery: {battery.percent:.0f}% ({state})")
        return "\n".join(lines)

    return [
        Tool(
            name="system_status",
            description=(
                "Get the current status of this PC: time, CPU, memory, disk, and "
                "battery. Use when the user asks how the system is doing, whether "
                "everything is nominal, or about battery/CPU/memory/disk."
            ),
            schema={},
            func=system_status,
        ),
    ]
