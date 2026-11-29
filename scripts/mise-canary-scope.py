#!/usr/bin/env python3
"""Run the moving mise canary only for relevant tree changes (0=yes, 1=no, 2=error)."""
from __future__ import annotations

import subprocess
import sys

# Include all lock/admission helpers (including tests) and pin/lock inputs.
PATHS = (
    ".github/workflows/check-upstream.yml",
    "versions.env",
    "mise.toml",
    "mise.lock",
    ".mise/locks",
    ":(glob)scripts/*mise*",
    "scripts/preflight-python-upstream.py",
    "scripts/test_preflight_python_upstream.py",
    "scripts/test_check_upstream_python_dual.py",
)


def decision(base: str, head: str) -> int:
    result = subprocess.run(
        ["git", "diff", "--quiet", "--no-ext-diff", base, head, "--", *PATHS],
        check=False,
    )
    if result.returncode == 0:
        return 1
    if result.returncode == 1:
        return 0
    print("ERROR: could not compare mise admission inputs", file=sys.stderr)
    return 2


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(2)
    sys.exit(decision(*sys.argv[1:]))
