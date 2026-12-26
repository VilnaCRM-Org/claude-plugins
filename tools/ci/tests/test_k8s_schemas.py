"""The stored Kubernetes schemas are complete and unchanged (no schema download)."""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

RUNNER_DIR = Path(__file__).resolve().parents[3] / "plugins" / "devops-sdlc" / "tests"
sys.path.insert(0, str(RUNNER_DIR))
import fixtures_runner  # noqa: E402

# API groups that the Kubernetes schemas cover; "" is the core group.
BUILT_IN = {"", "admissionregistration.k8s.io", "apps", "autoscaling", "batch"}
BUILT_IN |= {"networking.k8s.io", "policy", "rbac.authorization.k8s.io"}


def schema_name(api_version: str, kind: str) -> str:
    """Return the file name that ``K8S_SCHEMA_LOCATION`` asks for."""
    group, _, version = api_version.rpartition("/")
    parts = [kind.lower(), group.split(".")[0], version]
    return "-".join(part for part in parts if part) + ".json"


def built_in_documents() -> set[str]:
    root = fixtures_runner.FIXTURES
    found = set()
    for pattern in ("charts/render/**/*.yaml", "policies/**/*.yaml"):
        for path in root.glob(pattern):
            for doc in re.split(r"(?m)^---", path.read_text(encoding="utf-8")):
                api = re.search(r"(?m)^apiVersion:\s*(\S+)", doc)
                kind = re.search(r"(?m)^kind:\s*(\S+)", doc)
                if api and kind and api[1].rpartition("/")[0] in BUILT_IN:
                    found.add(schema_name(api[1], kind[1]))
    return found


class StoredSchemaTests(unittest.TestCase):
    def test_every_built_in_fixture_kind_has_a_stored_schema(self) -> None:
        wanted = built_in_documents()
        self.assertTrue(wanted)
        stored = {path.name for path in fixtures_runner.K8S_SCHEMAS.glob("*.json")}
        self.assertEqual(wanted - stored, set())

    def test_stored_schemas_match_their_checksums(self) -> None:
        self.assertEqual(fixtures_runner.schema_problems(), [])
