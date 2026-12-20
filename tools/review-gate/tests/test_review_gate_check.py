"""Tests for shared/review-gate/skill/scripts/review_gate_check.py."""

from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "shared/review-gate/skill/scripts/review_gate_check.py"
SPEC = importlib.util.spec_from_file_location("review_gate_check", SCRIPT)
gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gate)

HEAD = "0123456789abcdef0123456789abcdef01234567"


def reviewer(role: str) -> dict:
    agent, model = gate.ROUTING[role]
    rev = {
        "role": role,
        "agent": agent,
        "model": model,
        "session": f"subagent:{agent}",
        "commit": HEAD,
        "mode": "full",
        "verdict": "PASS",
        "summary": f"{role} ok",
        "evidence": "read the diff",
        "conditions": [],
    }
    if role == "fr-nfr":
        rev["fr_nfr"] = {
            "ready": 3,
            "partial": 1,
            "gap": 0,
            "partial_decisions": [{"id": "NFR-4", "owner": "@o", "decision": "ok"}],
        }
    return rev


def record() -> dict:
    return {
        "schema": "review-gate/v1",
        "plugin": "p",
        "target": "PR #1",
        "head_sha": HEAD,
        "round": 1,
        "reviewers": [reviewer(r) for r in gate.ROUTING],
    }


def condition(resolved=True, evidence="commit abc") -> dict:
    return {"id": "C1", "text": "do x", "resolved": resolved, "evidence": evidence}


class CliCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def write(self, data, name="rec.json") -> str:
        path = self.dir / name
        path.write_text(data if isinstance(data, str) else json.dumps(data))
        return str(path)

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = gate.main(list(argv))
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def check(self, rec, head=HEAD):
        return self.run_cli("check", "--record", self.write(rec), "--head", head)


class CheckPassTests(CliCase):
    def test_all_pass(self):
        code, out, _ = self.check(record())
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), f"REVIEW_GATE: PASS (6/6 on {HEAD[:12]})")

    def test_pass_with_resolved_condition(self):
        rec = record()
        rec["reviewers"][1]["verdict"] = "PASS WITH CONDITIONS"
        rec["reviewers"][1]["conditions"] = [condition()]
        self.assertEqual(self.check(rec)[0], 0)

    def test_model_override_with_reason(self):
        rec = record()
        rec["reviewers"][0]["model"] = "opus"
        rec["reviewers"][0]["model_override_reason"] = "fable unavailable"
        self.assertEqual(self.check(rec)[0], 0)

    def test_partial_zero_with_no_decisions(self):
        rec = record()
        rec["reviewers"][0]["fr_nfr"].update(partial=0, partial_decisions=[])
        self.assertEqual(self.check(rec)[0], 0)


class CheckFailTests(CliCase):
    def assert_fails(self, rec, role, fragment, head=HEAD):
        code, out, _ = self.check(rec, head)
        self.assertEqual(code, 1)
        self.assertIn(f"REVIEW_GATE_FAIL: {role}: ", out)
        self.assertIn(fragment, out)
        return out

    def mutate(self, role, **changes):
        rec = record()
        rev = next(r for r in rec["reviewers"] if r["role"] == role)
        rev.update(changes)
        return rec

    def test_schema(self):
        rec = record()
        rec["schema"] = "review-gate/v0"
        self.assert_fails(rec, "record", "schema must be review-gate/v1")

    def test_record_head_mismatch(self):
        rec = record()
        rec["head_sha"] = "f" * 40
        self.assert_fails(rec, "record", "head_sha does not match")

    def test_reviewer_commit_mismatch_requests_rerun(self):
        out = self.assert_fails(
            self.mutate("code", commit="f" * 40), "code", "commit does not match"
        )
        self.assertIn("REVIEW_GATE_RERUN: code", out)

    def test_missing_role(self):
        rec = record()
        rec["reviewers"] = [r for r in rec["reviewers"] if r["role"] != "qa-ops"]
        out = self.assert_fails(rec, "qa-ops", "reviewer is missing")
        self.assertIn("REVIEW_GATE_RERUN: qa-ops", out)

    def test_duplicate_role(self):
        rec = record()
        rec["reviewers"].append(copy.deepcopy(rec["reviewers"][1]))
        self.assert_fails(rec, "code", "appears more than once")

    def test_unknown_role_not_in_rerun(self):
        rec = record()
        rec["reviewers"].append({"role": "ux"})
        out = self.assert_fails(rec, "ux", "unknown reviewer role")
        self.assertNotIn("REVIEW_GATE_RERUN", out)

    def test_unknown_role_without_name(self):
        rec = record()
        rec["reviewers"].append({})
        self.assert_fails(rec, "?", "unknown reviewer role")

    def test_bad_verdict(self):
        self.assert_fails(
            self.mutate("code", verdict="pass"), "code", "verdict must be"
        )

    def test_fail_verdict(self):
        out = self.assert_fails(
            self.mutate("code", verdict="FAIL"), "code", "verdict is FAIL"
        )
        self.assertIn("REVIEW_GATE_RERUN: code", out)

    def test_conditions_needed(self):
        rec = self.mutate("code", verdict="PASS WITH CONDITIONS", conditions=[])
        self.assert_fails(rec, "code", "needs at least one condition")

    def test_conditions_not_a_list(self):
        rec = self.mutate("code", verdict="PASS WITH CONDITIONS", conditions="x")
        self.assert_fails(rec, "code", "needs at least one condition")

    def test_condition_unresolved(self):
        rec = self.mutate(
            "code",
            verdict="PASS WITH CONDITIONS",
            conditions=[condition(resolved=False)],
        )
        self.assert_fails(rec, "code", "condition C1 is unresolved")

    def test_condition_resolved_must_be_true(self):
        rec = self.mutate(
            "code",
            verdict="PASS WITH CONDITIONS",
            conditions=[condition(resolved="yes")],
        )
        self.assert_fails(rec, "code", "unresolved")

    def test_condition_without_evidence(self):
        rec = self.mutate(
            "code",
            verdict="PASS WITH CONDITIONS",
            conditions=[condition(evidence=" ")],
        )
        self.assert_fails(rec, "code", "no resolution evidence")

    def test_condition_not_an_object(self):
        rec = self.mutate("code", verdict="PASS WITH CONDITIONS", conditions=["x"])
        self.assert_fails(rec, "code", "condition is not an object")

    def test_condition_without_id_labelled(self):
        cond = {"resolved": False}
        rec = self.mutate("code", verdict="PASS WITH CONDITIONS", conditions=[cond])
        self.assert_fails(rec, "code", "condition ? is unresolved")

    def test_pass_with_unresolved_condition(self):
        rec = self.mutate("code", conditions=[condition(resolved=False)])
        self.assert_fails(rec, "code", "unresolved")

    def test_pass_with_resolved_condition_without_evidence_ok(self):
        rec = self.mutate("code", conditions=[condition(evidence="")])
        self.assertEqual(self.check(rec)[0], 0)

    def test_model_mismatch(self):
        self.assert_fails(
            self.mutate("security", model="opus"), "security", "model must be fable"
        )

    def test_model_override_blank_reason(self):
        rec = self.mutate("code", model="sonnet", model_override_reason="  ")
        self.assert_fails(rec, "code", "model must be opus")

    def test_agent_mismatch(self):
        self.assert_fails(
            self.mutate("code", agent="gate-security-reviewer"),
            "code",
            "agent must be gate-code-reviewer",
        )

    def test_empty_text_fields(self):
        for key in ("session", "summary", "evidence"):
            with self.subTest(key=key):
                self.assert_fails(
                    self.mutate("qa-ops", **{key: ""}), "qa-ops", f"{key} is empty"
                )

    def test_non_string_field_counts_as_empty(self):
        self.assert_fails(self.mutate("code", summary=5), "code", "summary is empty")

    def test_fr_nfr_missing_block(self):
        rec = self.mutate("fr-nfr")
        del rec["reviewers"][0]["fr_nfr"]
        self.assert_fails(rec, "fr-nfr", "fr_nfr block is missing")

    def test_fr_nfr_gap(self):
        rec = record()
        rec["reviewers"][0]["fr_nfr"]["gap"] = 1
        self.assert_fails(rec, "fr-nfr", "fr_nfr.gap must be the integer 0")

    def test_fr_nfr_gap_bool_rejected(self):
        rec = record()
        rec["reviewers"][0]["fr_nfr"]["gap"] = False
        self.assert_fails(rec, "fr-nfr", "fr_nfr.gap")

    def test_fr_nfr_gap_missing(self):
        rec = record()
        del rec["reviewers"][0]["fr_nfr"]["gap"]
        self.assert_fails(rec, "fr-nfr", "fr_nfr.gap")

    def test_fr_nfr_partial_count(self):
        rec = record()
        rec["reviewers"][0]["fr_nfr"]["partial"] = 2
        self.assert_fails(rec, "fr-nfr", "fr_nfr.partial must equal")

    def test_fr_nfr_partial_not_int(self):
        rec = record()
        rec["reviewers"][0]["fr_nfr"]["partial"] = "1"
        self.assert_fails(rec, "fr-nfr", "fr_nfr.partial must equal")

    def test_fr_nfr_decisions_not_list(self):
        rec = record()
        rec["reviewers"][0]["fr_nfr"]["partial_decisions"] = None
        self.assert_fails(rec, "fr-nfr", "fr_nfr.partial must equal")

    def test_fr_nfr_decision_fields(self):
        rec = record()
        rec["reviewers"][0]["fr_nfr"]["partial_decisions"] = [
            {"id": "NFR-4", "owner": "", "decision": " "}
        ]
        out = self.assert_fails(rec, "fr-nfr", "partial decision lacks owner")
        self.assertIn("partial decision lacks decision", out)

    def test_fr_nfr_decision_not_object(self):
        rec = record()
        rec["reviewers"][0]["fr_nfr"]["partial_decisions"] = ["x"]
        self.assert_fails(rec, "fr-nfr", "partial decision is not an object")

    def test_fr_nfr_block_only_for_fr_nfr_role(self):
        rec = self.mutate("code", fr_nfr={"gap": 9})
        self.assertEqual(self.check(rec)[0], 0)

    def test_multiple_roles_listed_in_rerun_order(self):
        rec = self.mutate("security", verdict="FAIL")
        rec["reviewers"][1]["verdict"] = "FAIL"
        out = self.check(rec)[1]
        self.assertIn("REVIEW_GATE_RERUN: code,security", out)

    def test_head_argument_mismatch(self):
        code, out, _ = self.check(record(), head="f" * 40)
        self.assertEqual(code, 1)
        self.assertIn("head_sha does not match", out)
        self.assertIn("REVIEW_GATE_RERUN: fr-nfr,code,security", out)


class ErrorTests(CliCase):
    def test_missing_file(self):
        code, out, err = self.run_cli(
            "check", "--record", str(self.dir / "nope.json"), "--head", HEAD
        )
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("REVIEW_GATE_ERROR: cannot read record", err)

    def test_invalid_json(self):
        code, _, err = self.run_cli(
            "check", "--record", self.write("{nope"), "--head", HEAD
        )
        self.assertEqual(code, 2)
        self.assertIn("not valid JSON", err)

    def test_not_an_object(self):
        code, _, err = self.run_cli("render", "--record", self.write("[1]"))
        self.assertEqual(code, 2)
        self.assertIn("must be a JSON object", err)

    def test_reviewers_not_a_list(self):
        code, _, err = self.run_cli(
            "check", "--record", self.write({"reviewers": 1}), "--head", HEAD
        )
        self.assertEqual(code, 2)
        self.assertIn("'reviewers' must be a list of objects", err)

    def test_reviewer_not_an_object(self):
        code, _, err = self.run_cli(
            "check", "--record", self.write({"reviewers": ["x"]}), "--head", HEAD
        )
        self.assertEqual(code, 2)
        self.assertIn("list of objects", err)

    def test_bad_arguments(self):
        for argv in (["check", "--record", "x"], ["bogus"], []):
            with self.subTest(argv=argv):
                code, _, err = self.run_cli(*argv)
                self.assertEqual(code, 2)
                self.assertIn("REVIEW_GATE_ERROR:", err)


class RenderTests(CliCase):
    def render(self, rec):
        code, out, _ = self.run_cli("render", "--record", self.write(rec))
        self.assertEqual(code, 0)
        return out.splitlines()

    def test_table_shape(self):
        lines = self.render(record())
        self.assertEqual(
            lines[0],
            "| Reviewer | Agent | Model | Session | Commit | Verdict | Summary |",
        )
        self.assertEqual(lines[1], "| " + " | ".join(["---"] * 7) + " |")
        self.assertEqual(len(lines), 8)
        self.assertIn("| fr-nfr | gate-fr-nfr-reviewer | fable |", lines[2])
        self.assertIn(f"| {HEAD[:12]} | PASS | fr-nfr ok |", lines[2])
        self.assertNotIn(HEAD, lines[2])

    def test_pipes_and_newlines_escaped(self):
        rec = record()
        rec["reviewers"][1]["summary"] = "a | b\nc"
        rec["reviewers"][1]["session"] = None
        row = self.render(rec)[3]
        self.assertTrue(row.endswith("| a \\| b c |"))
        self.assertIn("|  |", row)

    def test_security_details_never_rendered(self):
        rec = record()
        sec = rec["reviewers"][2]
        sec["summary"] = "1 open, 2 re-verified fixed"
        sec["evidence"] = "SQLi in handler.py:42 payload ' OR 1=1"
        sec["verdict"] = "PASS WITH CONDITIONS"
        sec["conditions"] = [
            {"id": "C1", "text": "rotate leaked key", "resolved": True, "evidence": "x"}
        ]
        sec["findings"] = [{"id": "F1", "failure": "secret in log"}]
        text = "\n".join(self.render(rec))
        for leaked in ("SQLi", "handler.py", "OR 1=1", "rotate", "secret in log"):
            self.assertNotIn(leaked, text)
        self.assertIn("1 open, 2 re-verified fixed", text)

    def test_render_missing_commit(self):
        rec = record()
        del rec["reviewers"][0]["commit"]
        self.assertEqual(len(self.render(rec)), 8)


class ExecutableTests(unittest.TestCase):
    def test_script_is_executable_with_shebang(self):
        self.assertTrue(SCRIPT.stat().st_mode & 0o111)
        self.assertTrue(SCRIPT.read_text().startswith("#!/usr/bin/env python3"))

    def test_runs_as_main_script(self):
        import runpy

        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                saved = sys.argv
                sys.argv = [str(SCRIPT), "render", "--record", "/nonexistent.json"]
                try:
                    runpy.run_path(str(SCRIPT), run_name="__main__")
                finally:
                    sys.argv = saved
        self.assertEqual(ctx.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
