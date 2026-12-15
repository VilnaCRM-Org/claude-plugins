"""Standalone code/prose quotes preserve evidence without hiding assignments."""

from __future__ import annotations

import shlex
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import redaction  # noqa: E402
import test_redaction as boundaries  # noqa: E402


class QuotedContextTests(unittest.TestCase):
    surfaces = boundaries.RedactionBoundaryTests.surfaces

    def test_no_wrapper_code_and_markdown_preserve_complete_safe_proposals(self):
        for proposal in (
            '["make", "terraspace-validate", "env=development"]',
            "self.assertIn(\"unrecognized arguments: '--profile'\", output)",
            "self.assertIn('unrecognized arguments: \"--profile\"', output)",
            "```python\n"
            "self.assertIn(\"unrecognized arguments: '--profile'\", output)\n```",
            'Run `["make", "terraspace-validate", "env=development"]`.',
            "Don't change the environment; use `env=development`.",
            'gh api "repos/owner/name/check-runs?per_page=100"',
            '`gh api "repos/owner/name/check-runs?per_page=100"`',
            "gh api 'repos/owner/name/check-runs?per_page=100'",
            "`gh api 'repos/owner/name/check-runs?per_page=100'`",
            '"env=development" followed by ordinary prose.',
        ):
            candidate = proposal + "\nResult READY\ntoken=ORCHID\nFinal SAFE"
            expected = candidate.replace("token=ORCHID", "token=[REDACTED]")
            with self.subTest(proposal=proposal):
                self.assertEqual(redaction.redact_text(candidate), expected)
                self.assertEqual(self.surfaces(candidate), self.surfaces(expected))
                self.assertEqual(redaction.redact_text(expected), expected)
                start = candidate.index("token=ORCHID")
                self.assertEqual(
                    redaction.redacted_source_spans(candidate),
                    ((start, start + len("token=ORCHID")),),
                )
                self.assertEqual(redaction.redact_text(proposal), proposal)
                self.assertEqual(redaction.redacted_source_spans(proposal), ())

    def test_malformed_quote_wrappers_cannot_hide_nested_json_assignments(self):
        for key in ("token", r"to\u006ben", r"db.pass\u0077ord"):
            payload = '{"' + key + '": "ORCHID COBALT", "public": "READY"}'
            for prefix, suffix in (
                ('run "', '" now'),
                ("run '", "' now"),
                ('run prefix"', '" now'),
                ('run "prefix', '" now'),
                ('["', '"]'),
                ('message="', '" now'),
            ):
                candidate = prefix + payload + suffix
                with self.subTest(candidate=candidate):
                    result = redaction.redact_text(candidate)
                    self.assertEqual(redaction.redact_text(result), result)
                    for output in self.surfaces(candidate):
                        self.assertNotIn("ORCHID", output)
                        self.assertNotIn("COBALT", output)
                        self.assertIn("[REDACTED]", output)
                    spans = redaction.redacted_source_spans(candidate)
                    for fragment in ("ORCHID", "COBALT"):
                        start = candidate.index(fragment)
                        self.assertTrue(
                            any(
                                a <= start and start + len(fragment) <= b
                                for a, b in spans
                            )
                        )

    def test_single_quoted_backslash_is_literal_before_real_closer(self):
        for name in ("api_key", "message=api_key"):
            candidate = "'" + name + "=ORCHID\\' status=READY"
            expected = "'" + name + "=[REDACTED]' status=READY"
            with self.subTest(candidate=candidate):
                result = redaction.redact_text(candidate)
                self.assertEqual(result, expected)
                self.assertEqual(
                    shlex.split(result), [name + "=[REDACTED]", "status=READY"]
                )
                self.assertEqual(redaction.redact_text(result), result)
                self.assertEqual(self.surfaces(candidate), self.surfaces(expected))
                self.assertEqual(
                    redaction.redacted_source_spans(candidate),
                    ((0, candidate.index(" status=READY")),),
                )
        control = "'ordinary\\' status=READY"
        self.assertEqual(redaction.redact_text(control), control)
        self.assertEqual(redaction.redacted_source_spans(control), ())

    def test_single_quoted_literal_backslash_retains_adjacent_secret_tails(self):
        for tail in ("COBALT", '"COBALT QUARTZ"', "COBALT QUARTZ"):
            candidate = "'api_key=ORCHID\\'" + tail
            with self.subTest(candidate=candidate):
                result = redaction.redact_text(candidate)
                self.assertTrue(shlex.split(result))
                self.assertEqual(redaction.redact_text(result), result)
                for output in self.surfaces(candidate):
                    for fragment in ("ORCHID", "COBALT", "QUARTZ"):
                        self.assertNotIn(fragment, output)

    def test_standalone_quotes_arrays_and_apostrophes_never_hide_secrets(self):
        cases = (
            '"token=ORCHID"',
            r"token=\"ORCHID COBALT\"",
            r"token=prefix\"ORCHID COBALT\"TAIL",
            r"token=\"ORCHID\"\'COBALT QUARTZ\'TAIL",
            r"token=\"ORCHID COBALT",
            r'token=\"ORCHID" COBALT\"',
            r'token=\"ORCHID" COBALT',
            r"token=\'ORCHID' COBALT\'",
            r"token=\'ORCHID' COBALT",
            r"token=\'ORCHID COBALT\'",
            "'token=ORCHID'",
            '["token=ORCHID"]',
            "Don't print token=ORCHID",
            '"Do not print token=ORCHID"',
            '["env=development", "token=ORCHID"]',
            r'"token=\"ORCHID COBALT\""',
            r'["message=token=\"ORCHID COBALT\""]',
            '"token=ORCHID"COBALT',
            '"token=" ORCHID COBALT',
            '"token=";ORCHID COBALT',
            '"token=ORCHID"/COBALT',
            '"token=ORCHID"-COBALT',
            '"token=ORCHID".COBALT',
            "'token=ORCHID'\"COBALT QUARTZ\"TAIL",
            '"token="ORCHID COBALT"',
        )
        for candidate in cases:
            with self.subTest(candidate=candidate):
                result = redaction.redact_text(candidate)
                self.assertEqual(redaction.redact_text(result), result)
                for output in self.surfaces(candidate):
                    self.assertIn("[REDACTED]", output)
                    for fragment in ("ORCHID", "COBALT", "QUARTZ", "TAIL"):
                        self.assertNotIn(fragment, output)
                spans = redaction.redacted_source_spans(candidate)
                for fragment in ("ORCHID", "COBALT", "QUARTZ", "TAIL"):
                    index = candidate.find(fragment)
                    if index >= 0:
                        self.assertTrue(
                            any(
                                a <= index and index + len(fragment) <= b
                                for a, b in spans
                            )
                        )


if __name__ == "__main__":
    unittest.main()
