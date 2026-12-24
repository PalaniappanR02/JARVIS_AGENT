from __future__ import annotations

import importlib.util
import ipaddress
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

from ..config import Settings


BROWSER_DISABLED_REASON = (
    "Public-page reading is temporarily disabled: the current DNS checks do not pin Chromium's actual connection "
    "to the validated public IP, and connection-level SSRF protection has not been implemented and tested."
)


@lru_cache(maxsize=8)
def browser_status(settings: Settings) -> dict:
    installed = importlib.util.find_spec("playwright") is not None
    executable_exists = False
    executable_path = None
    if installed:
        try:
            from playwright.sync_api import sync_playwright

            with sync_playwright() as playwright:
                executable = Path(playwright.chromium.executable_path)
                executable_path = str(executable)
                executable_exists = executable.is_file()
        except Exception:
            executable_exists = False
    return {
        "package_installed": installed,
        "chromium_installed": executable_exists,
        "public_page_read_enabled": False,
        "automation_enabled": False,
        "reason": BROWSER_DISABLED_REASON,
        "browser_profile_configured": bool(settings.browser_data_dir),
        "browser_profile_path": str(settings.browser_data_dir) if settings.browser_data_dir else None,
        "chromium_path": executable_path,
    }


def validate_browser_url(url: str) -> str:
    raw = url.strip()
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Only absolute HTTP or HTTPS URLs are supported")
    if parsed.username or parsed.password:
        raise ValueError("URLs containing credentials are blocked")
    host = parsed.hostname.lower().rstrip(".")
    if host in {"localhost", "localhost.localdomain"}:
        raise ValueError("Loopback destinations are blocked")
    if parsed.port not in {None, 80, 443}:
        raise ValueError("Non-standard destination ports are blocked")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None and not address.is_global:
        raise ValueError("Private, local, and reserved IP destinations are blocked")
    return parsed.geturl()


def read_public_page(settings: Settings, url: str, objective: str) -> dict:
    """Fail closed until Chromium connections can be pinned to validated IPs."""
    raise RuntimeError(BROWSER_DISABLED_REASON)
