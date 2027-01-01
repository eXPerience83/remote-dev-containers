#!/usr/bin/env python3
"""Exercise the promotion entry point with a scripted Buildx CLI."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

PROMOTE = Path(__file__).resolve().with_name("promote-publication-indexes.sh")
RUNTIME = "ghcr.io/experience83/remote-dev"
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
    revision = "a" * 40 if os.environ.get("PREVIOUS_BETA") and args[3].endswith("sha256:" + "a" * 64) else os.environ["GITHUB_SHA"]
    guide = "https://github.com/eXPerience83/remote-dev-containers/blob/" + revision + "/third_party/README.md#obtaining-third-party-source-files"
    print(json.dumps({"mediaType": "application/vnd.oci.image.index.v1+json",
                      "annotations": {"org.opencontainers.image.description": title + " - sources and notices: " + guide},
                      "manifests": [{"platform": {"os": "linux", "architecture": "amd64"},
                                     "mediaType": "application/vnd.oci.image.manifest.v1+json",
                                     "digest": "sha256:" + "d" * 64}]}))
    sys.exit(0)
if args[2] == "inspect" and args[-1] == "{{json .Image}}" and os.environ.get("PREVIOUS_BETA"):
    print(json.dumps({"os": "linux", "architecture": "amd64", "config": {"Labels": {
        "org.opencontainers.image.version": "v0.3.0-beta.1",
        "io.github.experience83.remote-dev.channel": "beta"}}}))
    sys.exit(0)
if (args[2] == "inspect" and os.environ["EXPECTED_CHANNEL"] == "beta"
        and args[3] in refs and "-beta." in args[3] and not Path("version-created").exists()):
    if failure == "beta-version-conflict":
        print(json.dumps(refs[args[3]]))
        sys.exit(0)
    print("manifest unknown", file=sys.stderr)
    sys.exit(1)
if (args[2] == "inspect" and os.environ["EXPECTED_CHANNEL"] == "beta"
        and args[3].endswith((":beta", ":beta-amd64")) and not Path("version-created").exists()):
    if os.environ.get("PREVIOUS_BETA"):
        print(json.dumps("sha256:" + "a" * 64))
        sys.exit(0)
    print("manifest unknown", file=sys.stderr)
    sys.exit(1)
if (args[2] == "inspect" and os.environ["EXPECTED_CHANNEL"] == "stable"
        and args[3].endswith((":v0.3.0", ":stable", ":stable-amd64", ":latest"))
        and not Path("version-created").exists()):
    print("manifest unknown", file=sys.stderr)
    sys.exit(1)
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
        Path("version-created").touch()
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


def test_previous_beta_from_another_revision():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        docker = root / "docker"
        docker.write_text("#!" + sys.executable + "\n" + STUB, encoding="utf-8")
        docker.chmod(0o755)
        gh = root / "gh"
        gh.write_text("#!" + sys.executable + "\nimport json,sys\nprint(json.dumps([] if 'page=2' in sys.argv[-1] else [{'id':1,'name':'sha256:'+'a'*64,'metadata':{'container':{'tags':['v0.3.0-beta.1']}}}]))\n", encoding="utf-8")
        gh.chmod(0o755)
        python = root / "python3"
        python.write_text("#!/bin/bash\nif [[ $1 == */review-publication-critical.py ]]; then exit 0; fi\nexec \"$REAL_PYTHON\" \"$@\"\n", encoding="utf-8")
        python.chmod(0o755)
        tags = ["v0.3.0-beta.2", "beta", "beta-amd64", "index-sha256-" + RUNTIME_DIGEST[7:]]
        refs = {f"{RUNTIME}:{tag}": RUNTIME_DIGEST for tag in tags}
        result = subprocess.run(["bash", str(PROMOTE), "beta", f"{RUNTIME}@{RUNTIME_DIGEST}", tags[0]],
            cwd=root, capture_output=True, text=True, timeout=15,
            env={**os.environ, "PATH": f"{root}:{os.environ['PATH']}", "REAL_PYTHON": sys.executable,
                 "EXPECTED_CHANNEL": "beta", "GITHUB_SHA": SHA, "UBUNTU_VERSION": "26.04",
                 "FAIL": "", "PREVIOUS_BETA": "1", "READBACKS": json.dumps(refs)})
        assert result.returncode == 0, (result.stdout, result.stderr)
        assert (root / "version-created").exists()


def main() -> None:
    test_previous_beta_from_another_revision()
    for channel, identifier, runtime_tags in (
        ("edge", SHA, ["edge", "edge-amd64", "sha-" + SHA]),
        ("stable", VERSION, [VERSION, "stable", "stable-amd64", "latest"]),
        ("beta", VERSION + "-beta.1", [VERSION + "-beta.1", "beta", "beta-amd64"]),
    ):
        runtime_targets = [f"{RUNTIME}:{tag}" for tag in runtime_tags]
        readbacks = dict.fromkeys(runtime_targets, RUNTIME_DIGEST)
        primary = "sha-" + SHA if channel == "edge" else identifier
        versions = [f"{RUNTIME}:{primary}"]
        first = [f"{RUNTIME}:index-sha256-{RUNTIME_DIGEST[7:]}"]
        readbacks[first[0]] = RUNTIME_DIGEST
        failures = ["", "local", "push", "write", "metadata",
                    *(f"expired-{i}" for i in range(1, len(runtime_targets) + 2)),
                    *runtime_targets, *first, "version-write"]
        if channel in ("edge", "beta"):
            failures.append("content-conflict")
        if channel == "beta":
            failures.extend(["beta-version-conflict", "beta-interrupted", "beta-late-newer"])
        if channel == "stable":
            failures.append("stable-late-newer")
        for failure in failures:
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                stub = root / "docker"
                stub.write_text("#!" + sys.executable + "\n" + STUB, encoding="utf-8")
                stub.chmod(0o755)
                gh = root / "gh"
                gh.write_text("#!" + sys.executable + "\nimport json, os, sys\nlog = __import__('pathlib').Path('local.jsonl')\npushed = log.exists() and any(json.loads(line)[0] == 'push' for line in log.read_text().splitlines())\ntags = ['edge', 'v0.3.0-beta.3'] if os.environ['FAIL'] == 'beta-interrupted' or (os.environ['FAIL'] == 'beta-late-newer' and pushed) else ['edge']\nif os.environ['FAIL'] == 'stable-late-newer' and pushed: tags.append('v0.4.0')\nprint(json.dumps([] if 'page=2' in sys.argv[-1] else [{'id': 1, 'name': 'sha256:' + 'a'*64, 'metadata': {'container': {'tags': tags}}}]))\n", encoding="utf-8")
                gh.chmod(0o755)
                python = root / "python3"
                python.write_text("""#!/bin/bash
set -euo pipefail
if [[ "$1" != */review-publication-critical.py ]]; then
  exec "$REAL_PYTHON" "$@"
fi
[[ "$*" == *" recheck $EXPECTED_CHANNEL $EXPECTED 26.04" ]]
echo check >> checks
[[ "$FAIL" != "expired-$(wc -l < checks)" ]]
""", encoding="utf-8")
                python.chmod(0o755)
                runtime_ref = f"{RUNTIME}@{RUNTIME_DIGEST}"
                result = subprocess.run(
                    ["bash", str(PROMOTE), channel, runtime_ref, identifier],
                    cwd=root, capture_output=True, text=True, timeout=15,
                    env={**os.environ, "PATH": f"{root}:{os.environ['PATH']}",
                         "REAL_PYTHON": sys.executable, "EXPECTED": RUNTIME_DIGEST, "EXPECTED_CHANNEL": channel, "UBUNTU_VERSION": "26.04",
                         "GITHUB_SHA": SHA, "FAIL": failure, "READBACKS": json.dumps(readbacks)},
                )
                assert (result.returncode == 0) == (not failure), (channel, failure, result.stderr)
                if failure in ("content-conflict", "beta-version-conflict", "beta-interrupted"):
                    if failure == "content-conflict":
                        assert "content tag points at another index" in result.stdout
                    elif failure == "beta-version-conflict":
                        assert "immutable Beta tag already exists" in result.stderr
                    else:
                        assert "must advance" in result.stderr
                    assert not (root / "local.jsonl").exists()
                    assert not (root / "calls.jsonl").exists()
                    continue
                local = [json.loads(line) for line in (root / "local.jsonl").read_text().splitlines()]
                if failure in ("beta-late-newer", "stable-late-newer"):
                    message = "must advance" if channel == "beta" else "must exceed published version"
                    assert message in (result.stdout + result.stderr)
                    assert [call[1] for call in local if call[0] == "push"] == first
                    calls = [json.loads(line) for line in (root / "calls.jsonl").read_text().splitlines()]
                    assert not any(call[0] == "create" for call in calls)
                    assert not (root / "version-created").exists()
                    continue
                assert "remote-dev-base" not in str(local)
                pushes = [call[1] for call in local if call[0] == "push"]
                if failure.startswith("expired-"):
                    blocked = int(failure[-1])
                    assert len((root / "checks").read_text().splitlines()) == blocked
                    assert pushes == (first if blocked > 1 else [])
                    calls = root / "calls.jsonl"
                    if blocked == 1:
                        assert not calls.exists()
                    else:
                        assert sum(json.loads(line)[0] == "create" for line in calls.read_text().splitlines()) == blocked - 2
                    continue
                if failure in ("local", "push"):
                    assert pushes == ([] if failure == "local" else first[:1])
                    assert not (root / "calls.jsonl").exists()
                    continue
                calls = [json.loads(line) for line in (root / "calls.jsonl").read_text().splitlines()]
                if failure == first[0]:
                    assert pushes == first[:1]
                    assert [call[1] for call in calls] == first[:1]
                    continue
                assert pushes == first, (channel, failure, pushes, result.stderr)
                expected = [("inspect", target, []) for target in first]
                if failure not in first:
                    for ref, version in zip((runtime_ref,), versions):
                        expected.append(("create", ref, [version]))
                        if failure == "version-write" and ref == runtime_ref:
                            break
                        expected.append(("inspect", version, []))
                        if failure == version:
                            break
                if failure not in first and failure not in versions and failure != "version-write":
                    for ref, targets, initial in ((runtime_ref, runtime_targets, versions[0]),):
                        aliases = [target for target in targets if target != initial]
                        for alias in aliases:
                            expected.append(("create", ref, [alias]))
                            if failure in ("write", "metadata", "runtime-write"):
                                break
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
