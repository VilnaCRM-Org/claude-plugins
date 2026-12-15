#!/usr/bin/env python3
"""Tool allowlist and write-path guard (FR-11, FR-21, FR-26, NFR-8, NFR-18).

``decide(argv, context, profile)`` is a pure function that answers one
question: may this argument vector run? It returns ``Decision(allowed,
reason)`` and never starts a process, reads file content or touches the
network. It only looks at whether a read-set path is a symlink or a special file.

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
  Every ``gh`` write (``pr``/``issue`` create, comment, edit, ready and a
  ``gh api`` write) must name exactly ``profile.project.repo``.
  A default branch is recognised by name (``main``, ``master``, ``trunk``,
  ``develop``) because the function holds no repository state.
* ``gh api graphql`` permits exactly two forms: the review-thread read, bound to
  ``profile.project.repo``, and the resolve of one well-formed thread id. A node
  id names no repository, so the resolve is not bound to one: the command
  resolves only thread ids that came from its own read. Every other graphql
  call, the unresolve mutation and any absolute-URL endpoint included, is refused.

* Check-only forms (Story 8.10, ADR-53): ``cloud-init schema --config-file``,
  ``nft -c -f``, ``shellcheck``, ``kubeconform``, ``yq`` reads of a readable
  file, and ``python3`` running only ``component_catalog.py``,
  ``best_practice.py``, ``companion_check.py`` or ``drill_evidence.py``
  (``fetch`` only with ``--allow-network``, ``check``). Every other form of
  these tools is refused.
* ``kubeseal`` is refused outright, and ``argocd`` appset, cluster, repository
  and account writes join the denied matrix. No form dispatches a drill
  workflow: ``gh workflow run`` and a ``gh api`` call to a dispatches path
  stay refused.
* ``read_path`` is the non-local read set: ``contract/*.yml`` (relative, or in the
  plugin's own contract directory) and the catalog
  scripts are readable; a credential file, a kubeconfig and anything under
  ``~/.kube``, ``~/.pulumi`` or ``~/.aws`` never is.

* MCP calls (Story 8.34, ADR-60): ``classify_mcp`` maps the tool name of a declared
  server instance to the class ``mcp-read`` or ``mcp-write-local`` through
  ``contract/mcp-servers.yml``; ``decide_mcp`` denies a name that the contract does
  not list and checks the target before anything else, so the write-path rule
  (isolated kubeconfig, no manifest of a denied kind) applies to a write call only
  after the target check. A name outside the contract family gets no decision.
  Both are the allowlist vocabulary over ``mcp_guard.decide``, the one decision of the
  contract: the hook entry (``devops_k8s.py mcp-check``) runs ``mcp_guard.run_hook``,
  which calls the same ``decide``, so the two never differ (a test pins the parity).
  An unset credential variable is handled by ``mcp_guard.py availability``: the host
  marks an instance ``credential: bound`` in the runtime report, and any other
  instance is unavailable (degrade D21) with a note; no file is read as a fallback.

``allowlist.py check [--context C] [--profile FILE] [--repo DIR] -- ARGV...``
prints ``{"allowed": bool, "reason": str}``. ``allowlist.py read PATH`` decides
the read set the same way. Exit codes: 0 allowed, 1 invalid profile, 2 refused
or usage error.
"""

from __future__ import annotations

import argparse
import contextvars
import fnmatch
import json
import os
import re
import stat
import sys
from pathlib import Path
from typing import Any, NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

import mcp_guard  # noqa: E402
import validate_profile  # noqa: E402

__all__ = [
    "DENIED_VERBS",
    "DENIED_TOOLS",
    "READ_VERBS",
    "TOOLS",
    "Decision",
    "classify",
    "classify_mcp",
    "decide",
    "decide_mcp",
    "main",
    "read_path",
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
    "cloud-init",
    "nft",
    "shellcheck",
    "yq",
    "python3",
)

DENIED_TOOLS = {
    "kubeseal": (
        "kubeseal is refused: sealing a secret for a shared cluster is applied by"
        " CI, never by the agent (FR-44)"
    ),
}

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
    + (("app", "actions", "run"), ("proj",))
    + tuple(
        (group, verb)
        for group, verbs in {
            "appset": "create delete",
            "cluster": "add rm set rotate-auth",
            "repo": "add rm",
            "account": "update-password generate-token delete-token bcrypt",
        }.items()
        for verb in verbs.split()
    ),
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
    "status diff log show rev-parse cat-file branch switch checkout add commit restore "
    "fetch pull ls-files blame describe merge-base push remote config".split()
    + ["symbolic-ref"]
)
GIT_DIRECTORY_SUBCOMMANDS = frozenset("diff log show status rev-parse cat-file".split())
PLATFORM_CHECKOUT = "target/do-sdlc/platform"
DEFAULT_BRANCHES = frozenset(("main", "master", "trunk", "develop", "HEAD"))
PUSH_FLAGS = frozenset(
    ("-u", "--set-upstream", "-q", "--quiet", "-v", "--verbose", "-n", "--dry-run")
    + ("--atomic", "--progress")
)
FETCH_FLAGS = frozenset(
    ("-q", "--quiet", "-v", "--verbose", "-p", "--prune", "-t", "--tags")
    + ("--no-tags", "--dry-run", "--progress", "--ff-only")
)
EXEC_FLAG_NAMES = ("--upload-pack", "--receive-pack", "--exec")
FILE_FLAG_NAMES = (
    "--contents",
    "--file",
    "--template",
    "--pathspec-from-file",
    "--ignore-revs-file",
    "--orderfile",
)
BLAME_REV_FLAG = "--ignore-rev"
PLUGIN_REMOTE = "origin"
CONFIG_KEY = re.compile(r"remote\.[A-Za-z0-9][A-Za-z0-9_-]*\.(url|pushurl)")
SYMREF_NAME = re.compile(r"(HEAD|refs/[A-Za-z0-9_][A-Za-z0-9._/-]*)")
SYMREF_FLAGS = frozenset(("--short", "-q", "--quiet"))
COMMIT_VALUE_LETTERS = "mCcSu"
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
GH_WRITES = (
    ("pr", "create"),
    ("pr", "ready"),
    ("pr", "edit"),
    ("pr", "comment"),
    ("issue", "create"),
    ("issue", "comment"),
)
API_VALUE = frozenset(
    ("-X", "--method", "-f", "-F", "--field", "--raw-field", "-H", "--header")
    + ("--input", "-q", "--jq", "-t", "--template", "--cache")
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
        "--insecure-skip-tls-verify",
        "--certificate-authority",
        "--client-certificate",
        "--client-key",
        "--tls-server-name",
        "--username",
        "--password",
        "--as",
        "--as-group",
        "--as-uid",
        "--kube-as-user",
        "--kube-as-group",
    )
)
CATALOG_SCRIPTS = frozenset(
    (
        "component_catalog.py",
        "best_practice.py",
        "companion_check.py",
        "drill_evidence.py",
    )
)
PYTHON_FLAGS = frozenset(("-I", "-B", "-E", "-s", "-S", "-u"))
CREDENTIAL_DIRS = frozenset((".kube", ".pulumi", ".aws", ".ssh", ".gnupg", ".docker"))
CREDENTIAL_DIR_PAIRS = ((".config", "gh"),)
CREDENTIAL_NAMES = frozenset((".netrc", ".npmrc", ".pypirc", ".git-credentials"))
CREDENTIAL_WORDS = ("credential", "secret", "token", "kubeconfig")
CREDENTIAL_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".tfstate", ".tfstate.backup")
YQ_WRITE_FLAGS = frozenset(("-i", "--inplace", "-s", "--split-exp"))
YQ_VALUE_FLAGS = frozenset(
    ("-o", "-p", "-I", "--output-format", "--input-format", "--indent")
)
YQ_PLAIN_FLAGS = frozenset(
    (
        "-P",
        "--prettyPrint",
        "-r",
        "--unwrapScalar",
        "-N",
        "--no-doc",
        "-C",
        "-M",
        "--colors",
        "--no-colors",
        "-e",
        "--exit-status",
        "--security-disable-file-ops",
        "--security-disable-env-ops",
    )
)
YQ_COMMANDS = frozenset(("e", "eval", "ea", "eval-all"))
YQ_FILE_OPERATORS = re.compile(
    r"(?<![.\w])(load\w*|strload|env\w*|strenv|eval\w*)\b|\$ENV\b"
)
BARE_TARGET = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")
SHORT_FLAGS = re.compile(r"-[A-Za-z]+\Z")
SHORT_CLUSTER = re.compile(r"-[^-]\S*\Z")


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


HELM_SAFE_GETS = frozenset(("notes", "metadata"))
HELM_VALUE_FLAGS = frozenset(
    ("-n", "--namespace", "--kube-context", "--kubeconfig", "--revision", "-o")
    + ("--output", "--kube-as-user", "--kube-as-group", "--kube-apiserver")
    + ("--kube-token", "--kube-ca-file", "--kube-tls-server-name", "--burst-limit")
    + ("--qps", "--registry-config", "--repository-config", "--repository-cache")
    + ("--content-cache", "--color", "--colour")
)
HELM_BOOL_FLAGS = frozenset(("--debug", "--help", "-h"))
KUBECTL_QUIET = frozenset(("explain", "version", "api-resources", "auth", "events"))
KUBECTL_FILE_VERBS = frozenset(("get", "describe"))
# Short letters of kubectl that take a value: the rest of the token is that value.
KUBECTL_SHORT_VALUES = frozenset("onlLsc")


def _helm_subverb(args: tuple[str, ...]) -> str | None:
    """The first word after ``get`` that is not a known flag or its value.

    Only a flag the table knows may precede the sub-verb: an unknown flag could
    take the next word as its value and hide the real sub-verb, so the scan stops
    there and answers ``--unknown-flag``, which no allowlist entry equals.
    """
    skip = False
    for token in args:
        name = token.partition("=")[0]
        if skip:
            skip = False
        elif not token.startswith("-"):
            return token
        elif name in HELM_VALUE_FLAGS:
            skip = name == token
        elif not (name in HELM_BOOL_FLAGS or _glued_helm_value(token)):
            return "--unknown-flag"
    return None


def _glued_helm_value(token: str) -> bool:
    """True for a short value flag with its value glued on (``-nns``, ``-oyaml``)."""
    return token[:2] in HELM_VALUE_FLAGS and not token.startswith("--")


def _helm_outputs(args: tuple[str, ...]) -> list[str]:
    """Every value given to ``-o``/``--output``, in any form; ``""`` for a bare flag."""
    found: list[str] = []
    taken = False
    for token, following in zip(args, [*args[1:], ""]):
        if taken:
            taken = False
        elif token in ("-o", "--output"):
            found.append(following)
            taken = True
        elif token.startswith("--output="):
            found.append(token.partition("=")[2])
        elif token.startswith("-o") and not token.startswith("--"):
            found.append(token[2:].lstrip("="))
    return found


def _helm_secret_read(words: tuple[str, ...]) -> str | None:
    if words[0] == "get":
        sub = _helm_subverb(words[1:])
        if sub is not None and sub not in HELM_SAFE_GETS:
            return f"helm get {sub} can print secret values"
    if words[0] == "status":
        if any(value != "table" for value in _helm_outputs(words[1:])):
            return "helm status with an output format dumps values and the manifest"
    return None


def _kubectl_file_flag(token: str) -> bool:
    """True for ``-f``/``-k``/``--filename``/``--kustomize`` in any form."""
    if token.startswith("--"):
        return token.partition("=")[0] in ("--filename", "--kustomize", "--raw")
    for letter in token[1:] if token.startswith("-") else "":
        if letter in "fk":
            return True
        if letter in KUBECTL_SHORT_VALUES:
            return False
    return False


def _secrets_word(token: str) -> bool:
    """True for a resource word that names the kind Secret."""
    kinds = (item.partition("/")[0].partition(".")[0] for item in token.split(","))
    return any(kind.lower() in ("secret", "secrets") for kind in kinds)


def _kubectl_secret_read(words: tuple[str, ...]) -> str | None:
    if words[0] in KUBECTL_QUIET:
        return None
    if words[0] in KUBECTL_FILE_VERBS and any(
        _kubectl_file_flag(token) for token in words[1:]
    ):
        return f"kubectl {words[0]} with a file, kustomization or --raw path"
    if any(_secrets_word(token) for token in words[1:]):
        return f"kubectl {words[0]} of a Secret resource"
    return None


def _secret_read(tool: str, words: tuple[str, ...]) -> str | None:
    """Name the secret read in a read verb, as the MCP guard denies the kind Secret.

    A resource word is a kind, a ``kind/name`` pair or a comma list of either; a
    ``.version.group`` suffix is dropped. A file, a kustomization or a raw API
    path can name a Secret without saying so, and ``helm get`` and ``helm status``
    can print one, so those are refused on a shared context.
    """
    if tool == "helm":
        return _helm_secret_read(words)
    return _kubectl_secret_read(words) if tool == "kubectl" else None


def _read_only(tool: str, words: tuple[str, ...], context: str, kind: str) -> Decision:
    place = f"{kind} context {context}"
    if _prefix(words, READ_VERBS[tool]):
        secret = _secret_read(tool, words)
        if secret:
            return _no(f"{secret} is refused on the {place}")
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
        if re.match(r"-[^-]", token) and token[:2] in REDIRECT_FLAGS:
            return token[:2]
    return None


HELM_OFFLINE_DENIED = frozenset(
    (
        "--validate",
        "--dry-run",
        "--post-renderer",
        "--post-renderer-args",
        "--post-renderer-executable-timeout",
        "--output-dir",
        "--lookup",
        "--repo",
        "--username",
        "--password",
        "--plain-http",
        "--repository-config",
        "--repository-cache",
        "--registry-config",
        "--insecure-skip-tls-verify",
        "--pass-credentials",
        "--ca-file",
        "--cert-file",
        "--key-file",
    )
)
HELM_REMOTE_CHART = re.compile(r"(?:oci|https?)://", re.IGNORECASE)
HELM_DEPENDENCY_READ = (("list",), ("ls",))


def _helm_dependency(words: tuple[str, ...]) -> Decision | None:
    if words[0] == "dependency" and words[1:2] not in HELM_DEPENDENCY_READ:
        return _no(
            "helm dependency is allowed only as its list sub-verb (update writes)"
        )
    return None


def _helm_flag(argv: list[str]) -> str | None:
    """Name the first flag an offline helm call may not carry, if any."""
    for token in argv[1:]:
        name = token.partition("=")[0]
        if name in HELM_OFFLINE_DENIED or name.startswith("--kube"):
            return name
        if HELM_REMOTE_CHART.match(token):
            return "a remote chart reference"
    return _redirect(argv)


def _helm_offline(argv: list[str], words: tuple[str, ...]) -> Decision:
    """Allow an offline helm verb only in its render, lint or inspect forms.

    A verb that writes (``dependency update``, ``--output-dir``), runs a
    program (``--post-renderer``) or contacts a cluster (``--validate``,
    ``--dry-run``, ``--lookup``, any ``--kube*`` flag) is refused.
    """
    refused = _helm_dependency(words)
    if refused:
        return refused
    flag = _helm_flag(argv)
    if flag:
        return _no(f"offline helm {flag} writes, runs a program or reaches out")
    return _paths_clean(argv[1:], True) or _yes(f"offline helm verb {words[0]}")


def _cluster(argv: list[str], context: str | None, profile: Any) -> Decision:
    tool = argv[0]
    chosen, error = _resolve(argv, context)
    if error:
        return _no(error)
    index = _verb_index(argv)
    if index is None:
        return _no(f"{tool} has no verb, or an unknown flag precedes the verb")
    words = tuple(argv[index:])
    if tool == "helm" and words[0] in HELM_OFFLINE and chosen is None:
        return _helm_offline(argv, words)
    if chosen is None:
        return _no(f"{tool} without a context is refused (unknown is non-local)")
    kind = classify(chosen, profile)
    if kind == "unknown":
        return _no(f"context {chosen} is in no profile list (unknown is non-local)")
    return _in_context(argv, words, chosen, kind)


def _in_context(
    argv: list[str], words: tuple[str, ...], chosen: str, kind: str
) -> Decision:
    """Decide a vector once its context is known and classified."""
    redirect = _redirect(argv)
    if redirect:
        return _no(
            f"{argv[0]} flag {redirect} can redirect the call away from {chosen}"
        )
    if kind == "local":
        return _yes(f"{argv[0]} against the local context {chosen}")
    return _read_only(argv[0], words, chosen, kind)


def _credential_name(name: str) -> bool:
    return (
        name.startswith((".env", "id_"))
        or name in CREDENTIAL_NAMES
        or name.endswith(CREDENTIAL_SUFFIXES)
        or any(word in name for word in CREDENTIAL_WORDS)
        or (name.startswith("pulumi.") and name.endswith((".yaml", ".yml")))
    )


def _credential_dir(parts: list[str]) -> str | None:
    if any(part in CREDENTIAL_DIRS for part in parts):
        return "(.kube, .aws, .ssh, ...)"
    if any(pair in CREDENTIAL_DIR_PAIRS for pair in zip(parts, parts[1:])):
        return "(.config/gh)"
    return None


def _credential_path(path: str) -> str | None:
    """Return the reason a path is never readable, or ``None``."""
    parts = [part for part in path.replace("\\", "/").split("/") if part]
    if not parts:
        return "an empty path is refused"
    if ".." in parts or "%" in path:
        return f"path {path} is not canonical"
    directory = _credential_dir(parts)
    if directory:
        return f"path {path} is under a credential directory {directory}"
    if _credential_name(parts[-1].lower()):
        return f"path {path} is a credential file or a kubeconfig"
    return None


RUN_ROOT: contextvars.ContextVar[Path | None] = contextvars.ContextVar(
    "run_root", default=None
)
DEVICE_ROOTS = ("/proc", "/dev", "/sys")


def _special_file(real: str, directory_ok: bool) -> bool:
    """True for an existing path that is not a regular file (or a folder if allowed)."""
    try:
        mode = os.stat(real).st_mode
    except OSError:
        return False
    return not (stat.S_ISREG(mode) or (directory_ok and stat.S_ISDIR(mode)))


def _confined(path: str, directory_ok: bool = False) -> str | None:
    """Refuse a path that is a device or resolves outside the run root.

    An existing path must be a regular file, or a folder where ``directory_ok``
    (a chart path); a pipe, socket or device inside the root is refused. A path
    that does not exist yet passes.

    The path is read below the directory the command runs in (``decide``'s
    ``root``, else the working directory) with every symlink followed, so a link
    inside the repository that points elsewhere is judged by its target.
    """
    base = os.path.realpath(RUN_ROOT.get() or os.getcwd())
    real = os.path.realpath(os.path.join(base, path))
    if real in DEVICE_ROOTS or real.startswith(tuple(f"{r}/" for r in DEVICE_ROOTS)):
        return f"path {path} is a device or process file"
    if real != base and not real.startswith(base + os.sep):
        return f"path {path} resolves outside the repository"
    if _special_file(real, directory_ok):
        return f"path {path} is not a regular file"
    return _credential_path(real)


def _body_path(path: str) -> str | None:
    """Refuse a body path that is a credential, a device or outside the repository.

    ``-`` is standard input.
    """
    if path == "-":
        return None
    return _credential_path(path) or _confined(path)


PLUGIN_SCRIPTS_DIR = Path(__file__).resolve().parent
PLUGIN_CONTRACT_DIR = PLUGIN_SCRIPTS_DIR.parent / "contract"


def _in_plugin_contract(path: str) -> bool:
    """Whether an absolute path names a file directly in the plugin's contract."""
    return Path(path).parent == PLUGIN_CONTRACT_DIR


def _prefixes(target: Path) -> list[Path]:
    return [Path(*target.parts[: size + 1]) for size in range(len(target.parts))]


def _unsafe_target(path: str) -> str | None:
    """Return why an existing path is not a plain file, or ``None``.

    A relative path is checked component by component, because a linked
    directory redirects the read as well as a linked file does. An absolute
    path was already pinned to the plugin directory, so only the file counts.
    """
    target = Path(path)
    steps = [target] if target.is_absolute() else _prefixes(target)
    for step in steps:
        if step.is_symlink():
            return f"{path} passes through the symlink {step}"
    if target.exists() and not target.is_file():
        return f"{path} is not a regular file"
    return None


def _plain_file(path: str, label: str) -> Decision:
    unsafe = _unsafe_target(path)
    return _no(unsafe) if unsafe else _yes(f"{path} is {label}")


def _contract_file(path: str) -> Decision:
    if path.startswith("/") and not _in_plugin_contract(path):
        return _no(f"{path} is an absolute path outside the plugin contract directory")
    return _plain_file(path, "a contract file")


PLUGIN_ROOT_SCRIPTS = "${CLAUDE_PLUGIN_ROOT}/scripts/"


def _catalog_script(path: str) -> Decision:
    """Allow a catalog script only inside the plugin's own scripts directory.

    The literal ``${CLAUDE_PLUGIN_ROOT}/scripts/`` form is kept: callers build
    argv without a shell, so it is never expanded and names no real location.
    Any other relative path would resolve against the caller's directory and is
    refused.
    """
    if path.startswith(PLUGIN_ROOT_SCRIPTS) and path.count("/") == 2:
        return _yes(f"{path} is a catalog script")
    if not path.startswith("/") or Path(path).parent != PLUGIN_SCRIPTS_DIR:
        return _no(
            f"{path} is not an absolute path directly in the plugin scripts directory"
        )
    return _plain_file(path, "a catalog script")


def _tail(path: str) -> tuple[str, str]:
    """The last directory name and the file name of a path, or two blanks."""
    parts = [part for part in path.split("/") if part]
    return (parts[-2], parts[-1]) if len(parts) >= 2 else ("", "")


def read_path(path: str) -> Decision:
    """Decide the non-local read set: contract files and the catalog scripts."""
    reason = _credential_path(path)
    if reason:
        return _no(reason)
    folder, name = _tail(path)
    if folder == "contract" and name.endswith(".yml"):
        return _contract_file(path)
    if folder == "scripts" and name in CATALOG_SCRIPTS:
        return _catalog_script(path)
    return _no(
        f"{path} is not in the read set (contract/*.yml and the catalog scripts)"
    )


def _flag_value(token: str) -> str | None:
    """Return the path-like value glued to a flag token, or ``None``."""
    if "=" in token:
        return token.partition("=")[2]
    if not token.startswith("--") and "/" in token:
        return token[token.index("/") :]
    return None


KEY_PATH_FLAGS = frozenset(("--set-file",))


def _pair_paths(value: str) -> list[str]:
    """The path of each ``key=path`` pair of a comma-separated flag value."""
    return [pair.partition("=")[2] for pair in value.split(",") if "=" in pair]


def _candidate_paths(args: list[str]) -> list[tuple[str, bool]]:
    """Every path-like word of an argument list with whether it is a key=path value."""
    found: list[tuple[str, bool]] = []
    for before, token in zip(["", *args], args):
        keyed = token.partition("=")[0] in KEY_PATH_FLAGS or before in KEY_PATH_FLAGS
        path = _flag_value(token) if token.startswith("-") else token
        if not path:
            continue
        found.append((path, keyed))
        if keyed:
            found.extend((pair, False) for pair in _pair_paths(path))
    return found


def _arg_refusal(path: str, keyed: bool, repo_only: bool) -> str | None:
    if keyed and ("{" in path or "}" in path):
        return f"a --set-file value with a list {path} is refused"
    reason = _credential_path(path)
    if reason or not repo_only:
        return reason
    if path.startswith(("/", "~")):
        return f"path {path} is outside the repository; use a relative path"
    return _confined(path, True)


def _paths_clean(args: list[str], repo_only: bool = False) -> Decision | None:
    for path, keyed in _candidate_paths(args):
        reason = _arg_refusal(path, keyed, repo_only)
        if reason:
            return _no(reason)
    return None


def _cloud_init(argv: list[str], _context: str | None, _profile: Any) -> Decision:
    if argv[1:2] != ["schema"]:
        return _no("only cloud-init schema is allowed; every other verb is refused")
    args = argv[2:]
    if any(token.partition("=")[0] == "--system" for token in args):
        return _no("cloud-init schema --system reads the live host and is refused")
    if not any(token.partition("=")[0] == "--config-file" for token in args):
        return _no("cloud-init schema needs --config-file")
    return _paths_clean(args, True) or _yes("cloud-init schema --config-file")


NFT_LONG_FLAGS = {"--check": "c", "--file": "f"}
NFT_VALUE_LETTERS = frozenset("fID")
NFT_SAFE_LETTERS = frozenset("cfID")


def _nft_short(token: str, following: list[str]) -> tuple[set[str], list[str], int]:
    """Scan a short-flag cluster; stop at the first letter that takes a value.

    Return the flag letters seen, the values consumed and how many following
    tokens were consumed.
    """
    letters: set[str] = set()
    cluster = token[1:]
    for index, letter in enumerate(cluster):
        letters.add(letter)
        if letter in NFT_VALUE_LETTERS:
            glued = cluster[index + 1 :]
            if glued:
                return letters, [glued], 0
            return letters, following[:1], 1
    return letters, [], 0


def _nft_long(token: str, following: list[str]) -> tuple[str, list[str], int] | str:
    """Scan one long flag; return (letter, values, consumed) or a refusal."""
    name, equals, value = token.partition("=")
    letter = NFT_LONG_FLAGS.get(name)
    if letter is None or (equals and letter != "f"):
        return f"nft flag {token} is not allowed"
    if letter != "f":
        return letter, [], 0
    return letter, ([value] if equals else following[:1]), 0 if equals else 1


def _nft_scan(args: list[str]) -> tuple[set[str], list[str], str | None]:
    """Return the nft flags, the values of -f/--file and a refusal, if any."""
    flags: set[str] = set()
    files: list[str] = []
    skip = 0
    for position, token in enumerate(args):
        if skip:
            skip -= 1
            continue
        following = args[position + 1 :]
        if token.startswith("--"):
            scanned = _nft_long(token, following)
            if isinstance(scanned, str):
                return flags, files, scanned
            letter, values, skip = scanned
            letters = {letter}
        elif token.startswith("-") and len(token) > 1:
            letters, values, skip = _nft_short(token, following)
        else:
            return flags, files, f"nft operand {token} is not allowed"
        flags |= letters
        if "f" in letters:
            files.extend(values)
    return flags, files, None


def _nft(argv: list[str], _context: str | None, _profile: Any) -> Decision:
    args = argv[1:]
    flags, files, refusal = _nft_scan(args)
    if refusal:
        return _no(refusal)
    if "c" not in flags or flags - NFT_SAFE_LETTERS or len(files) != 1 or not files[0]:
        return _no("nft is allowed only as nft -c -f FILE (check, never apply)")
    return _paths_clean(args, True) or _yes("nft -c -f checks a rule file")


def _shellcheck(argv: list[str], _context: str | None, _profile: Any) -> Decision:
    return _paths_clean(argv[1:], True) or _yes("shellcheck lints a script")


def _yq_operands(args: list[str]) -> tuple[list[str], str | None]:
    """Split yq arguments into positionals; the second item is a refusal."""
    positionals: list[str] = []
    skip = False
    for token in args:
        name = token.partition("=")[0]
        if skip:
            skip = False
        elif name in YQ_WRITE_FLAGS:
            return [], f"yq {token} writes files and is refused"
        elif name in YQ_VALUE_FLAGS:
            skip = "=" not in token
        elif token.startswith("-"):
            if name not in YQ_PLAIN_FLAGS:
                return [], f"yq flag {token} is not in the safe flag set"
        else:
            positionals.append(token)
    return positionals, None


def _yq(argv: list[str], _context: str | None, _profile: Any) -> Decision:
    positionals, refusal = _yq_operands(argv[1:])
    if refusal:
        return _no(refusal)
    if positionals[:1] and positionals[0] in YQ_COMMANDS:
        positionals = positionals[1:]
    if len(positionals) != 2:
        return _no("yq takes exactly one expression and one contract file")
    if YQ_FILE_OPERATORS.search(positionals[0]):
        return _no("yq expressions with load or env operators are refused")
    verdict = read_path(positionals[1])
    if not verdict.allowed:
        return _no(f"yq reads only the read set: {verdict.reason}")
    return _yes("yq reads a contract file")


def _script_name(path: str) -> str | None:
    """Return the catalog script name only for this plugin's own script.

    Only an absolute path directly inside the plugin scripts directory counts:
    a relative path would resolve against the deciding process, not against
    the root the command later runs in, and the literal plugin-root variable
    is never expanded because argv runs without a shell.
    """
    candidate = Path(path)
    if not candidate.is_absolute() or ".." in candidate.parts:
        return None
    name = candidate.name
    if name not in CATALOG_SCRIPTS:
        return None
    return name if candidate.resolve() == PLUGIN_SCRIPTS_DIR / name else None


def _drill_evidence(args: list[str]) -> Decision:
    if args[:1] == ["check"]:
        if any(arg.startswith("-") for arg in args[1:]):
            return _no("drill_evidence.py check takes no flags")
        return _yes("drill_evidence.py check reads a record")
    if args[:1] == ["fetch"]:
        if "--allow-network" in args:
            return _yes("drill_evidence.py fetch with --allow-network")
        return _no("drill_evidence.py fetch needs --allow-network")
    return _no("only drill_evidence.py fetch and check are allowed")


def _python(argv: list[str], _context: str | None, _profile: Any) -> Decision:
    index = 1
    while index < len(argv) and argv[index] in PYTHON_FLAGS:
        index += 1
    if index >= len(argv):
        return _no("python3 runs only a catalog script")
    name = _script_name(argv[index])
    if name is None:
        return _no(
            "python3 runs only component_catalog.py, best_practice.py,"
            " companion_check.py or drill_evidence.py from a scripts directory"
        )
    args = argv[index + 1 :]
    if name == "drill_evidence.py":
        verdict = _drill_evidence(args)
        if not verdict.allowed:
            return verdict
    return _paths_clean(args, True) or _yes(f"python3 {name}")


def _tilt(argv: list[str], context: str | None, profile: Any) -> Decision:
    chosen, error = _resolve(argv, context)
    if error:
        return _no(error)
    if chosen is None:
        return _no("tilt needs a context and runs only against a local one")
    if classify(chosen, profile) != "local":
        return _no(f"tilt names the non-local context {chosen}")
    return _yes(f"tilt against the local context {chosen}")


def _k3d_cluster(positionals: list[str], profile: Any) -> str | None:
    """Refuse a named k3d cluster that is not a local context."""
    if len(positionals) > 2 and classify(f"k3d-{positionals[2]}", profile) != "local":
        return f"k3d cluster {positionals[2]} is not a local context"
    return None


def _k3d(argv: list[str], context: str | None, profile: Any) -> Decision:
    chosen, error = _resolve(argv, context)
    if error:
        return _no(error)
    if chosen is not None and classify(chosen, profile) != "local":
        return _no(f"k3d names the non-local context {chosen}")
    for token in argv[1:]:
        if _shared_hit(token, profile):
            return _no(f"k3d names the non-local context {token}")
    refusal = _k3d_cluster([t for t in argv[1:] if not t.startswith("-")], profile)
    return _no(refusal) if refusal else _yes("k3d against local clusters")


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


OFFLINE_VERBS: dict[str, tuple[tuple[str, ...], ...] | None] = {
    "kubeconform": None,
    "policy-tester": None,
    "kube-linter": (("lint",), ("checks", "list"), ("templates", "list"), ("version",)),
    "conftest": (("test",), ("verify",), ("parse",), ("fmt",)),
    "trivy": (("config",), ("image",), ("fs",), ("filesystem",), ("rootfs",)),
    "promtool": (
        ("check", "rules"),
        ("check", "config"),
        ("check", "metrics"),
        ("test", "rules"),
        ("version",),
    ),
}
OFFLINE_DENIED_FLAGS: dict[str, frozenset[str]] = {
    "kubeconform": frozenset(("cache",)),
    "conftest": frozenset(("update", "u")),
    "trivy": frozenset(
        (
            "o",
            "output",
            "cache-dir",
            "cache-backend",
            "redis-ca",
            "redis-cert",
            "redis-key",
            "redis-tls",
        )
    ),
}
OFFLINE_GLUED = {
    "trivy": re.compile(r"-o[^-]"),
    "conftest": re.compile(r"-u[^-]"),
}
NEVER = re.compile(r"(?!)")
OFFLINE_REDIRECT = frozenset(
    (
        "server",
        "token",
        "kubeconfig",
        "cluster",
        "user",
        "kube-apiserver",
        "kube-token",
        "auth-token",
        "context",
        "kube-context",
    )
)


def _offline_flag(tool: str, token: str) -> bool:
    """Whether a flag of an offline tool writes a file or reaches a server."""
    name = token.partition("=")[0].lstrip("-")
    denied = OFFLINE_REDIRECT | OFFLINE_DENIED_FLAGS.get(tool, frozenset())
    return name in denied or bool(OFFLINE_GLUED.get(tool, NEVER).match(token))


def _conftest_fmt(tool: str, args: list[str]) -> Decision | None:
    if tool == "conftest" and args[0] == "fmt" and "--check" not in args:
        return _no("conftest fmt rewrites files unless --check is given")
    return None


def _offline(argv: list[str], _context: str | None, _profile: Any) -> Decision:
    tool, args = argv[0], argv[1:]
    verbs = OFFLINE_VERBS[tool]
    if verbs is not None and not _prefix(tuple(args), verbs):
        return _no(f"{tool} {' '.join(args[:2])} is not a check-only form")
    flagged = [t for t in args if t.startswith("-") and _offline_flag(tool, t)]
    if flagged:
        return _no(f"{tool} flag {flagged[0]} writes a file or reaches a server")
    rewrite = _conftest_fmt(tool, args)
    if rewrite:
        return rewrite
    return _paths_clean(args, True) or _yes(f"{tool} works offline")


def _short_flag(args: list[str], letter: str) -> bool:
    return any(SHORT_FLAGS.match(token) and letter in token for token in args)


def _force_flag(args: list[str]) -> bool:
    return any(token.startswith(("--force", "+")) for token in args) or _short_flag(
        args, "f"
    )


REF_PREFIXES = ("refs/heads/", "refs/tags/", "heads/", "tags/")
REMOTE_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")


def _protected_ref(spec: str) -> bool:
    """Judge the destination of a refspec after git's own short-name expansion."""
    target = spec.rpartition(":")[2]
    stripped = True
    while stripped:
        stripped = False
        for prefix in REF_PREFIXES:
            if target.startswith(prefix):
                target = target.removeprefix(prefix)
                stripped = True
    return (
        not target
        or target == "@"
        or target in DEFAULT_BRANCHES
        or target == "deploy/prod"
        or target.startswith("prod/")
    )


def _push_refusal(args: list[str]) -> str | None:
    if any("::" in token for token in args):
        return "git push takes a remote name or URL, not a transport helper"
    if _force_flag(args):
        return "git push with a force flag or a forced refspec is refused"
    for token in args:
        if token.startswith("-") and token not in PUSH_FLAGS:
            return f"git push flag {token} is not allowed"
    return None


def _git_push(args: list[str]) -> Decision:
    refused = _push_refusal(args)
    if refused:
        return _no(refused)
    positionals = [token for token in args if not token.startswith("-")]
    if len(positionals) < 2:
        return _no("git push needs an explicit remote and refspec")
    if not REMOTE_NAME.fullmatch(positionals[0]):
        return _no(f"git push takes a named remote, not {positionals[0]!r}")
    for spec in positionals[1:]:
        if _protected_ref(spec):
            return _no(
                f"git push to {spec} targets a default branch, deploy/prod or a"
                " prod/* tag"
            )
    return _yes("git push to a feature branch")


# The three diff-marker options only change the leading character of a diff line.
OUTPUT_INDICATOR_FLAGS = frozenset(
    ("--output-indicator-new", "--output-indicator-old", "--output-indicator-context")
)


def _output_flag(token: str) -> bool:
    """True for ``--output`` in any form, including an unambiguous abbreviation."""
    name = token.split("=", 1)[0]
    if name in OUTPUT_INDICATOR_FLAGS:
        return False
    return name.startswith("--output") or (
        len(name) >= 5 and "--output".startswith(name)
    )


def _exec_flag(token: str) -> bool:
    """True for a flag that names a program git would run, abbreviations included."""
    name = token.split("=", 1)[0]
    return any(
        name == full or (len(name) >= 5 and full.startswith(name))
        for full in EXEC_FLAG_NAMES
    )


def _no_index_flag(token: str) -> bool:
    """True for ``--no-index`` or an abbreviation of it (reads outside the repo)."""
    name = token.split("=", 1)[0]
    return len(name) >= 6 and "--no-index".startswith(name)


def _long_prefix(token: str, full: str, least: int = 4) -> bool:
    """True when the option name of ``token`` is ``full`` or an abbreviation of it."""
    name = token.split("=", 1)[0]
    return name.startswith("--") and len(name) >= least and full.startswith(name)


def _no_verify_flag(token: str) -> bool:
    """True for ``--no-verify`` in any form git accepts (abbreviations included)."""
    return _long_prefix(token, "--no-verify", 6) or token.startswith("--no-verify")


def _short_cluster_has(token: str, letters: str, stop: str = "") -> bool:
    """Whether a short-option cluster holds one of ``letters`` before a value letter."""
    if not SHORT_CLUSTER.match(token):
        return False
    for char in token[1:]:
        if char in letters:
            return True
        if char in stop:
            return False
    return False


def _file_flag(sub: str, token: str) -> bool:
    """True for a flag that reads a file; blame's exact ``--ignore-rev`` reads none."""
    if sub == "blame" and token.split("=", 1)[0] == BLAME_REV_FLAG:
        return False
    return any(_long_prefix(token, full) for full in FILE_FLAG_NAMES)


def _file_flag_refusal(sub: str, args: list[str]) -> str | None:
    """Why a flag that reads a file named by its value is refused."""
    for token in args:
        if _file_flag(sub, token):
            return f"git {sub} flag {token} reads a file from a path and is refused"
        if sub == "commit" and _short_cluster_has(token, "Ft", COMMIT_VALUE_LETTERS):
            return "git commit -F/-t reads a file from a path and is refused"
        if sub in ("diff", "log", "show", "blame") and _short_cluster_has(token, "O"):
            return f"git {sub} -O reads an order file and is refused"
        if sub == "blame" and _short_cluster_has(token, "S"):
            return "git blame -S reads a revisions file and is refused"
    return None


def _git_flag_refusal(argv: list[str]) -> str | None:
    if any(_no_verify_flag(token) for token in argv):
        return "git hook bypass (--no-verify) is refused"
    return _file_flag_refusal(argv[1], argv[2:]) or _program_flag_refusal(
        argv[1], argv[2:]
    )


def _program_flag_refusal(sub: str, args: list[str]) -> str | None:
    if any(_output_flag(token) for token in args):
        return "git --output writes a file anywhere and is refused"
    if any(_exec_flag(token) for token in args):
        return "git flags that name a program to run are refused"
    if sub == "diff" and any(_no_index_flag(token) for token in args):
        return "git diff --no-index reads files outside the repository"
    return None


def _git_fetch(sub: str, args: list[str]) -> Decision:
    for token in args:
        if token.startswith("-") and token not in FETCH_FLAGS:
            return _no(f"git {sub} flag {token} is not allowed")
        if "::" in token:
            return _no(f"git {sub} takes a remote name or URL, not a transport helper")
    return _yes(f"git {sub}")


def _git_remote(args: list[str]) -> Decision:
    if args[:1] == ["get-url"] and 2 <= len(args) <= 3:
        flags, name = args[1:-1], args[-1]
        if flags in ([], ["--all"]) and name == PLUGIN_REMOTE:
            return _yes("git remote get-url reads the origin url")
    if len(args) == 3 and args[0] == "set-head" and args[2] in ("-a", "--auto"):
        if args[1] == PLUGIN_REMOTE:
            return _yes("git remote set-head --auto resets the origin head symref")
    return _no(
        "only git remote get-url [--all] origin and set-head origin -a are allowed"
    )


def _git_config(args: list[str]) -> Decision:
    if len(args) == 2 and args[0] == "--get" and CONFIG_KEY.fullmatch(args[1]):
        return _yes("git config --get reads one remote url")
    return _no("only git config --get remote.NAME.url is allowed")


def _git_symbolic_ref(args: list[str]) -> Decision:
    flags = [token for token in args if token.startswith("-")]
    names = [token for token in args if not token.startswith("-")]
    if all(flag in SYMREF_FLAGS for flag in flags) and len(names) == 1:
        if SYMREF_NAME.fullmatch(names[0]) and ".." not in names[0]:
            return _yes("git symbolic-ref reads one symbolic ref")
    return _no("git symbolic-ref is allowed only as a read of one ref")


_GIT_NARROW = {
    "remote": _git_remote,
    "config": _git_config,
    "symbolic-ref": _git_symbolic_ref,
    "push": _git_push,
}


CONVERTER_FLAGS = {
    "diff": (("--ext-diff", 5), ("--textconv", 7)),
    "log": (("--ext-diff", 5), ("--textconv", 7)),
    "show": (("--ext-diff", 5), ("--textconv", 7)),
    "blame": (("--textconv", 7),),
    "cat-file": (("--textconv", 3), ("--filters", 4)),
}


def _converter_refusal(sub: str, args: list[str]) -> str | None:
    """Why a flag that runs a configured diff, textconv or filter program is refused."""
    for token in args:
        for full, least in CONVERTER_FLAGS.get(sub, ()):
            if _long_prefix(token, full, least):
                return f"git {sub} {token} runs a configured program and is refused"
    return None


def _git_sub_refusal(sub: str, args: list[str]) -> str | None:
    refused = _converter_refusal(sub, args)
    if refused:
        return refused
    if sub == "commit" and _short_flag(args, "n"):
        return "git commit -n bypasses the hooks and is refused"
    if sub == "branch" and any(_long_prefix(t, "--edit-description", 3) for t in args):
        return "git branch --edit-description opens an editor and is refused"
    return None


def _git_directory(path: str, root: Path | None = None) -> str | None:
    """Why the directory of ``git -C`` is refused, or ``None``.

    Only the one checkout the plugin makes is allowed, and only while it is a
    plain clone: no component of the path and not ``.git`` may be a symlink,
    and ``.git`` must be a real directory, so a committed look-alike is refused.
    The path is read below ``root``, the directory the command will run in; without
    a root it is read below the current directory.
    """
    if path != PLATFORM_CHECKOUT:
        return f"git -C takes only {PLATFORM_CHECKOUT}"
    base = root or Path()
    target = Path(path)
    for step in (*_prefixes(target), target / ".git"):
        if (base / step).is_symlink():
            return f"git -C {path} passes through the symlink {step}"
    try:
        mode = (base / target / ".git").lstat().st_mode
    except OSError:
        return f"git -C {path} has no .git directory"
    if not stat.S_ISDIR(mode):
        return f"git -C {path}/.git is not a real directory"
    return None


def _git_strip_directory(
    argv: list[str], root: Path | None = None
) -> tuple[list[str], str | None]:
    """Remove a leading ``-C dir`` from a git argv; return the argv and a refusal."""
    if len(argv) < 2 or argv[1] != "-C":
        return argv, None
    if len(argv) < 4 or argv[3] not in GIT_DIRECTORY_SUBCOMMANDS:
        return (
            argv,
            "git -C is allowed only before a read-only subcommand",
        )
    return [argv[0], *argv[3:]], _git_directory(argv[2], root)


def _git(argv: list[str], root: Path | None = None) -> Decision:
    argv, refused = _git_strip_directory(argv, root)
    if refused:
        return _no(refused)
    if len(argv) < 2 or argv[1].startswith("-"):
        return _no("git global options are not allowed")
    sub, args = argv[1], argv[2:]
    refused = _git_flag_refusal(argv)
    if refused:
        return _no(refused)
    if sub not in GIT_SUBCOMMANDS:
        return _no(f"git {sub} is not on the allowlist")
    refused = _git_sub_refusal(sub, args)
    if refused:
        return _no(refused)
    narrow = _GIT_NARROW.get(sub)
    if narrow:
        return narrow(args)
    if sub in ("fetch", "pull"):
        return _git_fetch(sub, args)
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
    if not endpoint:
        return "gh api needs an endpoint"
    return (method or ("POST" if body else "GET")), endpoint


GRAPHQL_READ = (
    "query($owner:String!,$name:String!,$number:Int!,$endCursor:String)"
    "{repository(owner:$owner,name:$name){nameWithOwner pullRequest(number:$number)"
    "{number reviewThreads(first:50,after:$endCursor){pageInfo{hasNextPage endCursor} "
    "nodes{id isResolved isOutdated comments(first:20){pageInfo{hasNextPage} "
    "nodes{databaseId author{login} body path line}}}}}}}"
)
GRAPHQL_RESOLVE = (
    "mutation($threadId:ID!){resolveReviewThread(input:{threadId:$threadId})"
    "{thread{id isResolved}}}"
)
GRAPHQL_THREAD_ID = re.compile(r"[A-Za-z0-9_=-]{1,128}")


def _graphql_fields(args: list[str]) -> dict[str, str] | None:
    """The ``-f``/``-F`` pairs of a graphql call, or ``None`` for any other shape."""
    fields: dict[str, str] = {}
    index = 0
    while index < len(args):
        token = args[index]
        if token in ("graphql", "--paginate"):
            index += 1
            continue
        if token not in ("-f", "-F") or index + 1 >= len(args):
            return None
        key, eq, value = args[index + 1].partition("=")
        if not eq or key in fields:
            return None
        fields[key] = value
        index += 2
    return fields


def _graphql_read(fields: dict[str, str], repo: str) -> Decision | None:
    if set(fields) != {"owner", "name", "number", "query"}:
        return None
    if f"{fields['owner']}/{fields['name']}".lower() != repo.lower():
        return _no("the review-thread read must name the approved repository")
    if not re.fullmatch(r"[0-9]{1,10}", fields["number"]):
        return None
    return _yes("gh api graphql reads the review threads of the approved repo")


def _graphql_resolve(fields: dict[str, str], args: list[str]) -> Decision | None:
    if set(fields) != {"threadId", "query"} or "--paginate" in args:
        return None
    if not GRAPHQL_THREAD_ID.fullmatch(fields["threadId"]):
        return None
    return _yes("gh api graphql resolves one review thread")


def _graphql(args: list[str], repo: str | None) -> Decision:
    """Allow exactly the review-thread read and the resolve mutation of this repo."""
    fields = _graphql_fields(args)
    found = None
    if fields is not None and args.count("graphql") == 1 and repo is not None:
        if fields.get("query") == GRAPHQL_READ:
            found = _graphql_read(fields, repo)
        elif fields.get("query") == GRAPHQL_RESOLVE:
            found = _graphql_resolve(fields, args)
    return found or _no("gh api graphql is refused outside the two review-thread forms")


API_PATH_CHARS = re.compile(r"[A-Za-z0-9._~/{}-]*")


def _path_refusal(endpoint: str, path: str) -> str | None:
    """Why a ``gh api`` endpoint is refused, or ``None`` when its path is plain."""
    if "#" in endpoint:
        return "gh api endpoint holds a raw '#', which would cut the path short"
    if ".." in path.split("/") or "%" in path:
        return f"gh api path {path} is not canonical"
    if "://" in path:
        return "gh api takes a repository path, never an absolute URL"
    if not API_PATH_CHARS.fullmatch(path):
        return "gh api path holds characters outside the plain path set"
    return None


def _gh_api(args: list[str], repo: str | None) -> Decision:
    if "graphql" in args:
        return _graphql(args, repo)
    request = _api_request(args)
    if isinstance(request, str):
        return _no(request)
    method, endpoint = request
    path = re.split(r"[?#]", endpoint, maxsplit=1)[0].lstrip("/")
    refusal = _path_refusal(endpoint, path)
    if refusal:
        return _no(refusal)
    if any(re.sub(r"[^a-z]", "", s.lower()) == "graphql" for s in path.split("/")):
        return _no("gh api graphql cannot be inspected and is refused")
    if method in ("GET", "HEAD"):
        return _yes(f"gh api {method} read")
    return _api_write(method, path, repo)


def _api_denied(method: str, path: str) -> str | None:
    for pattern, label in API_DENIED:
        if pattern.search(path):
            return f"gh api {method} {path} is {label}"
    return None


def _api_write(method: str, path: str, repo: str | None) -> Decision:
    denied = _api_denied(method, path)
    if denied:
        return _no(denied)
    if not any(method == verb and rule.fullmatch(path) for verb, rule in API_WRITES):
        return _no(f"gh api {method} {path} is a write outside the plugin's paths")
    if "/".join(path.split("/")[1:3]).lower() != (repo or "\0").lower():
        return _no(f"gh api {method} {path} writes outside the approved repository")
    return _yes(f"gh api {method} {path} is a path the plugin writes")


def _approved_repo(profile: Any) -> str | None:
    repo = ((profile or {}).get("project") or {}).get("repo")
    return repo if isinstance(repo, str) else None


def _repo_value(token: str, following: str) -> str | None:
    """The repository named by one token of a ``gh`` vector, or ``None``."""
    name, eq, value = token.partition("=")
    if name in ("--repo", "-R"):
        return value if eq else following
    return token[2:] if re.match(r"-R.", token) else None


def _repo_values(argv: list[str]) -> list[str]:
    """Every value given to ``--repo`` or ``-R`` anywhere in the vector."""
    pairs = zip(argv, [*argv[1:], ""])
    found = [_repo_value(token, following) for token, following in pairs]
    return [value for value in found if value is not None]


GH_TARGET = re.compile(
    r"(?:(?:[a-z][a-z0-9+.-]*://)?[^/\s]+\.[^/\s]+/)?"
    r"(?P<repo>[\w.-]+/[\w.-]+)(?:[/#]\S*)?",
    re.IGNORECASE,
)
GH_URL = re.compile(r"(?:[a-z][a-z0-9+.-]*://|github\.com/)\S*|[\w.-]+/[\w.-]+#\d+")


GH_TEXT_FLAGS = frozenset(
    ("-b", "--body", "-t", "--title", "-l", "--label", "--add-label", "--remove-label")
    + ("-a", "--assignee", "--add-assignee", "-m", "--milestone", "-r", "--reviewer")
    + ("--add-reviewer", "-p", "--project", "--add-project", "-B", "--base")
    + ("-H", "--head", "-R", "--repo", "--body-file", "-F")
)


def _foreign_target(argv: list[str], repo: str | None) -> str | None:
    """A URL or ``owner/repo#N`` positional naming a repository other than ``repo``."""
    for before, token in zip(argv, argv[1:]):
        if token.startswith("-") or before in GH_TEXT_FLAGS:
            continue
        if not GH_URL.fullmatch(token):
            continue
        match = GH_TARGET.fullmatch(token)
        found = match.group("repo").lower() if match else ""
        if found != (repo or "\0").lower():
            return token
    return None


BODY_FILE_FLAGS = ("--body-file", "-F")
GH_VALUE_LETTERS = frozenset("RFbtBHlamrpXqL")
# ``-f`` is ``--fill`` except in ``gh api``; ``-i`` is the interval of a watch.
GH_EXTRA_LETTERS = {("api",): "f", ("run", "watch"): "i"}


def _gh_cluster(words: tuple[str, ...]) -> str | None:
    """A short token that is more than one flag, or a value glued to a bool flag.

    A token longer than two characters is allowed only when its first letter takes
    a value for this subcommand (``-Ro/r``, ``-F/x``): the rest is that value. Any
    other token (``-dF/etc/x``, ``-fR``) could hide a second flag and is refused.
    """
    letters = GH_VALUE_LETTERS | set(GH_EXTRA_LETTERS.get(words[:1], ""))
    letters |= set(GH_EXTRA_LETTERS.get(words[:2], ""))
    for token in words[1:]:
        if re.fullmatch(r"-[^-].+", token) and token[1] not in letters:
            return token
    return None


def _gh_body_files(argv: list[str]) -> str | None:
    """Refuse a credential path given as the body file of a ``gh`` write."""
    for token, following in zip(argv, [*argv[1:], ""]):
        name, eq, value = token.partition("=")
        if name in BODY_FILE_FLAGS:
            path = value if eq else following
        elif re.match(r"-F.", token):
            path = token[2:]
        else:
            continue
        reason = _body_path(path)
        if reason:
            return reason
    return None


def _api_files(args: list[str]) -> str | None:
    """Refuse a credential path read by ``-F key=@file`` or ``--input`` of gh api."""
    for token, following in zip(args, [*args[1:], ""]):
        name, eq, value = token.partition("=")
        glued = re.match(r"-F[^=]", token)
        if glued:
            name, eq, value = "-F", "=", token[2:]
        if name not in ("-F", "--field", "--input"):
            continue
        given = value if eq else following
        path = given if name == "--input" else given.partition("=@")[2]
        reason = _body_path(path) if path else None
        if reason:
            return reason
    return None


def _gh_repo_scope(argv: list[str], repo: str | None, writes: bool) -> Decision | None:
    """Refuse a write that does not name exactly the approved repository."""
    given = {value.lower() for value in _repo_values(argv)}
    approved = {(repo or "\0").lower()}
    if writes and given != approved:
        return _no(f"gh writes must name the approved repository, not {sorted(given)}")
    foreign = _foreign_target(argv, repo) if writes else None
    if foreign:
        return _no(f"gh writes must target the approved repository, not {foreign!r}")
    return None


def _gh(argv: list[str], _context: str | None, profile: Any) -> Decision:
    index = _verb_index(argv)
    if index is None:
        return _no("gh has no verb, or an unknown flag precedes the verb")
    words = tuple(argv[index:])
    cluster = _gh_cluster(words)
    if cluster:
        return _no(f"gh short-flag cluster {cluster} is refused; give one flag each")
    repo = _approved_repo(profile)
    if words[0] == "api":
        leaked = _api_files(argv[index + 1 :])
        return _no(leaked) if leaked else _gh_api(argv[index + 1 :], repo)
    denied = _prefix(words, GH_DENIED)
    if denied:
        return _no(
            f"gh {' '.join(denied)} is refused: agents never merge, dispatch or review"
        )
    if not _prefix(words, GH_ALLOWED):
        return _no(f"gh {' '.join(words[:2])} is not on the allowlist")
    leaked = _gh_body_files(argv)
    if leaked:
        return _no(leaked)
    scope = _gh_repo_scope(argv, repo, bool(_prefix(words, GH_WRITES)))
    return scope or _yes(f"gh {' '.join(words[:2])}")


_HANDLERS = {
    "helm": _cluster,
    "kubectl": _cluster,
    "argocd": _cluster,
    "tilt": _tilt,
    "k3d": _k3d,
    "make": _make,
    "cosign": _cosign,
    "gh": _gh,
    "cloud-init": _cloud_init,
    "nft": _nft,
    "shellcheck": _shellcheck,
    "yq": _yq,
    "python3": _python,
}


def decide(
    argv: list[str],
    context: str | None = None,
    profile: Any = None,
    *,
    root: Path | None = None,
) -> Decision:
    """Decide whether the argument vector may run against ``context``.

    ``root`` is the directory the vector will run in; a relative ``git -C`` path is
    checked below it, so the check and the run read the same files.
    """
    if not argv or not all(isinstance(token, str) for token in argv):
        return _no("the argument vector must be a non-empty list of strings")
    tool = argv[0]
    if tool == "pulumi":
        return _no(
            "pulumi is refused: the agent holds no Pulumi Cloud or provider"
            " credential (org ADR-49)"
        )
    if tool in DENIED_TOOLS:
        return _no(DENIED_TOOLS[tool])
    if tool not in TOOLS:
        return _no(f"{tool} is not on the tool allowlist")
    if tool == "git":
        return _git(argv, root)
    marker = RUN_ROOT.set(root)
    try:
        return _HANDLERS.get(tool, _offline)(argv, context, profile)
    finally:
        RUN_ROOT.reset(marker)


MCP_CLASSES = {"read": "mcp-read", "write": "mcp-write-local"}


def classify_mcp(tool_name: str, contract: dict[str, dict[str, Any]]) -> str | None:
    """The class of an MCP tool name, or None when the contract does not list it."""
    if mcp_guard.FAMILY_RE.fullmatch(tool_name) is None:
        return None
    instance, tool = mcp_guard.split_tool_name(tool_name)
    parsed = mcp_guard.parse_instance(instance)
    if parsed is None:
        return None
    entry = contract.get(parsed[0]) or {}
    spec = (entry.get("tools") or {}).get(tool)
    return MCP_CLASSES.get(spec["class"]) if spec else None


def decide_mcp(
    tool_name: str,
    args: Any,
    contract: dict[str, dict[str, Any]],
    declared: set[str],
    contexts: dict[str, list[str]] | None = None,
) -> Decision | None:
    """Decide one MCP call; None when the name is outside the contract family.

    A tool that the contract does not list is denied. The target is checked before
    the write-path rules, which only a write call reaches.
    """
    if mcp_guard.FAMILY_RE.fullmatch(tool_name) is None:
        return None
    instance, tool = mcp_guard.split_tool_name(tool_name)
    verdict = mcp_guard.decide(contract, instance, tool, args, declared, contexts)
    return Decision(verdict.allowed, verdict.reason)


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
    if args[:1] == ["read"] and len(args) == 2:
        verdict = read_path(args[1])
        print(json.dumps({"allowed": verdict.allowed, "reason": verdict.reason}))
        return 0 if verdict.allowed else 2
    if args[:1] != ["check"] or "--" not in args:
        print(
            "usage: allowlist.py check [options] -- ARGV... | allowlist.py read PATH",
            file=sys.stderr,
        )
        return 2
    split = args.index("--")
    options = _parser().parse_args(args[1:split])
    try:
        profile = validate_profile.load_profile(options.profile, options.repo)
    except validate_profile.ProfileError as error:
        for key, reason in error.findings:
            print(f"VIOLATION: {key}: {reason}")
        return 1
    decision = decide(
        args[split + 1 :], options.context, profile, root=Path(options.repo)
    )
    print(json.dumps({"allowed": decision.allowed, "reason": decision.reason}))
    if decision.allowed:
        return 0
    print(f"refused: {decision.reason}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
