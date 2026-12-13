#!/usr/bin/env python3
"""Entry script of the Kubernetes flow (Story 1.13: ``generate-profile``).

No 0.1.0 command, agent or skill calls this script, and ``devops.py`` imports none
of the modules it uses (ADR-36, ADR-39). Story 2.6 adds the guarded ``tool``,
``exec`` and ``preflight`` routes to the same file.

``generate-profile --repo DIR`` reads the repository through ``discovery.py``
(text only, Make is never run) and prints the version 2 profile on standard output
(FR-8):

* ``--report`` prints the discovery report as JSON instead;
* ``--slug owner/name`` sets ``project.repo`` (default: the GitHub ``origin`` URL of
  ``.git/config``, else ``example/<directory name>``);
* ``--write`` writes ``.claude/devops-sdlc.yml`` atomically, leaves an identical file
  untouched and refuses to replace a different one unless ``--force`` is given. The
  file ``.claude/settings.json`` is never written.

The profile is checked with ``validate_profile`` before anything is printed or
written, and the same repository always gives the same bytes (NFR-20).

Exit codes: 0 done, 1 the profile is invalid (for example no target was found) or
an existing profile would be replaced without ``--force``, 2 usage error or an
unreadable repository.
"""

from __future__ import annotations

import argparse
import json
import os
import stat
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import discovery  # noqa: E402
import miniyaml  # noqa: E402
import validate_profile  # noqa: E402

__all__ = ["generate_profile", "main"]


PUBLIC_MODE = 0o644


def _mode_of(path: Path) -> int:
    """Return the mode of an existing profile, or the public default."""
    return stat.S_IMODE(path.stat().st_mode) if path.is_file() else PUBLIC_MODE


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = _mode_of(path)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".profile-")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise


def generate_profile(repo: str | Path, slug: str | None = None) -> str:
    """Return the YAML profile of ``repo``; raise ``ProfileError`` when invalid."""
    report = discovery.discover(repo)
    name, repository = discovery.project_identity(repo, slug)
    profile = discovery.build_profile(report, name, repository)
    findings = validate_profile.validate(profile, repo)
    if findings:
        raise validate_profile.ProfileError(findings)
    return miniyaml.dumps(profile)


def _store(repo: Path, text: str, force: bool) -> int:
    target = repo / validate_profile.PROFILE_PATH
    for link in (target.parent, target):
        if link.is_symlink():
            print(f"error: {link} is a symlink", file=sys.stderr)
            return 2
    if target.is_file():
        if target.read_text(encoding="utf-8") == text:
            print(f"UNCHANGED: {validate_profile.PROFILE_PATH}")
            return 0
        if not force:
            print(
                f"EXISTS: {validate_profile.PROFILE_PATH} differs; use --force",
                file=sys.stderr,
            )
            return 1
    _write_atomic(target, text)
    print(f"WROTE: {validate_profile.PROFILE_PATH}")
    return 0


def _run(args: argparse.Namespace) -> int:
    repo = Path(args.repo)
    if args.report:
        print(json.dumps(discovery.discover(repo), indent=2, sort_keys=True))
        return 0
    try:
        text = generate_profile(repo, args.slug)
    except validate_profile.ProfileError as error:
        for key, reason in error.findings:
            print(f"VIOLATION: {key}: {reason}", file=sys.stderr)
        return 1
    if args.write:
        return _store(repo, text, args.force)
    sys.stdout.write(text)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Kubernetes flow entry script.")
    commands = parser.add_subparsers(dest="command", required=True)
    generate = commands.add_parser("generate-profile", help="propose a v2 profile")
    generate.add_argument("--repo", required=True, help="repository root")
    generate.add_argument("--slug", help="owner/name of the repository")
    generate.add_argument("--report", action="store_true", help="print the discovery")
    generate.add_argument("--write", action="store_true", help="write the profile")
    generate.add_argument("--force", action="store_true", help="replace a profile")
    args = parser.parse_args(argv)
    try:
        return _run(args)
    except discovery.DiscoveryError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except OSError as error:
        print(f"error: {error.strerror}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
