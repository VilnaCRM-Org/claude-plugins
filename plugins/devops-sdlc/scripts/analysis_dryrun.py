#!/usr/bin/env python3
"""Rollout analysis dry-run reference engine (Story 3.5, FR-20, FR-28, NFR-8).

The reference engine of ``make rollout-dryrun``. It proves, against a local
cluster only, that the AnalysisTemplates of the platform contract abort on bad
traffic: a fixture probe workload that exposes the standard metric names
(``http_server_requests_total{service,env,status}`` and the
``http_server_request_duration_seconds`` histogram) with a controllable error
ratio is rolled out, an AnalysisRun is created from the template, and its phase
is polled until it ends. The expected phases are fixed:

* ``good`` (error ratio 0, traffic present) ends ``Successful``;
* ``bad`` (error ratio above the template limit) ends ``Failed``, the probe
  Rollout shows the abort and the stable revision is the one that was stable
  before the canary;
* ``nodata`` (no traffic at all) ends ``Inconclusive``, never a success.

``analysis_dryrun.py --context C --template-dir D --cases good,bad,nodata
--allow-network``
prints the last-line JSON ``{"command": "rollout-dryrun", "status": ...,
"cases": {...}}``. Exit codes: 0 every case as expected, 1 a case differs, a
cluster call failed or the profile is invalid, 2 the context is not local, the
usage is wrong, ``--allow-network`` is missing (the run pulls the probe image and
refuses without it, NFR-13) or kubectl is missing (status ``not run (tool missing)``).

The cluster is reached only through the ``Cluster`` interface. ``KubectlCluster``
is the real one: every ``kubectl`` vector is decided by ``allowlist.decide``
before it runs, so a context outside ``contexts.local`` is refused (NFR-8). The
tests drive the engine with a fake ``Cluster``.

Each deployed canary carries its own ``service`` label (``analysis-probe-<n>``)
and the AnalysisRun queries that label only, so the stable pods of the baseline
and the traffic of an earlier case never reach the ``nodata`` case. The engine
applies a ``Service`` for the probe (``probe_service_manifest``); the scrape
object (a ServiceMonitor or PodMonitor) and the probe image
``k3d-registry.localhost:5000/vilna/analysis-probe:dryrun`` come from the fixture
chart and workflow of Story 3.7, which build the image and push it to the k3d
registry (``--probe-image`` names another one). Every object of a run
(Rollout, Service, AnalysisRun and the AnalysisTemplates) carries the label
``vilna.io/dryrun-run=<id>``; every one of them but the AnalysisRun, which takes a
generated name, also gets a name with the unique run id: a template of the same name
that the cluster held before is never changed or deleted. The cleanup deletes by that
label only; a cleanup error never masks the error that came first.
"""

from __future__ import annotations

import argparse
import json
import secrets
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple, Protocol

sys.path.insert(0, str(Path(__file__).resolve().parent))

import allowlist  # noqa: E402
import validate_profile  # noqa: E402

__all__ = [
    "CASES",
    "Cluster",
    "ClusterError",
    "KubectlCluster",
    "RolloutState",
    "ToolMissingError",
    "main",
    "run_cases",
]

COMMAND = "rollout-dryrun"
CASES: dict[str, str] = {
    "good": "Successful",
    "bad": "Failed",
    "nodata": "Inconclusive",
}
# The error ratio the probe serves in each case; ``None`` means no traffic.
RATIOS: dict[str, float | None] = {"good": 0.0, "bad": 0.5, "nodata": None}
TERMINAL = frozenset({"Successful", "Failed", "Inconclusive", "Error"})
PROBE = "analysis-probe"
PROBE_IMAGE = "k3d-registry.localhost:5000/vilna/analysis-probe:dryrun"
TEMPLATE = "error-rate"
# Every object the engine creates carries this label with the id of the run, so the
# cleanup deletes only what this invocation made and never a same-name object that
# was there before.
RUN_LABEL = "vilna.io/dryrun-run"
# The values the engine gives to the args a template declares.
RUN_ARGS = {"service": PROBE, "env": "local"}
POLL_INTERVAL_SECONDS = 10
MAX_POLL_INTERVAL_SECONDS = 30
POLLS = 60
CALL_TIMEOUT_SECONDS = 180


class ClusterError(RuntimeError):
    """A cluster call was refused or failed (exit 1)."""


class ToolMissingError(ClusterError):
    """The kubectl binary could not be launched (exit 2: not run, never a pass)."""


class RolloutState(NamedTuple):
    """What the probe Rollout shows after a case."""

    aborted: bool
    stable: str


class Cluster(Protocol):
    """The cluster interface the engine needs; tests pass a fake."""

    def reset_probe(self) -> str:
        """Roll out the healthy baseline and return its stable revision."""

    def deploy_probe(self, error_ratio: float | None) -> None:
        """Roll out a canary revision serving ``error_ratio`` (None: no traffic)."""

    def await_canary(self) -> None:
        """Return once the canary pods of the last rollout are available."""

    def create_analysis_run(self) -> str:
        """Create an AnalysisRun with the template's metrics; return its name."""

    def analysis_phase(self, run: str) -> str:
        """Return the current phase of the AnalysisRun."""

    def rollout_state(self) -> RolloutState:
        """Return the abort flag and the stable revision of the probe Rollout."""

    def cleanup(self) -> None:
        """Delete everything the engine created."""


Runner = Callable[[list[str], str | None], tuple[int, str]]


def subprocess_runner(argv: list[str], stdin: str | None) -> tuple[int, str]:
    """Run one vector without a shell and return the exit code and the output."""
    try:
        done = subprocess.run(
            argv,
            input=stdin,
            capture_output=True,
            text=True,
            check=False,
            timeout=CALL_TIMEOUT_SECONDS,
        )  # nosec B603
    except OSError as exc:
        raise ToolMissingError(f"cannot run {argv[0]}: {exc}") from exc
    except subprocess.TimeoutExpired as exc:
        raise ClusterError(f"cannot run {argv[0]}: {exc}") from exc
    return done.returncode, done.stdout if done.returncode == 0 else done.stderr


def probe_service_manifest(name: str = PROBE, run: str = "") -> str:
    """Return the Service of the probe metrics endpoint as JSON."""
    labels = {"app": PROBE, **({RUN_LABEL: run} if run else {})}
    document = {
        "apiVersion": "v1",
        "kind": "Service",
        "metadata": {"name": name, "labels": labels},
        "spec": {
            "selector": labels,
            "ports": [{"name": "metrics", "port": 8080, "targetPort": 8080}],
        },
    }
    return json.dumps(document, sort_keys=True)


def probe_manifest(
    error_ratio: float | None,
    template: str,
    image: str,
    service: str = PROBE,
    name: str = PROBE,
    run: str = "",
) -> str:
    """Return the probe Rollout as JSON (kubectl reads JSON as well as YAML).

    ``service`` is the ``service`` label of the pods, the one the AnalysisRun queries.
    """
    traffic = error_ratio is not None
    owner = {RUN_LABEL: run} if run else {}
    labels = {"app": PROBE, "service": service, "env": "local", **owner}
    env = [
        {"name": "ERROR_RATIO", "value": str(error_ratio if traffic else 0)},
        {"name": "TRAFFIC", "value": "on" if traffic else "off"},
        {"name": "SERVICE", "value": service},
    ]
    document = {
        "apiVersion": "argoproj.io/v1alpha1",
        "kind": "Rollout",
        "metadata": {"name": name, "labels": labels},
        "spec": {
            "replicas": 2,
            "selector": {"matchLabels": {"app": PROBE, **owner}},
            "template": {
                "metadata": {"labels": labels},
                "spec": {"containers": [{"name": PROBE, "image": image, "env": env}]},
            },
            "strategy": {
                "canary": {
                    "analysis": {
                        "templates": [{"templateName": template}],
                        "args": [
                            {"name": name, "value": value}
                            for name, value in {**RUN_ARGS, "service": service}.items()
                        ],
                    },
                    "steps": [{"setWeight": 50}, {"pause": {"duration": "10m"}}],
                }
            },
        },
    }
    return json.dumps(document, sort_keys=True)


def run_manifest(
    template: str, spec: dict[str, Any], service: str = PROBE, run: str = ""
) -> str:
    """Return the AnalysisRun made from the ``spec`` of AnalysisTemplate ``template``.

    An AnalysisRun has no field that names a template: it carries the metrics and
    the args itself, so both are copied from the template and the args the probe
    knows (``RUN_ARGS``) are filled in. An arg with neither a default nor a known
    name could not get a value, so the controller would reject the run: it is
    refused here with the name of the arg.
    """
    values = {**RUN_ARGS, "service": service}
    for arg in spec["args"]:
        name = arg.get("name")
        if name not in values and "value" not in arg and "valueFrom" not in arg:
            raise ClusterError(
                f"the AnalysisTemplate {template} arg {name} has no value or default"
            )
    args = [
        {**arg, **({"value": values[arg["name"]]} if arg.get("name") in values else {})}
        for arg in spec["args"]
    ]
    document = {
        "apiVersion": "argoproj.io/v1alpha1",
        "kind": "AnalysisRun",
        "metadata": {
            "generateName": f"{PROBE}-",
            "labels": {"app": PROBE, **({RUN_LABEL: run} if run else {})},
            "annotations": {"vilna.io/analysis-template": template},
        },
        "spec": {"metrics": spec["metrics"], "args": args},
    }
    return json.dumps(document, sort_keys=True)


def template_spec(text: str, template: str) -> dict[str, Any]:
    """Return the metrics and args of an AnalysisTemplate read as JSON."""
    try:
        spec = json.loads(text)["spec"]
        metrics, args = spec["metrics"], spec.get("args") or []
    except (ValueError, KeyError, TypeError) as exc:
        raise ClusterError(f"the AnalysisTemplate {template} has no metrics") from exc
    if not (isinstance(metrics, list) and metrics) or not (
        isinstance(args, list) and all(isinstance(arg, dict) for arg in args)
    ):
        raise ClusterError(f"the AnalysisTemplate {template} has no usable metrics")
    return {"metrics": metrics, "args": args}


class KubectlCluster:
    """The local k3d cluster, reached through guarded ``kubectl`` calls.

    The dry run applies the AnalysisTemplates of ``--template-dir`` under a name that
    carries the run id and the run label, never under their own name, so a template
    of the same name that the cluster held before is neither changed nor deleted. The
    cleanup deletes by the run label only.
    """

    def __init__(
        self,
        context: str,
        profile: Any,
        template_dir: str,
        runner: Runner = subprocess_runner,
        template: str = TEMPLATE,
        image: str = PROBE_IMAGE,
    ) -> None:
        self.context = context
        self.profile = profile
        self.template_dir = template_dir
        self.runner = runner
        self.template = template
        self.image = image
        self.run_id = secrets.token_hex(4)
        self._probe = f"{PROBE}-{self.run_id}"
        self._template = f"{template}-{self.run_id}"
        self._applied = False
        self._deploys = 0
        self._service = self._probe

    def _kubectl(self, *args: str, stdin: str | None = None) -> str:
        argv = ["kubectl", "--context", self.context, *args]
        decision = allowlist.decide(argv, self.context, self.profile)
        if not decision.allowed:
            raise ClusterError(f"refused: {decision.reason}")
        code, output = self.runner(argv, stdin)
        if code != 0:
            raise ClusterError(f"kubectl {args[0]} failed: {output.strip()[:200]}")
        return output.strip()

    def _owned_templates(self) -> str:
        """Read the templates of the directory and return them renamed for this run."""
        text = self._kubectl(
            "apply", "--dry-run=client", "-f", self.template_dir, "-o", "json"
        )
        try:
            document = json.loads(text)
            items = document["items"] if document.get("kind") == "List" else [document]
            owned = [item for item in items if item["kind"] == "AnalysisTemplate"]
            for item in owned:
                item["metadata"] = {
                    "name": f"{item['metadata']['name']}-{self.run_id}",
                    "labels": {"app": PROBE, RUN_LABEL: self.run_id},
                }
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ClusterError("the AnalysisTemplates are not readable") from exc
        if not owned:
            raise ClusterError(f"no AnalysisTemplate found in {self.template_dir}")
        return json.dumps({"apiVersion": "v1", "kind": "List", "items": owned})

    def _apply_templates(self) -> None:
        if not self._applied:
            manifest = self._owned_templates()
            self._applied = True
            self._kubectl("apply", "-f", "-", stdin=manifest)
            service = probe_service_manifest(self._probe, self.run_id)
            self._kubectl("apply", "-f", "-", stdin=service)

    def reset_probe(self) -> str:
        self._apply_templates()
        self._kubectl("delete", "rollout", self._probe, "--ignore-not-found=true")
        self.deploy_probe(0.0)
        self._kubectl(
            "wait",
            f"rollout/{self._probe}",
            "--for=jsonpath={.status.phase}=Healthy",
            "--timeout=120s",
        )
        return self.rollout_state().stable

    def deploy_probe(self, error_ratio: float | None) -> None:
        self._deploys += 1
        self._service = f"{self._probe}-{self._deploys}"
        manifest = probe_manifest(
            error_ratio,
            self._template,
            self.image,
            self._service,
            self._probe,
            self.run_id,
        )
        self._kubectl("apply", "-f", "-", stdin=manifest)

    def await_canary(self) -> None:
        """Wait for the canary step to be reached, which needs the canary pods ready.

        The pods still need a scrape interval to show samples; the templates under
        test keep a ``<template>-min-traffic`` metric whose two conditions leave no data
        inconclusive, or an ``initialDelay`` for that, as the Story 3.7 k3d smoke
        job shows.
        """
        self._kubectl(
            "wait",
            f"rollout/{self._probe}",
            "--for=jsonpath={.status.currentStepIndex}=1",
            "--timeout=120s",
        )

    def create_analysis_run(self) -> str:
        text = self._kubectl("get", "analysistemplate", self._template, "-o", "json")
        manifest = run_manifest(
            self.template,
            template_spec(text, self.template),
            self._service,
            self.run_id,
        )
        output = self._kubectl("create", "-f", "-", "-o", "name", stdin=manifest)
        return output.rsplit("/", 1)[-1]

    def analysis_phase(self, run: str) -> str:
        return (
            self._kubectl("get", "analysisrun", run, "-o", "jsonpath={.status.phase}")
            or "Pending"
        )

    def rollout_state(self) -> RolloutState:
        text = self._kubectl("get", "rollout", self._probe, "-o", "json")
        try:
            status = json.loads(text).get("status") or {}
        except (ValueError, AttributeError) as exc:
            raise ClusterError("the Rollout status is not JSON") from exc
        return RolloutState(
            bool(status.get("abort")), str(status.get("stableRS") or "")
        )

    def cleanup(self) -> None:
        kinds = ["analysisrun", "rollout", "service"]
        if self._applied:
            kinds.append("analysistemplate")
        for kind in kinds:
            self._kubectl(
                "delete",
                kind,
                "-l",
                f"{RUN_LABEL}={self.run_id}",
                "--ignore-not-found=true",
            )
        self._applied = False


def poll_phase(
    cluster: Cluster,
    run: str,
    sleep: Callable[[float], None],
    interval: float,
    polls: int,
) -> str:
    """Poll the AnalysisRun until a terminal phase; ``Timeout`` when none comes."""
    for attempt in range(polls):
        phase = cluster.analysis_phase(run)
        if phase in TERMINAL:
            return phase
        if attempt + 1 < polls:
            sleep(interval)
    return "Timeout"


def await_abort(
    cluster: Cluster,
    sleep: Callable[[float], None],
    interval: float,
    polls: int,
) -> RolloutState:
    """Poll the Rollout until it shows the abort or the bound passes.

    The Rollout aborts on its own background analysis, which can lag behind the
    standalone AnalysisRun that already ended.
    """
    state = cluster.rollout_state()
    for _ in range(polls - 1):
        if state.aborted:
            break
        sleep(interval)
        state = cluster.rollout_state()
    return state


def run_case(
    cluster: Cluster,
    case: str,
    sleep: Callable[[float], None],
    interval: float,
    polls: int,
) -> tuple[str, str | None]:
    """Run one case and return its phase and the problem found, if any."""
    baseline = cluster.reset_probe()
    cluster.deploy_probe(RATIOS[case])
    cluster.await_canary()
    phase = poll_phase(cluster, cluster.create_analysis_run(), sleep, interval, polls)
    if phase != CASES[case]:
        return phase, f"{case}: expected {CASES[case]}, got {phase}"
    if case == "bad":
        state = await_abort(cluster, sleep, interval, polls)
        if not state.aborted:
            return phase, "bad: the probe Rollout does not show an abort"
        if state.stable != baseline:
            return phase, "bad: the stable revision changed after the abort"
    return phase, None


def run_cases(
    cluster: Cluster,
    cases: list[str],
    sleep: Callable[[float], None] = time.sleep,
    interval: float = POLL_INTERVAL_SECONDS,
    polls: int = POLLS,
) -> tuple[dict[str, str], list[str]]:
    """Run the cases in order; return their phases and the problems."""
    results: dict[str, str] = {}
    problems: list[str] = []
    try:
        for case in cases:
            results[case], problem = run_case(cluster, case, sleep, interval, polls)
            if problem:
                problems.append(problem)
    except BaseException:
        # Any exit, a KeyboardInterrupt included, must leave the cluster clean.
        _cleanup_quietly(cluster)
        raise
    cluster.cleanup()
    return results, problems


def _cleanup_quietly(cluster: Cluster) -> None:
    """Clean up after an error without letting a cleanup error replace it."""
    try:
        cluster.cleanup()
    except ClusterError as error:
        print(f"cleanup also failed: {error}", file=sys.stderr)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="analysis_dryrun.py")
    parser.add_argument("--context", required=True, help="local cluster context")
    parser.add_argument("--template-dir", required=True, help="AnalysisTemplate dir")
    parser.add_argument("--cases", default=",".join(CASES), help="comma list")
    parser.add_argument(
        "--profile", help="profile file (default .claude/devops-sdlc.yml)"
    )
    parser.add_argument("--repo", default=".", help="repository root")
    parser.add_argument("--template", default=TEMPLATE, help="AnalysisTemplate name")
    parser.add_argument("--probe-image", default=PROBE_IMAGE, help="probe image")
    parser.add_argument("--interval", type=float, default=POLL_INTERVAL_SECONDS)
    parser.add_argument("--polls", type=int, default=POLLS)
    parser.add_argument("--allow-network", action="store_true")
    return parser


def _emit(status: str, cases: dict[str, str], **extra: Any) -> None:
    print(json.dumps({"command": COMMAND, "status": status, "cases": cases, **extra}))


def _usage_error(args: argparse.Namespace) -> str | None:
    names = args.cases.split(",")
    if any(name not in CASES for name in names):
        return f"--cases must list some of {','.join(CASES)}"
    if not 0 < args.interval <= MAX_POLL_INTERVAL_SECONDS or args.polls < 1:
        return "--interval must be above 0 and at most 30, --polls at least 1"
    return None


def _refuse(message: str, code: int) -> tuple[Any, int]:
    """Print ``message`` and the failed last line; return the exit code."""
    print(message, file=sys.stderr)
    _emit("failed", {}, error=message)
    return None, code


def _guard(args: argparse.Namespace) -> tuple[Any, int]:
    """Validate the options and the context; return the profile or an exit code."""
    if not args.allow_network:
        return _refuse("the dry run pulls the probe image and needs --allow-network", 2)
    problem = _usage_error(args)
    if problem:
        return _refuse(problem, 2)
    try:
        profile = validate_profile.load_profile(args.profile, args.repo)
    except validate_profile.ProfileError as error:
        for key, reason in error.findings:
            print(f"VIOLATION: {key}: {reason}")
        _emit("failed", {}, error="the profile is invalid")
        return None, 1
    if allowlist.classify(args.context, profile) != "local":
        return _refuse(f"refused: {args.context} is not a local context", 2)
    return profile, 0


def _report(results: dict[str, str], problems: list[str]) -> int:
    for line in problems:
        print(f"FAILED: {line}", file=sys.stderr)
    extra = {"failed": problems} if problems else {}
    _emit("failed" if problems else "ok", results, **extra)
    return 1 if problems else 0


def main(
    argv: list[str] | None = None,
    cluster: Cluster | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    try:
        args = _parser().parse_args(argv)
    except SystemExit:
        _emit("failed", {}, error="usage error")
        return 2
    profile, code = _guard(args)
    if profile is None:
        return code
    engine = cluster or KubectlCluster(
        args.context,
        profile,
        args.template_dir,
        template=args.template,
        image=args.probe_image,
    )
    try:
        outcome = run_cases(
            engine, args.cases.split(","), sleep, args.interval, args.polls
        )
    except ToolMissingError as error:
        print(f"not run (tool missing): {error}", file=sys.stderr)
        _emit("not run (tool missing)", {}, error=str(error))
        return 2
    except ClusterError as error:
        print(f"failed: {error}", file=sys.stderr)
        _emit("failed", {}, error=str(error))
        return 1
    return _report(*outcome)


if __name__ == "__main__":
    sys.exit(main())
