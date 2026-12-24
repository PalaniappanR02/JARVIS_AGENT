from __future__ import annotations

import multiprocessing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.instance_lock import DataDirectoryLock
from app.main import create_app


def _hold_data_lock(data_dir: str, acquired, stop) -> None:
    lock = DataDirectoryLock(Path(data_dir))
    lock.acquire()
    acquired.set()
    stop.wait(30)
    lock.release()


def _settings(tmp_path: Path) -> Settings:
    data = tmp_path / "data"
    workspace = tmp_path / "workspace"
    downloads = tmp_path / "Downloads"
    workspace.mkdir()
    downloads.mkdir()
    return Settings(
        data_dir=data,
        workspace_dir=workspace,
        ollama_url="http://127.0.0.1:9",
        ollama_model="test-model",
        api_token="instance-lock-test-token",
        cors_origins=("http://127.0.0.1:5173",),
        browser_data_dir=data / "browser-profile",
        downloads_dir=downloads,
    )


def test_lock_excludes_second_owner_and_releases_explicitly(tmp_path: Path) -> None:
    first = DataDirectoryLock(tmp_path / "data")
    second = DataDirectoryLock(tmp_path / "data")
    first.acquire()
    try:
        with pytest.raises(RuntimeError, match="already owns this data directory"):
            second.acquire()
    finally:
        first.release()
    second.acquire()
    second.release()


def test_fastapi_refuses_second_instance_using_same_data_directory(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    first = TestClient(create_app(settings))
    first.__enter__()
    try:
        with pytest.raises(RuntimeError, match="already owns this data directory"):
            with TestClient(create_app(settings)):
                pass
        assert first.get("/health").status_code == 200
    finally:
        first.__exit__(None, None, None)


def test_os_releases_lock_after_process_termination(tmp_path: Path) -> None:
    context = multiprocessing.get_context("spawn")
    acquired = context.Event()
    stop = context.Event()
    data_dir = tmp_path / "crash-data"
    process = context.Process(target=_hold_data_lock, args=(str(data_dir), acquired, stop))
    process.start()
    recovered = DataDirectoryLock(data_dir)
    try:
        assert acquired.wait(10), "child process did not acquire the data-directory lock"
        with pytest.raises(RuntimeError, match="already owns this data directory"):
            recovered.acquire()
        process.terminate()
        process.join(10)
        assert not process.is_alive(), "child process did not terminate"
        assert process.exitcode is not None
        recovered.acquire()
    finally:
        if process.is_alive():
            process.terminate()
            process.join(10)
        recovered.release()
