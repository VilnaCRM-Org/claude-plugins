"""The `redact` entry point and the branch edges of the relocated redaction modules."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import redaction  # noqa: E402
import redaction_scan  # noqa: E402
import redaction_shell  # noqa: E402

AWS_KEY = "AKIA" + "IOSFODNN7" + "EXAMPLE"
BEARER = ".".join(("eyJhbGciOiJIUzI1NiJ9", "eyJzdWIiOiJPUkNISUQifQ", "sigORCHID123"))
DASHES = "-" * 5
PEM = "\n".join(
    (
        DASHES + "BEGIN RSA PRIVATE KEY" + DASHES,
        "MIIORCHIDkeybody",
        DASHES + "END RSA PRIVATE KEY" + DASHES,
    )
)
SEEDS = {
    "aws": f"the key {AWS_KEY} was pasted",
    "bearer": f"Authorization: Bearer {BEARER}",
    "key_block": PEM,
    "url_password": "clone postgres://admin:hunter2ORCHID@db/app now",
    "kubeconfig": "users:\n- user:\n    client-key-data: LS0tORCHID\n",
    "sealed": "kind: SealedSecret\nspec:\n  encryptedData:\n    DB_PASS: AgBy3ORCHID\n",
    "raw_secret": "kind: Secret\ndata:\n  DB_PASS: b3JjaGlkORCHID\n",
    "kube_nested_token": (
        "users:\n- name: admin\n  user:\n    token: K10ORCHID::server:9f8e7d\n"
        "    password: hunter2\n"
    ),
    "env_password": "env:\n  DB_PASSWORD: " + "hunter2" + "ORCHID\n",
    "nested_api_key": "config:\n  api_key: sk_live_ORCHID\n",
    "aws_secret_prose": "secret "
    + "wJalrXUtnFEMI/"
    + "K7MDENG/bPxRfiCY"
    + "EXAMPLEKEY",
    "named": "api_token" + "=bearer-ORCHID-123 and pass" + "word=hunter2ORCHID",
}
SECRETS = ("ORCHID", AWS_KEY, "hunter2", "K7MDENG")


class RedactEntryPointTests(unittest.TestCase):
    def test_redact_leaves_plain_text_alone(self):
        for text in ("plain prose", "token=ORCHID tail", ""):
            self.assertEqual(
                redaction.redact(text),
                redaction.secret_shapes_mask(redaction.redact_text(text)),
            )
        self.assertEqual(redaction.redact("plain prose"), "plain prose")

    def test_redact_text_keeps_its_named_key_behaviour(self):
        self.assertEqual(
            redaction.redact_text("token=ORCHID tail"), "token=[REDACTED] tail"
        )
        url = "https://u:p@h/x"
        self.assertEqual(redaction.redact_text(url), url)

    def test_seeded_values_do_not_survive_and_context_is_kept(self):
        for name, seed in SEEDS.items():
            with self.subTest(name=name):
                result = redaction.redact(f"before {seed} after")
                for secret in SECRETS:
                    self.assertNotIn(secret, result)
                self.assertTrue(result.startswith("before "))
                self.assertTrue(result.endswith(" after") or name == "kubeconfig")
                self.assertEqual(redaction.redact(result), result)

    def test_url_password_is_masked_and_the_rest_of_the_url_is_kept(self):
        result = redaction.redact("clone https://u:p@h/x password=sw0rdfish now")
        self.assertNotIn("sw0rdfish", result)
        self.assertNotIn(":p@", result)
        self.assertIn("clone https://u:[REDACTED]@h/x", result)


class BranchEdgeTests(unittest.TestCase):
    def test_malformed_json_name_keeps_raw_marker_matching(self):
        self.assertFalse(redaction._secret_name('"abc', True))
        self.assertTrue(redaction._secret_name('"token', True))

    def test_undecodable_json_string_is_left_for_other_scanners(self):
        self.assertIsNone(redaction._redact_json_string('x="bad\\xesc" y', 2))
        text = 'note="bad\\xesc"'
        self.assertEqual(redaction.redact(text), text)

    def test_malformed_standalone_string_is_masked_only_when_it_names_a_secret(self):
        masked = redaction.redact('say "bad\\xesc token=ORCHID" now')
        self.assertNotIn("ORCHID", masked)
        plain = 'say "bad\\xesc" now'
        self.assertEqual(redaction.redact(plain), plain)

    def test_empty_shell_value_has_no_edit(self):
        self.assertIsNone(redaction._redact_shell_word("note=", 5))
        self.assertEqual(redaction.redact("note="), "note=")

    def test_shell_envelope_end_for_unquoted_and_nonsecret_quoted_values(self):
        self.assertEqual(redaction._shell_envelope_end("a=bc  zzz", 2, 4), 4)
        self.assertEqual(redaction._shell_envelope_end('a="b c=d" tail', 2, 10), 10)

    def test_unterminated_json_string_runs_to_end(self):
        self.assertEqual(redaction_scan.json_string_end('"abc', 0), 4)

    def test_two_shell_words_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "More than one"):
            redaction_shell.decode_shell_word("a b")


if __name__ == "__main__":
    unittest.main()
