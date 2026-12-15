"""Story 5.9: the rewritten ``do-sdlc-setup`` command and the v2 schema cutover."""

from __future__ import annotations

import pathlib
import re
import unittest

PLUGIN = pathlib.Path(__file__).resolve().parents[1]
COMMAND = PLUGIN / "commands" / "do-sdlc-setup.md"
HELPER = re.compile(r'"\$TRUSTED_PYTHON" -I "\$DEVOPS_PLUGIN_ROOT/scripts/(\w+)\.py"')
H2S = [
    "Inputs",
    "Procedure",
    "Loop & exit condition",
    "Iteration guard",
    "Failure escalation",
]
FIELDS = [
    "stage",
    "iteration",
    "exit_condition",
    "status",
    "blocking_finding",
    "iteration_log",
    "recommended_action",
]


def _text() -> str:
    return COMMAND.read_text(encoding="utf-8")


def _section(name: str) -> str:
    parts = re.split(r"^## ", _text(), flags=re.M)
    return next(p for p in parts if p.startswith(name + "\n"))


class FrontmatterAndShape(unittest.TestCase):
    def test_frontmatter_declares_description_hint_and_tools(self) -> None:
        head = _text().split("---")[1]
        self.assertIn("description:", head)
        self.assertIn("argument-hint:", head)
        self.assertIn(
            'allowed-tools: ["Bash", "Read", "Write", "Edit", "Glob", "Grep", "Task"]',
            head,
        )

    def test_five_h2_sections_in_order(self) -> None:
        found = re.findall(r"^## (.+)$", _text(), flags=re.M)
        self.assertEqual(found, H2S)

    def test_iteration_guard_and_escalation_block(self) -> None:
        self.assertIn("MAX_ITERATIONS=5", _section("Iteration guard"))
        block = _section("Failure escalation")
        self.assertIn("=== SDLC ESCALATION ===", block)
        self.assertIn("=== END ===", block)
        self.assertIn("status: NOT MET", block)
        for field in FIELDS:
            self.assertRegex(block, rf"(?m)^{field}: ")
        body = block.split("=== SDLC ESCALATION ===")[1].split("=== END ===")[0]
        self.assertEqual(len([x for x in body.splitlines() if x.strip()]), 7)

    def test_exit_string_is_stated(self) -> None:
        self.assertIn("profile valid and governance block present", _text())

    def test_prose_lines_stay_within_the_limit(self) -> None:
        self.assertEqual([x for x in _text().splitlines() if len(x) > 400], [])


class ReaderAndHelpers(unittest.TestCase):
    def test_reader_runs_first_and_skips_only_the_profile_validator(self) -> None:
        procedure = _section("Procedure")
        step1 = procedure.split("\n2. ")[0]
        self.assertIn("AI-AGENT-GUIDE.md#claude-and-codex-backend-contract", step1)
        self.assertIn("VERIFIED", step1)
        self.assertIn("skips only `validate_profile.py`", step1)
        first_helper = HELPER.search(procedure)
        self.assertGreater(first_helper.start(), len(step1))

    def test_every_helper_uses_the_trusted_interpreter(self) -> None:
        names = set(HELPER.findall(_text()))
        self.assertEqual(
            len(re.findall(r"scripts/\w+\.py", _text())), len(HELPER.findall(_text()))
        )
        self.assertEqual(
            names,
            {
                "devops_k8s",
                "discovery",
                "migrate_profile",
                "validate_profile",
                "inject_governance",
                "mcp_guard",
                "companion_check",
            },
        )
        for name in names:
            self.assertTrue((PLUGIN / "scripts" / f"{name}.py").is_file())

    def test_no_bare_python_outside_a_prohibition(self) -> None:
        text = _text()
        self.assertEqual(
            text.count("python3"), len(re.findall(r"Never call a bare `python3`", text))
        )
        for line in _text().splitlines():
            if "python3" in line:
                self.assertRegex(line, r"Never call a bare `python3`")

    def test_no_0_1_0_discover_call(self) -> None:
        text = _text()
        self.assertNotIn("devops.py", text)
        self.assertNotIn("discover --repo", text)
        for sub in ("commands", "agents", "skills"):
            for path in (PLUGIN / sub).rglob("*.md"):
                self.assertNotIn(
                    "devops.py discover", path.read_text(encoding="utf-8"), str(path)
                )


class ProfileAndPermissions(unittest.TestCase):
    def test_discovery_and_profile_routes(self) -> None:
        text = _text()
        self.assertIn(
            'devops_k8s.py" generate-profile --repo . --slug <owner/name> --report',
            text,
        )
        self.assertIn("generate-profile --repo . --slug <owner/name> --write", text)
        self.assertIn("migrate_profile.py", text)
        self.assertIn("degrade_notes", text)
        self.assertIn('inject_governance.py" --root .', text)

    def test_every_generate_profile_call_passes_the_slug(self) -> None:
        calls = [x for x in _text().splitlines() if "generate-profile --repo" in x]
        self.assertTrue(calls)
        for call in calls:
            self.assertIn("--slug <owner/name>", call)
        flat = " ".join(_text().split())
        self.assertIn("no `<owner/name>` can be resolved, the run is BLOCKED", flat)
        self.assertIn("`example/<directory name>` counts as unresolved", flat)

    def test_companion_check_runs_before_the_preflight_and_escalates(self) -> None:
        procedure = _section("Procedure")
        flat = " ".join(procedure.split())
        check = flat.index(
            'companion_check.py" verify --profile .claude/devops-sdlc.yml'
        )
        self.assertLess(check, flat.index('devops_k8s.py" preflight'))
        self.assertGreater(check, flat.index("hash-verified"))
        self.assertIn("drifted from its pin ends the run `ESCALATED`", flat)
        self.assertIn("`reviewed_by`", flat)

    def test_no_target_stops_at_the_write_not_at_the_report(self) -> None:
        flat = " ".join(_text().split())
        self.assertIn("prints an empty discovery report from `--report` (exit 0)", flat)
        self.assertIn(
            "`--write` in step 4 then exits 1 with the `targets` VIOLATION", flat
        )
        self.assertIn("without counting an iteration", flat)

    def test_permissions_go_to_the_local_settings_only(self) -> None:
        text = _text()
        self.assertIn(".claude/settings.local.json", text)
        self.assertIn("permissions.allow", text)
        self.assertIn("permissions.deny", text)
        flat = " ".join(text.split())
        for found in re.finditer(r"\.claude/settings\.json", flat):
            self.assertRegex(
                flat[max(0, found.start() - 60) : found.start()], r"[Nn]ever"
            )

    def test_branch_refusal_and_idempotence(self) -> None:
        text = _text()
        self.assertIn("setup refuses", text)
        self.assertIn("feature branch", text)
        self.assertIn("exactly one profile, one governance block", text)

    def test_preflight_escalates_with_a_maintainer_owner(self) -> None:
        text = " ".join(_text().split())
        self.assertIn('devops_k8s.py" preflight --repo .', text)
        self.assertIn("`contexts.main` or `contexts.rehearsal`", text)
        self.assertIn("`platform_repo`", text)
        self.assertIn("ends the run `ESCALATED`", text)
        self.assertIn("`org_app`", text)
        self.assertIn("owner", text)

    def test_mcp_files_are_written_only_for_declared_servers(self) -> None:
        text = " ".join(_text().split())
        self.assertIn('mcp_guard.py" config', text)
        self.assertIn("`.mcp.json`", text)
        self.assertIn("`certificate-authority`", text)

    def test_verify_call_carries_settings_and_the_three_bindings(self) -> None:
        step8 = _section("Procedure").split("\n8. ")[1].split("\n9. ")[0]
        call = next(x for x in step8.splitlines() if 'mcp_guard.py" verify' in x)
        for flag in (
            "--settings .claude/settings.local.json",
            '--python "$TRUSTED_PYTHON"',
            '--plugin-root "$DEVOPS_PLUGIN_ROOT"',
            '--hash-list "$TRUST_HASHES_FILE"',
            "--project-dir .",
        ):
            self.assertIn(flag, call)
        flat = " ".join(step8.split())
        self.assertIn("deferred to session start", flat)
        self.assertIn("the runtime reports no such server", flat)

    def test_migration_exit_two_and_companion_root_are_defined(self) -> None:
        flat = " ".join(_text().split())
        self.assertIn(
            "Exit 2 (the file cannot be read, or it is not a 0.1.0 profile", flat
        )
        self.assertIn('argument-hint: "[repository-path] [owner/name]"', _text())
        self.assertIn("optional `[owner/name]` argument", flat)
        self.assertIn("git remote set-head origin -a", flat)
        self.assertIn("`<companion-root>`", flat)
        self.assertNotIn(".claude/companions", flat)
        self.assertIn("open item", flat)


class SchemaCutover(unittest.TestCase):
    def test_v2_schema_replaces_the_old_document(self) -> None:
        docs = PLUGIN / "docs"
        self.assertFalse((docs / "profile-schema-v2.md").exists())
        text = (docs / "profile-schema.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# DevOps SDLC repository profile, version 2"))
        self.assertIn("`.claude/devops-sdlc.yml`", text)
        self.assertIn("../docs/profile-schema.md", _text())

    def test_no_document_links_the_removed_name(self) -> None:
        for path in PLUGIN.rglob("*.md"):
            self.assertNotIn("profile-schema-v2", path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
