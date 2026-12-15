"""The preview artifact is read offline; no preview or credential path remains."""

import contextlib
import io
import os
import socket
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import devops  # noqa: E402
import hosting_scope  # noqa: E402

PREVIEWS = PLUGIN / "tests" / "fixtures" / "pulumi-previews"
CREDENTIALS = {
    "AWS_ACCESS_KEY_ID": "AKIAEXAMPLEEXAMPLE",
    "AWS_SECRET_ACCESS_KEY": "secret",
    "AWS_SESSION_TOKEN": "token",
    "PULUMI_ACCESS_TOKEN": "pul-token",
    "CLOUDFLARE_API_TOKEN": "cf-token",
}


@contextlib.contextmanager
def offline_with_credentials_present():
    """Fail any network or process start while credentials sit in the environment."""

    def refuse(*_args, **_kwargs):
        raise AssertionError("the offline reading started a process or a socket")

    with (
        mock.patch.dict(os.environ, CREDENTIALS),
        mock.patch.object(socket, "socket", refuse),
        mock.patch.object(socket, "create_connection", refuse),
        mock.patch.object(subprocess, "Popen", refuse),
        mock.patch.object(subprocess, "run", refuse),
    ):
        yield


def read_artifact(*arguments: str) -> tuple[int, str]:
    output = io.StringIO()
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
        code = hosting_scope.main(["check", *arguments])
    return code, output.getvalue()


class OfflinePreviewArtifactTests(unittest.TestCase):
    def test_converged_and_allowed_artifacts_pass_without_network_or_process(self):
        for name in ("converged", "allowed"):
            with self.subTest(name=name), offline_with_credentials_present():
                code, _ = read_artifact(str(PREVIEWS / name))
            self.assertEqual(code, 0)

    def test_disallowed_and_drifted_artifacts_block_offline(self):
        with offline_with_credentials_present():
            code, text = read_artifact(str(PREVIEWS / "disallowed"))
            self.assertEqual(code, 1)
            self.assertTrue(text.strip())
            code, _ = read_artifact(str(PREVIEWS / "drifted"), "--expect-no-changes")
        self.assertEqual(code, 1)

    def test_a_malformed_artifact_is_a_finding_not_a_crash(self):
        with offline_with_credentials_present():
            code, text = read_artifact(str(PREVIEWS / "not-an-object.json"))
        self.assertEqual(code, 1)
        self.assertIn("malformed", text)

    def test_the_module_reads_no_credential_name(self):
        text = (PLUGIN / "scripts" / "hosting_scope.py").read_text(encoding="utf-8")
        for name in (*CREDENTIALS, "os.environ", "os.getenv", "getenv", "environ"):
            self.assertNotIn(name, text)


class NoPreviewPathRemainsTests(unittest.TestCase):
    def source(self) -> str:
        return (PLUGIN / "scripts" / "devops.py").read_text(encoding="utf-8")

    def test_no_grant_sts_or_authorization_code_remains(self):
        text = self.source()
        for word in (
            "preview-grant",
            "preview_grant",
            "authorize_preview",
            "verify_aws_account",
            "get-caller-identity",
            "AWS_ACCESS_KEY_ID",
            "AWS_SESSION_TOKEN",
            "PULUMI_ACCESS_TOKEN",
            "read_only_credentials",
            "preview_authorization",
            "GRANT_KEYS",
        ):
            self.assertNotIn(word, text)
        for name in ("authorize_preview", "preview_environment", "read_preview_grant"):
            self.assertFalse(hasattr(devops, name), name)

    def test_grep_finds_no_preview_grant_text_in_scripts_and_docs(self):
        for folder in ("scripts", "docs"):
            for path in sorted((PLUGIN / folder).rglob("*")):
                if path.is_file() and "__pycache__" not in path.parts:
                    text = path.read_text(encoding="utf-8", errors="replace")
                    self.assertNotIn("preview-grant", text, str(path))

    def test_the_plan_route_has_no_engine_and_no_credential_requirement(self):
        for engine in ("pulumi", "terraform", "terraspace"):
            with self.assertRaises(devops.Invalid):
                devops.allowed_argv([engine, "validate"], "validate", engine)
        command = {"argv": ["make", "pulumi-validate"], "requires_credentials": True}
        with self.assertRaises(devops.Invalid):
            devops.validate_command(command, "validate", "pulumi")
        command["requires_credentials"] = False
        devops.validate_command(command, "validate", "pulumi")
        with self.assertRaises(devops.Invalid):
            devops.validate_command(command, "preview", "pulumi")


if __name__ == "__main__":
    unittest.main()
