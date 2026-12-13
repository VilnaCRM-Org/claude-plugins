#!/usr/bin/env python3
"""Guard of the MCP servers: contract, instances, decisions, log and launch config.

The Argo CD, Kubernetes and Cloudflare MCP servers are allowed only under this guard
(FR-79 to FR-83, ADR-59, ADR-60). The contract ``contract/mcp-servers.yml`` holds one
entry per server: ``id``, ``source``, ``commit`` (40 hex), ``image`` (with a ``sha256``
digest), ``licence``, ``state`` (``active`` or ``deferred``), ``credential_path``
(``proxy`` only), ``reviewed_on``, ``reviewed_by`` (the reviewer, text),
``tools`` (a map of tool name to
``{class: read|write, targets: [...]}``), ``deny_args`` (a list of
``{arg: NAME, deny: [TEXT...]}`` or ``{arg: NAME, allow_only: [TEXT...]}``), the
optional ``readonly_flag`` of the server, the optional ``readonly_env`` (``NAME=value``,
set on every instance but ``-local`` for a server whose read-only mode is an environment
variable; its name must not look like a secret and a profile may not also list it in
``credential_env``), the optional ``endpoint_env`` (the NAME of the variable in which a
server reads the base URL of its target; the profile gives one ``endpoint`` URL per
declared target and ``config`` passes ``-e NAME=url`` on each instance, so the instance
talks to the target it is named after), the optional ``launch_args`` (plain words placed
after the image, such as the transport), the optional ``credential_placeholder_env``
(the NAME of the variable in which a
server reads its token; every instance, shared or ``-local``, gets it as
``-e NAME=held-by-network-proxy``: a non-empty placeholder, because the server refuses
every call without a token, while the network proxy holds the real token of the
target and replaces the placeholder on the wire, so no variable of the agent's shell
carries a credential value and ``verify`` does not read it),
the optional ``config_flag`` with ``readonly_toml`` (one TOML line, such as
``read_only = true``) and ``kubeconfig_file`` (true: the server reads its target from a
generated kubeconfig): for a server with no runtime flags, ``config`` generates one
directory per shared instance, mounts it read-only at ``/etc/mcp`` and passes
``config_flag /etc/mcp/config.toml``; the config also denies the kind ``Secret`` on
the server side (``[[denied_resources]]``) and no ``credential_env`` name is forwarded
to such an instance; the kubeconfig holds the endpoint URL of the
target and the token placeholder; ``-local`` gets none of this. The optional
``default_config_env`` is the NAME of the variable in which the image names a default
config file (the Kubernetes image sets ``MCP_CONFIG_PATH`` to a file with ``port``, so
the server would serve HTTP): ``-local``, which passes no ``--config``, sets it empty so
the server falls back to its built-in defaults and speaks stdio. A deferred entry has
``degrade_notes``.

Each enabled server runs as one instance per target, named ``<id>-<target>``. The host
sends a tool as ``mcp__<instance>__<tool>``, so the target is read from the instance
segment and never from an argument. A write tool exists only on a ``-local`` instance.
An unknown tool, an undeclared instance, a call with no derivable target, an argument
that names another target (the in-cluster ``server`` of an Argo CD Application body is
the instance's own target), a ``kubeconfig`` that is not the isolated k3d one, a read of
the kind ``Secret`` and a Cloudflare method other than GET are all denied.

Commands (the shared options are ``--contract FILE`` and ``--profile FILE``):

* ``validate`` checks the contract and prints one ``VIOLATION`` line per finding.
* ``verify [--runtime F] [--settings F] --host-version V`` checks the pinned digests
  against a runtime report, the tools of each server, undeclared servers that carry
  contract tools, credential variables set in the environment, the PreToolUse entry and
  the host version. ``--no-api-server`` marks Argo CD in core mode: its rehearsal and
  ``main`` instances print ``NOT APPLICABLE (no API server)``. ``--max-age-days N``
  warns on an old ``reviewed_on`` and still exits 0.
* ``availability --runtime F [--no-api-server]`` reads the credential marker of each
  declared instance in the runtime report (``"credential": "bound"`` is written by the
  host runtime when its network proxy holds the token of the instance's target). An
  instance with any other value or no marker, or one that the runtime does not report,
  is unavailable for the session (degrade D21): the command prints the available and
  unavailable instances with a degrade note each, exits 0 (the steps use the CLI path)
  and never reads a credential file as a fallback.
* ``check --instance I --tool T [--args F] [--kubeconfig P]`` prints ``allow`` or
  ``deny: <reason>``.
* ``hook`` reads one PreToolUse payload on standard input. A tool outside the guarded
  family gets no decision (exit 0, no output). An allowed call exits 0 with no output; a
  denied call prints the deny decision, gives the reason on standard error and exits 2.
  Every decided call is logged first, and an unwritable log denies the call.
* ``config`` prints the project ``.mcp.json`` object, the PreToolUse entry, the
  ``permissions.deny`` entries and ``files`` (the config and kubeconfig files that the
  shared instances mount, as relative path to text, for the setup step to write);
  nothing for a profile that declares no ``mcp.servers``.
* ``log`` appends one line to ``target/do-sdlc/mcp-calls.jsonl``: it is the only writer
  of that file. A line holds the hash and the size of the arguments, never a value and
  never a result.
* ``summary`` prints the counts per server and class and the denied calls.

Exit codes: 0 done or allowed, 1 a finding or a denied call, 2 usage or input error.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import re
import shlex
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterator, NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

import miniyaml  # noqa: E402
from redaction import redact  # noqa: E402
from validate_profile import LICENCE_ALLOW, endpoint_url_ok, loopback_host  # noqa: E402

__all__ = [
    "Decision",
    "GuardError",
    "HOOK_MIN_HOST_VERSION",
    "build_config",
    "decide",
    "main",
    "validate_contract",
]

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
CONTRACT_PATH = PLUGIN_ROOT / "contract" / "mcp-servers.yml"
LOG_PATH = "target/do-sdlc/mcp-calls.jsonl"
ISOLATED_KUBECONFIG = "target/do-sdlc/kubeconfig-local.yaml"
HOOK_MIN_HOST_VERSION = (2, 1, 295)
HOOK_TIMEOUT = 30
HOOK_MAX_TIMEOUT = 60
DEFAULT_HASH_LIST = "/etc/devops-sdlc/sha256sums"
GUARDED_FILES = (
    "scripts/devops_k8s.py",
    "scripts/mcp_guard.py",
    "contract/mcp-servers.yml",
)
IDS = ("argocd", "kubernetes", "cloudflare")
TARGETS = ("local", "rehearsal", "main", "cloudflare-account")
ID_TARGETS = {
    "argocd": ("local", "rehearsal", "main"),
    "kubernetes": ("local", "rehearsal", "main"),
    "cloudflare": ("cloudflare-account",),
}
FAMILY = "mcp__(argocd|kubernetes|cloudflare)-.*"
FAMILY_RE = re.compile(FAMILY, re.DOTALL)
ENTRY_KEYS = frozenset(
    {
        "id",
        "source",
        "commit",
        "image",
        "licence",
        "state",
        "credential_path",
        "reviewed_on",
        "reviewed_by",
        "tools",
        "deny_args",
        "readonly_flag",
        "readonly_env",
        "endpoint_env",
        "launch_args",
        "credential_placeholder_env",
        "config_flag",
        "readonly_toml",
        "kubeconfig_file",
        "default_config_env",
        "degrade_notes",
    }
)
OPTIONAL_PINS = frozenset(
    {
        "readonly_flag",
        "readonly_env",
        "endpoint_env",
        "launch_args",
        "credential_placeholder_env",
        "config_flag",
        "readonly_toml",
        "kubeconfig_file",
        "default_config_env",
    }
)
CONFIG_FILE_KEYS = ("readonly_toml", "kubeconfig_file")
ENV_NAME = re.compile(r"[A-Z][A-Z0-9_]*")
SECRET_NAME = re.compile(r"TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|API_?KEY|AUTH", re.I)
STATES = ("active", "deferred")
CLASSES = ("read", "write")
READONLY_TOML = re.compile(r"[a-z][a-z_]*\s=\s(true|false)")
READONLY_ENV = re.compile(r"[A-Z][A-Z0-9_]*=[A-Za-z0-9_.-]+")
LAUNCH_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
HEX40 = re.compile(r"[0-9a-f]{40}")
IMAGE = re.compile(r"[A-Za-z0-9][^\s@]*@sha256:[0-9a-f]{64}")
TOOL_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}")
VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)")
WRITE_WORDS = frozenset(
    {
        "apply",
        "create",
        "delete",
        "edit",
        "exec",
        "install",
        "patch",
        "remove",
        "restart",
        "rollback",
        "run",
        "scale",
        "sync",
        "terminate",
        "uninstall",
        "update",
        "upgrade",
    }
)
CONTEXT_KEYS = frozenset({"context", "cluster", "kube_context", "kubecontext"})
TARGET_KEYS = frozenset({"server", "account", "target"})
# Values of the ``server`` key that name the cluster Argo CD runs in, not another
# target: the ``spec.destination.server`` of an Argo CD Application body. Such a value
# is read as the target of the instance itself; any other ``server`` value is checked.
IN_CLUSTER_SERVER = {
    "argocd": frozenset({"https://kubernetes.default.svc", "in-cluster"})
}
# The argument that holds a whole manifest: the rule reads its ``kind`` fields (a
# substring test would refuse ``secretKeyRef`` and ``imagePullSecrets`` of a
# Deployment).
MANIFEST_ARG = "resource"
FLOOR_RULES = {
    "kubernetes": tuple(
        {"arg": name, "deny": ["Secret"]}
        for name in (
            "kind",
            "resource",
            "resourcetype",
            "resource_type",
            "resource_kind",
            "resourcekind",
            "type",
        )
    ),
    "cloudflare": ({"arg": "method", "allow_only": ["GET"]},),
    # Every Argo CD tool takes ``argocdBaseUrl``, which redirects the call to another
    # Argo CD; the target is the instance, so the argument is refused outright.
    "argocd": ({"arg": "argocdbaseurl", "deny": [""]},),
}
# A call of a tool named like this must carry the argument, or the rule cannot hold.
REQUIRED_ARGS = {"cloudflare": {"method": "request"}}
DENY_COMMANDS = ("env", "printenv", "set", "ps e", "ps eww", "docker inspect")
PERMISSION_DENY = tuple(
    entry
    for command in (*DENY_COMMANDS, "docker exec")
    for entry in (f"Bash({command})", f"Bash({command}:*)")
) + ("Read(/proc/*/environ)",)
HOOK_SCRIPT = "\n".join(
    [
        'py="$1"; root="$2"; list="$3"; shift 3',
        '[ -x "$py" ] || { echo "mcp-guard: interpreter missing" >&2; exit 2; }',
        '[ -r "$list" ] || { echo "mcp-guard: hash list unreadable" >&2; exit 2; }',
        'recs=""',
        'for f in "$@"; do',
        '  rec=$(grep -F -- "  $root/$f" "$list") && [ -n "$rec" ] ||'
        ' { echo "mcp-guard: no hash record for $f" >&2; exit 2; }',
        '  recs="$recs$rec',
        '"',
        "done",
        'printf "%s" "$recs" | sha256sum -c --quiet - >&2 ||'
        ' { echo "mcp-guard: hash check failed" >&2; exit 2; }',
        '"$py" -I "$root/scripts/devops_k8s.py" mcp-check; rc=$?',
        'case "$rc" in 0|2) exit "$rc";; esac',
        'echo "mcp-guard: hook failed with code $rc" >&2; exit 2',
    ]
)


class GuardError(ValueError):
    """An input or option that cannot be used; maps to exit code 2."""


class Decision(NamedTuple):
    """The verdict on one call with the fields the log line needs."""

    allowed: bool
    reason: str
    server: str
    tool_class: str
    target: str


class Call(NamedTuple):
    instance: str
    server: str
    target: str
    tool: str
    args: Any
    entry: dict[str, Any] | None
    spec: dict[str, Any] | None
    declared: set[str] | None
    contexts: dict[str, list[str]]
    project_dir: str


Finding = tuple[str, str]


# --- reading -----------------------------------------------------------------------


def _read_yaml(path: str | Path) -> Any:
    try:
        return miniyaml.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise GuardError(f"cannot read {path}: {error}") from error


def _read_json(path: str | Path) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise GuardError(f"cannot read {path}: {error}") from error


def load_servers(path: str | Path) -> list[dict[str, Any]]:
    """The ``servers`` list of a contract file, not yet validated."""
    doc = _read_yaml(path)
    servers = doc.get("servers") if isinstance(doc, dict) else None
    if not isinstance(servers, list) or not all(isinstance(e, dict) for e in servers):
        raise GuardError(f"{path} must hold a servers list of mappings")
    return servers


def load_contract(path: str | Path) -> dict[str, dict[str, Any]]:
    """The validated contract by server id; an invalid contract is refused."""
    servers = load_servers(path)
    findings = validate_contract(servers)
    if findings:
        where, reason = findings[0]
        raise GuardError(f"the contract is invalid: {where}: {reason}")
    return {entry["id"]: entry for entry in servers}


class ProfileMcp(NamedTuple):
    servers: list[dict[str, Any]]
    contexts: dict[str, list[str]]

    def instances(self) -> set[str]:
        return {
            instance_name(server["id"], target)
            for server in self.servers
            for target in server["context"]
        }


def load_profile_mcp(path: str | Path | None) -> ProfileMcp:
    """The enabled server declarations and the context patterns of a profile."""
    if path is None:
        return ProfileMcp([], {})
    doc = _read_yaml(path)
    if not isinstance(doc, dict):
        raise GuardError(f"{path} is not a profile")
    mcp = doc.get("mcp")
    servers = mcp.get("servers") if isinstance(mcp, dict) else None
    contexts = doc.get("contexts")
    if not isinstance(contexts, dict):
        contexts = {}
    if servers is not None and not _declarations_ok(servers):
        raise GuardError("mcp.servers must hold declarations with id and context")
    return ProfileMcp(servers or [], _context_patterns(contexts))


def _declarations_ok(servers: Any) -> bool:
    return isinstance(servers, list) and all(
        isinstance(item, dict)
        and isinstance(item.get("id"), str)
        and isinstance(item.get("context"), list)
        and all(isinstance(name, str) for name in item["context"])
        and isinstance(item.get("credential_env", []), list)
        and _endpoint_ok(item.get("endpoint", {}))
        for item in servers
    )


def _endpoint_ok(value: Any) -> bool:
    return isinstance(value, dict) and all(
        isinstance(key, str) and isinstance(url, str) for key, url in value.items()
    )


def _context_patterns(contexts: dict[str, Any]) -> dict[str, list[str]]:
    return {
        str(target): [p for p in patterns if isinstance(p, str)]
        for target, patterns in contexts.items()
        if isinstance(patterns, list)
    }


# --- contract validation -----------------------------------------------------------


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _date_ok(value: Any) -> bool:
    try:
        date.fromisoformat(str(value))
    except ValueError:
        return False
    return True


def _words_ok(value: Any) -> bool:
    return (
        isinstance(value, list)
        and bool(value)
        and all(isinstance(w, str) and LAUNCH_WORD.fullmatch(w) for w in value)
    )


def _env_name_ok(value: Any) -> bool:
    return isinstance(value, str) and ENV_NAME.fullmatch(value) is not None


def _readonly_env_ok(value: Any) -> bool:
    if not isinstance(value, str) or READONLY_ENV.fullmatch(value) is None:
        return False
    return SECRET_NAME.search(value.split("=", 1)[0]) is None


def _pin_spec() -> tuple[tuple[str, Any, str], ...]:
    return (
        ("source", _text, "must be a repository URL"),
        (
            "commit",
            lambda v: isinstance(v, str) and HEX40.fullmatch(v) is not None,
            "must be a 40 hex character commit",
        ),
        (
            "image",
            lambda v: isinstance(v, str) and IMAGE.fullmatch(v) is not None,
            "must carry a sha256 digest; a tag alone is refused",
        ),
        ("licence", lambda v: v in LICENCE_ALLOW, "must be on the licence allow-list"),
        ("reviewed_on", _date_ok, "must be an ISO date"),
        ("reviewed_by", _text, "must be the name of the reviewer"),
        (
            "credential_path",
            lambda v: v == "proxy",
            "must be proxy (launcher is deferred)",
        ),
        ("readonly_flag", lambda v: _text(v) and v.startswith("--"), "must be a flag"),
        (
            "readonly_env",
            _readonly_env_ok,
            "must be NAME=value with no secret",
        ),
        (
            "endpoint_env",
            _env_name_ok,
            "must be a variable name",
        ),
        ("launch_args", _words_ok, "must be a list of plain words"),
        (
            "credential_placeholder_env",
            _env_name_ok,
            "must be a variable name",
        ),
        ("config_flag", lambda v: _text(v) and v.startswith("--"), "must be a flag"),
        (
            "readonly_toml",
            lambda v: isinstance(v, str) and READONLY_TOML.fullmatch(v) is not None,
            "must be one TOML line `key = true`",
        ),
        ("kubeconfig_file", lambda v: v is True, "must be true"),
        ("default_config_env", _env_name_ok, "must be a variable name"),
    )


def _pin_rules(entry: dict[str, Any], required: bool) -> list[Finding]:
    spec = _pin_spec()
    out: list[Finding] = []
    for key, ok, reason in spec:
        if key not in entry:
            if required and key not in OPTIONAL_PINS:
                out.append((key, "missing"))
        elif not ok(entry[key]):
            out.append((key, reason))
    if any(key in entry for key in CONFIG_FILE_KEYS) and "config_flag" not in entry:
        out.append(("config_flag", "is required with readonly_toml or kubeconfig_file"))
    return out


def _write_named(tool: str) -> bool:
    return any(word in WRITE_WORDS for word in re.split(r"[_.-]", tool.casefold()))


def _target_findings(server_id: str, cls: str, targets: Any) -> list[str]:
    if not (
        isinstance(targets, list)
        and targets
        and all(isinstance(item, str) for item in targets)
    ):
        return ["targets must be a non-empty list of names"]
    if cls == "write":
        return [] if targets == ["local"] else ["a write tool may name local only"]
    known = ID_TARGETS.get(server_id, TARGETS)
    bad = [name for name in targets if name not in known]
    if bad:
        return [f"names a target the server has no instance for: {', '.join(bad)}"]
    return []


def _tool_findings(server_id: str, name: Any, spec: Any) -> list[str]:
    if not (isinstance(name, str) and TOOL_NAME.fullmatch(name)):
        return ["the tool name is not a plain name"]
    if not isinstance(spec, dict) or spec.get("class") not in CLASSES:
        return ["class must be read or write"]
    cls = spec["class"]
    out = _target_findings(server_id, cls, spec.get("targets"))
    if cls == "read" and _write_named(name):
        out.append("a write tool is marked read")
    if cls == "write" and server_id == "cloudflare":
        out.append("cloudflare has no local instance, so it has no write tool")
    return out


def _tools_findings(server_id: str, tools: Any, required: bool) -> list[Finding]:
    if tools is None:
        return [("tools", "missing")] if required else []
    if not isinstance(tools, dict) or (required and not tools):
        return [("tools", "must be a non-empty mapping of tool name to class")]
    return [
        (f"tools.{name}", reason)
        for name, spec in tools.items()
        for reason in _tool_findings(server_id, name, spec)
    ]


def _rule_ok(rule: Any) -> bool:
    if not (isinstance(rule, dict) and _text(rule.get("arg"))):
        return False
    modes = [key for key in ("deny", "allow_only") if key in rule]
    return (
        len(modes) == 1
        and set(rule) == {"arg", modes[0]}
        and isinstance(rule[modes[0]], list)
        and bool(rule[modes[0]])
        and all(_text(item) for item in rule[modes[0]])
    )


def _deny_findings(rules: Any) -> list[Finding]:
    if rules is None:
        return []
    if not isinstance(rules, list):
        return [("deny_args", "must be a list of rules")]
    return [
        (f"deny_args[{index}]", "must be arg plus one of deny or allow_only")
        for index, rule in enumerate(rules)
        if not _rule_ok(rule)
    ]


def _unknown_keys(entry: dict[str, Any]) -> list[Finding]:
    return [
        (str(key), "unknown key; a misspelt rule would be dropped silently")
        for key in entry
        if key not in ENTRY_KEYS
    ]


def _server_findings(entry: dict[str, Any], index: int) -> list[Finding]:
    server_id = entry.get("id")
    known = server_id in IDS
    state = entry.get("state")
    active = state != "deferred"
    out: list[Finding] = []
    if not known:
        out.append(("id", f"unknown server id; one of {', '.join(IDS)}"))
    if state not in STATES:
        out.append(("state", "must be active or deferred"))
    if state == "deferred" and not _text(entry.get("degrade_notes")):
        out.append(("degrade_notes", "a deferred entry needs a reason"))
    out += _unknown_keys(entry)
    out += _pin_rules(entry, active)
    out += _tools_findings(str(server_id), entry.get("tools"), active)
    out += _deny_findings(entry.get("deny_args"))
    label = server_id if isinstance(server_id, str) else f"servers[{index}]"
    return [(f"{label}.{key}", reason) for key, reason in out]


def validate_contract(servers: list[dict[str, Any]]) -> list[Finding]:
    """Every finding of a contract, in a fixed order."""
    out: list[Finding] = []
    seen: set[str] = set()
    for index, entry in enumerate(servers):
        out += _server_findings(entry, index)
        server_id = entry.get("id")
        if isinstance(server_id, str) and server_id in seen:
            out.append((f"servers[{index}].id", "must not repeat a server id"))
        if isinstance(server_id, str):
            seen.add(server_id)
    return out


# --- instances and decisions -------------------------------------------------------


def instance_name(server_id: str, target: str) -> str:
    """``<id>-<target>``; the Cloudflare instance is named ``cloudflare-account``."""
    return target if target.startswith(f"{server_id}-") else f"{server_id}-{target}"


INSTANCES = {
    instance_name(server_id, target): (server_id, target)
    for server_id, targets in ID_TARGETS.items()
    for target in targets
}


def parse_instance(name: str) -> tuple[str, str] | None:
    """The ``(id, target)`` of an instance name, or None when it names no instance."""
    return INSTANCES.get(name)


def _arg_values(
    node: Any, keys: frozenset[str] | set[str]
) -> Iterator[tuple[str, str]]:
    if isinstance(node, dict):
        for key, value in node.items():
            if str(key).casefold() in keys:
                yield str(key), str(value)
            yield from _arg_values(value, keys)
    elif isinstance(node, list):
        for item in node:
            yield from _arg_values(item, keys)


def _target_of(value: str, contexts: dict[str, list[str]]) -> str | None:
    text = value.strip()
    if text in TARGETS:
        return text
    for target, patterns in contexts.items():
        if any(fnmatch.fnmatchcase(text, pattern) for pattern in patterns):
            return target
    return "local" if fnmatch.fnmatchcase(text, "k3d-*") else None


def _check_declared(call: Call) -> str | None:
    if call.declared is not None and call.instance not in call.declared:
        return "the instance is not declared in the profile"
    return None


def _check_server(call: Call) -> str | None:
    if call.entry is None:
        return f"the contract has no entry for the server {call.server}"
    if call.entry.get("state") != "active":
        return f"the server {call.server} is deferred"
    return None


def _check_tool(call: Call) -> str | None:
    if call.spec is None:
        return "unknown tool: it is not in the contract"
    return None


def _check_target(call: Call) -> str | None:
    spec = call.spec or {}
    if spec.get("class") == "write" and call.target != "local":
        return f"a write tool is refused on the target {call.target}: local only"
    if call.target not in spec.get("targets", []):
        return f"the tool does not allow the target {call.target}"
    return None


def _check_context(call: Call) -> str | None:
    in_cluster = IN_CLUSTER_SERVER.get(call.server, frozenset())
    for key, value in _arg_values(call.args, CONTEXT_KEYS | TARGET_KEYS):
        if key.casefold() == "server" and value.strip().rstrip("/").casefold() in (
            in_cluster
        ):
            continue
        named = _target_of(value, call.contexts)
        if named is None:
            return f"the argument {key} does not name the target of the instance"
        if named != call.target:
            return f"the argument {key} names another target than the instance"
    return None


def _destination_names(node: Any) -> Iterator[str]:
    """The ``name`` of every ``destination`` object of an Argo CD body."""
    if isinstance(node, dict):
        for key, value in node.items():
            if str(key).casefold() == "destination" and isinstance(value, dict):
                for inner, name in value.items():
                    if str(inner).casefold() == "name":
                        yield str(name)
            yield from _destination_names(value)
    elif isinstance(node, list):
        for item in node:
            yield from _destination_names(item)


def _check_destination(call: Call) -> str | None:
    """The cluster name of a destination is a target like the ``server`` key."""
    if call.server != "argocd":
        return None
    for value in _destination_names(call.args):
        text = value.strip().casefold()
        if text in IN_CLUSTER_SERVER["argocd"]:
            continue
        named = _target_of(value, call.contexts)
        if named is None or named != call.target:
            return "destination.name does not name the target of the instance"
    return None


def _isolated(value: str, project_dir: str) -> bool:
    """True only for the isolated kubeconfig of the project directory itself."""
    wanted = os.path.realpath(os.path.join(project_dir, ISOLATED_KUBECONFIG))
    return os.path.realpath(os.path.join(project_dir, value)) == wanted


def _check_kubeconfig(call: Call) -> str | None:
    for _, value in _arg_values(call.args, {"kubeconfig"}):
        if call.target != "local" or not _isolated(value, call.project_dir):
            return "a kubeconfig other than the isolated local one is refused"
    return None


_KIND_PREFIX = r"(?:^|[\s{,\-])[\"']?kind[\"']?[ \t]*:"
KIND_KEY = re.compile(_KIND_PREFIX, re.IGNORECASE | re.MULTILINE)
KIND_FIELD = re.compile(
    _KIND_PREFIX + r"""\s*["']?([A-Za-z0-9_./-]+)["']?[ \t\r]*(?=[,}\]#\n]|$)""",
    re.IGNORECASE | re.MULTILINE,
)
# Field names that hold the word Secret without being a Secret manifest.
SAFE_FIELDS = re.compile(
    r"secretKeyRef|secretRef|imagePullSecrets|secretName", re.IGNORECASE
)
ESCAPE = re.compile(r"\\[xuU0-7]")
# A YAML explicit key ("? kind") hides a kind key from KIND_KEY.
EXPLICIT_KEY = re.compile(r"(?:^|[\s\-{,\[])\?(?:\s|$)", re.MULTILINE)


def _manifest_kinds(value: str) -> list[str] | None:
    """The lower-cased ``kind`` values of a manifest text, None if one is unparsed.

    Every ``kind`` key must yield a plain value; a folded, block, escaped, aliased or
    empty value leaves a key without a value and the manifest is then refused.
    """
    kinds = [match.casefold() for match in KIND_FIELD.findall(value)]
    return kinds if len(kinds) == len(KIND_KEY.findall(value)) else None


def _manifest_violates(rule: dict[str, Any], value: str) -> bool:
    if ESCAPE.search(value) or EXPLICIT_KEY.search(value):
        return True
    kinds = _manifest_kinds(value)
    if kinds is None:
        return True
    items = [str(item).casefold() for item in rule["deny"]]
    if kinds:
        return any(item in kinds for item in items)
    text = SAFE_FIELDS.sub("", value).casefold()
    return any(item in text for item in items)


def _violates(rule: dict[str, Any], value: str) -> bool:
    if str(rule["arg"]).casefold() == MANIFEST_ARG and "deny" in rule:
        return _manifest_violates(rule, value)
    items = [str(item).casefold() for item in rule.get("deny", rule.get("allow_only"))]
    text = value.casefold()
    if "deny" in rule:
        return any(item in text for item in items)
    return text not in items


def _missing_required(call: Call) -> str | None:
    for arg, word in REQUIRED_ARGS.get(call.server, {}).items():
        named = word in re.split(r"[_.-]", call.tool.casefold())
        if named and not list(_arg_values(call.args, {arg})):
            return f"the argument {arg} is required and missing"
    return None


def _check_deny_args(call: Call) -> str | None:
    entry = call.entry or {}
    missing = _missing_required(call)
    if missing is not None:
        return missing
    for rule in (*FLOOR_RULES.get(call.server, ()), *(entry.get("deny_args") or [])):
        for _, value in _arg_values(call.args, {str(rule["arg"]).casefold()}):
            if _violates(rule, value):
                return f"the argument {rule['arg']} is refused by a contract rule"
    return None


CHECKS = (
    _check_declared,
    _check_server,
    _check_tool,
    _check_target,
    _check_context,
    _check_destination,
    _check_kubeconfig,
    _check_deny_args,
)


def _underivable(instance: str) -> str:
    family = FAMILY_RE.fullmatch(f"mcp__{instance}__x") is not None
    if family:
        return "the instance is in the contract family but is not an instance"
    return "no target can be derived from the instance name"


def decide(
    contract: dict[str, dict[str, Any]],
    instance: str,
    tool: str,
    args: Any,
    declared: set[str] | None = None,
    contexts: dict[str, list[str]] | None = None,
    project_dir: str | None = None,
) -> Decision:
    """Decide one call; ``declared`` is the set of instances of the profile."""
    if not TOOL_NAME.fullmatch(tool):
        return Decision(False, "the tool name is malformed", "unknown", "unknown", "")
    parsed = parse_instance(instance)
    if parsed is None:
        return Decision(False, _underivable(instance), "unknown", "unknown", "unknown")
    server, target = parsed
    entry = contract.get(server)
    tools = (entry.get("tools") if entry is not None else None) or {}
    spec = tools.get(tool)
    call = Call(
        instance,
        server,
        target,
        tool,
        args,
        entry,
        spec,
        declared,
        contexts or {},
        project_dir or _project_dir(),
    )
    cls = spec["class"] if spec else "unknown"
    for check in CHECKS:
        reason = check(call)
        if reason is not None:
            return Decision(False, reason, server, cls, target)
    return Decision(True, "", server, cls, target)


# --- the log -----------------------------------------------------------------------


def _project_dir() -> str:
    return os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()


def _canonical(args: Any) -> bytes:
    return json.dumps(args, sort_keys=True, separators=(",", ":")).encode("utf-8")


def build_record(
    decision: Decision, tool: str, args: Any, run_id: str, now: datetime | None = None
) -> dict[str, Any]:
    """One log line: no argument value, no result content, no result size."""
    payload = _canonical(args)
    stamp = (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")
    return {
        "time": stamp,
        "run_id": run_id,
        "server": decision.server,
        "tool": tool if TOOL_NAME.fullmatch(tool) else "<malformed>",
        "class": decision.tool_class,
        "target": decision.target,
        "verdict": "allowed" if decision.allowed else "denied",
        "reason": decision.reason,
        "args_sha256": hashlib.sha256(payload).hexdigest(),
        "args_bytes": len(payload),
    }


def append_log(path: str | Path, record: dict[str, Any]) -> None:
    """Append one JSON line; ``GuardError`` when the log cannot be written."""
    try:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, sort_keys=True) + "\n")
    except OSError as error:
        raise GuardError(f"the call log cannot be written: {error.strerror}") from error


def summarize(path: str | Path) -> dict[str, Any]:
    """Counts per server and class and the denied calls of a log file."""
    counts: dict[str, dict[str, int]] = {}
    denied: list[dict[str, str]] = []
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError as error:
        raise GuardError(f"cannot read the call log: {error.strerror}") from error
    for line in lines:
        try:
            item = json.loads(line)
            server, cls = item["server"], item["class"]
            call = {"server": server, "tool": item["tool"], "reason": item["reason"]}
            verdict = item["verdict"]
        except (ValueError, KeyError, TypeError) as error:
            raise GuardError(
                "the call log holds a line that is not a record"
            ) from error
        per_class = counts.setdefault(server, {})
        per_class[cls] = per_class.get(cls, 0) + 1
        if verdict == "denied":
            denied.append(call)
    return {"calls": len(lines), "counts": counts, "denied": denied}


# --- the hook ----------------------------------------------------------------------


def split_tool_name(name: str) -> tuple[str, str]:
    """``mcp__<instance>__<tool>`` as ``(instance, tool)``; empty parts when absent."""
    parts = name.split("__", 2)
    return parts[1], (parts[2] if len(parts) > 2 else "")


def _deny_output(reason: str) -> str:
    return json.dumps(
        {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        },
        sort_keys=True,
    )


def _parse_payload(text: str) -> dict[str, Any]:
    try:
        payload = json.loads(text)
    except ValueError as error:
        raise GuardError("the hook input is not JSON") from error
    if not isinstance(payload, dict) or not isinstance(payload.get("tool_name"), str):
        raise GuardError("the hook input has no tool_name")
    return payload


def _tool_input(payload: dict[str, Any]) -> Any:
    args = payload.get("tool_input", {})
    if not isinstance(args, (dict, list)):
        raise GuardError("the hook tool_input is not an object")
    return args


def run_hook(
    text: str,
    contract: dict[str, dict[str, Any]],
    profile: ProfileMcp,
    log_path: str | Path,
    run_id: str | None,
) -> tuple[int, str, str]:
    """One PreToolUse payload as ``(exit code, standard output, standard error)``.

    The declared instances are always those of the profile: no profile declares none,
    so every call of the family is denied.
    """
    payload = _parse_payload(text)
    name = payload["tool_name"]
    if FAMILY_RE.fullmatch(name) is None:
        return 0, "", ""
    args = _tool_input(payload)
    instance, tool = split_tool_name(name)
    decision = decide(
        contract, instance, tool, args, profile.instances(), profile.contexts
    )
    session = str(payload.get("session_id") or "")
    record = build_record(decision, tool, args, run_id or session or "unknown")
    try:
        append_log(log_path, record)
    except GuardError as error:
        return 2, _deny_output(str(error)) + "\n", f"mcp-guard: {error}\n"
    if decision.allowed:
        return 0, "", ""
    return 2, _deny_output(decision.reason) + "\n", f"mcp-guard: {decision.reason}\n"


# --- the launch configuration ------------------------------------------------------


def hook_command(python: str, root: str, hash_list: str) -> str:
    """The fixed command line of the PreToolUse entry (ADR-60)."""
    words = [python, root, hash_list, *GUARDED_FILES]
    quoted = " ".join(shlex.quote(word) for word in words)
    return f"sh -c {shlex.quote(HOOK_SCRIPT)} mcp-guard {quoted}"


LOCAL_HOST_NAME = "host.docker.internal"
PROXY_PLACEHOLDER = "held-by-network-proxy"
CONFIG_ROOT = "target/do-sdlc/mcp"
CONFIG_MOUNT = "/etc/mcp"
CONFIG_NAME = "config.toml"
KUBECONFIG_NAME = "kubeconfig.yaml"
DENIED_KIND_TOML = '[[denied_resources]]\ngroup = ""\nversion = "v1"\nkind = "Secret"'


def _endpoint_url(server: dict[str, Any], target: str) -> str:
    """The checked base URL of the target an instance is named after."""
    url = server.get("endpoint", {}).get(target)
    if not isinstance(url, str) or not url.strip():
        raise GuardError(
            f"the server {server['id']} needs an endpoint URL for the target {target}"
        )
    url = url.strip()
    if not endpoint_url_ok(target, url):
        raise GuardError(
            f"the endpoint URL of {server['id']} for the target {target} is refused: "
            "https for a shared target, a local host for local, no `${`, `{` or `}`"
        )
    if target == "local" and loopback_host(url):
        raise GuardError(
            f"the local endpoint of {server['id']} is a loopback host that the "
            f"container cannot reach: use {LOCAL_HOST_NAME}"
        )
    return url


def _endpoint_args(
    entry: dict[str, Any], server: dict[str, Any], target: str
) -> list[str]:
    """``-e NAME=url``: the base URL of the target an instance is named after."""
    name = entry.get("endpoint_env")
    if not name:
        return []
    return ["-e", f"{name}={_endpoint_url(server, target)}"]


def _config_dir(server_id: str, target: str) -> str:
    return f"{CONFIG_ROOT}/{instance_name(server_id, target)}"


def _kubeconfig_text(url: str, target: str) -> str:
    """A kubeconfig of one shared target: its URL and the token placeholder only."""
    name = json.dumps(target)
    lines = [
        "apiVersion: v1",
        "kind: Config",
        f"current-context: {name}",
        "clusters:",
        f"  - name: {name}",
        f"    cluster: {{server: {json.dumps(url)}}}",
        "users:",
        f"  - name: {name}",
        f"    user: {{token: {json.dumps(PROXY_PLACEHOLDER)}}}",
        "contexts:",
        f"  - name: {name}",
        f"    context: {{cluster: {name}, user: {name}}}",
    ]
    return "\n".join(lines) + "\n"


def _instance_files(
    entry: dict[str, Any], server: dict[str, Any], target: str
) -> dict[str, str]:
    """The files a shared instance mounts: the server config and its kubeconfig.

    ``-local`` mounts the isolated kubeconfig and runs with the full tool set, so it
    gets none. Paths are relative to the project directory; the setup step writes them.
    """
    if target == "local" or not any(key in entry for key in CONFIG_FILE_KEYS):
        return {}
    lines = []
    if entry.get("readonly_toml"):
        lines.append(entry["readonly_toml"])
    out: dict[str, str] = {}
    base = _config_dir(server["id"], target)
    if entry.get("kubeconfig_file"):
        lines.append(f'kubeconfig = "{CONFIG_MOUNT}/{KUBECONFIG_NAME}"')
        url = _endpoint_url(server, target)
        out[f"{base}/{KUBECONFIG_NAME}"] = _kubeconfig_text(url, target)
    lines.append(DENIED_KIND_TOML)
    out[f"{base}/{CONFIG_NAME}"] = "\n".join(lines) + "\n"
    return out


def _local_args() -> list[str]:
    """The isolated kubeconfig and the host name of the local instance."""
    mount = f"${{CLAUDE_PROJECT_DIR}}/{ISOLATED_KUBECONFIG}:/kubeconfig:ro"
    args = ["--add-host", f"{LOCAL_HOST_NAME}:host-gateway"]
    return args + ["-v", mount, "-e", "KUBECONFIG=/kubeconfig"]


def _check_launch_variables(
    entry: dict[str, Any], server_id: str, variables: list[str]
) -> None:
    """The read-only variable may not be a credential."""
    readonly = entry.get("readonly_env")
    if readonly and readonly.split("=", 1)[0] in variables:
        raise GuardError(f"the read-only variable of {server_id} is a credential")


def _mode_args(entry: dict[str, Any], target: str) -> list[str]:
    """The read-only variable of a shared instance, the cleared default of local."""
    readonly = entry.get("readonly_env")
    if target != "local":
        return ["-e", readonly] if readonly else []
    name = entry.get("default_config_env")
    return ["-e", f"{name}="] if name else []


def _env_args(entry: dict[str, Any], target: str, server: dict[str, Any]) -> list[str]:
    """The kubeconfig mount or credential names, the placeholder, endpoint and mode."""
    variables = list(server.get("credential_env", []))
    _check_launch_variables(entry, server["id"], variables)
    placeholder = entry.get("credential_placeholder_env")
    args: list[str] = []
    if target != "local":
        forwarded = [] if entry.get("kubeconfig_file") else variables
        args += [w for name in forwarded if name != placeholder for w in ("-e", name)]
    else:
        args += _local_args()
    if placeholder:
        args += ["-e", f"{placeholder}={PROXY_PLACEHOLDER}"]
    args += _endpoint_args(entry, server, target)
    return args + _mode_args(entry, target)


def _launch(
    entry: dict[str, Any], target: str, server: dict[str, Any]
) -> dict[str, Any]:
    """``-local`` gets the isolated kubeconfig; every instance a token placeholder."""
    args = ["run", "--rm", "-i", *_env_args(entry, target, server)]
    files = _instance_files(entry, server, target)
    if files:
        mount = f"${{CLAUDE_PROJECT_DIR}}/{_config_dir(server['id'], target)}"
        args += ["-v", f"{mount}:{CONFIG_MOUNT}:ro"]
    words = _server_words(entry, target, bool(files))
    return {"command": "docker", "args": args + words}


def _server_words(entry: dict[str, Any], target: str, has_files: bool) -> list[str]:
    """The image and what follows it: transport words, config file, read-only flag."""
    words = [entry["image"], *entry.get("launch_args", [])]
    if has_files:
        words += [entry["config_flag"], f"{CONFIG_MOUNT}/{CONFIG_NAME}"]
    if entry.get("readonly_flag") and target != "local":
        words.append(entry["readonly_flag"])
    return words


def build_config(
    contract: dict[str, dict[str, Any]],
    profile: ProfileMcp,
    python: str,
    root: str,
    hash_list: str,
) -> dict[str, Any]:
    """The three outputs of ``config`` for the servers a profile enables."""
    mcp_servers: dict[str, Any] = {}
    files: dict[str, str] = {}
    for server in profile.servers:
        entry = contract.get(server["id"])
        if entry is None or entry.get("state") != "active":
            raise GuardError(f"the server {server['id']} cannot be enabled")
        for target in server["context"]:
            mcp_servers[instance_name(server["id"], target)] = _launch(
                entry, target, server
            )
            files.update(_instance_files(entry, server, target))
    names = sorted(mcp_servers)
    matcher = "|".join([*(f"mcp__{name}__.*" for name in names), FAMILY])
    entry = {
        "matcher": matcher,
        "hooks": [
            {
                "type": "command",
                "command": hook_command(python, root, hash_list),
                "onFailure": "block",
                "timeout": HOOK_TIMEOUT,
            }
        ],
    }
    return {
        "files": dict(sorted(files.items())),
        "mcp_json": {"mcpServers": {name: mcp_servers[name] for name in names}},
        "settings_local": {
            "hooks": {"PreToolUse": [entry]},
            "permissions": {"deny": list(PERMISSION_DENY)},
        },
    }


# --- verify ------------------------------------------------------------------------


def _digest(entry: dict[str, Any]) -> str:
    return entry["image"].split("@", 1)[1]


def _version_failures(text: str | None) -> list[str]:
    if not text:
        return ["the host version is missing"]
    found = VERSION.search(text)
    if found is None:
        return ["the host version cannot be parsed"]
    if tuple(int(part) for part in found.groups()) < HOOK_MIN_HOST_VERSION:
        minimum = ".".join(str(part) for part in HOOK_MIN_HOST_VERSION)
        return [f"the host version is below {minimum}: onFailure is not honoured"]
    return []


def _credential_failures(profile: ProfileMcp, env: dict[str, str]) -> list[str]:
    return [
        f"{server['id']}: the credential variable {name} is set where verify runs"
        for server in profile.servers
        for name in server.get("credential_env", [])
        if name in env
    ]


def _tools_of(info: Any) -> list[str] | None:
    tools = info.get("tools") if isinstance(info, dict) else None
    ok = isinstance(tools, list) and all(isinstance(item, str) for item in tools)
    return tools if ok else None


def _declared_failures(
    name: str, entry: dict[str, Any], info: Any
) -> tuple[list[str], list[str]]:
    reported = info.get("digest") if isinstance(info, dict) else None
    tools = _tools_of(info)
    failures: list[str] = []
    if reported != _digest(entry):
        failures.append(f"{name}: the digest differs from the runtime digest")
    if tools is None:
        failures.append(f"{name}: the runtime lists no readable tools")
        return [], failures
    extra = sorted(set(tools) - set(entry["tools"]))
    if extra:
        failures.append(f"{name}: the server lists tools the contract lacks: {extra}")
    return ([] if failures else [f"PASS {name}: digest and tools match"]), failures


def _lists_contract_tools(
    tools: list[str] | None, contract: dict[str, dict[str, Any]]
) -> bool:
    listed = set(tools or [])
    for entry in contract.values():
        known = entry.get("tools", {})
        shared = listed & set(known)
        writes = {name for name in shared if known[name].get("class") == "write"}
        if writes or (shared and len(shared) >= min(2, len(listed))):
            return True
    return False


def _instance_failures(
    name: str, contract: dict[str, dict[str, Any]], runtime: dict[str, Any]
) -> tuple[list[str], list[str]]:
    parsed = parse_instance(name)
    entry = contract.get(parsed[0]) if parsed else None
    if entry is None or entry.get("state") != "active":
        return [], [f"{name}: the server is not an active contract server"]
    if name not in runtime:
        return [], [f"{name}: the runtime reports no such server"]
    return _declared_failures(name, entry, runtime[name])


def _runtime_failures(
    contract: dict[str, dict[str, Any]],
    profile: ProfileMcp,
    runtime: dict[str, Any],
    no_api: bool,
) -> tuple[list[str], list[str]]:
    rows: list[str] = []
    failures: list[str] = []
    declared = profile.instances()
    for name in sorted(declared):
        if no_api and name.startswith("argocd-") and not name.endswith("-local"):
            rows.append(f"NOT APPLICABLE (no API server): {name}")
            continue
        passed, failed = _instance_failures(name, contract, runtime)
        rows += passed
        failures += failed
    for name in sorted(set(runtime) - declared):
        if _lists_contract_tools(_tools_of(runtime[name]), contract):
            failures.append(f"{name}: an undeclared server lists tools of the contract")
    return rows, failures


def _deferred_rows(
    contract: dict[str, dict[str, Any]], profile: ProfileMcp
) -> tuple[list[str], list[str]]:
    enabled = {server["id"] for server in profile.servers}
    rows, failures = [], []
    for server_id, entry in sorted(contract.items()):
        if entry.get("state") != "deferred":
            continue
        if server_id in enabled:
            failures.append(f"{server_id}: a deferred server is enabled in the profile")
        else:
            rows.append(f"NOT APPLICABLE (no image): {server_id}")
    return rows, failures


def _dig(node: Any, *keys: str) -> Any:
    for key in keys:
        node = node.get(key) if isinstance(node, dict) else None
    return node


def _hook_failures(hook: Any) -> list[str]:
    timeout = _dig(hook, "timeout")
    out = []
    if _dig(hook, "onFailure") != "block":
        out.append("the PreToolUse entry has no onFailure of block")
    if not (
        isinstance(timeout, int)
        and not isinstance(timeout, bool)
        and 0 < timeout <= HOOK_MAX_TIMEOUT
    ):
        out.append(f"the PreToolUse entry has no timeout of at most {HOOK_MAX_TIMEOUT}")
    return out


def _list_of(node: Any, *keys: str) -> list[Any]:
    found = _dig(node, *keys)
    return found if isinstance(found, list) else []


def _deny_failures(settings: Any, expected: dict[str, Any]) -> list[str]:
    found = _list_of(settings, "permissions", "deny")
    missing = sorted(
        set(expected["permissions"]["deny"]) - {d for d in found if isinstance(d, str)}
    )
    return [f"permissions.deny lacks: {missing}"] if missing else []


def _settings_failures(settings: Any, config: dict[str, Any]) -> list[str]:
    expected = config["settings_local"]
    wanted = expected["hooks"]["PreToolUse"][0]
    entries = _list_of(settings, "hooks", "PreToolUse")
    found = [e for e in entries if _dig(e, "matcher") == wanted["matcher"]]
    if not found:
        return ["the PreToolUse entry is missing"]
    entry = found[0]
    hooks = _dig(entry, "hooks")
    out = _hook_failures(hooks[0] if isinstance(hooks, list) and hooks else None)
    if entry != wanted:
        out.append("the PreToolUse entry differs from the output of config")
    return out + _deny_failures(settings, expected)


def _age_warnings(
    contract: dict[str, dict[str, Any]], max_age: int | None, now: date
) -> list[str]:
    if max_age is None:
        return []
    out = []
    for server_id, entry in sorted(contract.items()):
        if "reviewed_on" not in entry:
            continue
        age = (now - date.fromisoformat(str(entry["reviewed_on"]))).days
        if age > max_age:
            out.append(
                f"WARNING {server_id}: reviewed {age} days ago, review is due after"
                f" {max_age} days"
            )
    return out


# --- command line ------------------------------------------------------------------


def _print_findings(findings: list[Finding]) -> None:
    for where, reason in findings:
        print(redact(f"VIOLATION: {where}: {reason}"))


def _cmd_validate(args: argparse.Namespace) -> int:
    findings = validate_contract(load_servers(args.contract))
    _print_findings(findings)
    if not findings:
        print("VALID")
    return 1 if findings else 0


def _read_args(path: str | None, kubeconfig: str | None) -> Any:
    args = _read_json(path) if path else {}
    if kubeconfig is not None:
        args = {"args": args, "kubeconfig": kubeconfig}
    return args


def _cmd_check(args: argparse.Namespace) -> int:
    contract = load_contract(args.contract)
    profile = load_profile_mcp(args.profile)
    call_args = _read_args(args.args, args.kubeconfig)
    result = decide(
        contract,
        args.instance,
        args.tool,
        call_args,
        profile.instances(),
        profile.contexts,
    )
    print("allow" if result.allowed else f"deny: {result.reason}")
    return 0 if result.allowed else 1


def _cmd_hook(args: argparse.Namespace) -> int:
    contract = load_contract(args.contract)
    profile = load_profile_mcp(args.profile)
    run_id = args.run_id or os.environ.get("DO_SDLC_RUN_ID")
    code, out, err = run_hook(sys.stdin.read(), contract, profile, args.log, run_id)
    sys.stdout.write(out)
    sys.stderr.write(redact(err))
    return code


def _config_options(args: argparse.Namespace) -> tuple[str, str, str]:
    python = args.python or sys.executable
    if not os.path.isabs(python):
        raise GuardError("--python must be an absolute interpreter path")
    return python, args.plugin_root or str(PLUGIN_ROOT), args.hash_list


def _cmd_config(args: argparse.Namespace) -> int:
    profile = load_profile_mcp(args.profile)
    if not profile.servers:
        return 0
    python, root, hash_list = _config_options(args)
    contract = load_contract(args.contract)
    config = build_config(contract, profile, python, root, hash_list)
    print(json.dumps(config, indent=2, sort_keys=True))
    return 0


def _cmd_log(args: argparse.Namespace) -> int:
    contract = load_contract(args.contract)
    call_args = _read_json(args.args) if args.args else {}
    decision = decide(contract, args.instance, args.tool, call_args)
    if (args.verdict == "allowed") != decision.allowed:
        raise GuardError("the verdict differs from the decision of the contract")
    run_id = args.run_id or os.environ.get("DO_SDLC_RUN_ID") or "unknown"
    append_log(args.log, build_record(decision, args.tool, call_args, run_id))
    return 0


def _cmd_summary(args: argparse.Namespace) -> int:
    print(json.dumps(summarize(args.log), indent=2, sort_keys=True))
    return 0


def _now(value: str | None) -> date:
    try:
        return date.fromisoformat(value) if value else date.today()
    except ValueError as error:
        raise GuardError("--now must be an ISO date") from error


def _verify_lines(
    args: argparse.Namespace, env: dict[str, str]
) -> tuple[list[str], list[str], list[str]]:
    """Rows, failures and warnings of ``verify``."""
    servers = load_servers(args.contract)
    findings = validate_contract(servers)
    profile = load_profile_mcp(args.profile)
    runtime = _read_json(args.runtime) if args.runtime else {}
    if not isinstance(runtime, dict):
        raise GuardError("the runtime report must be an object")
    failures = [f"{where}: {reason}" for where, reason in findings]
    failures += _version_failures(args.host_version)
    failures += _credential_failures(profile, env)
    if findings:
        return [], failures, []
    contract = {entry["id"]: entry for entry in servers}
    rows, failed = _runtime_failures(contract, profile, runtime, args.no_api_server)
    deferred_rows, deferred_failed = _deferred_rows(contract, profile)
    failures += failed + deferred_failed + _entry_failures(args, contract, profile)
    warnings = _age_warnings(contract, args.max_age_days, _now(args.now))
    return rows + deferred_rows, failures, warnings


def _entry_failures(
    args: argparse.Namespace, contract: dict[str, dict[str, Any]], profile: ProfileMcp
) -> list[str]:
    if not profile.servers:
        return []
    if not args.settings:
        return ["the settings file is not given, so the PreToolUse entry is unchecked"]
    python, root, hash_list = _config_options(args)
    try:
        config = build_config(contract, profile, python, root, hash_list)
    except GuardError as error:
        return [f"the launch configuration cannot be built: {error}"]
    failures = _settings_failures(_read_json(args.settings), config)
    return failures + _file_failures(args.project_dir, config["files"])


def _file_failures(project_dir: str | None, files: dict[str, str]) -> list[str]:
    """Compare the generated files on disk with the texts that ``config`` prints."""
    if project_dir is None:
        return []
    failures = []
    for rel, text in sorted(files.items()):
        try:
            found = (Path(project_dir) / rel).read_bytes()
        except OSError:
            failures.append(f"{rel}: the generated file is missing")
            continue
        if hashlib.sha256(found).digest() != hashlib.sha256(text.encode()).digest():
            failures.append(f"{rel}: differs from the file that config prints")
    return failures


def _cmd_verify(args: argparse.Namespace) -> int:
    lines, failures, warnings = _verify_lines(args, dict(os.environ))
    for warning in warnings:
        print(redact(warning), file=sys.stderr)
    for line in lines:
        print(redact(line))
    for failure in failures:
        print(redact(f"FAIL {failure}"))
    return 1 if failures else 0


CREDENTIAL_BOUND = "bound"


def _unavailable_reason(name: str, runtime: dict[str, Any]) -> str | None:
    info = runtime.get(name)
    if not isinstance(info, dict):
        return "the runtime reports no such server"
    if info.get("credential") != CREDENTIAL_BOUND:
        return "its credential is not bound by the network proxy (credential unset)"
    return None


def availability_of(
    profile: ProfileMcp, runtime: dict[str, Any], no_api: bool
) -> dict[str, Any]:
    """Split the declared instances into available and unavailable (degrade D21)."""
    available: list[str] = []
    unavailable: list[dict[str, str]] = []
    for name in sorted(profile.instances()):
        if no_api and name.startswith("argocd-") and not name.endswith("-local"):
            continue
        reason = _unavailable_reason(name, runtime)
        if reason is None:
            available.append(name)
        else:
            unavailable.append({"instance": name, "reason": reason})
    notes = [
        f"D21: {item['instance']} is unavailable for the session ({item['reason']});"
        " steps use the CLI path"
        for item in unavailable
    ]
    return {"available": available, "unavailable": unavailable, "degrade_notes": notes}


def _cmd_availability(args: argparse.Namespace) -> int:
    runtime = _read_json(args.runtime)
    if not isinstance(runtime, dict):
        raise GuardError("the runtime report must be an object")
    profile = load_profile_mcp(args.profile)
    result = availability_of(profile, runtime, args.no_api_server)
    print(redact(json.dumps(result, indent=2, sort_keys=True)))
    return 0


def _add_contract(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--contract", default=str(CONTRACT_PATH))


def _add_profile(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--profile")


def _add_required_profile(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--profile", required=True)


def _add_config_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--python")
    parser.add_argument("--plugin-root")
    parser.add_argument("--hash-list", default=DEFAULT_HASH_LIST)


def _add_call(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--instance", required=True)
    parser.add_argument("--tool", required=True)
    parser.add_argument("--args")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Guard of the MCP servers.")
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate", help="check the contract")
    _add_contract(validate)
    validate.set_defaults(func=_cmd_validate)
    verify = commands.add_parser("verify", help="check pins, runtime and entry")
    for add in (_add_contract, _add_profile, _add_config_options):
        add(verify)
    verify.add_argument("--runtime")
    verify.add_argument("--settings")
    verify.add_argument("--project-dir", help="check the generated files under it")
    verify.add_argument("--host-version")
    verify.add_argument("--no-api-server", action="store_true")
    verify.add_argument("--max-age-days", type=int)
    verify.add_argument("--now")
    verify.set_defaults(func=_cmd_verify)
    avail = commands.add_parser("availability", help="mark unbound servers unavailable")
    _add_required_profile(avail)
    avail.add_argument("--runtime", required=True)
    avail.add_argument("--no-api-server", action="store_true")
    avail.set_defaults(func=_cmd_availability)
    check = commands.add_parser("check", help="decide one call")
    for add in (_add_contract, _add_required_profile, _add_call):
        add(check)
    check.add_argument("--kubeconfig")
    check.set_defaults(func=_cmd_check)
    hook = commands.add_parser("hook", help="decide one PreToolUse payload")
    for add in (_add_contract, _add_required_profile):
        add(hook)
    hook.add_argument("--log", default=LOG_PATH)
    hook.add_argument("--run-id")
    hook.set_defaults(func=_cmd_hook)
    config = commands.add_parser("config", help="print the launch configuration")
    for add in (_add_contract, _add_profile, _add_config_options):
        add(config)
    config.set_defaults(func=_cmd_config)
    log = commands.add_parser("log", help="append one line to the call log")
    for add in (_add_contract, _add_call):
        add(log)
    log.add_argument("--verdict", required=True, choices=("allowed", "denied"))
    log.add_argument(
        "--reason", default="", help="ignored: the decision gives the reason"
    )
    log.add_argument("--log", default=LOG_PATH)
    log.add_argument("--run-id")
    log.set_defaults(func=_cmd_log)
    summary = commands.add_parser("summary", help="summarise the call log")
    summary.add_argument("--log", default=LOG_PATH)
    summary.set_defaults(func=_cmd_summary)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except GuardError as error:
        print(redact(f"ERROR: {error}"), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
