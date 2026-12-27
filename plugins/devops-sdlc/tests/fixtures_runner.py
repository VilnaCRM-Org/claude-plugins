#!/usr/bin/env python3
"""Run the real tools over the fixtures and compare each outcome with its expectation.

``static`` runs helm, kubeconform, kube-linter, trivy, promtool, conftest and
policy-tester over the fixture charts, rules and policies; ``admission`` runs the
server-side dry-run cases of ``policies/cases.json`` against the current kubectl
context (the k3d smoke job). Exit 0 when every outcome equals its expectation, 1 when
one differs. Each line printed is ``ok|DIFF <what>: <outcome>``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import crd_cases  # noqa: E402  (the G2 manifests of Story 8.14)

PLUGIN = FIXTURES.parents[1]
CHARTS = FIXTURES / "charts"
SCHEMA_VERSION = "1.32.0"
# The strict schemas of the built-in kinds at SCHEMA_VERSION, stored so that no run
# downloads them (tools/ci/k8s-schemas/README.md). kubeconform reads only these.
K8S_SCHEMAS = (
    FIXTURES.parents[3] / "tools" / "ci" / "k8s-schemas" / f"v{SCHEMA_VERSION}"
)
K8S_SCHEMA_LOCATION = str(K8S_SCHEMAS / "{{.ResourceKind}}{{.KindSuffix}}.json")
# kube-linter has no model of an Argo Rollout, so it lints the Rollout rewritten as a
# Deployment, with only the checks that expected.json is about (kube-linter.yaml).
KUBE_LINTER_CONFIG = CHARTS / "kube-linter.yaml"
# The fixture images are not in a registry; policy-images.json maps each one to the
# signed or the unsigned image of the fixture policy (null: outside the policy).
POLICY_IMAGES = CHARTS / "policy-images.json"
POLICY_FILE = FIXTURES / "policies" / "image" / "clusterimagepolicy.yaml"
CASES = FIXTURES / "policies" / "cases.json"
ROLLOUT_HEAD = "apiVersion: argoproj.io/v1alpha1\nkind: Rollout"
STRATEGY_BLOCK = re.compile(r"(?m)^  strategy:\n(?:    .*\n)+")
IMAGE_LINE = re.compile(r"(?m)^\s*image:\s*(\S+)")
# expected.json names a tool by these keys; an absent key means the tool passes. The
# keys ``policy_test`` and ``helm`` are compared by their own functions.
CHART_TOOLS = {
    "kubeconform": (
        "kubeconform",
        "-strict",
        "-ignore-missing-schemas",
        "-schema-location",
        K8S_SCHEMA_LOCATION,
        "-kubernetes-version",
    ),
    "kube_linter": ("kube-linter", "lint", "--config", str(KUBE_LINTER_CONFIG)),
    "trivy_config": (
        "trivy",
        "config",
        "--exit-code",
        "1",
        "--severity",
        "HIGH,CRITICAL",
    ),
}


def schema_problems() -> list[str]:
    """Return what differs between the stored schemas and ``SHA256SUMS``."""
    sums = K8S_SCHEMAS / "SHA256SUMS"
    if not sums.is_file():
        return [f"{sums} is missing"]
    listed = {}
    for number, line in enumerate(sums.read_text(encoding="utf-8").splitlines(), 1):
        fields = line.split()
        if len(fields) != 2:
            return [f"{sums} line {number} is not '<sha256>  <file>'"]
        listed[fields[1]] = fields[0]
    stored = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in K8S_SCHEMAS.glob("*.json")
    }
    return sorted(
        name for name in {*listed, *stored} if listed.get(name) != stored.get(name)
    )


class ToolMissing(Exception):
    """A pinned tool is not on the path, so the run is not run and never a pass."""


def outcome(argv: list[str], cwd: Path | None = None) -> str:
    """Run one vector and return ``passed`` or ``failed`` by its exit code."""
    try:
        done = subprocess.run(  # nosec B603 - fixed tool argv, no shell
            argv, cwd=cwd, capture_output=True, text=True, check=False
        )
    except FileNotFoundError as error:
        raise ToolMissing(argv[0]) from error
    if done.returncode:
        sys.stdout.write(done.stdout + done.stderr)
    return "failed" if done.returncode else "passed"


def tool_vector(key: str, target: Path) -> list[str]:
    """Return the vector of the chart tool ``key`` over the directory ``target``."""
    base = list(CHART_TOOLS[key])
    if key == "kubeconform":
        base.append(SCHEMA_VERSION)
    return [*base, str(target)]


def render_dirs(case: str) -> list[Path]:
    """Return the environment render directories of a case."""
    return sorted(
        path for path in (CHARTS / "render" / case).iterdir() if path.is_dir()
    )


def rollouts_as_deployments(text: str) -> str:
    """Rewrite each Rollout of a manifest as a Deployment without its strategy."""
    text = text.replace(ROLLOUT_HEAD, "apiVersion: apps/v1\nkind: Deployment")
    return STRATEGY_BLOCK.sub("", text)


def chart_tool_outcome(key: str, path: Path) -> str:
    """Return the outcome of one chart tool over one render set."""
    if key != "kube_linter":
        return outcome(tool_vector(key, path))
    with tempfile.TemporaryDirectory() as work:
        for manifest in path.glob("*.yaml"):
            text = manifest.read_text(encoding="utf-8")
            (Path(work) / manifest.name).write_text(
                rollouts_as_deployments(text), encoding="utf-8"
            )
        return outcome(tool_vector(key, Path(work)))


def chart_outcome(key: str, case: str) -> str:
    """Return the outcome of a chart tool over every render set of a case."""
    results = [chart_tool_outcome(key, path) for path in render_dirs(case)]
    return "failed" if "failed" in results else "passed"


def stand_in_images() -> dict[str, str]:
    """Return the signed and the unsigned image of the fixture policy cases."""
    cases = json.loads(CASES.read_text(encoding="utf-8"))["policies"]
    entry = cases["image/clusterimagepolicy.yaml"]["cases"]
    return {
        "signed": next(c["image"] for c in entry if c["expect"] == "pass"),
        "unsigned": next(c["image"] for c in entry if c["expect"] == "fail"),
    }


def images_of(path: Path) -> list[str]:
    """Return the image references of every manifest of a render set, sorted."""
    found: set[str] = set()
    for manifest in path.glob("*.yaml"):
        found.update(IMAGE_LINE.findall(manifest.read_text(encoding="utf-8")))
    return sorted(found)


def policy_outcome(case: str) -> str:
    """Run policy-tester for each image of each render set of a case.

    An image the mapping does not know fails the case, so a new fixture image
    cannot pass unchecked.
    """
    mapping = json.loads(POLICY_IMAGES.read_text(encoding="utf-8"))
    stand_ins = stand_in_images()
    results = []
    for path in render_dirs(case):
        for image in images_of(path):
            if image not in mapping:
                print(f"no stand-in image for {image} in {POLICY_IMAGES.name}")
                results.append("failed")
            elif mapping[image] is not None:
                argv = ["policy-tester", "--policy", str(POLICY_FILE)]
                argv += ["--image", stand_ins[mapping[image]]]
                results.append(outcome(argv))
    return "failed" if "failed" in results else "passed"


def helm_outcome(case: str) -> str:
    """Lint and template each render set wrapped in a pass-through chart."""
    results = []
    for path in render_dirs(case):
        with tempfile.TemporaryDirectory() as work:
            chart = Path(work) / "fixture"
            (chart / "templates").mkdir(parents=True)
            (chart / "Chart.yaml").write_text(
                "apiVersion: v2\nname: fixture\nversion: 0.0.0\n", encoding="utf-8"
            )
            for manifest in path.glob("*.yaml"):
                shutil.copy(manifest, chart / "templates" / manifest.name)
            results.append(outcome(["helm", "lint", "--strict", str(chart)]))
            results.append(outcome(["helm", "template", "fixture", str(chart)]))
    return "failed" if "failed" in results else "passed"


def compare(label: str, expected: str, actual: str) -> bool:
    """Print one result line; return whether the outcome is the expected one."""
    same = expected == actual
    print(f"{'ok' if same else 'DIFF'} {label}: {actual} (expected {expected})")
    return same


def check_charts() -> list[bool]:
    """Run the chart tools over every case of ``charts/expected.json``."""
    expected = json.loads((CHARTS / "expected.json").read_text(encoding="utf-8"))
    checks = []
    for case, entry in expected.items():
        wanted = entry["tools"]
        for key in CHART_TOOLS:
            checks.append(
                compare(
                    f"{case} {key}", wanted.get(key, "passed"), chart_outcome(key, case)
                )
            )
        checks.append(
            compare(
                f"{case} policy_test",
                wanted.get("policy_test", "passed"),
                policy_outcome(case),
            )
        )
        checks.append(
            compare(f"{case} helm", wanted.get("helm", "passed"), helm_outcome(case))
        )
    return checks


def check_promtool() -> list[bool]:
    """Check and test the recording rules of ``promtool/expected.json``."""
    root = FIXTURES / "promtool"
    expected = json.loads((root / "expected.json").read_text(encoding="utf-8"))
    checks = []
    for name, entry in expected.items():
        rules = ["promtool", "check", "rules", str(root / entry["rules"])]
        tests = ["promtool", "test", "rules", str(root / entry["tests"])]
        results = [outcome(rules), outcome(tests)]
        actual = "failed" if "failed" in results else "passed"
        wanted = "failed" if entry["expect"] == "fail" else "passed"
        checks.append(compare(f"promtool {name}", wanted, actual))
    return checks


def check_conftest() -> list[bool]:
    """Run the conftest targets of the fixture Makefile."""
    root = FIXTURES / "policies" / "conftest"
    sets = json.loads((root / "sets.json").read_text(encoding="utf-8"))
    targets = {
        sets["target"]: "passed",
        sets["expected_fail_target"]: "failed",
        "conftest-drifted": "passed",
    }
    return [
        compare(
            f"conftest {target}", wanted, outcome(["make", "-C", str(root), target])
        )
        for target, wanted in targets.items()
    ]


def check_policies() -> list[bool]:
    """Run policy-tester over the image cases, kubeconform over admission files."""
    root = FIXTURES / "policies"
    cases = json.loads((root / "cases.json").read_text(encoding="utf-8"))["policies"]
    checks = []
    for name, entry in cases.items():
        policy = str(root / name)
        if entry["tool"] == "kubeconform":
            argv = [
                "kubeconform",
                "-strict",
                "-schema-location",
                K8S_SCHEMA_LOCATION,
                "-kubernetes-version",
                SCHEMA_VERSION,
                policy,
            ]
            checks.append(compare(f"kubeconform {name}", "passed", outcome(argv)))
            continue
        for case in entry["cases"]:
            argv = ["policy-tester", "--policy", policy, "--image", case["image"]]
            wanted = "passed" if case["expect"] == "pass" else "failed"
            checks.append(
                compare(f"policy-tester {case['image'][-20:]}", wanted, outcome(argv))
            )
    return checks


def crd_vector(target: Path) -> list[str]:
    """Return the offline G2 vector: strict, stored schemas, no missing schema."""
    location = f"{crd_cases.SCHEMA_DIR}/{crd_cases.SCHEMA_LOCATION}"
    return [
        "kubeconform",
        "-strict",
        "-schema-location",
        location,
        "-kubernetes-version",
        SCHEMA_VERSION,
        str(target),
    ]


def check_crd() -> list[bool]:
    """Run kubeconform offline over a generated manifest of every kind (G2, FR-61)."""
    checks = []
    with tempfile.TemporaryDirectory() as work:
        cases = [
            (f"valid {kind}", "passed", doc) for kind, doc in crd_cases.valid().items()
        ]
        cases += [
            (f"invalid {name}", "failed", doc)
            for name, (doc, _) in crd_cases.invalid().items()
        ]
        for index, (name, wanted, doc) in enumerate(cases):
            path = Path(work) / f"{index}.json"
            path.write_text(json.dumps(doc), encoding="utf-8")
            checks.append(
                compare(f"kubeconform crd {name}", wanted, outcome(crd_vector(path)))
            )
    return checks


def check_admission() -> list[bool]:
    """Apply the admission policies, then dry-run each case on the server."""
    root = FIXTURES / "policies"
    cases = json.loads((root / "cases.json").read_text(encoding="utf-8"))["policies"]
    checks = []
    for name, entry in cases.items():
        if entry["tool"] != "kubeconform":
            continue
        outcome(["kubectl", "apply", "-f", str(root / name)])
        for case in entry["cases"]:
            argv = [
                "kubectl",
                "apply",
                "--dry-run=server",
                "-f",
                str(root / case["file"]),
            ]
            wanted = "passed" if case["expect"] == "pass" else "failed"
            checks.append(compare(f"admission {case['file']}", wanted, outcome(argv)))
    return checks


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fixtures_runner.py")
    parser.add_argument("command", choices=["static", "admission"])
    args = parser.parse_args(argv)
    try:
        if args.command == "admission":
            checks = check_admission()
        else:
            problems = schema_problems()
            if problems:
                print(f"DIFF stored schemas do not match SHA256SUMS: {problems}")
                return 1
            checks = [
                *check_charts(),
                *check_promtool(),
                *check_conftest(),
                *check_policies(),
                *check_crd(),
            ]
    except ToolMissing as error:
        sys.stdout.write(f"not run (tool missing): {error}\n")
        return 2
    return 0 if all(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
