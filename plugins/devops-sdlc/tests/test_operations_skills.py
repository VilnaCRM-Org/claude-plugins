"""Statements of the operational skills of Story 5.2.

``observability``, ``incident-response``, ``backup-recovery`` and ``drift-management``
are rewritten for the cluster and the read-only path.
"""

from __future__ import annotations

import unittest
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[1] / "skills"

STATEMENTS = {
    "observability": (
        "VictoriaMetrics",
        "vmalert",
        "Alertmanager",
        "VictoriaLogs",
        "Vector",
        "Perses dashboards",
        "`service:http_error_ratio:rate5m`",
        "`service:http_server_request_duration_seconds:p95_5m`",
        "`service:container_restarts:increase15m`",
        "`promtool test rules`",
        "A user identifier, a request identifier",
        "is never a label",
        "`trace_id`",
    ),
    "incident-response": (
        "read-only kubeconfig",
        "`observe.py query",
        "kill pull request",
        "rollback workflow",
        "org GitHub App",
        "never dispatches",
        "GitOps revert pull request",
        "Direct kubectl writes are prohibited",
    ),
    "backup-recovery": (
        "CloudNativePG",
        "pgBackRest",
        "R2",
        "restore drills",
        "`drill_evidence.py check`",
        "Never run a restore",
    ),
    "drift-management": (
        "`OutOfSync`",
        "Argo CD",
        "Pulumi drift result",
        "preview artifact",
        "`hosting_scope.py fetch",
        "never runs `pulumi refresh`",
    ),
}


def read(name: str) -> str:
    return " ".join((SKILLS / name / "SKILL.md").read_text(encoding="utf-8").split())


class OperationsSkillTests(unittest.TestCase):
    def test_each_skill_keeps_its_statements(self) -> None:
        for name, needles in STATEMENTS.items():
            text = read(name)
            for needle in needles:
                with self.subTest(skill=name, needle=needle):
                    self.assertIn(needle, text)

    def test_no_skill_names_the_retired_engines_or_clouds(self) -> None:
        for name in STATEMENTS:
            text = read(name).lower()
            for word in ("terraform", "terraspace", "s3://", "sns "):
                with self.subTest(skill=name, word=word):
                    self.assertNotIn(word, text)


if __name__ == "__main__":
    unittest.main()
