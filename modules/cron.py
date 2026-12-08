"""
modules/cron.py

Cron job management.

Responsibilities:
- Read current user's crontab
- Update Deal Alert monitor schedule
- Ensure daily report job exists
"""

from __future__ import annotations

import shlex
import subprocess
import sys
from pathlib import Path

from modules.constants import PROJECT_ROOT
from modules.log import logger

MONITOR_TAG = "# DEAL_ALERT_MONITOR"
REPORT_TAG = "# DEAL_ALERT_REPORT"

CRONTAB_BIN = "/usr/bin/crontab"

PYTHON_BIN = Path(sys.executable)

MONITOR_SCRIPT = PROJECT_ROOT / "monitor.py"
REPORT_SCRIPT = PROJECT_ROOT / "report.py"
WINDOWS_MONITOR_TASK = "Deal Alert Monitor"
WINDOWS_REPORT_TASK = "Deal Alert Daily Report"


# ---------------------------------------------------------------------
# Private Helpers
# ---------------------------------------------------------------------


def _run(command: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        command,
        capture_output=True,
        text=True,
    )


def _is_windows() -> bool:
    return sys.platform == "win32"


def _create_windows_task(
    *,
    task_name: str,
    script: Path,
    schedule: str,
    modifier: int | None = None,
    start_time: str | None = None,
) -> None:
    command = [
        "schtasks.exe",
        "/Create",
        "/F",
        "/SC",
        schedule,
        "/TN",
        task_name,
        "/TR",
        f'"{PYTHON_BIN}" "{script}"',
    ]

    if modifier is not None:
        command.extend(["/MO", str(modifier)])

    if start_time is not None:
        command.extend(["/ST", start_time])

    result = _run(command)
    if result.returncode != 0:
        raise RuntimeError(
            f"Unable to create or update Windows task '{task_name}'.\n"
            f"{result.stderr or result.stdout}"
        )


def _read_crontab() -> list[str]:
    """
    Read current user's crontab.
    """

    result = _run([CRONTAB_BIN, "-l"])

    if result.returncode != 0:
        logger.info("No existing crontab found.")
        return []

    return result.stdout.splitlines()


def _write_crontab(lines: list[str]) -> None:
    """
    Replace current crontab.
    """

    content = "\n".join(lines) + "\n"

    process = subprocess.run(
        [CRONTAB_BIN, "-"],
        input=content,
        text=True,
        capture_output=True,
    )

    if process.returncode != 0:
        raise RuntimeError(
            f"Unable to update crontab.\n{process.stderr}"
        )


def _replace_job(
    lines: list[str],
    tag: str,
    new_job: str,
) -> list[str]:
    """
    Replace cron entry identified by tag.

    If tag doesn't exist, append new entry.
    """

    updated = False

    for index, line in enumerate(lines):

        if tag in line:
            lines[index] = new_job
            updated = True
            break

    if not updated:
        lines.append(new_job)

    return lines


def _build_monitor_entry(minutes: int) -> str:
    return (
        f"*/{minutes} * * * * "
        f"cd {shlex.quote(str(PROJECT_ROOT))} && "
        f"{shlex.quote(str(PYTHON_BIN))} {shlex.quote(str(MONITOR_SCRIPT))} "
        f">> {shlex.quote(str(PROJECT_ROOT / 'logs' / 'cron.log'))} 2>&1 "
        f"{MONITOR_TAG}"
    )


def _build_report_entry() -> str:
    return (
        f"0 14 * * * "
        f"cd {shlex.quote(str(PROJECT_ROOT))} && "
        f"{shlex.quote(str(PYTHON_BIN))} {shlex.quote(str(REPORT_SCRIPT))} "
        f">> {shlex.quote(str(PROJECT_ROOT / 'logs' / 'cron.log'))} 2>&1 "
        f"{REPORT_TAG}"
    )


# ---------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------


def update_monitor_frequency(minutes: int) -> None:
    """
    Update Deal Alert monitor cron frequency.
    """

    if minutes < 1 or minutes > 59:
        raise ValueError("Frequency must be between 1 and 59 minutes.")

    if _is_windows():
        _create_windows_task(
            task_name=WINDOWS_MONITOR_TASK,
            script=MONITOR_SCRIPT,
            schedule="MINUTE",
            modifier=minutes,
        )
        logger.info(
            "Monitor Task Scheduler job updated to every %s minute(s).",
            minutes,
        )
        return

    lines = _read_crontab()

    lines = _replace_job(
        lines,
        MONITOR_TAG,
        _build_monitor_entry(minutes),
    )

    _write_crontab(lines)

    logger.info(
        "Monitor cron updated to every %s minute(s).",
        minutes,
    )


def ensure_report_job() -> None:
    """
    Ensure daily report cron job exists.
    """

    if _is_windows():
        _create_windows_task(
            task_name=WINDOWS_REPORT_TASK,
            script=REPORT_SCRIPT,
            schedule="DAILY",
            start_time="14:00",
        )
        logger.info("Daily report Task Scheduler job ensured.")
        return

    lines = _read_crontab()

    lines = _replace_job(
        lines,
        REPORT_TAG,
        _build_report_entry(),
    )

    _write_crontab(lines)

    logger.info("Daily report cron ensured.")
