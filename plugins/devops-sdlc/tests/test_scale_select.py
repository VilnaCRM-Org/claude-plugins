"""Tests for delivery-scale selection and the bundle check (Story 1.11)."""

from __future__ import annotations

import io
import json
import runpy
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import miniyaml  # noqa: E402
import scale_select as ss  # noqa: E402
import validate_profile  # noqa: E402

BUNDLES = PLUGIN / "tests" / "fixtures" / "bundles"
VALID = PLUGIN / "tests" / "fixtures" / "profiles" / "valid.yml"
CFG = miniyaml.loads(VALID.read_text(encoding="utf-8"))["scale"]


def change(*files: tuple[str, int], contract: str = "none") -> dict:
    return {
        "files": [{"path": p, "lines": n} for p, n in files],
        "contract_change": contract,
    }


def run(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = ss.main(argv)
    return code, out.getvalue(), err.getvalue()


class ComputeTable(unittest.TestCase):
    CASES = [
        ("no files", change(), "quick-flow", "quick-flow:"),
        (
            "one chart, many files",
            change(*[(f"charts/a/f{i}.yaml", 1) for i in range(30)]),
            "quick-flow",
            "quick-flow:",
        ),
        ("S1 = 1", change(("charts/a/x", 5)), "quick-flow", "quick-flow:"),
        (
            "S1 = 2",
            change(("charts/a/x", 5), ("charts/b/y", 5)),
            "bmad-method",
            "S1 services touched is 2",
        ),
        (
            "S1 = 3",
            change(("charts/a/x", 1), ("charts/b/y", 1), ("charts/c/z", 1)),
            "enterprise",
            "S1 services touched 3 reaches 3",
        ),
        (
            "S1 = 3 across roots",
            change(("charts/a/x", 1), ("services/b/y", 1), ("services/c/z", 1)),
            "enterprise",
            "reaches 3",
        ),
        ("S7 = 200", change(("charts/a/x", 200)), "quick-flow", "S7 <= 200"),
        (
            "S7 = 201",
            change(("charts/a/x", 201)),
            "bmad-method",
            "S7 planned diff lines 201 above 200",
        ),
        (
            "S2 alone",
            change(("charts/a/migrations/1.sql", 1)),
            "bmad-method",
            "S2 DB migration holds",
        ),
        (
            "S3 additive",
            change(("charts/a/x", 1), contract="additive"),
            "bmad-method",
            "S3 contract change is additive",
        ),
        (
            "S3 breaking",
            change(("charts/a/x", 1), contract="breaking"),
            "enterprise",
            "S3 contract change is breaking",
        ),
        (
            "S4 alone",
            change(("infra/hosting/main.py", 1)),
            "enterprise",
            "S4 hosting layer or IAM holds",
        ),
        (
            "S5 alone",
            change(("policies/a.rego", 1)),
            "enterprise",
            "S5 protected path holds",
        ),
        (
            "S6 alone",
            change(("contract/platform-contract.yml", 1)),
            "enterprise",
            "S6 blast radius holds",
        ),
        (
            "S6 library chart",
            change(("charts/vilna-service/x", 1)),
            "enterprise",
            "S6 blast radius holds",
        ),
    ]

    def test_table(self) -> None:
        for name, changes, scale, reason in self.CASES:
            with self.subTest(name):
                result = ss.compute(changes, CFG)
                self.assertEqual(result["scale"], scale)
                self.assertIn(reason, result["reason"])
                self.assertEqual(
                    list(result["signals"]), ["S1", "S2", "S3", "S4", "S5", "S6", "S7"]
                )
                self.assertFalse(result["label_ignored"])
                self.assertEqual(result["degrade_notes"], [])
                self.assertIsNone(result["label"])

    def test_signal_values(self) -> None:
        result = ss.compute(
            change(("charts/a/x", 5), ("charts/b/migrations/2.sql", 7)), CFG
        )
        self.assertEqual(
            result["signals"],
            {
                "S1": 2,
                "S2": True,
                "S3": "none",
                "S4": False,
                "S5": False,
                "S6": False,
                "S7": 12,
            },
        )

    def test_three_charts_under_one_root(self) -> None:
        result = ss.compute(
            change(
                ("charts/a/t.yaml", 1), ("charts/b/t.yaml", 1), ("charts/c/t.yaml", 1)
            ),
            CFG,
        )
        self.assertEqual((result["signals"]["S1"], result["scale"]), (3, "enterprise"))

    def test_file_directly_under_root_is_no_service(self) -> None:
        for path in ("charts/README.md", "charts//x", "docs/x"):
            with self.subTest(path):
                self.assertEqual(ss.compute(change((path, 1)), CFG)["signals"]["S1"], 0)

    def test_root_without_trailing_slash(self) -> None:
        cfg = {"service_roots": ["svc"]}
        self.assertEqual(ss.compute(change(("svc/a/x", 1)), cfg)["signals"]["S1"], 1)

    def test_defaults_without_profile_keys(self) -> None:
        self.assertEqual(ss.compute(change(("a", 201)), {})["scale"], "bmad-method")
        self.assertEqual(ss.compute(change(("a", 200)), {})["scale"], "quick-flow")

    def test_glob_forms(self) -> None:
        cfg = {"migration_globs": ["db/m?.sql", "**/migrations/**", "*.sql", "x/**"]}
        for path in (
            "db/m1.sql",
            "migrations/1.sql",
            "a/b/migrations/1.sql",
            "r.sql",
            "x/y/z",
        ):
            with self.subTest(path):
                self.assertTrue(ss.compute(change((path, 1)), cfg)["signals"]["S2"])
        for path in ("db/m12.sql", "a/r.sql", "other/x", "notmigrations/1.sql"):
            with self.subTest(path):
                self.assertFalse(ss.compute(change((path, 1)), cfg)["signals"]["S2"])

    def test_protected_config_entries_hold_s5(self) -> None:
        result = ss.compute(change(("clippy.toml", 1)), CFG, protected=["clippy.toml"])
        self.assertEqual(
            (result["signals"]["S5"], result["scale"]), (True, "enterprise")
        )

    def test_tightened_profile_values(self) -> None:
        cfg = dict(CFG, quick_max_lines=100, enterprise_min_services=2)
        self.assertEqual(
            ss.compute(change(("charts/a/x", 101)), cfg)["scale"], "bmad-method"
        )
        two = change(("charts/a/x", 1), ("charts/b/x", 1))
        self.assertEqual(ss.compute(two, cfg)["scale"], "enterprise")


class Labels(unittest.TestCase):
    def test_label_raises(self) -> None:
        result = ss.compute(change(("charts/a/x", 1)), CFG, "scale:enterprise")
        self.assertEqual(result["scale"], "enterprise")
        self.assertFalse(result["label_ignored"])
        self.assertEqual(result["label"], "scale:enterprise")
        self.assertIn("label scale:enterprise raised quick-flow", result["reason"])
        self.assertEqual(result["degrade_notes"], [])

    def test_label_cannot_lower(self) -> None:
        result = ss.compute(change(("infra/hosting/a", 1)), CFG, "scale:quick-flow")
        self.assertEqual(result["scale"], "enterprise")
        self.assertTrue(result["label_ignored"])
        self.assertEqual(len(result["degrade_notes"]), 1)
        self.assertIn("ignored", result["degrade_notes"][0])
        self.assertIn("S4", result["reason"])

    def test_label_equal_is_kept_quietly(self) -> None:
        result = ss.compute(change(("charts/a/x", 1)), CFG, "scale:quick-flow")
        self.assertEqual(result["scale"], "quick-flow")
        self.assertFalse(result["label_ignored"])
        self.assertEqual(result["degrade_notes"], [])

    def test_bad_labels(self) -> None:
        for label in ("enterprise", "scale:huge", "scale:"):
            with self.subTest(label):
                with self.assertRaises(ss.InputError):
                    ss.compute(change(), CFG, label)


class InputShape(unittest.TestCase):
    def test_bad_changes(self) -> None:
        good = {"path": "a", "lines": 1}
        bad = [
            [],
            {"files": [], "contract_change": "major"},
            {"files": {}, "contract_change": "none"},
            {"files": [1], "contract_change": "none"},
            {"files": [{"path": 3, "lines": 1}], "contract_change": "none"},
            {"files": [{"path": "a", "lines": "1"}], "contract_change": "none"},
            {"files": [{"path": "a", "lines": True}], "contract_change": "none"},
            {"files": [{"path": "a", "lines": -1}], "contract_change": "none"},
            {"files": [dict(good, lines=1.5)], "contract_change": "none"},
        ]
        for case in bad:
            with self.subTest(case):
                with self.assertRaises(ss.InputError):
                    ss.compute(case, CFG)


class ProfileTightenOnly(unittest.TestCase):
    def test_loosened_threshold_rejected(self) -> None:
        profile = miniyaml.loads(VALID.read_text(encoding="utf-8"))
        profile["scale"]["quick_max_lines"] = 300
        findings = validate_profile.validate(profile)
        self.assertEqual([key for key, _ in findings], ["scale.quick_max_lines"])
        profile["scale"]["quick_max_lines"] = 200
        profile["scale"]["enterprise_min_services"] = 4
        findings = validate_profile.validate(profile)
        self.assertEqual(
            [key for key, _ in findings], ["scale.enterprise_min_services"]
        )


class Cli(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def write(self, name: str, data: object) -> Path:
        path = self.tmp / name
        path.write_text(
            data if isinstance(data, str) else json.dumps(data), encoding="utf-8"
        )
        return path

    def select(
        self, changes: object, *extra: str, profile: Path = VALID
    ) -> tuple[int, str, str]:
        path = self.write("changes.json", changes)
        return run(
            [
                "--changes",
                str(path),
                "--profile",
                str(profile),
                "--repo",
                str(self.tmp),
                *extra,
            ]
        )

    def test_prints_one_json_object(self) -> None:
        code, out, _ = self.select(change(("charts/a/x", 5)))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["scale"], "quick-flow")

    def test_label_option(self) -> None:
        code, out, _ = self.select(
            change(("charts/a/x", 5)), "--label", "scale:bmad-method"
        )
        self.assertEqual((code, json.loads(out)["scale"]), (0, "bmad-method"))

    def test_protected_config_read_from_repo(self) -> None:
        self.write(
            "protected-config.toml",
            'files = [\n  "clippy.toml", # c\n  "deny.toml",\n]\n',
        )
        code, out, _ = self.select(change(("deny.toml", 1)))
        self.assertEqual((code, json.loads(out)["signals"]["S5"]), (0, True))

    def test_protected_config_explicit_without_files_key_exits_2(self) -> None:
        other = self.write("other.toml", 'approval_label = "x"\n')
        code, out, err = self.select(
            change(("deny.toml", 1)), "--protected", str(other)
        )
        self.assertEqual((code, out), (2, ""))
        self.assertIn("has no files array", err)

    def test_protected_config_default_without_files_key_is_empty(self) -> None:
        self.write("protected-config.toml", 'approval_label = "x"\n')
        code, out, _ = self.select(change(("deny.toml", 1)))
        self.assertEqual((code, json.loads(out)["signals"]["S5"]), (0, False))

    def test_protected_config_accepts_literal_strings(self) -> None:
        other = self.write("lit.toml", "files = ['deny.toml', \"a.toml\"]\n")
        code, out, _ = self.select(change(("deny.toml", 1)), "--protected", str(other))
        self.assertEqual((code, json.loads(out)["signals"]["S5"]), (0, True))

    def test_undecodable_explicit_protected_file_exits_2(self) -> None:
        bad = self.tmp / "bad.toml"
        bad.write_bytes(b"files = [\xff\xfe]\n")
        code, out, err = self.select(change(("deny.toml", 1)), "--protected", str(bad))
        self.assertEqual((code, out), (2, ""))
        self.assertIn("cannot read protected config", err)

    def test_a_missing_explicit_protected_file_exits_2(self) -> None:
        code, out, err = self.select(
            change(("deny.toml", 1)), "--protected", str(self.tmp / "typo.toml")
        )
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("cannot read protected config", err)

    def test_invalid_profile_exits_1(self) -> None:
        bad = self.write(
            "bad.yml",
            VALID.read_text(encoding="utf-8").replace(
                "quick_max_lines: 200", "quick_max_lines: 300"
            ),
        )
        code, out, _ = self.select(change(), profile=bad)
        self.assertEqual(code, 1)
        self.assertIn("VIOLATION: scale.quick_max_lines", out)

    def test_usage_and_input_errors_exit_2(self) -> None:
        code, _, err = self.select("not json")
        self.assertEqual(code, 2)
        self.assertIn("cannot read changes", err)
        code, _, err = run(["--changes", str(self.tmp / "missing.json")])
        self.assertEqual(code, 2)
        self.assertIn("cannot read changes", err)
        code, _, err = self.select(change(), "--label", "bogus")
        self.assertEqual(code, 2)
        self.assertIn("label must be", err)
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
            ss.main([])
        self.assertEqual(raised.exception.code, 2)

    def test_default_argv_is_sys_argv(self) -> None:
        old = sys.argv
        sys.argv = [
            "scale_select.py",
            "bundle-check",
            "--scale",
            "quick-flow",
            "--dir",
            str(BUNDLES / "quick-flow"),
        ]
        self.addCleanup(setattr, sys, "argv", old)
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(ss.main(), 0)
        self.assertIn("COMPLETE", out.getvalue())

    def test_run_as_script(self) -> None:
        old = sys.argv
        sys.argv = [
            "scale_select.py",
            "bundle-check",
            "--scale",
            "quick-flow",
            "--dir",
            str(BUNDLES / "quick-flow"),
        ]
        self.addCleanup(setattr, sys, "argv", old)
        with redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as raised:
            runpy.run_path(
                str(PLUGIN / "scripts" / "scale_select.py"), run_name="__main__"
            )
        self.assertEqual(raised.exception.code, 0)


class BundleCheck(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def copy(self, name: str) -> Path:
        target = self.tmp / name
        shutil.copytree(BUNDLES / name, target)
        return target

    def test_complete_bundles_exit_0(self) -> None:
        for scale in ss.SCALES:
            with self.subTest(scale):
                code, out, _ = run(
                    ["bundle-check", "--scale", scale, "--dir", str(BUNDLES / scale)]
                )
                self.assertEqual(code, 0)
                self.assertTrue(out.endswith("COMPLETE\n"))
                self.assertEqual(scale == "enterprise", "degrade_notes:" in out)
                if scale == "enterprise":
                    self.assertIn("no --ledger", out)

    def test_missing_flag_plan_exits_1(self) -> None:
        code, out, _ = run(
            [
                "bundle-check",
                "--scale",
                "quick-flow",
                "--dir",
                str(BUNDLES / "missing-flag-plan"),
            ]
        )
        self.assertEqual((code, out.strip()), (1, "MISSING: flag-plan.md"))

    def test_higher_scale_needs_more_files(self) -> None:
        missing = ss.bundle_check("enterprise", BUNDLES / "quick-flow")
        self.assertEqual(
            missing,
            [
                "research.md",
                "product-brief.md",
                "architecture.md",
                "implementation-readiness.md",
            ],
        )
        self.assertEqual(
            ss.bundle_check("bmad-method", BUNDLES / "quick-flow"),
            ["research.md", "product-brief.md"],
        )

    def test_missing_prd_heading(self) -> None:
        bundle = self.copy("quick-flow")
        prd = bundle / "prd.md"
        prd.write_text(
            prd.read_text().replace("## Product Scope", "## Scope"), encoding="utf-8"
        )
        self.assertEqual(
            ss.bundle_check("quick-flow", bundle), ["prd.md heading: Product Scope"]
        )

    def test_missing_prd_reports_file_only(self) -> None:
        bundle = self.copy("quick-flow")
        (bundle / "prd.md").unlink()
        self.assertEqual(ss.bundle_check("quick-flow", bundle), ["prd.md"])

    def test_missing_directory(self) -> None:
        missing = ss.bundle_check("quick-flow", self.tmp / "nope")
        self.assertEqual(missing, list(ss.QUICK_FILES))

    def test_migration_plan_required_when_s2(self) -> None:
        bundle = self.copy("quick-flow")
        decision = {"signals": {"S2": True}}
        (bundle / "scale-decision.json").write_text(
            json.dumps(decision), encoding="utf-8"
        )
        self.assertEqual(ss.bundle_check("quick-flow", bundle), ["migration-plan.md"])
        (bundle / "migration-plan.md").write_text("# Migration\n", encoding="utf-8")
        self.assertEqual(ss.bundle_check("quick-flow", bundle), [])

    def test_a_false_s2_needs_no_migration_plan(self) -> None:
        bundle = self.copy("quick-flow")
        (bundle / "scale-decision.json").write_text(
            '{"signals": {"S2": false}}', encoding="utf-8"
        )
        self.assertEqual(ss.bundle_check("quick-flow", bundle), [])

    def test_unreadable_scale_decision(self) -> None:
        bundle = self.copy("quick-flow")
        for text in (
            "{",
            "[]",
            '{"signals": {}}',
            '{"signals": {"S2": "true"}}',
            '{"signals": {"S2": 1}}',
            '{"signals": {"S2": null}}',
        ):
            with self.subTest(text):
                (bundle / "scale-decision.json").write_text(text, encoding="utf-8")
                missing = ss.bundle_check("quick-flow", bundle)
                self.assertEqual(len(missing), 1)
                self.assertIn("scale-decision.json", missing[0])

    def test_verdict_line_required_for_enterprise(self) -> None:
        bundle = self.copy("enterprise")
        (bundle / "implementation-readiness.md").write_text(
            "# Readiness\n", encoding="utf-8"
        )
        self.assertEqual(
            ss.bundle_check("enterprise", bundle),
            ["implementation-readiness.md line: Verdict:"],
        )

    def test_ledger_pass_recorded(self) -> None:
        ledger = BUNDLES / "enterprise" / "ledger.json"
        self.assertEqual(
            ss.bundle_check("enterprise", BUNDLES / "enterprise", ledger), []
        )
        # The ledger is only read for enterprise.
        self.assertEqual(
            ss.bundle_check("quick-flow", BUNDLES / "quick-flow", ledger), []
        )
        bare = self.tmp / "ledger.json"
        bare.write_text(
            json.dumps({"a": [1, {"b": "other"}], "c": None}), encoding="utf-8"
        )
        self.assertEqual(
            ss.bundle_check("enterprise", BUNDLES / "enterprise", bare),
            ["ledger entry: rollout-safety-reviewer pass"],
        )

    def test_ledger_cli_and_unreadable_ledger(self) -> None:
        argv = [
            "bundle-check",
            "--scale",
            "enterprise",
            "--dir",
            str(BUNDLES / "enterprise"),
        ]
        code, out, _ = run(
            [*argv, "--ledger", str(BUNDLES / "enterprise" / "ledger.json")]
        )
        self.assertEqual((code, out.strip()), (0, "COMPLETE"))
        code, _, err = run([*argv, "--ledger", str(self.tmp / "none.json")])
        self.assertEqual(code, 2)
        self.assertIn("cannot read ledger", err)

    def test_bad_scale_is_usage_error(self) -> None:
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
            ss.main(["bundle-check", "--scale", "huge", "--dir", "."])
        self.assertEqual(raised.exception.code, 2)


COST_PROFILE = """cost:
  cap_usd_incl_vat: 125
  vat_percent: 20
  scenario: worst
  price_table:
    server_price_eur: 15.5
    second_region_fee_eur: 5
    usd_per_eur: 1.3
"""


class PlatformList(unittest.TestCase):
    """The short form for platform changes (Story 8.22, FR-46, FR-67)."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.profile = self._write("profile.yml", COST_PROFILE)
        self.selection = self._write(
            "selection.json",
            json.dumps({"components": [{"id": "C-03"}, {"id": "C-01"}]}),
        )

    def _write(self, name: str, text: str) -> str:
        path = self.tmp / name
        path.write_text(text, encoding="utf-8")
        return str(path)

    def _cli(self, *extra: str) -> tuple[int, dict | None, str]:
        code, out, err = run(["platform", "--selection", self.selection, *extra])
        return code, (json.loads(out) if out else None), err

    def test_lists_proofs_drills_and_cost_in_one_list(self) -> None:
        code, data, _ = self._cli("--profile", self.profile)
        self.assertEqual(code, 0)
        assert data is not None
        pairs = [(c["kind"], c["name"]) for c in data["checks"]]
        self.assertIn(("proof", "G7-pulumi"), pairs)
        self.assertIn(("drill", "full-rebuild"), pairs)
        self.assertEqual(pairs[-1], ("cost", "money"))
        self.assertEqual(data["components"], ["C-01", "C-03"])
        owners = {c["name"]: c["components"] for c in data["checks"][:-1]}
        self.assertEqual(owners["G7-pulumi"], ["C-01", "C-03"])
        self.assertTrue(data["ok"])
        self.assertEqual(data["checks"][-1]["total_usd_incl_vat"], "104.52")

    def test_node_count_above_three_adds_the_finding(self) -> None:
        sizes = self._write("sizes.yml", "main_nodes: 4\n")
        code, data, _ = self._cli("--profile", self.profile, "--sizes", sizes)
        assert data is not None
        self.assertEqual(code, 1)
        self.assertTrue(
            any("4 main nodes, the limit is three" in f for f in data["findings"])
        )

    def test_node_count_without_profile(self) -> None:
        sizes = self._write("sizes.yml", "main_nodes: 5\n")
        code, data, _ = self._cli("--sizes", sizes)
        assert data is not None
        self.assertEqual(code, 1)
        self.assertEqual(data["checks"][-1]["name"], "node-count")
        self.assertIn("5 main nodes", data["findings"][0])
        sizes = self._write("sizes.yml", "main_nodes: 3\n")
        self.assertEqual(self._cli("--sizes", sizes)[0], 0)

    def test_node_count_from_nodes_list(self) -> None:
        nodes = "nodes:\n" + "  - name: a\n" * 4
        sizes = self._write("sizes.yml", nodes)
        code, data, _ = self._cli("--sizes", sizes)
        assert data is not None
        self.assertEqual(code, 1)
        self.assertIn("4 main nodes", data["findings"][0])

    def test_no_sizing_input_is_a_cost_row_that_did_not_run(self) -> None:
        code, data, _ = self._cli()
        assert data is not None
        self.assertEqual(code, 0)
        row = data["checks"][-1]
        self.assertEqual(
            (row["name"], row["outcome"], row["reason"]),
            ("node-count", "not run", "no sizing input"),
        )

    def test_malformed_sizes_are_an_input_error(self) -> None:
        for text in ("main_nodes: true\n", "main_nodes: x\n", "nodes: 5\n"):
            sizes = self._write("sizes.yml", text)
            code, _, err = self._cli("--sizes", sizes)
            self.assertEqual(code, 2, text)
            self.assertIn("sizes:", err)

    def test_unknown_id_exits_2(self) -> None:
        self.selection = self._write(
            "bad.json", json.dumps({"components": [{"id": "C-99"}]})
        )
        code, _, err = self._cli()
        self.assertEqual(code, 2)
        self.assertIn("unknown component id: C-99", err)

    def test_bad_selection_shapes_exit_2(self) -> None:
        for text in ("[]", '{"components": [1]}', '{"components": [{"id": 3}]}', "{"):
            self.selection = self._write("bad.json", text)
            self.assertEqual(self._cli()[0], 2, text)

    def test_bad_inputs_exit_2(self) -> None:
        self.assertEqual(self._cli("--sizes", str(self.tmp / "none.yml"))[0], 2)
        self.assertEqual(self._cli("--profile", str(self.tmp / "none.yml"))[0], 2)
        sizes = self._write("sizes.yml", "- a\n")
        self.assertEqual(self._cli("--sizes", sizes)[0], 2)
        bare = self._write("bare.yml", "other: 1\n")
        code, _, err = self._cli("--profile", bare)
        self.assertEqual(code, 2)
        self.assertIn("cost check:", err)
        self.assertEqual(self._cli("--catalog", str(self.tmp / "none.yml"))[0], 2)
        broken = self._write("broken.yml", "components: 1\n")
        code, _, err = self._cli("--catalog", broken)
        self.assertEqual(code, 2)
        self.assertIn("cannot read catalog", err)

    def test_non_mapping_profile_exits_2(self) -> None:
        for text in ("", "- a\n"):
            code, _, err = self._cli("--profile", self._write("p.yml", text))
            self.assertEqual(code, 2, text)
            self.assertIn("profile must be a mapping", err)

    def test_negative_node_count_exits_2(self) -> None:
        sizes = self._write("sizes.yml", "main_nodes: -1\n")
        code, _, err = self._cli("--sizes", sizes)
        self.assertEqual(code, 2)
        self.assertIn("must not be negative", err)

    def test_malformed_catalog_row_exits_2(self) -> None:
        rows = (
            "components:\n  - id: C-01\n    drills: []\n",
            "components:\n  - id: C-01\n    proof: x\n    drills: []\n",
            "components:\n  - id: C-01\n    proof: []\n    drills: [1]\n",
            "components:\n  - id: C-01\n    proof: []\n    drills: ['']\n",
        )
        self.selection = self._write(
            "one.json", json.dumps({"components": [{"id": "C-01"}]})
        )
        for text in rows:
            catalog = self._write("cat.yml", text)
            code, _, err = self._cli("--catalog", catalog)
            self.assertEqual(code, 2, text)
            self.assertIn("catalog: C-01", err)


if __name__ == "__main__":
    unittest.main()
