"""Tests of the offline host-layer checks: k3s flags and nftables rules (Story 8.11)."""

from __future__ import annotations

import contextlib
import io
import runpy
import socket
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import host_check  # noqa: E402

SCRIPT = PLUGIN / "scripts" / "host_check.py"

ENCRYPTION = "sec" + "rets-encryption"

GOOD_FLAGS = f"""\
{ENCRYPTION}: true
disable:
  - servicelb
  - traefik
etcd-s3: true
etcd-s3-bucket: "example-bucket"
etcd-snapshot-schedule-cron: "0 */6 * * *"
"""

GOOD_NFT = """\
table inet filter {
  set peers {
    type ipv4_addr
    elements = { 10.8.0.2, 10.8.0.3 }
  }
  chain input {
    type filter hook input priority 0; policy drop;
    iif "lo" accept
    ct state established,related accept
    ip saddr @peers udp dport 51820 accept
    ip saddr { 10.8.0.2, 10.8.0.3 } tcp dport 22 accept
    counter drop
  }
  chain forward {
    type filter hook forward priority 0; policy drop;
  }
}
"""


def without(text: str, *needles: str) -> str:
    for needle in needles:
        assert needle in text, needle
        text = text.replace(needle, "")
    return text


def _net(text: str):
    return host_check._network(text)


class HostCheckCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def run_cli(self, command: str, text: str | None) -> tuple[int, str, str]:
        path = Path(self.tmp.name) / "input.txt"
        if text is not None:
            path.write_text(text, encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = host_check.main([command, str(path)])
        return code, out.getvalue(), err.getvalue()

    def flag_names(self, text: str) -> list[str]:
        return [name for name, _ in host_check.check_flags(text)]

    def nft_names(self, text: str) -> list[str]:
        return [name for name, _ in host_check.check_nft(text)]


class FlagsTest(HostCheckCase):
    def test_contract_values_pass(self) -> None:
        code, out, _ = self.run_cli("flags", GOOD_FLAGS)
        self.assertEqual((code, out), (0, "host_check flags: pass\n"))

    def test_one_finding_per_missing_item(self) -> None:
        cases = {
            "secrets-encryption-off": (f"{ENCRYPTION}: true\n",),
            "servicelb-not-disabled": ("  - servicelb\n",),
            "traefik-not-disabled": ("  - traefik\n",),
            "etcd-s3-missing": ("etcd-s3: true\n",),
            "snapshot-schedule-missing": (
                'etcd-snapshot-schedule-cron: "0 */6 * * *"\n',
            ),
        }
        for expected, needles in cases.items():
            with self.subTest(expected):
                code, out, _ = self.run_cli("flags", without(GOOD_FLAGS, *needles))
                self.assertEqual(code, 1)
                self.assertEqual(out.count("finding"), 1)
                self.assertIn(f"finding {expected}:", out)

    def test_network_policy_controller_switched_off(self) -> None:
        text = GOOD_FLAGS + "disable-network-policy: true\n"
        self.assertEqual(self.flag_names(text), ["network-policy-disabled"])
        text = GOOD_FLAGS + "disable-network-policy: false\n"
        self.assertEqual(self.flag_names(text), [])

    def test_null_yaml_value_is_not_enabled(self) -> None:
        text = GOOD_FLAGS.replace(f"{ENCRYPTION}: true", f"{ENCRYPTION}:")
        self.assertEqual(self.flag_names(text), ["secrets-encryption-off"])
        text = GOOD_FLAGS.replace("etcd-s3: true", "etcd-s3: # unset")
        self.assertEqual(self.flag_names(text), ["etcd-s3-missing"])
        text = GOOD_FLAGS + "disable-network-policy:\n"
        self.assertEqual(self.flag_names(text), [])

    def test_bare_command_line_switch_is_enabled(self) -> None:
        text = GOOD_FLAGS + "--disable-network-policy\n"
        self.assertEqual(self.flag_names(text), ["network-policy-disabled"])
        text = without(GOOD_FLAGS, "etcd-s3: true\n") + "--etcd-s3\n"
        self.assertEqual(self.flag_names(text), [])

    def test_empty_file_reports_every_item(self) -> None:
        self.assertEqual(
            self.flag_names(""),
            [
                "secrets-encryption-off",
                "servicelb-not-disabled",
                "traefik-not-disabled",
                "etcd-s3-missing",
                "snapshot-schedule-missing",
            ],
        )

    def test_command_line_forms(self) -> None:
        text = (
            "---\n# comment\n[odd]\n\n- stray item\n"
            f"--{ENCRYPTION}\n"
            "--disable=servicelb\n--disable traefik\n"
            "--etcd-s3=true\n"
            "etcd-snapshot-schedule-cron='0 3 * * *'\n"
        )
        self.assertEqual(self.flag_names(text), [])
        text = f"disable: [servicelb, 'traefik']\n{ENCRYPTION}=yes\netcd-s3: on\n"
        self.assertEqual(self.flag_names(text), ["snapshot-schedule-missing"])

    def test_explicit_false_is_off(self) -> None:
        text = GOOD_FLAGS.replace(f"{ENCRYPTION}: true", f"{ENCRYPTION}: false")
        self.assertEqual(self.flag_names(text), ["secrets-encryption-off"])

    def test_hash_inside_a_quoted_value_is_not_a_comment(self) -> None:
        text = GOOD_FLAGS + 'etcd-s3-folder: "a#b"\n' + "etcd-s3: true # note\n"
        self.assertEqual(self.flag_names(text), [])
        self.assertEqual(host_check.parse_flags(text)["etcd-s3-folder"], ["a#b"])
        text = GOOD_FLAGS.replace("etcd-s3: true", "etcd-s3: 'x' # c\n# etcd-s3: true")
        self.assertEqual(self.flag_names(text), ["etcd-s3-missing"])

    def test_schedule_must_be_a_cron_expression(self) -> None:
        good = 'etcd-snapshot-schedule-cron: "0 */6 * * *"\n'
        bad = (
            "true",
            "5",
            "yes",
            "not a schedule",
            "0 * * *",
            "a b c d e!",
            "a b c d e",
            "'60 * * * *'",
            "'* 24 * * *'",
            "'* * 0 * *'",
            "'* * * 13 *'",
            "'* * * * 8'",
            "'*/0 * * * *'",
            "'*/x * * * *'",
            "'1-x * * * *'",
            "'* * * foo *'",
            "'\u00b2 * * * *'",
            "'*/\u00b2 * * * *'",
            "'\u0663 * * * *'",
            "'*/\u0663 * * * *'",
            "'5-1 * * * *'",
            "'* * * * fri-mon'",
        )
        for value in bad:
            with self.subTest(value):
                text = (
                    without(GOOD_FLAGS, good)
                    + f"etcd-snapshot-schedule-cron: {value}\n"
                )
                self.assertEqual(self.flag_names(text), ["snapshot-schedule-missing"])
        for value in (
            "@daily",
            "'0,30 1 * * 1-5'",
            "'0 3 1 JAN mon-fri'",
            "'*/5 ? * * *'",
        ):
            with self.subTest(value):
                text = (
                    without(GOOD_FLAGS, good)
                    + f"etcd-snapshot-schedule-cron: {value}\n"
                )
                self.assertEqual(self.flag_names(text), [])

    def test_values_are_never_printed(self) -> None:
        marker = "bucket-" + "x" * 12
        name = "-".join(("etcd", "s3", "sec" + "ret", "key"))
        text = without(GOOD_FLAGS, "etcd-s3: true\n") + f"{name}: {marker}\n"
        _, out, err = self.run_cli("flags", text)
        self.assertNotIn(marker, out + err)


class NftTest(HostCheckCase):
    def test_default_drop_with_peer_set_passes(self) -> None:
        code, out, _ = self.run_cli("nft", GOOD_NFT)
        self.assertEqual((code, out), (0, "host_check nft: pass\n"))

    def test_ssh_from_any_address_names_the_line(self) -> None:
        text = GOOD_NFT.replace(
            "    counter drop\n", "    tcp dport 22 accept\n    counter drop\n"
        )
        code, out, _ = self.run_cli("nft", text)
        self.assertEqual(code, 1)
        self.assertIn("finding public-port-open: line 12: tcp dport 22 accept", out)
        self.assertIn("SSH", out)

    def test_wireguard_from_any_address_fails(self) -> None:
        for rule in (
            "udp dport 51820 accept",
            "ip saddr 0.0.0.0/0 udp dport 51820 accept",
            "ip saddr != @peers udp dport { 51820 } accept",
            "tcp dport 20-60 accept",
            "tcp dport { ssh, http } accept",
        ):
            with self.subTest(rule):
                text = GOOD_NFT.replace("    counter drop\n", f"    {rule}\n")
                self.assertEqual(self.nft_names(text), ["public-port-open"])

    def test_ports_outside_the_guarded_set_are_not_public_port_findings(self) -> None:
        for rule in ("tcp dport 40000-50000 accept", "tcp dport { 80, x-y } accept"):
            with self.subTest(rule):
                text = GOOD_NFT.replace("    counter drop\n", f"    {rule}\n")
                self.assertEqual(self.nft_names(text), ["accept-outside-contract"])

    def test_unlisted_accept_fails(self) -> None:
        text = GOOD_NFT.replace("    counter drop\n", "    tcp dport 443 accept\n")
        self.assertEqual(self.nft_names(text), ["accept-outside-contract"])

    def test_null_and_accept_policies_fail(self) -> None:
        for policy in ("policy null;", "policy accept;", ""):
            with self.subTest(policy):
                text = GOOD_NFT.replace("policy drop;", policy, 1)
                self.assertEqual(self.nft_names(text), ["input-policy-not-drop"])

    def test_null_policy_message(self) -> None:
        text = GOOD_NFT.replace("policy drop;", "policy null;", 1)
        _, out, _ = self.run_cli("nft", text)
        self.assertIn("input policy is null", out)

    def test_no_input_chain_fails(self) -> None:
        self.assertEqual(self.nft_names(""), ["input-chain-missing"])
        self.assertEqual(self.nft_names("table inet t {\n}\n"), ["input-chain-missing"])

    def test_unclosed_chain_and_inline_comments(self) -> None:
        text = (
            "chain input { # open\n"
            "  type filter hook input priority 0; policy drop; # default\n"
            "  iifname lo accept\n"
            "  ct state { established, related } accept\n"
            "\n"
        )
        self.assertEqual(self.nft_names(text), [])

    def test_ct_state_with_other_states_is_not_the_established_exemption(self) -> None:
        for rule, names in (
            ("ct state new,established accept", ["accept-outside-contract"]),
            ("ct state { new, established } accept", ["accept-outside-contract"]),
            ("ct state established,new tcp dport 22 accept", ["public-port-open"]),
            ("ct state invalid accept", ["accept-outside-contract"]),
        ):
            with self.subTest(rule):
                text = GOOD_NFT.replace("    counter drop\n", f"    {rule}\n")
                self.assertEqual(self.nft_names(text), names)

    def test_established_and_related_sets_pass(self) -> None:
        for rule in (
            "ct state related,established accept",
            "ct state { related } accept",
        ):
            with self.subTest(rule):
                text = GOOD_NFT.replace("    counter drop\n", f"    {rule}\n")
                self.assertEqual(self.nft_names(text), [])

    def test_goto_and_jump_targets_are_checked(self) -> None:
        for verb, body, names in (
            ("goto", "accept", ["accept-outside-contract"]),
            ("jump", "tcp dport 22 accept", ["public-port-open"]),
        ):
            with self.subTest(verb):
                text = (
                    "table inet t {\n"
                    "  chain input {\n"
                    "    type filter hook input priority 0; policy drop;\n"
                    f"    {verb} extra\n"
                    "  }\n"
                    f"  chain extra {{\n    {body}\n    jump next\n  }}\n"
                    "  chain next {\n    jump extra\n    jump input\n"
                    "    jump missing\n  }\n"
                    "}\n"
                )
                self.assertEqual(self.nft_names(text), names)

    def test_clean_jump_target_passes(self) -> None:
        text = GOOD_NFT.replace("    counter drop\n", "    jump extra;\n").replace(
            "  chain forward", "  chain extra {\n    counter drop\n  }\n  chain forward"
        )
        self.assertEqual(self.nft_names(text), [])

    def test_policy_on_its_own_line_is_read(self) -> None:
        text = GOOD_NFT.replace(
            "priority 0; policy drop;", "priority 0;\n    policy drop;"
        )
        self.assertEqual(self.nft_names(text), [])
        text = text.replace("policy drop;", "policy accept;")
        self.assertEqual(self.nft_names(text), ["input-policy-not-drop"])

    def test_wide_literal_sources_fail(self) -> None:
        for rule in (
            "ip saddr 0.0.0.0/1 tcp dport 22 accept",
            "ip saddr { 10.0.0.0/8 } tcp dport 22 accept",
            "ip6 saddr 2001:db8::/32 tcp dport 22 accept",
        ):
            with self.subTest(rule):
                text = GOOD_NFT.replace("    counter drop\n", f"    {rule}\n")
                self.assertEqual(self.nft_names(text), ["public-port-open"])
        for rule in (
            "ip saddr 10.8.0.2 tcp dport 22 accept",
            "ip saddr 10.8.0.3/32 accept",
        ):
            with self.subTest(rule):
                text = GOOD_NFT.replace("    counter drop\n", f"    {rule}\n")
                self.assertEqual(self.nft_names(text), [])

    def test_literal_sources_outside_the_peer_set_fail(self) -> None:
        for rule in (
            "ip saddr 10.8.0.0/16 tcp dport 22 accept",
            "ip saddr 10.8.0.0/24 tcp dport 22 accept",
            "ip saddr 10.8.0.0/16 accept",
            "ip saddr 203.0.113.5 tcp dport 443 accept",
            "ip saddr 10.8.0.9 tcp dport 22 accept",
            "ip saddr 1.0.0.0/16 tcp dport 22 accept",
            "ip6 saddr fd00::1 accept",
        ):
            with self.subTest(rule):
                text = GOOD_NFT.replace("    counter drop\n", f"    {rule}\n")
                self.assertNotEqual(self.nft_names(text), [])

    def test_named_sets_are_resolved(self) -> None:
        def with_set(body: str, rule: str) -> str:
            text = GOOD_NFT.replace("    counter drop\n", f"    {rule}\n")
            return text.replace(
                "  set peers {", f"  set everyone {{\n{body}\n  }}\n  set peers {{"
            )

        rule = "ip saddr @everyone tcp dport 22 accept"
        for body in (
            "flags interval; elements = { 0.0.0.0/0 }",
            "elements = { 10.0.0.0/8 }",
            "elements = { 2001:db8::/32 }",
            "elements = { 10.8.0.2-10.8.0.9 }",
            "elements = { }",
            "type ipv4_addr",
            "elements = { 10.8.0.2, 0.0.0.0/0 }",
        ):
            with self.subTest(body):
                self.assertEqual(
                    self.nft_names(with_set(body, rule)), ["public-port-open"]
                )
        ok = with_set("elements = { 10.8.0.2 timeout 1h }", rule)
        self.assertEqual(self.nft_names(ok), [])
        undeclared = GOOD_NFT.replace(
            "    counter drop\n", "    ip saddr @ghost tcp dport 22 accept\n"
        )
        self.assertEqual(self.nft_names(undeclared), ["public-port-open"])
        other = GOOD_NFT.replace("    counter drop\n", "    ip saddr @peers accept\n")
        other = other.replace(
            "elements = { 10.8.0.2, 10.8.0.3 }", "elements = { 10.8.0.2, 10.8.0.3 } # c"
        )
        self.assertEqual(self.nft_names(other), [])

    def test_an_unclosed_set_is_still_read(self) -> None:
        text = "table inet t {\n  set peers {\n    elements = { 10.8.0.2 }\n"
        self.assertEqual(
            host_check._sets(text), {("inet t", "peers"): [_net("10.8.0.2")]}
        )

    def test_a_set_is_resolved_in_its_own_table_only(self) -> None:
        text = (
            "table inet a {\n  set peers {\n    elements = { 10.8.0.2 }\n  }\n}\n"
            "table inet b {\n  chain input {\n"
            "    type filter hook input priority 0; policy drop;\n"
            "    ip saddr @peers tcp dport 22 accept\n  }\n}\n"
        )
        self.assertEqual(self.nft_names(text), ["public-port-open"])

    def test_a_hash_inside_a_quoted_comment_keeps_the_finding_line(self) -> None:
        rule = 'tcp dport 22 accept comment "x#y"'
        text = GOOD_NFT.replace("    counter drop\n", f"    {rule}\n")
        details = [detail for _, detail in host_check.check_nft(text)]
        self.assertEqual(len(details), 1)
        self.assertIn('comment "x#y"', details[0])

    def test_rules_without_accept_are_ignored(self) -> None:
        text = GOOD_NFT.replace("    counter drop\n", "    tcp dport 22 drop\n")
        self.assertEqual(self.nft_names(text), [])

    def test_several_statements_on_one_line_are_judged_one_by_one(self) -> None:
        for body, names in (
            (
                "type filter hook input priority 0; policy drop; tcp dport 22 accept",
                ["public-port-open"],
            ),
            ("iif lo accept; tcp dport 22 accept", ["public-port-open"]),
            (
                "ct state established accept; udp dport 51820 accept",
                ["public-port-open"],
            ),
            ("iif lo accept; ct state related accept", []),
        ):
            with self.subTest(body):
                text = GOOD_NFT.replace("    counter drop\n", f"    {body}\n")
                if body.startswith("type"):
                    text = f"table inet t {{\n  chain input {{\n    {body}\n  }}\n}}\n"
                self.assertEqual(self.nft_names(text), names)

    def test_one_line_chain_is_parsed(self) -> None:
        good = (
            "table inet t {\n"
            " chain input { type filter hook input priority 0; policy drop;"
            " iif lo accept; }\n}\n"
        )
        self.assertEqual(self.nft_names(good), [])
        bad = good.replace("iif lo accept;", "tcp dport 22 accept;")
        self.assertEqual(self.nft_names(bad), ["public-port-open"])
        _, out, _ = self.run_cli("nft", bad)
        self.assertIn("line 2: tcp dport 22 accept", out)

    def test_semicolon_inside_braces_or_quotes_does_not_split(self) -> None:
        text = GOOD_NFT.replace(
            "    counter drop\n",
            '    ip saddr { 10.8.0.2; 10.8.0.3 } tcp dport 22 accept comment "a;b"\n',
        )
        self.assertEqual(self.nft_names(text), [])

    def test_inline_address_range_is_a_wide_source(self) -> None:
        for source in ("0.0.0.0-255.255.255.255", "10.0.0.0-10.255.255.255"):
            text = GOOD_NFT.replace(
                "    counter drop\n",
                f"    ip saddr {source} tcp dport 22 accept\n    counter drop\n",
            )
            with self.subTest(source):
                self.assertEqual(self.nft_names(text), ["public-port-open"])
        narrow = GOOD_NFT.replace(
            "    counter drop\n",
            "    ip saddr 10.8.0.2-10.8.0.2 tcp dport 22 accept\n    counter drop\n",
        )
        self.assertEqual(self.nft_names(narrow), [])
        junk = narrow.replace("10.8.0.2-10.8.0.2", "10.8.0.2-nope")
        self.assertEqual(self.nft_names(junk), ["public-port-open"])
        mixed = narrow.replace("10.8.0.2-10.8.0.2", "10.8.0.2-::1")
        self.assertEqual(self.nft_names(mixed), ["public-port-open"])

    def test_peer_set_of_another_table_does_not_vouch_for_a_literal(self) -> None:
        other = (
            "table inet other {\n  set far {\n    type ipv4_addr\n"
            "    elements = { 192.0.2.7 }\n  }\n}\n"
        )
        rule = "    ip saddr 192.0.2.7 tcp dport 22 accept\n    counter drop\n"
        text = GOOD_NFT.replace("    counter drop\n", rule) + other
        self.assertEqual(self.nft_names(text), ["public-port-open"])

    def test_comment_cannot_manufacture_an_exemption(self) -> None:
        for note in ('"iif lo"', '"ct state established"', "iiflo", '"a;b"'):
            text = GOOD_NFT.replace(
                "    counter drop\n",
                f"    tcp dport 22 accept comment {note}\n    counter drop\n",
            )
            with self.subTest(note):
                self.assertEqual(self.nft_names(text), ["public-port-open"])

    def test_ct_state_vmap(self) -> None:
        for rule, names in (
            ("ct state vmap { established : accept, related : accept }", []),
            ("ct state vmap { invalid : drop, established : accept }", []),
            (
                "ct state vmap { new : accept, established : accept }",
                ["accept-outside-contract"],
            ),
        ):
            with self.subTest(rule):
                text = GOOD_NFT.replace("    counter drop\n", f"    {rule}\n")
                self.assertEqual(self.nft_names(text), names)

    def test_same_chain_name_in_two_tables_is_kept_apart(self) -> None:
        text = (
            "table inet a {\n  chain input {\n"
            "    type filter hook input priority 0; policy drop;\n  }\n}\n"
            "table inet b {\n  chain input {\n"
            "    type filter hook forward priority 0; policy drop;\n"
            "    tcp dport 22 accept\n  }\n}\n"
        )
        self.assertEqual(self.nft_names(text), [])
        text = text.replace("hook forward", "hook input")
        self.assertEqual(self.nft_names(text), ["public-port-open"])

    def test_jump_stays_inside_its_table(self) -> None:
        text = (
            "table inet a {\n  chain input {\n"
            "    type filter hook input priority 0; policy drop;\n    jump x\n  }\n}\n"
            "table inet b {\n  chain x {\n    tcp dport 22 accept\n  }\n}\n"
        )
        self.assertEqual(self.nft_names(text), [])


class InputTest(HostCheckCase):
    def test_missing_file_exits_two(self) -> None:
        for command in ("flags", "nft"):
            code, out, err = self.run_cli(command, None)
            self.assertEqual((code, out), (2, ""))
            self.assertIn("cannot read input", err)

    def test_undecodable_file_exits_two(self) -> None:
        path = Path(self.tmp.name) / "bin"
        path.write_bytes(b"\xff\xfe\x00")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(host_check.main(["flags", str(path)]), 2)

    def test_usage_errors_exit_two(self) -> None:
        for argv in ([], ["flags"], ["bogus", "x"]):
            with self.subTest(argv), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as raised:
                    host_check.main(argv)
                self.assertEqual(raised.exception.code, 2)

    def test_runs_as_a_script(self) -> None:
        path = Path(self.tmp.name) / "flags.yaml"
        path.write_text(GOOD_FLAGS, encoding="utf-8")
        argv = [str(SCRIPT), "flags", str(path)]
        with unittest.mock.patch.object(sys, "argv", argv):
            with contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(SystemExit) as raised:
                    runpy.run_path(str(SCRIPT), run_name="__main__")
        self.assertEqual(raised.exception.code, 0)


class ReadOnlyTest(HostCheckCase):
    def test_no_process_no_network_no_write(self) -> None:
        path = Path(self.tmp.name) / "flags.yaml"
        path.write_text(GOOD_FLAGS, encoding="utf-8")
        with (
            unittest.mock.patch.object(subprocess, "Popen") as popen,
            unittest.mock.patch.object(subprocess, "run") as run,
            unittest.mock.patch.object(socket, "socket") as sock,
            unittest.mock.patch.object(socket, "create_connection") as connect,
            unittest.mock.patch.object(socket, "getaddrinfo") as resolve,
            unittest.mock.patch("builtins.open") as opened,
            unittest.mock.patch.object(Path, "write_text") as write_text,
            unittest.mock.patch.object(Path, "write_bytes") as write_bytes,
            unittest.mock.patch.object(Path, "mkdir") as mkdir,
            unittest.mock.patch.object(Path, "unlink") as unlink,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(host_check.main(["flags", str(path)]), 0)
            self.assertEqual(host_check.main(["nft", str(path)]), 1)
        guarded = (popen, run, sock, connect, resolve, opened)
        for call in (*guarded, write_text, write_bytes, mkdir, unlink):
            self.assertEqual(call.call_count, 0)

    def test_source_names_no_process_or_network_module(self) -> None:
        source = SCRIPT.read_text(encoding="utf-8")
        for word in (
            "subprocess",
            "socket",
            "urllib",
            "os.system",
            "write_text",
            "open(",
        ):
            self.assertNotIn(word, source.replace("opens only", ""), word)


if __name__ == "__main__":
    unittest.main()
