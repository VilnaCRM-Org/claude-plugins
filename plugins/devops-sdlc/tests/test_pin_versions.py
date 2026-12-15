"""Tests for the version pinning script (Story 1.12)."""

from __future__ import annotations

import io
import json
import runpy
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import miniyaml  # noqa: E402
import pin_versions as pv  # noqa: E402
import validate_profile  # noqa: E402

FIXTURES = PLUGIN / "tests" / "fixtures"
REGISTRY = FIXTURES / "registry" / "registry.json"
FLOATING = FIXTURES / "registry" / "registry-floating.json"
PARTIAL = FIXTURES / "registry" / "registry-partial.json"
VALID = FIXTURES / "profiles" / "valid.yml"
SCRIPT = PLUGIN / "scripts" / "pin_versions.py"


def run_bare(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = pv.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def run(*argv: str) -> tuple[int, str, str]:
    """Run with a change date long after every fixture date unless one is given."""
    given = any(a == "--change-date" or a.startswith("--change-date=") for a in argv)
    extra = [] if given else ["--change-date", "2027-06-30"]
    return run_bare(*argv, *extra)


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.profile = self.dir / "profile.yml"
        self.profile.write_text(VALID.read_text(encoding="utf-8"), encoding="utf-8")

    def versions(self) -> dict:
        return miniyaml.loads(self.profile.read_text(encoding="utf-8"))["versions"]


class PinTests(Base):
    def test_every_named_tool_pinned_with_date_and_source(self) -> None:
        code, out, _ = run("--profile", str(self.profile), "--registry", str(REGISTRY))
        self.assertEqual(code, 0)
        self.assertIn(f"PINNED: {self.profile}", out)
        block = self.versions()
        for name in pv.PINNED_TOOLS:
            self.assertEqual(block[name]["date"], "2026-12-12")
            self.assertTrue(block[name]["source"])
        self.assertEqual(block["helm"]["version"], "4.0.0")
        self.assertEqual(block["helm"]["source"], "recorded fixture")
        self.assertEqual(len(pv.PINNED_TOOLS), 25)

    def test_unverified_marked_and_unrelated_entries_kept(self) -> None:
        run("--profile", str(self.profile), "--registry", str(REGISTRY))
        block = self.versions()
        self.assertEqual(block["trivy"]["source"], "unverified")
        self.assertEqual(block["kubectl"]["version"], "1.34.2")
        profile = miniyaml.loads(self.profile.read_text(encoding="utf-8"))
        self.assertEqual(validate_profile.validate(profile), [])

    def test_second_run_is_byte_identical(self) -> None:
        run("--profile", str(self.profile), "--registry", str(REGISTRY))
        first = self.profile.read_bytes()
        run("--profile", str(self.profile), "--registry", str(REGISTRY))
        self.assertEqual(first, self.profile.read_bytes())

    def test_missing_tool_listed_and_entry_date_override(self) -> None:
        code, out, _ = run("--profile", str(self.profile), "--registry", str(PARTIAL))
        self.assertEqual(code, 0)
        self.assertIn("UNVERIFIED: vector", out)
        block = self.versions()
        self.assertNotIn("vector", block)
        self.assertEqual(block["cosign"]["date"], "2026-12-10")
        marked = miniyaml.loads(self.profile.read_text(encoding="utf-8"))
        self.assertIn("vector", marked["versions_unverified"])

    def test_unverified_mark_clears_once_resolved(self) -> None:
        run("--profile", str(self.profile), "--registry", str(PARTIAL))
        run("--profile", str(self.profile), "--registry", str(REGISTRY))
        data = miniyaml.loads(self.profile.read_text(encoding="utf-8"))
        self.assertNotIn("versions_unverified", data)

    def test_missing_tool_keeps_earlier_entry(self) -> None:
        run("--profile", str(self.profile), "--registry", str(REGISTRY))
        run("--profile", str(self.profile), "--registry", str(PARTIAL))
        self.assertEqual(self.versions()["vector"]["version"], "0.47.0")

    def test_profile_without_versions_block(self) -> None:
        data = miniyaml.loads(VALID.read_text(encoding="utf-8"))
        del data["versions"]
        self.profile.write_text(miniyaml.dumps(data), encoding="utf-8")
        self.assertEqual(
            run("--profile", str(self.profile), "--registry", str(REGISTRY))[0], 0
        )
        self.assertIn("helm", self.versions())

    def test_floating_registry_exits_1_and_writes_nothing(self) -> None:
        before = self.profile.read_bytes()
        code, _, err = run("--profile", str(self.profile), "--registry", str(FLOATING))
        self.assertEqual(code, 1)
        self.assertIn("VIOLATION: versions.helm.version", err)
        self.assertEqual(before, self.profile.read_bytes())

    def test_validator_rejects_floating_block(self) -> None:
        bad = FIXTURES / "profiles" / "invalid" / "versions-latest.yml"
        out = io.StringIO()
        with redirect_stdout(out):
            code = validate_profile.main(["--profile", str(bad)])
        self.assertEqual(code, 1)
        self.assertIn("versions.helm.version", out.getvalue())


class RegistryTests(Base):
    def reg(self, text: str) -> str:
        path = self.dir / "r.json"
        path.write_text(text, encoding="utf-8")
        return str(path)

    def check(self, text: str, code: int, needle: str) -> None:
        got, _, err = run("--profile", str(self.profile), "--registry", self.reg(text))
        self.assertEqual(got, code)
        self.assertIn(needle, err)

    def test_malformed_registries(self) -> None:
        self.check("{", 1, "not JSON")
        self.check("[]", 1, "tools mapping")
        self.check('{"tools": 3}', 1, "tools mapping")
        self.check('{"tools": {"nope": {"version": "1"}}}', 2, "unknown tools: nope")
        self.check('{"tools": {}, "records": {"x": {}}}', 2, "unknown tools: x")
        self.check('{"tools": {}, "records": []}', 1, "records must be a mapping")
        self.check('{"tools": {"helm": {}}}', 1, "needs a version")
        self.check('{"tools": {"helm": 1}}', 1, "needs a version")

    def test_record_paths(self) -> None:
        for bad in (
            "{}",
            '{"path": ""}',
            '{"path": "/abs/x.md"}',
            '{"path": "a/../b"}',
            '{"path": "a\\\\b"}',
            '{"path": 3}',
            "3",
        ):
            self.check(
                '{"tools": {}, "records": {"relay_choice": %s}}' % bad,
                1,
                "relay_choice needs a repository path",
            )

    def test_unreadable_registry_and_profile(self) -> None:
        code, _, err = run(
            "--profile", str(self.profile), "--registry", str(self.dir / "none.json")
        )
        self.assertEqual((code, "cannot read registry" in err), (2, True))
        code, _, err = run(
            "--profile", str(self.dir / "none.yml"), "--registry", str(REGISTRY)
        )
        self.assertEqual((code, "cannot read profile" in err), (2, True))

    def test_profile_not_a_mapping_or_not_yaml(self) -> None:
        self.profile.write_text("- a\n- b\n", encoding="utf-8")
        code, _, err = run("--profile", str(self.profile), "--registry", str(REGISTRY))
        self.assertEqual((code, "must be a mapping" in err), (2, True))
        self.profile.write_text("a: [\n", encoding="utf-8")
        self.assertEqual(
            run("--profile", str(self.profile), "--registry", str(REGISTRY))[0], 2
        )

    def test_write_failure_exits_2(self) -> None:
        with mock.patch.object(pv.os, "replace", side_effect=PermissionError(13, "no")):
            code, _, err = run(
                "--profile", str(self.profile), "--registry", str(REGISTRY)
            )
        self.assertEqual((code, "cannot write" in err), (2, True))
        self.assertEqual(
            [p.name for p in self.dir.iterdir() if p.name.startswith(".")], []
        )


class NetworkTests(Base):
    URL = "https://registry.example/tools.json"

    def args(self) -> list[str]:
        return [
            "--profile",
            str(self.profile),
            "--registry",
            self.URL,
            "--allow-network",
        ]

    def test_network_refused_without_flag(self) -> None:
        with mock.patch.object(pv.urllib.request, "urlopen") as opened:
            code, _, err = run("--profile", str(self.profile), "--registry", self.URL)
        self.assertEqual(code, 2)
        self.assertIn("--allow-network", err)
        opened.assert_not_called()

    def test_network_read_with_flag(self) -> None:
        body = REGISTRY.read_bytes()
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = body
        with mock.patch.object(pv.urllib.request, "urlopen", return_value=response):
            code, _, _ = run(
                "--profile",
                str(self.profile),
                "--registry",
                self.URL,
                "--allow-network",
            )
        self.assertEqual(code, 0)
        self.assertEqual(self.versions()["helm"]["version"], "4.0.0")

    def test_loopback_http_allowed_other_http_refused(self) -> None:
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = REGISTRY.read_bytes()
        with mock.patch.object(pv.urllib.request, "urlopen", return_value=response):
            ok = run(
                "--profile",
                str(self.profile),
                "--registry",
                "http://127.0.0.1:9/r.json",
                "--allow-network",
            )
        self.assertEqual(ok[0], 0)
        code, _, err = run(
            "--profile",
            str(self.profile),
            "--registry",
            "http://example.com/r.json",
            "--allow-network",
        )
        self.assertEqual((code, "must use https" in err), (2, True))

    def test_network_failure_exits_2(self) -> None:
        error = pv.urllib.error.URLError("down")
        with mock.patch.object(pv.urllib.request, "urlopen", side_effect=error):
            code, _, err = run(
                "--profile",
                str(self.profile),
                "--registry",
                self.URL,
                "--allow-network",
            )
        self.assertEqual((code, "down" in err), (2, True))
        with mock.patch.object(
            pv.urllib.request, "urlopen", side_effect=ValueError("bad url")
        ):
            code, _, err = run(
                "--profile",
                str(self.profile),
                "--registry",
                self.URL,
                "--allow-network",
            )
        self.assertEqual((code, "bad url" in err), (2, True))

    def test_module_imports_only_stdlib_and_siblings(self) -> None:
        names = {"miniyaml", "validate_profile"}
        for line in SCRIPT.read_text(encoding="utf-8").splitlines():
            if line.startswith(("import ", "from ")):
                root = line.split()[1].split(".")[0]
                self.assertTrue(root in names or root in sys.stdlib_module_names, root)


class EntrypointTests(unittest.TestCase):
    def test_runs_as_script(self) -> None:
        with mock.patch.object(sys, "argv", [str(SCRIPT), "--help"]):
            with redirect_stdout(io.StringIO()):
                with self.assertRaises(SystemExit) as raised:
                    runpy.run_path(str(SCRIPT), run_name="__main__")
        self.assertEqual(raised.exception.code, 0)

    def test_registry_fixtures_are_valid_json(self) -> None:
        for path in (REGISTRY, FLOATING, PARTIAL):
            self.assertIsInstance(json.loads(path.read_text(encoding="utf-8")), dict)
        self.assertEqual(
            sorted(json.loads(REGISTRY.read_text())["tools"]), sorted(pv.PINNED_TOOLS)
        )


def candidate(**fields: object) -> dict:
    tool = {"version": "1.2.3", "source": "recorded fixture", "date": "2026-12-12"}
    tool.update(fields)
    return {"date": "2026-12-12", "tools": {"valkey": tool}}


class ComponentPinTests(Base):
    def reg(self, registry: dict) -> str:
        path = self.dir / "c.json"
        path.write_text(json.dumps(registry), encoding="utf-8")
        return str(path)

    def go(self, registry: dict, *extra: str) -> tuple[int, str, str]:
        return run(
            "--profile", str(self.profile), "--registry", self.reg(registry), *extra
        )

    def test_component_names_resolve(self) -> None:
        for name in (
            "system_upgrade_controller",
            "cloudflared",
            "valkey",
            "kafka",
            "seaweedfs",
        ):
            self.assertIn(name, pv.PINNED_TOOLS)
        code, _, _ = run("--profile", str(self.profile), "--registry", str(REGISTRY))
        self.assertEqual(code, 0)
        self.assertEqual(self.versions()["valkey"]["version"], "8.1.4")

    def test_relay_record_reported_not_pinned(self) -> None:
        registry = candidate()
        registry["records"] = {"relay_choice": {"path": "docs/adr/relay.md"}}
        code, out, _ = self.go(registry)
        self.assertEqual(code, 0)
        self.assertIn("RECORD: relay_choice=docs/adr/relay.md", out)
        self.assertNotIn("relay_choice", self.versions())

    def test_young_version_refused_with_date_recorded(self) -> None:
        before = self.profile.read_bytes()
        registry = candidate(date="2026-12-10")
        code, _, err = self.go(registry, "--change-date", "2026-12-12")
        self.assertEqual(code, 1)
        self.assertIn("REFUSED: valkey 1.2.3: resolved 2026-12-10, 2 days before", err)
        self.assertEqual(before, self.profile.read_bytes())

    def test_a_resolution_after_the_change_date_is_named_without_a_negative_age(
        self,
    ) -> None:
        code, _, err = self.go(
            candidate(date="2026-12-12"), "--change-date", "2025-01-01"
        )
        self.assertEqual(code, 1)
        self.assertIn(
            "REFUSED: valkey 1.2.3: resolved 2026-12-12, after the change date "
            "2025-01-01, minimum age 14 days",
            err,
        )
        self.assertNotIn("days before", err)

    def test_age_rule_ten_days_fails_fourteen_passes(self) -> None:
        code, _, err = self.go(
            candidate(date="2026-12-02"), "--change-date", "2026-12-12"
        )
        self.assertEqual((code, "10 days before" in err), (1, True))
        code, _, _ = self.go(
            candidate(date="2026-11-28"), "--change-date", "2026-12-12"
        )
        self.assertEqual(code, 0)

    def test_registry_date_used_and_missing_date_refused(self) -> None:
        registry = candidate()
        del registry["tools"]["valkey"]["date"]
        code, _, err = self.go(registry, "--change-date", "2026-12-12")
        self.assertEqual((code, "0 days before" in err), (1, True))
        del registry["date"]
        code, _, err = self.go(registry, "--change-date", "2026-12-12")
        self.assertEqual((code, "no valid resolution date" in err), (1, True))
        registry["tools"]["valkey"]["date"] = "2026-13-45"
        code, _, err = self.go(registry, "--change-date", "2026-12-12")
        self.assertEqual((code, "no valid resolution date" in err), (1, True))

    def test_change_date_is_required_with_a_candidate(self) -> None:
        before = self.profile.read_bytes()
        code, _, err = run_bare(
            "--profile", str(self.profile), "--registry", self.reg(candidate())
        )
        self.assertEqual(code, 2)
        self.assertIn("--change-date is required", err)
        self.assertEqual(before, self.profile.read_bytes())
        code, out, _ = self.go(candidate(), "--change-date", "2026-12-31")
        self.assertEqual(code, 0)
        self.assertNotIn("NOT CHECKED: 14-day", out)

    def test_empty_registry_needs_no_change_date(self) -> None:
        code, out, _ = run_bare(
            "--profile", str(self.profile), "--registry", self.reg({"tools": {}})
        )
        self.assertEqual(code, 0)
        self.assertNotIn("NOT CHECKED: 14-day", out)

    def test_record_is_checked_with_root(self) -> None:
        registry = candidate()
        registry["records"] = {"relay_choice": {"path": "docs/adr/relay.md"}}
        code, out, _ = self.go(registry)
        self.assertIn("NOT CHECKED: record relay_choice (no --root)", out)
        root = self.dir / "repo"
        code, _, err = self.go(registry, "--root", str(root))
        self.assertEqual(code, 1)
        self.assertIn("record relay_choice: docs/adr/relay.md cannot be read", err)
        record = root / "docs" / "adr" / "relay.md"
        record.parent.mkdir(parents=True)
        record.write_text("# Relay\n\nStatus: proposed\n", encoding="utf-8")
        code, _, err = self.go(registry, "--root", str(root))
        self.assertEqual(code, 1)
        self.assertIn("is not Status: accepted", err)
        record.write_text("# Relay\n\nStatus: accepted\n", encoding="utf-8")
        code, out, _ = self.go(registry, "--root", str(root))
        self.assertEqual(code, 0)
        self.assertNotIn("NOT CHECKED: record", out)

    def test_record_symlink_out_of_root_is_refused(self) -> None:
        registry = candidate()
        registry["records"] = {"relay_choice": {"path": "dec/relay.md"}}
        root = self.dir / "repo"
        (root / "dec").mkdir(parents=True)
        outside = self.dir / "outside.md"
        outside.write_text("Status: accepted\n", encoding="utf-8")
        (root / "dec" / "relay.md").symlink_to(outside)
        code, _, err = self.go(registry, "--root", str(root))
        self.assertEqual(code, 1)
        self.assertIn("record relay_choice: dec/relay.md leaves --root", err)

    def test_latest_and_ranges_rejected(self) -> None:
        for bad in ("latest", "^1.2.3", ">=1.0"):
            code, _, err = self.go(candidate(version=bad))
            self.assertEqual((code, "VIOLATION" in err), (1, True), bad)

    def test_oci_chart_needs_digest_or_presync_check(self) -> None:
        chart = "oci://registry.example/chart"
        code, _, err = self.go(candidate(chart=chart))
        self.assertEqual((code, "needs a digest" in err), (1, True))
        code, _, err = self.go(candidate(chart=chart, digest="sha256:short"))
        self.assertEqual(code, 1)
        code, _, _ = self.go(candidate(chart=chart, digest="sha256:" + "a" * 64))
        self.assertEqual(code, 0)
        code, _, _ = self.go(candidate(chart=chart, presync_digest_check=True))
        self.assertEqual(code, 0)
        code, _, _ = self.go(candidate(chart="https://charts.example/x"))
        self.assertEqual(code, 0)

    def test_bad_change_date_is_usage_error(self) -> None:
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
            self.go(candidate(), "--change-date", "yesterday")
        self.assertEqual(raised.exception.code, 2)

    def test_iso_week_and_unicode_digit_dates_are_refused(self) -> None:
        for text in ("2026-W01-1", "2026-12-1\u0663"):
            with (
                redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit) as raised,
            ):
                self.go(candidate(), "--change-date", text)
            self.assertEqual(raised.exception.code, 2, text)

    def test_equals_form_change_date_is_not_overridden(self) -> None:
        code, _, err = self.go(candidate(date="2026-12-12"), "--change-date=2025-01-01")
        self.assertEqual(code, 1, err)


if __name__ == "__main__":
    unittest.main()
