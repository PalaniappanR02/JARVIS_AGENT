from __future__ import annotations

import errno
import os
from pathlib import Path
from typing import BinaryIO

from .state_paths import StatePathError, ensure_private_data_dir, open_state_fd


class DataDirectoryLock:
    """Hold an OS-managed, non-blocking lock for one JARVIS data directory.

    The lock file is deliberately not removed on release. Ownership is the OS
    lock held on its open file handle, not the file's existence or PID text, so
    a crash releases ownership without risky stale-lock guessing or unlink races.
    The file is opened from the private data directory without following a final
    symlink/reparse point where the platform primitives permit that guarantee.
    """

    def __init__(self, data_dir: Path):
        self.data_dir = ensure_private_data_dir(data_dir)
        self.path = self.data_dir / ".jarvis-instance.lock"
        self._handle: BinaryIO | None = None

    def acquire(self) -> None:
        if self._handle is not None:
            raise RuntimeError("This JARVIS instance already holds its data-directory lock")
        try:
            descriptor = open_state_fd(
                self.data_dir,
                ".jarvis-instance.lock",
                os.O_RDWR | os.O_CREAT,
                0o600,
            )
            handle = os.fdopen(descriptor, "r+b")
        except OSError as exc:
            raise RuntimeError(f"Cannot safely open the JARVIS data-directory lock at {self.path}: {exc}") from exc

        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0, os.SEEK_END)
                if handle.tell() == 0:
                    handle.write(b"\0")
                    handle.flush()
                    os.fsync(handle.fileno())
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            handle.close()
            if isinstance(exc, BlockingIOError) or exc.errno in {errno.EACCES, errno.EAGAIN, errno.EDEADLK} or getattr(exc, "winerror", None) == 33:
                raise RuntimeError("Another JARVIS instance already owns this data directory; close it before starting another") from exc
            raise RuntimeError(f"Could not acquire the JARVIS data-directory lock at {self.path}: {exc}") from exc
        except Exception:
            handle.close()
            raise
        self._handle = handle

    def release(self) -> None:
        handle = self._handle
        if handle is None:
            return
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()
            self._handle = None

    def __enter__(self) -> DataDirectoryLock:
        self.acquire()
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.release()
