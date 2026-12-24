from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from app.config import Settings, load_settings
from app.database import Database
from app.instance_lock import DataDirectoryLock
from app.logging_config import SecureRotatingFileHandler
from app.state_paths import StatePathError, ensure_private_data_dir, open_state_fd, read_regular_file_no_follow


POSIX_STATE_TEST = pytest.mark.skipif(os.name == "nt", reason="This test asserts POSIX descriptor and mode semantics; Windows ACL/reparse tests require a Windows runtime")


def _settings(data_dir: Path, workspace: Path) -> Settings:
    data_dir.mkdir(parents=True, exist_ok=True)
    workspace.mkdir(parents=True, exist_ok=True)
    return Settings(
        data_dir=data_dir,
        workspace_dir=workspace,
        ollama_url="http://127.0.0.1:9",
        ollama_model="test-model",
        api_token="state-path-test-token",
        cors_origins=(),
        downloads_dir=workspace,
    )


def _symlink(link: Path, target: Path, *, directory: bool = False) -> None:
    try:
        link.symlink_to(target, target_is_directory=directory)
    except OSError as exc:
        pytest.skip(f"The disposable test filesystem does not permit symlink creation: {exc}")


@POSIX_STATE_TEST
def test_data_directory_and_state_file_are_restricted_to_owner(tmp_path: Path) -> None:
    directory = ensure_private_data_dir(tmp_path / "state-parent" / "JARVIS")
    assert stat.S_IMODE(directory.stat().st_mode) == 0o700
    descriptor = open_state_fd(directory, "probe.bin", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(descriptor, b"disposable")
    finally:
        os.close(descriptor)
    assert stat.S_IMODE((directory / "probe.bin").stat().st_mode) == 0o600


@POSIX_STATE_TEST
def test_preexisting_data_directory_symlink_is_rejected(tmp_path: Path) -> None:
    target = tmp_path / "outside-data"
    target.mkdir()
    link = tmp_path / "JARVIS"
    _symlink(link, target, directory=True)
    with pytest.raises(OSError):
        ensure_private_data_dir(link)
    assert list(target.iterdir()) == []


@POSIX_STATE_TEST
def test_trusted_schema_style_file_read_rejects_final_symlink(tmp_path: Path) -> None:
    victim = tmp_path / "external-schema.sql"
    victim.write_text("external schema sentinel", encoding="utf-8")
    link = tmp_path / "schema.sql"
    _symlink(link, victim)
    with pytest.raises(OSError):
        read_regular_file_no_follow(link, max_bytes=1024)
    assert victim.read_text(encoding="utf-8") == "external schema sentinel"


@POSIX_STATE_TEST
def test_api_token_final_symlink_is_not_read_or_written(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = ensure_private_data_dir(tmp_path / "data")
    victim = tmp_path / "external-token.txt"
    victim.write_text("external sentinel\n", encoding="utf-8")
    _symlink(data / "api-token.txt", victim)
    monkeypatch.setenv("JARVIS_DATA_DIR", str(data))
    monkeypatch.delenv("JARVIS_API_TOKEN", raising=False)
    with pytest.raises(OSError):
        load_settings()
    assert victim.read_text(encoding="utf-8") == "external sentinel\n"


@POSIX_STATE_TEST
def test_api_token_creation_uses_private_directory_and_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = tmp_path / "token-state"
    workspace = tmp_path / "workspace"
    monkeypatch.setenv("JARVIS_DATA_DIR", str(data))
    monkeypatch.setenv("JARVIS_WORKSPACE", str(workspace))
    monkeypatch.delenv("JARVIS_API_TOKEN", raising=False)
    settings = load_settings()
    token_path = settings.data_dir / "api-token.txt"
    assert settings.api_token
    assert stat.S_IMODE(settings.data_dir.stat().st_mode) == 0o700
    assert stat.S_IMODE(token_path.stat().st_mode) == 0o600
    assert token_path.read_text(encoding="utf-8").strip() == settings.api_token


@POSIX_STATE_TEST
def test_api_token_parent_substitution_fails_before_external_creation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.config as config_module

    parent = tmp_path / "parent"
    data = ensure_private_data_dir(parent / "data")
    held_parent = tmp_path / "held-parent"
    outside = tmp_path / "outside"
    outside.mkdir()
    original_open = config_module.open_state_fd
    substituted = False

    def substitute_before_open(data_dir, name, flags, mode=0o600):
        nonlocal substituted
        if name == "api-token.txt" and not substituted:
            parent.rename(held_parent)
            _symlink(parent, outside, directory=True)
            substituted = True
        return original_open(data_dir, name, flags, mode)

    monkeypatch.setattr(config_module, "open_state_fd", substitute_before_open)
    with pytest.raises(OSError):
        config_module._create_api_token(data)
    assert substituted
    assert not (outside / "data" / "api-token.txt").exists()
    assert not (held_parent / "data" / "api-token.txt").exists()


@POSIX_STATE_TEST
def test_database_final_symlink_is_rejected_without_touching_target(tmp_path: Path) -> None:
    data = ensure_private_data_dir(tmp_path / "db-data")
    workspace = tmp_path / "workspace"
    settings = _settings(data, workspace)
    victim = tmp_path / "external.db"
    victim.write_bytes(b"external database sentinel")
    _symlink(data / "jarvis.db", victim)
    with pytest.raises(OSError):
        Database(settings).initialize()
    assert victim.read_bytes() == b"external database sentinel"


@pytest.mark.parametrize("sidecar", ["jarvis.db-wal", "jarvis.db-shm"])
@POSIX_STATE_TEST
def test_database_sidecar_symlink_is_rejected(tmp_path: Path, sidecar: str) -> None:
    data = ensure_private_data_dir(tmp_path / "db-data")
    settings = _settings(data, tmp_path / "workspace")
    database = Database(settings)
    database.initialize()
    victim = tmp_path / f"external-{sidecar}"
    victim.write_bytes(b"external sidecar sentinel")
    _symlink(data / sidecar, victim)
    with pytest.raises(OSError):
        with database.connect():
            pass
    assert victim.read_bytes() == b"external sidecar sentinel"


@POSIX_STATE_TEST
def test_database_parent_substitution_fails_before_sqlite_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.database as database_module

    parent = tmp_path / "db-parent"
    data = ensure_private_data_dir(parent / "data")
    database = Database(_settings(data, tmp_path / "workspace"))
    held_parent = tmp_path / "held-db-parent"
    outside = tmp_path / "outside"
    outside.mkdir()
    original_open = database_module.open_state_fd
    substituted = False

    def substitute_before_open(data_dir, name, flags, mode=0o600):
        nonlocal substituted
        if name == "jarvis.db" and not substituted:
            parent.rename(held_parent)
            _symlink(parent, outside, directory=True)
            substituted = True
        return original_open(data_dir, name, flags, mode)

    monkeypatch.setattr(database_module, "open_state_fd", substitute_before_open)
    with pytest.raises(OSError):
        with database.connect():
            pass
    assert substituted
    assert not (outside / "data" / "jarvis.db").exists()
    assert not (held_parent / "data" / "jarvis.db").exists()


@POSIX_STATE_TEST
def test_log_final_symlink_is_rejected_without_touching_target(tmp_path: Path) -> None:
    data = ensure_private_data_dir(tmp_path / "log-data")
    log_dir = ensure_private_data_dir(data / "logs")
    victim = tmp_path / "external.log"
    victim.write_text("external log sentinel\n", encoding="utf-8")
    _symlink(log_dir / "jarvis.log", victim)
    handler = SecureRotatingFileHandler(log_dir, "jarvis.log", max_bytes=100, backup_count=3)
    with pytest.raises(OSError):
        handler._open()
    assert victim.read_text(encoding="utf-8") == "external log sentinel\n"


@POSIX_STATE_TEST
def test_log_directory_symlink_is_rejected_without_external_creation(tmp_path: Path) -> None:
    data = ensure_private_data_dir(tmp_path / "log-parent-data")
    outside = tmp_path / "outside-logs"
    outside.mkdir()
    _symlink(data / "logs", outside, directory=True)
    with pytest.raises(OSError):
        SecureRotatingFileHandler(data / "logs", "jarvis.log", max_bytes=100, backup_count=3)
    assert list(outside.iterdir()) == []


@POSIX_STATE_TEST
def test_log_rotation_preserves_bounded_backup_behavior(tmp_path: Path) -> None:
    data = ensure_private_data_dir(tmp_path / "rotation-data")
    log_dir = ensure_private_data_dir(data / "logs")
    handler = SecureRotatingFileHandler(log_dir, "jarvis.log", max_bytes=8, backup_count=2)
    try:
        handler.stream = handler._open()
        handler.stream.write("first record\n")
        handler.stream.flush()
        handler.doRollover()
        assert handler.stream is None
        handler.stream = handler._open()
        handler.stream.write("second record\n")
        handler.stream.flush()
    finally:
        handler.close()
    assert (log_dir / "jarvis.log.1").read_text(encoding="utf-8") == "first record\n"
    assert (log_dir / "jarvis.log").read_text(encoding="utf-8") == "second record\n"


@POSIX_STATE_TEST
def test_lock_final_symlink_is_rejected_without_touching_target(tmp_path: Path) -> None:
    data = ensure_private_data_dir(tmp_path / "lock-data")
    victim = tmp_path / "external.lock"
    victim.write_bytes(b"external lock sentinel")
    _symlink(data / ".jarvis-instance.lock", victim)
    lock = DataDirectoryLock(data)
    with pytest.raises(RuntimeError, match="safely open"):
        lock.acquire()
    assert victim.read_bytes() == b"external lock sentinel"


@POSIX_STATE_TEST
def test_lock_data_directory_parent_substitution_is_rejected(tmp_path: Path) -> None:
    parent = tmp_path / "lock-parent"
    data = ensure_private_data_dir(parent / "data")
    held_parent = tmp_path / "held-lock-parent"
    outside = tmp_path / "outside"
    outside.mkdir()
    parent.rename(held_parent)
    _symlink(parent, outside, directory=True)
    with pytest.raises(OSError):
        DataDirectoryLock(data)
    assert not (outside / "data" / ".jarvis-instance.lock").exists()
    assert not (held_parent / "data" / ".jarvis-instance.lock").exists()
