"""Statements of the adapted ``security-iam`` and ``python-pulumi`` skills (Story 5.1).

The two skills state the hosting scope, the blocking AWS types, the only exception
path, the agent operations and the preview environments. Whitespace is collapsed so a
wrapped line still matches.
"""

from __future__ import annotations

import unittest
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[1] / "skills"

BLOCKING_AWS = (
    "`aws:ecr/*`",
    "`aws:eks/*`",
    "`aws:sqs/*`",
    "`aws:secretsmanager/*`",
    "`aws:ecs/*`",
    "`aws:elasticache/*`",
    "`aws:cloudfront/*`",
)

SCOPE = (
    "Contabo through the Terraform bridge, Cloudflare, GitHub, "
    "`random`, `tls` and `command`",
    "No AWS type is allowed at all",
    "org ADR-50 needs only Cloudflare records and a sealed secret",
    "blocking `SEC-n` findings",
    "protected `hosting_scope.extra_allow` list",
)

# Story 5.1 AC1 asks for Contabo "through the Terraform bridge" while AC3 forbids naming
# Terraform as an engine; the resolution is "through the bridged provider", which names
# no second engine.
PULUMI_SCOPE = (
    "Contabo through the bridged provider, Cloudflare, GitHub, "
    "`random`, `tls` and `command`",
    "no AWS type is allowed at all",
    "blocking `SEC-n` findings",
    "is the only exception path",
)

SECURITY_AREAS = (
    "RBAC:",
    "NetworkPolicy:",
    "Pod Security Standards:",
    "Admission policy:",
    "Image signatures:",
    "Secrets:",
    "Ingress:",
)

PULUMI = (
    "Pulumi (Python) is the only infrastructure engine",
    "holds no state backend credential, no passphrase and no provider credential "
    "(org ADR-49)",
    "make.pulumi_validate",
    "credential-free and runs no `pulumi` CLI",
    "`hosting_scope.py fetch",
    "Exactly two operations belong to the agent",
    "a Cloudflare R2 bucket with a passphrase, which replaced the Pulumi Cloud plan",
    "the GitHub environment `infra-preview`",
    "required maintainer reviewer",
    "the agent identity can never satisfy that review",
    "`not run (preview artifact missing)`",
    "ends `ESCALATED`",
    "`--expect-no-changes`",
    "`infra-rehearsal` or `infra-main`",
)


def read(skill: str) -> str:
    return " ".join((SKILLS / skill / "SKILL.md").read_text(encoding="utf-8").split())


class SecurityPulumiSkillTests(unittest.TestCase):
    def assert_all(self, skill: str, needles: tuple[str, ...]) -> None:
        text = read(skill)
        for needle in needles:
            with self.subTest(skill=skill, needle=needle):
                self.assertIn(needle, text)

    def test_both_skills_state_scope_and_blocking_types(self) -> None:
        for skill in ("security-iam", "python-pulumi"):
            text = read(skill)
            if skill == "security-iam":
                self.assert_all(skill, SCOPE + BLOCKING_AWS)
            else:
                self.assert_all(skill, PULUMI_SCOPE + BLOCKING_AWS)
                self.assertIn("`hosting_scope.extra_allow` list", text)

    def test_security_iam_covers_every_security_area(self) -> None:
        self.assert_all("security-iam", SECURITY_AREAS)

    def test_python_pulumi_states_agent_operations_and_preview_gate(self) -> None:
        self.assert_all("python-pulumi", PULUMI)

    def test_python_pulumi_names_no_other_engine(self) -> None:
        text = read("python-pulumi").lower()
        self.assertNotIn("terraform", text)
        self.assertNotIn("terraspace", text)

    def test_pulumi_commands_are_refused_not_instructed(self) -> None:
        text = read("python-pulumi")
        self.assertIn(
            "never run `pulumi preview`, `pulumi up`, `pulumi refresh`, "
            "`pulumi import` or `pulumi destroy`",
            text,
        )


if __name__ == "__main__":
    unittest.main()
