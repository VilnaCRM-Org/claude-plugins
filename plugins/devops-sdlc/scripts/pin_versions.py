#!/usr/bin/env python3
"""Pin exact tool and chart versions into the profile ``versions`` block (FR-37).

The registry is a JSON file (or, with ``--allow-network``, an http(s) URL that
serves the same JSON)::

    {"date": "YYYY-MM-DD",
     "tools": {"helm": {"version": "4.0.0", "source": "https://..."},
               "trivy": {"version": "0.60.0", "source": "research", "verified": false}}}

For each tool of ``PINNED_TOOLS`` the script writes ``version``, ``date`` (the
entry date, else the registry date) and ``source`` into ``versions.<tool>``. An
entry with ``"verified": false`` is written with the source ``unverified``. A
tool the registry does not mention is left out of the block, any earlier entry
of it is kept, it is listed as ``UNVERIFIED: <tool>`` and it is recorded in the
profile key ``versions_unverified`` so the mark survives the run. Tool entries of the
profile that are not in ``PINNED_TOOLS`` are never touched.

Nothing depends on the clock or the environment, the profile is written with
``miniyaml.dumps`` after ``validate_profile.validate`` accepted it, so a second
run on the same input leaves the same bytes. A floating range or ``latest`` in
the registry makes the validation fail and nothing is written.

Usage: ``pin_versions.py --profile FILE --registry FILE|URL [--allow-network]``

Exit codes: 0 pinned, 1 a finding (the result does not validate, or the registry
is malformed), 2 usage error, unreadable input or a network read requested
without ``--allow-network``.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import miniyaml  # noqa: E402
import validate_profile  # noqa: E402

__all__ = ["PINNED_TOOLS", "PinError", "main", "pin"]

PINNED_TOOLS = (
    "argo_cd",
    "argo_rollouts",
    "argo_rollouts_gateway_api_plugin",
    "helm",
    "tilt",
    "k3d",
    "policy_controller",
    "cosign",
    "trivy",
    "kubeconform",
    "kube_linter",
    "victoriametrics",
    "victorialogs",
    "vector",
    "cert_manager",
    "sealed_secrets",
    "go_feature_flag",
    "cloudnativepg",
    "pulumi",
    "kubernetes",
)
UNVERIFIED = "unverified"
FETCH_TIMEOUT_SECONDS = 30
LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")


class PinError(ValueError):
    """The registry or the profile cannot be read or is malformed."""


class RegistryError(PinError):
    """The registry was read but is malformed (a finding, exit 1)."""


class NetworkRefusedError(PinError):
    """A network read was requested without ``--allow-network``."""


def _is_url(location: str) -> bool:
    return location.startswith(("http://", "https://"))


def _fetch(url: str) -> str:
    """Read a registry over http(s); plain http only for a loopback host."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" and parts.hostname not in LOOPBACK_HOSTS:
        raise PinError("a network registry must use https")
    try:
        with urllib.request.urlopen(  # nosec B310
            url, timeout=FETCH_TIMEOUT_SECONDS
        ) as response:
            return response.read().decode("utf-8")
    except (OSError, ValueError) as exc:
        reason = getattr(exc, "reason", None) or str(exc)
        raise PinError(f"cannot read registry {url}: {reason}") from exc


def _read_registry_text(location: str, allow_network: bool) -> str:
    if _is_url(location):
        if not allow_network:
            raise NetworkRefusedError(
                "resolving from the network requires --allow-network"
            )
        return _fetch(location)
    try:
        return Path(location).read_text(encoding="utf-8")
    except OSError as exc:
        raise PinError(f"cannot read registry {location}: {exc.strerror}") from exc


def load_registry(location: str, allow_network: bool = False) -> dict[str, Any]:
    """Return the parsed registry, or raise ``PinError``."""
    text = _read_registry_text(location, allow_network)
    try:
        registry = json.loads(text)
    except ValueError as exc:
        raise RegistryError(f"registry is not JSON: {exc}") from exc
    _check_registry(registry)
    return registry


def _check_registry(registry: Any) -> None:
    if not isinstance(registry, dict) or not isinstance(registry.get("tools"), dict):
        raise RegistryError("registry must be an object with a tools mapping")
    unknown = sorted(set(registry["tools"]) - set(PINNED_TOOLS))
    if unknown:
        raise RegistryError(f"registry names unknown tools: {', '.join(unknown)}")
    for name, entry in registry["tools"].items():
        if not isinstance(entry, dict) or "version" not in entry:
            raise RegistryError(f"registry entry {name} needs a version")


def _entry(name: str, tool: dict[str, Any], registry_date: Any) -> dict[str, Any]:
    verified = tool.get("verified", True) is not False
    source = tool.get("source", "registry") if verified else UNVERIFIED
    return {
        "version": tool["version"],
        "date": tool.get("date", registry_date),
        "source": source,
    }


def pin(profile: Any, registry: dict[str, Any]) -> tuple[dict, list[str]]:
    """Return the profile with the pinned block and the tools left unresolved."""
    if not isinstance(profile, dict):
        raise PinError("profile must be a mapping")
    versions = profile.get("versions")
    block = dict(versions) if isinstance(versions, dict) else {}
    missing: list[str] = []
    for name in PINNED_TOOLS:
        tool = registry["tools"].get(name)
        if tool is None:
            missing.append(name)
        else:
            block[name] = _entry(name, tool, registry.get("date"))
    result = dict(profile)
    result["versions"] = block
    result.pop("versions_unverified", None)
    if missing:
        result["versions_unverified"] = list(missing)
    return result, missing


def _write_atomic(path: Path, text: str) -> None:
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".pin-")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise


def _read_profile(path: Path) -> Any:
    try:
        return miniyaml.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        reason = getattr(exc, "strerror", None) or str(exc)
        raise PinError(f"cannot read profile {path}: {reason}") from exc


def _run(args: argparse.Namespace) -> tuple[int, list[str]]:
    path = Path(args.profile)
    registry = load_registry(args.registry, args.allow_network)
    pinned, missing = pin(_read_profile(path), registry)
    findings = validate_profile.validate(pinned)
    if findings:
        return 1, [f"VIOLATION: {key}: {reason}" for key, reason in findings]
    _write_atomic(path, miniyaml.dumps(pinned))
    lines = [f"UNVERIFIED: {name}" for name in missing]
    return 0, [*lines, f"PINNED: {path}"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pin tool versions in the profile.")
    parser.add_argument("--profile", required=True, help="version 2 profile to update")
    parser.add_argument("--registry", required=True, help="registry JSON file or URL")
    parser.add_argument("--allow-network", action="store_true")
    args = parser.parse_args(argv)
    try:
        code, lines = _run(args)
    except NetworkRefusedError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except RegistryError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except PinError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except OSError as error:
        print(f"error: cannot write {args.profile}: {error.strerror}", file=sys.stderr)
        return 2
    for line in lines:
        print(line, file=sys.stderr if code else sys.stdout)
    return code


if __name__ == "__main__":
    sys.exit(main())
