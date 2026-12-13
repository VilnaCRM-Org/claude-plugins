#!/usr/bin/env python3
"""Read-only observability client (Story 2.7, FR-26).

A GET-only client for the VictoriaMetrics, VictoriaLogs, Alertmanager and Argo CD
read endpoints named in the profile ``observability.endpoints.<env>``. It refuses
any method but GET, any host the profile does not name, any redirect and any
credential carried in the URL. The optional read token is read from the
environment variable named by ``observability.token_env``, is sent only as a
bearer header and is never printed or written (NFR-4). A request needs the explicit
network flag (NFR-13).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import miniyaml  # noqa: E402
from redaction import redact  # noqa: E402

PROFILE_PATH = ".claude/devops-sdlc.yml"
EVIDENCE_DIR = "target/do-sdlc/observe"
TIMEOUT_SECONDS = 30
MAX_BYTES = 1_048_576
LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")
# A query name that looks like a credential is refused (no token in the URL).
_SECRET_QUERY = re.compile(
    r"(?i)(token|secret|password|passwd|api[_-]?key|apikey|auth|credential|"
    r"access[_-]?key|signature|sig)"
)
_BAD_PATH = re.compile(r"[\s\x00-\x1f\x7f\\]")
_REDACTED = "[REDACTED]"

# An opener receives the prepared request and the timeout and returns a response
# with ``status``, ``read`` and the context manager protocol.
Opener = Callable[[urllib.request.Request, float], Any]


class ObserveError(RuntimeError):
    """The request was refused before any connection; CLIs map this to exit 2."""


class FetchError(RuntimeError):
    """The request was sent but failed or returned a failure status (exit 1)."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args: Any, **_kwargs: Any) -> None:
        return None


def default_opener(request: urllib.request.Request, timeout: float) -> Any:
    """Open one request: no redirect, and no proxy for a loopback host."""
    handlers: list[Any] = [_NoRedirect()]
    if urllib.parse.urlsplit(request.full_url).hostname in LOOPBACK_HOSTS:
        handlers.append(urllib.request.ProxyHandler({}))
    return urllib.request.build_opener(*handlers).open(  # nosec B310
        request, timeout=timeout
    )


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _secure(parts: urllib.parse.SplitResult) -> bool:
    if not parts.hostname:
        return False
    return parts.scheme == "https" or (
        parts.scheme == "http" and parts.hostname in LOOPBACK_HOSTS
    )


def _validated_base(endpoint: str, base: Any) -> str:
    if not isinstance(base, str) or not base:
        raise ObserveError(f"endpoint {endpoint} is not named in the profile")
    parts = urllib.parse.urlsplit(base)
    if not _secure(parts):
        raise ObserveError(f"endpoint {endpoint} must be an https URL")
    if parts.username is not None or parts.password is not None:
        raise ObserveError(f"endpoint {endpoint} must not carry credentials")
    if parts.query or parts.fragment:
        raise ObserveError(f"endpoint {endpoint} must be a bare base URL")
    return base.rstrip("/")


def _base_url(profile: Any, env: str, endpoint: str) -> str:
    observability = _mapping(_mapping(profile).get("observability"))
    endpoints = _mapping(_mapping(observability.get("endpoints")).get(env))
    return _validated_base(endpoint, endpoints.get(endpoint))


def _decoded_forms(text: str) -> list[str]:
    """The text and every percent-decoded form of it (a nested encoding too)."""
    forms = [text]
    for _ in range(4):
        forms.append(urllib.parse.unquote(forms[-1].replace("+", " ")))
    return forms


def _holds_credential(
    parts: urllib.parse.SplitResult, path: str, token: str | None
) -> bool:
    """True when a name looks like a credential or the token is in the URL at all."""
    names = [name for name, _ in urllib.parse.parse_qsl(parts.query, True)]
    names.append(parts.path)
    if any(_SECRET_QUERY.search(name) for name in names):
        return True
    return bool(token) and any(token in form for form in _decoded_forms(path))


def _checked_path(path: str, token: str | None = None) -> str:
    if not path.startswith("/") or path.startswith("//") or _BAD_PATH.search(path):
        raise ObserveError("the path must start with a single / and hold no space")
    parts = urllib.parse.urlsplit(path)
    if parts.fragment:
        raise ObserveError("the path must not carry a fragment")
    if _holds_credential(parts, path, token):
        raise ObserveError("a token or credential must not be placed in the URL")
    return path


def _token(profile: Any, environ: Mapping[str, str]) -> str | None:
    name = _mapping(_mapping(profile).get("observability")).get("token_env")
    if name is None:
        return None
    if not isinstance(name, str) or not name:
        raise ObserveError("observability.token_env must name an environment variable")
    value = environ.get(name, "")
    if not value or re.search(r"[\r\n\x00]", value):
        raise ObserveError(f"environment variable {name} is unset or malformed")
    return value


def _scrub(text: str, token: str | None) -> str:
    if token:
        text = text.replace(token, _REDACTED)
    return redact(text)


def _scrub_value(value: Any, token: str | None) -> Any:
    """Scrub every decoded string (and key) of a parsed JSON value."""
    if isinstance(value, str):
        return _scrub(value, token)
    if isinstance(value, list):
        return [_scrub_value(item, token) for item in value]
    if isinstance(value, dict):
        return {_scrub(k, token): _scrub_value(v, token) for k, v in value.items()}
    return value


def _body(raw: bytes, token: str | None) -> Any:
    text = _scrub(raw.decode("utf-8", errors="replace"), token)
    try:
        # JSON decoding can restore text that the escaped form hid, so the
        # decoded strings are scrubbed again.
        return _scrub_value(json.loads(text), token)
    except ValueError:
        return {"text": text}


def _write_evidence(directory: str, record: dict[str, Any]) -> str:
    text = json.dumps(record, indent=2, sort_keys=True) + "\n"
    digest = hashlib.sha256(f"{time.time_ns()}{text}".encode()).hexdigest()[:16]
    target = Path(directory)
    target.mkdir(parents=True, exist_ok=True)
    path = target / f"observe-{digest}.json"
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(text)
    return str(path)


def _send(request: urllib.request.Request, opener: Opener) -> tuple[int, bytes]:
    try:
        with opener(request, TIMEOUT_SECONDS) as response:
            return int(response.status), response.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as error:
        if 300 <= error.code < 400:
            raise ObserveError("a redirect is refused") from error
        raise FetchError(f"the endpoint answered HTTP {error.code}") from error
    except (OSError, ValueError) as error:
        raise FetchError(f"the request failed: {error}") from error


def query(
    profile: Any,
    env: str,
    endpoint: str,
    path: str,
    *,
    allow_network: bool = False,
    method: str = "GET",
    environ: Mapping[str, str] | None = None,
    opener: Opener = default_opener,
    evidence_dir: str | None = None,
) -> dict[str, Any]:
    """Perform one GET and return the redacted result record."""
    if method != "GET":
        raise ObserveError("only GET is allowed")
    if not allow_network:
        raise ObserveError("querying an endpoint requires --allow-network")
    base = _base_url(profile, env, endpoint)
    token = _token(profile, os.environ if environ is None else environ)
    url = base + _checked_path(path, token)
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers, method="GET")
    status, raw = _send(request, opener)
    if len(raw) > MAX_BYTES:
        raise FetchError("the response is larger than the 1 MiB limit")
    record: dict[str, Any] = {
        "env": env,
        "endpoint": endpoint,
        "method": "GET",
        "url": _scrub(url, token),
        "authenticated": token is not None,
        "status": status,
        "response": _body(raw, token),
    }
    if evidence_dir is not None:
        record["evidence"] = _write_evidence(evidence_dir, record)
    return record


def _load_profile(path: str) -> Any:
    try:
        return miniyaml.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, miniyaml.YamlError) as error:
        raise ObserveError(f"cannot read profile {path}: {error}") from error


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Read-only observability client.")
    commands = parser.add_subparsers(dest="command", required=True)
    sub = commands.add_parser("query", help="perform one GET")
    sub.add_argument("--env", required=True)
    sub.add_argument("--endpoint", required=True)
    sub.add_argument("--path", required=True)
    sub.add_argument("--profile", default=PROFILE_PATH)
    sub.add_argument("--evidence-dir", default=EVIDENCE_DIR)
    sub.add_argument("--allow-network", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        record = query(
            _load_profile(args.profile),
            args.env,
            args.endpoint,
            args.path,
            allow_network=args.allow_network,
            evidence_dir=args.evidence_dir,
        )
    except ObserveError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except (FetchError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(json.dumps(record, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
