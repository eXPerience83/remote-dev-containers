#!/usr/bin/env python3
"""Explicit Go pilot using the image's locked mise and the existing per-role state."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import tomllib
import urllib.request

STATE_ROOT = Path("/root")
STATE = STATE_ROOT / ".local/state/mise"
LOCKS = Path("/usr/share/remote-dev/toolchains/go")
MISE = Path("/usr/local/bin/mise")
VERSIONS = ("1.27.4", "1.27.5")
LATEST = VERSIONS[-1]


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def directory(path, *, create=False):
    if create:
        path.mkdir(mode=0o700, exist_ok=True)
    st = path.lstat()
    require(stat.S_ISDIR(st.st_mode) and st.st_uid == os.geteuid() and not st.st_mode & 0o022,
            "Expected an owned, non-writable-by-others directory")


def read(path):
    st = path.lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_size <= 65536,
            "Invalid state or project declaration")
    return path.read_bytes()


def locked_release(version, *, project=None):
    require(version in VERSIONS, "Unadmitted Go version")
    arch = {"x86_64": "amd64", "aarch64": "arm64"}[platform.machine()]
    key = "linux-x64" if arch == "amd64" else "linux-arm64"
    raw = read(LOCKS / version / "mise.lock")
    record, = tomllib.loads(raw.decode())["tools"]["go"]
    require(record["version"] == version and record["backend"] == "core:go", "Unexpected mise lock")
    artifact = record[f"platforms.{key}"]
    if project is not None:
        require(project.get("backend") == record["backend"] and project.get(f"platforms.{key}") == artifact,
                "Project Go lock differs from the admitted artifact")
    name = f"go{version}.linux-{arch}.tar.gz"
    require(artifact["url"] == f"https://dl.google.com/go/{name}"
            and re.fullmatch("sha256:[a-f0-9]{64}", artifact["checksum"]), "Unrecognized Go artifact")
    return name, artifact["checksum"][7:]


def available():
    with urllib.request.urlopen("https://go.dev/dl/?mode=json", timeout=20) as response:
        require(response.url == "https://go.dev/dl/?mode=json", "Unexpected Go metadata origin")
        raw = response.read(2**20 + 1)
    require(len(raw) <= 2**20, "Excessive metadata")
    releases = json.loads(raw)
    for release in releases:
        if release["stable"] is not True:
            continue
        version = release["version"].removeprefix("go")
        require(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version), "Invalid Go release")
        if version not in VERSIONS:
            print(f"Go {version} available upstream; review required")
            continue
        name, digest = locked_release(version)
        matches = [f for f in release["files"] if f["filename"] == name]
        require(len(matches) == 1 and matches[0]["sha256"] == digest, "Go provider digest changed")
        print(f"Go {version} available; matches image lock")


def tree(path):
    """Fingerprint the extracted toolchain, including executability, without running it."""
    directory(path)
    digest = hashlib.sha256()
    size = 0
    for folder, dirs, names in os.walk(path, onerror=raise_io):
        for name in sorted(dirs):
            directory(Path(folder) / name)
        dirs.sort()
        for name in sorted(names):
            file = Path(folder) / name
            st = file.lstat()
            require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_uid == os.geteuid()
                    and not st.st_mode & 0o7022, "Unexpected toolchain entry")
            with file.open("rb") as stream:
                checksum = hashlib.file_digest(stream, "sha256").hexdigest()
            digest.update(json.dumps([str(file.relative_to(path)), st.st_mode, checksum]).encode())
            size += st.st_size
    return {"size": size, "tree": digest.hexdigest()}


def raise_io(error):
    raise error


def quarantine(root, version):
    damaged = root / version
    directory(damaged)
    target = Path(tempfile.mkdtemp(prefix=".quarantine-", dir=root))
    damaged.rename(target / version)
    print(f"Damaged Go {version} isolated at {target}")


def install(root, version, *, repair=False):
    name, checksum = locked_release(version)
    destination = root / version
    if not repair:
        require(not destination.exists() and not destination.is_symlink(), "Version already present")
    with tempfile.TemporaryDirectory(prefix=".install-", dir=root) as temp:
        stage = Path(temp)
        (stage / ".remote-dev-stage").write_text("go\n")
        for file in ("mise.toml", "mise.lock"):
            shutil.copyfile(LOCKS / version / file, stage / file)
        env = {"PATH": "/usr/bin:/bin", "GOTOOLCHAIN": "local", "MISE_SAFE": "1",
               "MISE_GLOBAL_CONFIG_FILE": str(stage / "config/global.toml")}
        for key in ("DATA", "CACHE", "STATE", "CONFIG", "SYSTEM", "TMP"):
            folder = stage / key.lower()
            folder.mkdir(mode=0o700)
            env[f"MISE_{key}_DIR"] = str(folder)
        env["TMPDIR"] = env["MISE_TMP_DIR"]
        subprocess.run([MISE, "install", "--locked"], cwd=stage, env=env, check=True, timeout=300)
        tool = stage / "data/installs/go" / version
        result = tree(tool)
        require(read(tool / "VERSION").splitlines()[0] == f"go{version}".encode()
                and os.access(tool / "bin/go", os.X_OK), "Incorrect Go executable or release")
        receipt = {"version": version, "archive": name, "sha256": checksum, **result}
        (stage / "receipt.json").write_text(json.dumps(receipt))
        bundle = stage / "bundle"
        bundle.mkdir(mode=0o700)
        tool.rename(bundle / "go")
        (stage / "receipt.json").rename(bundle / "receipt.json")
        # A failed download or verification must leave the original intact.
        if repair and (destination.exists() or destination.is_symlink()):
            quarantine(root, version)
        bundle.rename(destination)


def verify(root, version):
    name, digest = locked_release(version)
    bundle = root / version
    directory(bundle)
    require({file.name for file in bundle.iterdir()} == {"go", "receipt.json"},
            "Unexpected files in the toolchain bundle")
    receipt = json.loads(read(bundle / "receipt.json"))
    require(receipt == {"version": version, "archive": name, "sha256": digest, **tree(bundle / "go")},
            "Toolchain integrity error; recovery required")
    return receipt["size"]


def selection(root, role):
    path = root / "selection.json"
    if not path.exists() and not path.is_symlink():
        return None, None
    data = json.loads(read(path))
    active, previous = data["active"], data["previous"]
    require(data["role"] == role and active in VERSIONS and previous in (None, *VERSIONS)
            and active != previous, "Invalid role or selection")
    return active, previous


def activate(root, role, active, previous):
    verify(root, active)
    with tempfile.NamedTemporaryFile(dir=root, mode="w", delete=False) as out:
        json.dump({"role": role, "active": active, "previous": previous}, out)
        out.flush()
        os.fsync(out.fileno())
    Path(out.name).replace(root / "selection.json")


def project_directories(project):
    """Keep declarations within the selected project, including from a nested package."""
    workspace = Path(os.environ.get("WORKSPACE", "/workspace"))
    if not workspace.is_absolute() or workspace == Path("/") or not project.is_relative_to(workspace):
        return [project]
    folders = []
    for folder in (project, *project.parents):
        if folder == workspace:
            break
        folders.append(folder)
        if (folder / ".git").exists() or (folder / ".git").is_symlink():
            break
    return folders or [project]


def project_version(project, active):
    """Honor exact project selections. Never evaluate project mise configurations."""
    requested = set()
    minimum = []
    folders = project_directories(project)
    workspace = any((folder / "go.work").is_file() for folder in folders)
    directives = set()
    entries = ("go.work", "go.mod", ".go-version", ".tool-versions", "mise.toml", ".mise.toml", "mise.lock")
    for path in (folder / name for folder in folders for name in entries):
        entry = path.name
        if entry in directives or (not path.exists() and not path.is_symlink()):
            continue
        data = read(path).decode()
        if entry in ("go.work", "go.mod"):
            # Only the nearest module and workspace apply. Repository pins still inherit.
            directives.add(entry)
            for line in data.splitlines():
                fields = line.partition("//")[0].split()
                if not fields or fields[0] not in ("go", "toolchain"):
                    continue
                require(len(fields) == 2, "Malformed Go declaration")
                version = fields[1].removeprefix("go")
                if fields[0] == "go":
                    require(re.fullmatch(r"1\.(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*))?", version),
                            "Unsupported Go line")
                    minimum.append(tuple(map(int, version.split("."))))
                elif version != "default" and (entry == "go.work" or not workspace):
                    requested.add(version)
        elif entry == ".go-version":
            requested.add(data.strip())
        elif entry == ".tool-versions":
            for line in data.splitlines():
                parts = line.partition("#")[0].split()
                if parts and parts[0] in ("go", "golang"):
                    require(len(parts) == 2, "Expected one Go version")
                    requested.add(parts[1])
        elif entry == "mise.lock":
            locked = tomllib.loads(data).get("tools", {})
            for name in ("go", "golang"):
                if name not in locked:
                    continue
                records = locked[name]
                require(isinstance(records, list) and len(records) == 1, "Expected one locked Go version")
                record = records[0]
                require(isinstance(record, dict), "Invalid project Go lock")
                locked_release(record["version"], project=record)
                requested.add(record["version"])
        else:
            configured = tomllib.loads(data).get("tools", {})
            for name in ("go", "golang"):
                if name in configured:
                    require(isinstance(configured[name], str), "Expected exact Go version in mise")
                    requested.add(configured[name])
    require(len(requested) <= 1, "Conflicting Go declarations")
    version = next(iter(requested), active)
    require(version in VERSIONS, "No admitted project Go version")
    if minimum:
        required = max(minimum)
        require(required <= tuple(map(int, LATEST.split("."))), "Unsupported Go line")
        if tuple(map(int, version.split("."))) < required:
            require(not requested, "Selected Go version is older than the project requirement")
            version = ".".join(map(str, required))
            require(version in VERSIONS, "No admitted project Go version")
    return version


def go_project(args):
    """Resolve Go's leading -C before reading pins and choosing the workspace."""
    project = Path.cwd()
    # Go accepts -C before the subcommand or as its first flag.
    for pos in (0, 1):
        if pos >= len(args):
            break
        flag, equals, target = args[pos].partition("=")
        if flag not in ("-C", "--C"):
            continue
        if not equals:
            require(len(args) > pos + 1, "Missing Go -C directory")
            target = args[pos + 1]
        require(target, "Missing Go -C directory")
        return (project / target).resolve(strict=True)
    return project


def module_routing():
    """Honor private module routes without restoring arbitrary Go flags or toolchain settings."""
    keys = ("GOPRIVATE", "GONOPROXY", "GONOSUMDB", "GOPROXY", "GOSUMDB", "GOVCS")
    saved = {}
    settings = os.environ.get("GOENV")
    if settings != "off":
        config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        path = Path(settings) if settings else config / "go/env"
        require(path.is_absolute(), "Expected an absolute Go settings path")
        if path.exists() or path.is_symlink():
            for line in read(path).decode().splitlines():
                key, _, value = line.partition("=")
                if key in keys:
                    saved[key] = value
    return {key: os.environ.get(key) or saved.get(key, "") for key in keys}


def run_go(root, active, args):
    require(os.environ.get("TMPDIR"), "Go requires the development TMPDIR")
    project = go_project(args)
    version = project_version(project, active)
    verify(root, version)
    tool = root / version / "go"
    # go install writes to GOPATH/bin. Keep project outputs outside the disposable cache.
    gopath = root / "gopath"
    directory(gopath, create=True)
    directory(gopath / "bin", create=True)
    cache = root / "cache"
    directory(cache, create=True)
    for subdir in ("build", "modules"):
        directory(cache / subdir, create=True)
    workspace = next((str(folder / "go.work") for folder in project_directories(project)
                      if (folder / "go.work").is_file()), "off")
    env = {**module_routing(), "GOTOOLCHAIN": "local", "GOENV": "off", "GOROOT": str(tool),
           "GOWORK": workspace,
           "GOPATH": str(gopath), "GOCACHE": str(cache / "build"), "GOMODCACHE": str(cache / "modules"),
           "HOME": str(STATE_ROOT), "GH_CONFIG_DIR": str(STATE_ROOT / ".config/gh"),
           "GIT_CONFIG_GLOBAL": str(STATE_ROOT / ".config/git/config"),
           "MISE_DATA_DIR": "/opt/remote-dev/mise", "MISE_CACHE_DIR": "/opt/remote-dev/mise-cache",
           "MISE_SYSTEM_CONFIG_DIR": "/etc/mise", "MISE_SYSTEM_CONFIG_FILE": "/etc/mise/config.toml",
           "MISE_NOT_FOUND_AUTO_INSTALL": "false", "MISE_NOT_FOUND_SYSTEM_FALLBACK": "false",
           "PATH": f"{tool}/bin:/opt/remote-dev/mise/shims:/opt/remote-dev/mise/bin:/usr/local/bin:/usr/bin:/bin",
           "TMPDIR": os.environ["TMPDIR"]}
    if "GIT_CEILING_DIRECTORIES" in os.environ:
        env["GIT_CEILING_DIRECTORIES"] = os.environ["GIT_CEILING_DIRECTORIES"]
    return subprocess.run([tool / "bin/go", *args], env=env, check=False).returncode


def update_all(root, role, active, *, apply):
    """Use only the existing agent managers. Missing optional tools stay absent."""
    manager = ("/usr/local/bin/remote-dev-codex-runtime" if role == "codex"
               else "/usr/local/bin/remote-dev-antigravity")
    status = subprocess.run([manager, "status", "--menu"], capture_output=True, text=True, timeout=30)
    prefix = "Codex runtime: " if role == "codex" else "Antigravity: "
    installed = re.fullmatch(re.escape(prefix) + r"(\d+\.\d+\.\d+) \(.*\)", status.stdout.strip())
    absent = status.stdout.startswith("Codex: bundled ") if role == "codex" else (
        status.stdout.strip() == "Antigravity: not installed")
    inactive = role == "codex" and re.fullmatch(
        r"Codex runtime: \d+\.\d+\.\d+ installed \(bundled \d+\.\d+\.\d+ active\)", status.stdout.strip())
    absent = absent or inactive
    failed = status.returncode != 0 or not (installed or absent)
    if failed:
        print(f"{role}: unavailable or damaged; inspect before retrying")
    elif installed:
        print(f"{role}: {installed.group(1)} active; check for a compatible update through the existing manager")
    elif inactive:
        print("Codex: bundled version active; optional runtime skipped")
    else:
        print(f"{role}: optional runtime absent; skipped")
    if active:
        verify(root, active)
    if active and active != LATEST:
        print(f"Go: {active} -> {LATEST}")
    else:
        print(f"Go: {active} already current" if active else "Go: not installed; skipped")
    if not apply:
        return int(failed)
    if active and active != LATEST:
        try:
            operate(root, role, "update", None, [])
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            print(f"Go update failed: {error}", file=sys.stderr)
            failed = True
    if installed and not status.returncode:
        try:
            command = [manager, "update", "--yes"]
            if role == "codex":
                command.append("--installed-only")
            result = subprocess.run(command, check=False)
        except OSError as error:
            print(f"{role}: update failed: {error}", file=sys.stderr)
            return 1
        if result.returncode in (130, -2):
            return 130
        print(f"{role}: {'failed' if result.returncode else 'completed'}")
        failed |= result.returncode != 0
    return int(failed)


def operate(root, role, action, version, args, *, reinstall=False):
    active, previous = selection(root, role)
    if action == "status":
        print(f"Go | image: absent | active: {active or 'none'} | previous: {previous or 'none'}")
        print(f"Manager: mise | admitted: {', '.join(VERSIONS)} | upstream: unknown offline")
        for installed in VERSIONS:
            if (root / installed).exists() or (root / installed).is_symlink():
                print(f"Installed {installed}: {verify(root, installed)} bytes verified")
        if active:
            require((root / active).is_dir(), "Active version missing; recovery required")
            print("Go update: " + ("current image choice" if active == LATEST else f"admitted {LATEST}"))
        cache = root / "cache"
        if cache.exists() or cache.is_symlink():
            directory(cache)
            size = subprocess.check_output(
                ["/usr/bin/du", "-sxB1", "--", cache], text=True, timeout=30).split("\t", 1)[0]
            print(f"Go cache: {int(size)} allocated bytes at {cache}")
        if any(root.glob(".install-*")):
            print("Incomplete staging detected; inspect before explicit cleanup")
        for installed in VERSIONS:
            if (root / (".removing-" + installed)).exists():
                print(f"Removal interrupted. Repeat remote-dev-tools remove {installed}")
        for path in sorted(root.glob(".quarantine-*")):
            print(f"Quarantined Go files: {path}")
        return 0
    if action == "go":
        status = run_go(root, active, args)
        return 128 - status if status < 0 else status
    if action in ("plan", "update-all"):
        return update_all(root, role, active, apply=action == "update-all")
    if action == "update":
        require(active, "Go is not installed")
        version = LATEST
    if action in ("install", "update"):
        require(not (root / (".removing-" + version)).exists(), "Finish the interrupted removal first")
        if version == active:
            verify(root, version)
            print(f"Go {version} already active")
            return 0
        if active:
            verify(root, active)
        if not (root / version).exists():
            install(root, version)
        activate(root, role, version, active)
    elif action == "recover" and reinstall:
        require(active and not previous, "Use offline recovery when a previous version exists")
        if (root / active).exists() or (root / active).is_symlink():
            directory(root / active)
            try:
                verify(root, active)
            except (ValueError, KeyError, TypeError, OSError):
                pass
            else:
                raise ValueError("The active version is already verified")
        install(root, active, repair=True)
        verify(root, active)
    elif action in ("rollback", "recover"):
        require(previous, "No previous version")
        if action == "rollback":
            verify(root, active)
        if action == "recover" and ((root / active).exists() or (root / active).is_symlink()):
            # Keep damaged bytes for inspection. Never follow a symlink or remove
            # a foreign directory. Verify the replacement before changing state.
            directory(root / active)
            verify(root, previous)
            try:
                verify(root, active)
            except (ValueError, KeyError, TypeError, OSError):
                quarantine(root, active)
        activate(root, role, previous, active if action == "rollback" else None)
    elif action == "remove":
        # A detached bundle can be deleted again after an interrupted rmtree.
        # The selection never points at a partially removed directory.
        detached = root / (".removing-" + version)
        if detached.exists() or detached.is_symlink():
            directory(detached)
            require(version not in (active, previous) and not (root / version).exists()
                    and not (root / version).is_symlink(), "Conflicting removal state")
        else:
            verify(root, version)
            if active == version:
                require(not previous, "Roll back or retain the active version")
                (root / "selection.json").unlink()
            elif previous == version:
                activate(root, role, active, None)
            (root / version).rename(detached)
        shutil.rmtree(detached)
    elif action == "clean":
        cache = root / "cache"
        if cache.exists() or cache.is_symlink():
            directory(cache)
            require({d.name for d in cache.iterdir()} <= {"modules", "build"}, "Unexpected Go cache contents")
            for entry in cache.iterdir():
                directory(entry)
            shutil.rmtree(cache)
        for stage in root.glob(".install-*"):
            directory(stage)
            if re.fullmatch(r"\.install-[a-z0-9_]{8}", stage.name) and read(stage / ".remote-dev-stage") == b"go\n":
                shutil.rmtree(stage)
    print(f"Go {action}: completed")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("status", "available", "update", "rollback", "clean", "plan"):
        commands.add_parser(action)
    commands.add_parser("recover").add_argument("--reinstall", action="store_true",
                                                help="Download the active lock again when no previous version exists")
    commands.add_parser("update-all").add_argument("--yes", action="store_true", required=True)
    for action in ("install", "remove"):
        commands.add_parser(action).add_argument("version", choices=VERSIONS)
    commands.add_parser("go").add_argument("args", nargs=argparse.REMAINDER)
    argv = sys.argv[1:] if argv is None else argv
    # argparse treats a leading Go flag as a wrapper option even with REMAINDER.
    if len(argv) > 1 and argv[0] == "go" and argv[1] not in ("-h", "--help"):
        opts = argparse.Namespace(action="go", args=argv[1:])
    else:
        opts = parser.parse_args(argv)
    role = os.environ.get("REMOTE_DEV_ROLE")
    require(role == "codex" or (role == "antigravity" and
            os.environ.get("REMOTE_DEV_ENABLE_EXPERIMENTAL_ANTIGRAVITY") == "1"), "Unsupported role")
    if opts.action == "available":
        available()
        return 0
    os.umask(0o077)
    # Validate the role-owned tree. System ancestors above the role root
    # can be owned by a different account on a non-root CI test runner.
    parent = STATE_ROOT
    directory(parent)
    for part in STATE.relative_to(STATE_ROOT).parts:
        parent /= part
        directory(parent)
    root = STATE / "remote-dev-go"
    if opts.action in ("plan", "update-all") and not root.exists() and not root.is_symlink():
        return update_all(root, role, None, apply=opts.action == "update-all")
    if opts.action == "status" and not root.exists() and not root.is_symlink():
        print(f"Go | image: absent | installed: none | admitted: {', '.join(VERSIONS)} | upstream: unknown offline")
        return 0
    directory(root, create=opts.action == "install")
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        mode = fcntl.LOCK_SH if opts.action in ("status", "go", "plan") else fcntl.LOCK_EX
        fcntl.flock(fd, mode | fcntl.LOCK_NB)
        if opts.action == "go":
            require(opts.args, "Specify a Go command")
        return operate(root, role, opts.action, getattr(opts, "version", None), getattr(opts, "args", []),
                       reinstall=getattr(opts, "reinstall", False))
    finally:
        os.close(fd)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(f"Go operation failed: {exc}")
