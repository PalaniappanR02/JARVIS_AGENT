from __future__ import annotations

import os
import stat as stat_module
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from ..config import Settings
from .safe_fs import (
    FILESYSTEM_WRITE_DISABLED_REASON,
    FileChangedError,
    FileTooLargeError,
    FilesystemSafetyError,
    SafeRoot,
    UnsupportedFilesystemPlatform,
    file_identity,
    sha256_open_file,
)


class ToolError(Exception):
    pass


CATEGORIES = {
    "Documents": {".doc", ".docx", ".odt", ".pdf", ".ppt", ".pptx", ".rtf", ".txt", ".xls", ".xlsx", ".csv", ".md"},
    "Images": {".bmp", ".gif", ".heic", ".jpeg", ".jpg", ".png", ".svg", ".tif", ".tiff", ".webp"},
    "Audio": {".aac", ".flac", ".m4a", ".mp3", ".ogg", ".wav", ".wma"},
    "Video": {".avi", ".mkv", ".mov", ".mp4", ".mpeg", ".webm", ".wmv"},
    "Archives": {".7z", ".bz2", ".gz", ".rar", ".tar", ".zip"},
    "Code": {".c", ".cpp", ".cs", ".go", ".java", ".js", ".json", ".py", ".rb", ".rs", ".ts", ".tsx", ".xml", ".yaml", ".yml"},
}
ACHIEVEMENT_TERMS = ("certificate", "certification", "diploma", "credential", "achievement")
MAX_DIRECTORY_ENTRIES = 25_000
MAX_NEW_TEXT_BYTES = 50_000


@contextmanager
def _safe_root(settings: Settings, root_name: str) -> Iterator[SafeRoot]:
    if root_name == "workspace":
        configured = settings.workspace_dir
    elif root_name == "downloads":
        configured = getattr(settings, "downloads_dir", None)
        if configured is None:
            raise ToolError("The Downloads root is not configured")
    else:
        raise ToolError("Only the workspace and Downloads roots are allowed")

    path = Path(os.path.abspath(os.fspath(configured)))
    home = Path(os.path.abspath(os.fspath(Path.home())))
    if path == Path(path.anchor) or path == home or path in home.parents:
        raise ToolError("The configured file root is too broad; choose a dedicated workspace or Downloads folder")

    try:
        root = SafeRoot(path)
    except UnsupportedFilesystemPlatform as exc:
        raise ToolError(str(exc)) from exc
    except OSError as exc:
        raise ToolError(f"The configured {root_name} folder cannot be opened safely: {type(exc).__name__}") from exc
    try:
        yield root
    finally:
        root.close()


def _safe_relative_path(raw: str, *, allow_dot: bool = False) -> tuple[str, ...]:
    if not isinstance(raw, str) or not raw.strip():
        raise ToolError("A non-empty root-relative path is required")
    raw = raw.strip()
    if "\\" in raw or ":" in raw or raw.startswith("/"):
        raise ToolError("Use a relative path with forward slashes only")
    if raw == "." and allow_dot:
        return ()
    parts = tuple(raw.split("/"))
    if any(part in {"", ".", ".."} or part.startswith(".") for part in parts):
        raise ToolError("Parent traversal, hidden paths, and dot path segments are not allowed")
    return parts


def _safe_entry_name(name: str) -> bool:
    if not name or name.startswith(".") or "/" in name or "\\" in name or ":" in name:
        return False
    try:
        name.encode("utf-8", errors="strict")
    except UnicodeEncodeError:
        return False
    return True


def _public_inventory(internal: dict) -> dict:
    return {
        key: value
        for key, value in internal.items()
        if key != "_records"
    }


def _discover_in_root(
    root: SafeRoot,
    path: str,
    *,
    max_files: int,
    max_depth: int,
    max_entries: int,
) -> dict:
    start_parts = _safe_relative_path(path, allow_dot=True)
    try:
        start_fd = root.open_directory(start_parts)
    except OSError as exc:
        raise ToolError("Requested directory is unavailable or contains an unsafe path component") from exc
    else:
        os.close(start_fd)

    stack: list[tuple[tuple[str, ...], int]] = [(start_parts, 0)]
    records: list[dict] = []
    truncated = False
    entries_examined = 0
    skipped_links = 0
    skipped_hardlinks = 0
    skipped_cross_device = 0
    skipped_changed = 0
    finished = False

    while stack and not finished:
        folder_parts, depth = stack.pop()
        try:
            folder_fd = root.open_directory(folder_parts)
        except OSError:
            skipped_changed += 1
            continue
        try:
            try:
                with root.scandir(folder_fd) as entries:
                    for entry in entries:
                        if entries_examined >= max_entries:
                            truncated = True
                            finished = True
                            break
                        entries_examined += 1
                        if not _safe_entry_name(entry.name):
                            continue
                        try:
                            info = entry.stat(follow_symlinks=False)
                        except OSError:
                            skipped_changed += 1
                            continue
                        if stat_module.S_ISLNK(info.st_mode):
                            skipped_links += 1
                            continue
                        if info.st_dev != root.device:
                            skipped_cross_device += 1
                            continue
                        child_parts = folder_parts + (entry.name,)
                        if stat_module.S_ISDIR(info.st_mode):
                            if depth >= max_depth:
                                truncated = True
                                continue
                            try:
                                child_fd = root.open_directory_entry(folder_fd, entry.name, info)
                            except OSError:
                                skipped_changed += 1
                                continue
                            else:
                                os.close(child_fd)
                                stack.append((child_parts, depth + 1))
                            continue
                        if not stat_module.S_ISREG(info.st_mode):
                            continue
                        if info.st_nlink != 1:
                            skipped_hardlinks += 1
                            continue
                        if len(records) >= max_files:
                            truncated = True
                            finished = True
                            break
                        records.append({
                            "path": "/".join(child_parts),
                            "name": entry.name,
                            "extension": Path(entry.name).suffix.lower(),
                            "size_bytes": info.st_size,
                            "modified_at": info.st_mtime,
                            "_components": child_parts,
                            "_identity": file_identity(info),
                        })
            except OSError:
                skipped_changed += 1
        finally:
            os.close(folder_fd)

    return {
        "root": path,
        "root_name": "",
        "files": [{key: value for key, value in item.items() if not key.startswith("_")} for item in records],
        "file_count": len(records),
        "entries_examined": entries_examined,
        "truncated": truncated,
        "skipped_link_entries": skipped_links,
        "skipped_hardlink_files": skipped_hardlinks,
        "skipped_cross_device_entries": skipped_cross_device,
        "skipped_changed_entries": skipped_changed,
        "_records": records,
    }


def list_workspace(settings: Settings, path: str = ".", limit: int = 50, root: str = "workspace") -> dict:
    if not 1 <= limit <= 100:
        raise ToolError("limit must be between 1 and 100")
    parts = _safe_relative_path(path, allow_dot=True)
    with _safe_root(settings, root) as safe_root:
        try:
            folder_fd = safe_root.open_directory(parts)
        except OSError as exc:
            raise ToolError("Requested directory is unavailable or contains an unsafe path component") from exc
        items: list[dict] = []
        truncated = False
        entries_examined = 0
        skipped_links = 0
        skipped_hardlinks = 0
        skipped_cross_device = 0
        try:
            try:
                with safe_root.scandir(folder_fd) as entries:
                    for entry in entries:
                        if entries_examined >= MAX_DIRECTORY_ENTRIES:
                            truncated = True
                            break
                        entries_examined += 1
                        if len(items) >= limit:
                            truncated = True
                            break
                        if not _safe_entry_name(entry.name):
                            continue
                        try:
                            info = entry.stat(follow_symlinks=False)
                        except OSError:
                            continue
                        if stat_module.S_ISLNK(info.st_mode):
                            skipped_links += 1
                            continue
                        if info.st_dev != safe_root.device:
                            skipped_cross_device += 1
                            continue
                        is_directory = stat_module.S_ISDIR(info.st_mode)
                        if not is_directory and not stat_module.S_ISREG(info.st_mode):
                            continue
                        if not is_directory and info.st_nlink != 1:
                            skipped_hardlinks += 1
                            continue
                        if is_directory:
                            try:
                                child_fd = safe_root.open_directory_entry(folder_fd, entry.name, info)
                            except OSError:
                                continue
                            else:
                                os.close(child_fd)
                        item_path = "/".join(parts + (entry.name,))
                        items.append({
                            "name": entry.name,
                            "path": item_path,
                            "type": "directory" if is_directory else "file",
                            "size_bytes": info.st_size,
                        })
            except OSError as exc:
                raise ToolError("The selected directory could not be enumerated safely") from exc
        finally:
            os.close(folder_fd)
        return {
            "path": path,
            "root_name": root,
            "items": items,
            "truncated": truncated,
            "entries_examined": entries_examined,
            "root_label": safe_root.path.name,
            "skipped_link_entries": skipped_links,
            "skipped_hardlink_files": skipped_hardlinks,
            "skipped_cross_device_entries": skipped_cross_device,
        }


def create_new_text_file(settings: Settings, relative_path: str, content: str) -> dict:
    # A retained directory descriptor pins an object, not its location in the
    # configured tree. A concurrent rename can therefore redirect the write
    # before any post-write identity check. Keep this executor as an explicit
    # rejection point so stale or direct callers cannot bypass registry policy.
    raise ToolError(FILESYSTEM_WRITE_DISABLED_REASON)


def verify_created_text(settings: Settings, relative_path: str, expected_content: str) -> bool:
    """Return false because creation is disabled and must never be reported verified."""
    return False


def discover_files(
    settings: Settings,
    path: str = ".",
    *,
    root: str = "workspace",
    max_files: int = 2000,
    max_depth: int = 8,
    max_entries: int = MAX_DIRECTORY_ENTRIES,
) -> dict:
    if not 1 <= max_files <= 5000 or not 0 <= max_depth <= 12 or not 1 <= max_entries <= MAX_DIRECTORY_ENTRIES:
        raise ToolError("File scan limits are outside the allowed range")
    with _safe_root(settings, root) as safe_root:
        inventory = _discover_in_root(
            safe_root, path, max_files=max_files, max_depth=max_depth, max_entries=max_entries,
        )
        inventory["root_name"] = root
        return _public_inventory(inventory)


def find_by_name(
    settings: Settings,
    terms: list[str],
    path: str = ".",
    root: str = "workspace",
    *,
    max_files: int = 5000,
    max_depth: int = 10,
) -> dict:
    cleaned = [term.strip().casefold() for term in terms if term.strip()]
    if not cleaned:
        raise ToolError("At least one filename search term is required")
    inventory = discover_files(settings, path, root=root, max_files=max_files, max_depth=max_depth)
    matches = [item for item in inventory["files"] if any(term in item["name"].casefold() for term in cleaned)]
    return {
        "root_name": root,
        "path": path,
        "terms": cleaned,
        "match_count": len(matches),
        "matches": matches[:500],
        "truncated": inventory["truncated"] or len(matches) > 500,
        "searched_filenames_only": True,
    }


def find_duplicates(
    settings: Settings,
    path: str = ".",
    *,
    root: str = "workspace",
    max_files: int = 2000,
    max_depth: int = 8,
    max_file_bytes: int = 100 * 1024 * 1024,
    max_total_hash_bytes: int = 512 * 1024 * 1024,
) -> dict:
    if not 1 <= max_files <= 5000 or not 0 <= max_depth <= 12:
        raise ToolError("File scan limits are outside the allowed range")
    if (
        not isinstance(max_file_bytes, int) or isinstance(max_file_bytes, bool) or max_file_bytes < 0
        or not isinstance(max_total_hash_bytes, int) or isinstance(max_total_hash_bytes, bool) or max_total_hash_bytes < 0
    ):
        raise ToolError("Hash byte budgets must be non-negative integers")

    with _safe_root(settings, root) as safe_root:
        discovery = _discover_in_root(
            safe_root, path, max_files=max_files, max_depth=max_depth, max_entries=MAX_DIRECTORY_ENTRIES,
        )
        by_size: dict[int, list[dict]] = {}
        for item in discovery["_records"]:
            by_size.setdefault(item["size_bytes"], []).append(item)

        hashes: dict[tuple[int, str], list[str]] = {}
        hashed_bytes = 0
        skipped_large = 0
        skipped_changed = discovery["skipped_changed_entries"]
        skipped_unsafe = 0
        for size, candidates in by_size.items():
            if len(candidates) < 2:
                continue
            if size > max_file_bytes or hashed_bytes + size * len(candidates) > max_total_hash_bytes:
                skipped_large += len(candidates)
                continue
            for item in candidates:
                remaining = max_total_hash_bytes - hashed_bytes
                allowed_bytes = min(max_file_bytes, remaining)
                try:
                    descriptor = safe_root.open_file(item["_components"], expected_identity=item["_identity"])
                except FileChangedError:
                    skipped_changed += 1
                    continue
                except OSError:
                    skipped_unsafe += 1
                    continue
                try:
                    digest, actual_size = sha256_open_file(
                        descriptor, allowed_bytes, expected_identity=item["_identity"],
                    )
                except FileTooLargeError:
                    skipped_large += 1
                    continue
                except FileChangedError:
                    skipped_changed += 1
                    continue
                except OSError:
                    skipped_unsafe += 1
                    continue
                finally:
                    os.close(descriptor)
                hashed_bytes += actual_size
                hashes.setdefault((actual_size, digest), []).append(item["path"])

        groups = [
            {"size_bytes": size, "size": size, "sha256_prefix": digest[:16], "hash": digest[:16], "paths": paths, "duplicate_count": len(paths)}
            for (size, digest), paths in hashes.items()
            if len(paths) > 1
        ]
        duplicates = [{"paths": group["paths"], "size": group["size"], "hash": group["hash"]} for group in groups]
        display_files = [{**item, "size": item["size_bytes"]} for item in discovery["files"]]
        return {
            "root": path,
            "root_name": root,
            "path": path,
            "scanned_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "files": display_files,
            "total_files": discovery["file_count"],
            "duplicates": duplicates,
            "duplicate_count": len(groups),
            "files_scanned": discovery["file_count"],
            "duplicate_groups": groups,
            "duplicate_file_count": sum(group["duplicate_count"] for group in groups),
            "hashed_bytes": hashed_bytes,
            "skipped_large_candidates": skipped_large,
            "skipped_hardlink_files": discovery["skipped_hardlink_files"],
            "skipped_changed_files": skipped_changed,
            "skipped_unsafe_files": skipped_unsafe,
            "truncated": discovery["truncated"],
            "read_only": True,
        }


def organize_preview(settings: Settings, path: str = ".", *, root: str = "workspace", max_files: int = 2000) -> dict:
    if not 1 <= max_files <= 5000:
        raise ToolError("max_files must be between 1 and 5000")
    base_parts = _safe_relative_path(path, allow_dot=True)
    with _safe_root(settings, root) as safe_root:
        discovery = _discover_in_root(
            safe_root, path, max_files=max_files, max_depth=8, max_entries=MAX_DIRECTORY_ENTRIES,
        )
        candidates = []
        unchanged = 0
        for item in discovery["files"]:
            lower_name = item["name"].casefold()
            category = "Achievements" if any(term in lower_name for term in ACHIEVEMENT_TERMS) else next(
                (name for name, extensions in CATEGORIES.items() if item["extension"] in extensions), "Other"
            )
            source_parts = tuple(item["path"].split("/"))
            destination_parts = base_parts + (category, source_parts[-1])
            if source_parts == destination_parts:
                unchanged += 1
                continue
            candidates.append({
                "source": item["path"],
                "suggested_destination": "/".join(destination_parts),
                "category": category,
                "size_bytes": item["size_bytes"],
                "_destination_parts": destination_parts,
            })

        destination_counts: dict[str, int] = {}
        for candidate in candidates:
            key = candidate["suggested_destination"].casefold()
            destination_counts[key] = destination_counts.get(key, 0) + 1
        moves = []
        for candidate in candidates:
            try:
                already_exists = safe_root.exists(candidate["_destination_parts"])
                unsafe_destination = False
            except OSError:
                already_exists = True
                unsafe_destination = True
            collision = destination_counts[candidate["suggested_destination"].casefold()] > 1 or already_exists
            reason = (
                "Destination path contains an unsafe link or could not be inspected safely"
                if unsafe_destination
                else "Destination already exists or multiple files map to it"
                if collision
                else None
            )
            item = {key: value for key, value in candidate.items() if not key.startswith("_")}
            item["status"] = "conflict" if collision else "candidate"
            item["conflict_reason"] = reason
            moves.append(item)

    suggestions = [{
        "from": item["source"],
        "to": item["suggested_destination"],
        "reason": item["conflict_reason"] or f"Group by {item['category']} file type or filename hint",
        **item,
    } for item in moves]
    return {
        "root": path,
        "root_name": root,
        "path": path,
        "suggestions": moves,
        "moves": suggestions,
        "proposed_moves": suggestions,
        "suggestion_count": len(moves),
        "conflict_count": sum(1 for item in moves if item["status"] == "conflict"),
        "unchanged_count": unchanged,
        "truncated": discovery["truncated"],
        "mutations_performed": False,
        "skipped_hardlink_files": discovery["skipped_hardlink_files"],
        "skipped_link_entries": discovery["skipped_link_entries"],
    }
