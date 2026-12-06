#!/usr/bin/env python3
"""Canonical host-side persistent data-layout contract for Remote Dev."""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class DirectorySpec:
    """One required persistent host directory, mount target and initial mode."""

    suffix: str
    target: str
    mode: int


BROWSER_ASSETS_TARGET = "/opt/remote-dev/playwright-browsers"

CODEX_DIRECTORY_SPECS = (
    DirectorySpec("workspaces/codex", "/workspace", 0o755),
    DirectorySpec("state/codex/agent", "/root/.codex", 0o700),
    DirectorySpec(
        "state/codex/runtime",
        "/root/.local/share/remote-dev/codex-runtime",
        0o700,
    ),
    DirectorySpec("state/codex/browser", BROWSER_ASSETS_TARGET, 0o755),
    DirectorySpec("state/codex/mise", "/root/.local/state/mise", 0o700),
    DirectorySpec("state/codex/gh", "/root/.config/gh", 0o700),
    DirectorySpec("state/codex/git", "/root/.config/git", 0o700),
    DirectorySpec("state/codex/ssh", "/root/.ssh", 0o700),
)

ANTIGRAVITY_DIRECTORY_SPECS = (
    DirectorySpec("workspaces/antigravity", "/workspace", 0o755),
    DirectorySpec("state/antigravity/bin", "/root/.local/bin", 0o700),
    DirectorySpec(
        "state/antigravity/runtime",
        "/root/.local/share/remote-dev/antigravity",
        0o700,
    ),
    DirectorySpec(
        "state/antigravity/vendor",
        "/root/.gemini/antigravity-cli",
        0o700,
    ),
    DirectorySpec("state/antigravity/config", "/root/.gemini/config", 0o700),
    DirectorySpec("state/antigravity/browser", BROWSER_ASSETS_TARGET, 0o755),
    DirectorySpec("state/antigravity/mise", "/root/.local/state/mise", 0o700),
    DirectorySpec("state/antigravity/gh", "/root/.config/gh", 0o700),
    DirectorySpec("state/antigravity/git", "/root/.config/git", 0o700),
    DirectorySpec("state/antigravity/ssh", "/root/.ssh", 0o700),
)


def canonical_path(path: Path) -> Path:
    """Expand a user path and make it absolute without following symlinks."""
    return Path(os.path.abspath(os.path.expanduser(os.fspath(path))))


def directory_specs(*, include_antigravity: bool) -> tuple[DirectorySpec, ...]:
    """Return the authoritative directory specs for the enabled roles."""
    if include_antigravity:
        return CODEX_DIRECTORY_SPECS + ANTIGRAVITY_DIRECTORY_SPECS
    return CODEX_DIRECTORY_SPECS


def required_directories(
    root: Path, *, include_antigravity: bool
) -> tuple[Path, ...]:
    """Return every required role-private host directory below root."""
    return tuple(
        root / spec.suffix
        for spec in directory_specs(include_antigravity=include_antigravity)
    )


def validate_root_ancestry_no_symlinks(root: Path, errors: list[str]) -> bool:
    """Reject a symlink anywhere in the configured root's existing ancestry."""
    parts = root.parts
    if not parts:
        return False

    current = Path(parts[0])
    for part in parts[1:]:
        current /= part
        if current.is_symlink():
            errors.append(
                f"persistent path component must not be a symlink: {current}"
            )
            return True
    return False


def validate_no_symlink_components(
    root: Path, paths: tuple[Path, ...], errors: list[str]
) -> bool:
    """Reject symlinks in root ancestry or any existing component below it."""
    if validate_root_ancestry_no_symlinks(root, errors):
        return True

    checked: set[Path] = set()
    found_symlink = False
    for path in paths:
        try:
            relative_parts = path.relative_to(root).parts
        except ValueError:
            errors.append(f"required path escapes the configured root: {path}")
            continue

        current = root
        for part in (None, *relative_parts):
            if part is not None:
                current /= part
            if current in checked:
                continue
            checked.add(current)
            if current.is_symlink():
                errors.append(
                    f"persistent path component must not be a symlink: {current}"
                )
                found_symlink = True
                break
    return found_symlink


def validate_existing_components_are_directories(
    root: Path, paths: tuple[Path, ...], errors: list[str]
) -> bool:
    """Reject existing non-directory components before bootstrap mutates anything."""
    checked: set[Path] = set()
    found_invalid = False
    for path in paths:
        relative_parts = path.relative_to(root).parts
        current = root
        for part in relative_parts:
            current /= part
            if current in checked:
                continue
            checked.add(current)
            if current.exists() and not current.is_dir():
                errors.append(
                    f"persistent path component is not a directory: {current}"
                )
                found_invalid = True
                break
    return found_invalid


def validate_directory(path: Path, errors: list[str]) -> None:
    """Record an error unless a required host path is a real directory."""
    if not path.exists():
        errors.append(f"required directory is missing: {path}")
    elif not path.is_dir():
        errors.append(f"required directory is not a directory: {path}")


def validate_layout(root: Path, *, include_antigravity: bool) -> list[str]:
    """Return every problem found for the enabled service layouts."""
    errors: list[str] = []
    directories = required_directories(
        root, include_antigravity=include_antigravity
    )
    if validate_no_symlink_components(root, directories, errors):
        return errors

    validate_directory(root, errors)
    for directory in directories:
        validate_directory(directory, errors)
    return errors


def validate_exchange(root: Path):
    """Validate an explicitly provisioned exchange; never add it to private specs."""
    from lib.exchange_mount import check_host, read_mounts, verify_visible_device

    root = canonical_path(root)
    errors: list[str] = []
    if validate_no_symlink_components(root, (root / "exchange",), errors):
        raise ValueError("; ".join(errors))
    mount = check_host(root, read_mounts())
    verify_visible_device(root / "exchange", mount)
    if mount.fs_type == "zfs":
        parent = mount.source.rsplit("/", 1)[0]
        try:
            listing = subprocess.run(
                ["zfs", "list", "-H", "-o", "name,mounted,mountpoint", parent, mount.source],
                capture_output=True, text=True, timeout=30, check=True,
            )
        except subprocess.SubprocessError as exc:
            raise ValueError("cannot inspect active ZFS dataset mountpoints") from exc
        expected = {f"{parent}\tyes\t{root}", f"{mount.source}\tyes\t{root / 'exchange'}"}
        if set(listing.stdout.rstrip("\n").split("\n")) != expected:
            raise ValueError("ZFS mounted properties do not match the canonical parent and child")
    return mount


def initialize_layout(root: Path, *, include_antigravity: bool) -> list[Path]:
    """Create missing canonical descendants without changing existing paths."""
    root = canonical_path(root)
    errors: list[str] = []
    specs = directory_specs(include_antigravity=include_antigravity)
    directories = tuple(root / spec.suffix for spec in specs)
    if validate_no_symlink_components(root, directories, errors):
        raise ValueError("; ".join(errors))
    if not root.exists():
        raise ValueError(f"configured root must already exist: {root}")
    if not root.is_dir():
        raise ValueError(f"configured root is not a directory: {root}")
    if validate_existing_components_are_directories(root, directories, errors):
        raise ValueError("; ".join(errors))

    created: list[Path] = []
    for spec in specs:
        target = root / spec.suffix
        current = root
        parts = target.relative_to(root).parts
        for index, part in enumerate(parts):
            current /= part
            if current.is_symlink():
                raise ValueError(
                    f"persistent path component must not be a symlink: {current}"
                )
            if current.exists():
                if not current.is_dir():
                    raise ValueError(
                        f"persistent path component is not a directory: {current}"
                    )
                # Existing paths are operator-owned policy. They may be ordinary
                # directories or deliberate child-dataset mountpoints, so never
                # chmod/chown/replace them here.
                continue
            mode = spec.mode if index == len(parts) - 1 else 0o755
            current.mkdir(mode=mode)
            # mkdir is subject to the caller's umask. Bootstrap owns only paths
            # created in this branch, so normalize those new paths to the exact
            # documented initial mode without touching any pre-existing path.
            current.chmod(mode)
            created.append(current)

    validation_errors = validate_layout(
        root, include_antigravity=include_antigravity
    )
    if validation_errors:
        raise ValueError("; ".join(validation_errors))
    return created
