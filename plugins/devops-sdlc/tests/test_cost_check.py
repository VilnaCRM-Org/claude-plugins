"""Tests for the cost cap and capacity check (Story 8.12, FR-46, NFR-30)."""

from __future__ import annotations

import ast
import builtins
import copy
import io
import json
import runpy
import socket
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[1]
SCRIPT = PLUGIN / "scripts" / "cost_check.py"
sys.path.insert(0, str(PLUGIN / "scripts"))

import cost_check as cc  # noqa: E402
import miniyaml  # noqa: E402

PROFILE = {
    "cost": {
        "cap_usd_incl_vat": 125,
        "vat_percent": 20,
        "scenario": "worst",
        "price_table": {
            "server_price_eur": 15.5,
            "second_region_fee_eur": 5,
            "usd_per_eur": 1.3,
        },
    }
}


def node(name: str, **over: float) -> dict:
    figures = {
        "name": name,
        "memory_gb": 24,
        "cpu": 8,
        "memory_requests_gb": 8,
        "cpu_requests": 3,
        "disk_gb": 100,
        "disk_used_gb": 50,
    }
    figures.update(over)
    return figures


def nodes(**over: float) -> dict:
    return {"nodes": [node("a", **over), node("b"), node("c")]}


class Workspace(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def write(self, name: str, data: object) -> str:
        path = self.dir / name
        path.write_text(
            data if isinstance(data, str) else miniyaml.dumps(data), encoding="utf-8"
        )
        return str(path)

    def run_cli(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cc.main(argv)
        return code, out.getvalue(), err.getvalue()

    def money(self, profile: dict, sizes: dict | None = None) -> tuple[int, dict, str]:
        argv = ["money", "--profile", self.write("profile.yml", profile)]
        if sizes is not None:
            argv += ["--sizes", self.write("sizes.yml", sizes)]
        code, out, err = self.run_cli(argv)
        return code, json.loads(out) if out else {}, err

    def capacity(self, sizes: dict) -> tuple[int, dict, str]:
        argv = ["capacity", "--profile", self.write("profile.yml", PROFILE)]
        argv += ["--sizes", self.write("sizes.yml", sizes)]
        code, out, err = self.run_cli(argv)
        return code, json.loads(out) if out else {}, err


def profile_with(**table: object) -> dict:
    profile = copy.deepcopy(PROFILE)
    profile["cost"]["price_table"].update(table)
    return profile


def one_node_profile(price: float) -> tuple[dict, dict]:
    """A one-server plan at rate 1 and VAT 25 percent, priced exactly."""
    profile = profile_with(server_price_eur=price, usd_per_eur=1)
    profile["cost"]["vat_percent"] = 25
    return profile, {"main_nodes": 1, "rehearsal_nodes": 0}


class MoneyTests(Workspace):
    def test_current_plan_passes_at_the_worst_case(self) -> None:
        code, result, _ = self.money(PROFILE)
        self.assertEqual(code, 0)
        self.assertEqual(result["total_usd_incl_vat"], "104.52")
        self.assertEqual(result["cap_usd_incl_vat"], "125")
        self.assertEqual(result["scenario"], "worst")
        self.assertEqual(result["findings"], [])

    def test_sizes_come_from_the_sizes_file_never_the_profile(self) -> None:
        code, result, _ = self.money(PROFILE, {"main_nodes": 1, "rehearsal_nodes": 0})
        self.assertEqual((code, result["total_usd_incl_vat"]), (0, "24.18"))
        profile = copy.deepcopy(PROFILE)
        profile["sizes"] = {"main_nodes": 1, "rehearsal_nodes": 0}
        _, result, _ = self.money(profile)
        self.assertEqual(result["total_usd_incl_vat"], "104.52")

    def test_exactly_the_cap_passes_and_one_cent_over_fails(self) -> None:
        profile, sizes = one_node_profile(100)
        code, result, _ = self.money(profile, sizes)
        self.assertEqual((code, result["total_usd_incl_vat"]), (0, "125.00"))
        profile, sizes = one_node_profile(100.008)
        code, result, _ = self.money(profile, sizes)
        self.assertEqual((code, result["total_usd_incl_vat"]), (1, "125.01"))
        self.assertIn("125.01 USD", result["findings"][0])
        self.assertIn("cap of 125 USD", result["findings"][0])

    def test_rounding_is_half_up_to_the_cent(self) -> None:
        profile, sizes = one_node_profile(100.004)
        code, result, _ = self.money(profile, sizes)
        self.assertEqual((code, result["total_usd_incl_vat"]), (1, "125.01"))
        profile, sizes = one_node_profile(99.99)
        code, result, _ = self.money(profile, sizes)
        self.assertEqual((code, result["total_usd_incl_vat"]), (0, "124.99"))

    def test_highest_value_of_a_list_is_used(self) -> None:
        profile = profile_with(server_price_eur=[10, 15.5, 12], usd_per_eur=[1.1, 1.3])
        code, result, _ = self.money(profile)
        self.assertEqual((code, result["total_usd_incl_vat"]), (0, "104.52"))

    def test_displayed_price_scenario_is_refused_naming_the_key(self) -> None:
        profile = copy.deepcopy(PROFILE)
        profile["cost"]["scenario"] = "displayed"
        code, result, _ = self.money(profile)
        self.assertEqual(code, 1)
        self.assertIn("cost.scenario", result["findings"][0])
        self.assertEqual(result["scenario"], "displayed")
        self.assertIn("worst", result["findings"][0])

    def test_fourth_node_fails_naming_the_limit_beside_the_cost(self) -> None:
        code, result, _ = self.money(PROFILE, {"main_nodes": 4, "rehearsal_nodes": 1})
        self.assertEqual(code, 1)
        text = "\n".join(result["findings"])
        self.assertIn("three", text)
        self.assertIn("FR-46", text)
        self.assertEqual(result["total_usd_incl_vat"], "128.70")
        self.assertIn("128.70", text)

    def test_extras_are_added(self) -> None:
        sizes = {"main_nodes": 3, "rehearsal_nodes": 1, "extras_eur": [5, 5]}
        code, result, _ = self.money(PROFILE, sizes)
        self.assertEqual((code, result["total_usd_incl_vat"]), (0, "120.12"))
        code, result, _ = self.money(PROFILE, {"extras_eur": [20]})
        self.assertEqual(code, 1)

    def test_loosened_cap_and_vat_are_findings(self) -> None:
        profile = copy.deepcopy(PROFILE)
        profile["cost"]["cap_usd_incl_vat"] = 200
        profile["cost"]["vat_percent"] = 10
        code, result, _ = self.money(profile)
        self.assertEqual(code, 1)
        keys = [f.split(":")[0] for f in result["findings"]]
        self.assertEqual(keys, ["cost.cap_usd_incl_vat", "cost.vat_percent"])

    def test_zero_second_region_fee_is_a_valid_price(self) -> None:
        code, _, _ = self.money(profile_with(second_region_fee_eur=0))
        self.assertEqual(code, 0)
        code, _, err = self.money(profile_with(second_region_fee_eur=-1))
        self.assertEqual(code, 2)
        self.assertIn("second_region_fee_eur", err)
        code, _, _ = self.money(profile_with(server_price_eur=0))
        self.assertEqual(code, 2)

    def test_non_finite_values_are_input_errors(self) -> None:
        for value in (float("inf"), float("-inf"), float("nan")):
            with self.assertRaises(cc.InputError) as ctx:
                cc._number(value, "cost.cap_usd_incl_vat")
            self.assertIn("finite", str(ctx.exception))
            with self.assertRaises(cc.InputError):
                cc._number(value, "sizes.extras_eur", positive=False)

    def test_missing_or_bad_values_exit_two(self) -> None:
        for field in ("server_price_eur", "second_region_fee_eur", "usd_per_eur"):
            profile = profile_with()
            del profile["cost"]["price_table"][field]
            code, _, err = self.money(profile)
            self.assertEqual(code, 2, field)
            self.assertIn(field, err)
        cases = [
            {},
            {"cost": {}},
            {"cost": {"scenario": "worst"}},
            {"cost": {"scenario": "worst", "price_table": {}}},
        ]
        for case in cases:
            self.assertEqual(self.money(case)[0], 2, case)
        for key in ("cap_usd_incl_vat", "vat_percent"):
            profile = copy.deepcopy(PROFILE)
            del profile["cost"][key]
            self.assertEqual(self.money(profile)[0], 2, key)
        profile = copy.deepcopy(PROFILE)
        del profile["cost"]["scenario"]
        code, _, err = self.money(profile)
        self.assertEqual(code, 2)
        self.assertIn("cost.scenario", err)

    def test_invalid_numbers_exit_two(self) -> None:
        for bad in (True, "15", 0, -1, [], [0], ["x"]):
            code, _, err = self.money(profile_with(server_price_eur=bad))
            self.assertEqual(code, 2, bad)
            self.assertIn("server_price_eur", err)
        code, _, err = self.money(PROFILE, {"extras_eur": [-1]})
        self.assertEqual(code, 2)
        self.assertIn("extras_eur", err)
        self.assertEqual(self.money(PROFILE, {"extras_eur": "x"})[0], 2)
        self.assertEqual(self.money(PROFILE, {"extras_eur": [True]})[0], 2)

    def test_invalid_counts_exit_two(self) -> None:
        for bad in (True, -1, 1.5, "3"):
            self.assertEqual(self.money(PROFILE, {"main_nodes": bad})[0], 2, bad)
            self.assertEqual(self.money(PROFILE, {"rehearsal_nodes": bad})[0], 2, bad)

    def test_sizes_that_are_not_a_mapping_exit_two(self) -> None:
        self.assertEqual(self.money(PROFILE, [1])[0], 2)  # type: ignore[arg-type]


class CapacityTests(Workspace):
    def test_baseline_passes(self) -> None:
        code, result, _ = self.capacity(nodes())
        self.assertEqual(code, 0)
        self.assertEqual(result["nodes"], 3)
        self.assertEqual(result["percent"]["memory"], "50.00")
        self.assertEqual(result["percent"]["cpu"], "56.25")
        self.assertEqual(result["percent"]["disk:a"], "50.00")

    def test_memory_at_sixty_percent_passes_and_over_fails(self) -> None:
        # remaining capacity with one node down is 48 GB; 60 percent is 28.8 GB
        code, _, _ = self.capacity(nodes(memory_requests_gb=28.8 - 16))
        self.assertEqual(code, 0)
        code, result, _ = self.capacity(nodes(memory_requests_gb=28.9 - 16))
        self.assertEqual(code, 1)
        self.assertIn("memory requests: 60.21 percent", result["findings"][0])
        self.assertIn("limit is 60 percent", result["findings"][0])

    def test_cpu_at_seventy_percent_passes_and_over_fails(self) -> None:
        # remaining capacity is 16 cores; 70 percent is 11.2
        code, _, _ = self.capacity(nodes(cpu_requests=11.2 - 6))
        self.assertEqual(code, 0)
        code, result, _ = self.capacity(nodes(cpu_requests=11.3 - 6))
        self.assertEqual(code, 1)
        self.assertIn("cpu requests: 70.63 percent", result["findings"][0])
        self.assertIn("limit is 70 percent", result["findings"][0])

    def test_disk_at_seventy_percent_passes_and_one_unit_over_fails(self) -> None:
        self.assertEqual(self.capacity(nodes(disk_used_gb=70))[0], 0)
        code, result, _ = self.capacity(nodes(disk_used_gb=71))
        self.assertEqual(code, 1)
        self.assertIn("disk a: 71.00 percent", result["findings"][0])
        self.assertIn("limit is 70 percent", result["findings"][0])

    def test_largest_node_is_the_one_down(self) -> None:
        sizes = nodes(memory_gb=48, memory_requests_gb=10)
        code, result, _ = self.capacity(sizes)
        self.assertEqual(code, 0)
        # 26 GB of requests over the 48 GB left when the 48 GB node goes down
        self.assertEqual(result["percent"]["memory"], "54.17")

    def test_fourth_node_names_the_limit(self) -> None:
        sizes = nodes()
        sizes["nodes"].append(node("d"))
        code, result, _ = self.capacity(sizes)
        self.assertEqual(code, 1)
        self.assertIn("three", result["findings"][0])

    def test_unnamed_nodes_get_an_index_name(self) -> None:
        sizes = nodes()
        del sizes["nodes"][0]["name"]
        _, result, _ = self.capacity(sizes)
        self.assertIn("disk:node-0", result["percent"])

    def test_missing_figure_exits_two(self) -> None:
        for field in cc.NODE_FIELDS:
            sizes = nodes()
            del sizes["nodes"][1][field]
            code, _, err = self.capacity(sizes)
            self.assertEqual(code, 2, field)
            self.assertIn(field, err)

    def test_zero_requests_are_allowed_but_zero_capacity_is_not(self) -> None:
        self.assertEqual(self.capacity(nodes(cpu_requests=0, disk_used_gb=0))[0], 0)
        self.assertEqual(self.capacity(nodes(memory_gb=0))[0], 2)

    def test_too_few_nodes_or_bad_shapes_exit_two(self) -> None:
        for sizes in ({}, {"nodes": "x"}, {"nodes": [node("a")]}, {"nodes": [1, 2]}):
            self.assertEqual(self.capacity(sizes)[0], 2, sizes)


class DisplayedPercentTests(unittest.TestCase):
    def test_displayed_percent_never_hides_a_failure(self) -> None:
        shown = cc._percent(cc.Decimal("70.004"), cc.Decimal(100))
        self.assertEqual(shown, cc.Decimal("70.01"))
        self.assertTrue(cc._over(cc.Decimal("70.004"), cc.Decimal(100), cc.Decimal(70)))
        self.assertEqual(
            cc._percent(cc.Decimal(70), cc.Decimal(100)), cc.Decimal("70.00")
        )


class CommandLineTests(Workspace):
    def test_capacity_without_a_sizes_file_exits_two(self) -> None:
        profile = copy.deepcopy(PROFILE)
        profile["sizes"] = nodes()
        code, out, _ = self.run_cli(
            ["capacity", "--profile", self.write("p.yml", profile)]
        )
        self.assertEqual((code, out), (2, ""))

    def test_capacity_requires_the_sizes_option_as_a_usage_error(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err):
            code = cc.main(["capacity", "--profile", "p.yml"])
        self.assertEqual(code, 2)
        self.assertIn("--sizes", err.getvalue())

    def test_usage_errors_exit_two(self) -> None:
        for argv in ([], ["money"], ["bogus", "--profile", "x"], ["money", "--nope"]):
            self.assertEqual(self.run_cli(argv)[0], 2, argv)

    def test_help_exits_zero(self) -> None:
        self.assertEqual(self.run_cli(["--help"])[0], 0)

    def test_missing_unreadable_and_malformed_files_exit_two(self) -> None:
        missing = str(self.dir / "absent.yml")
        code, _, err = self.run_cli(["money", "--profile", missing])
        self.assertEqual(code, 2)
        self.assertIn("cannot read", err)
        binary = self.dir / "binary.yml"
        binary.write_bytes(b"\xff\xfe")
        self.assertEqual(self.run_cli(["money", "--profile", str(binary)])[0], 2)
        bad = self.write("bad.yml", "a: &x 1\n")
        self.assertEqual(self.run_cli(["money", "--profile", bad])[0], 2)
        empty = self.write("empty.yml", "")
        self.assertEqual(self.run_cli(["money", "--profile", empty])[0], 2)
        profile = self.write("p.yml", PROFILE)
        code, _, _ = self.run_cli(["money", "--profile", profile, "--sizes", missing])
        self.assertEqual(code, 2)

    def test_runs_as_a_script(self) -> None:
        profile = self.write("p.yml", PROFILE)
        out = io.StringIO()
        with mock.patch.object(
            sys, "argv", [str(SCRIPT), "money", "--profile", profile]
        ):
            with redirect_stdout(out), self.assertRaises(SystemExit) as raised:
                runpy.run_path(str(SCRIPT), run_name="__main__")
        self.assertEqual(raised.exception.code, 0)
        self.assertIn("104.52", out.getvalue())


class ReadOnlyTests(Workspace):
    def test_only_the_argument_files_are_opened_and_nothing_is_started(self) -> None:
        profile = self.write("profile.yml", PROFILE)
        sizes = self.write("sizes.yml", nodes())
        real_open = Path.open
        opened: list[str] = []

        def spy(path: Path, *args: object, **kwargs: object):
            opened.append(str(path))
            return real_open(path, *args, **kwargs)

        patches = [
            mock.patch.object(Path, "open", spy),
            mock.patch.object(subprocess, "run"),
            mock.patch.object(subprocess, "Popen"),
            mock.patch.object(socket, "socket"),
            mock.patch.object(socket, "create_connection"),
        ]
        with (
            patches[0],
            patches[1] as run,
            patches[2] as popen,
            patches[3] as sock,
            patches[4] as conn,
        ):
            self.run_cli(["money", "--profile", profile])
            self.run_cli(["capacity", "--profile", profile, "--sizes", sizes])
        self.assertEqual({Path(p).name for p in opened}, {"profile.yml", "sizes.yml"})
        for call in (run, popen, sock, conn):
            self.assertEqual(call.call_count, 0)

    def test_source_has_no_writes_processes_or_network(self) -> None:
        tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
        imported = {
            alias.name.split(".")[0]
            for n in ast.walk(tree)
            if isinstance(n, ast.Import)
            for alias in n.names
        } | {
            n.module.split(".")[0]
            for n in ast.walk(tree)
            if isinstance(n, ast.ImportFrom) and n.module
        }
        self.assertFalse(
            imported & {"subprocess", "socket", "urllib", "http", "os", "shutil"}
        )
        calls = {
            n.func.attr
            for n in ast.walk(tree)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
        }
        self.assertFalse(
            calls & {"write_text", "write_bytes", "mkdir", "unlink", "open"}
        )
        names = {
            n.func.id
            for n in ast.walk(tree)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
        }
        self.assertNotIn("open", names)
        self.assertTrue(hasattr(builtins, "open"))


if __name__ == "__main__":
    unittest.main()
