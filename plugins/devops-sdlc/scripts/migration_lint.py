#!/usr/bin/env python3
"""Lint expand, migrate and contract database files and the N/N-1 contract table.

Directory layout read by ``check``:

* ``*.sql`` files, each starting with header comments ``-- phase: expand|migrate|
  contract`` and ``-- release: <integer>``; a contract file also names its expand
  file with ``-- expands: <file name>``, or, when the expand file shipped in an earlier
  release and is no longer in the directory, with ``-- expands: <release number>``
  of that earlier release.
* An optional ``n-n1-table.md`` with a Markdown table whose columns are
  ``Field | Action | Release`` and whose actions are ``add``, ``deprecate`` or
  ``remove``.

Header keys and the phase value are matched without regard to case.

Expand files may run ``ALTER COLUMN ... DROP DEFAULT`` and ``DROP NOT NULL``: both
relax a constraint and the previous release keeps working. Every other ``DROP`` is
destructive and blocks an expand file.

The checker is offline: it reads files and prints one JSON object.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

TABLE_NAME = "n-n1-table.md"
PHASES = ("expand", "migrate", "contract")
HEADER = re.compile(
    r"^--\s*(phase|release|expands)\s*:\s*(\S.*?)\s*$", re.M | re.IGNORECASE
)
CODE_BODY = re.compile(r"^(DO|CREATE (OR REPLACE )?(FUNCTION|PROCEDURE))\b")
DOLLAR_TAG = re.compile(r"\$(?:[A-Za-z_][A-Za-z0-9_]*)?\$")
COLUMNS = ("field", "action", "release")
SAFE_DROP = re.compile(r"\bALTER (?:COLUMN )?\S+ DROP (?:DEFAULT|NOT NULL)\b")
ACTIONS = ("add", "deprecate", "remove")
SEPARATOR_CELL = re.compile(r":?-+:?")
SESSION_RULES = (
    (
        re.compile(r"^SET (?!LOCAL\b|TRANSACTION\b|CONSTRAINTS\b)"),
        "session-level SET",
    ),
    (re.compile(r"^LISTEN\b"), "LISTEN"),
    (re.compile(r"^PREPARE\b"), "PREPARE"),
    (re.compile(r"^DISCARD\b"), "DISCARD"),
    (re.compile(r"^CREATE (GLOBAL |LOCAL )?TEMP(ORARY)? "), "temporary table"),
    (re.compile(r"PG_(TRY_)?ADVISORY_LOCK(_SHARED)?\("), "session advisory lock"),
    (
        re.compile(r"\bSET_CONFIG\([^()]*,\s*FALSE\s*\)"),
        "session-level set_config",
    ),
)


def finding(
    file: str, rule: str, statement: str, message: str, line: int = 0
) -> dict[str, Any]:
    """One blocking finding; ``line`` is 1-based, 0 when no line applies."""
    return dict(
        file=file, rule=rule, statement=statement[:120], message=message, line=line
    )


class SqlSyntaxError(ValueError):
    """A literal, quoted identifier or comment that never closes."""


def _closing_quote(text: str, start: int, escapes: bool) -> int:
    """Index after the quote opened at ``start``; doubled quotes stay inside."""
    quote = text[start]
    pos = start + 1
    while pos < len(text):
        if escapes and text[pos] == "\\":
            pos += 2
        elif text[pos] != quote:
            pos += 1
        elif text[pos + 1 : pos + 2] == quote:
            pos += 2
        else:
            return pos + 1
    raise SqlSyntaxError(f"unterminated {quote} quoted text")


def _block_comment_end(text: str, start: int) -> int:
    """Index after the (nestable) block comment opened at ``start``."""
    depth = 0
    pos = start
    while pos < len(text):
        pair = text[pos : pos + 2]
        if pair in ("/*", "*/"):
            depth += 1 if pair == "/*" else -1
            pos += 2
            if depth == 0:
                return pos
        else:
            pos += 1
    raise SqlSyntaxError("unterminated block comment")


def _dollar_end(text: str, start: int) -> int | None:
    """Index after a ``$tag$ ... $tag$`` body, or None when not a dollar quote."""
    opening = DOLLAR_TAG.match(text, start)
    if opening is None or (start and text[start - 1].isalnum()):
        return None
    close = text.find(opening.group(), opening.end())
    return None if close < 0 else close + len(opening.group())


def _skip_literal(text: str, pos: int) -> tuple[int, str] | None:
    """(end index, replacement) when a literal, identifier or comment starts here."""
    char = text[pos]
    if char == "'":
        escapes = (
            text[pos - 1 : pos] in ("e", "E") and not text[pos - 2 : pos - 1].isalnum()
        )
        return _closing_quote(text, pos, escapes), "''"
    if char == '"':
        return _closing_quote(text, pos, False), '"_"'
    if char == "$":
        end = _dollar_end(text, pos)
        return None if end is None else (end, "''")
    if text.startswith("--", pos):
        end = text.find("\n", pos)
        return (len(text) if end < 0 else end), " "
    if text.startswith("/*", pos):
        return _block_comment_end(text, pos), " "
    return None


def _neutralise(text: str) -> tuple[str, list[int]]:
    """The text with literals, identifiers and comments blanked out.

    The second value maps each output character to its index in ``text``.
    """
    out: list[str] = []
    origin: list[int] = []
    pos = 0
    while pos < len(text):
        skipped = _skip_literal(text, pos)
        replacement = text[pos] if skipped is None else skipped[1]
        out.append(replacement)
        origin.extend([pos] * len(replacement))
        pos = pos + 1 if skipped is None else skipped[0]
    return "".join(out), origin


def _runs_code(text: str, start: int, pos: int) -> bool:
    """Whether the statement that began at ``start`` runs its ``$$`` body as code."""
    head = " ".join(_neutralise(text[start:pos])[0].split()).upper()
    return CODE_BODY.match(head) is not None


def dollar_bodies(text: str) -> list[tuple[str, int]]:
    """The inner text of every code body (DO, function, procedure) that rules see.

    Each body comes with the 0-based line offset of its first character in ``text``.

    A dollar-quoted string of any other statement, such as a comment text, is data.
    """
    bodies: list[tuple[str, int]] = []
    pos = 0
    begin = 0
    while pos < len(text):
        skipped = _skip_literal(text, pos)
        tag = DOLLAR_TAG.match(text, pos) if text[pos] == "$" else None
        if skipped is not None and tag is not None and skipped[1] == "''":
            width = len(tag.group())
            if _runs_code(text, begin, pos):
                inner = pos + width
                bodies.append(
                    (text[inner : skipped[0] - width], text.count("\n", 0, inner))
                )
        if skipped is None and text[pos] == ";":
            begin = pos + 1
        pos = pos + 1 if skipped is None else skipped[0]
    return bodies


def source_statements(text: str) -> list[tuple[str, str, int]]:
    """Return (normalised upper-case, original text, 1-based line) per statement.

    String literals, quoted identifiers and ``$$`` bodies are replaced by
    placeholders first, so a ``--`` or ``;`` inside them neither hides nor splits a
    statement and their content never triggers a rule. Raises ``SqlSyntaxError``
    for text that never closes.
    """
    bare, origin = _neutralise(text)
    found: list[tuple[str, str, int]] = []
    start = 0
    for part in bare.split(";"):
        normal = " ".join(part.split()).upper()
        if normal:
            lead = len(part) - len(part.lstrip())
            begin = origin[start + lead]
            end = (
                origin[start + len(part)]
                if start + len(part) < len(origin)
                else len(text)
            )
            original = " ".join(text[begin:end].split())
            found.append((normal, original, text.count("\n", 0, begin) + 1))
        start += len(part) + 1
    return found


def statements(text: str) -> list[str]:
    """Return upper-cased, whitespace-normalised statements without comments."""
    return [normal for normal, _, _ in source_statements(text)]


def headers(text: str) -> dict[str, str]:
    """Header comments of the leading comment block; the first one of a key wins."""
    found: dict[str, str] = {}
    for line in text.splitlines():
        if line.strip() and not line.lstrip().startswith("--"):
            break
        match = HEADER.match(line)
        if match:
            key = match[1].lower()
            value = match[2].lower() if key == "phase" else match[2]
            found.setdefault(key, value)
    return found


def parse_release(value: str | None) -> int | None:
    if value is not None and value.isdigit():
        return int(value)
    return None


def _outer(clause: str) -> str:
    """The clause without its parenthesised groups."""
    out: list[str] = []
    depth = 0
    for char in clause:
        depth += char == "("
        if depth == 0:
            out.append(char)
        depth -= char == ")" and depth > 0
    return "".join(out)


def alter_clauses(statement: str) -> list[str]:
    """Split an ALTER statement at its top-level commas, parentheses kept whole."""
    clauses: list[str] = []
    depth = 0
    current: list[str] = []
    for char in statement:
        depth += (char == "(") - (char == ")" and depth > 0)
        if char == "," and depth == 0:
            clauses.append("".join(current).strip())
            current = []
        else:
            current.append(char)
    clauses.append("".join(current).strip())
    return clauses


def not_null_without_default(statement: str) -> bool:
    """True when a clause sets NOT NULL or adds a NOT NULL column without DEFAULT."""
    for clause in alter_clauses(statement):
        outer = _outer(clause)
        if re.search(r"\bSET NOT NULL\b", outer):
            return True
        adds = re.search(r"\bADD\b", outer) is not None
        not_null = re.search(r"(?<!\bIS )\bNOT NULL\b", outer) is not None
        if adds and not_null and re.search(r"\bDEFAULT\b", outer) is None:
            return True
    return False


def destructive_drop(statement: str) -> bool:
    """True when a statement drops something other than a default or a NOT NULL."""
    if not statement.startswith("ALTER "):
        return re.search(r"\bDROP\b", statement) is not None
    return any(
        re.search(r"\bDROP\b", SAFE_DROP.sub(" ", clause)) is not None
        for clause in alter_clauses(statement)
    )


def expand_rules(statement: str) -> list[tuple[str, str]]:
    """Return (rule, message) pairs for a statement of an expand file."""
    found = []
    if destructive_drop(statement):
        found.append(("expand-drop", "DROP is destructive in an expand release"))
    if re.search(r"\bRENAME\b", statement):
        found.append(("expand-rename", "RENAME breaks the previous release"))
    if statement.startswith("ALTER ") and not_null_without_default(statement):
        found.append(("expand-not-null", "NOT NULL without a default"))
    if statement.startswith("TRUNCATE "):
        found.append(
            ("expand-truncate", "TRUNCATE is destructive in an expand release")
        )
    if re.search(r"\bALTER (COLUMN )?\S+ (SET DATA )?TYPE\b", statement):
        found.append(("expand-alter-type", "a column type change rewrites the table"))
    return found


def body_rules(statement: str) -> list[tuple[str, str]]:
    """Destructive statements found inside a dollar-quoted body of an expand file."""
    return [pair for pair in expand_rules(statement) if pair[0] != "expand-not-null"]


def postgres_index_rules(statement: str) -> list[tuple[str, str]]:
    """Index builds lock writes unless CONCURRENTLY, in every phase."""
    found = []
    if re.match(r"^CREATE (UNIQUE )?INDEX\b", statement):
        found.append(("pg-index-concurrently", "index build without CONCURRENTLY"))
    if re.match(r"^(DROP INDEX|REINDEX)\b", statement):
        found.append(("pg-index-concurrently", "index change without CONCURRENTLY"))
    if re.search(r"\bADD (CONSTRAINT \S+ )?(UNIQUE|PRIMARY KEY)\b", statement):
        if "USING INDEX" not in statement:
            found.append(("pg-index-concurrently", "unique constraint builds an index"))
    if found and re.search(r"\bCONCURRENTLY\b", statement):
        return []
    return found


def _inline_reference(statement: str) -> bool:
    """True when an ALTER clause adds a column with an inline REFERENCES."""
    return statement.startswith("ALTER ") and any(
        re.search(r"\bADD\b", _outer(clause)) is not None
        and re.search(r"\bREFERENCES\b", _outer(clause)) is not None
        for clause in alter_clauses(statement)
    )


def postgres_expand_rules(statement: str) -> list[tuple[str, str]]:
    found = []
    constraint = re.search(r"\bADD (CONSTRAINT\b.*)?(FOREIGN KEY|CHECK)\b", statement)
    if constraint and "NOT VALID" not in statement:
        found.append(("pg-constraint-not-valid", "constraint added without NOT VALID"))
    elif _inline_reference(statement):
        found.append(("pg-constraint-not-valid", "inline REFERENCES takes the FK lock"))
    return found


def session_rules(statement: str) -> list[tuple[str, str]]:
    """Statements that transaction-mode PgBouncer pooling breaks."""
    return [
        ("pg-pooler-session", f"{label} breaks transaction-mode pooling")
        for pattern, label in SESSION_RULES
        if pattern.search(statement)
    ]


def lock_timeout_set(items: list[str]) -> bool:
    return any(
        re.match(r"^SET LOCAL LOCK_TIMEOUT\b", item) is not None for item in items
    )


def statement_pairs(item: str, phase: str, postgres: bool) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    if phase == "expand":
        pairs += expand_rules(item)
    if postgres:
        pairs += postgres_index_rules(item)
        pairs += postgres_expand_rules(item) if phase == "expand" else []
        pairs += session_rules(item)
    return pairs


def concurrently_in_transaction(items: list[str]) -> bool:
    """CONCURRENTLY cannot run in a transaction, which SET LOCAL and BEGIN open."""
    concurrent = any(
        re.match(r"^(CREATE|DROP|REINDEX)\b", item)
        and re.search(r"\bCONCURRENTLY\b", item)
        for item in items
    )
    transaction = any(
        re.match(r"^(BEGIN|START TRANSACTION|SET LOCAL)\b", item) for item in items
    )
    return bool(concurrent and transaction)


def missing_lock_timeout(items: list[str]) -> bool:
    return any(item.startswith("ALTER ") for item in items) and not lock_timeout_set(
        items
    )


def lint_statements(
    name: str, phase: str, text: str, postgres: bool
) -> list[dict[str, Any]]:
    try:
        parsed = source_statements(text)
        bodies = dollar_bodies(text) if phase == "expand" else []
    except SqlSyntaxError as error:
        return [finding(name, "sql-unterminated", "", str(error))]
    items = [normal for normal, _, _ in parsed]
    found = []
    for normal, original, line in parsed:
        pairs = statement_pairs(normal, phase, postgres)
        found += [finding(name, r, original, m, line) for r, m in pairs]
    found += body_findings(name, bodies)
    return found + file_findings(name, phase, items, postgres)


def file_findings(
    name: str, phase: str, items: list[str], postgres: bool
) -> list[dict[str, Any]]:
    """Findings about the whole file, which carry the file name as statement."""
    found = []
    if postgres and concurrently_in_transaction(items):
        message = "CONCURRENTLY needs its own file without SET LOCAL or BEGIN"
        found.append(finding(name, "pg-concurrently-transaction", name, message))
    if postgres and phase == "expand" and missing_lock_timeout(items):
        message = "expand file sets no lock_timeout"
        found.append(finding(name, "pg-lock-timeout", name, message))
    return found


def body_findings(name: str, bodies: list[tuple[str, int]]) -> list[dict[str, Any]]:
    found = []
    for body, offset in bodies:
        for normal, original, line in source_statements(body):
            found += [
                finding(
                    name, rule, original, f"{message} (inside a body)", offset + line
                )
                for rule, message in body_rules(normal)
            ]
    return found


def lint_header(name: str, head: dict[str, str], release: int) -> list[dict[str, str]]:
    found = []
    if head.get("phase") not in PHASES:
        found.append(
            finding(name, "header-phase", name, "phase header missing or unknown")
        )
    value = parse_release(head.get("release"))
    if value is None:
        found.append(
            finding(name, "header-release", name, "release number not recorded")
        )
    elif value > release:
        found.append(
            finding(name, "release-ahead", name, "release is newer than --release")
        )
    return found


def lint_contract(
    name: str, head: dict[str, str], heads: dict[str, dict[str, str]]
) -> list[dict[str, str]]:
    target = head.get("expands", "")
    own = parse_release(head.get("release"))
    earlier = parse_release(target) if target not in heads else None
    expand = earlier
    if target in heads:
        expand = parse_release(heads[target].get("release"))
    if own is None or (target not in heads and earlier is None):
        return [
            finding(
                name, "contract-expands", name, "contract names no known expand file"
            )
        ]
    if expand is None or own <= expand:
        return [
            finding(
                name,
                "contract-same-release",
                name,
                "contract must ship in a later release than its expand",
            )
        ]
    return []


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _column_map(cells: list[str]) -> dict[str, int] | None:
    """Positions of the Field, Action and Release columns of a header row."""
    names = [cell.strip("`").lower() for cell in cells]
    if all(name in names for name in COLUMNS):
        return {name: names.index(name) for name in COLUMNS}
    return None


def parse_table(
    text: str,
) -> tuple[list[tuple[str, str, int | None]], list[tuple[str, str]]]:
    """Rows of the table read by header name, and (statement, message) problems."""
    rows: list[tuple[str, str, int | None]] = []
    problems: list[tuple[str, str]] = []
    columns: dict[str, int] | None = None
    for line in text.splitlines():
        if not line.lstrip().startswith("|"):
            continue
        cells = _cells(line)
        header = _column_map(cells)
        if header is not None:
            columns = header
        elif columns is not None and not all(
            SEPARATOR_CELL.fullmatch(c) for c in cells
        ):
            _read_row(cells, columns, rows, problems)
    if columns is None:
        problems.append(("", "table lacks Field, Action and Release columns"))
    return rows, problems


def _read_row(
    cells: list[str],
    columns: dict[str, int],
    rows: list[tuple[str, str, int | None]],
    problems: list[tuple[str, str]],
) -> None:
    if len(cells) <= max(columns.values()):
        problems.append((cells[0], "row has fewer cells than the header"))
        return
    field = cells[columns["field"]].strip("`")
    action = cells[columns["action"]].lower()
    if action not in ACTIONS:
        problems.append((field, f"unknown action {action!r}"))
        return
    rows.append((field, action, parse_release(cells[columns["release"]])))


def lint_table(text: str) -> list[dict[str, str]]:
    rows, problems = parse_table(text)
    found = [
        finding(TABLE_NAME, "n-n1-table", statement, message)
        for statement, message in problems
    ]
    deprecated = {
        field: release for field, action, release in rows if action == "deprecate"
    }
    for field, action, release in rows:
        if action != "remove":
            continue
        earlier = deprecated.get(field)
        if earlier is None or release is None or earlier >= release:
            found.append(
                finding(
                    TABLE_NAME,
                    "n-n1-deprecation",
                    field,
                    f"removed field {field} has no earlier deprecation row",
                )
            )
    return found


def check(
    files: dict[str, str], table: str | None, release: int, postgres: bool
) -> list[dict[str, str]]:
    """Pure core: return the blocking findings for the given file contents."""
    heads = {name: headers(text) for name, text in files.items()}
    found: list[dict[str, str]] = []
    for name in sorted(files):
        head = heads[name]
        found += lint_header(name, head, release)
        phase = head.get("phase", "")
        if phase in PHASES:
            found += lint_statements(name, phase, files[name], postgres)
        if phase == "contract":
            found += lint_contract(name, head, heads)
    if table is not None:
        found += lint_table(table)
    return found


def read_dir(directory: Path) -> tuple[dict[str, str], str | None]:
    files = {
        path.name: path.read_text(encoding="utf-8")
        for path in sorted(directory.glob("*.sql"))
    }
    table_path = directory / TABLE_NAME
    table = table_path.read_text(encoding="utf-8") if table_path.is_file() else None
    return files, table


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="migration_lint.py")
    sub = parser.add_subparsers(dest="command", required=True)
    cmd = sub.add_parser("check", help="lint a migration directory")
    cmd.add_argument("directory")
    cmd.add_argument("--release", type=int, required=True)
    cmd.add_argument("--postgres", action="store_true", help="PostgreSQL mode")
    return parser


def run(args: argparse.Namespace) -> int:
    directory = Path(args.directory)
    if not directory.is_dir():
        print(f"not a directory: {args.directory}", file=sys.stderr)
        return 2
    try:
        files, table = read_dir(directory)
    except (OSError, UnicodeDecodeError) as error:
        print(f"cannot read input: {error.__class__.__name__}", file=sys.stderr)
        return 2
    found = check(files, table, args.release, args.postgres)
    report: dict[str, Any] = dict(
        status="fail" if found else "pass", release=args.release, findings=found
    )
    print(json.dumps(report, sort_keys=True, indent=2))
    for item in found:
        print(
            f"BLOCKING {item['file']}:{item['line']}: {item['rule']}: "
            f"{item['statement']}",
            file=sys.stderr,
        )
    return 1 if found else 0


def main(argv: list[str] | None = None) -> int:
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as stop:
        return 2 if stop.code else 0
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
