from __future__ import annotations

import platform
from datetime import datetime, timezone

import psutil


def get_system_status() -> dict:
    disk_path = "C:\\" if platform.system() == "Windows" else "/"
    disk = psutil.disk_usage(disk_path)
    boot_epoch = psutil.boot_time()
    cpu_percent = psutil.cpu_percent(interval=0.2)
    memory_percent = psutil.virtual_memory().percent
    findings = []
    if cpu_percent >= 90:
        findings.append({"severity": "warning", "metric": "cpu_percent", "value": cpu_percent, "threshold": 90, "message": "CPU utilization is very high."})
    if memory_percent >= 90:
        findings.append({"severity": "warning", "metric": "memory_percent", "value": memory_percent, "threshold": 90, "message": "Memory utilization is very high."})
    if disk.percent >= 95:
        findings.append({"severity": "critical", "metric": "disk_percent", "value": disk.percent, "threshold": 95, "message": "Disk space is critically low."})
    elif disk.percent >= 85:
        findings.append({"severity": "warning", "metric": "disk_percent", "value": disk.percent, "threshold": 85, "message": "Disk space is running low."})
    return {
        "platform": platform.platform(),
        "cpu_percent": cpu_percent,
        "memory_percent": memory_percent,
        "disk_percent": disk.percent,
        "disk_free_bytes": disk.free,
        "process_count": len(psutil.pids()),
        "boot_time_utc": datetime.fromtimestamp(boot_epoch, timezone.utc).isoformat(timespec="seconds"),
        "health_findings": findings,
        "health_status": "attention_required" if findings else "healthy",
        "health_thresholds": {"cpu_percent_warning": 90, "memory_percent_warning": 90, "disk_percent_warning": 85, "disk_percent_critical": 95},
    }
