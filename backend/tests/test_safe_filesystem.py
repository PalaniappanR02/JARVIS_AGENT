from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest

from app.config import Settings
from app.tools.files import ToolError, create_new_text_file, discover_files, find_duplicates, list_workspace
from app.tools.safe_fs import (
    FileChangedError,
    FilesystemSafetyError,
    SafeRoot,
    filesystem_unavailable_reason,
    secure_relative_fs_available,
    sha256_open_file,
)

pytestmark = pytest.mark.skipif(
    not secure_relative_fs_available(),
    reason=filesystem_unavailable_reason() or "Adversarial tests require POSIX handle-relative filesystem primitives",
)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    data = tmp_path / "data"
    workspace = tmp_path / "workspace"
    downloads = tmp_path / "Downloads"
    data.mkdir()
    workspace.mkdir()
    downloads.mkdir()
    return Settings(
        data_dir=data,
        workspace_dir=workspace,
        ollama_url="http://127.0.0.1:9",
        ollama_model="test-model",
        api_token="safe-filesystem-test-token",
        cors_origins=("http://127.0.0.1:5173",),
        browser_data_dir=data / "browser-profile",
        downloads_dir=downloads,
    )


def test_symlink_is_not_listed_or_traversed(settings: Settings, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("outside", encoding="utf-8")
    link = settings.workspace_dir / "escape"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"The test filesystem does not permit symlink creation: {exc}")

    listing = list_workspace(settings)
    assert all(item["name"] != "escape" for item in listing["items"])
    assert "secret.txt" not in {item["name"] for item in discover_files(settings)["files"]}
    with pytest.raises(ToolError, match="unsafe path component"):
        discover_files(settings, "escape")


def test_scandir_closes_its_temporary_directory_descriptor(
    settings: Settings, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with SafeRoot(settings.workspace_dir) as root:
        original_dup = os.dup
        created: list[int] = []

        def tracked_dup(descriptor: int) -> int:
            duplicate = original_dup(descriptor)
            created.append(duplicate)
            return duplicate

        monkeypatch.setattr(os, "dup", tracked_dup)
        with root.scandir(root.fd) as entries:
            list(entries)

    assert len(created) == 1
    with pytest.raises(OSError):
        os.fstat(created[0])


def test_hard_links_are_excluded_from_inventory_and_file_open(settings: Settings, tmp_path: Path) -> None:
    external = tmp_path / "external.bin"
    external.write_bytes(b"same-content")
    alias = settings.workspace_dir / "hardlink.bin"
    try:
        os.link(external, alias)
    except OSError as exc:
        pytest.skip(f"The test filesystem does not permit hard-link creation: {exc}")
    (settings.workspace_dir / "ordinary-a.bin").write_bytes(b"same-content")
    (settings.workspace_dir / "ordinary-b.bin").write_bytes(b"same-content")

    inventory = discover_files(settings)
    assert inventory["file_count"] == 2
    assert inventory["skipped_hardlink_files"] == 1
    with SafeRoot(settings.workspace_dir) as root:
        with pytest.raises(FilesystemSafetyError, match="multiple hard links"):
            root.open_file(("hardlink.bin",))
    duplicates = find_duplicates(settings)
    assert duplicates["duplicate_file_count"] == 2
    assert "hardlink.bin" not in str(duplicates["duplicate_groups"])
    assert external.read_bytes() == b"same-content"


def test_file_replacement_after_discovery_is_not_hashed_as_the_discovered_file(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    victim = settings.workspace_dir / "a.bin"
    peer = settings.workspace_dir / "b.bin"
    outside = tmp_path / "outside.bin"
    held_original = tmp_path / "held-original.bin"
    victim.write_bytes(b"duplicate bytes")
    peer.write_bytes(b"duplicate bytes")
    outside.write_bytes(b"attacker-controlled bytes")

    original_open_file = SafeRoot.open_file
    swapped = False

    def replace_before_pinned_open(root, components, *, create_exclusive=False, expected_identity=None):
        nonlocal swapped
        parts = tuple(components)
        if parts == ("a.bin",) and expected_identity is not None and not swapped:
            victim.rename(held_original)
            victim.symlink_to(outside)
            swapped = True
        return original_open_file(
            root,
            components,
            create_exclusive=create_exclusive,
            expected_identity=expected_identity,
        )

    monkeypatch.setattr(SafeRoot, "open_file", replace_before_pinned_open)
    report = find_duplicates(settings)

    assert swapped is True
    assert report["skipped_unsafe_files"] >= 1
    assert report["duplicate_file_count"] == 0
    assert outside.read_bytes() == b"attacker-controlled bytes"


def test_nested_directory_moved_outside_root_cannot_receive_a_new_file(
    settings: Settings, tmp_path: Path,
) -> None:
    parent = settings.workspace_dir / "parent"
    outside = tmp_path / "outside"
    parent.mkdir()
    outside.mkdir()
    moved = outside / "moved-parent"
    parent.rename(moved)
    with pytest.raises(ToolError, match="disabled"):
        create_new_text_file(settings, "parent/note.txt", "approved content")
    assert not (moved / "note.txt").exists()
    assert not (parent / "note.txt").exists()


def test_moved_and_replaced_root_cannot_receive_a_new_file(settings: Settings, tmp_path: Path) -> None:
    original_root = settings.workspace_dir
    outside = tmp_path / "outside"
    outside.mkdir()
    moved_root = outside / "moved-root"
    original_root.rename(moved_root)
    original_root.mkdir()
    with pytest.raises(ToolError, match="disabled"):
        create_new_text_file(settings, "note.txt", "approved content")
    assert not (moved_root / "note.txt").exists()
    assert not (original_root / "note.txt").exists()


def test_parent_directory_symlink_substitution_cannot_receive_a_new_file(
    settings: Settings, tmp_path: Path,
) -> None:
    parent = settings.workspace_dir / "parent"
    outside = tmp_path / "outside"
    outside.mkdir()
    try:
        parent.symlink_to(outside, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"The test filesystem does not permit symlink creation: {exc}")
    with pytest.raises(ToolError, match="disabled"):
        create_new_text_file(settings, "parent/note.txt", "approved content")
    assert not (outside / "note.txt").exists()
    assert not (settings.workspace_dir / "note.txt").exists()


def test_concurrent_root_rename_during_creation_attempt_never_creates_outside_file(
    settings: Settings, tmp_path: Path,
) -> None:
    barrier = Barrier(2)
    outside = tmp_path / "outside"
    outside.mkdir()
    moved_root = outside / "moved-root"

    def attempt() -> str:
        barrier.wait(timeout=3)
        try:
            create_new_text_file(settings, "nested/note.txt", "approved content")
        except ToolError as exc:
            return str(exc)
        return "unexpected success"

    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(attempt)
        barrier.wait(timeout=3)
        settings.workspace_dir.rename(moved_root)
        settings.workspace_dir.mkdir()
        outcome = future.result(timeout=5)

    assert "disabled" in outcome
    assert not (moved_root / "nested" / "note.txt").exists()
    assert not (settings.workspace_dir / "nested" / "note.txt").exists()


def test_replaced_file_identity_is_rejected_before_read(settings: Settings, tmp_path: Path) -> None:
    target = settings.workspace_dir / "target.txt"
    held = tmp_path / "held-original.txt"
    target.write_text("original", encoding="utf-8")
    with SafeRoot(settings.workspace_dir) as root:
        original_info = os.stat("target.txt", dir_fd=root.fd, follow_symlinks=False)
        expected = (
            original_info.st_dev,
            original_info.st_ino,
            original_info.st_size,
            original_info.st_mtime_ns,
            original_info.st_ctime_ns,
            original_info.st_nlink,
        )
        target.rename(held)
        target.write_text("original", encoding="utf-8")
        with pytest.raises(FileChangedError, match="changed identity"):
            root.open_file(("target.txt",), expected_identity=expected)


def test_hashing_detects_mutation_while_open_handle_is_being_read(
    settings: Settings, monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = settings.workspace_dir / "mutable.bin"
    target.write_bytes(b"initial contents")
    original_read = os.read
    mutated = False

    with SafeRoot(settings.workspace_dir) as root:
        descriptor = root.open_file(("mutable.bin",))

        def read_then_mutate(fd: int, count: int) -> bytes:
            nonlocal mutated
            block = original_read(fd, count)
            if fd == descriptor and block and not mutated:
                with target.open("ab") as output:
                    output.write(b" changed")
                    output.flush()
                    os.fsync(output.fileno())
                mutated = True
            return block

        monkeypatch.setattr(os, "read", read_then_mutate)
        try:
            with pytest.raises(FileChangedError, match="changed identity, size, or timestamps"):
                sha256_open_file(descriptor, 1024)
        finally:
            os.close(descriptor)

    assert mutated is True
    assert target.read_bytes() == b"initial contents changed"


def test_concurrent_creation_attempts_are_all_rejected_without_mutation(settings: Settings) -> None:
    barrier = Barrier(3)

    def create(content: str) -> tuple[str, str]:
        barrier.wait(timeout=3)
        try:
            result = create_new_text_file(settings, "single-winner.txt", content)
            return "created", content
        except ToolError as exc:
            return "rejected", str(exc)

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(create, "first")
        second = executor.submit(create, "second")
        barrier.wait(timeout=3)
        outcomes = [first.result(timeout=5), second.result(timeout=5)]

    assert all(outcome[0] == "rejected" and "disabled" in outcome[1] for outcome in outcomes)
    assert not (settings.workspace_dir / "single-winner.txt").exists()
