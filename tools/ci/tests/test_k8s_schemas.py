"""The stored Kubernetes schemas are complete and unchanged (no schema download)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from collections.abc import Iterator
from pathlib import Path
from unittest import mock

import yaml

RUNNER_DIR = Path(__file__).resolve().parents[3] / "plugins" / "devops-sdlc" / "tests"
sys.path.insert(0, str(RUNNER_DIR))
import fixtures_runner  # noqa: E402

# The custom resource groups of the fixtures, which the chart run may skip. Every other
# group needs a stored schema.
CUSTOM = {"argoproj.io", "kafka.strimzi.io", "monitoring.coreos.com"}
CUSTOM |= {"policy.sigstore.dev"}


def schema_name(api_version: str, kind: str) -> str:
    """Return the file name that ``K8S_SCHEMA_LOCATION`` asks for."""
    group, _, version = api_version.rpartition("/")
    parts = [kind.lower(), group.split(".")[0], version]
    return "-".join(part for part in parts if part) + ".json"


def resources(document: object) -> Iterator[tuple[str, str]]:
    """Yield ``(apiVersion, kind)``; a ``List`` stands for its items (kubeconform)."""
    if not isinstance(document, dict):
        return
    if document.get("kind") == "List" and isinstance(document.get("items"), list):
        for item in document["items"]:
            yield from resources(item)
    elif "apiVersion" in document and "kind" in document:
        yield str(document["apiVersion"]), str(document["kind"])


def parsed(text: str, source: str = "manifest") -> list[tuple[str, str]]:
    """Return the resources of one YAML stream; a stream that does not parse fails."""
    try:
        return [r for doc in yaml.safe_load_all(text) for r in resources(doc)]
    except yaml.YAMLError as error:
        raise AssertionError(f"{source} does not parse as YAML: {error}") from error


def manifest_paths(root: Path) -> list[Path]:
    """Return the YAML and JSON files that may hold a manifest."""
    return [
        path
        for folder in ("charts/render", "policies")
        for suffix in ("*.yaml", "*.yml", "*.json")
        for path in root.glob(f"{folder}/**/{suffix}")
    ]


def fixture_resources() -> list[tuple[str, str]]:
    found = []
    for path in manifest_paths(fixtures_runner.FIXTURES):
        found += parsed(path.read_text(encoding="utf-8"), str(path))
    return found


def needed_schemas(found: list[tuple[str, str]]) -> set[str]:
    """Return the schema files that resources outside the custom groups need."""
    return {
        schema_name(api_version, kind)
        for api_version, kind in found
        if api_version.rpartition("/")[0] not in CUSTOM
    }


def missing_schemas(found: list[tuple[str, str]]) -> set[str]:
    stored = {path.name for path in fixtures_runner.K8S_SCHEMAS.glob("*.json")}
    return needed_schemas(found) - stored


class StoredSchemaTests(unittest.TestCase):
    def empty_schema_folder(self) -> None:
        """What is missing must not depend on the schemas stored today."""
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        patch = mock.patch.object(fixtures_runner, "K8S_SCHEMAS", Path(work.name))
        patch.start()
        self.addCleanup(patch.stop)

    def test_yaml_and_json_manifests_are_read(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work) / "policies" / "x"
            folder.mkdir(parents=True)
            for name in ("a.yaml", "b.yml", "c.json", "d.txt"):
                (folder / name).write_text("{}", encoding="utf-8")
            found = sorted(path.name for path in manifest_paths(Path(work)))
        self.assertEqual(found, ["a.yaml", "b.yml", "c.json"])

    def test_every_built_in_fixture_kind_has_a_stored_schema(self) -> None:
        found = fixture_resources()
        self.assertTrue(needed_schemas(found))
        self.assertEqual(missing_schemas(found), set())

    def test_every_listed_custom_group_is_used_by_a_fixture(self) -> None:
        used = {api.rpartition("/")[0] for api, _ in fixture_resources()}
        self.assertEqual(CUSTOM - used, set())

    def test_a_kind_without_a_schema_is_reported_whatever_its_group(self) -> None:
        self.empty_schema_folder()
        for api_version, kind in (
            ("storage.k8s.io/v1", "StorageClass"),
            ("coordination.k8s.io/v1", "Lease"),
            ("scheduling.k8s.io/v1", "PriorityClass"),
            ('"apps/v1"', "Deployment"),
            ("'v1'", "'ConfigMap'"),
        ):
            manifest = f"apiVersion: {api_version}\nkind: {kind}\n"
            with self.subTest(kind=kind):
                self.assertEqual(len(missing_schemas(parsed(manifest))), 1)

    def test_a_listed_custom_resource_needs_no_schema(self) -> None:
        manifest = "apiVersion: argoproj.io/v1alpha1\nkind: Rollout\n"
        self.assertEqual(needed_schemas(parsed(manifest)), set())

    def test_every_yaml_form_of_a_resource_is_read(self) -> None:
        self.empty_schema_folder()
        for name, manifest in (
            ("flow style", "{apiVersion: v1, kind: ConfigMap}\n"),
            ("quoted keys", '"apiVersion": v1\n"kind": ConfigMap\n'),
            (
                "list items",
                "apiVersion: v1\nkind: List\nitems:\n"
                "- {apiVersion: v1, kind: ConfigMap}\n",
            ),
        ):
            with self.subTest(name):
                self.assertEqual(
                    missing_schemas(parsed(manifest)), {"configmap-v1.json"}
                )

    def test_a_file_that_does_not_parse_fails_with_its_name(self) -> None:
        with self.assertRaisesRegex(AssertionError, "broken.yaml does not parse"):
            parsed("kind: [", "broken.yaml")

    def test_stored_schemas_match_their_checksums(self) -> None:
        self.assertEqual(fixtures_runner.schema_problems(), [])

    def test_a_missing_or_broken_checksum_list_is_named(self) -> None:
        with tempfile.TemporaryDirectory() as work:
            with mock.patch.object(fixtures_runner, "K8S_SCHEMAS", Path(work)):
                self.assertIn("is missing", fixtures_runner.schema_problems()[0])
                (Path(work) / "SHA256SUMS").write_text("\n", encoding="utf-8")
                self.assertIn("line 1", fixtures_runner.schema_problems()[0])
