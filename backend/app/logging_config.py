from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .state_paths import ensure_private_data_dir, open_state_fd, rotate_state_logs


class SecureRotatingFileHandler(RotatingFileHandler):
    """Rotating handler that opens the active file without following links."""

    def __init__(self, log_dir: Path, filename: str, *, max_bytes: int, backup_count: int):
        self._state_dir = ensure_private_data_dir(log_dir)
        self._state_name = filename
        super().__init__(
            str(self._state_dir / filename),
            mode="a",
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding="utf-8",
            delay=True,
        )

    def _open(self):
        descriptor = open_state_fd(
            self._state_dir,
            self._state_name,
            os.O_WRONLY | os.O_APPEND | os.O_CREAT,
            0o600,
        )
        return os.fdopen(descriptor, "a", encoding=self.encoding, errors=self.errors)

    def doRollover(self) -> None:
        if self.stream:
            self.stream.flush()
            self.stream.close()
            self.stream = None
        rotate_state_logs(self._state_dir, self._state_name, self.backupCount)
        if not self.delay:
            self.stream = self._open()


def configure_logging(data_dir: Path) -> None:
    safe_data_dir = ensure_private_data_dir(data_dir)
    log_dir = ensure_private_data_dir(safe_data_dir / "logs")
    root = logging.getLogger()
    if any(getattr(handler, "_jarvis_handler", False) for handler in root.handlers):
        return
    root.setLevel(logging.INFO)
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    file_handler = SecureRotatingFileHandler(log_dir, "jarvis.log", max_bytes=2_000_000, backup_count=3)
    # Open once during setup so a redirected or unsafe final component fails startup,
    # rather than surfacing only on the first later log message.
    file_handler.stream = file_handler._open()
    file_handler._jarvis_handler = True  # type: ignore[attr-defined]
    file_handler.setFormatter(formatter)
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    root.addHandler(file_handler)
    root.addHandler(console_handler)
