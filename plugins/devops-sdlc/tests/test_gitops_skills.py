"""Statements of the skills zero-downtime-database and gitops-promotion (Story 4.4)."""

import pathlib
import re
import unittest

PLUGIN = pathlib.Path(__file__).resolve().parent.parent
SKILLS = PLUGIN / "skills"
DOCS = PLUGIN / "docs"


def read(name):
    return (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")


def flat(text):
    return " ".join(text.split())


class ZeroDowntimeDatabaseTests(unittest.TestCase):
    def test_defines_the_three_steps_and_the_contracts(self):
        text = flat(read("zero-downtime-database"))
        for needle in (
            "Argo CD PreSync hook Job",
            "idempotent and resumable",
            "later release",
            "records the release number",
            "image of the previous release",
            "Kafka rebalance",
            "PostgreSQL mode",
            "PgBouncer pooler in transaction mode",
            "CREATE INDEX CONCURRENTLY",
            "no session state",
        ):
            self.assertIn(needle, text)

    def test_states_what_the_lint_allows_and_blocks(self):
        text = flat(read("zero-downtime-database"))
        for needle in (
            "`migration_lint.py check DIRECTORY --release N`",
            "`ALTER COLUMN ... DROP DEFAULT` and `DROP NOT NULL`",
            "Every other `DROP` is blocking in an expand file",
            "`-- expands:` header",
            "by its release number",
        ):
            self.assertIn(needle, text)


class GitopsPromotionTests(unittest.TestCase):
    def test_skill_and_document_state_the_write_path(self):
        doc = flat((DOCS / "gitops-write-path.md").read_text(encoding="utf-8"))
        for text in (flat(read("gitops-promotion")), doc):
            for needle in (
                "org GitHub App",
                "release pull request",
                "`deploy/prod`",
                "read-only kubeconfig",
                "Local k3d",
                "writable",
                "cluster mutation",
            ):
                self.assertIn(needle, text)
        self.assertIn("fast-forwards", doc)
        self.assertIn(
            "Direct cluster mutation is forbidden", flat(read("gitops-promotion"))
        )

    def test_skill_states_ownership_checks_handoff_and_staging(self):
        text = flat(read("gitops-promotion"))
        for needle in (
            "One owner per pull request kind",
            "publish the signed chart",
            "never touches the release file",
            "`BMAD FR/NFR Review Gate`",
            "`devops-sdlc/static-gates`",
            "does not wait for the service pull request merge",
            "`SUCCESS` with a degrade note",
            "one per pull request in `platform/versions.yaml`",
            "one consumer service first",
            "`infra-rehearsal` or `infra-main`",
        ):
            self.assertIn(needle, text)

    def workflow(self):
        block = re.search(r"```yaml\n(.*?)```", read("gitops-promotion"), re.S)
        self.assertIsNotNone(block)
        return block.group(1)

    def job(self, name):
        workflow = self.workflow()
        match = re.search(rf"^  {name}:\n(.*?)(?=^  \S|\Z)", workflow, re.S | re.M)
        self.assertIsNotNone(match, name)
        return match.group(1)

    def test_skill_embeds_a_workflow_for_the_two_checks(self):
        workflow = self.workflow()
        self.assertIn("on:\n  pull_request:", workflow)
        self.assertIn("qa_gates.py static --scope deploy", workflow)
        self.assertIn('context="devops-sdlc/static-gates"', workflow)
        self.assertEqual(workflow.count('context="devops-sdlc/static-gates"'), 1)
        self.assertNotIn("--post-status", workflow)
        self.assertRegex(workflow, r"fr_nfr_gate\.py\s+--pr")
        self.assertNotIn("make fr-nfr-gate", workflow)
        self.assertNotIn("Story 5.5", read("gitops-promotion"))
        for action in re.findall(r"- uses: (\S+)", workflow):
            self.assertRegex(action, r"@[0-9a-f]{40}$")

    def test_skill_states_what_the_template_depends_on(self):
        text = read("gitops-promotion")
        self.assertIn("must pin a release that contains `fr_nfr_gate.py`", text)
        self.assertIn("installs no tool", text)
        self.assertIn("Three rules keep the statuses honest.", text)
        self.assertNotIn(";.", text)
        rules = text.split("Three rules keep the statuses honest.")[1]
        bullets = rules.split("```yaml")[0].count("\n- ")
        self.assertEqual(bullets, 3)

    def test_template_is_self_contained_in_a_governed_repository(self):
        job = self.job("static-gates")
        self.assertNotIn("python3 -I plugins/devops-sdlc", job)
        self.assertIn("repository: ${{ vars.DEVOPS_SDLC_PLUGIN_REPO }}", job)
        self.assertIn("ref: ${{ vars.DEVOPS_SDLC_PLUGIN_SHA }}", job)
        self.assertIn("devops-sdlc-plugin/plugins/devops-sdlc/scripts/qa_gates.py", job)
        self.assertIn("fetch-depth: 0", job)
        self.assertIn('git diff "$BASE_SHA...$HEAD_SHA" > target/do-sdlc/pr.diff', job)
        self.assertIn("pulls/$PR_NUMBER", job)
        self.assertIn("target/do-sdlc/pr-body.md", job)
        self.assertIn("--base-flags base-checkout", job)
        self.assertIn("ref: ${{ github.event.pull_request.base.sha }}", job)
        self.assertIn('--base "$BASE_SHA" --head "$HEAD_SHA"', job)

    def test_template_skips_pull_requests_of_the_org_app(self):
        for name in ("static-gates", "post-static-status", "fr-nfr-gate"):
            job = self.job(name)
            self.assertIn("format('{0}[bot]', vars.ORG_APP)", job, name)
            self.assertRegex(job, r"(?m)^    if: ")

    def test_template_never_leaves_a_status_token_to_code_under_test(self):
        workflow = self.workflow()
        checkouts = workflow.count("actions/checkout@")
        self.assertEqual(workflow.count("persist-credentials: false"), checkouts)
        self.assertNotIn("persist-credentials: true", workflow)
        static = self.job("static-gates")
        self.assertNotIn("statuses:", static)
        self.assertIn("pull-requests: read", static)
        post = self.job("post-static-status")
        self.assertIn("statuses: write", post)
        self.assertNotIn("checkout", post)
        self.assertIn("needs: [static-gates]", post)
        self.assertRegex(workflow, r"(?s)permissions:\n  contents: read\njobs:")
        self.assertIn(
            "pin the expected source of each context", read("gitops-promotion")
        )

    def test_no_prose_line_is_longer_than_400_characters(self):
        for name in ("zero-downtime-database", "gitops-promotion"):
            for number, line in enumerate(read(name).splitlines(), 1):
                self.assertLessEqual(len(line), 400, f"{name}:{number}")

    def test_old_preview_document_stays_and_new_one_links_to_nothing_removed(self):
        self.assertTrue((DOCS / "preview-authorization.md").is_file())
        text = (DOCS / "gitops-write-path.md").read_text(encoding="utf-8")
        for target in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", text):
            self.assertTrue((DOCS / target).resolve().is_file(), target)
        self.assertNotIn("preview-authorization", text)


class ProseRulesTests(unittest.TestCase):
    def test_no_forbidden_flag_words_outside_prohibitions(self):
        for name in ("zero-downtime-database", "gitops-promotion"):
            for word in ("ignoreWarnings", "skipChecklist"):
                self.assertNotIn(word, read(name))
