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

Component pins (Story 8.9, FR-45): the names also cover system_upgrade_controller,
cloudflared, valkey, kafka and seaweedfs (the local S3 store). The relay choice is a
decision record, not a version: the registry lists it under ``records`` as
``{"relay_choice": {"path": "<repo relative path>"}}`` and the run reports
``RECORD: relay_choice=<path>`` without writing a pin. With ``--root DIR`` the
record file must exist below DIR (a symlink that leaves DIR is refused) and hold
a ``Status: accepted`` line, otherwise the run
is refused; without it the run prints ``NOT CHECKED: record <name>`` and the check
belongs to ``component_catalog.py select``. A name the script does not know exits 2
naming it.

``--change-date YYYY-MM-DD`` is required whenever the registry holds a candidate pin
(a usage error, exit 2, otherwise), so the 14-day rule cannot be skipped: a candidate
whose resolution date is less than 14 days before the change date is refused and the
message records that date. A candidate that names an ``oci://`` ``chart`` needs a
``digest`` (``sha256:`` and 64 hex characters) or ``"presync_digest_check": true``,
otherwise it is refused. ``latest`` and floating ranges are rejected by the profile
validation, as before. A refusal writes nothing.

Usage: ``pin_versions.py --profile FILE --registry FILE|URL [--allow-network]
--change-date YYYY-MM-DD [--root DIR]``

Exit codes: 0 pinned, 1 a finding (a refused candidate, the result does not
validate, or the registry is malformed), 2 usage error, an unknown name, unreadable
input or a network read requested without ``--allow-network``.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import miniyaml  # noqa: E402
import validate_profile  # noqa: E402

__all__ = ["PINNED_TOOLS", "RECORD_NAMES", "PinError", "main", "pin", "refusals"]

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
    "system_upgrade_controller",
    "cloudflared",
    "valkey",
    "kafka",
    "seaweedfs",
)
RECORD_NAMES = ("relay_choice",)
MIN_AGE_DAYS = 14
_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
UNVERIFIED = "unverified"
FETCH_TIMEOUT_SECONDS = 30
LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")


class PinError(ValueError):
    """The registry or the profile cannot be read or is malformed."""


class RegistryError(PinError):
    """The registry was read but is malformed (a finding, exit 1)."""


class UnknownNameError(PinError):
    """The registry names a tool or record the script does not resolve (exit 2)."""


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
    records = registry.get("records", {})
    if not isinstance(records, dict):
        raise RegistryError("registry records must be a mapping")
    unknown = sorted(set(registry["tools"]) - set(PINNED_TOOLS))
    unknown += sorted(set(records) - set(RECORD_NAMES))
    if unknown:
        raise UnknownNameError(f"registry names unknown tools: {', '.join(unknown)}")
    for name, entry in registry["tools"].items():
        if not isinstance(entry, dict) or "version" not in entry:
            raise RegistryError(f"registry entry {name} needs a version")
    for name, record in records.items():
        if not _record_path(record):
            raise RegistryError(f"registry record {name} needs a repository path")


def _record_path(record: Any) -> bool:
    path = record.get("path") if isinstance(record, dict) else None
    if not isinstance(path, str) or not path or path.startswith("/"):
        return False
    return ".." not in path.split("/") and "\\" not in path


def _parse_date(value: Any) -> date | None:
    if not isinstance(value, str) or _DAY.fullmatch(value) is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _digest_declared(tool: dict[str, Any]) -> bool:
    digest = tool.get("digest")
    if isinstance(digest, str) and _DIGEST.fullmatch(digest):
        return True
    return tool.get("presync_digest_check") is True


def _too_young(
    name: str, tool: dict[str, Any], resolved: Any, change: date
) -> str | None:
    day = _parse_date(tool.get("date", resolved))
    if day is None:
        return f"{name}: no valid resolution date to apply the {MIN_AGE_DAYS}-day rule"
    if day <= change - timedelta(days=MIN_AGE_DAYS):
        return None
    age = (change - day).days
    if age < 0:
        return (
            f"{name} {tool['version']}: resolved {day.isoformat()}, after the change "
            f"date {change.isoformat()}, minimum age {MIN_AGE_DAYS} days"
        )
    return (
        f"{name} {tool['version']}: resolved {day.isoformat()}, {age} days before "
        f"{change.isoformat()}, minimum {MIN_AGE_DAYS}"
    )


def refusals(registry: dict[str, Any], change: date | None) -> list[str]:
    """Return one line per candidate that the pin rules refuse."""
    found: list[str] = []
    for name in PINNED_TOOLS:
        tool = registry["tools"].get(name)
        if tool is None:
            continue
        chart = tool.get("chart")
        if isinstance(chart, str) and chart.startswith("oci://"):
            if not _digest_declared(tool):
                found.append(
                    f"{name}: OCI chart pin needs a digest or the PreSync digest check"
                )
        young = (
            None
            if change is None
            else _too_young(name, tool, registry.get("date"), change)
        )
        if young is not None:
            found.append(young)
    return found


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


_ACCEPTED = re.compile(r"^\s*Status:\s*accepted\s*$", re.I | re.M)


def _record_refusals(registry: dict[str, Any], root: str | None) -> list[str]:
    """Records whose file is missing or not accepted below ``root``."""
    if root is None:
        return []
    out = []
    for name, record in sorted(registry.get("records", {}).items()):
        try:
            found = (Path(root) / record["path"]).resolve()
            if not found.is_relative_to(Path(root).resolve()):
                out.append(f"record {name}: {record['path']} leaves --root")
                continue
            text = found.read_text(encoding="utf-8")
        except (OSError, ValueError):
            out.append(f"record {name}: {record['path']} cannot be read")
        else:
            if not _ACCEPTED.search(text):
                out.append(f"record {name}: {record['path']} is not Status: accepted")
    return out


def _run(args: argparse.Namespace) -> tuple[int, list[str]]:
    path = Path(args.profile)
    registry = load_registry(args.registry, args.allow_network)
    if registry["tools"] and args.change_date is None:
        raise PinError(
            "--change-date is required when the registry holds a candidate pin"
        )
    refused = refusals(registry, args.change_date)
    refused += _record_refusals(registry, args.root)
    if refused:
        return 1, [f"REFUSED: {line}" for line in refused]
    pinned, missing = pin(_read_profile(path), registry)
    findings = validate_profile.validate(pinned)
    if findings:
        return 1, [f"VIOLATION: {key}: {reason}" for key, reason in findings]
    _write_atomic(path, miniyaml.dumps(pinned))
    lines = [f"UNVERIFIED: {name}" for name in missing]
    for name, record in registry.get("records", {}).items():
        lines.append(f"RECORD: {name}={record['path']}")
        if args.root is None:
            lines.append(f"NOT CHECKED: record {name} (no --root)")
    return 0, [*lines, f"PINNED: {path}"]


def _change_date(text: str) -> date:
    parsed = _parse_date(text)
    if parsed is None:
        raise argparse.ArgumentTypeError("must be a date as YYYY-MM-DD")
    return parsed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pin tool versions in the profile.")
    parser.add_argument("--profile", required=True, help="version 2 profile to update")
    parser.add_argument("--registry", required=True, help="registry JSON file or URL")
    parser.add_argument("--allow-network", action="store_true")
    parser.add_argument(
        "--change-date",
        type=_change_date,
        help="change date (YYYY-MM-DD) of the 14-day rule; required with candidates",
    )
    parser.add_argument(
        "--root", help="repository root: check that each record is Status: accepted"
    )
    args = parser.parse_args(argv)
    try:
        code, lines = _run(args)
    except (NetworkRefusedError, UnknownNameError) as error:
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
