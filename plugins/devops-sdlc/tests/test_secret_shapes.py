"""Branch coverage and behaviour of the unnamed secret shape masker (NFR-4)."""

from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import secret_shapes  # noqa: E402

M = secret_shapes.MARKER


class ShapeTests(unittest.TestCase):
    def test_cloud_and_source_host_tokens(self):
        for token in (
            "AKIA" + "IOSFODNN7EXAMPLE",
            "ASIA" + "IOSFODNN7EXAMPLE",
            "ghp_" + "a1" * 20,
        ):
            self.assertEqual(secret_shapes.mask(f"x {token} y"), f"x {M} y")
        jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.sig_ORCHID"
        self.assertEqual(secret_shapes.mask(f"t={jwt};"), f"t={M};")

    def test_authorization_values_keep_their_scheme(self):
        self.assertEqual(
            secret_shapes.mask('"Authorization": "Bearer abc.def-123"'),
            f'"Authorization": "Bearer {M}"',
        )
        self.assertEqual(
            secret_shapes.mask("authorization=Basic dXNlcjpwYXNz"),
            f"authorization=Basic {M}",
        )
        self.assertEqual(
            secret_shapes.mask("Authorization: required here"),
            "Authorization: required here",
        )

    def test_bare_bearer_masks_tokens_but_not_words(self):
        self.assertEqual(
            secret_shapes.mask("use Bearer abcd1234efgh5678"), f"use Bearer {M}"
        )
        self.assertEqual(
            secret_shapes.mask("a Bearer extraordinarily big"),
            "a Bearer extraordinarily big",
        )
        self.assertEqual(
            secret_shapes.mask("Basic configuration"), "Basic configuration"
        )

    def test_private_key_block_complete_and_unterminated(self):
        dashes = "-" * 5
        begin = f"{dashes}BEGIN PRIVATE KEY{dashes}"
        end = f"{dashes}END PRIVATE KEY{dashes}"
        full = f"a\n{begin}\nAAAA\n{end}\nb"
        self.assertEqual(secret_shapes.mask(full), "a\n[REDACTED PRIVATE KEY]\nb")
        cut = f"a\n{dashes}BEGIN OPENSSH PRIVATE KEY{dashes}\nAAAA\nBBBB"
        self.assertEqual(secret_shapes.mask(cut), "a\n[REDACTED PRIVATE KEY]")

    def test_url_userinfo_password_only(self):
        self.assertEqual(
            secret_shapes.mask("postgres://admin:hunter2@db/app"),
            f"postgres://admin:{M}@db/app",
        )
        self.assertEqual(
            secret_shapes.mask("https://example.com/a:b@c"), "https://example.com/a:b@c"
        )
        self.assertEqual(
            secret_shapes.mask("https://example.com:8080/x"),
            "https://example.com:8080/x",
        )

    def test_url_password_with_reserved_characters(self):
        for url in (
            "postgres://u:pa/ss@h:5432/db",
            "https://user:p@ss@host/",
            "redis://:a:b@h",
        ):
            out = secret_shapes.mask(f"x {url} y")
            self.assertIn(f"{M}@", out)
            self.assertNotIn("ss@", out.replace(f"{M}@", ""))
        self.assertEqual(
            secret_shapes.mask('"postgres://u:p@h","a@b"'),
            f'"postgres://u:{M}@h","a@b"',
        )
        for kept in ("http://h:80/path?e=a@b", "http://h:8080#x@y"):
            self.assertEqual(secret_shapes.mask(kept), kept)
        self.assertEqual(secret_shapes.mask("u://x:12345@h"), f"u://x:{M}@h")

    def test_short_bearer_tokens_are_masked(self):
        self.assertEqual(secret_shapes.mask("Bearer abc123"), f"Bearer {M}")
        self.assertEqual(secret_shapes.mask("Bearer tokens"), "Bearer tokens")

    def test_kubeconfig_credentials_in_each_quote_style(self):
        self.assertEqual(
            secret_shapes.mask("client-key-data: LS0t"), f"client-key-data: {M}"
        )
        self.assertEqual(
            secret_shapes.mask("client-certificate-data: 'LS0t'"),
            f"client-certificate-data: '{M}'",
        )
        self.assertEqual(
            secret_shapes.mask('{"client-key-data": "LS0t", "a": 1}'),
            f'{{"client-key-data": "{M}", "a": 1}}',
        )


class FineGrainedTokenTests(unittest.TestCase):
    def test_fine_grained_github_tokens_are_masked(self):
        token = "github" + "_pat_" + "A1_" * 10
        self.assertEqual(secret_shapes.mask(f"x {token} y"), f"x {M} y")
        url = f"https://{token}@github.com/o/r.git"
        self.assertEqual(secret_shapes.mask(url), f"https://{M}@github.com/o/r.git")
        user = f"https://ci:{token}@github.com/o/r.git"
        self.assertNotIn(token, secret_shapes.mask(user))
        short = "github" + "_pat_" + "A" * 5
        self.assertEqual(secret_shapes.mask(short), short)


class LinearTimeTests(unittest.TestCase):
    def test_hostile_inputs_stay_linear(self):
        n = 20000
        hostile = (
            "data: {" + "a" * n + ":" + " " * n + "}",
            "secret" + " " * n,
            "data: {a: " + " " * n + "}",
            "data: {" + "a" * n + "}",
            "data: {" + "a:" * n + "}",
            "secret " * n,
            "secret=" + " " * n,
        )
        for text in hostile:
            with self.subTest(text=text[:16], size=len(text)):
                start = time.perf_counter()
                secret_shapes.mask(text)
                self.assertLess(time.perf_counter() - start, 2)

    def test_flow_entries_keep_their_masking(self):
        self.assertEqual(
            secret_shapes.mask("data: {a: b, c:d , e :  f g}"),
            f"data: {{a: {M}, c:{M} , e :  {M}}}",
        )


class SecretDataTests(unittest.TestCase):
    def test_entries_after_secret_named_keys_stay_masked(self):
        import redaction

        raw = "data:\n  password: cGFzcw==\n  token: dG9rZW4=\n  username: YWRtaW4=\n"
        sealed = "spec:\n  encryptedData:\n    password: AgA1\n    cert: AgA2\n"
        for text, kept in ((raw, "YWRtaW4="), (sealed, "AgA2")):
            out = redaction.redact(text)
            self.assertNotIn(kept, out)
            self.assertEqual(redaction.redact(out), out)

    def test_flow_form_data_is_masked(self):
        out = secret_shapes.mask("data: {password: aHVudGVy, user: YWRt}\nx: 1\n")
        self.assertEqual(out, f"data: {{password: {M}, user: {M}}}\nx: 1\n")

    def test_bearer_is_case_insensitive_and_aws_pair_is_masked(self):
        self.assertEqual(
            secret_shapes.mask("h: bearer abc.def.ghi123456"), f"h: bearer {M}"
        )
        pair = (
            "AKIA"
            + "ABCDEFGHIJKLMNOP / wJalrXUtnFEMI/"
            + "K7MDENG/bPxRfiCY"
            + "EXAMPLEKEY"
        )
        self.assertEqual(secret_shapes.mask(pair), f"{M} / {M}")

    def test_block_data_and_string_data(self):
        text = (
            'kind: Secret\ndata:\n  A: YQ==\n  "B": Yg==\nstringData:\n  C: plain\n'
            "other:\n  D: kept\n"
        )
        expected = (
            f'kind: Secret\ndata:\n  A: {M}\n  "B": {M}\nstringData:\n  C: {M}\n'
            "other:\n  D: kept\n"
        )
        self.assertEqual(secret_shapes.mask(text), expected)

    def test_list_item_header_and_siblings(self):
        text = "- data:\n    A: x\n  name: kept\n"
        self.assertEqual(
            secret_shapes.mask(text), f"- data:\n    A: {M}\n  name: kept\n"
        )

    def test_block_scalar_values_are_masked_to_their_end(self):
        text = "data:\n  crt: |\n    AAAA\n\n    BBBB\n  key: x\nafter: 1\n"
        expected = f"data:\n  crt: {M}\n    {M}\n\n    {M}\n  key: {M}\nafter: 1\n"
        self.assertEqual(secret_shapes.mask(text), expected)

    def test_comments_inside_a_block_keep_it_open(self):
        text = "data:\n  # note\n  A: x\n"
        self.assertEqual(secret_shapes.mask(text), f"data:\n  # note\n  A: {M}\n")

    def test_block_closes_on_other_text_and_unindented_lines(self):
        text = "data:\n  not an entry\n  A: x\ndata:\nB: y\n"
        self.assertEqual(secret_shapes.mask(text), text)

    def test_header_with_trailing_comment_and_crlf(self):
        text = "data: # secret\r\n  A: x\r\n"
        self.assertEqual(secret_shapes.mask(text), f"data: # secret\r\n  A: {M}\r\n")

    def test_inline_and_json_forms(self):
        self.assertEqual(
            secret_shapes.mask("Secret data: DB_PASS: c3Vw, next"),
            f"Secret data: DB_PASS: {M}, next",
        )
        self.assertEqual(
            secret_shapes.mask('{"stringData": {"a": "b", "c": "d"}, "e": "f"}'),
            f'{{"stringData": {{"a": "{M}", "c": "{M}"}}, "e": "f"}}',
        )

    def test_mask_is_idempotent_and_linear(self):
        text = "data:\n  A: x\nBearer abc123abc123 https://u:p@h/\n"
        once = secret_shapes.mask(text)
        self.assertEqual(secret_shapes.mask(once), once)
        start = time.monotonic()
        for big in (
            "a" * 200000,
            "://" * 50000,
            ("-" * 5 + "BEGIN PRIVATE KEY" + "-" * 5) * 2000,
        ):
            secret_shapes.mask(big)
        self.assertLess(time.monotonic() - start, 10)


if __name__ == "__main__":
    unittest.main()


class NamedValueTests(unittest.TestCase):
    def test_secret_named_keys_are_masked_at_any_depth(self):
        text = (
            "users:\n- name: admin\n  user:\n    token: K10abc::server:9f\n"
            "env:\n  DB_PASSWORD: hunter2\n  - 'api-key': x  # note\n"
            "a:\n  password: hunter2\n"
        )
        out = secret_shapes.mask(text)
        for secret in ("K10abc", "hunter2", "x  #"):
            self.assertNotIn(secret, out)
        self.assertIn(f"    token: {M}\n", out)
        self.assertIn(f"  password: {M}\n", out)
        self.assertEqual(secret_shapes.mask(out), out)

    def test_names_that_only_contain_a_keyword_are_kept(self):
        text = "a:\n  secretName: db\n  tokenizer: x\n  secretKeyRef:\n    b: 1\n"
        self.assertEqual(secret_shapes.mask(text), text)

    def test_scalars_below_a_valueless_secret_key_are_masked(self):
        text = (
            "auth:\n  password:\n    value: hidden\n    # note\n    inner:\n"
            "      - one\n      key: |\n        multi\n"
            "    plain\nnext: kept\n  \nsecret:\n  value: x\nafter: kept\n"
        )
        expected = (
            f"auth:\n  password:\n    value: {M}\n    # note\n    inner:\n"
            f"      - {M}\n      key: {M}\n        {M}\n"
            f"    plain\nnext: kept\n  \nsecret:\n  value: {M}\nafter: kept\n"
        )
        self.assertEqual(secret_shapes.mask(text), expected)
        self.assertEqual(secret_shapes.mask(expected), expected)

    def test_nested_secret_values_do_not_survive_the_entry_point(self):
        import redaction

        for text, leaked in (
            ("auth:\n  password:\n    value: hidden\n", "hidden"),
            ("secret:\n  value: x9z\n", "x9z"),
        ):
            out = redaction.redact(text)
            self.assertNotIn(leaked, out)
            self.assertEqual(redaction.redact(out), out)

    def test_block_scalar_under_a_secret_key_is_masked(self):
        text = "a:\n  secret: |\n    line1\n\n    line2\n  other: 1\n"
        self.assertEqual(
            secret_shapes.mask(text),
            f"a:\n  secret: {M}\n    {M}\n\n    {M}\n  other: 1\n",
        )

    def test_blank_line_keeps_the_block_scalar_open(self):
        text = "secret: |\n\n    line\n"
        self.assertEqual(secret_shapes.mask(text), f"secret: {M}\n\n    {M}\n")

    def test_bare_aws_secret_access_key(self):
        key = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"
        self.assertEqual(secret_shapes.mask(f"secret {key}"), f"secret {M}")
        self.assertEqual(
            secret_shapes.mask(f"aws_secret_access_key = {key}"),
            f"aws_secret_access_key = {M}",
        )
        self.assertEqual(secret_shapes.mask("secret short"), "secret short")

    def test_flow_data_masks_entries_when_redacted_by_the_entry_point(self):
        import redaction

        for text, leaked in (
            ("data: {username: YWRtaW4=, password: aHVudGVyMg==}", "YWRtaW4"),
            ("stringData: {USER: admin, DB_PASSWORD: hunter2}", "admin"),
            ("encryptedData: {user: AgBx, token: AgBy}", "AgBx"),
        ):
            result = redaction.redact(text)
            self.assertNotIn(leaked, result, text)
            self.assertNotIn("hunter2", result)
            self.assertEqual(redaction.redact(result), result)

    def test_secret_word_anywhere_in_the_key(self):
        self.assertEqual(
            secret_shapes.mask("my_secret_key: abc def ghi\n"),
            f"my_secret_key: {M}\n",
        )
        self.assertEqual(
            secret_shapes.mask("access_token_value: abc def\n"),
            f"access_token_value: {M}\n",
        )

    def test_env_literal_on_a_crlf_manifest(self):
        text = (
            "env:\r\n  - name: DB_PASSWORD\r\n    # note\r\n\r\n    value: hunter2\r\n"
            "  - name: MODE\r\n    value: fast\r\n"
        )
        self.assertEqual(
            secret_shapes.mask(text),
            f"env:\r\n  - name: DB_PASSWORD\r\n    # note\r\n\r\n    value: {M}\r\n"
            "  - name: MODE\r\n    value: fast\r\n",
        )

    def test_env_literal_with_a_secret_name(self):
        text = (
            "env:\n  - name: DB_PASSWORD\n    # note\n\n    value: hunter2\n"
            "  - name: MODE\n    value: fast\n"
        )
        self.assertEqual(
            secret_shapes.mask(text),
            f"env:\n  - name: DB_PASSWORD\n    # note\n\n    value: {M}\n"
            "  - name: MODE\n    value: fast\n",
        )
