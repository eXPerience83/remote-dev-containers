#!/usr/bin/env python3
"""Install SHA-256-pinned Playwright browser archives before any extraction.

The image build records the exact extracted file identities. Explicit external
installation must match that immutable receipt before publication; verification
at MCP launch is offline and never downloads a browser.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager, nullcontext
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit
import zipfile

BUNDLE = Path("/opt/remote-dev/playwright")
MANIFEST = Path("/usr/share/remote-dev/browser-archives.json")
INTEGRITY = Path("/usr/share/remote-dev/browser-integrity.json")
EXPECTED = ("chromium-headless-shell",)
ARCH_MACHINE = {"amd64": "x86_64", "arm64": "aarch64"}
MAX_ARCHIVE_BYTES = 600_000_000
MAX_UNPACKED_BYTES = 1_500_000_000
BROWSER_ROOT = Path("/opt/remote-dev/playwright-browsers")
IMAGE_NODE = "/usr/local/lib/remote-dev/node"


class InvalidBrowserArchive(Exception):
    """A downloaded archive or pinned metadata violated our image contract."""


def _check(value: bool, description: str) -> None:
    if not value:
        raise InvalidBrowserArchive(description)


def _metadata_blocks(output: str) -> dict[str, dict[str, str]]:
    result: dict[str, dict[str, str]] = {}
    for part in re.split(r"\n\s*\n", output.strip()):
        lines = part.splitlines()
        if not lines:
            continue
        title = lines[0]
        name = ("chromium-headless-shell" if title.startswith("Chrome Headless Shell ")
                else "ffmpeg" if title.startswith("FFmpeg ") else None)
        _check(name is not None and name not in result, "unexpected Playwright dry-run entry")
        urls = re.findall(r"^\s*Download url:\s*(https://\S+)\s*$", part, re.M)
        locations = re.findall(r"^\s*Install location:\s*(\S+)\s*$", part, re.M)
        _check(len(urls) == len(locations) == 1, "ambiguous Playwright download metadata")
        result[name] = {"url": urls[0], "location": locations[0]}
    # Optional FFmpeg may appear in the Playwright CLI dry-run. This
    # navigation-only image intentionally does not install the video helper.
    _check("chromium-headless-shell" in result and
           set(result) <= {"chromium-headless-shell", "ffmpeg"},
           "unexpected Playwright dry-run payload")
    return {name: result[name] for name in EXPECTED}


def validate_selection(
    manifest: dict, browsers: dict, package_version: str, arch: str,
    dry_run: str, browser_root: Path,
) -> dict[str, dict]:
    """Select exact audited downloads; reject drift in URL, revision or digest."""
    _check(arch in ARCH_MACHINE, "unsupported TARGETARCH")
    _check(manifest.get("schema_version") == 1, "unknown browser digest schema")
    _check(manifest.get("playwright_core_version") == package_version,
           "Playwright package version changed without new browser review")
    _check(set(manifest.get("archives", {})) == set(ARCH_MACHINE),
           "missing architecture-specific digest inventory")
    expected_archives = manifest["archives"][arch]
    _check(set(expected_archives) == set(EXPECTED), "incomplete downloaded payload inventory")
    source_items = {item["name"]: item for item in browsers.get("browsers", [])}
    _check(all(name in source_items for name in EXPECTED), "upstream browser manifest incomplete")
    actual = _metadata_blocks(dry_run)
    for name in EXPECTED:
        entry = expected_archives[name]
        descriptor = source_items[name]
        _check(entry.get("revision") == descriptor.get("revision"),
               "browser revision changed: " + name)
        _check(entry.get("browserVersion") == descriptor.get("browserVersion"),
               "browser version changed: " + name)
        sha = entry.get("sha256", "")
        _check(isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{64}", sha) is not None,
               "missing or malformed reviewed SHA-256")
        url = entry.get("url", "")
        _check(isinstance(url, str) and url == actual[name]["url"],
               "Playwright download URL changed: " + name)
        parsed = urlsplit(url)
        _check(parsed.scheme == "https" and parsed.hostname == "cdn.playwright.dev"
               and not parsed.username and not parsed.password and not parsed.query
               and not parsed.fragment, "untrusted browser archive source")
        dirname = name.replace("-", "_") + "-" + entry["revision"]
        target = browser_root / dirname
        _check(actual[name]["location"] == str(target),
               "Playwright installation path changed: " + name)
        executable = entry.get("executable")
        _check(executable ==
               ("chrome-headless-shell-linux64/chrome-headless-shell"
                if arch == "amd64" else
                "chrome-headless-shell-linux-arm64/chrome-headless-shell"),
               "unexpected browser archive executable path")
    return expected_archives


def verify_sha256(archive: Path, expected: str) -> None:
    """Verify every downloaded byte using the committed digest."""
    digest = hashlib.sha256()
    with archive.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    _check(digest.hexdigest() == expected,
           "SHA-256 mismatch: refusing to extract browser archive")


def extract_verified_zip(archive: Path, destination: Path, executable: str) -> None:
    """Extract only safe, regular ZIP files into a fresh directory."""
    destination.mkdir(mode=0o755)
    seen: set[str] = set()
    total = 0
    with zipfile.ZipFile(archive) as z:
        infos = z.infolist()
        _check(1 <= len(infos) <= 20_000, "unexpected browser ZIP entry count")
        for item in infos:
            name = item.filename.rstrip("/")
            path = PurePosixPath(name)
            _check(bool(name) and not path.is_absolute() and
                   ".." not in path.parts and "\\" not in name and
                   "\x00" not in name and name not in seen,
                   "unsafe browser ZIP member path")
            seen.add(name)
            total += item.file_size
            _check(total <= MAX_UNPACKED_BYTES, "browser ZIP expands beyond limit")
            kind = stat.S_IFMT(item.external_attr >> 16)
            _check(kind in (0, stat.S_IFREG, stat.S_IFDIR),
                   "browser ZIP includes a symlink or special file")
            target = destination.joinpath(*path.parts)
            if item.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            _check(not target.exists(), "browser ZIP overwrites another member")
            with z.open(item, "r") as source, target.open("xb") as output:
                shutil.copyfileobj(source, output, 1024 * 1024)
            is_executable = bool((item.external_attr >> 16) & 0o111)
            target.chmod(0o755 if is_executable else 0o644)
    binary = destination / executable
    _check(binary.is_file() and not binary.is_symlink(),
           "reviewed executable is absent from browser archive")
    binary.chmod(0o755)
    (destination / "INSTALLATION_COMPLETE").write_bytes(b"")


def checked_entry(path: Path, owner: int) -> os.stat_result:
    """Reject writable, aliased or special payload entries before reading."""
    info = path.lstat()
    _check(info.st_uid == owner, "unsafe browser payload ownership")
    _check(not (info.st_mode & 0o7022), "unsafe browser payload permissions")
    _check(stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode),
           "unsafe browser payload entry type")
    if stat.S_ISREG(info.st_mode):
        _check(info.st_nlink == 1, "unsafe browser payload hardlink")
    return info


def tree_identity(root: Path, *, owner: int = 0) -> dict:
    """Hash the complete extracted tree without following symbolic links.

    The browser UID cannot write this tree; host/container root is trusted.
    The immutable reference is generated only from a SHA-256 verified ZIP.
    """
    try:
        info = checked_entry(root, owner)
    except FileNotFoundError as exc:
        raise InvalidBrowserArchive(
            "reviewed browser not installed; use the explicit installation menu"
        ) from exc
    _check(stat.S_ISDIR(info.st_mode), "missing browser payload directory")
    pending = [root]
    files = {}
    total = 0
    while pending:
        path = pending.pop()
        info = checked_entry(path, owner)
        relative = path.relative_to(root).as_posix()
        mode = stat.S_IMODE(info.st_mode)
        _check(len(files) < 20_001, "browser tree exceeds entry limit")
        if stat.S_ISDIR(info.st_mode):
            files[relative] = {"mode": mode, "directory": True}
            with os.scandir(path) as entries:
                for entry in entries:
                    _check(len(files) + len(pending) < 20_001,
                           "browser tree exceeds entry limit")
                    pending.append(Path(entry.path))
            continue
        total += info.st_size
        _check(total <= MAX_UNPACKED_BYTES, "browser tree exceeds size limit")
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        files[relative] = {"mode": mode, "sha256": digest}
    return files


def reviewed_receipt(arch: str, entry: dict) -> dict:
    info = checked_entry(INTEGRITY, 0)
    _check(stat.S_ISREG(info.st_mode) and info.st_size <= 8 * 1024 * 1024,
           "invalid immutable browser receipt")
    receipt = json.loads(INTEGRITY.read_text())
    _check(receipt.get("schema_version") == 1 and
           receipt.get("architecture") == arch and receipt.get("archive") == entry and
           isinstance(receipt.get("tree"), dict) and bool(receipt["tree"]),
           "browser receipt does not match pinned archive")
    return receipt


def verify_tree(root: Path, expected: dict, *, owner: int = 0) -> None:
    actual = tree_identity(root, owner=owner)
    _check(actual.keys() == expected.keys(),
           "installed browser integrity mismatch: missing or extra entries")
    _check(all(actual[path].get("mode") == expected[path].get("mode")
               for path in actual), "installed browser integrity mismatch: modes")
    _check(actual == expected, "installed browser integrity mismatch: content or type")


def install_one(root: Path, name: str, entry: dict, expected: dict | None) -> None:
    """Download to private scratch, verify SHA-256, then publish extracted files."""
    dirname = name.replace("-", "_") + "-" + entry["revision"]
    target = root / dirname
    _check(not target.exists() and not target.is_symlink(),
           "preexisting browser installation requires manual review")
    scratch = Path(tempfile.mkdtemp(dir=root, prefix=".verified-playwright-"))
    try:
        archive = scratch / "payload.zip"
        helper = Path(__file__).with_name("playwright_archive_download.py")
        spec = importlib.util.spec_from_file_location("playwright_archive_download", helper)
        _check(spec is not None and spec.loader is not None,
               "missing shared archive download policy")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.download_archive(entry["url"], archive, name)
        verify_sha256(archive, entry["sha256"])
        content = scratch / "unpacked"
        extract_verified_zip(archive, content, entry["executable"])
        if expected is not None:
            verify_tree(content, expected)
        content.rename(target)
        print("Verified browser archive installed:", name, entry["revision"],
              entry["sha256"], flush=True)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def external_mount_problem(root: Path, mountinfo: str) -> str | None:
    """Explain why the exact browser mount is unsuitable without exposing host paths."""
    matches = [fields for line in mountinfo.splitlines()
               if len(fields := line.split()) >= 7 and fields[4] == str(root)]
    if not matches:
        return "missing dedicated mount; migrate the host data layout and Compose"
    if len(matches) != 1:
        return "ambiguous stacked mounts; inspect the deployed Compose"
    options = matches[0][5].split(",")
    if "rw" not in options or "ro" in options:
        return "read-only mount; inspect the browser bind and its host filesystem"
    if "noexec" in options:
        return "noexec mount; use dedicated executable browser storage"
    return None


@contextmanager
def locked_external_root(root: Path):
    _check(os.environ.get("REMOTE_DEV_ROLE") in {"codex", "antigravity"},
           "external browser installation requires an agent role")
    problem = external_mount_problem(root, Path("/proc/self/mountinfo").read_text())
    _check(problem is None,
           f"external browser storage requires a dedicated writable, executable mount: {problem}")
    _check(stat.S_IMODE(checked_entry(root, 0).st_mode) == 0o755,
           "external browser mount must be root-owned with mode 0755")
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise InvalidBrowserArchive("another browser installation is running") from exc
        yield
    finally:
        os.close(fd)


def install_selected(root: Path, arch: str, manifest: dict,
                     receipt: dict | None, *, external: bool) -> None:
    installed_core = BUNDLE / "node_modules/playwright-core"
    package_version = json.loads((installed_core / "package.json").read_text())["version"]
    browser_metadata = json.loads((installed_core / "browsers.json").read_text())
    command = [str(BUNDLE / "node_modules/.bin/playwright"),
               "install", "--dry-run", "--only-shell", "chromium"]
    if external:
        # The menu runs from the project collection. Never resolve a project
        # Node executable, proxy, curl configuration or credential environment.
        command.insert(0, IMAGE_NODE)
    metadata = subprocess.run(command, cwd="/", check=True, capture_output=True,
                              text=True, timeout=60).stdout
    selection = validate_selection(manifest, browser_metadata, package_version,
                                   arch, metadata, root)
    for name in EXPECTED:
        install_one(root, name, selection[name], None if receipt is None else receipt["tree"])


def browser_status(root: Path, manifest: dict, arch: str) -> None:
    """Report the exact bundle and the state of its own browser, without acquisition."""
    entry = manifest["archives"][arch]["chromium-headless-shell"]
    receipt = reviewed_receipt(arch, entry)
    target = root / ("chromium_headless_shell-" + entry["revision"])
    print("Playwright Core:", manifest["playwright_core_version"])
    print("Compatible Chromium:", entry["browserVersion"], "revision", entry["revision"])
    if not target.exists() and not target.is_symlink():
        print("Chromium: not installed for this bundle")
        return
    verify_tree(target, receipt["tree"])
    print("Chromium: installed and verified for this bundle")


def main() -> int:
    """Verify pinned manifests, native arch and downloads before extraction."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--arch", choices=tuple(ARCH_MACHINE), required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--record-integrity", action="store_true",
                      help="image build only: record newly verified browser tree")
    mode.add_argument("--verify", action="store_true", help="offline integrity check")
    mode.add_argument("--status", action="store_true", help="offline bundle and installation status")
    mode.add_argument("--install-external", action="store_true",
                      help="explicit install into dedicated writable browser storage")
    args = parser.parse_args()
    _check(args.record_integrity or args.verify or args.install_external or args.status,
           "select explicit build inspection, verification or external installation")
    _check(os.geteuid() == 0, "root installation or verification required")
    os.umask(0o022)
    _check(platform.machine().lower() == ARCH_MACHINE[args.arch],
           "TARGETARCH does not match running architecture")
    root = Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH", ""))
    _check(root.is_absolute() and root == BROWSER_ROOT,
           "untrusted browser installation root")
    _check(stat.S_ISDIR(checked_entry(root, 0).st_mode),
           "missing or unsafe browser installation directory")
    manifest = json.loads(MANIFEST.read_text())
    entry = manifest["archives"][args.arch]["chromium-headless-shell"]
    _check(isinstance(entry.get("revision"), str) and
           re.fullmatch(r"[0-9]{1,12}", entry["revision"]), "invalid browser revision")
    target = root / ("chromium_headless_shell-" + entry["revision"])
    if args.status:
        _check(os.environ.get("REMOTE_DEV_ROLE") in {"codex", "antigravity"}, "Expected agent role")
        browser_status(root, manifest, args.arch)
        return 0
    receipt = None if args.record_integrity else reviewed_receipt(args.arch, entry)
    if args.verify:
        verify_tree(target, receipt["tree"])
        print("Installed browser integrity: OK")
        return 0
    if args.record_integrity:
        _check(not INTEGRITY.exists() and not INTEGRITY.is_symlink(),
               "immutable receipt already exists")
        _check(not any(root.iterdir()), "build inspection requires empty browser root")
    with locked_external_root(root) if args.install_external else nullcontext():
        if args.install_external:
            # Even direct CLI invocation gets a minimal environment. Root is
            # trusted; no agent credentials or project-specific setup is used.
            os.environ.clear()
            os.environ.update(PATH="/usr/bin:/bin", HOME="/", LANG="C.UTF-8",
                              PLAYWRIGHT_BROWSERS_PATH=str(root),
                              PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD="1")
            if target.exists() or target.is_symlink():
                verify_tree(target, receipt["tree"])
                print("Reviewed browser already installed; no download needed.")
                return 0
        install_selected(root, args.arch, manifest, receipt,
                         external=args.install_external)
    if args.record_integrity:
        record = {"schema_version": 1, "architecture": args.arch,
                  "archive": entry, "tree": tree_identity(target)}
        with INTEGRITY.open("x", encoding="utf-8") as stream:
            json.dump(record, stream, sort_keys=True, indent=2)
            stream.write("\n")
        INTEGRITY.chmod(0o444)
        notice = Path("/usr/share/doc/remote-dev/third_party/optional/chromium/LICENSE.headless_shell")
        source = (target / entry["executable"]).parent / "LICENSE.headless_shell"
        _check(source.is_file() and source.stat().st_size >= 100_000,
               "missing complete browser notice")
        notice.parent.mkdir(parents=True, exist_ok=True)
        with notice.open("xb") as stream, source.open("rb") as original:
            shutil.copyfileobj(original, stream)
        notice.chmod(0o444)
        # Same Docker RUN as download/extraction, before a layer can be committed.
        # The receipt retains exact file identity for subsequent user installation.
        shutil.rmtree(target)
        _check(not any(root.iterdir()), "browser payload remains after build inspection")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (InvalidBrowserArchive, OSError, ValueError, KeyError, TypeError,
            AttributeError, subprocess.SubprocessError) as exc:
        print("ERROR: verified Playwright installation refused: " + str(exc),
              file=sys.stderr)
        raise SystemExit(1) from None
