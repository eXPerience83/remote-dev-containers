#!/usr/bin/env python3
"""Generate candidate-bound synthetic evidence for the isolated review pilot."""
import json
from pathlib import Path
import runpy
import sys

pilot = runpy.run_path(str(Path(__file__).with_name("critical-review-pilot.py")))
tools = runpy.run_path(str(Path(__file__).with_name("validate-trivy-image-report.py")))["EXPECTED_TOOLS"]


def target(name, klass, kind, package, vulnerabilities=()):
    return {"Target": name, "Class": klass, "Type": kind,
            "Packages": [{"Name": package, "Version": "1.0", "Relationship": "root"}],
            "Vulnerabilities": list(vulnerabilities)}


def report(digest, vulnerabilities):
    image = pilot["IMAGE"]
    ubuntu = pilot["UBUNTU"]
    results = [
        target(f"{image} (ubuntu {ubuntu})", "os-pkgs", "ubuntu", "coreutils", vulnerabilities),
        target("Node.js", "lang-pkgs", "node-pkg", "npm"),
        target("Python", "lang-pkgs", "python-pkg", "pip"),
    ]
    for name, (kind, prefix, package) in tools.items():
        path = prefix if prefix.startswith("usr/") else f"{prefix}1.0/{name}"
        results.append(target(path, "lang-pkgs", kind, package))
    return {"SchemaVersion": 2, "ArtifactType": "container_image", "ArtifactName": image,
            "Metadata": {"ImageID": digest, "OS": {"Family": "ubuntu", "Name": ubuntu}}, "Results": results}


def finding(index, patch=None):
    return {"VulnerabilityID": f"CVE-SYNTHETIC-{index}", "PkgName": "coreutils",
            "InstalledVersion": "1.0", "Severity": "CRITICAL", "FixedVersion": patch}


def generate(directory, scenario):
    if scenario not in ("clean", "critical"):
        raise ValueError("Unknown synthetic scenario")
    directory.mkdir()
    previous = [finding(1), finding(2)]
    current = [finding(2), finding(3, "1.1")] if scenario == "critical" else []
    checks = {name: {"simulation": True, "digest": pilot["DIGEST"], "status": "passed"}
              for name in pilot["CHECKS"]}
    for name, data in {**checks, "trivy": report(pilot["DIGEST"], current),
                       "reference": report(pilot["BASELINE"], previous)}.items():
        (directory / f"{name}.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    generate(Path(sys.argv[1]), sys.argv[2])
