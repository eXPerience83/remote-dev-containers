#!/usr/bin/env python3
"""Validate that standalone artifact inspection evidence matches current pins."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from standalone_artifact_common import (
    expected_report,
    fail,
    load_report,
    read_env,
)
from standalone_artifact_common import (
    locked_validation_assets as locked_validation_assets,
)

REPORT_PATH = Path("third_party/standalone-artifact-inspection.json")
EXPECTED_COMPONENTS = frozenset(
    {"github-cli", "codex-cli", "codex-code-mode-host", "ttyd", "mise", "uv", "yq", "shfmt", "actionlint"}
)
ARCHITECTURES = ("amd64", "arm64")


def validate(root: Path) -> None:
    """Validate the report against versions.env and mise.lock."""
    values = read_env(root / "versions.env")
    expected = expected_report(values, root / "mise.lock")
    report = load_report(root / REPORT_PATH)

    components = report["components"]
    by_id: dict[str, dict[str, Any]] = {}
    for component in components:
        if not isinstance(component, dict) or not isinstance(component.get("id"), str):
            fail("standalone artifact inspection contains a malformed component")
        component_id = component["id"]
        if component_id in by_id:
            fail(f"duplicate standalone artifact inspection component: {component_id}")
        by_id[component_id] = component

    if set(by_id) != EXPECTED_COMPONENTS:
        missing = sorted(EXPECTED_COMPONENTS - set(by_id))
        extra = sorted(set(by_id) - EXPECTED_COMPONENTS)
        fail(f"standalone artifact inspection component set differs; missing={missing}, extra={extra}")

    for component_id, expected_component in expected.items():
        actual = by_id[component_id]
        if actual.get("version") != expected_component["version"]:
            fail(
                f"{component_id} inspection version is stale: "
                f"{actual.get('version')} != {expected_component['version']}"
            )
        if actual.get("architecture_legal_sets_equal") is not True:
            fail(f"{component_id} inspection does not confirm equal architecture legal findings")
        architectures = actual.get("architectures")
        if not isinstance(architectures, dict) or set(architectures) != set(ARCHITECTURES):
            fail(f"{component_id} inspection must contain exactly amd64 and arm64")

        for arch in ARCHITECTURES:
            actual_asset = architectures[arch]
            if not isinstance(actual_asset, dict):
                fail(f"{component_id} {arch} inspection record is malformed")
            expected_asset = expected_component["architectures"][arch]
            for field in ("asset_url", "asset_sha256"):
                if actual_asset.get(field) != expected_asset[field]:
                    fail(
                        f"{component_id} {arch} {field} is stale: "
                        f"{actual_asset.get(field)} != {expected_asset[field]}"
                    )
            size = actual_asset.get("asset_size")
            if not isinstance(size, int) or size <= 0:
                fail(f"{component_id} {arch} inspection has no positive asset_size")

    print("Standalone artifact inspection pins: OK")


def main() -> None:
    """Validate committed inspection evidence against repository pins."""
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
    )
    args = parser.parse_args()
    validate(args.root.resolve())


if __name__ == "__main__":
    main()
