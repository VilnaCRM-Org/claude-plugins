"""The stored Kubernetes schemas are complete and unchanged (no schema download)."""

from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RUNNER_DIR = Path(__file__).resolve().parents[3] / "plugins" / "devops-sdlc" / "tests"
sys.path.insert(0, str(RUNNER_DIR))
import fixtures_runner  # noqa: E402

# The custom resource groups of the fixtures, which the chart run may skip. Every other
# group needs a stored schema.
CUSTOM = {"argoproj.io", "kafka.strimzi.io", "monitoring.coreos.com"}
CUSTOM |= {"policy.sigstore.dev"}
API_VERSION = re.compile(r"""(?m)^apiVersion:\s*['"]?([^\s'"]+)""")
KIND = re.compile(r"""(?m)^kind:\s*['"]?([^\s'"]+)""")


def schema_name(api_version: str, kind: str) -> str:
    """Return the file name that ``K8S_SCHEMA_LOCATION`` asks for."""
    group, _, version = api_version.rpartition("/")
    parts = [kind.lower(), group.split(".")[0], version]
    return "-".join(part for part in parts if part) + ".json"


def needed_schemas(text: str) -> set[str]:
    """Return the schema files that the manifests of one YAML stream need."""
    found = set()
    for doc in re.split(r"(?m)^---", text):
        api, kind = API_VERSION.search(doc), KIND.search(doc)
        if api and kind and api[1].rpartition("/")[0] not in CUSTOM:
            found.add(schema_name(api[1], kind[1]))
    return found


def missing_schemas(text: str) -> set[str]:
    stored = {path.name for path in fixtures_runner.K8S_SCHEMAS.glob("*.json")}
    return needed_schemas(text) - stored


def fixture_manifests() -> str:
    root = fixtures_runner.FIXTURES
    paths = [*root.glob("charts/render/**/*.y*ml"), *root.glob("policies/**/*.y*ml")]
    return "\n---\n".join(path.read_text(encoding="utf-8") for path in paths)


class StoredSchemaTests(unittest.TestCase):
    def test_every_built_in_fixture_kind_has_a_stored_schema(self) -> None:
        self.assertTrue(needed_schemas(fixture_manifests()))
        self.assertEqual(missing_schemas(fixture_manifests()), set())

    def test_every_listed_custom_group_is_used_by_a_fixture(self) -> None:
        used = API_VERSION.findall(fixture_manifests())
        self.assertEqual(CUSTOM - {api.rpartition("/")[0] for api in used}, set())

    def test_a_kind_without_a_schema_is_reported_whatever_its_group(self) -> None:
        for api_version, kind in (
            ("storage.k8s.io/v1", "StorageClass"),
            ("coordination.k8s.io/v1", "Lease"),
            ("scheduling.k8s.io/v1", "PriorityClass"),
            ('"apps/v1"', "Deployment"),
            ("'v1'", "'ConfigMap'"),
        ):
            manifest = f"apiVersion: {api_version}\nkind: {kind}\n"
            with self.subTest(kind=kind):
                self.assertEqual(len(missing_schemas(manifest)), 1)

    def test_a_listed_custom_resource_needs_no_schema(self) -> None:
        manifest = "apiVersion: argoproj.io/v1alpha1\nkind: Rollout\n"
        self.assertEqual(needed_schemas(manifest), set())

    def test_stored_schemas_match_their_checksums(self) -> None:
        self.assertEqual(fixtures_runner.schema_problems(), [])

    def test_a_missing_or_broken_checksum_list_is_named(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            with mock.patch.object(fixtures_runner, "K8S_SCHEMAS", Path(work)):
                self.assertIn("is missing", fixtures_runner.schema_problems()[0])
                (Path(work) / "SHA256SUMS").write_text("\n", encoding="utf-8")
                self.assertIn("line 1", fixtures_runner.schema_problems()[0])
