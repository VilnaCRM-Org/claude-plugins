"""Tests of the hosting scope check, the generated policy and the fetch (Story 2.9)."""

from __future__ import annotations

import contextlib
import errno
import importlib.util
import io
import json
import os
import runpy
import shutil
import socket
import subprocess
import sys
import tempfile
import tracemalloc
import unittest
import unittest.mock
import zipfile
import zlib
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import hosting_scope  # noqa: E402
from gh_comments import GhError  # noqa: E402

FIXTURES = PLUGIN / "tests" / "fixtures" / "pulumi-previews"
SCRIPT = PLUGIN / "scripts" / "hosting_scope.py"
SHA = "0123456789abcdef0123456789abcdef01234567"
OTHER_SHA = "fedcba9876543210fedcba9876543210fedcba98"


def run_cli(*arguments: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = hosting_scope.main(list(arguments))
    return code, out.getvalue(), err.getvalue()


def check_file(path: Path, *extra: str) -> tuple[int, str, str]:
    return run_cli("check", str(path), *extra)


def make_zip(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def listing(*artifacts: dict) -> bytes:
    return json.dumps({"artifacts": list(artifacts)}).encode()


def artifact(identifier: int, sha: str = SHA, **extra: object) -> dict:
    return {
        "id": identifier,
        "name": "pulumi-preview",
        "workflow_run": {"head_sha": sha},
        **extra,
    }


class FakeGh:
    """Records every gh call and serves a listing and a zip."""

    def __init__(self, artifacts: bytes, archive: bytes = b"") -> None:
        self.artifacts = artifacts
        self.archive = archive
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str]) -> bytes:
        self.calls.append(args)
        route = args[-1]
        if route.endswith("/zip"):
            return self.archive
        return self.artifacts


class NoNetworkCase(unittest.TestCase):
    def setUp(self) -> None:
        guard = unittest.mock.patch.object(
            socket.socket, "connect", side_effect=AssertionError("network")
        )
        guard.start()
        self.addCleanup(guard.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()


class CheckFixtureTests(NoNetworkCase):
    def test_every_disallowed_type_is_blocking_and_named(self):
        files = sorted((FIXTURES / "disallowed").glob("*.json"))
        self.assertEqual(len(files), 8)
        for file in files:
            with self.subTest(file=file.name):
                code, out, _ = check_file(file)
                doc = json.loads(file.read_text(encoding="utf-8"))
                rtype = doc["steps"][1]["newState"]["type"]
                self.assertEqual(code, 1)
                self.assertIn(f"VIOLATION: hosting scope: {rtype}:", out)

    def test_every_allowed_type_passes(self):
        files = sorted((FIXTURES / "allowed").glob("*.json"))
        self.assertEqual(len(files), 11)
        for file in files:
            with self.subTest(file=file.name):
                self.assertEqual(check_file(file)[::2], (0, ""))

    def test_directories_check_every_file(self):
        self.assertEqual(check_file(FIXTURES / "allowed")[:2], (0, "OK\n"))
        code, out, _ = check_file(FIXTURES / "disallowed")
        self.assertEqual((code, out.count("VIOLATION")), (1, 8))

    def test_mail_and_iam_types_block_and_records_pass(self):
        for file in sorted((FIXTURES / "mail-and-iam").glob("*.json")):
            with self.subTest(file=file.name):
                code, out, _ = check_file(file)
                self.assertEqual(code, 1)
                self.assertIn("VIOLATION: hosting scope: aws:", out)
        self.assertEqual(check_file(FIXTURES / "mail-allowed")[:2], (0, "OK\n"))

    def test_extra_allow_needs_an_approved_entry(self):
        profiles = FIXTURES / "profiles"
        droplet = FIXTURES / "extra-allow" / "digitalocean-droplet.json"
        other = FIXTURES / "extra-allow" / "other-provider.json"
        approved = ("--profile", str(profiles / "approved.yml"))
        self.assertEqual(check_file(droplet, *approved)[:2], (0, "OK\n"))
        code, out, _ = check_file(other, *approved)
        self.assertEqual(code, 1)
        self.assertIn("hcloud:index/server:Server", out)
        for name in ("unapproved.yml", "none.yml", "empty-list.yml"):
            with self.subTest(profile=name):
                code, out, _ = check_file(droplet, "--profile", str(profiles / name))
                self.assertEqual(code, 1)
                self.assertIn("digitalocean:index/droplet:Droplet", out)

    def test_aws_is_admitted_only_by_an_approved_prefix(self):
        profile = str(FIXTURES / "profiles" / "aws.yml")
        narrow = str(FIXTURES / "profiles" / "aws-sqs.yml")
        sqs = FIXTURES / "disallowed" / "aws-sqs-queue-queue.json"
        self.assertEqual(check_file(sqs)[0], 1)
        self.assertEqual(check_file(sqs, "--profile", profile)[:2], (0, "OK\n"))
        self.assertEqual(check_file(sqs, "--profile", narrow)[:2], (0, "OK\n"))
        for file in sorted((FIXTURES / "mail-and-iam").glob("*.json")):
            with self.subTest(file=file.name):
                code, out, _ = check_file(file, "--profile", narrow)
                self.assertEqual(code, 1)
                self.assertIn("VIOLATION: hosting scope: aws:", out)

    def test_same_and_read_steps_are_ignored_and_creates_block(self):
        self.assertEqual(
            check_file(FIXTURES / "steps" / "all-same.json")[:2], (0, "OK\n")
        )
        self.assertEqual(check_file(FIXTURES / "steps" / "creates.json")[0], 1)

    def test_converged_and_drifted_stacks(self):
        flag = "--expect-no-changes"
        converged = FIXTURES / "converged" / "converged.json"
        drifted = FIXTURES / "drifted" / "drifted.json"
        self.assertEqual(check_file(converged, flag)[:2], (0, "OK\n"))
        self.assertEqual(check_file(drifted)[:2], (0, "OK\n"))
        code, out, _ = check_file(drifted, flag)
        self.assertEqual(code, 1)
        self.assertIn("VIOLATION: drift: urn:pulumi:rehearsal::platform::", out)
        self.assertIn("contabo:index/instance:Instance::node-1", out)

    def test_delete_uses_the_old_state_and_a_missing_type_blocks(self):
        code, out, _ = check_file(FIXTURES / "steps" / "delete-uses-old-state.json")
        self.assertEqual(code, 1)
        self.assertIn("hosting scope: aws:s3/bucket:Bucket", out)
        code, out, _ = check_file(FIXTURES / "steps" / "no-type.json")
        self.assertEqual(code, 1)
        self.assertIn("names no resource type", out)

    def test_malformed_previews_block(self):
        for name in (
            "not-an-object.json",
            "steps-not-list.json",
            "steps/bad-step.json",
        ):
            with self.subTest(name=name):
                code, out, _ = check_file(FIXTURES / name)
                self.assertEqual(code, 1)
                self.assertIn("VIOLATION: malformed preview", out)

    def test_provider_resources_follow_the_provider_prefix(self):
        allowed = hosting_scope.load_allowlist()
        self.assertTrue(hosting_scope.type_allowed("pulumi:providers:contabo", allowed))
        self.assertFalse(hosting_scope.type_allowed("pulumi:providers:aws", allowed))
        self.assertTrue(hosting_scope.type_allowed("pulumi:pulumi:Stack", allowed))
        self.assertFalse(hosting_scope.type_allowed("pulumi:other:Thing", allowed))

    def test_typed_components_are_in_scope_only_when_the_step_says_custom_false(self):
        allowed = hosting_scope.load_allowlist()
        token = "acme:network:Vpc"

        def step(state, op="create"):
            return {"op": op, "urn": "u", **state}

        component = {"newState": {"type": token, "custom": False}}
        self.assertEqual(hosting_scope.check({"steps": [step(component)]}, allowed), [])
        gone = {"oldState": {"type": token, "custom": False}}
        self.assertEqual(
            hosting_scope.check({"steps": [step(gone, "delete")]}, allowed), []
        )
        for state in (
            {"newState": {"type": token}},
            {"newState": {"type": token, "custom": True}},
            {"newState": {"type": "aws:ec2/vpc:Vpc", "custom": False}},
            {"newState": {"type": "awsx:ec2:Vpc", "custom": False}},
            {"newState": {"type": "pulumi:other:Thing", "custom": False}},
            {"newState": {"type": "acme:Vpc", "custom": False}},
            {"newState": {"type": "acme:a:b:Vpc", "custom": False}},
        ):
            with self.subTest(state=state):
                found = hosting_scope.check({"steps": [step(state)]}, allowed)
                self.assertEqual([item[0] for item in found], ["hosting scope"])
        self.assertTrue(hosting_scope.type_allowed(token, allowed, True))
        self.assertFalse(hosting_scope.type_allowed(token, allowed))
        self.assertTrue(hosting_scope.component_type("acme:net/sub:Vpc"))

    def test_python_and_rego_fixtures_agree_on_a_component_and_a_provider(self):
        allowed = hosting_scope.load_allowlist()
        good = FIXTURES / "allowed" / "acme-network-vpc-component.json"
        bad = FIXTURES / "disallowed" / "digitalocean-index-droplet-droplet.json"
        for file, count in ((good, 0), (bad, 1)):
            document = json.loads(file.read_text(encoding="utf-8"))
            with self.subTest(file=file.name):
                self.assertEqual(len(hosting_scope.check(document, allowed)), count)
        conftest = shutil.which("conftest")
        if not conftest:
            self.skipTest("conftest not installed")
        for file, code in ((good, 0), (bad, 1)):
            done = subprocess.run(  # noqa: S603
                [
                    conftest,
                    "test",
                    "--policy",
                    str(PLUGIN / "policy" / "hosting-scope.rego"),
                    "--namespace",
                    "hosting_scope",
                    str(file),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(done.returncode, code, done.stdout)

    def test_the_generated_rego_carries_the_component_rule(self):
        text = hosting_scope.REGO.read_text("utf-8")
        for part in (
            "is_component(step) if",
            "state.custom == false",
            'not startswith(state.type, "aws")',
            "not is_component(step)",
        ):
            self.assertIn(part, text)

    def test_pure_core_accepts_an_empty_steps_list_only(self):
        self.assertEqual(hosting_scope.check({"steps": []}, ["contabo:"]), [])

    def test_pure_core_refuses_a_document_without_steps(self):
        for document in ({}, {"steps": None}):
            self.assertEqual(
                hosting_scope.check(document, ["contabo:"])[0][0], "malformed preview"
            )


class CheckErrorTests(NoNetworkCase):
    def test_unreadable_inputs_exit_two(self):
        cases = (
            [str(FIXTURES / "broken.json")],
            [str(FIXTURES / "missing.json")],
            [str(FIXTURES / "empty")],
            [str(FIXTURES / "allowed"), "--profile", str(FIXTURES / "missing.yml")],
        )
        for arguments in cases:
            with self.subTest(arguments=arguments):
                code, out, err = run_cli("check", *arguments)
                self.assertEqual((code, out), (2, ""))
                self.assertIn("ERROR: cannot check the preview", err)


class AllowlistTests(NoNetworkCase):
    def write(self, text: str) -> Path:
        path = self.tmp / "allow.json"
        path.write_text(text, encoding="utf-8")
        return path

    def test_shipped_allowlist(self):
        self.assertEqual(
            hosting_scope.load_allowlist(),
            ["contabo:", "cloudflare:", "github:", "random:", "tls:", "command:"],
        )

    def test_bad_allowlists_are_refused(self):
        for text in (
            "[]",
            "{}",
            '{"allowed_prefixes": []}',
            '{"allowed_prefixes": ["aws"]}',
            '{"allowed_prefixes": [1]}',
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                hosting_scope.load_allowlist(self.write(text))

    def test_approved_prefix_rules(self):
        entry = {"prefix": "do:", "approved_by": "m", "approval_ref": "a/b#1"}
        self.assertEqual(hosting_scope.approved_prefix(entry), "do:")
        aws = {**entry, "prefix": "aws:ec2/"}
        self.assertEqual(hosting_scope.approved_prefix(aws), "aws:ec2/")
        for bad in (
            "text",
            {**entry, "approval_ref": ""},
            {**entry, "approved_by": None},
            {**entry, "prefix": "do"},
            {**entry, "prefix": "do*:"},
        ):
            with self.subTest(entry=bad):
                self.assertIsNone(hosting_scope.approved_prefix(bad))

    def test_extra_prefixes_ignores_a_non_list(self):
        self.assertEqual(hosting_scope.extra_prefixes({"extra_allow": "x"}), [])

    def test_scalar_profile_has_no_scope_node(self):
        path = self.tmp / "scalar.yml"
        path.write_text("just text\n", encoding="utf-8")
        self.assertEqual(hosting_scope.hosting_scope_node(path), {})


class RegoTests(NoNetworkCase):
    def test_committed_policy_is_current(self):
        expected = hosting_scope.render_rego(hosting_scope.load_allowlist())
        self.assertEqual(
            (PLUGIN / "policy" / "hosting-scope.rego").read_text("utf-8"), expected
        )

    def test_policy_denies_a_changed_step_without_a_type(self):
        text = (PLUGIN / "policy" / "hosting-scope.rego").read_text("utf-8")
        self.assertIn("not step_type(step)", text)
        self.assertIn("names no resource type", text)

    def test_policy_denies_a_step_that_is_not_a_mapping(self):
        text = (PLUGIN / "policy" / "hosting-scope.rego").read_text("utf-8")
        self.assertIn("not is_object(step)", text)
        self.assertIn("a step is not a mapping", text)

    def test_policy_denies_a_preview_without_a_steps_list(self):
        text = (PLUGIN / "policy" / "hosting-scope.rego").read_text("utf-8")
        self.assertIn("not is_array(input.steps)", text)
        self.assertIn("steps is not a list", text)

    def test_policy_lists_every_prefix(self):
        text = hosting_scope.render_rego(["contabo:", "github:"])
        self.assertIn('"contabo:"', text)
        self.assertNotIn("cloudflare", text)
        self.assertIn("package hosting_scope", text)

    def test_generate_rego_writes_the_file(self):
        out = self.tmp / "hosting-scope.rego"
        code, stdout, _ = run_cli("generate-rego", "--out", str(out))
        self.assertEqual((code, stdout), (0, f"wrote {out}\n"))
        self.assertEqual(out.read_text("utf-8"), hosting_scope.REGO.read_text("utf-8"))

    def test_generate_rego_errors_exit_two(self):
        code, _, err = run_cli(
            "generate-rego", "--allowlist", str(self.tmp / "none.json")
        )
        self.assertEqual(code, 2)
        self.assertIn("ERROR: cannot generate the policy", err)


class FetchTests(NoNetworkCase):
    def setUp(self) -> None:
        super().setUp()
        self.out = self.tmp / "out"
        self.profile = self.tmp / "profile.yml"
        self.profile.write_text(
            "hosting_scope:\n  preview_artifact: pulumi-preview\n", encoding="utf-8"
        )
        self.good = make_zip(
            {"preview.json": b'{"steps": []}', "nested/two.json": b"{}"}
        )

    def run_fetch(
        self, gh: FakeGh, profile: Path | None = None
    ) -> tuple[int, str, str]:
        arguments = (
            "fetch",
            "--repo",
            "acme/platform",
            "--sha",
            SHA,
            "--profile",
            str(profile or self.profile),
            "--out",
            str(self.out),
            "--allow-network",
        )
        with unittest.mock.patch.object(hosting_scope, "default_runner", gh):
            return run_cli(*arguments)

    def files(self) -> list[str]:
        return sorted(
            str(p.relative_to(self.tmp)) for p in self.tmp.rglob("*") if p.is_file()
        )

    def test_fetch_unpacks_the_head_sha_artifact_with_get_requests(self):
        gh = FakeGh(
            listing(artifact(5, OTHER_SHA), artifact(7), artifact(6)), self.good
        )
        code, out, _ = self.run_fetch(gh)
        self.assertEqual(code, 0)
        self.assertIn("unpacked 2 file(s)", out)
        self.assertEqual(
            (self.out / "preview.json").read_text("utf-8"), '{"steps": []}'
        )
        self.assertTrue((self.out / "nested" / "two.json").is_file())
        self.assertEqual(
            gh.calls,
            [
                [
                    "api",
                    "--method",
                    "GET",
                    "repos/acme/platform/actions/artifacts?name=pulumi-preview&per_page=100",
                ],
                [
                    "api",
                    "--method",
                    "GET",
                    "repos/acme/platform/actions/artifacts/7/zip",
                ],
            ],
        )
        for call in gh.calls:
            self.assertEqual(call[:3], ["api", "--method", "GET"])
        flat = [arg for call in gh.calls for arg in call]
        self.assertNotIn("-X", flat)
        self.assertNotIn("--input", flat)

    def test_fetch_pages_on_until_it_finds_the_artifact(self):
        full = listing(
            *[artifact(i, OTHER_SHA) for i in range(hosting_scope.PAGE_SIZE)]
        )
        pages = [full, listing(artifact(9))]

        class Paged(FakeGh):
            def __call__(self, args: list[str]) -> bytes:
                if not args[-1].endswith("/zip"):
                    self.artifacts = pages.pop(0)
                return super().__call__(args)

        gh = Paged(b"", self.good)
        code, _, _ = self.run_fetch(gh)
        self.assertEqual(code, 0)
        self.assertTrue(gh.calls[1][-1].endswith("&per_page=100&page=2"))
        self.assertTrue(gh.calls[2][-1].endswith("/artifacts/9/zip"))

    def test_fetch_stops_after_the_page_limit(self):
        full = listing(
            *[artifact(i, OTHER_SHA) for i in range(hosting_scope.PAGE_SIZE)]
        )
        gh = FakeGh(full, self.good)
        code, out, _ = self.run_fetch(gh)
        self.assertEqual((code, out), (1, "not run (preview artifact missing)\n"))
        self.assertEqual(len(gh.calls), hosting_scope.MAX_PAGES)

    def test_generated_rego_parses_where_opa_is_installed(self):
        opa = shutil.which("opa")
        if not opa:
            self.skipTest("opa not installed")
        done = subprocess.run(  # noqa: S603
            [opa, "check", str(PLUGIN / "policy" / "hosting-scope.rego")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_missing_stale_expired_and_other_name_record_not_run(self):
        cases = {
            "none": listing(),
            "stale": listing(artifact(1, OTHER_SHA)),
            "expired": listing(artifact(2, expired=True)),
            "other name": listing({**artifact(3), "name": "other"}),
            "no run": listing({"id": 4, "name": "pulumi-preview"}),
            "bad id": listing({**artifact(1), "id": "x"}),
            "not a mapping": listing("junk"),
        }
        for label, body in cases.items():
            with self.subTest(case=label):
                code, out, _ = self.run_fetch(FakeGh(body, self.good))
                self.assertEqual(
                    (code, out), (1, "not run (preview artifact missing)\n")
                )
                self.assertEqual(self.files(), ["profile.yml"])

    def test_unsafe_zip_writes_nothing(self):
        for name in (
            "../escape.json",
            "/abs/escape.json",
            "a/../../escape.json",
            "C:/x.json",
        ):
            with self.subTest(name=name):
                archive = make_zip({"ok.json": b"{}", name: b"{}"})
                code, out, err = self.run_fetch(FakeGh(listing(artifact(1)), archive))
                self.assertEqual((code, out), (1, ""))
                self.assertIn("unsafe zip entry", err)
                self.assertEqual(self.files(), ["profile.yml"])

    def test_names_the_disk_cannot_hold_are_refused_before_any_write(self):
        long_name = "a" * 256 + ".json"
        wide = "é" * 128 + ".json"
        deep = "/".join(["d" * 200] * 25) + "/x.json"
        for name in (long_name, wide, deep):
            with self.subTest(name=name[:20]):
                archive = make_zip({"ok.json": b"{}", name: b"{}"})
                code, out, err = self.run_fetch(FakeGh(listing(artifact(1)), archive))
                self.assertEqual((code, out), (1, ""))
                self.assertIn("zip entry", err)
                self.assertEqual(self.files(), ["profile.yml"])
        edge = "b" * 255
        hosting_scope.unpack(make_zip({edge: b"{}"}), self.out)
        self.assertEqual([path.name for path in self.out.iterdir()], [edge])

    def test_the_name_limit_comes_from_the_disk_with_a_fallback(self):
        self.assertEqual(hosting_scope._name_max(self.tmp / "new" / "deep"), 255)
        with unittest.mock.patch.object(
            hosting_scope.os, "pathconf", side_effect=OSError("no")
        ):
            self.assertEqual(hosting_scope._name_max(self.out), 255)
        with unittest.mock.patch.object(hosting_scope.os, "pathconf", return_value=10):
            with self.assertRaisesRegex(hosting_scope.UnsafeZipError, "name part"):
                hosting_scope.unpack(make_zip({"a" * 11: b"{}"}), self.out)

    def test_a_disk_with_no_name_limit_does_not_refuse_every_name(self):
        real = os.pathconf

        def answer(path, name):
            return -1 if name == "PC_NAME_MAX" else real(path, name)

        with unittest.mock.patch.object(hosting_scope.os, "pathconf", answer):
            self.assertEqual(hosting_scope._name_max(self.out), -1)
            hosting_scope._refuse_long(self.out, "x", ("a" * 300,))

    def test_a_failed_write_removes_everything_the_unpack_created(self):
        self.out.mkdir()
        (self.out / "keep.json").write_bytes(b"{}")
        (self.out / "old").mkdir()
        archive = make_zip(
            {
                "old/new.json": b"{}",
                "a/b/c.json": b"{}",
                "d.json": b"{}",
                "e.json": b"1",
            }
        )
        real = hosting_scope._write_member
        calls = []

        def flaky(root, name, payload, made):
            calls.append(name)
            if len(calls) == 4:
                raise OSError(errno.ENOSPC, "disk full")
            real(root, name, payload, made)

        with unittest.mock.patch.object(hosting_scope, "_write_member", flaky):
            with self.assertRaisesRegex(OSError, "disk full"):
                hosting_scope.unpack(archive, self.out)
        left = sorted(str(p.relative_to(self.out)) for p in self.out.rglob("*"))
        self.assertEqual(left, ["keep.json", "old"])

    def test_a_failed_write_through_the_command_exits_two_with_nothing_left(self):
        archive = make_zip({"a/x.json": b"{}", "b.json": b"{}"})
        real = hosting_scope._write_member
        calls = []

        def flaky(root, name, payload, made):
            calls.append(name)
            if len(calls) == 2:
                raise OSError(errno.EIO, "io")
            real(root, name, payload, made)

        with unittest.mock.patch.object(hosting_scope, "_write_member", flaky):
            code, out, err = self.run_fetch(FakeGh(listing(artifact(1)), archive))
        self.assertEqual((code, out), (2, ""))
        self.assertIn("cannot fetch the preview", err)
        self.assertEqual(self.files(), ["profile.yml"])

    def test_a_bad_member_stops_the_unpack_before_the_first_write(self):
        good = make_zip({"a/first.json": b"{}", "b/second.json": b'{"k": 1}'})
        flipped = bytearray(good)
        crc = zlib.crc32(b'{"k": 1}').to_bytes(4, "little")
        for _ in range(2):  # the local header and the central directory
            at = bytes(flipped).index(crc)
            flipped[at] ^= 0xFF
            flipped[at + 4 : at + 4] = b""
        encrypted = bytearray(good)
        for marker in (b"PK\x03\x04", b"PK\x01\x02"):
            at = bytes(encrypted).rindex(marker)
            offset = 6 if marker == b"PK\x03\x04" else 8
            encrypted[at + offset] |= 1
        for name, archive in (("crc", bytes(flipped)), ("encrypted", bytes(encrypted))):
            with self.subTest(name=name):
                write = unittest.mock.Mock()
                with unittest.mock.patch.object(hosting_scope, "_write_member", write):
                    with self.assertRaisesRegex(
                        hosting_scope.UnsafeZipError, "unreadable"
                    ):
                        hosting_scope.unpack(archive, self.out)
                write.assert_not_called()
                self.assertEqual(list(self.tmp.glob("out/**/*")), [])
                code, out, err = self.run_fetch(FakeGh(listing(artifact(1)), archive))
                self.assertEqual((code, out), (1, ""))
                self.assertIn("unusable preview artifact", err)
                self.assertEqual(self.files(), ["profile.yml"])

    def test_a_forged_size_cannot_make_the_unpack_buffer_the_real_data(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("bomb.json", bytes(64 * 1024 * 1024))
        forged = bytearray(buffer.getvalue())
        size = (64 * 1024 * 1024).to_bytes(4, "little")
        for _ in range(2):  # the local header, then the central directory
            at = bytes(forged).index(size)
            forged[at : at + 4] = (10).to_bytes(4, "little")
        tracemalloc.start()
        try:
            with self.assertRaises(hosting_scope.UnsafeZipError):
                hosting_scope.unpack(bytes(forged), self.out)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertLess(peak, 16 * 1024 * 1024)
        self.assertEqual(list(self.tmp.glob("out/**/*")), [])

    def test_a_member_shorter_than_its_declared_size_is_refused(self):
        content = b'{"k": 1}'
        for method in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w", method) as archive:
                archive.writestr("x.json", content)
            forged = bytearray(buffer.getvalue())
            declared = (len(content) + 100).to_bytes(4, "little")
            forged[22:26] = declared  # the local header
            central = bytes(forged).rindex(b"PK\x01\x02")
            forged[central + 24 : central + 28] = declared
            with self.subTest(method=method):
                write = unittest.mock.Mock()
                with unittest.mock.patch.object(hosting_scope, "_write_member", write):
                    with self.assertRaisesRegex(
                        hosting_scope.UnsafeZipError, "shorter than its declared"
                    ):
                        hosting_scope.unpack(bytes(forged), self.out)
                write.assert_not_called()
                self.assertEqual(list(self.tmp.glob("out/**/*")), [])
                code, out, _ = self.run_fetch(
                    FakeGh(listing(artifact(1)), bytes(forged))
                )
                self.assertEqual((code, out), (1, ""))
                self.assertEqual(self.files(), ["profile.yml"])

    def test_a_member_with_more_data_than_it_declares_is_refused(self):
        member = zipfile.ZipInfo("x.json")
        member.file_size = 2
        extra = unittest.mock.MagicMock()
        extra.__enter__.return_value = extra
        extra.read.side_effect = [b"{}", b"x"]
        archive = unittest.mock.Mock()
        archive.open.return_value = extra
        with self.assertRaisesRegex(hosting_scope.UnsafeZipError, "exceeds"):
            hosting_scope._read_members(archive, [member])

    def test_any_error_while_writing_rolls_back_and_is_raised(self):
        real = hosting_scope._write_member
        calls = []

        def interrupted(root, name, payload, made):
            calls.append(name)
            if len(calls) == 2:
                raise KeyboardInterrupt
            real(root, name, payload, made)

        archive = make_zip({"a/x.json": b"{}", "b.json": b"{}"})
        with unittest.mock.patch.object(hosting_scope, "_write_member", interrupted):
            with self.assertRaises(KeyboardInterrupt):
                hosting_scope.unpack(archive, self.out)
        self.assertEqual(list(self.out.rglob("*")), [])

    def test_existing_symbolic_link_under_the_out_directory_is_refused(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        self.out.mkdir()
        (self.out / "nested").symlink_to(outside, target_is_directory=True)
        (self.out / "preview.json").symlink_to(outside / "target.json")
        for name in ("nested/two.json", "preview.json"):
            with self.subTest(name=name):
                archive = make_zip({name: b"{}"})
                with self.assertRaisesRegex(
                    hosting_scope.UnsafeZipError, "symbolic link"
                ):
                    hosting_scope.unpack(archive, self.out)
                self.assertEqual(list(outside.iterdir()), [])

    def test_a_link_planted_after_the_preflight_is_refused_not_followed(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        self.out.mkdir()
        (self.out / "nested").symlink_to(outside, target_is_directory=True)
        (self.out / "leaf.json").symlink_to(outside / "leaf.json")
        archive = make_zip({"nested/two.json": b"{}"})
        with unittest.mock.patch.object(hosting_scope, "_target"):
            with self.assertRaisesRegex(hosting_scope.UnsafeZipError, "symbolic link"):
                hosting_scope.unpack(archive, self.out)
            with self.assertRaises(FileExistsError):
                hosting_scope.unpack(make_zip({"leaf.json": b"{}"}), self.out)
        self.assertEqual(list(outside.iterdir()), [])

    def test_a_file_where_a_folder_belongs_is_refused_and_other_errors_pass(self):
        self.out.mkdir()
        (self.out / "plain").write_bytes(b"x")
        archive = make_zip({"plain/two.json": b"{}"})
        with unittest.mock.patch.object(hosting_scope, "_target"):
            with self.assertRaises(hosting_scope.UnsafeZipError):
                hosting_scope.unpack(archive, self.out)
            with unittest.mock.patch.object(
                hosting_scope.os, "mkdir", side_effect=PermissionError("no")
            ):
                with self.assertRaises(PermissionError):
                    hosting_scope.unpack(make_zip({"new/a.json": b"{}"}), self.out)

    def test_unpacking_on_a_non_posix_system_is_refused_clearly(self):
        archive = make_zip({"a.json": b"{}"})
        with unittest.mock.patch.object(hosting_scope.os, "name", "nt"):
            with self.assertRaisesRegex(ValueError, "POSIX"):
                hosting_scope.unpack(archive, self.out)
        self.assertFalse(self.out.exists())

    def test_an_empty_member_name_is_refused(self):
        with self.assertRaisesRegex(hosting_scope.UnsafeZipError, "unsafe zip entry"):
            hosting_scope._member_parts("")

    def test_the_out_path_expands_home_and_refuses_a_nul_byte(self):
        with unittest.mock.patch.dict(
            hosting_scope.os.environ, {"HOME": str(self.tmp)}
        ):
            self.assertEqual(hosting_scope.normalise_out("~/x"), self.tmp / "x")
        with self.assertRaisesRegex(ValueError, "NUL"):
            hosting_scope.normalise_out("a\0b")

    def test_an_out_path_through_a_link_names_the_resolved_path(self):
        real = self.tmp / "real"
        real.mkdir()
        link = self.tmp / "link"
        link.symlink_to(real, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "resolved path") as caught:
            hosting_scope.unpack(make_zip({"a.json": b"{}"}), link / "out")
        self.assertIn(str(real), str(caught.exception))
        (self.tmp / "afile").write_bytes(b"x")
        with self.assertRaisesRegex(ValueError, "symbolic link or a file"):
            hosting_scope.unpack(make_zip({"a.json": b"{}"}), self.tmp / "afile" / "o")
        with unittest.mock.patch.object(
            hosting_scope.os, "mkdir", side_effect=PermissionError("no")
        ):
            with self.assertRaises(PermissionError):
                hosting_scope.unpack(make_zip({"a.json": b"{}"}), self.tmp / "n" / "o")

    def test_oversized_zip_is_refused(self):
        archive = make_zip({"big.json": b"{}"})
        with unittest.mock.patch.object(hosting_scope, "MAX_UNPACKED_BYTES", 1):
            code, _, err = self.run_fetch(FakeGh(listing(artifact(1)), archive))
        self.assertEqual(code, 1)
        self.assertIn("size limit", err)
        self.assertEqual(self.files(), ["profile.yml"])

    def test_directory_entries_are_skipped(self):
        archive = make_zip({"dir/": b"", "dir/a.json": b"{}"})
        code, out, _ = self.run_fetch(FakeGh(listing(artifact(1)), archive))
        self.assertEqual(code, 0)
        self.assertIn("unpacked 1 file(s)", out)

    def test_fetch_refuses_without_the_flag_and_starts_no_gh(self):
        gh = FakeGh(listing(artifact(1)), self.good)
        with unittest.mock.patch.object(hosting_scope, "default_runner", gh):
            code, _, err = run_cli(
                "fetch", "--repo", "a/b", "--sha", SHA, "--profile",
                str(self.profile), "--out", str(self.out),
            )  # fmt: skip
        self.assertEqual(code, 2)
        self.assertIn("--allow-network", err)
        self.assertEqual(gh.calls, [])

    def test_bad_zip_exits_one(self):
        code, _, err = self.run_fetch(FakeGh(listing(artifact(1)), b"not a zip"))
        self.assertEqual(code, 1)
        self.assertIn("unusable preview artifact", err)

    def test_gh_and_input_errors_exit_two(self):
        def boom(args: list[str]) -> bytes:
            raise GhError("boom token=abc123abc123abc123")

        with unittest.mock.patch.object(hosting_scope, "default_runner", boom):
            code, _, err = run_cli(
                "fetch", "--repo", "a/b", "--sha", SHA, "--profile",
                str(self.profile), "--out", str(self.out), "--allow-network",
            )  # fmt: skip
        self.assertEqual(code, 2)
        self.assertIn("ERROR: cannot fetch the preview", err)
        self.assertNotIn("abc123abc123abc123", err)
        for body in (b"junk", b"[]", b'{"artifacts": 1}', b"\xff"):
            with self.subTest(body=body):
                code, _, err = self.run_fetch(FakeGh(body))
                self.assertEqual(code, 2)
                self.assertIn("unexpected artifact listing", err)

    def test_profile_without_artifact_name_exits_two(self):
        bare = self.tmp / "bare.yml"
        bare.write_text("engines: [pulumi]\n", encoding="utf-8")
        code, _, err = self.run_fetch(FakeGh(listing()), bare)
        self.assertEqual(code, 2)
        self.assertIn("no hosting_scope.preview_artifact", err)

    def test_fetch_validates_its_arguments(self):
        gh = FakeGh(listing())
        cases = (
            ("o/r/../../x", SHA, "pulumi-preview"),
            ("nope", SHA, "pulumi-preview"),
            ("a/b", "xyz", "pulumi-preview"),
            ("a/b", SHA[:7], "pulumi-preview"),
            ("a/b", SHA, "a/b"),
            ("a/b", SHA, ".."),
        )
        for repo, sha, key in cases:
            with (
                self.subTest(repo=repo, sha=sha, key=key),
                self.assertRaises(ValueError),
            ):
                hosting_scope.fetch(repo, sha, key, self.out, gh)
        self.assertEqual(gh.calls, [])

    def test_fetch_on_a_non_posix_system_is_refused_before_any_request(self):
        gh = FakeGh(listing(artifact(7)), self.good)
        with unittest.mock.patch.object(hosting_scope.os, "name", "nt"):
            with self.assertRaisesRegex(ValueError, "POSIX"):
                hosting_scope.fetch("a/b", SHA, "pulumi-preview", self.out, gh)
        self.assertEqual(gh.calls, [])

    def test_a_home_that_cannot_be_expanded_is_an_input_error(self):
        with unittest.mock.patch.object(
            hosting_scope.Path, "expanduser", side_effect=RuntimeError("no home")
        ):
            with self.assertRaisesRegex(ValueError, "cannot expand"):
                hosting_scope.normalise_out("~/x")
            code, _, err = self.run_fetch(FakeGh(listing(artifact(7)), self.good))
        self.assertEqual(code, 2)
        self.assertIn("cannot expand", err)

    def test_a_non_empty_out_directory_is_refused_before_any_request(self):
        self.out.mkdir()
        (self.out / "stale.json").write_text("{}", encoding="utf-8")
        gh = FakeGh(listing(artifact(7)), self.good)
        code, _, err = self.run_fetch(gh)
        self.assertEqual(code, 2)
        self.assertIn("new or empty directory", err)
        self.assertEqual(gh.calls, [])
        self.assertEqual([p.name for p in self.out.iterdir()], ["stale.json"])

    def test_an_out_path_that_is_a_file_is_refused(self):
        self.out.write_text("x", encoding="utf-8")
        gh = FakeGh(listing(artifact(7)), self.good)
        code, _, _ = self.run_fetch(gh)
        self.assertEqual(code, 2)
        self.assertEqual(gh.calls, [])

    def test_a_symbolic_link_as_out_is_refused_before_any_request(self):
        outside = self.out.parent / "outside"
        outside.mkdir()
        self.out.symlink_to(outside, target_is_directory=True)
        gh = FakeGh(listing(artifact(7)), self.good)
        code, _, err = self.run_fetch(gh)
        self.assertEqual(code, 2)
        self.assertIn("symbolic link", err)
        self.assertEqual(gh.calls, [])
        self.assertEqual(list(outside.iterdir()), [])
        self.out.unlink()
        self.out.symlink_to(outside / "missing")
        self.assertEqual(self.run_fetch(gh)[0], 2)
        self.assertEqual(gh.calls, [])

    def test_an_existing_empty_out_directory_is_accepted(self):
        self.out.mkdir()
        gh = FakeGh(listing(artifact(7)), self.good)
        code, _, _ = self.run_fetch(gh)
        self.assertEqual(code, 0)

    def test_a_dotdot_part_in_out_is_refused_before_any_request(self):
        gh = FakeGh(listing(artifact(7)), self.good)
        self.out = self.tmp / "a" / ".." / "out"
        code, _, err = self.run_fetch(gh)
        self.assertEqual(code, 2)
        self.assertIn("'..' part", err)
        self.assertEqual(gh.calls, [])
        self.assertFalse((self.tmp / "out").exists())

    def test_a_linked_parent_of_out_is_refused_before_any_request(self):
        real = self.tmp / "real"
        real.mkdir()
        link = self.tmp / "link"
        link.symlink_to(real, target_is_directory=True)
        gh = FakeGh(listing(artifact(7)), self.good)
        self.out = link / "deep" / "out"
        code, _, err = self.run_fetch(gh)
        self.assertEqual(code, 2)
        self.assertIn("sit below a symbolic link", err)
        self.assertIn(str(real), err)
        self.assertEqual(gh.calls, [])
        self.assertEqual(list(real.iterdir()), [])

    def test_a_duplicate_member_is_refused_and_writes_nothing(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("one.json", b"{}")
            with self.assertWarns(UserWarning):
                archive.writestr("one.json", b"{}")
        with self.assertRaisesRegex(hosting_scope.UnsafeZipError, "duplicate zip"):
            hosting_scope.unpack(buffer.getvalue(), self.out)
        self.assertFalse(self.out.exists())

    def test_a_file_that_is_also_a_folder_in_the_zip_is_refused_up_front(self):
        for entries in (
            {"ok.json": b"{}", "plain": b"x", "plain/two.json": b"{}"},
            {"ok.json": b"{}", "plain/two.json": b"{}", "plain": b"x"},
        ):
            with self.subTest(order=list(entries)):
                with self.assertRaisesRegex(
                    hosting_scope.UnsafeZipError, "both a file and a folder"
                ):
                    hosting_scope.unpack(make_zip(entries), self.out)
                self.assertFalse(self.out.exists())

    def test_names_that_one_path_can_hold_are_refused_up_front(self):
        composed, decomposed = "caf\u00e9.json", "cafe\u0301.json"
        cases = {
            "case": {"A.json": b"{}", "a.json": b"{}"},
            "unicode": {composed: b"{}", decomposed: b"{}"},
            "folder case": {"Plain": b"x", "plain/x.json": b"{}"},
            "folder case reversed": {"plain/x.json": b"{}", "PLAIN": b"x"},
            "folder unicode": {"caf\u00e9": b"x", "cafe\u0301/x.json": b"{}"},
        }
        for label, entries in cases.items():
            with self.subTest(label):
                with self.assertRaises(hosting_scope.UnsafeZipError):
                    hosting_scope.unpack(make_zip(entries), self.out)
                self.assertFalse(self.out.exists())

    def test_import_without_nofollow_support_refuses_to_unpack_clearly(self):
        spec = importlib.util.spec_from_file_location("hosting_scope_bare", SCRIPT)
        self.assertIsNotNone(spec)
        module = importlib.util.module_from_spec(spec)
        saved = {n: getattr(os, n) for n in ("O_NOFOLLOW", "O_DIRECTORY")}
        try:
            for name in saved:
                delattr(os, name)
            spec.loader.exec_module(module)
            with self.assertRaisesRegex(ValueError, "O_NOFOLLOW and O_DIRECTORY"):
                module.unpack(make_zip({"a.json": b"{}"}), self.out)
        finally:
            for name, value in saved.items():
                setattr(os, name, value)
        self.assertFalse(self.out.exists())


class RunnerTests(NoNetworkCase):
    def completed(self, code: int, out: bytes = b"", err: bytes = b"") -> object:
        return subprocess.CompletedProcess(["gh"], code, out, err)

    def test_default_runner_returns_stdout(self):
        with unittest.mock.patch.object(
            subprocess, "run", return_value=self.completed(0, b"data")
        ) as run:
            self.assertEqual(hosting_scope.default_runner(["api", "x"]), b"data")
        self.assertEqual(run.call_args.args[0], ["gh", "api", "x"])

    def test_default_runner_raises_a_redacted_error(self):
        failed = self.completed(4, err=b"boom token=abc123abc123abc123")
        with (
            unittest.mock.patch.object(subprocess, "run", return_value=failed),
            self.assertRaises(GhError) as raised,
        ):
            hosting_scope.default_runner(["api", "x"])
        self.assertIn("gh exited 4", str(raised.exception))
        self.assertNotIn("abc123abc123abc123", str(raised.exception))

    def test_default_runner_wraps_launch_errors(self):
        for error in (OSError("no gh"), subprocess.TimeoutExpired("gh", 1)):
            with (
                self.subTest(error=type(error).__name__),
                unittest.mock.patch.object(subprocess, "run", side_effect=error),
                self.assertRaises(GhError),
            ):
                hosting_scope.default_runner(["api", "x"])


class EntryPointTests(NoNetworkCase):
    def test_script_runs_as_main(self):
        out = io.StringIO()
        argv = [str(SCRIPT), "check", str(FIXTURES / "allowed")]
        with (
            unittest.mock.patch.object(sys, "argv", argv),
            contextlib.redirect_stdout(out),
            self.assertRaises(SystemExit) as raised,
        ):
            runpy.run_path(str(SCRIPT), run_name="__main__")
        self.assertEqual((raised.exception.code, out.getvalue()), (0, "OK\n"))


if __name__ == "__main__":
    unittest.main()
