"""GitHub marker-comment adapter shared by the state, result and gate comments.

The only place that starts the ``gh`` process for issue comments. Every call
takes an injectable runner so unit tests pass a fake. Errors are raised, never
swallowed, so a caller can record a degrade note (NFR-18). Posting needs the
explicit network flag (NFR-13) and every posted body is redacted first (NFR-4).
"""

from __future__ import annotations

import json
import re
import subprocess  # nosec B404
from collections.abc import Callable
from typing import Any

from redaction import redact

EXIT_CONFLICT = 3
EXIT_REFUSED = 2
DEFAULT_TIMEOUT = 60
_REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")

# A runner receives the argument vector after ``gh`` and an optional stdin text
# and returns stdout; it raises GhError on any failure.
Runner = Callable[[list[str], str | None], str]


class GhError(RuntimeError):
    """A gh call failed or returned something that is not the expected JSON."""


class ConflictError(GhError):
    """The comment changed since it was read; CLIs map this to exit 3."""


class NetworkRefusedError(GhError):
    """Posting was requested without the network flag; CLIs map this to exit 2."""


def default_runner(args: list[str], stdin: str | None = None) -> str:
    """Run ``gh`` by argument vector, never through a shell."""
    try:
        result = subprocess.run(
            ["gh", *args],
            input=stdin,
            capture_output=True,
            text=True,
            check=False,
            timeout=DEFAULT_TIMEOUT,
        )  # nosec B603 B607
    except (OSError, subprocess.TimeoutExpired) as error:
        raise GhError(f"gh could not run: {error}") from error
    if result.returncode != 0:
        detail = redact(result.stderr.strip())
        raise GhError(f"gh exited {result.returncode}: {detail}")
    return result.stdout


def _json(text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError as error:
        raise GhError(f"gh returned malformed JSON: {error}") from error


def current_login(runner: Runner = default_runner) -> str:
    """Return the login of the posting identity."""
    login = runner(["api", "user", "--jq", ".login"], None).strip()
    if not login:
        raise GhError("gh returned an empty login")
    return login


def _comment(raw: Any) -> dict[str, Any]:
    keys = ("id", "body", "updated_at")
    if not isinstance(raw, dict) or any(key not in raw for key in keys):
        raise GhError("gh returned a comment without id, body or updated_at")
    user = raw.get("user")
    login = user.get("login") if isinstance(user, dict) else None
    return {
        "id": raw["id"],
        "body": raw["body"],
        "updated_at": raw["updated_at"],
        "author": login,
    }


def _check_repo(repo: str) -> None:
    """Refuse a value that could change the API route, such as ``o/r/../../x``."""
    if not _REPO.fullmatch(repo) or ".." in repo.split("/"):
        raise GhError(f"repository must look like owner/name, got {repo!r}")


def list_comments(
    repo: str, issue: int, runner: Runner = default_runner
) -> list[dict[str, Any]]:
    """Return every comment of an issue or pull request, oldest first."""
    _check_repo(repo)
    pages = _json(
        runner(
            [
                "api",
                "--paginate",
                "--slurp",
                f"repos/{repo}/issues/{int(issue)}/comments",
            ],
            None,
        )
    )
    if not isinstance(pages, list) or not all(isinstance(p, list) for p in pages):
        raise GhError("gh returned comments in an unexpected shape")
    return [_comment(raw) for page in pages for raw in page]


def find(
    repo: str,
    issue: int,
    marker: str,
    author: str,
    runner: Runner = default_runner,
) -> dict[str, Any] | None:
    """Return the oldest comment by ``author`` that contains ``marker``."""
    for comment in list_comments(repo, issue, runner):
        if comment["author"] == author and marker in comment["body"]:
            return comment
    return None


def prepare_body(body: str, marker: str) -> str:
    """Redact a body and make sure the marker survives at its start."""
    text = redact(body)
    return text if marker in text else f"{marker}\n{text}"


def upsert(
    repo: str,
    issue: int,
    marker: str,
    author: str,
    body: str,
    *,
    expected_updated_at: str | None = None,
    allow_network: bool = False,
    runner: Runner = default_runner,
) -> dict[str, Any]:
    """Create the marker comment or edit it, checking ``updated_at`` first.

    Returns the stored comment plus ``created``. A comment that already holds the
    prepared body is returned as it is, with no write. With ``expected_updated_at``
    a comment edited by someone else, or deleted, raises ConflictError and
    nothing is written.
    """
    if not allow_network:
        raise NetworkRefusedError("posting a comment requires --allow-network")
    _check_repo(repo)
    text = prepare_body(body, marker)
    existing = find(repo, issue, marker, author, runner)
    payload = json.dumps({"body": text})
    if existing is None:
        if expected_updated_at is not None:
            raise ConflictError("the marker comment no longer exists")
        route = ["-X", "POST", f"repos/{repo}/issues/{int(issue)}/comments"]
        created = True
    else:
        if (
            expected_updated_at is not None
            and existing["updated_at"] != expected_updated_at
        ):
            raise ConflictError(
                f"comment {existing['id']} was edited at {existing['updated_at']}, "
                f"expected {expected_updated_at}"
            )
        if existing["body"] == text:
            return {**existing, "created": False}
        route = ["-X", "PATCH", f"repos/{repo}/issues/comments/{existing['id']}"]
        created = False
    stored = _comment(_json(runner(["api", *route, "--input", "-"], payload)))
    stored["created"] = created
    if created:
        stored = _reconcile(repo, issue, marker, author, text, stored, runner)
    return stored


def _reconcile(
    repo: str,
    issue: int,
    marker: str,
    author: str,
    text: str,
    stored: dict[str, Any],
    runner: Runner,
) -> dict[str, Any]:
    """Keep one marker comment when two writers both saw none and both created one.

    The oldest comment wins in every writer, so the writers agree without a lock:
    a writer whose comment is not the oldest deletes it and writes its body into the
    oldest one.
    """
    winner = find(repo, issue, marker, author, runner)
    if winner is None or winner["id"] == stored["id"]:
        return stored
    comments = f"repos/{repo}/issues/comments"
    runner(["api", "-X", "DELETE", f"{comments}/{stored['id']}"], None)
    edited = _comment(
        _json(
            runner(
                ["api", "-X", "PATCH", f"{comments}/{winner['id']}", "--input", "-"],
                json.dumps({"body": text}),
            )
        )
    )
    edited["created"] = False
    return edited
