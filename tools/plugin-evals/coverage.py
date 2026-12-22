#!/usr/bin/env python3
"""Report which cases each plugin still lacks, and reject broken ones.

Exit 1 on a rule violation (duplicate or misplaced names, tags, exempt.json,
deps.json). Missing cases are listed but only fail with --strict, because the
check is advisory until every plugin has its suite.
"""

from __future__ import annotations

import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import _coverage_rules as rules  # noqa: E402
from _cases import EvalError, load_plugins  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[2]


def parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=pathlib.Path, default=ROOT)
    parser.add_argument("--plugin", action="append")
    parser.add_argument("--strict", action="store_true", help="fail on missing cases")
    parser.add_argument("--verbose", action="store_true", help="list every gap")
    return parser.parse_args(argv)


def _print_missing(plugin_name: str, missing: dict, verbose: bool) -> None:
    for group in rules.GROUPS:
        gaps = missing[group]
        if not gaps:
            print(f"{plugin_name}: {group}: complete")
            continue
        shown = gaps if verbose else gaps[:3]
        more = "" if len(shown) == len(gaps) else f" (+{len(gaps) - len(shown)})"
        print(f"{plugin_name}: {group}: missing {', '.join(shown)}{more}")


def main(argv: list[str] | None = None) -> int:
    args = parse(argv)
    failures: list[str] = []
    gaps = False
    try:
        for plugin in load_plugins(args.root.resolve(), args.plugin):
            failures += rules.errors(plugin)
            for warning in rules.warnings(plugin):
                print(f"WARNING: {warning}")
            missing = rules.missing(plugin)
            gaps = gaps or any(missing.values())
            _print_missing(plugin.name, missing, args.verbose)
    except EvalError as exc:
        failures.append(str(exc))
    for failure in failures:
        print(f"ERROR: {failure}", file=sys.stderr)
    return 1 if failures or (args.strict and gaps) else 0


if __name__ == "__main__":
    sys.exit(main())
