"""Tests for the best-practice catalog script (Story 8.24, FR-76 to FR-78)."""

from __future__ import annotations

import copy
import io
import json
import re
import runpy
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import best_practice as bp  # noqa: E402
import component_catalog  # noqa: E402
import miniyaml  # noqa: E402

SHIPPED = PLUGIN / "contract" / "best-practices.yml"
SOURCE = {
    "name": "Kubernetes docs",
    "version": "?",
    "url": "https://kubernetes.io/docs",
}


def rule(rid: str, **over: Any) -> dict[str, Any]:
    area = rid.split("-")[1]
    base: dict[str, Any] = {
        "id": rid,
        "area": area,
        "title": f"title of {rid}",
        "statement": f"statement of {rid}",
        "source": dict(SOURCE),
        "severity": "blocking",
        "applies_to": ["C-18"],
        "check": {"kind": "gate", "gate": "G3"},
        "owner": "k8s-quality-reviewer",
        "org_ref": "",
        "status": "active",
    }
    base.update(over)
    return base


def review(reviewer: str) -> dict[str, str]:
    return {"kind": "review", "reviewer": reviewer, "evidence": "a file and line"}


def fixture() -> dict[str, Any]:
    return {
        "catalog_version": 1,
        "rules": [
            rule("BP-K8S-01", applies_to=["C-18", "charts/**"]),
            rule(
                "BP-SEC-02",
                owner="security-reviewer",
                applies_to=["L5"],
                check={"kind": "gate", "gate": "G1"},
            ),
            rule(
                "BP-GITOPS-06",
                owner="rollout-safety-reviewer",
                applies_to=["C-19"],
                check=review("rollout-safety-reviewer"),
            ),
            rule(
                "BP-SRE-01",
                owner="fr-nfr-reviewer",
                severity="major",
                applies_to=["L6"],
                check=review("fr-nfr-reviewer"),
            ),
            rule(
                "BP-SRE-09",
                owner="fr-nfr-reviewer",
                applies_to=["platform/**"],
                check={"kind": "gate", "gate": "cost-check"},
            ),
            rule(
                "BP-SRE-04",
                owner="fr-nfr-reviewer",
                severity="advisory",
                applies_to=["C-18"],
                check=review("fr-nfr-reviewer"),
            ),
            rule(
                "BP-K8S-09",
                status="retired",
                reason="superseded by BP-K8S-01",
                applies_to=["C-18"],
            ),
        ],
    }


def run(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = bp.main(argv)
    return code, out.getvalue(), err.getvalue()


class Workspace:
    def __init__(self, test: unittest.TestCase) -> None:
        tmp = tempfile.TemporaryDirectory()
        test.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def write(self, name: str, data: Any) -> str:
        path = self.root / name
        text = data if isinstance(data, str) else miniyaml.dumps(data)
        path.write_text(text, encoding="utf-8")
        return str(path)

    def catalog(self, data: dict[str, Any] | None = None) -> str:
        return self.write("catalog.yml", data or fixture())


class Validate(unittest.TestCase):
    def setUp(self) -> None:
        self.ws = Workspace(self)

    def mutated(self, change: Any) -> tuple[int, str]:
        data = fixture()
        change(data["rules"])
        code, _, err = run(["validate", "--catalog", self.ws.catalog(data)])
        return code, err

    def test_fixture_is_valid(self) -> None:
        code, out, _ = run(["validate", self.ws.catalog()])
        self.assertEqual((code, out), (0, "VALID: 7 rules, 4 areas\n"))

    def test_each_mutation_names_the_rule(self) -> None:
        def key(name: str, value: Any) -> Any:
            return lambda rules: rules[0].__setitem__(name, value)

        def drop(name: str) -> Any:
            return lambda rules: rules[0].pop(name)

        cases = {
            "duplicate": lambda rules: rules.append(copy.deepcopy(rules[0])),
            "owner": key("owner", "somebody"),
            "gate": key("check", {"kind": "gate", "gate": "G99"}),
            "gate-list": key("check", {"kind": "gate", "gate": ["G2"]}),
            "source": drop("source"),
            "no-url": key("source", {**SOURCE, "url": ""}),
            "http": key("source", {**SOURCE, "url": "http://x.test"}),
            "bad-source": key("source", "text"),
            "no-check": key("check", {"kind": "none"}),
            "critical": key("severity", "critical"),
            "active-with-reason": key("reason", "why"),
            "status": key("status", "gone"),
            "long-row": key("statement", "x" * 300),
            "area": key("area", "SEC"),
            "title": key("title", " "),
            "org": key("org_ref", 7),
            "extra": key("surprise", 1),
            "gate-extra": key("check", {"kind": "gate", "gate": "G1", "x": 1}),
            "review-extra": key("check", {"kind": "review", "reviewer": "x"}),
            "reviewer": key("check", review("nobody")),
            "evidence": key("check", {**review("fr-nfr-reviewer"), "evidence": ""}),
            "empty-applies": key("applies_to", []),
            "applies-type": key("applies_to", [3]),
            "applies-glob": key("applies_to", ["../x"]),
        }
        for name, change in cases.items():
            with self.subTest(case=name):
                code, err = self.mutated(change)
                self.assertEqual(code, 1)
                self.assertIn("BP-K8S-01", err)

    def test_retired_rule_without_a_reason(self) -> None:
        code, err = self.mutated(lambda rules: rules[6].pop("reason"))
        self.assertEqual(code, 1)
        self.assertIn("BP-K8S-09: a retired rule needs a reason", err)

    def test_deleted_rule_against_previous_release(self) -> None:
        previous = self.ws.write("previous.yml", fixture())
        data = fixture()
        del data["rules"][1]
        path = self.ws.write("new.yml", data)
        code, _, err = run(["validate", path, "--previous", previous])
        self.assertEqual(code, 1)
        self.assertIn("BP-SEC-02: deleted since the previous release", err)
        self.assertEqual(run(["validate", previous, "--previous", previous])[0], 0)

    def test_top_level_problems(self) -> None:
        cases = {
            "list": [],
            "keys": {"rules": []},
            "version": {"catalog_version": 2, "rules": []},
            "rules": {"catalog_version": 1, "rules": 5},
            "rule-type": {"catalog_version": 1, "rules": ["x"]},
            "id": {"catalog_version": 1, "rules": [{"id": "BP-ZZ-01"}]},
            "id-type": {"catalog_version": 1, "rules": [{"id": 3}]},
            "missing": {"catalog_version": 1, "rules": [{"id": "BP-K8S-01"}]},
        }
        for name, data in cases.items():
            with self.subTest(case=name):
                code, _, err = run(["validate", self.ws.write("x.yml", data)])
                self.assertEqual(code, 1, err)

    def test_usage_errors(self) -> None:
        missing = str(self.ws.root / "missing.yml")
        self.assertEqual(run(["validate", missing])[0], 2)
        self.assertEqual(run(["validate", self.ws.write("bad.yml", "a: [")])[0], 2)
        previous = self.ws.write("p.yml", {"x": 1})
        self.assertEqual(
            run(["validate", self.ws.catalog(), "--previous", previous])[0], 2
        )
        previous = self.ws.write("q.yml", {"rules": [1, {"id": "BP-K8S-01"}]})
        self.assertEqual(
            run(["validate", self.ws.catalog(), "--previous", previous])[0], 0
        )
        with self.assertRaises(SystemExit) as raised:
            run([])
        self.assertEqual(raised.exception.code, 2)

    def test_default_catalog_path(self) -> None:
        self.assertEqual(bp.CATALOG, SHIPPED)
        if SHIPPED.exists():
            self.assertEqual(run(["validate"])[0], 0)

    def test_gates_come_from_the_qa_rows(self) -> None:
        for gate in ("G1", "G3", "G7-pulumi", "G7-host", "R5-cluster", "cost-check"):
            self.assertIn(gate, bp.KNOWN_GATES)
        for name in ("DE", "etcd-restore", "full-rebuild", "pitr-restore"):
            self.assertNotIn(name, bp.KNOWN_GATES)

    def test_suffixed_gate_reads_its_ledger_row(self) -> None:
        self.assertEqual(bp._ledger_row("G7-pulumi"), "G7")
        self.assertEqual(bp._ledger_row("G3"), "G3")
        self.assertEqual(bp._ledger_row("R5-cluster"), "R5-cluster")

    def test_row_limit(self) -> None:
        data = fixture()
        data["rules"][0]["statement"] = "x" * 200
        self.assertEqual(run(["validate", self.ws.catalog(data)])[0], 0)
        size = len(bp._row(data["rules"][0]).encode())
        data["rules"][0]["statement"] = "x" * (200 + bp.ROW_LIMIT - size + 1)
        self.assertEqual(run(["validate", self.ws.catalog(data)])[0], 1)
        data["rules"][0]["statement"] = "x" * (200 + bp.ROW_LIMIT - size)
        self.assertEqual(run(["validate", self.ws.catalog(data)])[0], 0)


class Git:
    def __init__(self, test: unittest.TestCase) -> None:
        tmp = tempfile.TemporaryDirectory()
        test.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "-q")

    def git(self, *args: str) -> str:
        done = subprocess.run(
            [
                "git",
                "-C",
                str(self.root),
                "-c",
                "user.name=t",
                "-c",
                "user.email=t@x.test",
                "-c",
                "commit.gpgsign=false",
                *args,
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        return done.stdout.strip()

    def commit(self, files: dict[str, str]) -> str:
        for rel, text in files.items():
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "change")
        return self.git("rev-parse", "HEAD")


class Select(unittest.TestCase):
    def setUp(self) -> None:
        self.ws = Workspace(self)
        self.catalog = self.ws.catalog()

    def select(self, *argv: str) -> tuple[int, list[str], str]:
        code, out, err = run(["select", "--catalog", self.catalog, *argv])
        return code, [line.split(" ")[0] for line in out.splitlines()], err

    def test_components_select_by_id_and_layer(self) -> None:
        self.assertEqual(
            self.select("--components", "C-18"),
            (0, ["BP-K8S-01", "BP-SRE-04"], ""),
        )
        code, ids, _ = self.select("--components", "C-19,C-25")
        self.assertEqual((code, ids), (0, ["BP-GITOPS-06", "BP-SRE-01"]))
        self.assertEqual(self.select("--components", "C-21")[1], ["BP-SEC-02"])

    def test_retired_and_unmatched_rules_are_never_selected(self) -> None:
        self.assertNotIn("BP-K8S-09", self.select("--components", "C-18")[1])
        self.assertEqual(self.select("--components", "C-34")[1], [])
        self.assertEqual(self.select("--components", ",")[1], [])

    def test_components_ignore_globs(self) -> None:
        self.assertNotIn("BP-SRE-09", self.select("--components", "C-17")[1])

    def test_unknown_component_is_a_usage_error(self) -> None:
        code, _, err = self.select("--components", "C-99")
        self.assertEqual(code, 2)
        self.assertIn("C-99", err)

    def test_changes_select_by_component_layer_and_glob(self) -> None:
        paths = self.ws.write(
            "changes.txt", "# comment\ncharts/vilna-service/values.yaml\n\n"
        )
        self.assertEqual(self.select("--changes", paths)[1], ["BP-K8S-01", "BP-SRE-04"])
        glob_only = self.ws.write("glob.txt", "charts/other/x.yaml\n")
        self.assertEqual(self.select("--changes", glob_only)[1], ["BP-K8S-01"])
        platform = self.ws.write("platform.txt", "platform/versions.yaml\n")
        self.assertEqual(
            self.select("--changes", platform)[1],
            ["BP-SRE-09"],
        )

    def test_documentation_only_diff_selects_nothing(self) -> None:
        docs = self.ws.write("docs.txt", "docs/guide.md\nREADME.md\n")
        code, out, _ = run(["select", "--catalog", self.catalog, "--changes", docs])
        self.assertEqual((code, out), (0, ""))

    def test_output_is_sorted_and_deterministic(self) -> None:
        paths = self.ws.write(
            "a.txt", "platform/versions.yaml\ncharts/vilna-service/a\n"
        )
        first = run(["select", "--catalog", self.catalog, "--changes", paths])
        second = run(["select", "--catalog", self.catalog, "--changes", paths])
        self.assertEqual(first, second)
        ids = [line.split(" ")[0] for line in first[1].splitlines()]
        self.assertEqual(ids, sorted(ids))
        self.assertIn(" | blocking | k8s-quality-reviewer | gate:G3 | ", first[1])

    def test_diff_range(self) -> None:
        repo = Git(self)
        base = repo.commit({"README.md": "x"})
        head = repo.commit({"charts/vilna-service/values.yaml": "x"})
        code, ids, _ = self.select(
            "--diff", f"{base}..{head}", "--root", str(repo.root)
        )
        self.assertEqual((code, ids), (0, ["BP-K8S-01", "BP-SRE-04"]))
        for spec in ("main", "nope..HEAD"):
            with self.subTest(spec=spec):
                code = self.select("--diff", spec, "--root", str(repo.root))[0]
                self.assertEqual(code, 2)

    def test_invalid_catalog_is_refused(self) -> None:
        data = fixture()
        data["rules"][0]["owner"] = "x"
        self.catalog = self.ws.write("bad.yml", data)
        code, _, err = self.select("--components", "C-18")
        self.assertEqual(code, 2)
        self.assertIn("invalid", err)

    def test_unreadable_component_catalog(self) -> None:
        bad = self.ws.write("components.yml", "components: 3\n")
        code, _, _ = self.select("--components", "C-18", "--catalog-components", bad)
        self.assertEqual(code, 2)

    def test_shipped_component_catalog_default(self) -> None:
        self.assertTrue(Path(component_catalog.CATALOG).exists())

    def test_single_component_selection_stays_small(self) -> None:
        if not SHIPPED.exists():
            self.assertFalse(SHIPPED.exists())
            return
        for row in component_catalog._components(str(component_catalog.CATALOG)):
            code, out, _ = run(["select", "--components", row["id"]])
            self.assertEqual(code, 0)
            self.assertLessEqual(len(out.splitlines()), 25, row["id"])


class Show(unittest.TestCase):
    def test_show_prints_the_rule(self) -> None:
        ws = Workspace(self)
        catalog = ws.catalog()
        code, out, _ = run(["show", "BP-K8S-01", "--catalog", catalog])
        self.assertEqual(code, 0)
        self.assertEqual(miniyaml.loads(out)["id"], "BP-K8S-01")
        self.assertEqual(run(["show", "BP-K8S-09", "--catalog", catalog])[0], 0)
        code, _, err = run(["show", "BP-K8S-77", "--catalog", catalog])
        self.assertEqual(code, 1)
        self.assertIn("BP-K8S-77", err)


def v(rule_id: str, verdict: str = "pass", **fields: str) -> dict[str, str]:
    row = {"rule": rule_id, "reviewer": "k8s-quality-reviewer", "verdict": verdict}
    if verdict in ("pass", "fail"):
        row["evidence"] = "charts/a/values.yaml:3"
    row.update(fields)
    return row


class Check(unittest.TestCase):
    def setUp(self) -> None:
        self.ws = Workspace(self)
        self.catalog = self.ws.catalog()
        self.ids = ["BP-K8S-01", "BP-SEC-02", "BP-GITOPS-06", "BP-SRE-01"]

    def selection(self, ids: list[str] | None = None) -> str:
        return self.ws.write(
            "selection.txt", "".join(f"{i} | x | y\n" for i in ids or self.ids)
        )

    def good(self) -> list[dict[str, str]]:
        return [
            v("BP-K8S-01"),
            v("BP-SEC-02", reviewer="security-reviewer"),
            v("BP-GITOPS-06", reviewer="rollout-safety-reviewer"),
            v(
                "BP-SRE-01",
                "not applicable",
                reviewer="fr-nfr-reviewer",
                reason="no service in the diff",
            ),
        ]

    def check(
        self, rows: list[dict[str, str]], *extra: str, ids: list[str] | None = None
    ) -> tuple[int, str, str]:
        verdicts = self.ws.write("verdicts.yml", {"verdicts": rows})
        return run(
            [
                "check",
                "--catalog",
                self.catalog,
                "--verdicts",
                verdicts,
                "--selection",
                self.selection(ids),
                *extra,
            ]
        )

    STATUS = (
        "best-practices: {a} applicable, {p} pass, "
        "{n} not applicable, {b} blocking fail"
    )

    def status(self, code: int, out: str, a: int, p: int, n: int, b: int) -> None:
        self.assertIn(self.STATUS.format(a=a, p=p, n=n, b=b), out)
        self.assertEqual(out.splitlines()[-1], self.STATUS.format(a=a, p=p, n=n, b=b))

    def test_all_rules_with_verdicts_pass(self) -> None:
        code, out, err = self.check(self.good())
        self.assertEqual((code, err), (0, ""))
        self.status(code, out, 4, 3, 1, 0)

    def test_empty_selection_reads_zero_applicable(self) -> None:
        verdicts = self.ws.write("v.yml", {"verdicts": []})
        selection = self.ws.write("s.txt", "# nothing\n")
        code, out, _ = run(
            [
                "check",
                "--catalog",
                self.catalog,
                "--verdicts",
                verdicts,
                "--selection",
                selection,
            ]
        )
        self.assertEqual(code, 0)
        self.status(code, out, 0, 0, 0, 0)

    def test_silent_skip_exits_one_naming_the_rule(self) -> None:
        code, out, err = self.check(self.good()[:3])
        self.assertEqual(code, 1)
        self.assertIn("BP-SRE-01: no verdict", err)
        self.status(code, out, 4, 3, 0, 0)

    def test_not_applicable_needs_a_reason(self) -> None:
        rows = self.good()
        rows[3]["reason"] = ""
        code, _, err = self.check(rows)
        self.assertEqual(code, 1)
        self.assertIn("BP-SRE-01: a not applicable verdict needs a reason", err)

    def test_blocking_fail_blocks(self) -> None:
        rows = self.good()
        rows[0] = v("BP-K8S-01", "fail")
        code, out, err = self.check(rows)
        self.assertEqual(code, 1)
        self.assertIn("BP-K8S-01: blocking fail", err)
        self.status(code, out, 4, 2, 1, 1)

    def test_major_fail_blocks_unless_escalated(self) -> None:
        rows = self.good()
        rows[3] = v("BP-SRE-01", "fail", reviewer="fr-nfr-reviewer")
        code, out, _ = self.check(rows)
        self.assertEqual(code, 1)
        self.status(code, out, 4, 3, 0, 1)
        for text in (
            "maintainer decision 12",
            "someone@example.org",
            "see #12",
            "acme/platform#",
            "@",
        ):
            rows[3]["escalation"] = text
            with self.subTest(escalation=text):
                code, out, _ = self.check(rows)
                self.assertEqual(code, 1)
                self.status(code, out, 4, 3, 0, 1)
        for text in ("acme/platform#12", "@maintainer-1", "ask @octo-cat (owner)"):
            rows[3]["escalation"] = text
            with self.subTest(escalation=text):
                self.assertEqual(self.check(rows)[0], 0)
        rows[3]["escalation"] = "acme/platform#12"
        code, out, _ = self.check(rows)
        self.assertEqual(code, 0)
        self.assertIn("BP-SRE-01: major fail with a maintainer escalation", out)
        self.status(code, out, 4, 3, 0, 0)

    def test_advisory_fail_is_reported_only(self) -> None:
        ids = ["BP-SRE-04"]
        rows = [v("BP-SRE-04", "fail", reviewer="fr-nfr-reviewer")]
        code, out, _ = self.check(rows, ids=ids)
        self.assertEqual(code, 0)
        self.assertIn("BP-SRE-04: advisory fail, reported only", out)
        self.status(code, out, 1, 0, 0, 0)

    def test_gate_disagreement_with_the_qa_result(self) -> None:
        def ledger(*rows: tuple[str, str]) -> str:
            data = {"rows": [{"name": n, "outcome": o, "reason": ""} for n, o in rows]}
            return self.ws.write(
                f"ledger-{len(list(self.ws.root.glob('ledger-*')))}.json",
                json.dumps(data),
            )

        agree = ledger(("G3", "passed"), ("G1", "passed"))
        self.assertEqual(self.check(self.good(), "--qa", agree)[0], 0)
        failed = ledger(("G3", "failed"), ("G1", "passed"))
        code, _, err = self.check(self.good(), "--qa", failed)
        self.assertEqual(code, 1)
        self.assertIn("BP-K8S-01: pass disagrees with QA gate G3: failed", err)
        missing = ledger(("G1", "passed"))
        code, _, err = self.check(self.good(), "--qa", missing)
        self.assertIn("BP-K8S-01: pass disagrees with QA gate G3: no row", err)
        rows = self.good()
        rows[0] = v("BP-K8S-01", "fail")
        code, _, err = self.check(rows, "--qa", agree)
        self.assertIn("BP-K8S-01: fail disagrees with QA gate G3: passed", err)
        code, _, err = self.check(rows, "--qa", failed)
        self.assertNotIn("disagrees", err)

    def test_qa_ledger_errors(self) -> None:
        bad = self.ws.write("bad.json", "{")
        self.assertEqual(self.check(self.good(), "--qa", bad)[0], 2)
        wrong = self.ws.write("wrong.json", json.dumps({"rows": [1]}))
        self.assertEqual(self.check(self.good(), "--qa", wrong)[0], 2)

    def test_two_reviewers_one_finding(self) -> None:
        rows = self.good()
        rows.insert(0, v("BP-K8S-01", "fail", reviewer="security-reviewer", file="a"))
        rows[1] = v("BP-K8S-01", "pass", file="a")
        code, out, _ = self.check(rows)
        self.assertEqual(code, 0)
        self.status(code, out, 4, 3, 1, 0)
        again = self.good()
        again.append(v("BP-K8S-01", "pass", reviewer="security-reviewer"))
        code, out, _ = self.check(again)
        self.assertEqual(code, 0)
        self.status(code, out, 4, 3, 1, 0)

    def test_non_owner_rows_merge_to_the_worst_outcome_in_any_order(self) -> None:
        for first, second in (("pass", "fail"), ("fail", "pass")):
            rows = self.good()
            rows[0] = v("BP-K8S-01", first, reviewer="security-reviewer", file="a")
            rows.append(
                v("BP-K8S-01", second, reviewer="rollout-safety-reviewer", file="a")
            )
            code, out, _ = self.check(rows)
            self.assertEqual(code, 1, (first, second))
            self.status(code, out, 4, 2, 1, 1)

    def test_not_applicable_never_hides_a_non_owner_pass(self) -> None:
        for first, second in (("not applicable", "pass"), ("pass", "not applicable")):
            rows = self.good()
            rows[0] = v(
                "BP-K8S-01", first, reviewer="security-reviewer", file="a", reason="r"
            )
            rows.append(
                v(
                    "BP-K8S-01",
                    second,
                    reviewer="rollout-safety-reviewer",
                    file="a",
                    reason="r",
                )
            )
            code, out, _ = self.check(rows)
            self.assertEqual(code, 0)
            self.status(code, out, 4, 3, 1, 0)

    def test_the_same_finding_raised_twice_counts_once(self) -> None:
        rows = self.good()
        rows[0] = v("BP-K8S-01", "fail", file="a")
        rows.append(v("BP-K8S-01", "fail", file="a", reviewer="security-reviewer"))
        code, out, err = self.check(rows)
        self.assertEqual(code, 1)
        self.assertEqual(err.count("BP-K8S-01: blocking fail"), 1)
        self.status(code, out, 4, 2, 1, 1)

    def covered(self, owner_verdict: str, **over: str) -> tuple[int, str, str]:
        rows = self.good()
        rows[0] = v("BP-K8S-01", owner_verdict, finding="F-1", **over)
        rows[3] = v("BP-SRE-01", "pass", reviewer="fr-nfr-reviewer")
        rows.append(
            v(
                "BP-K8S-01",
                "covered",
                reviewer="fr-nfr-reviewer",
                file="b",
                covers="F-1",
                **over,
            )
        )
        return self.check(rows)

    def test_covered_takes_the_owner_outcome(self) -> None:
        code, out, _ = self.covered("pass")
        self.assertEqual(code, 0)
        self.status(code, out, 4, 4, 0, 0)
        code, out, _ = self.covered("not applicable", reason="no chart")
        self.assertEqual(code, 0)
        self.status(code, out, 4, 3, 1, 0)

    def test_covered_blocking_fail_counts(self) -> None:
        code, out, err = self.covered("fail")
        self.assertEqual(code, 1)
        self.assertIn("BP-K8S-01: blocking fail", err)
        self.status(code, out, 4, 3, 0, 1)

    def test_covered_with_a_missing_finding_exits_one(self) -> None:
        rows = self.good()
        rows[0] = v("BP-K8S-01", "covered", reviewer="fr-nfr-reviewer", covers="F-9")
        code, _, err = self.check(rows)
        self.assertEqual(code, 1)
        self.assertIn("BP-K8S-01: covers 'F-9', which is not a finding", err)

    def test_covered_must_point_at_the_owner_finding(self) -> None:
        rows = self.good()
        rows[1] = v("BP-SEC-02", reviewer="security-reviewer", finding="F-2")
        rows[0] = v("BP-K8S-01", "covered", reviewer="fr-nfr-reviewer", covers="F-2")
        _, _, err = self.check(rows)
        self.assertIn("which is not the owner finding", err)
        rows[0] = v("BP-K8S-01", "pass", reviewer="security-reviewer", finding="F-3")
        rows.append(
            v(
                "BP-K8S-01",
                "covered",
                reviewer="fr-nfr-reviewer",
                file="z",
                covers="F-3",
            )
        )
        _, _, err = self.check(rows)
        self.assertIn("which is not the owner finding", err)
        rows = self.good()
        rows[0] = v("BP-K8S-01", "covered", finding="F-4", covers="F-4")
        _, _, err = self.check(rows)
        self.assertIn("no outcome of its own", err)

    def test_covered_needs_a_reference(self) -> None:
        rows = self.good()
        rows[0] = v("BP-K8S-01", "covered", reviewer="fr-nfr-reviewer")
        self.assertIn("needs the owner finding id", self.check(rows)[2])

    def test_fr_nfr_fail_on_a_foreign_rule_is_rejected(self) -> None:
        rows = self.good()
        rows[0] = v("BP-K8S-01", "fail", reviewer="fr-nfr-reviewer")
        code, _, err = self.check(rows)
        self.assertEqual(code, 1)
        self.assertIn("BP-K8S-01: fr-nfr-reviewer may not record fail", err)

    def test_row_problems(self) -> None:
        cases = {
            "unselected": (v("BP-SRE-04"), "not selected"),
            "reviewer": (v("BP-K8S-01", reviewer="nobody"), "not a known reviewer"),
            "verdict": (v("BP-K8S-01", "maybe"), "is not one of"),
            "evidence": (v("BP-K8S-01", evidence=""), "needs evidence"),
        }
        for name, (row, text) in cases.items():
            with self.subTest(case=name):
                rows = [row, *self.good()[1:]]
                code, _, err = self.check(rows)
                self.assertEqual(code, 1)
                self.assertIn(text, err)

    def test_selection_and_verdict_file_errors(self) -> None:
        verdicts = self.ws.write("v.yml", {"verdicts": []})

        def go(selection: str, verdicts_path: str = verdicts) -> int:
            return run(
                [
                    "check",
                    "--catalog",
                    self.catalog,
                    "--verdicts",
                    verdicts_path,
                    "--selection",
                    self.ws.write("sel.txt", selection),
                ]
            )[0]

        self.assertEqual(go("not a rule\n"), 2)
        self.assertEqual(go("BP-K8S-77 | x\n"), 2)
        self.assertEqual(go("BP-K8S-09 | x\n"), 2)
        self.assertEqual(go("BP-K8S-01\n", self.ws.write("l.yml", {"x": 1})), 2)
        self.assertEqual(
            go("BP-K8S-01\n", self.ws.write("l.yml", {"verdicts": [1]})), 2
        )
        row = {"verdicts": [{"rule": "BP-K8S-01", "evidence": 3}]}
        self.assertEqual(go("BP-K8S-01\n", self.ws.write("l.yml", row)), 2)
        row = {"verdicts": [{"rule": "BP-K8S-01", "reviewer": None}]}
        self.assertEqual(go("BP-K8S-01\n", self.ws.write("l.yml", row)), 1)


class ShippedCatalogPart1(unittest.TestCase):
    """The K8S, HELM, SEC and GITOPS rules of the shipped catalog (Story 8.25)."""

    COUNTS = {"K8S": 10, "HELM": 7, "SEC": 9, "GITOPS": 8}
    PROMOTION = {
        "BP-GITOPS-03",
        "BP-GITOPS-04",
        "BP-GITOPS-05",
        "BP-GITOPS-06",
    }
    OWNER_OF_AREA = {
        "K8S": "k8s-quality-reviewer",
        "HELM": "k8s-quality-reviewer",
        "SEC": "security-reviewer",
    }

    @classmethod
    def rules(cls) -> list[dict[str, Any]]:
        data = miniyaml.loads(SHIPPED.read_text(encoding="utf-8"))
        return [r for r in data["rules"] if r["area"] in cls.COUNTS]

    def test_validate_exits_zero_on_the_full_catalog(self) -> None:
        code, out, err = run(["validate"])
        self.assertEqual((code, err), (0, ""))
        self.assertIn("VALID: 68 rules, 8 areas", out)

    def test_counts_per_area(self) -> None:
        found: dict[str, int] = {}
        for rule_ in self.rules():
            found[rule_["area"]] = found.get(rule_["area"], 0) + 1
        self.assertEqual(found, self.COUNTS)
        self.assertEqual(len(self.rules()), 34)
        ids = [r["id"] for r in self.rules()]
        self.assertEqual(len(ids), len(set(ids)))
        for area, count in self.COUNTS.items():
            expected = [f"BP-{area}-{n:02d}" for n in range(1, count + 1)]
            self.assertEqual(sorted(i for i in ids if f"-{area}-" in i), expected)

    def test_every_rule_has_a_confirmed_public_source(self) -> None:
        for rule_ in self.rules():
            with self.subTest(rule=rule_["id"]):
                source = rule_["source"]
                for key in ("name", "version", "url"):
                    self.assertTrue(str(source[key]).strip())
                self.assertNotIn("?", source["version"])
                self.assertTrue(source["url"].startswith("https://"))

    def test_owners_follow_the_division(self) -> None:
        for rule_ in self.rules():
            with self.subTest(rule=rule_["id"]):
                self.assertEqual(rule_["status"], "active")
                self.assertIn(rule_["owner"], bp.OWNERS)
                area = rule_["area"]
                if area in self.OWNER_OF_AREA:
                    self.assertEqual(rule_["owner"], self.OWNER_OF_AREA[area])
                elif rule_["id"] in self.PROMOTION:
                    self.assertEqual(rule_["owner"], "rollout-safety-reviewer")
                else:
                    self.assertEqual(rule_["owner"], "fr-nfr-reviewer")
        owners = {r["id"]: r["owner"] for r in self.rules()}
        self.assertEqual(
            {i for i, o in owners.items() if o == "rollout-safety-reviewer"},
            self.PROMOTION,
        )

    def test_k8s_01_names_gate_g3_and_a_missing_limit_fails(self) -> None:
        rule_ = next(r for r in self.rules() if r["id"] == "BP-K8S-01")
        self.assertEqual(rule_["check"], {"kind": "gate", "gate": "G3"})
        self.assertEqual(rule_["severity"], "blocking")
        self.assertIn("memory", rule_["statement"])
        ws = Workspace(self)
        changes = ws.write(
            "changes.txt", "charts/vilna-service/templates/deploy.yaml\n"
        )
        code, out, _ = run(["select", "--changes", changes])
        self.assertEqual(code, 0)
        row = next(x for x in out.splitlines() if x.startswith("BP-K8S-01 "))
        self.assertIn("| gate:G3 |", row)
        self.assertNotIn("G2", row)
        selection = ws.write("selection.txt", row + "\n")
        verdicts = ws.write(
            "verdicts.yml",
            {"verdicts": [v("BP-K8S-01", "fail", evidence="deploy.yaml:12 no limit")]},
        )
        code, _, err = run(["check", "--verdicts", verdicts, "--selection", selection])
        self.assertEqual(code, 1)
        self.assertIn("BP-K8S-01", err)

    def test_blocking_count_of_the_four_areas_is_recorded(self) -> None:
        by_area: dict[str, int] = {}
        for rule_ in self.rules():
            if rule_["severity"] == "blocking":
                by_area[rule_["area"]] = by_area.get(rule_["area"], 0) + 1
        self.assertEqual(by_area, {"K8S": 4, "HELM": 3, "SEC": 6, "GITOPS": 5})
        self.assertEqual(sum(by_area.values()), 18)

    def test_rules_state_no_version_literal(self) -> None:
        import test_version_literals as literals

        for rule_ in self.rules():
            text = "\n".join(
                [
                    rule_["title"],
                    rule_["statement"],
                    rule_["check"].get("evidence", ""),
                    *rule_["applies_to"],
                ]
            )
            with self.subTest(rule=rule_["id"]):
                self.assertEqual(literals.find_literals(text), [])

    def test_a_single_component_selection_stays_small(self) -> None:
        catalog = str(SHIPPED)
        for number in range(1, 38):
            component = f"C-{number:02d}"
            with self.subTest(component=component):
                code, out, _ = run(
                    ["select", "--catalog", catalog, "--components", component]
                )
                self.assertEqual(code, 0)
                self.assertLessEqual(len(out.splitlines()), 18)


class ShippedCatalogFull(unittest.TestCase):
    """The whole shipped catalog: 68 rules in 8 areas (Story 8.26, NFR-36)."""

    COUNTS = {
        "K8S": 10,
        "HELM": 7,
        "IAC": 8,
        "CF": 7,
        "GITOPS": 8,
        "SEC": 9,
        "DATA": 8,
        "SRE": 11,
    }
    BLOCKING = {
        "K8S": 4,
        "HELM": 3,
        "IAC": 4,
        "CF": 4,
        "GITOPS": 5,
        "SEC": 6,
        "DATA": 6,
        "SRE": 5,
    }
    CF_SECURITY = {
        "BP-CF-02",
        "BP-CF-03",
        "BP-CF-04",
        "BP-CF-05",
        "BP-CF-06",
        "BP-CF-07",
    }
    DATA_ROLLOUT = {"BP-DATA-01", "BP-DATA-02", "BP-DATA-07", "BP-DATA-08"}
    ROW_BUDGET = 20000
    COMPONENTS = [f"C-{n:02d}" for n in range(1, 38)]

    @classmethod
    def rules(cls) -> list[dict[str, Any]]:
        data = miniyaml.loads(SHIPPED.read_text(encoding="utf-8"))
        return list(data["rules"])

    def test_validate_exits_zero_with_sixty_eight_active_rules(self) -> None:
        code, out, err = run(["validate"])
        self.assertEqual((code, err), (0, ""))
        self.assertIn("VALID: 68 rules, 8 areas", out)
        rules = self.rules()
        self.assertEqual(len(rules), 68)
        self.assertEqual({r["status"] for r in rules}, {"active"})
        found: dict[str, int] = {}
        for rule_ in rules:
            found[rule_["area"]] = found.get(rule_["area"], 0) + 1
        self.assertEqual(found, self.COUNTS)
        ids = [r["id"] for r in rules]
        self.assertEqual(len(ids), len(set(ids)))
        for area, count in self.COUNTS.items():
            expected = [f"BP-{area}-{n:02d}" for n in range(1, count + 1)]
            self.assertEqual(sorted(i for i in ids if f"-{area}-" in i), expected)

    def test_about_forty_rules_are_blocking(self) -> None:
        by_area: dict[str, int] = {}
        for rule_ in self.rules():
            if rule_["severity"] == "blocking":
                by_area[rule_["area"]] = by_area.get(rule_["area"], 0) + 1
        self.assertEqual(by_area, self.BLOCKING)
        self.assertEqual(sum(by_area.values()), 37)

    def test_every_rule_has_a_source_and_one_owner(self) -> None:
        for rule_ in self.rules():
            with self.subTest(rule=rule_["id"]):
                source = rule_["source"]
                for key in ("name", "version", "url"):
                    self.assertTrue(str(source[key]).strip())
                self.assertNotIn("?", source["version"])
                self.assertTrue(source["url"].startswith("https://"))
                self.assertIn(rule_["owner"], bp.OWNERS)

    def test_owner_division_of_the_new_areas(self) -> None:
        for rule_ in self.rules():
            area, rid, owner = rule_["area"], rule_["id"], rule_["owner"]
            with self.subTest(rule=rid):
                if area == "DATA":
                    rollout = rid in self.DATA_ROLLOUT
                    expected = (
                        "rollout-safety-reviewer" if rollout else "fr-nfr-reviewer"
                    )
                    self.assertEqual(owner, expected)
                elif area == "CF":
                    secure = rid in self.CF_SECURITY
                    expected = "security-reviewer" if secure else "fr-nfr-reviewer"
                    self.assertEqual(owner, expected)
                elif area in ("IAC", "SRE"):
                    self.assertEqual(owner, "fr-nfr-reviewer")

    def test_review_checks_name_a_known_reviewer(self) -> None:
        for rule_ in self.rules():
            check = rule_["check"]
            if check["kind"] == "review":
                with self.subTest(rule=rule_["id"]):
                    self.assertIn(check["reviewer"], bp.OWNERS)
                    self.assertTrue(check["evidence"].strip())

    def test_named_examples_of_the_architecture_table(self) -> None:
        by_id = {r["id"]: r for r in self.rules()}
        expected: dict[str, tuple[str, dict[str, str] | None]] = {
            "BP-IAC-03": ("blocking", {"kind": "gate", "gate": "G7-pulumi"}),
            "BP-CF-02": ("blocking", {"kind": "gate", "gate": "G7-host"}),
            "BP-CF-05": ("major", None),
            "BP-SRE-01": ("major", None),
            "BP-SRE-04": ("major", None),
            "BP-SRE-09": ("blocking", {"kind": "gate", "gate": "cost-check"}),
        }
        for rid, (severity, check) in expected.items():
            with self.subTest(rule=rid):
                self.assertEqual(by_id[rid]["severity"], severity)
                if check is not None:
                    self.assertEqual(by_id[rid]["check"], check)
        self.assertEqual(by_id["BP-CF-05"]["check"]["reviewer"], "security-reviewer")

    def test_org_refs_cite_listed_org_ids(self) -> None:
        text = (PLUGIN / "tests" / "fixtures" / "org-plan-ids.txt").read_text(
            encoding="utf-8"
        )
        listed = {
            line.strip()
            for line in text.splitlines()
            if line.strip() and not line.startswith("#")
        }
        self.assertIn("ADR-1", listed)
        cited = 0
        for rule_ in self.rules():
            ids = [part for part in re.split(r"[\s,]+", rule_["org_ref"]) if part]
            cited += len(ids)
            with self.subTest(rule=rule_["id"]):
                self.assertTrue(set(ids) <= listed, rule_["org_ref"])
        # A rule cites an org id only when one exists; none does in this release.
        self.assertEqual(cited, 0)
        self.assertNotIn("ADR-9999", listed)

    def test_rows_fit_the_row_limit(self) -> None:
        for rule_ in self.rules():
            with self.subTest(rule=rule_["id"]):
                self.assertLessEqual(len(bp._row(rule_).encode()), bp.ROW_LIMIT)

    def test_no_rule_states_a_version_literal(self) -> None:
        import test_version_literals as literals

        for rule_ in self.rules():
            text = "\n".join(
                [
                    rule_["title"],
                    rule_["statement"],
                    rule_["check"].get("evidence", ""),
                    *rule_["applies_to"],
                ]
            )
            with self.subTest(rule=rule_["id"]):
                self.assertEqual(literals.find_literals(text), [])

    def test_single_component_selection_is_measured(self) -> None:
        sizes: dict[str, int] = {}
        for component in self.COMPONENTS:
            code, out, _ = run(["select", "--components", component])
            self.assertEqual(code, 0)
            sizes[component] = len(out.splitlines())
        self.assertLessEqual(max(sizes.values()), 25)
        # Measured on the shipped catalog: the library chart and the static web
        # chart carry the most rules, the database operator follows.
        self.assertEqual(max(sizes.values()), 18)
        self.assertEqual(sizes["C-18"], 18)
        self.assertEqual(sizes["C-35"], 18)
        self.assertEqual(sizes["C-29"], 17)
        self.assertEqual(sizes["C-34"], 0)

    def test_typical_chart_change_selects_at_most_eighteen_rules(self) -> None:
        changes = Workspace(self).write(
            "changes.txt",
            "charts/vilna-service/templates/deploy.yaml\n"
            "charts/vilna-service/values.yaml\n"
            "charts/vilna-service/Chart.yaml\n",
        )
        code, out, _ = run(["select", "--changes", changes])
        self.assertEqual(code, 0)
        self.assertLessEqual(len(out.splitlines()), 18)
        self.assertEqual(len(out.splitlines()), 18)

    def test_a_diff_that_touches_all_components_prints_under_the_budget(self) -> None:
        code, out, _ = run(["select", "--components", ",".join(self.COMPONENTS)])
        self.assertEqual(code, 0)
        lines = out.splitlines()
        self.assertEqual(len(lines), 68)
        self.assertLess(len(out.encode()), self.ROW_BUDGET)
        self.assertLessEqual(max(len(x.encode()) for x in lines), bp.ROW_LIMIT)
        self.assertEqual(68 * bp.ROW_LIMIT, 19040)

    def test_a_path_for_every_component_prints_under_the_budget(self) -> None:
        catalog = component_catalog._components(str(component_catalog.CATALOG))
        paths = []
        for row in catalog:
            glob = row["globs"][0] if row["globs"] else ""
            if glob:
                paths.append(glob.replace("**", "x").replace("*", "x"))
        self.assertGreaterEqual(len(paths), 30)
        changes = Workspace(self).write("changes.txt", "\n".join(paths) + "\n")
        code, out, _ = run(["select", "--changes", changes])
        self.assertEqual(code, 0)
        self.assertLessEqual(len(out.splitlines()), 68)
        self.assertLess(len(out.encode()), self.ROW_BUDGET)

    def test_the_budget_passes_at_sixty_six_rows_and_fails_at_sixty_seven(
        self,
    ) -> None:
        def rows(count: int) -> list[str]:
            return ["r" * 299 for _ in range(count)]

        self.assertEqual(bp.SELECTION_BUDGET, self.ROW_BUDGET)
        bp.check_selection_budget(rows(66))
        with self.assertRaises(ValueError):
            bp.check_selection_budget(rows(67))

    def test_select_fails_closed_over_the_budget(self) -> None:
        with mock.patch.object(bp, "SELECTION_BUDGET", 10):
            code, _, err = run(["select", "--components", ",".join(self.COMPONENTS)])
        self.assertEqual(code, 2)
        self.assertIn("cannot select", err)

    def test_the_catalog_is_in_the_hashed_contract_set(self) -> None:
        manifest = json.loads(
            (PLUGIN / "tests" / "component_manifest.json").read_text(encoding="utf-8")
        )
        rows = [
            row
            for row in manifest["deliverables"]
            if row["path"] == "contract/best-practices.yml"
        ]
        self.assertEqual([row["kind"] for row in rows], ["contract"])


class Entry(unittest.TestCase):
    def test_script_runs_as_main(self) -> None:
        with (
            mock.patch.object(sys, "argv", ["best_practice.py", "validate", "/nope"]),
            redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit) as raised,
        ):
            runpy.run_path(
                str(PLUGIN / "scripts" / "best_practice.py"), run_name="__main__"
            )
        self.assertEqual(raised.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
