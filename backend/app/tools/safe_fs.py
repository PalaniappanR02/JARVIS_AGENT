from __future__ import annotations

import hashlib
import os
import stat
from contextlib import contextmanager
from pathlib import Path
from typing import Iterable, Iterator


class FilesystemSafetyError(OSError):
    """Filesystem operation rejected because its identity or boundary was unsafe."""


class UnsupportedFilesystemPlatform(FilesystemSafetyError):
    """The platform lacks the handle-relative primitives required by this module."""


class FileChangedError(FilesystemSafetyError):
    """A file changed identity or metadata while it was being read."""


class FileTooLargeError(FilesystemSafetyError):
    """A file exceeded its configured read budget."""


FILESYSTEM_DISABLED_REASON = (
    "Filesystem tools are disabled on Windows in this build because portable, tested, "
    "handle-relative NTFS reparse-point protection is not available."
)
FILESYSTEM_UNSUPPORTED_REASON = (
    "Filesystem tools are disabled because this platform lacks the required "
    "directory-descriptor and no-follow operations."
)
FILESYSTEM_WRITE_DISABLED_REASON = (
    "files.create_text is disabled on all platforms: POSIX directory descriptors pin a directory object "
    "but do not prevent a concurrent rename of the workspace or parent outside its configured path; "
    "this build has no tested atomic beneath-root creation primitive. Read-only file tools remain available only on platforms supporting their filesystem foundation."
)


def secure_relative_fs_available() -> bool:
    """Whether this runtime has the primitives used for anchored POSIX traversal."""
    return (
        os.name != "nt"
        and hasattr(os, "O_NOFOLLOW")
        and hasattr(os, "O_DIRECTORY")
        and os.open in os.supports_dir_fd
        and os.stat in os.supports_dir_fd
        and os.scandir in os.supports_fd
    )


def _platform_unavailable_reason(platform_name: str, primitives_available: bool) -> str | None:
    if primitives_available:
        return None
    return FILESYSTEM_DISABLED_REASON if platform_name == "nt" else FILESYSTEM_UNSUPPORTED_REASON


def filesystem_unavailable_reason() -> str | None:
    return _platform_unavailable_reason(os.name, secure_relative_fs_available())


def _require_secure_relative_fs() -> None:
    reason = _platform_unavailable_reason(os.name, secure_relative_fs_available())
    if reason:
        raise UnsupportedFilesystemPlatform(reason)


def file_identity(info: os.stat_result) -> tuple[int, int, int, int, int, int]:
    """Return fields that must remain stable across an opened-file operation."""
    return (
        info.st_dev,
        info.st_ino,
        info.st_size,
        getattr(info, "st_mtime_ns", int(info.st_mtime * 1_000_000_000)),
        getattr(info, "st_ctime_ns", int(info.st_ctime * 1_000_000_000)),
        info.st_nlink,
    )


def _directory_flags() -> int:
    return os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)


def _open_absolute_directory(path: Path) -> int:
    """Open every absolute path component without following a symlink."""
    anchor = path.anchor
    if not anchor:
        raise FilesystemSafetyError("A configured filesystem root must be absolute")
    flags = _directory_flags()
    descriptor = os.open(anchor, flags)
    try:
        for component in path.parts[1:]:
            if component in {"", ".", ".."}:
                raise FilesystemSafetyError("Invalid configured root path component")
            next_descriptor = os.open(component, flags, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = next_descriptor
            info = os.fstat(descriptor)
            if not stat.S_ISDIR(info.st_mode):
                raise FilesystemSafetyError("A configured root path component is not a directory")
        return descriptor
    except Exception:
        os.close(descriptor)
        raise


class SafeRoot:
    """A pinned directory root with no-follow, descriptor-relative child operations.

    On POSIX, every user-selected component is opened relative to a retained root
    descriptor with O_NOFOLLOW. Cross-device children and regular files with
    multiple hard links are rejected. On Windows this class fails closed until
    equivalent NT handle-relative traversal can be implemented and exercised.
    """

    def __init__(self, path: Path | str):
        _require_secure_relative_fs()
        self.path = Path(os.path.abspath(os.fspath(path)))
        self.fd = _open_absolute_directory(self.path)
        self.root_info = os.fstat(self.fd)
        if not stat.S_ISDIR(self.root_info.st_mode):
            os.close(self.fd)
            raise FilesystemSafetyError("The configured root is not a directory")
        self.device = self.root_info.st_dev
        self._closed = False

    def close(self) -> None:
        if not self._closed:
            os.close(self.fd)
            self._closed = True

    def __enter__(self) -> SafeRoot:
        if self._closed:
            raise FilesystemSafetyError("The filesystem root handle is closed")
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()

    @staticmethod
    def _validate_component(component: str) -> None:
        if not isinstance(component, str) or component in {"", ".", ".."} or "/" in component or "\x00" in component:
            raise FilesystemSafetyError("Invalid relative path component")

    @classmethod
    def _components(cls, components: Iterable[str]) -> tuple[str, ...]:
        result = tuple(components)
        for component in result:
            cls._validate_component(component)
        return result

    def open_directory(self, components: Iterable[str] = ()) -> int:
        """Open a descendant directory and return a caller-owned descriptor."""
        parts = self._components(components)
        descriptor = os.dup(self.fd)
        try:
            for component in parts:
                next_descriptor = os.open(component, _directory_flags(), dir_fd=descriptor)
                info = os.fstat(next_descriptor)
                if not stat.S_ISDIR(info.st_mode) or info.st_dev != self.device:
                    os.close(next_descriptor)
                    raise FilesystemSafetyError("A directory component is not a safe descendant of the selected root")
                os.close(descriptor)
                descriptor = next_descriptor
            return descriptor
        except Exception:
            os.close(descriptor)
            raise

    def open_directory_entry(self, parent_fd: int, name: str, expected: os.stat_result) -> int:
        """Open a directory entry without following links and confirm its identity."""
        self._validate_component(name)
        descriptor = os.open(name, _directory_flags(), dir_fd=parent_fd)
        try:
            info = os.fstat(descriptor)
            if not stat.S_ISDIR(info.st_mode) or info.st_dev != self.device:
                raise FilesystemSafetyError("A directory entry crossed the selected filesystem boundary")
            if (info.st_dev, info.st_ino) != (expected.st_dev, expected.st_ino):
                raise FileChangedError("A directory entry changed during traversal")
            return descriptor
        except Exception:
            os.close(descriptor)
            raise

    @contextmanager
    def scandir(self, directory_fd: int) -> Iterator[os.ScandirIterator]:
        """Enumerate a pinned directory and close the temporary descriptor afterward."""
        descriptor = os.dup(directory_fd)
        try:
            with os.scandir(descriptor) as entries:
                yield entries
        finally:
            os.close(descriptor)

    def open_file(
        self,
        components: Iterable[str],
        *,
        create_exclusive: bool = False,
        expected_identity: tuple[int, int, int, int, int, int] | None = None,
    ) -> int:
        """Open one regular file relative to the pinned root, without following links."""
        parts = self._components(components)
        if not parts:
            raise FilesystemSafetyError("A file path is required")
        parent_fd = self.open_directory(parts[:-1])
        descriptor = -1
        try:
            flags = getattr(os, "O_CLOEXEC", 0) | os.O_NOFOLLOW
            if create_exclusive:
                flags |= os.O_WRONLY | os.O_CREAT | os.O_EXCL
                descriptor = os.open(parts[-1], flags, 0o600, dir_fd=parent_fd)
            else:
                flags |= os.O_RDONLY
                descriptor = os.open(parts[-1], flags, dir_fd=parent_fd)
            info = os.fstat(descriptor)
            if not stat.S_ISREG(info.st_mode) or info.st_dev != self.device:
                raise FilesystemSafetyError("The selected entry is not a regular file beneath the configured root")
            if info.st_nlink != 1:
                raise FilesystemSafetyError("Files with multiple hard links are not accessed")
            if expected_identity is not None and file_identity(info) != expected_identity:
                raise FileChangedError("A file changed identity or metadata after discovery")
            result = descriptor
            descriptor = -1
            return result
        finally:
            if descriptor >= 0:
                os.close(descriptor)
            os.close(parent_fd)

    def exists(self, components: Iterable[str]) -> bool:
        """Check one relative path without following a final symlink."""
        parts = self._components(components)
        if not parts:
            return True
        try:
            parent_fd = self.open_directory(parts[:-1])
        except FileNotFoundError:
            return False
        try:
            try:
                os.stat(parts[-1], dir_fd=parent_fd, follow_symlinks=False)
                return True
            except FileNotFoundError:
                return False
        finally:
            os.close(parent_fd)


def sha256_open_file(
    descriptor: int,
    max_bytes: int,
    expected_identity: tuple[int, int, int, int, int, int] | None = None,
) -> tuple[str, int]:
    """Hash a pinned regular-file handle and reject over-budget or changing files."""
    if not isinstance(max_bytes, int) or isinstance(max_bytes, bool) or max_bytes < 0:
        raise FilesystemSafetyError("A non-negative integer hash budget is required")
    before = os.fstat(descriptor)
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
        raise FilesystemSafetyError("Only single-link regular files can be hashed")
    before_identity = file_identity(before)
    if expected_identity is not None and before_identity != expected_identity:
        raise FileChangedError("A file changed identity or metadata before hashing")
    if before.st_size > max_bytes:
        raise FileTooLargeError("A file exceeded the duplicate-scan byte budget")

    os.lseek(descriptor, 0, os.SEEK_SET)
    digest = hashlib.sha256()
    bytes_read = 0
    while True:
        block = os.read(descriptor, min(1024 * 1024, max_bytes - bytes_read + 1))
        if not block:
            break
        bytes_read += len(block)
        if bytes_read > max_bytes:
            raise FileTooLargeError("A file exceeded the duplicate-scan byte budget while being read")
        digest.update(block)

    after = os.fstat(descriptor)
    if file_identity(after) != before_identity or bytes_read != before.st_size:
        raise FileChangedError("A file changed identity, size, or timestamps while being hashed")
    return digest.hexdigest(), bytes_read


def read_open_file(descriptor: int, max_bytes: int) -> bytes:
    """Read a pinned regular-file handle within a byte budget and verify stability."""
    if not isinstance(max_bytes, int) or isinstance(max_bytes, bool) or max_bytes < 0:
        raise FilesystemSafetyError("A non-negative integer read budget is required")
    before = os.fstat(descriptor)
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
        raise FilesystemSafetyError("Only single-link regular files can be read")
    identity = file_identity(before)
    if before.st_size > max_bytes:
        raise FileTooLargeError("A file exceeded the configured read budget")
    os.lseek(descriptor, 0, os.SEEK_SET)
    chunks: list[bytes] = []
    bytes_read = 0
    while True:
        block = os.read(descriptor, min(64 * 1024, max_bytes - bytes_read + 1))
        if not block:
            break
        bytes_read += len(block)
        if bytes_read > max_bytes:
            raise FileTooLargeError("A file exceeded the configured read budget while being read")
        chunks.append(block)
    after = os.fstat(descriptor)
    if file_identity(after) != identity or bytes_read != before.st_size:
        raise FileChangedError("A file changed identity, size, or timestamps while being read")
    return b"".join(chunks)
