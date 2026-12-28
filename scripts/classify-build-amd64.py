#!/usr/bin/env python3
"""Allow the light Build AMD64 path only for reviewed prose changes."""

import re
import subprocess
import sys

# These paths have no consumers in Docker, scripts, publication or validators.
# Review those dependencies before expanding this list or adding a consumer.
DOCUMENTATION = frozenset({
    b"README.md",
    b"README.es.md",
    b"CONTRIBUTING.md",
    b"PROJECT_STATUS.md",
    b"docs/architecture.md",
    b"docs/decisions.md",
    b"docs/user-guide.md",
    b"docs/user-guide.es.md",
})
SHA = re.compile(r"[0-9a-f]{40}")
REGULAR_MODIFICATION = re.compile(rb":100644 100644 [0-9a-f]{40} [0-9a-f]{40} M")


def documentation_only(raw):
    # --raw -z pairs metadata with literal path bytes. With rename detection
    # disabled, moves appear as deletions/additions and both are rejected.
    fields = raw.split(b"\0")
    if len(fields) < 3 or fields.pop() != b"" or len(fields) % 2:
        return False
    paths = fields[1::2]
    return len(set(paths)) == len(paths) and all(
        REGULAR_MODIFICATION.fullmatch(metadata) and path in DOCUMENTATION
        for metadata, path in zip(fields[::2], paths, strict=True)
    )


def main(base, merge):
    if not all(SHA.fullmatch(revision) for revision in (base, merge)):
        print("full")
        return
    raw = subprocess.check_output([
        "git", "diff", "--raw", "--no-abbrev", "-z", "--no-renames",
        "--no-ext-diff", "--ignore-submodules=none", base, merge, "--",
    ])
    print("documentation-only" if documentation_only(raw) else "full")


if __name__ == "__main__":
    main(*sys.argv[1:])
