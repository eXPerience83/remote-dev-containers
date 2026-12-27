#!/usr/bin/env python3
"""Exercise the promotion entry point with a scripted Buildx CLI."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

PROMOTE = Path(__file__).resolve().with_name("promote-publication-indexes.sh")
BASE = "ghcr.io/experience83/remote-dev-base"
RUNTIME = "ghcr.io/experience83/remote-dev"
BASE_DIGEST = "sha256:" + "a" * 64
RUNTIME_DIGEST = "sha256:" + "b" * 64
SHA = "c" * 40
VERSION = "v0.3.0"
STUB = """
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
failure = os.environ["FAIL"]
refs = json.loads(os.environ["READBACKS"])
if args[0] == "image":
    with open("local.jsonl", "a") as log:
        print(json.dumps(args[1:]), file=log)
    if args[1] == "inspect":
        image = args[2].rsplit("/", 1)[-1].split(":")[0]
        if failure == "local" and image == "remote-dev":
            print("wrong")
        else:
            print(next(value for ref, value in refs.items() if ref.split(":")[0].endswith("/" + image)))
    elif args[1] == "push":
        assert len(args) == 3 and args[2] in refs
        if failure == "push" or (failure == "runtime-push" and "remote-dev:" in args[2]):
            sys.exit(73)
    else:
        assert args[1] == "tag"
    sys.exit(0)
assert args[:2] == ["buildx", "imagetools"], args
if args[-1] == "--raw":
    title = "Remote Dev Base" if "remote-dev-base" in args[3] else "Remote Dev"
    guide = "https://github.com/eXPerience83/remote-dev-containers/blob/" + os.environ["GITHUB_SHA"] + "/third_party/README.md#obtaining-third-party-source-files"
    print(json.dumps({"mediaType": "application/vnd.oci.image.index.v1+json",
                      "annotations": {"org.opencontainers.image.description": title + " - sources and notices: " + guide},
                      "manifests": [{"platform": {"os": "linux", "architecture": "amd64"},
                                     "mediaType": "application/vnd.oci.image.manifest.v1+json",
                                     "digest": "sha256:" + "d" * 64}]}))
    sys.exit(0)
if args[2] == "inspect" and not Path("local.jsonl").exists():
    if failure == "content-conflict" and "remote-dev:" in args[3]:
        print(json.dumps("sha256:" + "0" * 64))
        sys.exit(0)
    print("manifest unknown", file=sys.stderr)
    sys.exit(1)
with open("calls.jsonl", "a") as log:
    print(json.dumps(args[2:]), file=log)
if args[2] == "create":
    if failure == "version-write" and "--metadata-file" not in args and "remote-dev@" in args[-1]:
        sys.exit(73)
    if "--metadata-file" not in args:
        sys.exit(0)
    if failure == "write" or (failure == "runtime-write" and "remote-dev@" in args[-1]):
        sys.exit(73)
    digest = args[-1].split("@")[1]
    if failure == "metadata":
        digest = "wrong"
    Path(args[args.index("--metadata-file") + 1]).write_text(
        json.dumps({"containerimage.descriptor": {"digest": digest}})
    )
elif args[2] == "inspect":
    refs = json.loads(os.environ["READBACKS"])
    digest = refs[args[3]]
    if failure == args[3]:
        digest = "wrong"
    print(json.dumps(digest))
else:
    sys.exit(64)
"""


def main() -> None:
    for channel, identifier, base_tags, runtime_tags in (
        ("edge", SHA, ["edge-amd64", "sha-" + SHA], ["edge", "edge-amd64", "sha-" + SHA]),
        ("stable", VERSION, [VERSION, "stable-amd64"], [VERSION, "stable", "stable-amd64", "latest"]),
    ):
        base_targets = [f"{BASE}:{tag}" for tag in base_tags]
        runtime_targets = [f"{RUNTIME}:{tag}" for tag in runtime_tags]
        readbacks = dict.fromkeys(base_targets, BASE_DIGEST) | dict.fromkeys(runtime_targets, RUNTIME_DIGEST)
        primary = "sha-" + SHA if channel == "edge" else VERSION
        versions = [f"{BASE}:{primary}", f"{RUNTIME}:{primary}"]
        first = [f"{BASE}:index-sha256-{BASE_DIGEST[7:]}", f"{RUNTIME}:index-sha256-{RUNTIME_DIGEST[7:]}"]
        readbacks.update(zip(first, (BASE_DIGEST, RUNTIME_DIGEST)))
        failures = ["", "local", "push", "runtime-push", "write", "runtime-write", "metadata",
                    *base_targets, *runtime_targets, *first, "version-write"]
        if channel == "edge":
            failures.append("content-conflict")
        for failure in failures:
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                stub = root / "docker"
                stub.write_text("#!" + sys.executable + "\n" + STUB, encoding="utf-8")
                stub.chmod(0o755)
                base_ref = f"{BASE}@{BASE_DIGEST}"
                runtime_ref = f"{RUNTIME}@{RUNTIME_DIGEST}"
                result = subprocess.run(
                    ["bash", str(PROMOTE), channel, base_ref, runtime_ref, identifier],
                    cwd=root, capture_output=True, text=True, timeout=15,
                    env={**os.environ, "PATH": f"{root}:{os.environ['PATH']}",
                         "GITHUB_SHA": SHA, "FAIL": failure, "READBACKS": json.dumps(readbacks)},
                )
                assert (result.returncode == 0) == (not failure), (channel, failure, result.stderr)
                if failure == "content-conflict":
                    assert "content tag points at another index" in result.stdout
                    assert not (root / "local.jsonl").exists()
                    assert not (root / "calls.jsonl").exists()
                    continue
                local = [json.loads(line) for line in (root / "local.jsonl").read_text().splitlines()]
                pushes = [call[1] for call in local if call[0] == "push"]
                if failure in ("local", "push"):
                    assert pushes == ([] if failure == "local" else first[:1])
                    assert not (root / "calls.jsonl").exists()
                    continue
                calls = [json.loads(line) for line in (root / "calls.jsonl").read_text().splitlines()]
                if failure == "runtime-push":
                    assert pushes == first and [call[1] for call in calls] == first[:1]
                    assert f"Verified {first[0]} at {BASE_DIGEST}" in result.stdout
                    assert "Promoting" not in result.stdout
                    continue
                if failure == first[0]:
                    assert pushes == first[:1]
                    assert [call[1] for call in calls] == first[:1]
                    continue
                assert pushes == first, (channel, failure, pushes, result.stderr)
                expected = [("inspect", target, []) for target in first]
                if failure not in first:
                    for ref, version in zip((base_ref, runtime_ref), versions):
                        expected.append(("create", ref, [version]))
                        if failure == "version-write" and ref == runtime_ref:
                            break
                        expected.append(("inspect", version, []))
                        if failure == version:
                            break
                if failure not in first and failure not in versions and failure != "version-write":
                    for ref, targets, initial in ((base_ref, base_targets, versions[0]),
                                                  (runtime_ref, runtime_targets, versions[1])):
                        aliases = [target for target in targets if target != initial]
                        expected.append(("create", ref, aliases))
                        if failure in ("write", "metadata") or (failure == "runtime-write" and ref == runtime_ref):
                            break
                        for target in [initial, *aliases]:
                            expected.append(("inspect", target, []))
                            if failure == target:
                                break
                        if failure in [initial, *aliases]:
                            break
                observed = [
                    (call[0], call[-1], [call[i + 1] for i, arg in enumerate(call) if arg == "--tag"])
                    if call[0] == "create" else (call[0], call[1], [])
                    for call in calls
                ]
                assert observed == expected, (channel, failure, observed)
    print("PASS: promotion writes and rereads all aliases and stops on failure")


if __name__ == "__main__":
    main()
