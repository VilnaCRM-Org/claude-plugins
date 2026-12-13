#!/usr/bin/env python3
"""QA gate runner: the static gates G1 to G8 of the Kubernetes flow (Story 3.1).

``static [--scope service|deploy]`` runs the static gates in the fixed order G1 to
G8 and records one ledger row per gate (FR-19). Every tool runs through the profile
``make.*`` mapping by way of ``devops_k8s.py exec`` (an argument vector, no shell);
the plugin lints of G7 and G8 (``hosting_scope.py``, ``contract_check.py``,
``flag_files.py``) run in this process through their ``main`` functions. This module
starts no process of its own and opens no socket: the cluster adapter is
``devops_k8s``, the GitHub adapter is ``gh_comments`` and ``hosting_scope.fetch``.

A gate is ``passed``, ``failed`` or ``not run`` with a reason of the closed set
``REASONS`` (NFR-18). A ``null`` mapping is ``not run (capability absent)``, a tool
that cannot start ``not run (tool missing)``, a step over its budget ``not run
(timeout)``; none of them is ever ``passed``. A failing gate does not stop the later
static gates, so every finding is reported together. A row with a reason outside the
closed set raises ``LedgerError`` before anything is written.

G7 runs the ``conftest`` target and, only when the change touches
``scale.hosting_globs``, the Pulumi part: ``make.pulumi_validate``, the download of
the preview artifact (``hosting_scope.fetch``) and ``hosting_scope.py check`` on it.
Outside the hosting layer the sub-row ``G7-pulumi`` reads ``not run (no hosting
layer)`` and G7 is decided by conftest alone. Inside it a ``null`` key or a missing
artifact makes G7 ``not run`` and the run ``ESCALATED``. Without a change list
(``--paths`` or ``--base`` and ``--head``) the hosting layer is assumed touched. A run
that reaches the hosting part needs the head commit id (``--sha``, or ``--head`` when
it is a full commit id); without one it is a usage error, so that a missing artifact is
always reported as ``preview artifact missing``.

G8 runs ``contract_check.py lint-manifests`` over the render set of each
environment and with ``--compare``, ``lint-makefile``, ``flag_files.py check`` over
the flag files of the profile and, with ``--base-flags DIR`` (the flag files of the
pull request base), ``flag_files.py ladder`` for each flag whose definition differs.
The ladder step is not run without ``--base-flags`` and the report says so in
``degrade_notes``; a flag file missing from the base directory is a new file, so all
its flags are laddered against an empty base file that the run writes under
``target/do-sdlc/qa``. A mapped ``make.contract_lint`` runs as well.

``--scope deploy`` runs only G1, G2, G3, G4 and G8, adds ``contract_check.py
lint-deploy-diff`` (``--author``, ``--diff`` and ``--body`` are required; the opener
is ``app`` when the author is the profile ``org_app`` and ``agent`` otherwise) and,
with ``--post-status --allow-network --sha SHA``, posts the commit status
``devops-sdlc/static-gates`` on the head. R1 to R4 are not run for it.

The static run has one overall budget (``--budget``, 900 s by default, the 15
minutes of NFR-7): each step gets the smaller of ``--timeout`` and what is left, and a
step reached after the budget is spent is ``not run (timeout)`` without being started.

The ledger is written to ``target/do-sdlc/qa/static-<scope>.json`` and the report is
printed as JSON. Exit codes: 0 every gate passed, 1 a gate failed or did not run
(the report separates ``FAILED`` from ``ESCALATED``), 2 usage, unreadable input or
posting refused.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import math
import os
import re
import shutil
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

import contract_check  # noqa: E402
import devops  # noqa: E402
import devops_k8s  # noqa: E402
import flag_files  # noqa: E402
import gh_comments as gh  # noqa: E402
import hosting_scope  # noqa: E402
import miniyaml  # noqa: E402
import redaction  # noqa: E402
import result_record  # noqa: E402
import scale_select  # noqa: E402
import validate_profile  # noqa: E402

__all__ = ["LedgerError", "main", "make_row"]

PASSED, FAILED, NOT_RUN = result_record.OUTCOMES
REASONS = (
    "capability absent",
    "tool missing",
    "no container engine",
    "not applicable",
    "upstream gate failed",
    "timeout",
    "unsupported input",
    "no hosting layer",
    "preview artifact missing",
)
STATIC_GATES = ("G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8")
DEPLOY_GATES = ("G1", "G2", "G3", "G4", "G8")
RUNTIME_GATES = ("R1", "R2", "R3", "R4")
SCOPES = ("service", "deploy")
ENVIRONMENTS = ("local", "test", "prod")
FLAG_ENVIRONMENTS = flag_files.ENVIRONMENTS
MAKE_STEPS = {
    "G1": ("helm_lint", "helm_template"),
    "G2": ("kubeconform",),
    "G3": ("kube_linter",),
    "G4": ("policy_test",),
    "G5": ("trivy_config", "trivy_image", "trivy_fs"),
    "G6": ("promtool",),
}
PULUMI_ROW = "G7-pulumi"
STATUS_CONTEXT = "devops-sdlc/static-gates"
RENDER_DIR = "target/do-sdlc/render"
PREVIEW_DIR = "target/do-sdlc/pulumi-preview"
LEDGER_DIR = "target/do-sdlc/qa"
DEFAULT_BODY = "target/do-sdlc/pr-body.md"
DEFAULT_TIMEOUT = 900
MAX_TIMEOUT = 3600
DEFAULT_BUDGET = 900
EMPTY_FLAGS = f"{LEDGER_DIR}/empty-flags.yaml"
DETAIL_LIMIT = 300
_REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
_SHA = re.compile(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})")
_NOT_FOUND = re.compile(
    r"^make(?:\[\d+\])?: \*\*\* .*Error 127\s*$"
    r"|^\S*sh: (?:line )?(?:\d+: )?\S+: (?:command )?not found\s*$",
    re.MULTILINE,
)
_TOOL_NOT_FOUND = 127


class LedgerError(ValueError):
    """A ledger row that the closed vocabulary does not allow (NFR-18)."""


class ExecResult(NamedTuple):
    """What one lint or ``devops_k8s.py exec`` call left behind."""

    code: int
    stdout: str
    stderr: str


class Step(NamedTuple):
    """The outcome of one tool call inside a gate."""

    gate: str
    label: str
    outcome: str
    reason: str
    detail: str


Exec = Callable[[str], ExecResult]
ExecFactory = Callable[[Path, Path, int], Exec]
Plugin = Callable[[str, list[str]], ExecResult]
Fetch = Callable[[str, str, str, Path], list[str]]


class Adapters(NamedTuple):
    """The outside world of the runner; unit tests replace every field."""

    exec_factory: ExecFactory
    plugin: Plugin
    fetch: Fetch
    gh_runner: gh.Runner


def make_row(name: str, outcome: str, reason: str = "") -> dict[str, str]:
    """Return one ledger row; raise ``LedgerError`` outside the closed vocabulary."""
    if outcome not in result_record.OUTCOMES:
        raise LedgerError(f"outcome {outcome!r} is not one of {result_record.OUTCOMES}")
    if outcome == NOT_RUN and reason not in REASONS:
        raise LedgerError(f"reason {reason!r} is outside the closed set")
    if outcome != NOT_RUN and reason:
        raise LedgerError(f"a {outcome} row carries no reason, got {reason!r}")
    return {"name": name, "outcome": outcome, "reason": reason}


# --- the adapters -------------------------------------------------------------------


def _capture(call: Callable[[list[str]], int], argv: list[str]) -> ExecResult:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = call(argv)
        except SystemExit as stop:
            code = stop.code if isinstance(stop.code, int) else 2
    return ExecResult(code, out.getvalue(), err.getvalue())


def exec_factory(root: Path, profile: Path, timeout: int) -> Exec:
    """Return the runner of one make key through ``devops_k8s.py exec``."""

    def run(key: str) -> ExecResult:
        argv = [
            "exec",
            "--repo",
            str(root),
            "--profile",
            str(profile),
            "--timeout",
            str(timeout),
            "--make-key",
            key,
        ]
        return _capture(devops_k8s.main, argv)

    return run


def _plugins() -> dict[str, Callable[[list[str]], int]]:
    return {
        "contract_check": contract_check.main,
        "flag_files": flag_files.main,
        "hosting_scope": hosting_scope.main,
    }


def run_plugin(name: str, argv: list[str]) -> ExecResult:
    """Run the ``main`` of one plugin lint in this process, output captured."""
    return _capture(_plugins()[name], argv)


def fetch_preview(repo: str, sha: str, key: str, out: Path) -> list[str]:
    """Download the preview artifact through the hosting scope adapter."""
    return hosting_scope.fetch(repo, sha, key, out)


def default_adapters() -> Adapters:
    return Adapters(exec_factory, run_plugin, fetch_preview, gh.default_runner)


# --- classification -----------------------------------------------------------------


def _record(text: str) -> dict[str, Any] | None:
    try:
        record = json.loads(text)
    except ValueError:
        return None
    return record if isinstance(record, dict) else None


def _tail(*texts: str) -> str:
    """Keep the last ``DETAIL_LIMIT`` characters, cut at a word boundary."""
    joined = " ".join(" ".join(text.split()) for text in texts if text.strip())
    text = redaction.redact(joined)
    if len(text) <= DETAIL_LIMIT:
        return text
    kept = text[-DETAIL_LIMIT:]
    space = kept.find(" ")
    if text[-DETAIL_LIMIT - 1] != " " and space >= 0:
        kept = kept[space + 1 :]
    return kept


def _tool_missing(record: dict[str, Any]) -> bool:
    if record.get("exit_code") == _TOOL_NOT_FOUND:
        return True
    return bool(_NOT_FOUND.search(str(record.get("stderr", ""))))


def classify_exec(result: ExecResult) -> tuple[str, str, str]:
    """Map one ``devops_k8s.py exec`` result to ``(outcome, reason, detail)``."""
    record = _record(result.stdout)
    if record is None:
        return NOT_RUN, "unsupported input", _tail(result.stderr, result.stdout)
    status = record.get("status")
    detail = _tail(str(record.get("stderr", "")), result.stderr)
    if status == "CAPABILITY_ABSENT":
        return NOT_RUN, "capability absent", detail
    if status == "NOT_STARTED":
        return NOT_RUN, "tool missing", detail
    if status == "TIMEOUT":
        return NOT_RUN, "timeout", detail
    if status == "FAILED" and _tool_missing(record):
        return NOT_RUN, "tool missing", detail
    if status == "FAILED":
        return (
            FAILED,
            "",
            _tail(str(record.get("stderr", "")), str(record.get("stdout", ""))),
        )
    if status == "COMPLETED" and result.code == 0:
        return PASSED, "", ""
    return NOT_RUN, "unsupported input", detail


def classify_plugin(result: ExecResult) -> tuple[str, str, str]:
    """Map the exit code of a plugin lint: 0 passed, 1 failed, else not run."""
    detail = _tail(result.stdout, result.stderr)
    if result.code == 0:
        return PASSED, "", ""
    if result.code == 1:
        return FAILED, "", detail
    return NOT_RUN, "unsupported input", detail


def combine(parts: list[tuple[str, str]]) -> tuple[str, str]:
    """Fold step outcomes: a failure wins, then the first ``not run``."""
    if any(outcome == FAILED for outcome, _ in parts):
        return FAILED, ""
    for outcome, reason in parts:
        if outcome == NOT_RUN:
            return NOT_RUN, reason
    return PASSED, ""


# --- the run context ----------------------------------------------------------------


class Context:
    """Inputs and adapters of one static run."""

    def __init__(
        self,
        args: argparse.Namespace,
        root: Path,
        profile_path: Path,
        profile: dict[str, Any],
        adapters: Adapters,
        paths: list[str] | None,
    ) -> None:
        self.args = args
        self.root = root
        self.profile_path = profile_path
        self.profile = profile
        self.adapters = adapters
        self.deadline = time.monotonic() + args.budget
        self.paths = paths
        self.outcomes: dict[str, str] = {}
        self.notes: list[str] = []

    @property
    def deploy(self) -> bool:
        return self.args.scope == "deploy"

    @property
    def hosting(self) -> bool:
        """True when the change touches ``scale.hosting_globs`` (fail closed)."""
        globs = list((self.profile.get("scale") or {}).get("hosting_globs") or [])
        if self.paths is None:
            return bool(globs)
        return any(scale_select._matches(path, globs) for path in self.paths)

    def make_step(self, gate: str, key: str) -> Step:
        left = math.ceil(self.deadline - time.monotonic())
        if left < 1:
            detail = f"the {self.args.budget} s static budget is spent"
            return Step(gate, f"make.{key}", NOT_RUN, "timeout", detail)
        run = self.adapters.exec_factory(
            self.root, self.profile_path, min(self.args.timeout, left)
        )
        outcome, reason, detail = classify_exec(run(key))
        return Step(gate, f"make.{key}", outcome, reason, detail)

    def lint_step(self, gate: str, label: str, name: str, argv: list[str]) -> Step:
        outcome, reason, detail = classify_plugin(self.adapters.plugin(name, argv))
        return Step(gate, label, outcome, reason, detail)


GateResult = tuple[list[dict[str, str]], list[Step]]


def _row_of(name: str, steps: list[Step]) -> dict[str, str]:
    outcome, reason = combine([(step.outcome, step.reason) for step in steps])
    return make_row(name, outcome, reason)


def _make_gate(name: str) -> Callable[[Context], GateResult]:
    def run(ctx: Context) -> GateResult:
        steps = [ctx.make_step(name, key) for key in MAKE_STEPS[name]]
        return [_row_of(name, steps)], steps

    return run


# --- G7 -----------------------------------------------------------------------------


def _head_sha(args: argparse.Namespace) -> str:
    """The commit id of the preview: ``--sha``, else ``--head`` when it is one."""
    if args.sha:
        return str(args.sha)
    return str(args.head) if args.head and _SHA.fullmatch(args.head) else ""


def _preview_inputs(ctx: Context) -> tuple[str, str, str]:
    node = ctx.profile.get("hosting_scope") or {}
    project = ctx.profile.get("project") or {}
    repo = ctx.args.repo_slug or project.get("repo") or ""
    return str(repo), _head_sha(ctx.args), str(node.get("preview_artifact") or "")


def _inside(root: Path, relative: str) -> Path:
    """Return ``root/relative`` after refusing a path that leaves the root.

    A ``target`` or ``target/do-sdlc`` symlink in a checkout under test must not
    redirect a write or a removal outside the repository.
    """
    resolved = (root / relative).resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise devops.Invalid(f"{relative} resolves outside the repository")
    return root / relative


def _fetch_step(ctx: Context) -> Step:
    repo, sha, key = _preview_inputs(ctx)
    out = _inside(ctx.root, PREVIEW_DIR)
    if out.is_dir() and not out.is_symlink():
        shutil.rmtree(out)
    try:
        ctx.adapters.fetch(repo, sha, key, out)
    except hosting_scope.ArtifactMissingError:
        return Step("G7", "preview fetch", NOT_RUN, "preview artifact missing", "")
    except Exception as error:  # any unusable artifact is not a pass
        text = redaction.redact(f"cannot fetch the preview: {error}")
        return Step("G7", "preview fetch", NOT_RUN, "unsupported input", text)
    return Step("G7", "preview fetch", PASSED, "", "")


def _pulumi_steps(ctx: Context) -> tuple[list[Step], list[Step]]:
    """Return the steps of the hosting part before and after conftest.

    The preview is fetched first so that conftest and the scope check both read
    the preview of this very run (FR-19, AC6).
    """
    validate = ctx.make_step("G7", "pulumi_validate")
    fetched = _fetch_step(ctx)
    return [validate, fetched], _scope_check(ctx, fetched)


def _scope_check(ctx: Context, fetched: Step) -> list[Step]:
    if fetched.outcome != PASSED:
        return []
    argv = ["check", str(ctx.root / PREVIEW_DIR), "--profile", str(ctx.profile_path)]
    return [ctx.lint_step("G7", "hosting scope check", "hosting_scope", argv)]


def _gate7(ctx: Context) -> GateResult:
    if not ctx.hosting:
        conftest = ctx.make_step("G7", "conftest")
        sub = Step("G7", PULUMI_ROW, NOT_RUN, "no hosting layer", "")
        rows = [_row_of("G7", [conftest]), make_row(PULUMI_ROW, NOT_RUN, sub.reason)]
        return rows, [conftest, sub]
    fetch, check = _pulumi_steps(ctx)
    conftest = ctx.make_step("G7", "conftest")
    pulumi = [*fetch, *check]
    steps = [*fetch, conftest, *check]
    return [_row_of("G7", steps), _row_of(PULUMI_ROW, pulumi)], steps


# --- G8 -----------------------------------------------------------------------------


def _render_steps(ctx: Context) -> list[Step]:
    renders = {env: ctx.root / RENDER_DIR / env for env in ENVIRONMENTS}
    missing = [env for env, path in renders.items() if not path.is_dir()]
    if missing:
        reason = (
            "unsupported input"
            if ctx.outcomes.get("G1") == PASSED
            else "upstream gate failed"
        )
        return [Step("G8", "render sets", NOT_RUN, reason, f"missing {missing}")]
    profile = ["--profile", str(ctx.profile_path)]
    steps = [
        ctx.lint_step(
            "G8",
            f"lint-manifests {env}",
            "contract_check",
            ["lint-manifests", str(path), "--env", env, *profile],
        )
        for env, path in renders.items()
    ]
    compare = [str(renders[env]) for env in ENVIRONMENTS]
    argv = ["lint-manifests", "--compare", *compare, *profile]
    steps.append(ctx.lint_step("G8", "lint-manifests compare", "contract_check", argv))
    return steps


def _makefile_step(ctx: Context) -> Step:
    makefile = ctx.root / "Makefile"
    if not makefile.is_file():
        return Step("G8", "lint-makefile", NOT_RUN, "unsupported input", "no Makefile")
    argv = ["lint-makefile", str(makefile)]
    return ctx.lint_step("G8", "lint-makefile", "contract_check", argv)


def _flag_files(ctx: Context) -> dict[str, str]:
    files = (ctx.profile.get("flags") or {}).get("files") or {}
    return {env: str(files[env]) for env in FLAG_ENVIRONMENTS if env in files}


def _flag_check_steps(ctx: Context, files: dict[str, str]) -> list[Step]:
    steps = []
    for env, name in files.items():
        argv = ["check", str(ctx.root / name), "--env", env]
        peer = files.get(next(e for e in FLAG_ENVIRONMENTS if e != env))
        if peer:
            argv += ["--peer", str(ctx.root / peer)]
        steps.append(ctx.lint_step("G8", f"flag check {env}", "flag_files", argv))
    return steps


def _flags_of(path: Path) -> dict[str, Any]:
    document = miniyaml.loads(path.read_text(encoding="utf-8"))
    return document if isinstance(document, dict) else {}


def _changed_flags(head: Path, base: Path) -> list[str]:
    """Return the flags whose definition differs; a new flag file is all new."""
    now = _flags_of(head)
    before = _flags_of(base) if base.is_file() else {}
    return [str(key) for key, value in now.items() if before.get(key) != value]


def _empty_base(ctx: Context) -> Path:
    """Write the empty flag file that stands for a base file that is missing."""
    empty = _inside(ctx.root, EMPTY_FLAGS)
    empty.parent.mkdir(parents=True, exist_ok=True)
    empty.write_text("{}\n", encoding="utf-8")
    return empty


def _ladder_steps(ctx: Context, env: str, name: str) -> list[Step]:
    head = ctx.root / name
    base = Path(ctx.args.base_flags) / name
    try:
        keys = _changed_flags(head, base)
    except (OSError, ValueError) as error:
        text = redaction.redact(f"cannot read the flag files: {error}")
        return [Step("G8", f"flag ladder {env}", NOT_RUN, "unsupported input", text)]
    if keys and not base.is_file():
        base = _empty_base(ctx)
    rules = ctx.args.rules or str(ctx.profile_path)
    body = ctx.args.pr_body or str(ctx.root / DEFAULT_BODY)
    return [
        ctx.lint_step(
            "G8",
            f"flag ladder {env} {key}",
            "flag_files",
            [
                *("ladder", "--base", str(base), "--head", str(head)),
                *("--flag", key, "--rules", rules, "--pr-body", body),
                *("--env", env),
            ],
        )
        for key in keys
    ]


def _unladdered(ctx: Context, files: dict[str, str]) -> list[Step]:
    """A flag change without base files cannot be laddered: not run, never passed."""
    touched = ctx.paths is None or any(
        _normal(path) in {_normal(name) for name in files.values()}
        for path in ctx.paths
    )
    if not touched:
        return []
    detail = "a flag file changed and no --base-flags directory was given"
    return [Step("G8", "flag ladder", NOT_RUN, "unsupported input", detail)]


def _normal(path: str) -> str:
    return path.removeprefix("./")


def _flag_steps(ctx: Context) -> list[Step]:
    files = _flag_files(ctx)
    steps = _flag_check_steps(ctx, files)
    if not ctx.args.base_flags:
        if files:
            ctx.notes.append("flag ladder not run: no --base-flags directory given")
            steps.extend(_unladdered(ctx, files))
        return steps
    for env, name in files.items():
        steps.extend(_ladder_steps(ctx, env, name))
    return steps


def _same_actor(author: str, app: str) -> bool:
    """True only for the App login forms ``<app>[bot]`` and ``app/<app>``."""
    if not app:
        return False
    return author.lower() in {f"{app.lower()}[bot]", f"app/{app.lower()}"}


def _deploy_step(ctx: Context) -> Step:
    app = str(ctx.profile.get("org_app") or "")
    opener = "app" if _same_actor(ctx.args.author, app) else "agent"
    checkout = ctx.args.checkout or str(ctx.root)
    argv = ["lint-deploy-diff", ctx.args.diff, "--opener", opener]
    argv += ["--body", ctx.args.body, "--head", checkout]
    return ctx.lint_step("G8", "lint-deploy-diff", "contract_check", argv)


def _gate8(ctx: Context) -> GateResult:
    steps = _render_steps(ctx)
    steps.append(_makefile_step(ctx))
    steps.extend(_flag_steps(ctx))
    if (ctx.profile.get("make") or {}).get("contract_lint"):
        steps.append(ctx.make_step("G8", "contract_lint"))
    if ctx.deploy:
        steps.append(_deploy_step(ctx))
    return [_row_of("G8", steps)], steps


GATES: dict[str, Callable[[Context], GateResult]] = {
    **{name: _make_gate(name) for name in MAKE_STEPS},
    "G7": _gate7,
    "G8": _gate8,
}


# --- the run and its report ---------------------------------------------------------


def _required_not_run(rows: list[dict[str, str]]) -> bool:
    """Any ``not run`` row ends the run ESCALATED but the no-hosting-layer sub-row."""
    return any(
        row["outcome"] == NOT_RUN and row["reason"] != "no hosting layer"
        for row in rows
    )


def _status_of(rows: list[dict[str, str]]) -> str:
    if any(row["outcome"] == FAILED for row in rows):
        return "FAILED"
    return "ESCALATED" if _required_not_run(rows) else "PASS"


def _findings(steps: list[Step]) -> list[dict[str, str]]:
    return [
        {
            "gate": step.gate,
            "step": step.label,
            "outcome": step.outcome,
            "reason": step.reason,
            "detail": step.detail,
        }
        for step in steps
        if step.outcome != PASSED and step.reason != "no hosting layer"
    ]


def run_static(ctx: Context) -> dict[str, Any]:
    """Run the gates of the scope in order and return the report."""
    rows: list[dict[str, str]] = []
    steps: list[Step] = []
    for name in DEPLOY_GATES if ctx.deploy else STATIC_GATES:
        gate_rows, gate_steps = GATES[name](ctx)
        ctx.outcomes[name] = gate_rows[0]["outcome"]
        rows.extend(gate_rows)
        steps.extend(gate_steps)
    report: dict[str, Any] = {
        "scope": ctx.args.scope,
        "status": _status_of(rows),
        "rows": rows,
        "findings": _findings(steps),
        "degrade_notes": ctx.notes,
    }
    if ctx.deploy:
        report["not_run_gates"] = list(RUNTIME_GATES)
    return report


def _write_ledger(root: Path, report: dict[str, Any]) -> Path:
    directory = _inside(root, LEDGER_DIR)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"static-{report['scope']}.json"
    descriptor, temporary = tempfile.mkstemp(dir=directory, prefix=".ledger-")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(report, handle, indent=2)
            handle.write("\n")
        os.replace(temporary, target)
    except BaseException:
        os.unlink(temporary)
        raise
    return target


def post_status(report: dict[str, Any], repo: str, sha: str, runner: gh.Runner) -> None:
    """Post the commit status of the static gates on the head (GitHub POST)."""
    if not _REPO.fullmatch(repo) or ".." in repo.split("/"):
        raise gh.GhError(f"repository must look like owner/name, got {repo!r}")
    if not _SHA.fullmatch(sha):
        raise gh.GhError("the status needs the full commit id in --sha")
    state = "success" if report["status"] == "PASS" else "failure"
    payload = {
        "state": state,
        "context": STATUS_CONTEXT,
        "description": f"static gates {report['status']}",
    }
    runner(
        ["api", "-X", "POST", f"repos/{repo}/statuses/{sha}", "--input", "-"],
        json.dumps(payload),
    )


# --- command line -------------------------------------------------------------------


def _changed_paths(args: argparse.Namespace, root: Path) -> list[str] | None:
    if args.paths:
        text = Path(args.paths).read_text(encoding="utf-8")
        return [line.strip() for line in text.splitlines() if line.strip()]
    if args.base and args.head:
        return result_record.git_diff_names(args.base, args.head, cwd=root)
    return None


def _range_problem(args: argparse.Namespace) -> str | None:
    if not 1 <= args.timeout <= MAX_TIMEOUT:
        return f"--timeout must be between 1 and {MAX_TIMEOUT} seconds"
    if not 1 <= args.budget <= MAX_TIMEOUT:
        return f"--budget must be between 1 and {MAX_TIMEOUT} seconds"
    return None


def _static_problem(args: argparse.Namespace) -> str | None:
    if args.scope == "deploy" and not (args.author and args.diff and args.body):
        return "--scope deploy needs --author, --diff and --body"
    if args.post_status and not (args.scope == "deploy" and args.sha):
        return "--post-status needs --scope deploy and --sha"
    if args.post_status and not args.allow_network:
        return "--post-status needs --allow-network"
    return _range_problem(args)


def _post(args: argparse.Namespace, ctx: Context, report: dict[str, Any]) -> None:
    project = ctx.profile.get("project") or {}
    repo = args.repo_slug or str(project.get("repo") or "")
    post_status(report, repo, args.sha, ctx.adapters.gh_runner)


def _run_static(args: argparse.Namespace, adapters: Adapters) -> int:
    problem = _static_problem(args)
    if problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2
    root = devops.repository(args.repo)
    profile_path = (
        Path(args.profile) if args.profile else root / validate_profile.PROFILE_PATH
    )
    profile = validate_profile.load_profile(profile_path, root)
    ctx = Context(
        args, root, profile_path, profile, adapters, _changed_paths(args, root)
    )
    if not ctx.deploy and ctx.hosting and not _head_sha(args):
        print(
            "error: a hosting-layer change needs --sha (or --head as a commit id)",
            file=sys.stderr,
        )
        return 2
    report = run_static(ctx)
    _write_ledger(root, report)
    print(json.dumps(report, indent=2))
    if args.post_status:
        _post(args, ctx, report)
    return 0 if report["status"] == "PASS" else 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="QA gate runner of the Kubernetes flow."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    static = commands.add_parser("static", help="run the static gates G1 to G8")
    static.add_argument("--scope", choices=SCOPES, default="service")
    static.add_argument("--repo", default=".", help="repository root")
    static.add_argument("--profile", help="profile file (default the repo profile)")
    static.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    static.add_argument(
        "--budget", type=int, default=DEFAULT_BUDGET, help="seconds for the whole run"
    )
    static.add_argument("--paths", help="file listing the changed paths")
    static.add_argument("--base", help="base ref of the change")
    static.add_argument("--head", help="head ref of the change")
    static.add_argument("--repo-slug", help="owner/name (default the profile one)")
    static.add_argument("--sha", help="full head commit id")
    static.add_argument("--base-flags", help="flag files of the pull request base")
    static.add_argument("--rules", help="rules file of the flag ladder")
    static.add_argument("--pr-body", help="file with the pull request body")
    static.add_argument("--author", help="login of the pull request author")
    static.add_argument("--diff", help="unified diff of the pull request")
    static.add_argument("--body", help="file with the pull request body (deploy)")
    static.add_argument("--checkout", help="head checkout directory (deploy)")
    static.add_argument("--post-status", action="store_true")
    static.add_argument("--allow-network", action="store_true")
    return parser


def _describe(error: OSError) -> str:
    """Name the file of an OS error so that the message is actionable."""
    reason = error.strerror or str(error)
    return f"{reason}: {error.filename}" if error.filename else reason


def main(argv: list[str] | None = None, adapters: Adapters | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return _run_static(args, adapters or default_adapters())
    except validate_profile.ProfileError as error:
        for key, reason in error.findings:
            print(f"VIOLATION: {key}: {reason}", file=sys.stderr)
        return 2
    except (devops.Invalid, result_record.RecordError, gh.GhError) as error:
        print(redaction.redact(f"error: {error}"), file=sys.stderr)
        return 2
    except OSError as error:
        print(f"error: {_describe(error)}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
