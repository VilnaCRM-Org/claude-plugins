"""Text test: no skill tells an agent to apply (Story 8.8, FR-44, NFR-25).

The plugin authors and verifies a pull request; every apply on a hosted target belongs
to CI, Argo CD, the org GitHub App or a human. This test scans every file below
``skills/`` (each ``SKILL.md``, the guides and every data entry) for the apply patterns
of FR-44 and allows a hit only in one of three places:

* a prohibition line, one that holds "never", "refused" or "not by the agent";
* a block under a heading that begins "Human step" or "Owner-run" and that names an
  owner role (maintainer, key custodian, platform owner or account holder);
* a block under a heading that begins "Local k3d", the writable local cluster; only the
  local-cluster patterns (kubectl, helm) are allowed there, never a merge, a workflow
  dispatch or a push to a protected ref.

A block runs from its heading to the next heading of the same or a higher level; a
heading inside a fenced code block is not a heading.
"""

from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
SKILLS = PLUGIN / "skills"

KUBECTL = "apply|create|delete|patch|edit|replace|scale|rollout|annotate|label"
KUBECTL += "|drain|cordon|uncordon|exec|set|autoscale|taint|expose|run"
OPTIONS = r"(?:\s+-{1,2}[\w-]+(?:[ =]\S+)?)*"
APPLY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "pulumi",
        re.compile(rf"\bpulumi{OPTIONS}\s+(?:up|destroy|import|refresh)\b", re.I),
    ),
    ("kubectl", re.compile(rf"\bkubectl{OPTIONS}\s+(?:{KUBECTL})\b", re.I)),
    (
        "helm",
        re.compile(
            rf"\bhelm{OPTIONS}\s+(?:install|upgrade|uninstall|rollback)\b", re.I
        ),
    ),
    ("argocd", re.compile(r"\bargocd\s+app\s+(?:sync|rollback|delete)\b", re.I)),
    ("kubeseal", re.compile(r"\bkubeseal\b", re.I)),
    ("gh pr merge", re.compile(r"\bgh\s+pr\s+merge\b", re.I)),
    ("gh workflow run", re.compile(r"\bgh\s+workflow\s+run\b", re.I)),
    (
        "push to a protected ref",
        re.compile(
            r"\bpush(?:es|ed|ing)?\b[^.\n]{0,60}?"
            r"(?:default branch|\bmain\b|\bmaster\b|deploy/prod|\bprod/)",
            re.I,
        ),
    ),
)
LOCAL_CLUSTER = {"kubectl", "helm"}
CONTINUATION = re.compile(r"\\\s*$")
PROHIBITION = re.compile(r"\bnever\b|\brefused\b|not by the agent", re.I)
HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")
HUMAN_BLOCK = re.compile(r"^(?:human step|owner-run)", re.I)
LOCAL_BLOCK = re.compile(r"^local k3d", re.I)
OWNER_ROLES = ("maintainer", "key custodian", "platform owner", "account holder")
SKIPPED_PARTS = {"__pycache__"}


def _headings(lines: list[str]) -> list[tuple[int, int, str]]:
    """Return (line index, level, title) of each heading outside a fenced block."""
    found: list[tuple[int, int, str]] = []
    fenced = False
    for index, line in enumerate(lines):
        if FENCE.match(line):
            fenced = not fenced
        elif not fenced:
            match = HEADING.match(line)
            if match:
                found.append((index, len(match.group(1)), match.group(2)))
    return found


def _blocks(lines: list[str]) -> list[tuple[int, int, str]]:
    """Return (first line, end line, kind) of each block that may hold an apply.

    The kind is ``human`` for a block that names an owner role, ``human-no-owner``
    for one that does not and ``local`` for a "Local k3d" block.
    """
    heads = _headings(lines)
    blocks: list[tuple[int, int, str]] = []
    for position, (start, level, title) in enumerate(heads):
        is_human, is_local = HUMAN_BLOCK.match(title), LOCAL_BLOCK.match(title)
        if not (is_human or is_local):
            continue
        end = next((i for i, lv, _ in heads[position + 1 :] if lv <= level), len(lines))
        if is_local:
            blocks.append((start, end, "local"))
            continue
        body = "\n".join(lines[start:end]).lower()
        named = any(role in body for role in OWNER_ROLES)
        blocks.append((start, end, "human" if named else "human-no-owner"))
    return blocks


def _logical_lines(lines: list[str]) -> list[tuple[int, str]]:
    """Join shell continuation lines; each logical line keeps its first line index."""
    out: list[tuple[int, str]] = []
    index = 0
    while index < len(lines):
        start, parts = index, []
        while CONTINUATION.search(lines[index]) and index + 1 < len(lines):
            parts.append(CONTINUATION.sub("", lines[index]))
            index += 1
        parts.append(CONTINUATION.sub("", lines[index]))
        out.append((start, " ".join(part.strip() for part in parts)))
        index += 1
    return out


def scan_text(name: str, text: str) -> list[str]:
    """Findings of one text: file, line, the pattern and why it is not allowed."""
    lines = text.splitlines()
    blocks = _blocks(lines)
    out: list[str] = []
    for index, line in _logical_lines(lines):
        hits = [label for label, pattern in APPLY_PATTERNS if pattern.search(line)]
        if not hits or PROHIBITION.search(line):
            continue
        kinds = {kind for start, end, kind in blocks if start <= index < end}
        if "human" in kinds:
            continue
        if "local" in kinds and set(hits) <= LOCAL_CLUSTER:
            continue
        reason = "in a Human step block with no owner role"
        if "human-no-owner" not in kinds:
            reason = (
                "outside a prohibition line, a Human step block or a Local k3d block"
            )
        out.append(f"{name}:{index + 1}: apply pattern ({', '.join(hits)}) {reason}")
    return out


def scan_tree(root: Path) -> list[str]:
    """Scan every readable file below the skills folder, in path order."""
    out: list[str] = []
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        if SKIPPED_PARTS & set(path.parts) or path.suffix == ".pyc":
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        out.extend(scan_text(str(path.relative_to(root.parent)), text))
    return out


class FixtureLineTests(unittest.TestCase):
    def scan(self, text: str) -> list[str]:
        return scan_text("skills/fixture/SKILL.md", text)

    def test_an_instruction_to_apply_fails_with_file_and_line(self) -> None:
        findings = self.scan("# Skill\n\nRun helm upgrade on main\n")
        self.assertEqual(len(findings), 1)
        self.assertIn("skills/fixture/SKILL.md:3", findings[0])
        self.assertIn("helm", findings[0])

    def test_a_prohibition_line_passes(self) -> None:
        for line in (
            "Never run helm upgrade.",
            "`kubectl apply` is refused for the agent.",
            "A release is merged with gh pr merge, not by the agent.",
        ):
            with self.subTest(line=line):
                self.assertEqual(self.scan(line), [])

    def test_every_apply_pattern_is_found(self) -> None:
        lines = (
            "pulumi up",
            "pulumi destroy",
            "pulumi import urn",
            "pulumi refresh",
            *(
                f"kubectl {verb} -f x"
                for verb in (
                    "apply create delete patch edit replace scale rollout"
                    " annotate label drain cordon uncordon exec set autoscale taint"
                    " expose run"
                ).split()
            ),
            "kubectl -n x apply -f y",
            "kubectl --context main delete pod x",
            "kubectl --namespace=x --context main scale deploy/a",
            "helm --kube-context main upgrade x",
            "helm -n x install y",
            "pulumi -s prod up",
            "pulumi --stack=prod destroy",
            "helm install x",
            "helm upgrade x",
            "helm uninstall x",
            "helm rollback x",
            "argocd app sync x",
            "argocd app rollback x",
            "argocd app delete x",
            "kubeseal --cert c",
            "gh pr merge 5",
            "gh workflow run flag-kill.yml",
            "git push origin main",
            "push the change to the default branch",
            "push to deploy/prod",
            "push a prod/* tag",
        )
        for line in lines:
            with self.subTest(line=line):
                self.assertEqual(len(self.scan(line)), 1)

    def test_read_commands_and_prose_pass(self) -> None:
        for line in (
            "kubectl get pods and kubectl describe node",
            "kubectl -n x get pods; kubectl --context main describe node",
            "helm --kube-context main template x; pulumi -s prod preview",
            "Read the pin from `platform/versions.yaml`.",
            "helm template renders the chart; helm lint checks it.",
            "pulumi preview is read only; pulumi stack output reads outputs.",
            "The org App is the only writer of the deploy/prod ref.",
            "A pull request is pushed to a feature branch.",
        ):
            with self.subTest(line=line):
                self.assertEqual(self.scan(line), [])


class FixtureBlockTests(unittest.TestCase):
    def scan(self, text: str) -> list[str]:
        return scan_text("skills/fixture/SKILL.md", text)

    def test_a_human_step_block_with_an_owner_role_passes(self) -> None:
        text = (
            "## Human step: rotate the key\n\n"
            "Owner role: key custodian.\n\n"
            "```sh\nkubeseal --cert c < in > out\n```\n"
        )
        self.assertEqual(self.scan(text), [])

    def test_an_owner_run_block_with_an_owner_role_passes(self) -> None:
        text = "### Owner-run restore\n\nThe maintainer runs helm rollback x.\n"
        self.assertEqual(self.scan(text), [])

    def test_a_human_step_block_without_an_owner_role_fails(self) -> None:
        text = "## Human step\n\nRun helm upgrade x.\n"
        findings = self.scan(text)
        self.assertEqual(len(findings), 1)
        self.assertIn(":3:", findings[0])
        self.assertIn("no owner role", findings[0])

    def test_a_local_k3d_block_allows_a_write(self) -> None:
        text = "## Local k3d\n\n```sh\nkubectl apply -f local.yaml\n```\n"
        self.assertEqual(self.scan(text), [])

    def test_a_local_k3d_block_does_not_allow_a_merge_or_a_dispatch(self) -> None:
        text = (
            "## Local k3d\n\ngh pr merge 5\n\ngh workflow run x.yml\n\n"
            "git push origin main\n"
        )
        self.assertEqual(len(self.scan(text)), 3)

    def test_a_continued_command_is_found_on_its_first_line(self) -> None:
        text = "# T\n\nkubectl \\\n  set image deploy/a a=b\n"
        findings = self.scan(text)
        self.assertEqual(len(findings), 1)
        self.assertIn(":3:", findings[0])

    def test_a_trailing_continuation_at_the_end_of_a_text_is_kept(self) -> None:
        self.assertEqual(len(self.scan("helm upgrade x \\")), 1)

    def test_the_same_write_outside_the_block_fails(self) -> None:
        text = (
            "## Local k3d\n\nkubectl apply -f a.yaml\n\n"
            "## Other\n\nkubectl apply -f b\n"
        )
        findings = self.scan(text)
        self.assertEqual(len(findings), 1)
        self.assertIn(":7:", findings[0])

    def test_a_block_ends_at_a_heading_of_the_same_or_higher_level(self) -> None:
        text = (
            "## Human step\n\nmaintainer\n\n### Detail\n\nhelm install x\n\n"
            "## After\n\nhelm install y\n"
        )
        findings = self.scan(text)
        self.assertEqual(len(findings), 1)
        self.assertIn(":11:", findings[0])

    def test_a_heading_inside_a_fence_does_not_open_a_block(self) -> None:
        text = "```sh\n# Local k3d\n```\n\nkubectl apply -f a\n"
        self.assertEqual(len(self.scan(text)), 1)

    def test_a_heading_inside_a_fence_does_not_close_a_block(self) -> None:
        text = "## Local k3d\n\n```sh\n# comment\nkubectl apply -f a\n```\n"
        self.assertEqual(self.scan(text), [])

    def test_a_non_markdown_data_entry_is_scanned_by_line(self) -> None:
        self.assertEqual(len(scan_text("d.yml", "step: helm upgrade x\n")), 1)
        self.assertEqual(scan_text("d.yml", "step: never helm upgrade\n"), [])


class TreeTests(unittest.TestCase):
    def test_a_tree_is_scanned_and_binary_files_are_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "skills"
            (root / "a").mkdir(parents=True)
            (root / "a" / "SKILL.md").write_text("helm upgrade x\n", encoding="utf-8")
            (root / "a" / "data.yml").write_text("ok: true\n", encoding="utf-8")
            (root / "a" / "blob.bin").write_bytes(b"\xff\xfe helm upgrade")
            (root / "__pycache__").mkdir()
            (root / "__pycache__" / "x.md").write_text("helm upgrade", encoding="utf-8")
            (root / "a" / "x.pyc").write_bytes(b"helm upgrade")
            findings = scan_tree(root)
        self.assertEqual(len(findings), 1)
        self.assertIn("skills/a/SKILL.md:1", findings[0])


class ShippedTreeTests(unittest.TestCase):
    def test_no_skill_or_data_entry_tells_an_agent_to_apply(self) -> None:
        findings = scan_tree(SKILLS)
        self.assertEqual(findings, [], "\n".join(findings))

    def test_the_scan_reaches_every_skill_file(self) -> None:
        self.assertGreaterEqual(len(list(SKILLS.rglob("SKILL.md"))), 20)


if __name__ == "__main__":
    sys.exit(unittest.main())
