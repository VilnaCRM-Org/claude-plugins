"""Tests for the result record: render, validate and post (Story 1.9)."""

from __future__ import annotations

import argparse
import contextlib
import copy
import dataclasses
import io
import json
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from datetime import date
from pathlib import Path
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[1]
ROOT = PLUGIN.parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import gh_comments as gh  # noqa: E402
import miniyaml  # noqa: E402
import result_record as rr  # noqa: E402

FIXTURES = PLUGIN / "tests" / "fixtures"
RESULTS = FIXTURES / "results"
VALID_PROFILE = FIXTURES / "profiles" / "valid.yml"
BOOT_PROFILE = RESULTS / "profiles" / "bootstrap-valid.yml"
EXPIRED_PROFILE = RESULTS / "profiles" / "bootstrap-expired.yml"
NO_SERVICE = RESULTS / "changes-no-service.json"
SERVICE = RESULTS / "changes-service.json"
CORE_SCHEMA = PLUGIN / "contract" / "result-record.core.schema.json"
ROOT_SCHEMA = ROOT / "schemas" / "sdlc-result-record.schema.json"


def load(name: str) -> dict:
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


def run(argv: list[str], **kwargs) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = rr.main(argv, **kwargs)
    return code, out.getvalue(), err.getvalue()


class FakeGithub:
    """An in-memory runner that keeps comments per issue number."""

    def __init__(self) -> None:
        self.comments: dict[int, list[dict]] = {}
        self.next_id = 1

    def __call__(self, args: list[str], stdin: str | None = None) -> str:
        if args[:2] == ["api", "user"]:
            return "bot\n"
        route = [a for a in args if a.startswith("repos/")][0]
        parts = route.split("/")
        if "--slurp" in args:
            return json.dumps([self.comments.get(int(parts[4]), [])])
        body = json.loads(stdin or "{}")["body"]
        if args[args.index("-X") + 1] == "POST":
            comment = {
                "id": self.next_id,
                "body": body,
                "updated_at": "2026-12-13T00:00:00Z",
                "user": {"login": "bot"},
            }
            self.next_id += 1
            self.comments.setdefault(int(parts[4]), []).append(comment)
            return json.dumps(comment)
        for items in self.comments.values():
            for comment in items:
                if comment["id"] == int(parts[-1]):
                    comment["body"] = body
                    return json.dumps(comment)
        raise AssertionError("unknown comment")


class FixtureTests(unittest.TestCase):
    def test_valid_fixtures_exit_zero(self) -> None:
        for name in (
            "valid-success.json",
            "valid-escalated.json",
            "valid-escalated-setup-failure.json",
            "valid-other-worker.json",
        ):
            with self.subTest(name):
                code, out, _ = run(["validate", str(RESULTS / name)])
                self.assertEqual((code, out), (0, "VALID\n"))

    def test_invalid_fixtures_exit_one_naming_the_rule(self) -> None:
        cases = {
            "invalid-extra-key.json": "core-key",
            "invalid-status-passed.json": "status",
            "invalid-escalated-no-escalation.json": "escalation-missing",
            "invalid-success-failed-gate.json": "failed-gate",
            "invalid-success-not-run-gate.json": "not-run-gate",
            "invalid-fr-nfr-not-passed.json": "fr-nfr-gate",
            "invalid-unknown-scale.json": "extension-scale",
            "invalid-secret.json": "secret-shape",
        }
        for name, rule in cases.items():
            with self.subTest(name):
                code, out, _ = run(["validate", str(RESULTS / name)])
                self.assertEqual(code, 1)
                self.assertIn(f"VIOLATION: {rule}", out)

    def test_rs_not_applicable_with_profile_and_changes(self) -> None:
        record = str(RESULTS / "valid-rs-not-applicable.json")
        base = ["validate", "--profile", str(VALID_PROFILE)]
        code, out, _ = run([*base, "--changes", str(NO_SERVICE), record])
        self.assertEqual((code, out), (0, "VALID\n"))
        code, out, _ = run([*base, "--changes", str(SERVICE), record])
        self.assertEqual(code, 1)
        self.assertIn("touches 1 service", out)
        code, out, _ = run(["validate", "--changes", str(NO_SERVICE), record])
        self.assertEqual(code, 1)
        self.assertIn("needs --profile", out)
        code, out, _ = run([*base, record])
        self.assertEqual(code, 1)
        self.assertIn("needs --profile and a diff", out)

    def test_rs_diff_comes_from_git(self) -> None:
        record = str(RESULTS / "valid-rs-not-applicable.json")
        calls = []

        def differ(base: str, head: str) -> list[str]:
            calls.append((base, head))
            return ["docs/readme.md"]

        argv = ["validate", "--profile", str(VALID_PROFILE)]
        argv += ["--base", "main", "--head", "feature", record]
        code, _, _ = run(argv, differ=differ)
        self.assertEqual((code, calls), (0, [("main", "feature")]))

    def test_other_worker_validates_against_the_core_alone(self) -> None:
        record = load("valid-other-worker.json")
        self.assertEqual(rr.validate(record), [])
        record["extensions"]["php-sdlc"] = ["not", "an", "object"]
        self.assertIn("extensions-shape", " ".join(rr.validate(record)))

    def test_bootstrap_waiver(self) -> None:
        record = str(RESULTS / "valid-r3-bootstrap.json")
        base = ["validate", "--changes", str(NO_SERVICE), "--profile"]
        code, out, _ = run([*base, str(BOOT_PROFILE), record])
        self.assertEqual((code, out), (0, "VALID\n"))
        code, out, _ = run([*base, str(EXPIRED_PROFILE), record])
        self.assertEqual(code, 1)
        self.assertIn("expired", out)
        code, out, _ = run([*base, str(VALID_PROFILE), record])
        self.assertEqual(code, 1)
        self.assertIn("no bootstrap entry", out)
        code, out, _ = run(["validate", "--changes", str(NO_SERVICE), record])
        self.assertEqual(code, 1)
        self.assertIn("needs --profile with a bootstrap entry", out)

    def test_forbidden_bootstrap_cases_exit_1_and_other_faults_exit_2(self) -> None:
        record = str(RESULTS / "valid-r3-bootstrap.json")
        base = ["validate", "--changes", str(NO_SERVICE), "--profile"]
        data = miniyaml.loads(BOOT_PROFILE.read_text(encoding="utf-8"))
        unlisted = copy.deepcopy(data)
        unlisted["bootstrap"]["repositories"] = ["acme/other"]
        mapped = copy.deepcopy(data)
        mapped["make"]["stack_test"] = "stack-test"
        broken = copy.deepcopy(data)
        broken["schema_version"] = 99
        with tempfile.TemporaryDirectory() as tmp:
            paths = {}
            for name, profile in (
                ("unlisted", unlisted),
                ("mapped", mapped),
                ("broken", broken),
            ):
                paths[name] = Path(tmp) / f"{name}.yml"
                paths[name].write_text(miniyaml.dumps(profile), encoding="utf-8")
            for name, text in (
                ("unlisted", "does not list this repository"),
                ("mapped", "make.stack_test is mapped"),
            ):
                code, out, _ = run([*base, str(paths[name]), record])
                self.assertEqual(code, 1, name)
                self.assertIn(text, out)
            # a malformed bootstrap entry is a profile fault, never a waiver
            for name, changes in (
                ("noceiling", {"contract_version_ceiling": None}),
                ("strceiling", {"contract_version_ceiling": "2"}),
                ("nowaive", {"waive": "R3"}),
            ):
                profile = copy.deepcopy(data)
                profile["bootstrap"].update(changes)
                path = Path(tmp) / f"{name}.yml"
                path.write_text(miniyaml.dumps(profile), encoding="utf-8")
                code, _, err = run([*base, str(path), record])
                self.assertEqual(code, 2, name)
                self.assertIn("profile is invalid", err)
            code, _, err = run([*base, str(paths["broken"]), record])
            self.assertEqual(code, 2)
            self.assertIn("profile is invalid", err)
            code, _, err = run([*base, str(Path(tmp) / "absent.yml"), record])
            self.assertEqual(code, 2)
            self.assertIn("profile is invalid", err)
            scalar = Path(tmp) / "scalar.yml"
            scalar.write_text("just a string\n", encoding="utf-8")
            code, _, _ = run([*base, str(scalar), record])
            self.assertEqual(code, 2)


class ContractTests(unittest.TestCase):
    def test_core_schema_copies_are_byte_identical(self) -> None:
        self.assertEqual(CORE_SCHEMA.read_bytes(), ROOT_SCHEMA.read_bytes())

    def test_schema_matches_the_python_vocabularies(self) -> None:
        schema = json.loads(ROOT_SCHEMA.read_text(encoding="utf-8"))
        props = schema["properties"]
        self.assertEqual(
            set(props),
            set(rr.CORE_KEYS),
            "schema and CORE_KEYS must list the same keys",
        )
        required = [k for k in rr.CORE_KEYS if k != "escalation"]
        self.assertEqual(schema["required"], required)
        self.assertEqual(tuple(props["status"]["enum"]), rr.STATUSES)
        self.assertEqual(props["schema_version"]["const"], rr.SCHEMA_VERSION)
        item = props["stages"]["items"]
        self.assertEqual(tuple(item["required"]), rr.STAGE_KEYS)
        self.assertEqual(tuple(item["properties"]["result"]["enum"]), rr.STAGE_RESULTS)
        gate = props["gates"]["items"]
        self.assertEqual(tuple(gate["required"]), rr.GATE_KEYS)
        self.assertEqual(tuple(gate["properties"]["outcome"]["enum"]), rr.OUTCOMES)
        self.assertEqual(tuple(props["escalation"]["required"]), rr.ESCALATION_KEYS)

    def test_fixtures_have_the_core_key_order(self) -> None:
        for name in ("valid-success.json", "valid-escalated.json"):
            keys = [k for k in load(name) if k in rr.CORE_KEYS]
            self.assertEqual(keys, [k for k in rr.CORE_KEYS if k in keys], name)

    def test_unknown_extension_scale_names_are_the_state_comment_scales(self) -> None:
        import state_comment

        self.assertEqual(rr.SCALES, state_comment.SCALES)


class ValidateTests(unittest.TestCase):
    def check(self, record, rule: str, ctx: rr.Context | None = None) -> None:
        found = rr.validate(record, ctx)
        self.assertTrue(
            any(item.startswith(f"{rule}:") for item in found), f"{rule} in {found}"
        )

    def mutated(self, name: str = "valid-success.json", **changes) -> dict:
        record = load(name)
        record.update(changes)
        return record

    def test_valid_records(self) -> None:
        self.assertEqual(rr.validate(load("valid-success.json")), [])

    def test_record_must_be_an_object(self) -> None:
        self.check([], "record-shape")

    def test_missing_core_key(self) -> None:
        for key in ("branch", "stages", "gates", "extensions"):
            record = load("valid-success.json")
            del record[key]
            with self.subTest(key=key):
                self.check(record, "core-key")

    def test_scalar_rules(self) -> None:
        for key, bad in (
            ("schema_version", 2),
            ("schema_version", True),
            ("schema_version", 1.0),
            ("status", "DONE"),
            ("worker", "Bad Worker"),
            ("worker", 4),
            ("plugin_version", ""),
            ("branch", None),
            ("issue", 0),
            ("issue", True),
            ("pr", "44"),
            ("pr", 0),
            ("head_sha", "XYZ"),
            ("head_sha", 12),
        ):
            with self.subTest(key=key, bad=bad):
                self.assertTrue(rr.validate(self.mutated(**{key: bad})))
        self.assertEqual(rr.validate(self.mutated(pr=None)), [])

    def test_stage_rules(self) -> None:
        self.check(self.mutated(stages="x"), "stages-shape")
        self.check(self.mutated(stages=["x"]), "stage-shape")
        self.check(self.mutated(stages=[{"stage": "plan"}]), "stage-key")
        good = {"stage": "plan", "result": "PASS", "iterations": 1}
        self.check(self.mutated(stages=[{**good, "extra": 1}]), "stage-key")
        self.check(self.mutated(stages=[{**good, "stage": ""}]), "stage-value")
        self.check(self.mutated(stages=[{**good, "result": "DONE"}]), "stage-result")
        self.check(self.mutated(stages=[{**good, "iterations": -1}]), "stage-value")
        self.check(self.mutated(stages=[{**good, "iterations": True}]), "stage-value")

    def test_gate_rules(self) -> None:
        self.check(self.mutated(gates="x"), "gates-shape")
        self.check(self.mutated(gates=[1]), "gate-shape")
        good = {"name": "G1", "outcome": "passed", "reason": ""}
        self.check(self.mutated(gates=[{**good, "name": ""}]), "gate-value")
        self.check(self.mutated(gates=[good, good]), "gate-duplicate")
        self.check(self.mutated(gates=[{**good, "outcome": "ok"}]), "gate-outcome")
        self.check(self.mutated(gates=[{**good, "reason": 3}]), "gate-value")

    def test_list_rules(self) -> None:
        self.check(self.mutated(evidence="x"), "evidence")
        self.check(self.mutated(degrade_notes=[1]), "degrade_notes")

    def test_escalation_rules(self) -> None:
        record = load("valid-escalated.json")
        self.assertEqual(rr.validate(record), [])
        self.check({**record, "escalation": []}, "escalation-shape")
        self.check({**record, "escalation": {"stage": "qa"}}, "escalation-key")
        bad = {**record["escalation"], "owner": ""}
        self.check({**record, "escalation": bad}, "escalation-value")
        success = self.mutated(escalation=record["escalation"])
        self.check(success, "escalation-on-success")

    def test_extension_rules(self) -> None:
        def ext(**changes) -> dict:
            record = load("valid-success.json")
            record["extensions"][rr.WORKER].update(changes)
            return record

        self.check(self.mutated(extensions=[]), "extensions-shape")
        self.check(self.mutated(extensions={"Bad": {}}), "extensions-name")
        self.check(self.mutated(extensions={7: {}}), "extensions-name")
        self.check(self.mutated(extensions={"x-sdlc": 1}), "extensions-shape")
        self.check(ext(extra=1), "extension-key")
        self.check(ext(scale_reason=1), "extension-value")
        self.check(ext(services_touched="2"), "extension-services-touched")
        self.check(ext(services_touched=True), "extension-services-touched")
        self.check(ext(services_touched=-1), "extension-services-touched")
        self.check(ext(flags="x"), "extension-value")
        self.check(ext(rollouts=[1]), "extension-value")
        record = load("valid-success.json")
        del record["extensions"][rr.WORKER]["flags"]
        self.check(record, "extension-key")
        self.check(self.mutated(extensions={}), "extension-key")
        escalated = load("valid-escalated-setup-failure.json")
        self.assertEqual(rr.validate(escalated), [])

    def test_secret_in_a_key_or_value(self) -> None:
        self.check(self.mutated(evidence=["password=hunter2hunter2"]), "secret-shape")
        record = self.mutated(extensions={"php-sdlc": {"token=abc123abc123abc123": 1}})
        self.check(record, "secret-shape")

    def test_failed_and_not_run_gates(self) -> None:
        def gates(name: str, outcome: str, reason: str = "") -> list[dict]:
            out = copy.deepcopy(load("valid-success.json")["gates"])
            for gate in out:
                if gate["name"] == name:
                    gate.update(outcome=outcome, reason=reason)
            return out

        self.check(self.mutated(gates=gates("G1", "failed")), "failed-gate")
        self.check(self.mutated(gates=gates("G1", "not run")), "not-run-gate")
        self.check(self.mutated(gates=gates("RS", "not run")), "not-run-gate")
        self.check(
            self.mutated(gates=gates("RS", "not run", "not applicable")),
            "rs-not-applicable",
        )
        self.check(self.mutated(gates=gates("R3", "not run", "other")), "not-run-gate")
        notrun = self.mutated(gates=gates("G2", "not run"))
        only_g1 = rr.Context(profile={"quality": {"required_gates": ["G1"]}})
        self.assertFalse(
            any(i.startswith("not-run-gate") for i in rr.validate(notrun, only_g1))
        )
        self.check(
            self.mutated(gates=gates("fr-nfr-gate", "not run")),
            "fr-nfr-gate",
        )
        self.check(
            self.mutated(gates=gates("review-gate", "not run")),
            "review-gate",
        )
        self.check(
            self.mutated(gates=gates("review-gate", "failed")),
            "review-gate",
        )

    def test_a_success_record_needs_the_review_gate_passed(self) -> None:
        record = copy.deepcopy(load("valid-success.json"))
        record["gates"] = [g for g in record["gates"] if g["name"] != "review-gate"]
        self.check(record, "review-gate")
        escalated = load("valid-escalated.json")
        self.assertEqual(rr.validate(escalated), [])

    def test_required_gates_come_from_the_profile(self) -> None:
        profile = {"quality": {"required_gates": ["G1", "Z9"]}}
        self.check(
            load("valid-success.json"),
            "required-gate-missing",
            rr.Context(profile=profile),
        )
        no_list = rr.Context(profile={"quality": {}})
        self.assertEqual(rr.validate(load("valid-success.json"), no_list), [])
        no_quality = rr.Context(profile={})
        self.assertEqual(rr.validate(load("valid-success.json"), no_quality), [])

    def test_rs_needs_zero_services_touched(self) -> None:
        record = load("valid-rs-not-applicable.json")
        record["extensions"][rr.WORKER]["services_touched"] = 1
        self.check(record, "rs-not-applicable")
        record["extensions"] = {}
        self.check(record, "rs-not-applicable")
        ctx = rr.Context(profile={"scale": {"service_roots": ["charts/"]}}, paths=[])
        good = load("valid-rs-not-applicable.json")
        self.assertEqual(rr.validate(good, ctx), [])
        flat = rr.Context(profile={"scale": "bad"}, paths=["charts/a/x"])
        self.assertEqual(rr.validate(good, flat), [])

    def test_escalated_rs_claim_is_checked_too(self) -> None:
        record = load("valid-escalated.json")
        for gate in record["gates"]:
            if gate["name"] == "RS":
                gate["reason"] = "not applicable"
        self.check(record, "rs-not-applicable")

    def test_bootstrap_problems(self) -> None:
        record = load("valid-r3-bootstrap.json")
        profile = {
            "project": {"repo": "acme/platform"},
            "make": {"stack_test": None},
            "scale": {"service_roots": ["charts/"]},
            "bootstrap": {
                "waive": ["R3"],
                "repositories": ["acme/platform"],
                "until": "2099-12-31",
                "contract_version_ceiling": 2,
                "approved_by": "maintainer",
                "approval_ref": "acme/platform#12",
            },
        }
        contract = {"contract_version": 1, "stack": {"status": "planned"}}
        today = date(2026, 12, 13)

        def ctx(**changes) -> rr.Context:
            data = copy.deepcopy(profile)
            data["bootstrap"].update(changes.pop("entry", {}))
            data.update(changes.pop("top", {}))
            return rr.Context(
                profile=data,
                paths=[],
                contract=changes.get("contract", contract),
                today=today,
            )

        self.assertEqual(rr.validate(record, ctx()), [])
        bad = {
            "waive": ["R3", "R4"],
            "repositories": ["other/repo"],
            "until": "2020-01-01",
            "approved_by": "",
            "approval_ref": 7,
        }
        for key, value in bad.items():
            with self.subTest(key=key):
                self.check(record, "bootstrap-waiver", ctx(entry={key: value}))
        self.check(record, "bootstrap-waiver", ctx(entry={"until": "soon"}))
        self.check(record, "bootstrap-waiver", ctx(entry={"until": 5}))
        self.check(record, "bootstrap-waiver", ctx(top={"make": {"stack_test": "x"}}))
        self.check(record, "bootstrap-waiver", ctx(top={"bootstrap": None}))
        self.check(record, "bootstrap-waiver", ctx(contract=None))
        available = {"contract_version": 1, "stack": {"status": "available"}}
        self.check(record, "bootstrap-waiver", ctx(contract=available))
        newer = {"contract_version": 3, "stack": {"status": "planned"}}
        self.check(record, "bootstrap-waiver", ctx(contract=newer))
        unversioned = {"stack": {"status": "planned"}}
        self.check(record, "bootstrap-waiver", ctx(contract=unversioned))
        for version in (None, True, 0, -1, "1", 1.5):
            with self.subTest(version=version):
                malformed = {"contract_version": version, "stack": {}}
                self.check(record, "bootstrap-waiver", ctx(contract=malformed))
        for ceiling in (None, True, 0, "2"):
            with self.subTest(ceiling=ceiling):
                self.check(
                    record,
                    "bootstrap-waiver",
                    ctx(entry={"contract_version_ceiling": ceiling}),
                )
        # an omitted ceiling is 1: contract version 1 passes, 3 is above it
        omitted = ctx()
        del omitted.profile["bootstrap"]["contract_version_ceiling"]
        self.assertEqual(rr.validate(record, omitted), [])
        self.check(
            record, "bootstrap-waiver", dataclasses.replace(omitted, contract=newer)
        )
        for notes in ([], ["bootstrap-mode: other"], ["note acme/platform#12"], "x"):
            changed = {**record, "degrade_notes": notes}
            with self.subTest(notes=notes):
                self.check(changed, "bootstrap-waiver", ctx())
        mixed = {**record, "degrade_notes": [3, "bootstrap-mode: acme/platform#12"]}
        self.assertEqual(
            rr.validate(mixed, ctx()), ["degrade_notes: must be a list of strings"]
        )
        self.check(
            {**record, "degrade_notes": [3]},
            "bootstrap-waiver",
            ctx(),
        )

    def test_other_not_run_gate_beside_the_waiver_fails(self) -> None:
        record = load("valid-r3-bootstrap.json")
        record["gates"][0].update(outcome="not run", reason="x")
        ctx = rr.Context(profile=None)
        self.check(record, "not-run-gate", ctx)

    def test_services_touched_uses_the_scale_selection(self) -> None:
        profile = {"scale": {"service_roots": ["charts/", "services"]}}
        cases = (
            (["charts/a/x", "charts/b/y", "charts/c/z"], 3),
            (["charts/a/x", "charts/a/y/z"], 1),
            (["charts/README.md"], 0),
            (["services/api/main.rs"], 1),
            (["docs/x.md"], 0),
            ([], 0),
        )
        for paths, expected in cases:
            with self.subTest(paths=paths):
                self.assertEqual(rr.services_touched(paths, profile), expected)
        self.assertEqual(rr.services_touched(["charts/a/x"], {}), 0)


class RenderTests(unittest.TestCase):
    def facts(self, **changes) -> dict:
        record = load("valid-success.json")
        for key in ("schema_version", "pr", "evidence", "degrade_notes"):
            del record[key]
        record.update(changes)
        return record

    def test_keys_come_out_in_the_fixed_order(self) -> None:
        shuffled = dict(reversed(list(self.facts().items())))
        record = rr.render(shuffled)
        self.assertEqual(list(record), [k for k in rr.CORE_KEYS if k in record])
        self.assertEqual(record["schema_version"], 1)
        self.assertEqual(record["pr"], None)
        self.assertEqual(record["evidence"], [])
        self.assertEqual(record["degrade_notes"], [])
        self.assertNotIn("escalation", record)
        bare = self.facts()
        del bare["extensions"]
        self.assertEqual(rr.render(bare)["extensions"], {})

    def test_escalation_only_when_escalated(self) -> None:
        escalation = load("valid-escalated.json")["escalation"]
        success = rr.render(self.facts(escalation=escalation))
        self.assertNotIn("escalation", success)
        escalated = rr.render(self.facts(status="ESCALATED", escalation=escalation))
        self.assertEqual(escalated["escalation"], escalation)
        self.assertEqual(list(escalated).index("escalation"), 12)

    def test_defaults_are_not_shared_between_records(self) -> None:
        first = rr.render(self.facts())
        first["evidence"].append("x")
        self.assertEqual(rr.render(self.facts())["evidence"], [])

    def test_unknown_facts_are_kept_for_validate_to_reject(self) -> None:
        record = rr.render(self.facts(surprise=1))
        self.assertEqual(list(record)[-1], "surprise")
        self.assertTrue(rr.validate(record))

    def test_missing_facts(self) -> None:
        with self.assertRaises(rr.RecordError):
            rr.render([])
        facts = self.facts()
        del facts["gates"]
        with self.assertRaisesRegex(rr.RecordError, "gates"):
            rr.render(facts)

    def test_rendered_valid_facts_validate(self) -> None:
        self.assertEqual(rr.validate(rr.render(self.facts())), [])

    def test_human_report_has_eight_fields_and_matches_status(self) -> None:
        for name in ("valid-success.json", "valid-escalated.json"):
            record = load(name)
            lines = rr.human_report(record).splitlines()
            self.assertEqual([x.split(":")[0] for x in lines], list(rr.REPORT_FIELDS))
            self.assertIn(f"result: {record['status']}", lines)
        text = rr.human_report(load("valid-escalated.json"), task="Fix canary")
        self.assertIn("task: Fix canary", text)
        self.assertIn("targets_not_run: RS, fr-nfr-gate", text)
        self.assertIn("escalation: qa: R4 failed (owner maintainer)", text)

    def test_human_report_of_an_empty_run(self) -> None:
        text = rr.human_report(load("valid-escalated-setup-failure.json"))
        for field in ("stages", "artifacts", "targets_not_run"):
            self.assertIn(f"{field}: none", text)
        self.assertIn("task: issue #31", text)
        success = rr.human_report(load("valid-success.json"))
        self.assertIn("escalation: none", success)
        self.assertIn("degrade_notes: none", success)

    def test_record_path_is_scoped_to_the_issue(self) -> None:
        self.assertEqual(
            rr.record_path(31, "canary"), "target/do-sdlc/result/31-canary.json"
        )


class PostTests(unittest.TestCase):
    def post(self, record: dict, github: FakeGithub, **kwargs):
        defaults = {
            "repo": "acme/platform",
            "issue": 31,
            "pr": 44,
            "allow_network": True,
            "runner": github,
        }
        return rr.post(record, rr.Context(), **{**defaults, **kwargs})

    def test_two_posts_for_one_head_leave_one_comment_each(self) -> None:
        github = FakeGithub()
        record = load("valid-success.json")
        first = self.post(record, github)
        second = self.post(record, github)
        self.assertEqual([p["created"] for p in first], [True, True])
        self.assertEqual([p["created"] for p in second], [False, False])
        self.assertEqual(
            {n: len(c) for n, c in github.comments.items()}, {31: 1, 44: 1}
        )
        body = github.comments[31][0]["body"]
        self.assertTrue(body.startswith(rr.MARKER))
        block = body.split("```json\n")[1].split("\n```")[0]
        self.assertEqual(json.loads(block), record)

    def test_a_new_head_gets_its_own_comment(self) -> None:
        github = FakeGithub()
        record = load("valid-success.json")
        self.post(record, github, pr=None)
        self.post({**record, "head_sha": "c" * 40}, github, pr=None)
        self.assertEqual(len(github.comments[31]), 2)
        self.assertNotIn(44, github.comments)

    def test_invalid_record_is_refused_before_any_call(self) -> None:
        github = mock.Mock()
        with self.assertRaises(rr.InvalidRecordError):
            self.post(load("invalid-secret.json"), github)
        github.assert_not_called()

    def test_posting_needs_the_network_flag(self) -> None:
        github = mock.Mock()
        with self.assertRaises(gh.NetworkRefusedError):
            self.post(load("valid-success.json"), github, allow_network=False)
        github.assert_not_called()

    def test_escalated_setup_failure_posts_without_profile(self) -> None:
        github = FakeGithub()
        self.post(load("valid-escalated-setup-failure.json"), github, pr=None)
        self.assertEqual(len(github.comments[31]), 1)


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.tmp = Path(self.dir.name)

    def write(self, name: str, data) -> str:
        path = self.tmp / name
        text = data if isinstance(data, str) else json.dumps(data)
        path.write_text(text, encoding="utf-8")
        return str(path)

    def facts(self) -> dict:
        record = load("valid-success.json")
        for key in ("schema_version", "pr", "evidence", "degrade_notes"):
            del record[key]
        return record

    def test_render_json_and_out_file(self) -> None:
        out_path = self.tmp / "deep" / "31-x.json"
        facts = self.write("facts.json", self.facts())
        code, out, _ = run(["render", facts, "--out", str(out_path)])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), json.loads(out_path.read_text("utf-8")))
        self.assertEqual(json.loads(out)["schema_version"], 1)
        code, text, _ = run(["render", facts, "--format", "report", "--task", "T"])
        self.assertEqual(code, 0)
        self.assertTrue(text.startswith("task: T\n"))

    def test_render_slug_writes_the_issue_scoped_path(self) -> None:
        facts = self.write("facts.json", self.facts())
        cwd = Path.cwd()
        os.chdir(self.tmp)
        try:
            code, _, _ = run(["render", facts, "--slug", "canary"])
            code_both, _, err = run(
                ["render", facts, "--slug", "canary", "--out", "x.json"]
            )
            code_bad, _, err_bad = run(["render", facts, "--slug", "../x"])
            code_empty, _, err_empty = run(["render", facts, "--slug", ""])
            code_empty_both, _, _ = run(
                ["render", facts, "--slug", "", "--out", "y.json"]
            )
            code_out_empty, _, _ = run(["render", facts, "--slug", "a", "--out", ""])
        finally:
            os.chdir(cwd)
        self.assertEqual(code, 0)
        issue = self.facts()["issue"]
        path = self.tmp / "target" / "do-sdlc" / "result" / f"{issue}-canary.json"
        self.assertEqual(json.loads(path.read_text("utf-8"))["issue"], issue)
        self.assertEqual(code_both, 2)
        self.assertIn("exclude each other", err)
        self.assertEqual(code_bad, 2)
        self.assertIn("slug must be", err_bad)
        self.assertEqual(code_empty, 2)
        self.assertIn("slug must be", err_empty)
        self.assertEqual(code_empty_both, 2)
        self.assertEqual(code_out_empty, 2)
        self.assertFalse((self.tmp / "y.json").exists())

    def test_render_slug_rejects_an_unusable_issue(self) -> None:
        cwd = Path.cwd()
        os.chdir(self.tmp)
        try:
            for bad in (None, "abc", "7", True, -3, 0, 3.9):
                facts = self.write("facts.json", {**self.facts(), "issue": bad})
                code, _, err = run(["render", facts, "--slug", "canary"])
                self.assertEqual(code, 2, bad)
                self.assertIn("issue must be", err)
        finally:
            os.chdir(cwd)

    def test_render_errors_exit_two(self) -> None:
        code, _, err = run(["render", self.write("f.json", {})])
        self.assertEqual(code, 2)
        self.assertIn("facts lack", err)
        code, _, err = run(["render", self.write("bad.json", "{")])
        self.assertEqual(code, 2)
        code, _, _ = run(["render", str(self.tmp / "missing.json")])
        self.assertEqual(code, 2)

    def test_validate_reads_stdin(self) -> None:
        text = (RESULTS / "valid-success.json").read_text(encoding="utf-8")
        with mock.patch.object(sys, "stdin", io.StringIO(text)):
            code, out, _ = run(["validate", "-"])
        self.assertEqual((code, out), (0, "VALID\n"))

    def test_input_errors_exit_two(self) -> None:
        record = str(RESULTS / "valid-success.json")
        cases = (
            ["validate", "--base", "a", record],
            ["validate", "--head", "a", record],
            ["validate", "--base", "a", "--head", "b", "--changes", "x", record],
            ["validate", "--changes", str(self.tmp / "none.json"), record],
            ["validate", "--changes", self.write("c1.json", []), record],
            ["validate", "--changes", self.write("c2.json", {"files": 3}), record],
            [
                "validate",
                "--changes",
                self.write("c3.json", {"files": [{"path": 1}]}),
                record,
            ],
            ["validate", "--profile", str(self.tmp / "none.yml"), record],
            [
                "validate",
                "--profile",
                str(VALID_PROFILE),
                "--contract",
                str(self.tmp / "none.yml"),
                record,
            ],
            [
                "validate",
                "--profile",
                str(VALID_PROFILE),
                "--contract",
                self.write("c.yml", "- a\n"),
                record,
            ],
            [
                "validate",
                "--profile",
                str(VALID_PROFILE),
                "--contract",
                self.write("d.yml", "a: [\n"),
                record,
            ],
        )
        for argv in cases:
            with self.subTest(argv=argv[1:3]):
                code, _, err = run(argv)
                self.assertEqual(code, 2)
                self.assertIn("result_record:", err)

    def test_post_through_the_cli(self) -> None:
        github = FakeGithub()
        record = str(RESULTS / "valid-success.json")
        argv = ["post", "--repo", "acme/platform", "--issue", "31", "--pr", "44"]
        code, out, _ = run([*argv, "--allow-network", record], runner=github)
        self.assertEqual(code, 0)
        self.assertEqual([p["target"] for p in json.loads(out)], ["issue", "pr"])
        code, out, _ = run([*argv, "--allow-network", record], runner=github)
        self.assertEqual(code, 0)
        self.assertEqual(len(github.comments[31]), 1)

    def test_post_takes_the_repository_from_the_profile(self) -> None:
        github = FakeGithub()
        record = str(RESULTS / "valid-rs-not-applicable.json")
        argv = ["post", "--issue", "31", "--allow-network"]
        argv += ["--profile", str(VALID_PROFILE), "--changes", str(NO_SERVICE), record]
        self.assertEqual(run(argv, runner=github)[0], 0)
        self.assertEqual(len(github.comments[31]), 1)

    def test_post_failures(self) -> None:
        github = FakeGithub()
        valid = str(RESULTS / "valid-success.json")
        code, _, err = run(
            ["post", "--issue", "1", "--allow-network", valid], runner=github
        )
        self.assertEqual(code, 2)
        self.assertIn("--repo", err)
        base = ["post", "--repo", "acme/platform", "--issue", "31"]
        code, _, err = run(
            [*base, "--allow-network", str(RESULTS / "invalid-secret.json")],
            runner=github,
        )
        self.assertEqual(code, 1)
        self.assertIn("refusing to post", err)
        self.assertEqual(github.comments, {})
        code, _, err = run([*base, valid], runner=github)
        self.assertEqual(code, 2)
        self.assertIn("--allow-network", err)
        with mock.patch.object(rr.gh, "upsert", side_effect=gh.ConflictError("edited")):
            code, _, err = run([*base, "--allow-network", valid], runner=github)
        self.assertEqual(code, 3)
        self.assertIn("conflict", err)

    def test_gh_failure_exits_one(self) -> None:
        def broken(args, stdin=None):
            raise gh.GhError("boom")

        valid = str(RESULTS / "valid-success.json")
        argv = [
            "post",
            "--repo",
            "acme/platform",
            "--issue",
            "1",
            "--allow-network",
            valid,
        ]
        code, _, err = run(argv, runner=broken)
        self.assertEqual(code, 1)
        self.assertIn("boom", err)

    def test_module_entrypoint(self) -> None:
        argv = ["result_record.py", "validate", str(RESULTS / "valid-success.json")]
        out = io.StringIO()
        with (
            mock.patch.object(sys, "argv", argv),
            contextlib.redirect_stdout(out),
            self.assertRaises(SystemExit) as stopped,
        ):
            runpy.run_path(
                str(PLUGIN / "scripts" / "result_record.py"), run_name="__main__"
            )
        self.assertEqual(stopped.exception.code, 0)
        self.assertEqual(out.getvalue(), "VALID\n")


class ExtensionTests(unittest.TestCase):
    """Story 8.35: components, mcp and best_practices of the own extension."""

    LINE = "best-practices: 5 applicable, 3 pass, 2 not applicable, 0 blocking fail"

    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.tmp = Path(self.dir.name)

    def log(self, *items: dict) -> str:
        path = self.tmp / "mcp-calls.jsonl"
        lines = [json.dumps(item) for item in items]
        path.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
        return str(path)

    @staticmethod
    def call(server: str, cls: str, verdict: str, reason: str = "ok") -> dict:
        return {
            "server": server,
            "tool": "get",
            "class": cls,
            "verdict": verdict,
            "reason": reason,
        }

    def calls(self) -> str:
        return self.log(
            self.call("argocd", "read", "allowed"),
            self.call("argocd", "read", "allowed"),
            self.call("kubernetes", "write", "denied", "write to main"),
        )

    def record(self, **changes) -> dict:
        record = load("valid-success.json")
        record["extensions"][rr.WORKER].update(changes)
        return record

    def rules(self, record: dict, ctx: rr.Context | None = None) -> list[str]:
        return [item.split(":")[0] for item in rr.validate(record, ctx)]

    def test_components_are_sorted_and_empty_for_docs_only(self) -> None:
        self.assertEqual(self.rules(self.record(components=[])), [])
        self.assertEqual(self.rules(self.record(components=["C-02", "C-10"])), [])
        for bad in (["C-10", "C-02"], ["C-02", "C-02"], ["c-1"], [3], "C-02"):
            self.assertEqual(
                self.rules(self.record(components=bad)), ["extension-components"]
            )

    def test_with_extensions_sorts_and_dedupes(self) -> None:
        facts = {"extensions": {}}
        out = rr.with_extensions(facts, components=["C-10", "C-02", "C-10"])
        self.assertEqual(out["extensions"][rr.WORKER]["components"], ["C-02", "C-10"])
        self.assertEqual(facts, {"extensions": {}})
        docs_only = rr.with_extensions({}, components=[])
        self.assertEqual(docs_only["extensions"][rr.WORKER]["components"], [])
        untouched = rr.with_extensions({"extensions": {rr.WORKER: {"flags": []}}})
        self.assertEqual(untouched["extensions"][rr.WORKER], {"flags": []})
        self.assertEqual(rr.with_extensions([1]), [1])

    def test_with_extensions_refuses_a_bad_extension(self) -> None:
        for facts in ({"extensions": []}, {"extensions": {rr.WORKER: 1}}):
            with self.assertRaises(rr.RecordError):
                rr.with_extensions(facts, components=[])

    def test_mcp_summary_equals_the_log(self) -> None:
        path = self.calls()
        summary = rr.mcp_summary(path)
        self.assertEqual(summary["calls"], 3)
        self.assertEqual(summary["counts"]["argocd"], {"read": 2})
        self.assertEqual(
            summary["denied"],
            [{"server": "kubernetes", "tool": "get", "reason": "write to main"}],
        )
        record = rr.with_extensions(load("valid-success.json"), mcp_log=path)
        ctx = rr.Context(mcp_log=path)
        self.assertEqual(rr.validate(record, ctx), [])
        self.assertEqual(rr.validate(record), [])
        empty = rr.mcp_summary(self.log())
        self.assertEqual(empty, {"calls": 0, "counts": {}, "denied": []})

    def test_record_from_a_secret_bearing_log_validates_against_it(self) -> None:
        sample = "ghp_" + "a1B2c3D4e5" * 4
        path = self.log(
            self.call("kubernetes", "write", "denied", f"token={sample} refused")
        )
        record = rr.with_extensions(load("valid-success.json"), mcp_log=path)
        self.assertNotIn(sample, json.dumps(record))
        self.assertEqual(rr.validate(record, rr.Context(mcp_log=path)), [])

    def test_unknown_component_id_is_refused(self) -> None:
        found = rr.validate(self.record(components=["C-99"]))
        self.assertEqual(len(found), 1)
        self.assertIn("C-99", found[0])
        self.assertIn("not in the catalog", found[0])

    def test_unreadable_catalog_is_a_violation(self) -> None:
        with unittest.mock.patch.object(
            rr.component_catalog, "_components", side_effect=OSError("gone")
        ):
            found = rr.validate(self.record(components=["C-02"]))
        self.assertEqual(
            found, ["extension-components: the component catalog is unreadable"]
        )

    def test_mcp_summary_differing_from_the_log_is_refused(self) -> None:
        path = self.calls()
        record = rr.with_extensions(load("valid-success.json"), mcp_log=path)
        other = self.log(self.call("argocd", "read", "allowed"))
        self.assertEqual(
            rr.validate(record, rr.Context(mcp_log=other)),
            ["mcp-log: the mcp summary differs from mcp-calls.jsonl"],
        )
        missing = rr.Context(mcp_log=str(self.tmp / "none.jsonl"))
        self.assertEqual(self.rules(record, missing), ["mcp-log"])
        plain = load("valid-success.json")
        self.assertEqual(rr.validate(plain, rr.Context(mcp_log=path)), [])

    def test_mcp_shape_rules(self) -> None:
        good = {"calls": 1, "counts": {"argocd": {"read": 1}}, "denied": []}
        self.assertEqual(self.rules(self.record(mcp=good)), [])
        denied = [{"server": "a", "tool": "t", "reason": "r"}]
        cases = (
            "x",
            {**good, "extra": 1},
            {**good, "calls": -1},
            {**good, "calls": True},
            {**good, "calls": 2},
            {**good, "counts": []},
            {**good, "counts": {"a": 1}},
            {**good, "counts": {"a": {"read": 0}}, "calls": 0},
            {**good, "counts": {1: {"read": 1}}},
            {**good, "denied": {}},
            {**good, "denied": [1]},
            {**good, "denied": [{"server": "a"}]},
            {**good, "denied": [{"server": "a", "tool": 1, "reason": "r"}]},
        )
        for bad in cases:
            self.assertEqual(self.rules(self.record(mcp=bad)), ["extension-mcp"], bad)
        self.assertEqual(self.rules(self.record(mcp={**good, "denied": denied})), [])

    def test_best_practices_line(self) -> None:
        self.assertEqual(self.rules(self.record(best_practices=self.LINE)), [])
        for bad in (3, "best-practices: 1 applicable", self.LINE + " "):
            self.assertEqual(
                self.rules(self.record(best_practices=bad)),
                ["extension-best-practices"],
            )
        over = self.LINE.replace("5 applicable", "4 applicable")
        self.assertEqual(
            self.rules(self.record(best_practices=over)), ["extension-best-practices"]
        )

    def test_blocking_fail_only_in_an_escalated_record(self) -> None:
        line = "best-practices: 5 applicable, 3 pass, 1 not applicable, 1 blocking fail"
        self.assertEqual(
            self.rules(self.record(best_practices=line)), ["best-practices-blocking"]
        )
        escalated = load("valid-escalated.json")
        escalated["extensions"][rr.WORKER]["best_practices"] = line
        self.assertEqual(rr.validate(escalated), [])

    def test_a_secret_shaped_argument_never_reaches_the_record(self) -> None:
        sample = "password=" + "hunter2" * 3
        path = self.log(self.call("argocd", "write", "denied", sample))
        record = rr.with_extensions(load("valid-success.json"), mcp_log=path)
        self.assertNotIn("hunter2", json.dumps(record))
        self.assertEqual(rr.validate(record), [])
        leaked = self.record(
            mcp={
                "calls": 1,
                "counts": {"argocd": {"write": 1}},
                "denied": [{"server": "argocd", "tool": "t", "reason": sample}],
            }
        )
        self.assertEqual(self.rules(leaked), ["secret-shape"])

    def test_mcp_summary_errors(self) -> None:
        with self.assertRaises(rr.RecordError):
            rr.mcp_summary(self.tmp / "none.jsonl")

    def test_malformed_logs_are_record_errors_not_crashes(self) -> None:
        binary = self.tmp / "binary.jsonl"
        binary.write_bytes(b"\xff\xfe\x00{\n")
        unhashable = self.log(
            {
                "server": [1],
                "tool": "t",
                "class": "read",
                "verdict": "allowed",
                "reason": "r",
            }
        )
        shape = self.tmp / "shape.jsonl"
        shape.write_text(Path(unhashable).read_text(encoding="utf-8"), encoding="utf-8")
        nonstring = self.tmp / "nonstring.jsonl"
        for server in (None, 1):
            nonstring.write_text(
                json.dumps(
                    {
                        "server": server,
                        "tool": "t",
                        "class": "read",
                        "verdict": "allowed",
                        "reason": "r",
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            with self.assertRaises(rr.RecordError):
                rr.mcp_summary(nonstring)
        for path in (str(binary), str(shape), str(nonstring)):
            with self.assertRaises(rr.RecordError):
                rr.mcp_summary(path)
            record = rr.with_extensions(
                load("valid-success.json"), mcp_log=self.calls()
            )
            found = rr.validate(record, rr.Context(mcp_log=path))
            self.assertEqual(len(found), 1)
            self.assertTrue(found[0].startswith("mcp-log:"))
        facts_path = self.tmp / "facts2.json"
        facts_path.write_text(json.dumps(load("valid-success.json")), encoding="utf-8")
        code, _, err = run(["render", str(facts_path), "--mcp-log", str(binary)])
        self.assertEqual(code, 2)
        self.assertIn("result_record:", err)

    def test_post_cross_checks_the_mcp_log(self) -> None:
        github = FakeGithub()
        record = rr.with_extensions(load("valid-success.json"), mcp_log=self.calls())
        record_path = self.tmp / "posted.json"
        record_path.write_text(json.dumps(record), encoding="utf-8")
        base = ["post", "--repo", "acme/platform", "--issue", "31", "--allow-network"]
        code, _, err = run(
            [*base, "--mcp-log", self.log(), str(record_path)], runner=github
        )
        self.assertEqual(code, 1)
        self.assertIn("mcp-log", err)
        self.assertEqual(github.comments, {})
        code, _, _ = run(
            [*base, "--mcp-log", self.calls(), str(record_path)], runner=github
        )
        self.assertEqual(code, 0)
        github = FakeGithub()
        code, _, err = run([*base, str(record_path)], runner=github)
        self.assertEqual(code, 1)
        self.assertIn("needs --mcp-log", err)
        self.assertEqual(github.comments, {})

    def test_post_enforces_the_log_requirement_for_direct_callers(self) -> None:
        github = FakeGithub()
        record = rr.with_extensions(load("valid-success.json"), mcp_log=self.calls())
        with self.assertRaisesRegex(rr.InvalidRecordError, "needs --mcp-log"):
            rr.post(
                record,
                rr.Context(),
                repo="acme/platform",
                issue=31,
                pr=None,
                allow_network=True,
                runner=github,
            )
        self.assertEqual(github.comments, {})

    def test_post_refuses_a_record_that_is_not_an_object(self) -> None:
        github = FakeGithub()
        record_path = self.tmp / "list.json"
        record_path.write_text("[]", encoding="utf-8")
        base = ["post", "--repo", "acme/platform", "--issue", "31", "--allow-network"]
        code, _, err = run([*base, str(record_path)], runner=github)
        self.assertEqual(code, 1)
        self.assertIn("record-shape", err)
        self.assertEqual(github.comments, {})

    def test_cli_renders_and_validates_the_extensions(self) -> None:
        facts = load("valid-success.json")
        for key in ("schema_version", "pr", "evidence", "degrade_notes"):
            del facts[key]
        facts_path = self.tmp / "facts.json"
        facts_path.write_text(json.dumps(facts), encoding="utf-8")
        log = self.calls()
        argv = ["render", str(facts_path), "--mcp-log", log]
        code, out, _ = run(
            [*argv, "--components", "C-10,C-02,", "--best-practices", self.LINE]
        )
        self.assertEqual(code, 0)
        record_path = self.tmp / "record.json"
        record_path.write_text(out, encoding="utf-8")
        own = json.loads(out)["extensions"][rr.WORKER]
        self.assertEqual(own["components"], ["C-02", "C-10"])
        self.assertEqual(own["best_practices"], self.LINE)
        code, text, _ = run(["validate", "--mcp-log", log, str(record_path)])
        self.assertEqual((code, text), (0, "VALID\n"))
        code, text, _ = run(["validate", "--mcp-log", self.log(), str(record_path)])
        self.assertEqual(code, 1)
        self.assertIn("VIOLATION: mcp-log:", text)
        code, out, _ = run(["render", str(facts_path), "--components", ""])
        self.assertEqual(json.loads(out)["extensions"][rr.WORKER]["components"], [])
        code, _, err = run(
            ["render", str(facts_path), "--mcp-log", str(self.tmp / "x")]
        )
        self.assertEqual(code, 2)
        self.assertIn("cannot read the call log", err)


class GitDiffTests(unittest.TestCase):
    def completed(self, code: int, out: str = "", err: str = ""):
        return subprocess.CompletedProcess([], code, out, err)

    def test_names_come_from_git(self) -> None:
        with mock.patch.object(
            rr.subprocess, "run", return_value=self.completed(0, "a/b\n\nc\n")
        ) as run_mock:
            self.assertEqual(rr.git_diff_names("main", "feat/x"), ["a/b", "c"])
        self.assertEqual(
            run_mock.call_args.args[0],
            ["git", "diff", "--name-only", "main...feat/x", "--"],
        )

    def test_git_runs_in_the_given_directory(self) -> None:
        with mock.patch.object(
            rr.subprocess, "run", return_value=self.completed(0, "a\n")
        ) as run_mock:
            rr.git_diff_names("main", "feat", cwd=Path("/repo"))
            self.assertEqual(run_mock.call_args.kwargs["cwd"], Path("/repo"))
            rr.git_diff_names("main", "feat")
            self.assertIsNone(run_mock.call_args.kwargs["cwd"])

    def test_refs_cannot_be_options(self) -> None:
        for ref in ("--output=x", "", "a b"):
            with self.subTest(ref=ref), self.assertRaises(rr.RecordError):
                rr.git_diff_names(ref, "head")
        with self.assertRaises(rr.RecordError):
            rr.git_diff_names("main", "-x")

    def test_git_failures(self) -> None:
        with mock.patch.object(
            rr.subprocess, "run", return_value=self.completed(128, "", "bad")
        ):
            with self.assertRaisesRegex(rr.RecordError, "git diff failed"):
                rr.git_diff_names("a", "b")
        for error in (OSError("none"), subprocess.TimeoutExpired("git", 1)):
            with mock.patch.object(rr.subprocess, "run", side_effect=error):
                with self.assertRaisesRegex(rr.RecordError, "could not run"):
                    rr.git_diff_names("a", "b")

    def test_build_context_defaults(self) -> None:
        args = argparse.Namespace(
            base=None, head=None, changes=None, profile=None, contract="x"
        )
        self.assertEqual(rr.build_context(args), rr.Context())


if __name__ == "__main__":
    unittest.main()
