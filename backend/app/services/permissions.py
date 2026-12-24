from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone

from ..tools.registry import READ_ONLY_ACTIONS

APPROVAL_TTL_MINUTES = 10


def approval_required(kind: str) -> bool:
    return kind not in READ_ONLY_ACTIONS


def action_digest(kind: str, args: dict) -> str:
    canonical = json.dumps({"kind": kind, "args": args}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def expires_at() -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=APPROVAL_TTL_MINUTES)).isoformat(timespec="seconds")


def is_expired(timestamp: str) -> bool:
    return datetime.fromisoformat(timestamp) <= datetime.now(timezone.utc)
