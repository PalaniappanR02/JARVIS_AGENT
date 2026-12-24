from __future__ import annotations

import os
import stat
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


class StatePathError(OSError):
    """Application state path is redirected, non-private, or not a regular file."""


WINDOWS_STATE_PATH_LIMITATION = (
    "Windows state paths reject detected NTFS reparse points, but this build cannot "
    "independently verify the effective DACL or provide a tested handle-relative "
    "SQLite/log/lock implementation. Keep the data directory in the current user's "
    "private LocalAppData profile; Windows ACL behavior remains unverified."
)


def _absolute_path(path: Path | str) -> Path:
    result = Path(os.path.abspath(os.path.expanduser(os.fspath(path))))
    if not result.is_absolute() or result == Path(result.anchor):
        raise StatePathError("The JARVIS data directory must be an absolute, non-root path")
    return result


def _directory_flags() -> int:
    if os.name == "nt":
        raise StatePathError(WINDOWS_STATE_PATH_LIMITATION)
    required = ("O_DIRECTORY", "O_NOFOLLOW")
    if any(not hasattr(os, flag) for flag in required) or os.open not in os.supports_dir_fd:
        raise StatePathError("This platform lacks no-follow, handle-relative state-directory operations")
    return os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)


def _is_reparse_point(info: os.stat_result) -> bool:
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & reparse_flag)


def _check_windows_directory(path: Path, *, create: bool) -> Path:
    """Reject visible links/reparse points; ACL verification requires Windows runtime work."""
    current = Path(path.anchor)
    for component in path.parts[1:]:
        current = current / component
        try:
            info = current.lstat()
        except FileNotFoundError:
            if not create:
                raise
            try:
                current.mkdir(mode=0o700)
            except FileExistsError:
                pass
            info = current.lstat()
        if _is_reparse_point(info) or not stat.S_ISDIR(info.st_mode):
            raise StatePathError(f"A JARVIS state-directory component is a link, reparse point, or non-directory: {current}")
    return path


def _open_posix_data_directory(path: Path, *, create: bool) -> int:
    flags = _directory_flags()
    descriptor = os.open(path.anchor, flags)
    try:
        parts = path.parts[1:]
        if not parts:
            raise StatePathError("The JARVIS data directory cannot be the filesystem root")
        for index, component in enumerate(parts):
            try:
                child = os.open(component, flags, dir_fd=descriptor)
            except FileNotFoundError:
                if not create:
                    raise
                try:
                    os.mkdir(component, 0o700, dir_fd=descriptor)
                except FileExistsError:
                    pass
                child = os.open(component, flags, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
            info = os.fstat(descriptor)
            if not stat.S_ISDIR(info.st_mode):
                raise StatePathError("A JARVIS data-directory component is not a directory")
            if index == len(parts) - 1:
                if info.st_uid != os.geteuid():
                    raise StatePathError("The JARVIS data directory is not owned by the current user")
                os.fchmod(descriptor, 0o700)
                info = os.fstat(descriptor)
                if (info.st_mode & 0o777) != 0o700 or info.st_uid != os.geteuid():
                    raise StatePathError("The JARVIS data directory could not be restricted to mode 0700")
        return descriptor
    except Exception:
        os.close(descriptor)
        raise


def ensure_private_data_dir(path: Path | str, *, create: bool = True) -> Path:
    """Create/check a private state directory without resolving away symlinks.

    POSIX directories are traversed relative to no-follow directory descriptors;
    the leaf is owned by the current user and forced to mode 0700. Windows rejects
    detected reparse points, but ACL verification remains an explicit limitation.
    """
    absolute = _absolute_path(path)
    if os.name == "nt":
        return _check_windows_directory(absolute, create=create)
    descriptor = _open_posix_data_directory(absolute, create=create)
    try:
        _assert_directory_path_matches_fd(absolute, descriptor)
    finally:
        os.close(descriptor)
    return absolute


def _assert_directory_path_matches_fd(path: Path, descriptor: int) -> None:
    expected = os.fstat(descriptor)
    check = _open_posix_data_directory(path, create=False)
    try:
        actual = os.fstat(check)
        if (actual.st_dev, actual.st_ino) != (expected.st_dev, expected.st_ino):
            raise StatePathError("The JARVIS data-directory path changed during access")
    finally:
        os.close(check)


def _validate_leaf_name(name: str) -> None:
    if not isinstance(name, str) or not name or name in {".", ".."} or "/" in name or "\\" in name or "\x00" in name:
        raise StatePathError("A single safe state-file name is required")


def _validate_open_file(descriptor: int, name: str) -> os.stat_result:
    info = os.fstat(descriptor)
    if not stat.S_ISREG(info.st_mode):
        raise StatePathError(f"JARVIS state entry is not a regular file: {name}")
    if info.st_nlink != 1:
        raise StatePathError(f"JARVIS state entry has multiple hard links: {name}")
    if os.name != "nt":
        if info.st_uid != os.geteuid():
            raise StatePathError(f"JARVIS state entry is not owned by the current user: {name}")
        os.fchmod(descriptor, 0o600)
        info = os.fstat(descriptor)
        if (info.st_mode & 0o077) != 0:
            raise StatePathError(f"JARVIS state entry permissions are not private: {name}")
    return info


def _identity(info: os.stat_result) -> tuple[int, int]:
    return (info.st_dev, info.st_ino)


def _open_no_follow_directory(path: Path) -> int:
    """Open an absolute directory path component-by-component without chmod."""
    flags = _directory_flags()
    descriptor = os.open(path.anchor, flags)
    try:
        for component in path.parts[1:]:
            child = os.open(component, flags, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
            if not stat.S_ISDIR(os.fstat(descriptor).st_mode):
                raise StatePathError("A trusted application-file parent is not a directory")
        return descriptor
    except Exception:
        os.close(descriptor)
        raise


def open_state_fd(
    data_dir: Path | str,
    name: str,
    flags: int,
    mode: int = 0o600,
) -> int:
    """Open one private, regular state file, rejecting symlinks and hard links."""
    _validate_leaf_name(name)
    directory = ensure_private_data_dir(data_dir, create=True)
    if os.name == "nt":
        path = directory / name
        try:
            before = path.lstat()
        except FileNotFoundError:
            before = None
        if before is not None and _is_reparse_point(before):
            raise StatePathError(f"JARVIS state file is a symlink or NTFS reparse point: {path}")
        if before is not None and not stat.S_ISREG(before.st_mode):
            raise StatePathError(f"JARVIS state entry is not a regular file: {path}")
        win_flags = flags | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOINHERIT", 0)
        descriptor = os.open(path, win_flags, mode)
        try:
            opened = _validate_open_file(descriptor, name)
            current = path.lstat()
            if _is_reparse_point(current) or _identity(current) != _identity(opened):
                raise StatePathError(f"JARVIS state file changed identity during open: {path}")
            return descriptor
        except Exception:
            os.close(descriptor)
            raise

    parent_fd = _open_posix_data_directory(directory, create=False)
    descriptor = -1
    try:
        _assert_directory_path_matches_fd(directory, parent_fd)
        try:
            prior = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
        except FileNotFoundError:
            if not (flags & os.O_CREAT):
                raise
        else:
            if _is_reparse_point(prior) or not stat.S_ISREG(prior.st_mode):
                raise StatePathError(f"JARVIS state entry is not a safe regular file: {name}")
            if prior.st_nlink != 1 or prior.st_uid != os.geteuid():
                raise StatePathError(f"JARVIS state entry has unsafe ownership or link count: {name}")
        actual_flags = flags | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NONBLOCK", 0)
        descriptor = os.open(name, actual_flags, mode, dir_fd=parent_fd)
        opened = _validate_open_file(descriptor, name)
        current = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
        if _is_reparse_point(current) or _identity(current) != _identity(opened):
            raise StatePathError(f"JARVIS state file changed identity during open: {name}")
        _assert_directory_path_matches_fd(directory, parent_fd)
        result = descriptor
        descriptor = -1
        return result
    finally:
        if descriptor >= 0:
            os.close(descriptor)
        os.close(parent_fd)


def assert_state_file_safe(data_dir: Path | str, name: str, *, allow_missing: bool = False) -> os.stat_result | None:
    """Open and validate a state entry without following its final component."""
    try:
        descriptor = open_state_fd(data_dir, name, os.O_RDONLY)
    except FileNotFoundError:
        if allow_missing:
            return None
        raise
    try:
        return os.fstat(descriptor)
    finally:
        os.close(descriptor)


@contextmanager
def state_directory_fd(data_dir: Path | str) -> Iterator[int | None]:
    """Yield a verified POSIX directory descriptor; Windows yields None."""
    directory = ensure_private_data_dir(data_dir, create=True)
    if os.name == "nt":
        yield None
        return
    descriptor = _open_posix_data_directory(directory, create=False)
    try:
        _assert_directory_path_matches_fd(directory, descriptor)
        yield descriptor
        _assert_directory_path_matches_fd(directory, descriptor)
    finally:
        os.close(descriptor)


def validate_state_entry_at(directory_fd: int, name: str) -> os.stat_result | None:
    """Validate a log-rotation entry relative to the pinned private directory."""
    _validate_leaf_name(name)
    try:
        info = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
    except FileNotFoundError:
        return None
    if _is_reparse_point(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise StatePathError(f"JARVIS state entry is not a safe single-link regular file: {name}")
    if os.name != "nt" and (info.st_uid != os.geteuid() or (info.st_mode & 0o077)):
        raise StatePathError(f"JARVIS state entry is not private: {name}")
    return info


def rotate_state_logs(data_dir: Path | str, base_name: str, backup_count: int) -> None:
    """Rotate bounded log files using directory-relative operations on POSIX."""
    _validate_leaf_name(base_name)
    if not isinstance(backup_count, int) or backup_count < 0 or backup_count > 20:
        raise StatePathError("Invalid log backup count")
    directory = ensure_private_data_dir(data_dir, create=True)
    if os.name == "nt":
        # Windows profile ACLs and reparse-safe rename handles are not validated here.
        for i in range(1, backup_count + 1):
            candidate = directory / (base_name if i == 1 else f"{base_name}.{i - 1}")
            if candidate.exists():
                info = candidate.lstat()
                if _is_reparse_point(info) or not stat.S_ISREG(info.st_mode):
                    raise StatePathError(f"Unsafe Windows log rotation entry: {candidate}")
        for index in range(backup_count, 1, -1):
            src = directory / f"{base_name}.{index - 1}"
            dst = directory / f"{base_name}.{index}"
            if src.exists():
                if dst.exists():
                    dst.unlink()
                os.replace(src, dst)
        active = directory / base_name
        if active.exists():
            first = directory / f"{base_name}.1"
            if first.exists():
                first.unlink()
            os.replace(active, first)
        return

    with state_directory_fd(directory) as descriptor:
        assert descriptor is not None
        validate_state_entry_at(descriptor, base_name)
        for index in range(1, backup_count + 1):
            validate_state_entry_at(descriptor, f"{base_name}.{index}")
        for index in range(backup_count, 1, -1):
            source = f"{base_name}.{index - 1}"
            destination = f"{base_name}.{index}"
            if validate_state_entry_at(descriptor, source) is not None:
                if validate_state_entry_at(descriptor, destination) is not None:
                    os.unlink(destination, dir_fd=descriptor)
                os.rename(source, destination, src_dir_fd=descriptor, dst_dir_fd=descriptor)
        if validate_state_entry_at(descriptor, base_name) is not None:
            first = f"{base_name}.1"
            if validate_state_entry_at(descriptor, first) is not None:
                os.unlink(first, dir_fd=descriptor)
            os.rename(base_name, first, src_dir_fd=descriptor, dst_dir_fd=descriptor)


def read_regular_file_no_follow(path: Path | str, *, max_bytes: int = 1_000_000) -> bytes:
    """Read a trusted application file with final-component no-follow and stability checks."""
    file_path = Path(os.path.abspath(os.fspath(path)))
    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    parent_descriptor: int | None = None
    if os.name == "nt":
        _check_windows_directory(file_path.parent, create=False)
        try:
            before_path = file_path.lstat()
        except OSError as exc:
            raise StatePathError(f"Application file could not be inspected safely: {file_path}") from exc
        if _is_reparse_point(before_path):
            raise StatePathError(f"Application file is a link or reparse point: {file_path}")
        open_path = file_path
        descriptor = os.open(open_path, flags | getattr(os, "O_BINARY", 0))
    else:
        parent_descriptor = _open_no_follow_directory(file_path.parent)
        try:
            descriptor = os.open(file_path.name, flags, dir_fd=parent_descriptor)
        except Exception:
            os.close(parent_descriptor)
            raise
    try:
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode) or before.st_size > max_bytes:
            raise StatePathError(f"Application file is not a bounded regular file: {file_path}")
        if os.name == "nt":
            current = file_path.lstat()
        else:
            assert parent_descriptor is not None
            current = os.stat(file_path.name, dir_fd=parent_descriptor, follow_symlinks=False)
        if _is_reparse_point(current) or _identity(current) != _identity(before):
            raise StatePathError(f"Application file changed identity during open: {file_path}")
        chunks: list[bytes] = []
        total = 0
        while True:
            block = os.read(descriptor, min(65536, max_bytes - total + 1))
            if not block:
                break
            total += len(block)
            if total > max_bytes:
                raise StatePathError(f"Application file exceeds the configured read bound: {file_path}")
            chunks.append(block)
        after = os.fstat(descriptor)
        if _identity(after) != _identity(before) or after.st_size != before.st_size or total != before.st_size:
            raise StatePathError(f"Application file changed while being read: {file_path}")
        if os.name == "nt":
            current = file_path.lstat()
        else:
            assert parent_descriptor is not None
            current = os.stat(file_path.name, dir_fd=parent_descriptor, follow_symlinks=False)
        if _is_reparse_point(current) or _identity(current) != _identity(before):
            raise StatePathError(f"Application file path changed while being read: {file_path}")
        return b"".join(chunks)
    finally:
        os.close(descriptor)
        if parent_descriptor is not None:
            os.close(parent_descriptor)
