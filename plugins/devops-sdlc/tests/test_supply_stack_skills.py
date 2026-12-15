"""Statements of the skills supply-chain and local-stack (Story 4.5)."""

import pathlib
import unittest

PLUGIN = pathlib.Path(__file__).resolve().parent.parent
SKILLS = PLUGIN / "skills"


def read(name):
    return " ".join((SKILLS / name / "SKILL.md").read_text(encoding="utf-8").split())


class SupplyChainTests(unittest.TestCase):
    def test_requires_ghcr_signing_attestations_policy_and_sealed_secrets(self):
        text = read("supply-chain")
        for needle in (
            "`ghcr.io/<org>/<service>@sha256:<64 hex>`",
            "Dual cosign signing",
            "keyless signature through the GitHub OIDC identity",
            "SBOM and a provenance attestation",
            "`ClusterImagePolicy`",
            "warn mode in org phase P1",
            "enforce mode from P2",
            "bring-your-own sealing key",
            "backed up off-cluster",
            "`SealedSecret` only",
        ):
            self.assertIn(needle, text)

    def test_names_the_three_blocking_findings(self):
        text = read("supply-chain")
        for needle in (
            "A reference to any registry other than GHCR is a blocking finding",
            "A tag-only image, with no digest, is a blocking finding",
            "A plain `Secret` with data in a test or prod render set is a blocking",
            "A Kyverno resource of any kind in a diff is a blocking finding",
        ):
            self.assertIn(needle, text)


class LocalStackTests(unittest.TestCase):
    def test_describes_the_stack_targets_and_modes(self):
        text = read("local-stack")
        for needle in (
            "k3d creates the cluster and a local registry",
            "Tilt builds the service image",
            "`values-local.yaml`",
            "`make stack-up`",
            "`make stack-test`",
            "`make stack-logs SERVICE=<name>`",
            "`make stack-down`",
            "0 success, 1 failure, 2 environment missing",
            "3 timeout",
            "Host mode",
            "Container mode",
            "slim profile",
            "2-hour retention",
        ):
            self.assertIn(needle, text)

    def test_states_the_required_gate_and_the_sibling_plugins(self):
        text = read("local-stack")
        for needle in (
            "`make stack-test` is a required gate (R3) in every repository this plugin "
            "governs",
            "php, rust and react sibling plugins",
            "org phase P3",
            "when the team lead plugin exists",
            "outside this plugin's control",
        ):
            self.assertIn(needle, text)

    def test_no_floating_latest_tag(self):
        for name in ("supply-chain", "local-stack"):
            self.assertNotIn(":latest", read(name))


if __name__ == "__main__":
    unittest.main()
