"""Exercise the migration lint over fixtures and edge inputs."""

from __future__ import annotations

import importlib
import io
import json
import runpy
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "migration_lint.py"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "migrations"
sys.path.insert(0, str(SCRIPT.parent))
lint = importlib.import_module("migration_lint")


def run_cli(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = lint.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def rules(name, release="3", *extra):
    code, out, _ = run_cli("check", str(FIXTURES / name), "--release", release, *extra)
    return code, sorted({f["rule"] for f in json.loads(out)["findings"]}), out


class FixtureTests(unittest.TestCase):
    def test_good_directory_passes(self):
        code, found, out = rules("good", "5")
        self.assertEqual((code, found), (0, []))
        self.assertEqual(json.loads(out)["status"], "pass")

    def test_expand_statements_are_blocking(self):
        code, found, out = rules("bad-expand")
        self.assertEqual(code, 1)
        self.assertEqual(found, ["expand-drop", "expand-not-null", "expand-rename"])
        self.assertIn("DROP COLUMN", out)

    def test_contract_in_same_release_fails(self):
        code, found, _ = rules("same-release")
        self.assertEqual((code, found), (1, ["contract-same-release"]))

    def test_contract_in_later_release_passes(self):
        self.assertEqual(rules("later-release", "5")[:2], (0, []))

    def test_removed_field_without_deprecation_fails(self):
        code, found, out = rules("no-deprecation", "5")
        self.assertEqual((code, found), (1, ["n-n1-deprecation"]))
        self.assertIn("legacy_name", out)

    def test_postgres_mode_flags_and_passes(self):
        self.assertEqual(rules("pg-good", "3", "--postgres")[:2], (0, []))
        code, found, _ = rules("pg-bad", "3", "--postgres")
        self.assertEqual(code, 1)
        self.assertEqual(
            found,
            [
                "pg-constraint-not-valid",
                "pg-index-concurrently",
                "pg-lock-timeout",
                "pg-pooler-session",
            ],
        )

    def test_split_compliant_postgres_files_pass(self):
        files = sorted(p.name for p in (FIXTURES / "pg-good").glob("*.sql"))
        self.assertEqual(files, ["001_expand.sql", "002_expand_index.sql"])

    def test_findings_carry_original_text_and_line(self):
        _, out, _ = run_cli("check", str(FIXTURES / "bad-expand"), "--release", "3")
        item = next(
            f for f in json.loads(out)["findings"] if f["rule"] == "expand-drop"
        )
        self.assertRegex(item["statement"], r"[a-z]")
        self.assertGreaterEqual(item["line"], 3)

    def test_postgres_rules_are_off_by_default(self):
        self.assertEqual(rules("pg-bad")[:2], (0, []))


class CoreTests(unittest.TestCase):
    def test_header_problems(self):
        found = lint.check(
            {"a.sql": "SELECT 1;", "b.sql": "-- phase: expand\n"}, None, 3, False
        )
        self.assertEqual(
            sorted(f["rule"] for f in found),
            ["header-phase", "header-release", "header-release"],
        )

    def test_release_ahead(self):
        text = "-- phase: migrate\n-- release: 9\nSELECT 1;"
        found = lint.check({"a.sql": text}, None, 3, False)
        self.assertEqual([f["rule"] for f in found], ["release-ahead"])

    def test_contract_without_known_expand(self):
        text = "-- phase: contract\n-- release: 4\n-- expands: nope.sql\n"
        found = lint.check({"c.sql": text}, None, 5, False)
        self.assertEqual([f["rule"] for f in found], ["contract-expands"])

    def test_contract_with_unnumbered_expand(self):
        files = {
            "e.sql": "-- phase: expand\n-- release: x\n",
            "c.sql": "-- phase: contract\n-- release: 4\n-- expands: e.sql\n",
        }
        rule_set = {f["rule"] for f in lint.check(files, None, 5, False)}
        self.assertEqual(rule_set, {"header-release", "contract-same-release"})

    def test_contract_without_release_names_no_expand(self):
        files = {
            "e.sql": "-- phase: expand\n-- release: 1\n",
            "c.sql": "-- phase: contract\n-- expands: e.sql\n",
        }
        rule_set = {f["rule"] for f in lint.check(files, None, 5, False)}
        self.assertEqual(rule_set, {"header-release", "contract-expands"})

    def test_contract_names_an_earlier_release_by_number(self):
        head = "-- phase: contract\n-- release: 4\n-- expands: %s\n"
        for target, rules in (("2", []), ("4", ["contract-same-release"]), ("0", [])):
            found = lint.check({"c.sql": head % target}, None, 5, False)
            self.assertEqual([f["rule"] for f in found], rules, target)
        found = lint.check({"c.sql": head % "x2"}, None, 5, False)
        self.assertEqual([f["rule"] for f in found], ["contract-expands"])

    def test_comments_do_not_trigger_rules(self):
        text = (
            "-- phase: expand\n-- release: 3\n"
            "/* DROP TABLE x; */\nSELECT 1; -- RENAME\n"
        )
        self.assertEqual(lint.check({"a.sql": text}, None, 3, False), [])

    def test_create_table_not_null_is_additive(self):
        text = "-- phase: expand\n-- release: 3\nCREATE TABLE t (a INT NOT NULL);"
        self.assertEqual(lint.check({"a.sql": text}, None, 3, False), [])

    def test_table_orders_and_ignores_noise(self):
        table = (
            "Intro\n| Field | Action | Release |\n| --- | --- | --- |\n"
            "| `f` | deprecate | 4 |\n| `f` | remove | 4 |\n"
            "| g | remove | x |\n| h | remove | 2 |\n"
        )
        found = lint.lint_table(table)
        self.assertEqual(sorted(f["statement"] for f in found), ["f", "g", "h"])

    def test_session_rules_each_flagged(self):
        for sql in (
            "SET x = 1",
            "LISTEN ch",
            "PREPARE p AS SELECT 1",
            "DISCARD ALL",
            "CREATE TEMP TABLE t (a INT)",
            "SELECT PG_ADVISORY_LOCK(1)",
        ):
            self.assertTrue(lint.session_rules(sql), sql)
        self.assertFalse(lint.session_rules("SET LOCAL x = 1"))

    def test_lock_timeout_not_required_without_alter(self):
        text = "-- phase: expand\n-- release: 3\nCREATE TABLE t (a INT);"
        self.assertEqual(lint.check({"a.sql": text}, None, 3, True), [])

    def test_lock_timeout_session_form_is_flagged_by_both_rules(self):
        text = (
            "-- phase: expand\n-- release: 3\n"
            "SET lock_timeout = 1;\nALTER TABLE t ADD COLUMN a INT;"
        )
        found = lint.check({"a.sql": text}, None, 3, True)
        self.assertEqual(
            sorted(f["rule"] for f in found), ["pg-lock-timeout", "pg-pooler-session"]
        )


def lint_sql(sql, phase="expand", postgres=False):
    text = f"-- phase: {phase}\n-- release: 3\n{sql}"
    return sorted({f["rule"] for f in lint.check({"a.sql": text}, None, 3, postgres)})


class SafeDropTests(unittest.TestCase):
    def test_relaxing_drops_are_expand_safe(self):
        for sql in (
            "ALTER TABLE t ALTER COLUMN a DROP DEFAULT;",
            "ALTER TABLE t ALTER a DROP NOT NULL;",
            "ALTER TABLE t ALTER COLUMN a DROP NOT NULL, ALTER COLUMN b DROP DEFAULT;",
        ):
            self.assertEqual(
                lint_sql("SET LOCAL lock_timeout = '2s';" + sql, postgres=True), []
            )

    def test_other_drops_stay_blocked(self):
        for sql in (
            "ALTER TABLE t DROP COLUMN a;",
            "ALTER TABLE t ALTER COLUMN a DROP NOT NULL, DROP COLUMN b;",
            "ALTER TABLE t DROP CONSTRAINT c;",
            "DROP TABLE t;",
        ):
            self.assertEqual(lint_sql(sql), ["expand-drop"], sql)


class HardeningTests(unittest.TestCase):
    def test_headers_come_from_the_leading_comment_block_only(self):
        text = "-- phase: migrate\n-- release: 3\nSELECT 1;\n-- release: 1\n"
        self.assertEqual(lint.headers(text), {"phase": "migrate", "release": "3"})
        self.assertEqual(
            lint.headers("-- release: 3\n\n-- release: 1\n-- phase: expand\n"),
            {"release": "3", "phase": "expand"},
        )
        self.assertEqual(lint.headers("SELECT 1;\n-- release: 1\n"), {})
        found = lint.check({"a.sql": text}, None, 2, False)
        self.assertIn("release-ahead", {f["rule"] for f in found})

    def test_comment_text_in_a_dollar_quote_is_data(self):
        sql = "COMMENT ON COLUMN t.c IS $$ we DROP this later $$;"
        self.assertEqual(lint_sql(sql), [])
        code = "DO $$ BEGIN DROP TABLE t; END $$;"
        self.assertIn("expand-drop", lint_sql(code))
        func = (
            "CREATE OR REPLACE FUNCTION f() RETURNS int AS "
            "$$ SELECT 1; DROP TABLE t; $$;"
        )
        self.assertIn("expand-drop", lint_sql(func))

    def test_pooler_session_functions(self):
        for sql in (
            "SELECT pg_advisory_lock_shared(1)",
            "SELECT pg_try_advisory_lock_shared(1)",
            "SELECT set_config('a.b', 'c', false)",
        ):
            self.assertTrue(lint.session_rules(lint.statements(sql)[0]), sql)
        self.assertFalse(
            lint.session_rules(lint.statements("SELECT set_config('a', 'b', true)")[0])
        )


class ClauseTests(unittest.TestCase):
    def test_check_is_not_null_not_valid_passes(self):
        sql = (
            "SET LOCAL lock_timeout = '2s';\n"
            "ALTER TABLE users ADD CONSTRAINT email_nn "
            "CHECK (email IS NOT NULL) NOT VALID;"
        )
        self.assertEqual(lint_sql(sql, postgres=True), [])

    def test_one_default_does_not_mask_another_clause(self):
        sql = "ALTER TABLE t ADD COLUMN a int DEFAULT 0, ADD COLUMN b int NOT NULL;"
        self.assertEqual(lint_sql(sql), ["expand-not-null"])

    def test_set_not_null_and_defaulted_columns(self):
        self.assertEqual(
            lint_sql("ALTER TABLE t ALTER COLUMN c SET NOT NULL;"), ["expand-not-null"]
        )
        ok = (
            "ALTER TABLE t ADD COLUMN a int NOT NULL DEFAULT 0, "
            "ADD COLUMN n numeric(5, 2);"
        )
        self.assertEqual(lint_sql(ok), [])

    def test_commas_inside_parentheses_do_not_split_clauses(self):
        self.assertEqual(
            lint.alter_clauses(
                "ALTER TABLE t ADD COLUMN a numeric(5, 2) NOT NULL, DROP b"
            ),
            ["ALTER TABLE t ADD COLUMN a numeric(5, 2) NOT NULL", "DROP b"],
        )
        self.assertEqual(lint.alter_clauses("A (B))"), ["A (B))"])
        self.assertEqual(lint._outer("a (b (c)) d)"), "a  d)")


class LiteralTests(unittest.TestCase):
    def test_comment_marker_inside_a_string_hides_nothing(self):
        found = lint_sql("ALTER TABLE x ADD COLUMN a text DEFAULT '--'; DROP TABLE y;")
        self.assertEqual(found, ["expand-drop"])

    def test_semicolon_inside_a_string_does_not_split(self):
        self.assertEqual(
            lint.statements("ALTER TABLE x ADD a text DEFAULT 'a;b';"),
            ["ALTER TABLE X ADD A TEXT DEFAULT ''"],
        )

    def test_dollar_quoted_body_does_not_split_the_statement(self):
        sql = (
            "CREATE FUNCTION f() RETURNS void AS $fn$ BEGIN SELECT 1; END; "
            "$fn$ LANGUAGE plpgsql;"
        )
        self.assertEqual(lint_sql(sql), [])
        self.assertEqual(lint_sql("SELECT $1, $$ SELECT 2 $$;"), [])
        self.assertEqual(
            lint_sql(sql.replace("SELECT 1", "DROP TABLE y")), ["expand-drop"]
        )
        self.assertEqual(lint_sql("SELECT $$ DROP TABLE y $$;", "migrate"), [])

    def test_unterminated_dollar_tag_is_plain_text(self):
        self.assertEqual(lint_sql("DROP TABLE a$$b;"), ["expand-drop"])
        self.assertEqual(lint_sql("SELECT a$x$ DROP;"), ["expand-drop"])
        self.assertEqual(
            lint_sql("SELECT $x$ never closed; DROP TABLE t;"), ["expand-drop"]
        )

    def test_quoted_identifier_and_escape_strings(self):
        self.assertEqual(lint_sql('ALTER TABLE "drop" ADD COLUMN a int;'), [])
        self.assertEqual(lint_sql("SELECT E'it\\'s; DROP';"), [])
        self.assertEqual(
            lint_sql("SELECT 'it''s -- x'; DROP TABLE t;"), ["expand-drop"]
        )

    def test_nested_block_comments(self):
        self.assertEqual(lint_sql("/* a /* b */ DROP TABLE t; */ SELECT 1;"), [])

    def test_unterminated_text_is_a_blocking_finding(self):
        for sql in ("SELECT 'open;\nDROP TABLE t;", 'SELECT "open;', "/* open DROP"):
            self.assertEqual(lint_sql(sql), ["sql-unterminated"], sql)
        with self.assertRaises(lint.SqlSyntaxError):
            lint.statements("SELECT '")


class PostgresRuleTests(unittest.TestCase):
    def test_index_without_concurrently_is_flagged_in_every_phase(self):
        for phase in lint.PHASES:
            found = lint_sql("CREATE INDEX i ON t (a);", phase, postgres=True)
            self.assertIn("pg-index-concurrently", found, phase)
            ok = lint_sql("CREATE INDEX CONCURRENTLY i ON t (a);", phase, postgres=True)
            self.assertNotIn("pg-index-concurrently", ok, phase)

    def test_transaction_scoped_set_is_not_session_level(self):
        for sql in (
            "SET TRANSACTION ISOLATION LEVEL SERIALIZABLE",
            "SET CONSTRAINTS ALL DEFERRED",
            "SET LOCAL x = 1",
        ):
            self.assertFalse(lint.session_rules(sql), sql)
        self.assertTrue(
            lint.session_rules("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
        )

    def test_only_set_local_satisfies_the_lock_timeout_rule(self):
        self.assertTrue(lint.lock_timeout_set(["SET LOCAL LOCK_TIMEOUT = ''"]))
        self.assertFalse(lint.lock_timeout_set(["SET LOCK_TIMEOUT = ''"]))


class BodyAndHeaderTests(unittest.TestCase):
    def test_body_finding_keeps_its_line(self):
        sql = (
            "-- phase: expand\n-- release: 1\nCREATE FUNCTION f() RETURNS void AS $$\n"
        )
        sql += "BEGIN\n  SELECT 1;\n  DROP TABLE z;\nEND;\n$$ LANGUAGE plpgsql;\n"
        found = lint.check({"a.sql": sql}, None, 1, False)
        self.assertEqual([(f["rule"], f["line"]) for f in found], [("expand-drop", 6)])
        self.assertEqual(lint.dollar_bodies("DO $$ x $$;"), [(" x ", 0)])

    def test_inline_references_is_flagged_in_postgres_mode(self):
        flagged = "ALTER TABLE t ADD COLUMN y INT REFERENCES u (id)"
        self.assertIn("pg-constraint-not-valid", lint_sql(flagged + ";", postgres=True))
        plain = "ALTER TABLE t ADD COLUMN y INT, ADD COLUMN z INT;"
        self.assertNotIn("pg-constraint-not-valid", lint_sql(plain, postgres=True))
        self.assertNotIn("pg-constraint-not-valid", lint_sql(flagged + ";"))

    def test_header_keys_and_phase_ignore_case(self):
        head = lint.headers("-- PHASE: Expand\n-- Release: 7\n-- EXPANDS: A.sql\n")
        self.assertEqual(head, {"phase": "expand", "release": "7", "expands": "A.sql"})


class TableTests(unittest.TestCase):
    def test_columns_are_read_by_header_name(self):
        table = "| Action | Release | Field |\n|:--|--:|---|\n| remove | 5 | x |\n"
        found = lint.lint_table(table)
        self.assertEqual([f["statement"] for f in found], ["x"])
        self.assertEqual(found[0]["rule"], "n-n1-deprecation")
        ok = "| Action | Field | Release |\n| --- | --- | --- |\n"
        ok += "| deprecate | x | 3 |\n| remove | x | 5 |\n"
        self.assertEqual(lint.lint_table(ok), [])

    def test_table_without_the_columns_is_blocking(self):
        for text in (
            "",
            "no table here\n",
            "| a | b | c |\n| - | - | - |\n| remove | x | 5 |\n",
        ):
            found = lint.lint_table(text)
            self.assertEqual([f["rule"] for f in found], ["n-n1-table"], text)

    def test_unknown_action_and_short_rows_are_blocking(self):
        table = (
            "| Field | Action | Release |\n| --- | --- | --- |\n"
            "| x | removed | 5 |\n| y |\n"
        )
        found = lint.lint_table(table)
        self.assertEqual([f["statement"] for f in found], ["x", "y"])
        self.assertEqual({f["rule"] for f in found}, {"n-n1-table"})

    def test_header_only_table_passes(self):
        self.assertEqual(
            lint.lint_table("| Field | Action | Release |\n| --- | --- | --- |\n"), []
        )


class CliTests(unittest.TestCase):
    def test_missing_directory_exits_2(self):
        code, _, err = run_cli("check", "/nonexistent-dir", "--release", "1")
        self.assertEqual(code, 2)
        self.assertIn("not a directory", err)

    def test_unreadable_input_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "a.sql").write_bytes(b"\xff\xfe\x00")
            code, _, err = run_cli("check", tmp, "--release", "1")
        self.assertEqual(code, 2)
        self.assertIn("UnicodeDecodeError", err)

    def test_usage_errors_exit_2_and_help_exits_0(self):
        with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            self.assertEqual(lint.main(["check"]), 2)
            self.assertEqual(lint.main(["--help"]), 0)

    def test_empty_directory_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(run_cli("check", tmp, "--release", "1")[0], 0)

    def test_entrypoint(self):
        with patch.object(
            sys, "argv", ["x", "check", str(FIXTURES / "good"), "--release", "5"]
        ):
            with redirect_stdout(io.StringIO()):
                with self.assertRaises(SystemExit) as stop:
                    runpy.run_path(str(SCRIPT), run_name="__main__")
        self.assertEqual(stop.exception.code, 0)


if __name__ == "__main__":
    unittest.main()


class ExtraRuleTests(unittest.TestCase):
    def test_expand_truncate_and_type_change(self):
        self.assertEqual(lint_sql("TRUNCATE orders;"), ["expand-truncate"])
        self.assertEqual(
            lint_sql("ALTER TABLE t ALTER COLUMN a TYPE bigint;"), ["expand-alter-type"]
        )
        self.assertEqual(
            lint_sql("ALTER TABLE t ALTER a SET DATA TYPE text;"), ["expand-alter-type"]
        )
        self.assertEqual(lint_sql("TRUNCATE orders;", "migrate"), [])

    def test_postgres_index_changes_need_concurrently(self):
        for sql in (
            "DROP INDEX i;",
            "REINDEX INDEX i;",
            "ALTER TABLE t ADD CONSTRAINT u UNIQUE (a);",
            "ALTER TABLE t ADD PRIMARY KEY (a);",
        ):
            found = lint_sql(sql, "migrate", True)
            self.assertEqual(found, ["pg-index-concurrently"], sql)
        for sql in (
            "DROP INDEX CONCURRENTLY i;",
            "REINDEX INDEX CONCURRENTLY i;",
            "ALTER TABLE t ADD CONSTRAINT u UNIQUE USING INDEX i;",
        ):
            self.assertEqual(lint_sql(sql, "migrate", True), [], sql)

    def test_concurrently_with_set_local_or_begin_is_flagged(self):
        sql = "SET LOCAL lock_timeout = '2s';\nCREATE INDEX CONCURRENTLY i ON t (a);"
        self.assertEqual(lint_sql(sql, "expand", True), ["pg-concurrently-transaction"])
        sql = "BEGIN;\nDROP INDEX CONCURRENTLY i;"
        self.assertEqual(
            lint_sql(sql, "migrate", True), ["pg-concurrently-transaction"]
        )
        self.assertEqual(lint_sql("BEGIN;\nSELECT 1;", "migrate", True), [])
        self.assertEqual(
            lint_sql("CREATE INDEX CONCURRENTLY i ON t (a);", "migrate", True), []
        )
