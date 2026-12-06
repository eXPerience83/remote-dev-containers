#!/usr/bin/env python3
"""Validate the canonical role-scoped Remote Dev persistent-data contract."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

from lib.data_layout import (  # noqa: E402
    ANTIGRAVITY_DIRECTORY_SPECS,
    CODEX_DIRECTORY_SPECS,
)

GENERIC_COMPOSE = ROOT / "compose/docker-compose.yml"
TRUENAS_COMPOSE = ROOT / "compose/truenas.yml"
ENV_EXAMPLE = ROOT / ".env.example"
PREFLIGHT = SCRIPTS / "preflight-data-layout.py"
TRUENAS_ROOT = "/mnt/Pool1/remote-dev"
ROLE_SPECS = {
    "codex": CODEX_DIRECTORY_SPECS,
    "antigravity": ANTIGRAVITY_DIRECTORY_SPECS,
}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def compose_environment() -> dict[str, str]:
    return {
        key: os.environ[key]
        for key in ("PATH", "HOME", "DOCKER_HOST", "DOCKER_CONFIG", "XDG_RUNTIME_DIR")
        if key in os.environ
    }


def compose_config(path: Path, *, antigravity: bool = True,
                   launcher_auth: bool = False, overrides: dict[str, str] | None = None) -> dict[str, object]:
    with tempfile.NamedTemporaryFile() as empty_env:
        completed = subprocess.run(
            [
                "docker",
                "compose",
                *(["--profile", "antigravity"] if antigravity else []),
                "--env-file",
                empty_env.name,
                "-f",
                str(path),
                *(["-f", str(ROOT / "compose/launcher-auth.yml")] if launcher_auth else []),
                "config",
                "--format",
                "json",
            ],
            cwd=ROOT,
            env={**compose_environment(), **(overrides or {})},
            text=True,
            capture_output=True,
            check=False,
        )
    if completed.returncode != 0:
        raise AssertionError(f"docker compose config failed for {path}:\n{completed.stderr}")
    return json.loads(completed.stdout)


def volume_map(service: dict[str, object]) -> dict[str, dict[str, object]]:
    result: dict[str, dict[str, object]] = {}
    for mount in service.get("volumes", []):
        require(isinstance(mount, dict), "rendered volume must use long syntax")
        target = mount.get("target")
        require(isinstance(target, str), "rendered volume is missing a target")
        require(target not in result, f"duplicate mount target: {target}")
        result[target] = mount
    return result


def validate_bind_mount(path: Path, mount: dict[str, object], suffix: str) -> None:
    source = mount.get("source")
    require(isinstance(source, str), f"{path}: bind mount source is missing")
    require(source.endswith(suffix), f"{path}: unexpected source {source} for {suffix}")
    require(mount.get("type") == "bind", f"{path}: {source} is not a bind mount")
    bind = mount.get("bind")
    require(isinstance(bind, dict), f"{path}: {source} has no bind options")
    require(
        bind.get("create_host_path") is not True,
        f"{path}: {source} explicitly enables automatic host-path creation",
    )


def validate_compose(path: Path, *, truenas: bool) -> None:
    config = compose_config(path)
    services = config.get("services")
    require(isinstance(services, dict), f"{path}: services missing")
    require(set(services) == {"launcher", "codex", "antigravity"}, f"{path}: unexpected services")
    require("secrets" not in config, f"{path}: browser-password Compose secrets remain")

    launcher = services["launcher"]
    require(isinstance(launcher, dict), f"{path}: invalid launcher service")
    require(volume_map(launcher) == {}, f"{path}: launcher must remain mount-free")

    all_sources: dict[str, set[str]] = {}
    for role, specs in ROLE_SPECS.items():
        service = services[role]
        require(isinstance(service, dict), f"{path}: invalid {role} service")
        mounts = volume_map(service)
        expected_targets = {spec.target for spec in specs}
        require(
            set(mounts) == expected_targets,
            f"{path}: unexpected {role} mount targets: {sorted(mounts)}",
        )

        sources: set[str] = set()
        for spec in specs:
            mount = mounts[spec.target]
            suffix = f"/{spec.suffix}"
            validate_bind_mount(path, mount, suffix)
            if spec.target == "/opt/remote-dev/playwright-browsers":
                require(mount.get("read_only") is not True, f"{path}: browser install mount must be writable")
            source = str(mount["source"])
            sources.add(source)
            if truenas:
                require(
                    source == f"{TRUENAS_ROOT}/{spec.suffix}",
                    f"{path}: invalid TrueNAS source {source}",
                )
        all_sources[role] = sources

        environment = service.get("environment")
        require(isinstance(environment, dict), f"{path}: {role} environment missing")
        require("WEB_PASSWORD_FILE" not in environment, f"{path}: retired password-file variable remains")
        require(environment.get("WEB_PASSWORD") == "", f"{path}: {role} browser password must fail closed when unset")

    require(all_sources["codex"].isdisjoint(all_sources["antigravity"]), f"{path}: agent services share persistent sources")

    for role in ROLE_SPECS:
        for mount in volume_map(services[role]).values():
            source = str(mount.get("source", ""))
            target = str(mount.get("target", ""))
            require(source not in {"/", "/root", "/home", "/mnt"}, f"{path}: broad mount {source}")
            require("docker.sock" not in source.lower(), f"{path}: Docker socket mount {source}")
            require("podman.sock" not in source.lower(), f"{path}: Podman socket mount {source}")
            require(not target.startswith("/run/secrets"), f"{path}: credential-file mount remains")


def validate_exchange_variant(path: Path, *, truenas: bool) -> None:
    """Render opt-in exactly as documented; no other service setting may change."""
    source = path.read_text(encoding="utf-8")
    marker = "# EXCHANGE-OPT-IN "
    require(source.count(marker) == 16, f"{path}: incomplete opt-in block")
    require(source.count(marker + "    create_host_path: false") == 2,
            f"{path}: exchange must explicitly disable host-path creation")
    with tempfile.NamedTemporaryFile(mode="w", suffix=".yml", dir=path.parent) as enabled:
        for both in ((True,) if truenas else (False, True)):
            for alternate in (False, True):
                root = "/mnt/alternate root/remote-dev"
                env = {"REMOTE_DEV_DATA_ROOT": root} if alternate and not truenas else {}
                base = source
                if alternate and truenas:
                    base = base.replace(TRUENAS_ROOT, root)
                enabled.seek(0)
                enabled.truncate()
                enabled.write(base)
                enabled.flush()
                baseline = compose_config(Path(enabled.name), antigravity=both, launcher_auth=alternate, overrides=env)["services"]
                enabled.seek(0)
                enabled.truncate()
                enabled.write(base.replace(marker, ""))
                enabled.flush()
                active = compose_config(Path(enabled.name), antigravity=both, launcher_auth=alternate, overrides=env)["services"]
                require(set(active) == set(baseline), "exchange altered enabled roles")
                for role, service in active.items():
                    if role == "launcher":
                        require(service == baseline[role], "exchange changed launcher")
                        continue
                    mounts = volume_map(service)
                    exchange = mounts.get("/exchange")
                    require(isinstance(exchange, dict), f"{role}: exchange missing")
                    expected = str(Path(mounts["/workspace"]["source"]).parent.parent / "exchange")
                    require(exchange.get("source") == expected, "wrong exchange source")
                    require(exchange.get("type") == "bind" and exchange.get("read_only") is not True,
                            "exchange must be writable bind")
                    require(exchange.get("bind", {}).get("create_host_path") is not True,
                            "exchange auto-creation explicitly enabled")
                    require(exchange.get("bind", {}).get("propagation") == "rprivate",
                            "exchange propagation not private")
                    require(service["environment"].pop("REMOTE_DEV_EXCHANGE_FS", None)
                            == "zfs:Pool1/remote-dev/exchange", "exchange identity missing")
                    service["volumes"].remove(exchange)
                    require(service == baseline[role], f"{role}: exchange modified private service contract")


def validate_shared_contract() -> None:
    """Require a unique, disjoint role layout and retain the Codex runtime path."""
    suffixes_by_role: dict[str, set[str]] = {}
    for role, specs in ROLE_SPECS.items():
        suffixes = {spec.suffix for spec in specs}
        targets = {spec.target for spec in specs}
        require(len(suffixes) == len(specs), f"duplicate {role} host-layout suffix")
        require(len(targets) == len(specs), f"duplicate {role} mount target")
        suffixes_by_role[role] = suffixes
        browser = [spec for spec in specs if spec.target == "/opt/remote-dev/playwright-browsers"]
        require(len(browser) == 1, f"{role}: expected one dedicated browser mount")
        require(browser[0].suffix == f"state/{role}/browser" and browser[0].mode == 0o755,
                f"{role}: browser storage contract drifted")

    require(
        suffixes_by_role["codex"].isdisjoint(suffixes_by_role["antigravity"]),
        "role host-layout suffixes must remain disjoint",
    )
    require(
        "state/codex/runtime" in suffixes_by_role["codex"],
        "Codex runtime directory disappeared from canonical contract",
    )


def tracked_repository_files() -> list[Path]:
    completed = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=False)
    if completed.returncode != 0:
        raise AssertionError("git ls-files failed: " + completed.stderr.decode(errors="replace"))
    return [ROOT / os.fsdecode(path) for path in completed.stdout.split(b"\0") if path]


def validate_repository_has_no_retired_contracts() -> None:
    legacy_variable = "CODEX" + "_DATA_ROOT"
    legacy_path = "/mnt/Pool1/" + "codex"
    retired_variable = "WEB_PASSWORD_" + "FILE"
    retired_mount = "/run/" + "secrets/web_password"
    retired_filename = "web_" + "password.txt"
    ignored_suffixes = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".pdf", ".zip", ".gz"}
    this_file = Path(__file__).resolve()

    for path in tracked_repository_files():
        if not path.is_file() or path.suffix.lower() in ignored_suffixes:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        require(legacy_variable not in text, f"legacy data-root variable remains in {path}")
        require(legacy_path not in text, f"legacy TrueNAS data path remains in {path}")
        if path.resolve() == this_file:
            continue
        require(retired_variable not in text, f"retired browser password variable remains in {path}")
        require(retired_mount not in text, f"retired browser password mount remains in {path}")
        require(retired_filename not in text, f"retired browser password file remains in {path}")


def validate_sources() -> None:
    env_text = ENV_EXAMPLE.read_text(encoding="utf-8")
    generic_text = GENERIC_COMPOSE.read_text(encoding="utf-8")
    truenas_text = TRUENAS_COMPOSE.read_text(encoding="utf-8")
    preflight_text = PREFLIGHT.read_text(encoding="utf-8")

    require("REMOTE_DEV_DATA_ROOT=../data" in env_text, ".env.example must define the data root")
    require("WEB_PASSWORD=" in env_text, ".env.example must define the Codex web password")
    require("ANTIGRAVITY_WEB_PASSWORD=" in env_text, ".env.example must define an independent Antigravity web password")
    require("REMOTE_DEV_ENABLE_ANTIGRAVITY_SERVICE=0" in env_text, "Antigravity opt-in missing")
    require('profiles: ["antigravity"]' in generic_text, "generic Antigravity profile missing")
    bind_count = sum(len(specs) for specs in ROLE_SPECS.values())
    require(generic_text.count("\n          create_host_path: false") == bind_count, "generic bind protection count")
    require(truenas_text.count("\n          create_host_path: false") == bind_count, "TrueNAS bind protection count")
    require("--include-antigravity" in preflight_text, "optional Antigravity preflight flag missing")
    require("--password-source" not in preflight_text, "retired password source option remains")
    require(truenas_text.count("WEB_PASSWORD: ''") == 2, "TrueNAS password placeholders must fail closed")


def main() -> int:
    validate_sources()
    validate_shared_contract()
    validate_compose(GENERIC_COMPOSE, truenas=False)
    validate_compose(TRUENAS_COMPOSE, truenas=True)
    validate_exchange_variant(GENERIC_COMPOSE, truenas=False)
    validate_exchange_variant(TRUENAS_COMPOSE, truenas=True)
    validate_repository_has_no_retired_contracts()
    print("Canonical Remote Dev data-root and isolated mount boundaries: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
