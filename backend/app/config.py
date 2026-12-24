from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from .state_paths import StatePathError, ensure_private_data_dir, open_state_fd


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    workspace_dir: Path
    ollama_url: str
    ollama_model: str
    api_token: str
    cors_origins: tuple[str, ...]
    browser_data_dir: Path | None = None
    downloads_dir: Path | None = None


def _default_data_dir() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "JARVIS"
    return Path.home() / ".local" / "share" / "JARVIS"


def validate_ollama_url(raw_url: str) -> str:
    """Accept only plain HTTP loopback origins for the local Ollama service."""
    try:
        parsed = urlsplit(raw_url.strip())
        host = (parsed.hostname or "").lower()
        port = parsed.port
    except ValueError as exc:
        raise ValueError("Ollama URL must be a valid loopback HTTP URL") from exc
    if (
        parsed.scheme != "http"
        or host not in {"127.0.0.1", "localhost", "::1"}
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
        or (port is not None and not 1 <= port <= 65535)
    ):
        raise ValueError("Ollama must use a plain HTTP loopback URL without credentials or a path")
    return f"http://{parsed.netloc}".rstrip("/")


def _read_api_token(data_dir: Path) -> str:
    descriptor = open_state_fd(data_dir, "api-token.txt", os.O_RDONLY)
    try:
        chunks: list[bytes] = []
        total = 0
        while True:
            block = os.read(descriptor, min(1024, 4097 - total))
            if not block:
                break
            total += len(block)
            if total > 4096:
                raise StatePathError("The API-token file exceeds its allowed size")
            chunks.append(block)
        try:
            token = b"".join(chunks).decode("utf-8").strip()
        except UnicodeDecodeError as exc:
            raise StatePathError("The API-token file is not valid UTF-8") from exc
        if not token:
            raise StatePathError("The API-token file is empty")
        return token
    finally:
        os.close(descriptor)


def _create_api_token(data_dir: Path) -> str:
    token = secrets.token_urlsafe(32)
    try:
        descriptor = open_state_fd(
            data_dir,
            "api-token.txt",
            os.O_WRONLY | os.O_CREAT | os.O_EXCL,
            0o600,
        )
    except FileExistsError:
        # Another local starter may have won exclusive creation; only read its safe file.
        return _read_api_token(data_dir)
    try:
        payload = (token + "\n").encode("utf-8")
        offset = 0
        while offset < len(payload):
            written = os.write(descriptor, payload[offset:])
            if written <= 0:
                raise OSError("Short write while creating the API-token file")
            offset += written
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    return token


def load_settings() -> Settings:
    ollama_url = validate_ollama_url(os.environ.get("JARVIS_OLLAMA_URL", "http://127.0.0.1:11434"))
    configured_data_dir = os.environ.get("JARVIS_DATA_DIR", _default_data_dir())
    data_dir = ensure_private_data_dir(Path(configured_data_dir).expanduser())
    workspace_dir = Path(os.environ.get("JARVIS_WORKSPACE", Path.home() / "JARVISWorkspace")).expanduser().resolve()
    downloads_dir = Path(os.environ.get("JARVIS_DOWNLOADS", Path.home() / "Downloads")).expanduser().resolve()
    browser_data_dir = data_dir / "browser-profile"
    workspace_dir.mkdir(parents=True, exist_ok=True)

    token = os.environ.get("JARVIS_API_TOKEN", "").strip()
    if not token:
        try:
            token = _read_api_token(data_dir)
        except FileNotFoundError:
            token = _create_api_token(data_dir)
        print(f"JARVIS API token file: {data_dir / 'api-token.txt'}")

    raw_origins = os.environ.get(
        "JARVIS_CORS_ORIGINS",
        "http://127.0.0.1:5173,http://localhost:5173,http://127.0.0.1:8000,http://localhost:8000",
    )
    origins = tuple(origin.strip() for origin in raw_origins.split(",") if origin.strip())
    return Settings(
        data_dir=data_dir,
        workspace_dir=workspace_dir,
        ollama_url=ollama_url,
        ollama_model=os.environ.get("JARVIS_OLLAMA_MODEL", "llama3.2:3b"),
        api_token=token,
        cors_origins=origins,
        browser_data_dir=browser_data_dir,
        downloads_dir=downloads_dir,
    )
