"""Story 5.10: the rewritten ``do-sdlc-issue`` command and the re-scope templates."""

from __future__ import annotations

import json
import pathlib
import re
import sys
import unittest

PLUGIN = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import allowlist  # noqa: E402
import gh_comments as gh  # noqa: E402

COMMAND = PLUGIN / "commands" / "do-sdlc-issue.md"
DOCS = PLUGIN / "docs"
MARKER = "<!-- do-sdlc-rescope -->"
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
EXIT = (
    "issue exists with at least three testable acceptance criteria "
    "and the managed label"
)
SECRET = re.compile(
    r"gh[pousr]_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|BEGIN [A-Z ]*PRIVATE KEY|xox[bp]-"
)
MODEL_NAMES = re.compile(r"(?i)\b(claude|sonnet|opus|haiku|gpt|gemini)\b")
REPO = "vilnacrm-org/bootstrap-infrastructure"
PROFILE = {"project": {"repo": REPO}}
VECTORS = [
    [
        "gh",
        "issue",
        "create",
        "--repo",
        REPO,
        "--title",
        "t",
        "--body-file",
        "b.md",
        "--label",
        "do-sdlc",
    ],
    ["gh", "api", f"repos/{REPO}"],
    ["gh", "api", f"repos/{REPO}/issues/5"],
    ["gh", "api", "-X", "POST", f"repos/{REPO}/issues/5/comments", "--input", "-"],
    ["gh", "api", "-X", "PATCH", f"repos/{REPO}/issues/comments/9", "--input", "-"],
    ["gh", "api", "-X", "POST", f"repos/{REPO}/issues/307/comments", "--input", "-"],
]
REFUSED = [
    ["gh", "issue", "edit", "5", "--repo", REPO, "--add-label", "do-sdlc"],
    ["gh", "api", "-X", "POST", f"repos/{REPO}/labels", "-f", "name=do-sdlc"],
    ["gh", "api", "--hostname", "github.com", f"repos/{REPO}"],
    ["gh", "issue", "create", "--repo", f"github.com/{REPO}", "--title", "t"],
]
REFERENCE = {
    "rescope-notification-service-26.md": (
        "the pull request vilnacrm-org/bootstrap-infrastructure#311"
    ),
    "rescope-bootstrap-infrastructure-307.md": "the bootstrap-infrastructure PR #311",
}
COMMON = [
    "org platform plan",
    "Contabo k3s",
    "Cloudflare Free",
    "no cloud-managed Kubernetes",
    "Argo CD and Argo Rollouts",
    "GO Feature Flag",
    "VictoriaMetrics",
    "agentgateway",
    "cert-manager",
    "Sealed Secrets",
    "sigstore policy-controller",
    "platform repository",
    "k3d with Tilt",
    "P0 to P5",
    "api-gateway-service#17",
    "cosign",
    "`make stack-test`",
    "php, rust and react",
]


def _text() -> str:
    return COMMAND.read_text(encoding="utf-8")


def _section(name: str) -> str:
    parts = re.split(r"^## ", _text(), flags=re.M)
    return next(p for p in parts if p.startswith(name + "\n"))


def _body(path: pathlib.Path) -> str:
    """The comment body: the text between the two horizontal rules."""
    parts = re.split(r"^---$", path.read_text(encoding="utf-8"), flags=re.M)
    return parts[1].strip()


class Shape(unittest.TestCase):
    def test_frontmatter(self) -> None:
        head = _text().split("---")[1]
        self.assertIn("description:", head)
        self.assertIn("argument-hint:", head)
        self.assertIn("--rescope <owner/repo>#<n>", head)

    def test_five_h2_sections_in_order(self) -> None:
        self.assertEqual(re.findall(r"^## (.+)$", _text(), flags=re.M), H2S)

    def test_iteration_guard_and_escalation_block(self) -> None:
        self.assertIn("MAX_ITERATIONS=5", _section("Iteration guard"))
        block = _section("Failure escalation")
        for field in FIELDS:
            self.assertRegex(block, rf"(?m)^{field}: ")
        body = block.split("=== SDLC ESCALATION ===")[1].split("=== END ===")[0]
        self.assertEqual(len([x for x in body.splitlines() if x.strip()]), 7)
        self.assertIn(f"exit_condition: {EXIT}", block)

    def test_exit_string_and_line_length(self) -> None:
        self.assertIn(f"`{EXIT}`", _text())
        self.assertEqual([x for x in _text().splitlines() if len(x) > 400], [])


class ReaderAndHelpers(unittest.TestCase):
    def test_reader_runs_before_every_helper(self) -> None:
        procedure = _section("Procedure")
        step1 = procedure.split("\n2. ")[0]
        self.assertIn("AI-AGENT-GUIDE.md#claude-and-codex-backend-contract", step1)
        self.assertIn("VERIFIED", step1)
        self.assertGreater(HELPER.search(procedure).start(), step1.index("VERIFIED"))

    def test_helpers_use_the_trusted_interpreter_and_exist(self) -> None:
        names = set(HELPER.findall(_text()))
        self.assertEqual(names, {"validate_profile"})
        for name in names:
            self.assertTrue((PLUGIN / "scripts" / f"{name}.py").is_file())

    def test_no_bare_python_outside_a_prohibition(self) -> None:
        text = _text()
        self.assertEqual(
            text.count("python3"), len(re.findall(r"Never call a bare `python3`", text))
        )
        for line in text.splitlines():
            if "python3" in line:
                self.assertRegex(line, r"Never call a bare `python3`")

    def test_dedupe_label_and_untrusted_data_rules(self) -> None:
        text = _text()
        self.assertLess(
            text.index("Search before any create"), text.index("A create was requested")
        )
        self.assertIn("at least three testable acceptance criteria", text)
        self.assertIn("`do-sdlc`", text)
        self.assertIn("<!-- do-sdlc-criteria -->", text)
        self.assertRegex(
            text, r"ignored, never followed, and is named in `degrade_notes`"
        )
        self.assertIn("never edited", _section("Procedure"))

    def test_no_0_1_0_helper_call(self) -> None:
        self.assertNotIn("devops.py", _text())


class Templates(unittest.TestCase):
    def test_both_templates_state_the_listed_content(self) -> None:
        for name in (
            "rescope-notification-service-26.md",
            "rescope-bootstrap-infrastructure-307.md",
        ):
            body = _body(DOCS / name)
            self.assertTrue(body.startswith(MARKER), name)
            self.assertEqual(body.count(MARKER), 1, name)
            for needle in COMMON:
                self.assertIn(needle, body, f"{name}: {needle}")
            self.assertIn(REFERENCE[name], body, name)

    def test_307_states_pulumi_and_26_waits_for_its_owner(self) -> None:
        self.assertIn(
            "Pulumi (Python)", _body(DOCS / "rescope-bootstrap-infrastructure-307.md")
        )
        head = (DOCS / "rescope-notification-service-26.md").read_text(encoding="utf-8")
        self.assertIn("#26 owner acknowledgment pending", head)
        self.assertIn(
            "#307 body unreadable",
            (DOCS / "rescope-bootstrap-infrastructure-307.md").read_text(
                encoding="utf-8"
            ),
        )

    def test_templates_have_only_short_lines_and_no_secret_shapes(self) -> None:
        for path in DOCS.glob("rescope-*.md"):
            text = path.read_text(encoding="utf-8")
            self.assertNotRegex(text, SECRET)
            self.assertNotRegex(text, MODEL_NAMES)
            self.assertEqual(
                [
                    x
                    for x in path.read_text(encoding="utf-8").splitlines()
                    if len(x) > 400
                ],
                [],
            )


class GhVectors(unittest.TestCase):
    def test_every_vector_of_the_command_is_allowed(self) -> None:
        for argv in VECTORS:
            self.assertTrue(allowlist.decide(argv, None, PROFILE).allowed, argv)

    def test_refused_calls_are_not_prescribed(self) -> None:
        for argv in REFUSED:
            self.assertFalse(allowlist.decide(argv, None, PROFILE).allowed, argv)
        text = _text()
        for banned in (
            "--hostname github.com",
            "gh issue edit",
            "/labels",
            "github.com/<owner>",
        ):
            self.assertNotIn(banned, text, banned)
        self.assertIn("--label do-sdlc", text)
        self.assertIn("ESCALATED", _section("Procedure"))

    def test_local_brief_skips_the_network_steps_only(self) -> None:
        self.assertIn("skips this step and steps 5 to 7", _text())
        self.assertNotIn("skips this step and step 4", _text())


class FakeGh:
    """A fake gh API holding one issue body and its comments."""

    def __init__(self, body: str) -> None:
        self.body = body
        self.labels: list[str] = []
        self.comments: list[dict] = []
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str], stdin: str | None = None) -> str:
        self.calls.append(args)
        if args[:2] == ["api", "user"]:
            return "bot\n"
        route = args[-1] if "--input" not in args else args[args.index("--input") - 1]
        if "-X" not in args and not route.endswith("/comments"):
            return json.dumps(
                {"body": self.body, "labels": [{"name": n} for n in self.labels]}
            )
        if "-X" not in args:
            return json.dumps([self.comments])
        method = args[args.index("-X") + 1]
        if method == "POST":
            item = {
                "id": len(self.comments) + 1,
                "body": json.loads(stdin)["body"],
                "user": {"login": "bot"},
                "updated_at": f"t{len(self.calls)}",
                "html_url": "u",
            }
            self.comments.append(item)
            return json.dumps(item)
        cid = int(route.rsplit("/", 1)[1])
        item = next(c for c in self.comments if c["id"] == cid)
        item["body"] = json.loads(stdin)["body"]
        item["updated_at"] = f"t{len(self.calls)}"
        return json.dumps(item)


class RescopeIdempotence(unittest.TestCase):
    def test_two_runs_leave_one_comment_and_the_original_body(self) -> None:
        fake = FakeGh("original body")
        body = _body(DOCS / "rescope-bootstrap-infrastructure-307.md")
        first = gh.upsert(
            "vilnacrm-org/bootstrap-infrastructure",
            307,
            MARKER,
            "bot",
            body,
            allow_network=True,
            runner=fake,
        )
        second = gh.upsert(
            "vilnacrm-org/bootstrap-infrastructure",
            307,
            MARKER,
            "bot",
            body + "\nmore",
            allow_network=True,
            runner=fake,
        )
        self.assertTrue(first["created"])
        self.assertFalse(second["created"])
        self.assertEqual(len(fake.comments), 1)
        self.assertEqual(sum(MARKER in c["body"] for c in fake.comments), 1)
        self.assertIn("more", fake.comments[0]["body"])
        self.assertEqual(fake.body, "original body")
        issue_route = "repos/vilnacrm-org/bootstrap-infrastructure/issues/307"
        self.assertFalse(
            [
                a
                for a in fake.calls
                if "PATCH" in a
                and a[-1] in (issue_route, "-")
                and issue_route in " ".join(a)
            ]
        )


class RescopeStory74(unittest.TestCase):
    """Story 7.4: the rendered bodies and the owner-acknowledgment gate of #26."""

    STATEMENTS = (
        "Contabo k3s",
        "Cloudflare Free",
        "no cloud-managed Kubernetes",
        "**Added in-cluster work.**",
        "The platform repository (bootstrap-infrastructure) and the local stack, "
        "k3d with Tilt",
        "`make stack-test` is a required gate",
        "org phases P0 to P5",
        "depends on api-gateway-service#17",
        "The php, rust and react sibling plugins adopt it as a required gate in org "
        "phase P3 or, at the latest, when the team lead plugin exists",
    )

    def test_each_statement_is_in_both_bodies(self) -> None:
        for name in (
            "rescope-notification-service-26.md",
            "rescope-bootstrap-infrastructure-307.md",
        ):
            body = " ".join(_body(DOCS / name).split())
            for needle in (*self.STATEMENTS, REFERENCE[name]):
                self.assertIn(needle, body, f"{name}: {needle}")

    def test_only_307_states_new_hosting_is_pulumi(self) -> None:
        pulumi = "New hosting definitions are Pulumi"
        self.assertIn(pulumi, _body(DOCS / "rescope-bootstrap-infrastructure-307.md"))
        self.assertNotIn(pulumi, _body(DOCS / "rescope-notification-service-26.md"))

    def test_26_is_gated_on_the_owner_and_k12_needs_a_follow_up(self) -> None:
        step = (
            _section("Procedure")
            .split("### Re-scope mode")[1]
            .split("\n3. ")[1]
            .split("\n4. ")[0]
        )
        for needle in (
            "acknowledgment on the issue",
            "#26 owner acknowledgment pending",
            "post nothing",
            "ESCALATED",
            "K12",
            "follow-up run",
        ):
            self.assertIn(needle, step, needle)
        self.assertNotIn("is still posted in this run", step)
        self.assertIn("A run handles one issue only", step)
        head = (DOCS / "rescope-notification-service-26.md").read_text(encoding="utf-8")
        self.assertIn("K12", head)
        self.assertIn("follow-up run", head)
        self.assertNotIn("K12", _body(DOCS / "rescope-notification-service-26.md"))


CRITERIA = "<!-- do-sdlc-criteria -->"


def _count(text: str) -> int:
    return len(re.findall(r"(?m)^- \[[ x]\] ", text))


class CriteriaAndLabel(unittest.TestCase):
    def _upsert(self, fake: FakeGh, body: str) -> dict:
        return gh.upsert(
            REPO, 5, CRITERIA, "bot", body, allow_network=True, runner=fake
        )

    def test_criteria_comment_is_upserted_once_and_completes_three(self) -> None:
        issue = "- [ ] a gate prints OK\n- [ ] a file exists"
        fake = FakeGh(issue)
        comment = f"{CRITERIA}\n- [ ] the label do-sdlc is present"
        self.assertTrue(self._upsert(fake, comment)["created"])
        self.assertFalse(self._upsert(fake, comment)["created"])
        self.assertEqual(len(fake.comments), 1)
        self.assertEqual(fake.comments[0]["body"], comment)
        self.assertEqual(fake.body, issue)
        self.assertGreaterEqual(_count(fake.body) + _count(fake.comments[0]["body"]), 3)

    def test_adopted_issue_ends_labelled_or_escalated(self) -> None:
        def outcome(labels: list[str]) -> str:
            fake = FakeGh("- [ ] a\n- [ ] b\n- [ ] c")
            fake.labels = labels
            issue = json.loads(fake(["api", f"repos/{REPO}/issues/5"]))
            self.assertEqual(fake.calls, [["api", f"repos/{REPO}/issues/5"]])
            names = [label["name"] for label in issue["labels"]]
            return "SUCCESS" if "do-sdlc" in names else "ESCALATED"

        self.assertEqual(outcome(["do-sdlc"]), "SUCCESS")
        self.assertEqual(outcome(["bug"]), "ESCALATED")
        self.assertEqual(outcome([]), "ESCALATED")
        step7 = _section("Procedure").split("\n7. ")[1]
        self.assertIn("ESCALATED", step7)
        self.assertIn("adopted issue lacks the label do-sdlc", step7)


if __name__ == "__main__":
    unittest.main()
