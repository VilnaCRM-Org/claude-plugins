#!/usr/bin/env python3
"""Tool allowlist and write-path guard (FR-11, FR-21, FR-26, NFR-8, NFR-18).

``decide(argv, context, profile)`` is a pure function that answers one
question: may this argument vector run? It returns ``Decision(allowed,
reason)`` and never starts a process, reads a file or touches the network.

The rules follow the Safety Model:

* The tool is ``argv[0]`` and must be on the allowlist; anything else is
  refused, ``pulumi`` included, because the agent holds no Pulumi Cloud or
  provider credential (org ADR-49).
* ``kubectl``, ``helm`` and ``argocd`` need a context. ``context`` is the
  context the caller runs against; the vector may repeat it with
  ``--context``, ``--kube-context`` or ``--argocd-context`` and every
  occurrence must name the same context. The guarded route in
  ``devops_k8s.py`` injects the flag, so the process that starts always runs
  against the context that was decided. A missing context, or a context in no
  profile list, is refused because unknown is non-local. The offline ``helm``
  verbs need no context.
* A context from ``contexts.local`` allows every verb of those three tools.
  A context from ``contexts.main`` or ``contexts.rehearsal`` allows only the
  explicit read set; every other verb, listed in ``DENIED_VERBS`` or not, is
  refused. The two tables are the test matrix of the guard.
* ``k3d`` and ``tilt`` run only against a local context.
* ``gh`` and ``git`` carry the write-path rules: no merge, no ruleset or
  branch-protection write, no workflow dispatch, no push to a default branch,
  ``deploy/prod`` or a ``prod/*`` tag, no force or hook-bypass flag.
  A default branch is recognised by name (``main``, ``master``, ``trunk``,
  ``develop``) because the function holds no repository state.

``allowlist.py check [--context C] [--profile FILE] [--repo DIR] -- ARGV...``
prints ``{"allowed": bool, "reason": str}``. Exit codes: 0 allowed, 1 invalid
profile, 2 refused or usage error.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import re
import sys
from pathlib import Path
from typing import Any, NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

import validate_profile  # noqa: E402

__all__ = [
    "DENIED_VERBS",
    "READ_VERBS",
    "TOOLS",
    "Decision",
    "classify",
    "decide",
    "main",
]

TOOLS = (
    "helm",
    "kubectl",
    "kubeconform",
    "kube-linter",
    "policy-tester",
    "conftest",
    "trivy",
    "promtool",
    "tilt",
    "k3d",
    "argocd",
    "cosign",
    "make",
    "git",
    "gh",
)

CONTEXT_FLAGS = ("--context", "--kube-context", "--argocd-context")
PRE_VALUE = frozenset(
    (*CONTEXT_FLAGS, "-n", "--namespace", "--kubeconfig", "-R", "--repo")
)
PRE_BOOL = frozenset(("--debug",))
SHARED = ("main", "rehearsal")

READ_VERBS: dict[str, tuple[tuple[str, ...], ...]] = {
    "kubectl": (
        ("get",),
        ("describe",),
        ("logs",),
        ("top",),
        ("events",),
        ("explain",),
        ("api-resources",),
        ("version",),
        ("auth", "can-i"),
        ("argo", "rollouts", "get"),
        ("argo", "rollouts", "list"),
        ("argo", "rollouts", "status"),
    ),
    "helm": (("get",), ("list",), ("status",), ("history",)),
    "argocd": (
        ("app", "get"),
        ("app", "list"),
        ("app", "diff"),
        ("app", "history"),
        ("app", "manifests"),
    ),
}

DENIED_VERBS: dict[str, tuple[tuple[str, ...], ...]] = {
    "kubectl": tuple(
        (verb,)
        for verb in (
            "apply create delete patch edit replace scale rollout annotate label "
            "drain cordon uncordon taint exec cp port-forward attach debug set "
            "expose run certificate"
        ).split()
    )
    + (("auth", "reconcile"),),
    "helm": tuple((verb,) for verb in "install upgrade uninstall rollback push".split())
    + (("repo", "add"),),
    "argocd": tuple(
        ("app", verb)
        for verb in "sync rollback delete set patch terminate-op create".split()
    )
    + (("app", "actions", "run"), ("proj",)),
    "pulumi": tuple(
        (verb,) for verb in "up destroy import refresh cancel login".split()
    )
    + (("state", "delete"),),
}

HELM_OFFLINE = frozenset(("lint", "template", "show", "verify", "dependency"))
COSIGN_READ = frozenset(
    ("verify", "verify-attestation", "verify-blob", "tree", "triangulate", "version")
)
GIT_SUBCOMMANDS = frozenset(
    "status diff log show rev-parse branch switch checkout add commit restore "
    "fetch pull ls-files blame describe merge-base push".split()
)
DEFAULT_BRANCHES = frozenset(("main", "master", "trunk", "develop", "HEAD"))
PUSH_FLAGS = frozenset(
    ("-u", "--set-upstream", "-q", "--quiet", "-v", "--verbose", "-n", "--dry-run")
    + ("--atomic", "--progress")
)
GH_DENIED = (
    ("pr", "merge"),
    ("pr", "review"),
    ("pr", "close"),
    ("workflow", "run"),
    ("workflow", "enable"),
    ("workflow", "disable"),
)
GH_ALLOWED = (
    ("pr", "create"),
    ("pr", "ready"),
    ("pr", "view"),
    ("pr", "list"),
    ("pr", "diff"),
    ("pr", "checks"),
    ("pr", "status"),
    ("pr", "comment"),
    ("pr", "edit"),
    ("pr", "checkout"),
    ("issue", "create"),
    ("issue", "view"),
    ("issue", "list"),
    ("issue", "comment"),
    ("run", "list"),
    ("run", "view"),
    ("run", "watch"),
    ("workflow", "list"),
    ("workflow", "view"),
    ("ruleset", "list"),
    ("ruleset", "view"),
    ("ruleset", "check"),
    ("repo", "view"),
)
API_VALUE = frozenset(
    ("-X", "--method", "-f", "-F", "--field", "--raw-field", "-H", "--header")
    + ("--input", "-q", "--jq", "-t", "--template", "--hostname", "--cache")
)
API_BOOL = frozenset(
    ("--paginate", "--silent", "-i", "--include", "--verbose", "--slurp")
)
API_METHOD = frozenset(("-X", "--method"))
API_BODY = frozenset(("-f", "-F", "--field", "--raw-field", "--input"))
_REPO = r"repos/[^/]+/[^/]+"
API_WRITES = (
    ("POST", re.compile(_REPO + r"/issues/\d+/comments")),
    ("PATCH", re.compile(_REPO + r"/issues/comments/\d+")),
    ("POST", re.compile(_REPO + r"/pulls/\d+/comments")),
    ("POST", re.compile(_REPO + r"/pulls/\d+/comments/\d+/replies")),
    ("PATCH", re.compile(_REPO + r"/pulls/comments/\d+")),
    ("POST", re.compile(_REPO + r"/statuses/[0-9a-fA-F]{7,64}")),
    ("POST", re.compile(_REPO + r"/pulls")),
    ("POST", re.compile(_REPO + r"/issues")),
)
API_DENIED = (
    (re.compile(r"/merges?(/|$)"), "a merge endpoint"),
    (re.compile(r"/rulesets?(/|$)"), "a ruleset write"),
    (re.compile(r"/protection(/|$)"), "a branch-protection write"),
    (re.compile(r"/dispatches(/|$)"), "a workflow dispatch"),
    (re.compile(r"/git/refs(/|$)"), "a ref write"),
    (re.compile(r"/contents/"), "a contents write"),
)
# Flags that send a call to another cluster, server or credential than the context.
REDIRECT_FLAGS = frozenset(
    (
        "--server",
        "-s",
        "--cluster",
        "--user",
        "--token",
        "--kubeconfig",
        "--kube-apiserver",
        "--kube-token",
        "--grpc-web-root-path",
        "--core",
        "--auth-token",
        "--config",
    )
)
BARE_TARGET = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")
SHORT_FLAGS = re.compile(r"-[A-Za-z]+\Z")


class Decision(NamedTuple):
    """The verdict on one argument vector."""

    allowed: bool
    reason: str


def _yes(reason: str) -> Decision:
    return Decision(True, reason)


def _no(reason: str) -> Decision:
    return Decision(False, reason)


def _names(profile: Any, kind: str) -> list[str]:
    contexts = (profile or {}).get("contexts") or {}
    entries = contexts.get(kind) or []
    return [entry["name"] if isinstance(entry, dict) else entry for entry in entries]


def classify(context: str, profile: Any) -> str:
    """Return ``main``, ``rehearsal``, ``local`` or ``unknown`` for a context name.

    The shared clusters are tested first, so a name that two lists could claim
    is never treated as local.
    """
    for kind in (*SHARED, "local"):
        if any(fnmatch.fnmatchcase(context, name) for name in _names(profile, kind)):
            return kind
    return "unknown"


def _flag_values(argv: list[str]) -> list[str]:
    values = []
    for index, token in enumerate(argv):
        name, eq, value = token.partition("=")
        if name not in CONTEXT_FLAGS:
            continue
        following = argv[index + 1] if index + 1 < len(argv) else ""
        values.append(value if eq else following)
    return values


def _resolve(argv: list[str], context: str | None) -> tuple[str | None, str | None]:
    """Return ``(context, error)``: the one context the vector runs against."""
    values = _flag_values(argv)
    if context:
        values.append(context)
    distinct = set(values)
    if len(distinct) > 1:
        return None, "conflicting contexts: " + ", ".join(sorted(distinct))
    if "" in distinct:
        return None, "an empty context value is refused"
    return (next(iter(distinct)) if distinct else None), None


def _verb_index(argv: list[str]) -> int | None:
    """Index of the verb, skipping only global flags of known arity."""
    index = 1
    while index < len(argv):
        token = argv[index]
        if not token.startswith("-"):
            return index
        name, eq, _ = token.partition("=")
        if name in PRE_VALUE:
            index += 1 if eq else 2
        elif name in PRE_BOOL and not eq:
            index += 1
        else:
            return None
    return None


def _prefix(
    words: tuple[str, ...], table: tuple[tuple[str, ...], ...]
) -> tuple[str, ...] | None:
    for entry in table:
        if words[: len(entry)] == entry:
            return entry
    return None


def _read_only(tool: str, words: tuple[str, ...], context: str, kind: str) -> Decision:
    place = f"{kind} context {context}"
    if _prefix(words, READ_VERBS[tool]):
        return _yes(f"read verb of {tool} against the {place}")
    denied = _prefix(words, DENIED_VERBS.get(tool, ()))
    if denied:
        verb = " ".join(denied)
        return _no(f"{tool} {verb} is a write verb and is refused on the {place}")
    return _no(
        f"{tool} {' '.join(words[:2])} is not in the read set of the {place};"
        " everything unlisted is refused"
    )


def _redirect(argv: list[str]) -> str | None:
    for token in argv[1:]:
        name = token.partition("=")[0]
        if name in REDIRECT_FLAGS:
            return name
    return None


def _cluster(argv: list[str], context: str | None, profile: Any) -> Decision:
    tool = argv[0]
    chosen, error = _resolve(argv, context)
    if error:
        return _no(error)
    index = _verb_index(argv)
    if index is None:
        return _no(f"{tool} has no verb, or an unknown flag precedes the verb")
    words = tuple(argv[index:])
    if tool == "helm" and words[0] in HELM_OFFLINE:
        return _yes(f"offline helm verb {words[0]}")
    if chosen is None:
        return _no(f"{tool} without a context is refused (unknown is non-local)")
    kind = classify(chosen, profile)
    if kind == "unknown":
        return _no(f"context {chosen} is in no profile list (unknown is non-local)")
    if kind == "local":
        redirect = _redirect(argv)
        if redirect:
            return _no(
                f"{tool} flag {redirect} can redirect the call away from {chosen}"
            )
        return _yes(f"{tool} against the local context {chosen}")
    return _read_only(tool, words, chosen, kind)


def _tilt(argv: list[str], context: str | None, profile: Any) -> Decision:
    chosen, error = _resolve(argv, context)
    if error:
        return _no(error)
    if chosen is None:
        return _no("tilt needs a context and runs only against a local one")
    if classify(chosen, profile) != "local":
        return _no(f"tilt names the non-local context {chosen}")
    return _yes(f"tilt against the local context {chosen}")


def _k3d(argv: list[str], context: str | None, profile: Any) -> Decision:
    chosen, error = _resolve(argv, context)
    if error:
        return _no(error)
    if chosen is not None and classify(chosen, profile) != "local":
        return _no(f"k3d names the non-local context {chosen}")
    for token in argv[1:]:
        if _shared_hit(token, profile):
            return _no(f"k3d names the non-local context {token}")
    positionals = [token for token in argv[1:] if not token.startswith("-")]
    if len(positionals) > 2 and classify(f"k3d-{positionals[2]}", profile) != "local":
        return _no(f"k3d cluster {positionals[2]} is not a local context")
    return _yes("k3d against local clusters")


def _shared_hit(token: str, profile: Any) -> bool:
    """True when the token, or its ``k3d-`` form, is a main or rehearsal context."""
    return (
        classify(token, profile) in SHARED
        or classify(f"k3d-{token}", profile) in SHARED
    )


def _make(argv: list[str], _context: str | None, _profile: Any) -> Decision:
    targets = argv[1:]
    if not targets:
        return _no("make needs at least one target")
    for token in targets:
        if not BARE_TARGET.match(token):
            return _no(f"make argument {token!r} is not a bare target name")
    return _yes("make with bare target names")


def _cosign(argv: list[str], _context: str | None, _profile: Any) -> Decision:
    if argv[1:2] and argv[1] in COSIGN_READ:
        return _yes(f"cosign {argv[1]}")
    return _no("only the verifying cosign verbs are allowed")


def _offline(argv: list[str], _context: str | None, _profile: Any) -> Decision:
    if argv[0] == "conftest" and argv[1:2] == ["push"]:
        return _no("conftest push writes to a registry")
    return _yes(f"{argv[0]} works offline")


def _short_flag(args: list[str], letter: str) -> bool:
    return any(SHORT_FLAGS.match(token) and letter in token for token in args)


def _force_flag(args: list[str]) -> bool:
    return any(token.startswith(("--force", "+")) for token in args) or _short_flag(
        args, "f"
    )


def _protected_ref(spec: str) -> bool:
    target = spec.rpartition(":")[2]
    for prefix in ("refs/heads/", "refs/tags/"):
        target = target.removeprefix(prefix)
    return (
        not target
        or target in DEFAULT_BRANCHES
        or target == "deploy/prod"
        or target.startswith("prod/")
    )


def _git_push(args: list[str]) -> Decision:
    if _force_flag(args):
        return _no("git push with a force flag or a forced refspec is refused")
    for token in args:
        if token.startswith("-") and token not in PUSH_FLAGS:
            return _no(f"git push flag {token} is not allowed")
    positionals = [token for token in args if not token.startswith("-")]
    if len(positionals) < 2:
        return _no("git push needs an explicit remote and refspec")
    for spec in positionals[1:]:
        if _protected_ref(spec):
            return _no(
                f"git push to {spec} targets a default branch, deploy/prod or a"
                " prod/* tag"
            )
    return _yes("git push to a feature branch")


def _git(argv: list[str], _context: str | None, _profile: Any) -> Decision:
    if len(argv) < 2 or argv[1].startswith("-"):
        return _no("git global options are not allowed")
    sub, args = argv[1], argv[2:]
    if any(token.startswith("--no-verify") for token in argv):
        return _no("git hook bypass (--no-verify) is refused")
    if sub not in GIT_SUBCOMMANDS:
        return _no(f"git {sub} is not on the allowlist")
    if sub == "commit" and _short_flag(args, "n"):
        return _no("git commit -n bypasses the hooks and is refused")
    if sub == "push":
        return _git_push(args)
    return _yes(f"git {sub}")


def _api_flag(args: list[str], index: int) -> tuple[str, str, int] | None:
    """Return ``(name, value, next index)`` for a ``gh api`` flag, or ``None``."""
    token = args[index]
    if re.match(r"-X.", token):
        return "-X", token[2:], index + 1
    name, eq, value = token.partition("=")
    if name in API_BOOL and not eq:
        return name, "", index + 1
    if name not in API_VALUE:
        return None
    if eq:
        return name, value, index + 1
    if index + 1 >= len(args):
        return None
    return name, args[index + 1], index + 2


def _api_request(args: list[str]) -> tuple[str, str] | str:
    """Return ``(method, endpoint)`` of a ``gh api`` call, or an error text."""
    method, endpoint, body, index = "", None, False, 0
    while index < len(args):
        if not args[index].startswith("-"):
            if endpoint is not None:
                return "gh api takes exactly one endpoint"
            endpoint, index = args[index], index + 1
            continue
        flag = _api_flag(args, index)
        if flag is None:
            return f"gh api flag {args[index]} is not allowed"
        name, value, index = flag
        if name in API_METHOD:
            method = value.upper()
        body = body or name in API_BODY
    if endpoint is None:
        return "gh api needs an endpoint"
    return (method or ("POST" if body else "GET")), endpoint


def _gh_api(args: list[str]) -> Decision:
    request = _api_request(args)
    if isinstance(request, str):
        return _no(request)
    method, endpoint = request
    path = endpoint.split("?", 1)[0].lstrip("/")
    if ".." in path.split("/") or "%" in path:
        return _no(f"gh api path {path} is not canonical")
    if path == "graphql":
        return _no("gh api graphql cannot be inspected and is refused")
    if method in ("GET", "HEAD"):
        return _yes(f"gh api {method} read")
    return _api_write(method, path)


def _api_write(method: str, path: str) -> Decision:
    for pattern, label in API_DENIED:
        if pattern.search(path):
            return _no(f"gh api {method} {path} is {label}")
    if any(method == verb and rule.fullmatch(path) for verb, rule in API_WRITES):
        return _yes(f"gh api {method} {path} is a path the plugin writes")
    return _no(f"gh api {method} {path} is a write outside the plugin's paths")


def _gh(argv: list[str], _context: str | None, _profile: Any) -> Decision:
    index = _verb_index(argv)
    if index is None:
        return _no("gh has no verb, or an unknown flag precedes the verb")
    words = tuple(argv[index:])
    if words[0] == "api":
        return _gh_api(argv[index + 1 :])
    denied = _prefix(words, GH_DENIED)
    if denied:
        return _no(
            f"gh {' '.join(denied)} is refused: agents never merge, dispatch or review"
        )
    if _prefix(words, GH_ALLOWED):
        return _yes(f"gh {' '.join(words[:2])}")
    return _no(f"gh {' '.join(words[:2])} is not on the allowlist")


_HANDLERS = {
    "helm": _cluster,
    "kubectl": _cluster,
    "argocd": _cluster,
    "tilt": _tilt,
    "k3d": _k3d,
    "make": _make,
    "cosign": _cosign,
    "git": _git,
    "gh": _gh,
}


def decide(
    argv: list[str], context: str | None = None, profile: Any = None
) -> Decision:
    """Decide whether the argument vector may run against ``context``."""
    if not argv or not all(isinstance(token, str) for token in argv):
        return _no("the argument vector must be a non-empty list of strings")
    tool = argv[0]
    if tool == "pulumi":
        return _no(
            "pulumi is refused: the agent holds no Pulumi Cloud or provider"
            " credential (org ADR-49)"
        )
    if tool not in TOOLS:
        return _no(f"{tool} is not on the tool allowlist")
    return _HANDLERS.get(tool, _offline)(argv, context, profile)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="allowlist.py check")
    parser.add_argument("--context", help="context the vector runs against")
    parser.add_argument(
        "--profile", help="profile file (default .claude/devops-sdlc.yml)"
    )
    parser.add_argument("--repo", default=".", help="repository root")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] != ["check"] or "--" not in args:
        print("usage: allowlist.py check [options] -- ARGV...", file=sys.stderr)
        return 2
    split = args.index("--")
    options = _parser().parse_args(args[1:split])
    try:
        profile = validate_profile.load_profile(options.profile, options.repo)
    except validate_profile.ProfileError as error:
        for key, reason in error.findings:
            print(f"VIOLATION: {key}: {reason}")
        return 1
    decision = decide(args[split + 1 :], options.context, profile)
    print(json.dumps({"allowed": decision.allowed, "reason": decision.reason}))
    if decision.allowed:
        return 0
    print(f"refused: {decision.reason}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
