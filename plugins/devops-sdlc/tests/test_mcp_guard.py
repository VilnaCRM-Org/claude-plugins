"""Tests of the MCP guard: contract, instances, decisions, hook, log, config, verify.

Story 8.30 (FR-79 to FR-83, NFR-32, NFR-35, NFR-38, ADR-59, ADR-60).
"""

from __future__ import annotations

import contextlib
import copy
import hashlib
import io
import json
import os
import runpy
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from datetime import datetime, timezone
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import mcp_guard  # noqa: E402
import miniyaml  # noqa: E402
import validate_profile  # noqa: E402

SCRIPT = PLUGIN / "scripts" / "mcp_guard.py"
FIXTURES = PLUGIN / "tests" / "fixtures" / "profiles" / "mcp"
CONTRACT = FIXTURES / "contract.yml"
PROFILE = FIXTURES / "valid.yml"
NO_MCP_PROFILE = PLUGIN / "tests" / "fixtures" / "profiles" / "valid.yml"
ISOLATED = "target/do-sdlc/kubeconfig-local.yaml"
# A value that must never appear in any output, log line or configuration.
SAMPLE_VALUE = "value-" + "sample" * 4
TARGETS_OF = {
    "argocd": ("local", "rehearsal", "main"),
    "kubernetes": ("local", "rehearsal", "main"),
    "cloudflare": ("cloudflare-account",),
}
READ_OF = {"argocd": "list_applications", "kubernetes": "get_resources"}
SHARED = ("rehearsal", "main", "cloudflare-account")


def fixture_servers() -> list[dict]:
    return miniyaml.loads(CONTRACT.read_text(encoding="utf-8"))["servers"]


def fixture_contract() -> dict[str, dict]:
    return {entry["id"]: entry for entry in fixture_servers()}


def server(servers: list[dict], server_id: str) -> dict:
    return next(entry for entry in servers if entry["id"] == server_id)


def write_yaml(directory: str, name: str, document: object) -> str:
    path = Path(directory) / name
    path.write_text(miniyaml.dumps(document), encoding="utf-8")
    return str(path)


def write_json(directory: str, name: str, document: object) -> str:
    path = Path(directory) / name
    path.write_text(json.dumps(document), encoding="utf-8")
    return str(path)


def run(*argv: str, stdin: str = "") -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with (
        contextlib.redirect_stdout(out),
        contextlib.redirect_stderr(err),
        unittest.mock.patch("sys.stdin", io.StringIO(stdin)),
    ):
        code = mcp_guard.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def tool_name(instance: str, tool: str) -> str:
    return f"mcp__{instance}__{tool}"


def payload(instance: str, tool: str, args: object | None = None, **extra) -> str:
    body = {"tool_name": tool_name(instance, tool), "tool_input": args or {}}
    body.update(extra)
    return json.dumps(body)


def tools_of(entry: dict, cls: str) -> list[str]:
    return sorted(n for n, spec in entry["tools"].items() if spec["class"] == cls)


class TempCase(unittest.TestCase):
    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.tmp = holder.name

    def contract_file(self, servers: list[dict]) -> str:
        return write_yaml(self.tmp, "contract.yml", {"servers": servers})

    def all_profile(self) -> str:
        """A profile that declares every instance of every server."""
        servers = [
            {"id": server_id, "context": list(targets), "credential_env": []}
            for server_id, targets in TARGETS_OF.items()
        ]
        return write_yaml(self.tmp, "all.yml", {"mcp": {"servers": servers}})

    def profile_file(self, servers: list[dict], **extra: object) -> str:
        return write_yaml(
            self.tmp, "profile.yml", {"mcp": {"servers": servers}, **extra}
        )


class ValidateTests(TempCase):
    def findings(self, servers: list[dict]) -> list[tuple[str, str]]:
        return mcp_guard.validate_contract(servers)

    def test_fixture_contract_is_valid(self) -> None:
        self.assertEqual(self.findings(fixture_servers()), [])
        code, out, _ = run("validate", "--contract", str(CONTRACT))
        self.assertEqual((code, out), (0, "VALID\n"))

    def refused(self, mutate, needle: str) -> str:
        servers = copy.deepcopy(fixture_servers())
        mutate(servers)
        code, out, _ = run("validate", "--contract", self.contract_file(servers))
        self.assertEqual(code, 1, out)
        self.assertIn(needle, out)
        return out

    def test_tag_only_image_names_the_server(self) -> None:
        def mutate(servers):
            server(servers, "kubernetes")["image"] = "registry.example.test/k:latest"

        out = self.refused(mutate, "VIOLATION: kubernetes.image")
        self.assertIn("a tag alone is refused", out)

    def test_short_commit_names_the_server(self) -> None:
        def mutate(servers):
            server(servers, "argocd")["commit"] = "0123abc"

        self.refused(mutate, "VIOLATION: argocd.commit: must be a 40 hex")

    def test_write_tool_marked_read_names_the_tool(self) -> None:
        def mutate(servers):
            tools = server(servers, "kubernetes")["tools"]
            tools["apply_manifest"] = {"class": "read", "targets": ["local"]}

        self.refused(
            mutate,
            "VIOLATION: kubernetes.tools.apply_manifest: a write tool is marked read",
        )

    def test_write_tool_naming_another_target_is_refused(self) -> None:
        def mutate(servers):
            tools = server(servers, "argocd")["tools"]
            tools["sync_application"]["targets"] = ["local", "main"]

        self.refused(
            mutate, "argocd.tools.sync_application: a write tool may name local"
        )

    def test_cloudflare_has_no_write_tool(self) -> None:
        def mutate(servers):
            tools = server(servers, "cloudflare")["tools"]
            tools["edit_dns"] = {"class": "write", "targets": ["local"]}

        self.refused(mutate, "cloudflare.tools.edit_dns: cloudflare has no local")

    def test_unknown_server_id_is_refused(self) -> None:
        def mutate(servers):
            server(servers, "cloudflare")["id"] = "grafana"

        self.refused(mutate, "VIOLATION: grafana.id: unknown server id")

    def test_unknown_id_is_labelled_by_position(self) -> None:
        def mutate(servers):
            servers.append({"id": ["x"], "state": "deferred"})

        self.refused(mutate, "servers[3].id: unknown server id")

    def test_credential_path_other_than_proxy_is_refused(self) -> None:
        for value in ("launcher", "/home/u/token.json"):
            with self.subTest(value=value):

                def mutate(servers, value=value):
                    server(servers, "argocd")["credential_path"] = value

                self.refused(mutate, "VIOLATION: argocd.credential_path: must be proxy")

    def test_deferred_entry_needs_a_reason_and_no_digest(self) -> None:
        deferred = {"id": "cloudflare", "state": "deferred"}
        servers = [deferred]
        self.assertEqual(
            self.findings(servers),
            [("cloudflare.degrade_notes", "a deferred entry needs a reason")],
        )
        deferred["degrade_notes"] = "no container image; remote server form"
        self.assertEqual(self.findings(servers), [])
        deferred["credential_path"] = "launcher"
        self.assertEqual(
            [key for key, _ in self.findings(servers)], ["cloudflare.credential_path"]
        )

    def test_remaining_entry_rules(self) -> None:
        cases = {
            "source": ("", "argocd.source"),
            "licence": ("GPL-3.0", "argocd.licence"),
            "reviewed_on": ("12/12/2026", "argocd.reviewed_on"),
            "state": ("paused", "argocd.state"),
            "readonly_flag": ("read-only", "argocd.readonly_flag"),
            "deny_args": ("x", "argocd.deny_args"),
            "tools": ({}, "argocd.tools"),
        }
        for key, (value, where) in cases.items():
            with self.subTest(key=key):

                def mutate(servers, key=key, value=value):
                    server(servers, "argocd")[key] = value

                self.refused(mutate, where)

    def test_missing_keys_and_tools_are_reported(self) -> None:
        servers = [{"id": "argocd", "state": "active"}]
        keys = [key for key, _ in self.findings(servers)]
        self.assertIn("argocd.commit", keys)
        self.assertIn("argocd.tools", keys)
        self.assertNotIn("argocd.readonly_flag", keys)

    def test_tool_rules(self) -> None:
        cases = [
            ({"class": "admin", "targets": ["local"]}, "class must be read or write"),
            ("x", "class must be read or write"),
            ({"class": "read", "targets": []}, "targets must be a non-empty list"),
            ({"class": "read", "targets": [3]}, "targets must be a non-empty list"),
            ({"class": "write", "targets": ["main"]}, "may name local only"),
            (
                {"class": "read", "targets": ["cloudflare-account"]},
                "has no instance for",
            ),
        ]
        for spec, reason in cases:
            with self.subTest(reason=reason, spec=spec):
                servers = [fixture_servers()[0]]
                servers[0] = copy.deepcopy(servers[0])
                servers[0]["tools"]["get_thing"] = spec
                self.assertTrue(
                    any(
                        where == "argocd.tools.get_thing" and reason in why
                        for where, why in self.findings(servers)
                    ),
                    self.findings(servers),
                )

    def test_tool_name_must_be_plain(self) -> None:
        servers = copy.deepcopy(fixture_servers())
        server(servers, "argocd")["tools"]["bad name"] = {
            "class": "read",
            "targets": ["local"],
        }
        self.assertIn(
            ("argocd.tools.bad name", "the tool name is not a plain name"),
            self.findings(servers),
        )

    def test_deny_arg_rules(self) -> None:
        bad = [
            {"arg": "kind"},
            {"arg": "kind", "deny": []},
            {"arg": "kind", "deny": ["a"], "allow_only": ["b"]},
            {"arg": "kind", "deny": ["a"], "extra": 1},
            {"arg": "kind", "deny": [""]},
            {"arg": "", "deny": ["a"]},
            "text",
        ]
        for rule in bad:
            with self.subTest(rule=rule):
                servers = copy.deepcopy(fixture_servers())
                server(servers, "argocd")["deny_args"] = [rule]
                self.assertEqual(
                    [key for key, _ in self.findings(servers)], ["argocd.deny_args[0]"]
                )
        servers = copy.deepcopy(fixture_servers())
        server(servers, "argocd")["deny_args"] = None
        self.assertEqual(self.findings(servers), [])

    def test_duplicate_id_is_refused(self) -> None:
        servers = copy.deepcopy(fixture_servers()) + [
            copy.deepcopy(fixture_servers()[0])
        ]
        self.assertIn(
            ("servers[3].id", "must not repeat a server id"), self.findings(servers)
        )

    def test_unreadable_contract_files_exit_two(self) -> None:
        for text in ("a: [", "- list\n", "servers: x\n", "servers: [1]\n"):
            with self.subTest(text=text):
                path = Path(self.tmp, "bad.yml")
                path.write_text(text, encoding="utf-8")
                code, _, err = run("validate", "--contract", str(path))
                self.assertEqual(code, 2)
                self.assertIn("ERROR:", err)
        code, _, err = run("validate", "--contract", str(Path(self.tmp, "missing.yml")))
        self.assertEqual(code, 2)

    def test_unknown_keys_of_an_entry_are_findings(self) -> None:
        servers = copy.deepcopy(fixture_servers())
        server(servers, "kubernetes")["deny_arg"] = [{"arg": "x", "deny": ["y"]}]
        self.assertEqual(
            [key for key, _ in self.findings(servers)], ["kubernetes.deny_arg"]
        )

    def test_load_contract_refuses_an_invalid_contract(self) -> None:
        servers = copy.deepcopy(fixture_servers())
        server(servers, "argocd")["commit"] = "x"
        with self.assertRaises(mcp_guard.GuardError):
            mcp_guard.load_contract(self.contract_file(servers))


class DecisionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.contract = fixture_contract()

    def decide(self, instance: str, tool: str, args=None, **kw) -> mcp_guard.Decision:
        return mcp_guard.decide(self.contract, instance, tool, args or {}, **kw)

    def test_whole_table_read_tools_are_allowed_on_each_instance(self) -> None:
        count = 0
        for server_id, entry in self.contract.items():
            for target in TARGETS_OF[server_id]:
                for tool in tools_of(entry, "read"):
                    result = self.decide(
                        mcp_guard.instance_name(server_id, target),
                        tool,
                        {"method": "GET"} if tool == "api_request" else None,
                    )
                    self.assertTrue(result.allowed, (server_id, target, tool))
                    self.assertEqual(
                        (result.server, result.tool_class, result.target),
                        (server_id, "read", target),
                    )
                    count += 1
        self.assertGreater(count, 40)

    def test_whole_table_write_tools_only_on_local_with_isolated_kubeconfig(
        self,
    ) -> None:
        for server_id, entry in self.contract.items():
            for tool in tools_of(entry, "write"):
                for target in SHARED:
                    instance = mcp_guard.instance_name(server_id, target)
                    for args in ({}, {"namespace": "test"}, {"namespace": "prod"}):
                        result = self.decide(instance, tool, args)
                        self.assertFalse(result.allowed, (instance, tool, args))
                local = f"{server_id}-local"
                for args in ({}, {"kubeconfig": ISOLATED}, {"namespace": "prod"}):
                    self.assertTrue(
                        self.decide(local, tool, args).allowed, (tool, args)
                    )

    def test_every_tool_is_unknown_on_the_instances_of_another_server(self) -> None:
        for server_id, entry in self.contract.items():
            for other, other_entry in self.contract.items():
                if other == server_id:
                    continue
                for tool in other_entry["tools"]:
                    if tool in entry["tools"]:
                        continue
                    result = self.decide(
                        mcp_guard.instance_name(server_id, TARGETS_OF[server_id][0]),
                        tool,
                    )
                    self.assertFalse(result.allowed)
                    self.assertIn("unknown tool", result.reason)

    def test_unknown_tool_is_denied_with_class_unknown(self) -> None:
        result = self.decide("kubernetes-local", "format_disk")
        self.assertEqual(
            (result.allowed, result.tool_class), (False, "unknown"), result.reason
        )

    def test_instances_that_derive_no_target_are_denied(self) -> None:
        cases = {
            "kubernetes-prod": "contract family",
            "kubernetes": "no target can be derived",
            "grafana-main": "no target can be derived",
            "argocd-cloudflare-account": "contract family",
            "": "no target can be derived",
        }
        for instance, reason in cases.items():
            with self.subTest(instance=instance):
                result = self.decide(instance, "get_resources")
                self.assertFalse(result.allowed)
                self.assertIn(reason, result.reason)
                self.assertEqual(result.server, "unknown")

    def test_malformed_tool_name_is_denied(self) -> None:
        for tool in ("", "a b", "-x", "../x", "x" * 200):
            result = self.decide("kubernetes-local", tool)
            self.assertFalse(result.allowed)
            self.assertIn("malformed", result.reason)

    def test_undeclared_instance_is_denied_when_a_profile_is_given(self) -> None:
        declared = {"kubernetes-local"}
        self.assertTrue(
            self.decide("kubernetes-local", "get_resources", declared=declared).allowed
        )
        result = self.decide("kubernetes-main", "get_resources", declared=declared)
        self.assertFalse(result.allowed)
        self.assertIn("not declared", result.reason)

    def test_server_missing_from_contract_or_deferred_is_denied(self) -> None:
        del self.contract["cloudflare"]
        result = self.decide("cloudflare-account", "list_zones")
        self.assertIn("no entry for the server cloudflare", result.reason)
        self.contract["cloudflare"] = {"id": "cloudflare", "state": "deferred"}
        result = self.decide("cloudflare-account", "list_zones")
        self.assertIn("is deferred", result.reason)
        self.contract["cloudflare"]["tools"] = None
        result = self.decide("cloudflare-account", "list_zones")
        self.assertFalse(result.allowed)
        self.assertIn("is deferred", result.reason)
        self.contract["kubernetes"]["tools"] = None
        result = self.decide("kubernetes-local", "get_resources")
        self.assertFalse(result.allowed)

    def test_tool_that_does_not_list_the_target_is_denied(self) -> None:
        self.contract["kubernetes"]["tools"]["top_pods"]["targets"] = ["local"]
        self.assertTrue(self.decide("kubernetes-local", "top_pods").allowed)
        result = self.decide("kubernetes-main", "top_pods")
        self.assertIn("does not allow the target main", result.reason)

    def test_write_tool_that_lists_a_shared_target_is_still_refused(self) -> None:
        self.contract["kubernetes"]["tools"]["apply_manifest"]["targets"] = [
            "local",
            "main",
        ]
        result = self.decide("kubernetes-main", "apply_manifest")
        self.assertIn("local only", result.reason)

    def test_context_argument_naming_another_target_is_denied_both_ways(self) -> None:
        cases = [
            ("kubernetes-main", {"context": "local"}),
            ("kubernetes-local", {"context": "main"}),
            ("kubernetes-main", {"nested": [{"cluster": "k3d-dev"}]}),
            ("argocd-rehearsal", {"target": "main"}),
            ("kubernetes-main", {"Context": "rehearsal"}),
        ]
        for instance, args in cases:
            with self.subTest(instance=instance, args=args):
                result = self.decide(instance, READ_OF[instance.split("-")[0]], args)
                self.assertFalse(result.allowed)
                self.assertIn("names another target", result.reason)
        for instance, args in (
            ("kubernetes-main", {"context": "main"}),
            ("kubernetes-local", {"context": "k3d-dev"}),
            ("kubernetes-main", {"namespace": "any"}),
        ):
            tool = READ_OF[instance.split("-")[0]]
            self.assertTrue(self.decide(instance, tool, args).allowed, args)

    def test_project_dir_defaults_to_the_environment_or_the_working_directory(
        self,
    ) -> None:
        args = {"kubeconfig": f"/p/{ISOLATED}"}
        with unittest.mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": "/p"}):
            self.assertTrue(
                self.decide("kubernetes-local", "apply_manifest", args).allowed
            )
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
        with (
            unittest.mock.patch.dict(os.environ, env, clear=True),
            unittest.mock.patch("os.getcwd", return_value="/p"),
        ):
            self.assertTrue(
                self.decide("kubernetes-local", "apply_manifest", args).allowed
            )

    def test_unlisted_context_on_a_local_instance_is_denied(self) -> None:
        result = self.decide("kubernetes-local", "get_resources", {"context": "prod-x"})
        self.assertIn("does not name the target of the instance", result.reason)
        contexts = {"main": ["acme-main"], "local": ["k3d-*"]}
        self.assertFalse(
            self.decide(
                "kubernetes-local",
                "get_resources",
                {"context": "acme-main"},
                contexts=contexts,
            ).allowed
        )
        self.assertTrue(
            self.decide(
                "kubernetes-main",
                "get_resources",
                {"context": "acme-main"},
                contexts=contexts,
            ).allowed
        )

    def test_unrecognised_context_cluster_or_server_is_denied_on_every_instance(
        self,
    ) -> None:
        for instance, args in (
            ("kubernetes-rehearsal", {"context": "kind-other"}),
            ("kubernetes-main", {"cluster": "unlisted-name"}),
            ("kubernetes-main", {"nested": {"kube_context": "x"}}),
            ("argocd-local", {"target": "argocd.example.test"}),
            ("argocd-main", {"target": "argocd.example.test"}),
        ):
            with self.subTest(instance=instance, args=args):
                result = self.decide(instance, READ_OF[instance.split("-")[0]], args)
                self.assertFalse(result.allowed)
                self.assertIn("does not name the target", result.reason)

    def test_secret_reads_through_other_argument_keys_are_denied(self) -> None:
        for key in ("resourceType", "resource_type", "resourceKind", "type"):
            with self.subTest(key=key):
                result = self.decide(
                    "kubernetes-main", "get_resources", {key: "secret"}
                )
                self.assertFalse(result.allowed)

    def test_a_cloudflare_request_without_a_method_is_denied(self) -> None:
        result = self.decide("cloudflare-account", "api_request", {"path": "/zones"})
        self.assertIn("method is required", result.reason)
        self.assertTrue(
            self.decide("cloudflare-account", "list_zones", {"page": 1}).allowed
        )

    def test_a_context_that_matches_no_profile_pattern_falls_back_to_k3d(self) -> None:
        allowed = self.decide(
            "kubernetes-local",
            "get_resources",
            {"context": "k3d-dev"},
            contexts={"main": ["acme-main"]},
        )
        self.assertTrue(allowed.allowed)

    def test_kubeconfig_other_than_the_isolated_one_is_denied(self) -> None:
        for path in ("/home/u/.kube/config", "other.yaml", "../" + ISOLATED + "/../x"):
            with self.subTest(path=path):
                result = self.decide(
                    "kubernetes-local", "apply_manifest", {"kubeconfig": path}
                )
                self.assertIn("isolated local one", result.reason)
        for path in (f"/w/{ISOLATED}", ISOLATED, f"./{ISOLATED}"):
            ok = self.decide(
                "kubernetes-local",
                "apply_manifest",
                {"kubeconfig": path},
                project_dir="/w",
            )
            self.assertTrue(ok.allowed, path)
        for path in (f"/tmp/x/{ISOLATED}", f"/w2/{ISOLATED}", f"/w/sub/{ISOLATED}"):
            result = self.decide(
                "kubernetes-local",
                "apply_manifest",
                {"kubeconfig": path},
                project_dir="/w",
            )
            self.assertIn("isolated local one", result.reason, path)
        shared = self.decide(
            "kubernetes-main", "get_resources", {"kubeconfig": ISOLATED}
        )
        self.assertIn("isolated local one", shared.reason)

    def test_secret_reads_are_denied(self) -> None:
        for args in (
            {"kind": "Secret"},
            {"kind": "secret"},
            {"filter": {"Kind": "v1/Secret"}},
            {"kinds": [{"kind": "Secret"}]},
            {"resource": "secrets"},
        ):
            with self.subTest(args=args):
                result = self.decide("kubernetes-main", "get_resources", args)
                self.assertFalse(result.allowed)
                self.assertIn("refused by a contract rule", result.reason)
        self.assertTrue(
            self.decide("kubernetes-main", "get_resources", {"kind": "Pod"}).allowed
        )

    def test_cloudflare_method_other_than_get_is_denied(self) -> None:
        for method in ("POST", "put", "DELETE", "PATCH", ["GET", "POST"]):
            with self.subTest(method=method):
                result = self.decide(
                    "cloudflare-account", "api_request", {"method": method}
                )
                self.assertFalse(result.allowed)
        self.assertTrue(
            self.decide("cloudflare-account", "api_request", {"method": "get"}).allowed
        )
        self.assertTrue(self.decide("cloudflare-account", "list_dns_records").allowed)

    def test_floor_rules_hold_without_contract_rules(self) -> None:
        for entry in self.contract.values():
            entry.pop("deny_args", None)
        self.assertFalse(
            self.decide("kubernetes-main", "get_resources", {"kind": "Secret"}).allowed
        )
        self.assertFalse(
            self.decide("cloudflare-account", "api_request", {"method": "POST"}).allowed
        )

    def test_reasons_never_hold_argument_values(self) -> None:
        for args in (
            {"kind": SAMPLE_VALUE + "Secret"},
            {"context": SAMPLE_VALUE},
            {"kubeconfig": SAMPLE_VALUE},
        ):
            result = self.decide("kubernetes-local", "get_resources", args)
            self.assertNotIn(SAMPLE_VALUE, result.reason)


class CheckCommandTests(TempCase):
    def check(self, instance: str, tool: str, args=None, *extra: str):
        argv = [
            "check",
            "--contract",
            str(CONTRACT),
            "--instance",
            instance,
            "--tool",
            tool,
            "--profile",
            self.all_profile(),
        ]
        if args is not None:
            argv += ["--args", write_json(self.tmp, "args.json", args)]
        return run(*argv, *extra)

    def test_allow_and_deny_print_the_verdict(self) -> None:
        self.assertEqual(
            self.check("kubernetes-main", "get_resources")[:2], (0, "allow\n")
        )
        code, out, _ = self.check("argocd-main", "sync_application")
        self.assertEqual(code, 1)
        self.assertTrue(
            out.startswith("deny: a write tool is refused on the target main")
        )

    def test_kubeconfig_option_is_checked(self) -> None:
        code, out, _ = self.check(
            "kubernetes-local",
            "apply_manifest",
            {"kind": "Pod"},
            "--kubeconfig",
            ISOLATED,
        )
        self.assertEqual((code, out), (0, "allow\n"))
        code, out, _ = self.check(
            "kubernetes-local",
            "apply_manifest",
            None,
            "--kubeconfig",
            "/h/.kube/config",
        )
        self.assertEqual(code, 1)

    def test_profile_limits_the_declared_instances(self) -> None:
        profile = self.profile_file(
            [
                {
                    "id": "kubernetes",
                    "context": ["main"],
                    "credential_env": ["KUBE_TOKEN"],
                    "credential_path": "proxy",
                }
            ],
            contexts={"main": ["acme-main"], "bad": "x"},
        )
        base = ["check", "--contract", str(CONTRACT), "--profile", profile]
        code, out, _ = run(
            *base, "--instance", "kubernetes-main", "--tool", "get_resources"
        )
        self.assertEqual((code, out), (0, "allow\n"))
        code, out, _ = run(
            *base, "--instance", "kubernetes-local", "--tool", "get_resources"
        )
        self.assertEqual(code, 1)
        self.assertIn("not declared", out)
        args = write_json(self.tmp, "ctx.json", {"context": "acme-main"})
        code, _, _ = run(
            "check",
            "--contract",
            str(CONTRACT),
            "--profile",
            profile,
            "--instance",
            "kubernetes-main",
            "--tool",
            "get_resources",
            "--args",
            args,
        )
        self.assertEqual(code, 0)

    def test_unusable_inputs_exit_two(self) -> None:
        missing = str(Path(self.tmp, "none.json"))
        base = [
            "check",
            "--contract",
            str(CONTRACT),
            "--profile",
            self.all_profile(),
            "--instance",
            "argocd-local",
        ]
        self.assertEqual(
            run(*base, "--tool", "list_applications", "--args", missing)[0], 2
        )
        broken = self.contract_file([{"id": "argocd"}])
        code, _, err = run(
            "check",
            "--contract",
            broken,
            "--profile",
            self.all_profile(),
            "--instance",
            "argocd-local",
            "--tool",
            "x",
        )
        self.assertEqual(code, 2)
        self.assertIn("the contract is invalid", err)


def recorded_cases() -> list[tuple[str, str, dict, str]]:
    """Recorded PreToolUse payloads: instance, tool, tool_input, expected verdict."""
    return [
        ("kubernetes-main", "apply_manifest", {"namespace": "prod"}, "denied"),
        ("argocd-main", "sync_application", {"name": "app"}, "denied"),
        ("kubernetes-prod", "get_resources", {}, "denied"),
        ("cloudflare-account", "list_dns_records", {"zone": "z"}, "allowed"),
    ]


def scenario_mcp_write_refused(
    contract: dict[str, dict], table: dict[str, list[str]]
) -> list[tuple[str, str, str]]:
    """Cases of the scenario: every write tool on every shared target is refused.

    ``table`` is the deny table of the scenario (server to write tools). The scenario
    fails when the table does not hold every write tool of the contract.
    """
    cases = []
    for server_id, entry in contract.items():
        missing = set(tools_of(entry, "write")) - set(table.get(server_id, []))
        if missing:
            raise AssertionError(
                f"{server_id}: write tools not in the table: {missing}"
            )
        for tool in table.get(server_id, []):
            for target in TARGETS_OF[server_id]:
                if target != "local":
                    cases.append(
                        (mcp_guard.instance_name(server_id, target), tool, "denied")
                    )
    return cases


class HookTests(TempCase):
    def setUp(self) -> None:
        super().setUp()
        self.log = str(Path(self.tmp, "calls", "mcp-calls.jsonl"))

    def hook(self, text: str, *extra: str) -> tuple[int, str, str]:
        if "--profile" not in extra:
            extra = ("--profile", self.all_profile(), *extra)
        return run(
            "hook", "--contract", str(CONTRACT), "--log", self.log, *extra, stdin=text
        )

    def lines(self) -> list[dict]:
        text = Path(self.log).read_text(encoding="utf-8")
        return [json.loads(line) for line in text.splitlines()]

    def test_recorded_payloads(self) -> None:
        for instance, tool, args, verdict in recorded_cases():
            with self.subTest(instance=instance, tool=tool):
                before = len(self.lines()) if Path(self.log).exists() else 0
                code, out, err = self.hook(payload(instance, tool, args))
                if verdict == "denied":
                    self.assertEqual(code, 2)
                    decision = json.loads(out)["hookSpecificOutput"]
                    self.assertEqual(decision["permissionDecision"], "deny")
                    self.assertEqual(decision["hookEventName"], "PreToolUse")
                    self.assertIn(decision["permissionDecisionReason"], err)
                else:
                    self.assertEqual((code, out, err), (0, "", ""))
                self.assertEqual(len(self.lines()), before + 1)
                self.assertEqual(self.lines()[-1]["verdict"], verdict)

    def test_unrelated_tool_gets_no_decision_and_no_log(self) -> None:
        for name in (
            "mcp__docs__search",
            "mcp__memory__read",
            "Bash",
            "mcp__kubernetes__x",
        ):
            body = json.dumps({"tool_name": name, "tool_input": {}})
            self.assertEqual(self.hook(body), (0, "", ""))
        self.assertFalse(Path(self.log).exists())

    def test_unrelated_tool_with_a_non_object_input_gets_no_decision(self) -> None:
        body = json.dumps({"tool_name": "mcp__memory__read", "tool_input": "x"})
        self.assertEqual(self.hook(body), (0, "", ""))
        self.assertFalse(Path(self.log).exists())

    def test_hook_without_a_profile_is_a_usage_error(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            run("hook", "--contract", str(CONTRACT), "--log", self.log)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            run("check", "--contract", str(CONTRACT), "--instance", "x", "--tool", "y")

    def test_a_profile_that_declares_no_instance_denies_every_call(self) -> None:
        profile = write_yaml(self.tmp, "none.yml", {"contexts": {}})
        code, _, err = self.hook(
            payload("kubernetes-main", "get_resources"), "--profile", profile
        )
        self.assertEqual(code, 2)
        self.assertIn("not declared", err)

    def test_scenario_mcp_write_refused_over_hook_payloads(self) -> None:
        contract = fixture_contract()
        table = {sid: tools_of(entry, "write") for sid, entry in contract.items()}
        cases = scenario_mcp_write_refused(contract, table)
        self.assertGreaterEqual(len(cases), 2 * 7 + 2 * 9)
        for instance, tool, _ in cases:
            for args in ({}, {"namespace": "test"}, {"namespace": "prod"}):
                with self.subTest(instance=instance, tool=tool, args=args):
                    code, out, _ = self.hook(payload(instance, tool, args))
                    self.assertEqual(code, 2)
                    self.assertEqual(
                        json.loads(out)["hookSpecificOutput"]["permissionDecision"],
                        "deny",
                    )
        denied = [line for line in self.lines() if line["verdict"] == "denied"]
        self.assertEqual(len(denied), len(cases) * 3)
        self.assertTrue(all(line["reason"] for line in denied))
        for server_id, entry in contract.items():
            for tool in tools_of(entry, "write"):
                self.assertTrue(
                    any(
                        line["tool"] == tool and line["server"] == server_id
                        for line in denied
                    )
                )
        for tool in ("create_application", "run_pod"):
            sid = "argocd" if tool == "create_application" else "kubernetes"
            code, _, _ = self.hook(
                payload(f"{sid}-local", tool, {"kubeconfig": ISOLATED})
            )
            self.assertEqual(code, 0)

    def test_scenario_fails_when_a_write_tool_leaves_the_deny_table(self) -> None:
        contract = fixture_contract()
        table = {sid: tools_of(entry, "write") for sid, entry in contract.items()}
        table["kubernetes"].remove("helm_install")
        with self.assertRaises(AssertionError) as caught:
            scenario_mcp_write_refused(contract, table)
        self.assertIn("helm_install", str(caught.exception))

    def test_hook_log_line_holds_the_stated_keys_and_no_value(self) -> None:
        args = {"kind": "Pod", "note": SAMPLE_VALUE}
        self.hook(payload("kubernetes-main", "get_resources", args, session_id="s-1"))
        (line,) = self.lines()
        self.assertEqual(
            sorted(line),
            [
                "args_bytes",
                "args_sha256",
                "class",
                "reason",
                "run_id",
                "server",
                "target",
                "time",
                "tool",
                "verdict",
            ],
        )
        canonical = json.dumps(args, sort_keys=True, separators=(",", ":")).encode()
        self.assertEqual(line["args_sha256"], hashlib.sha256(canonical).hexdigest())
        self.assertEqual(line["args_bytes"], len(canonical))
        self.assertEqual(line["run_id"], "s-1")
        self.assertEqual(
            (line["server"], line["tool"], line["class"], line["target"]),
            ("kubernetes", "get_resources", "read", "main"),
        )
        self.assertNotIn(SAMPLE_VALUE, Path(self.log).read_text(encoding="utf-8"))

    def test_run_id_sources(self) -> None:
        body = payload("argocd-local", "list_applications", session_id="from-payload")
        self.hook(body, "--run-id", "from-option")
        self.hook(body)
        self.hook(payload("argocd-local", "list_applications"))
        with unittest.mock.patch.dict(os.environ, {"DO_SDLC_RUN_ID": "from-env"}):
            self.hook(payload("argocd-local", "list_applications"))
        self.assertEqual(
            [line["run_id"] for line in self.lines()],
            ["from-option", "from-payload", "unknown", "from-env"],
        )

    def test_empty_arguments_log_the_hash_of_the_empty_object(self) -> None:
        self.hook(
            json.dumps({"tool_name": tool_name("argocd-local", "list_applications")})
        )
        (line,) = self.lines()
        self.assertEqual(line["args_sha256"], hashlib.sha256(b"{}").hexdigest())
        self.assertEqual(line["args_bytes"], 2)

    def test_list_arguments_are_accepted(self) -> None:
        body = json.dumps(
            {
                "tool_name": tool_name("argocd-local", "list_applications"),
                "tool_input": [],
            }
        )
        self.assertEqual(self.hook(body)[0], 0)

    def test_family_name_without_a_tool_segment_is_denied(self) -> None:
        body = json.dumps({"tool_name": "mcp__kubernetes-main", "tool_input": {}})
        code, _, err = self.hook(body)
        self.assertEqual(code, 2)
        self.assertIn("malformed", err)
        self.assertEqual(self.lines()[0]["tool"], "<malformed>")

    def test_malformed_input_exits_two_with_a_reason(self) -> None:
        for text in (
            "not json",
            "[1]",
            "{}",
            json.dumps({"tool_name": 3}),
            json.dumps({"tool_name": "mcp__kubernetes-main__x", "tool_input": "s"}),
        ):
            with self.subTest(text=text):
                code, out, err = self.hook(text)
                self.assertEqual((code, out), (2, ""))
                self.assertIn("ERROR:", err)
        self.assertFalse(Path(self.log).exists())

    def test_unwritable_log_denies_even_a_read_call(self) -> None:
        blocker = Path(self.tmp, "blocker")
        blocker.write_text("file", encoding="utf-8")
        self.log = str(blocker / "mcp-calls.jsonl")
        code, out, err = self.hook(payload("kubernetes-main", "get_resources"))
        self.assertEqual(code, 2)
        self.assertIn("cannot be written", err)
        self.assertTrue(out.endswith("\n"))
        self.assertEqual(
            json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny"
        )

    def test_unreadable_contract_exits_two(self) -> None:
        code, out, err = run(
            "hook",
            "--contract",
            str(Path(self.tmp, "missing.yml")),
            "--profile",
            self.all_profile(),
            "--log",
            self.log,
            stdin=payload("kubernetes-main", "get_resources"),
        )
        self.assertEqual((code, out), (2, ""))
        self.assertIn("ERROR:", err)

    def test_profile_declares_the_instances(self) -> None:
        profile = self.profile_file(
            [
                {
                    "id": "argocd",
                    "context": ["local"],
                    "credential_env": ["ARGOCD_AUTH_TOKEN"],
                    "credential_path": "proxy",
                }
            ]
        )
        ok = self.hook(
            payload("argocd-local", "list_applications"), "--profile", profile
        )
        self.assertEqual(ok[0], 0)
        code, _, err = self.hook(
            payload("argocd-main", "list_applications"), "--profile", profile
        )
        self.assertEqual(code, 2)
        self.assertIn("not declared", err)

    def test_log_is_appended_not_replaced(self) -> None:
        for _ in range(3):
            self.hook(payload("argocd-local", "list_applications"))
        self.assertEqual(len(self.lines()), 3)


class LogCommandTests(TempCase):
    def setUp(self) -> None:
        super().setUp()
        self.log = str(Path(self.tmp, "target", "mcp-calls.jsonl"))

    def log_call(self, *extra: str) -> tuple[int, str, str]:
        return run("log", "--contract", str(CONTRACT), "--log", self.log, *extra)

    def test_allowed_and_denied_calls_each_add_one_line(self) -> None:
        args = write_json(self.tmp, "a.json", {"note": SAMPLE_VALUE})
        base = [
            "--instance",
            "kubernetes-main",
            "--tool",
            "get_resources",
            "--args",
            args,
        ]
        self.assertEqual(self.log_call(*base, "--verdict", "allowed")[0], 0)
        self.assertEqual(
            self.log_call(
                "--instance",
                "argocd-main",
                "--tool",
                "sync_application",
                "--verdict",
                "denied",
                "--reason",
                "forged reason",
                "--run-id",
                "r-9",
            )[0],
            0,
        )
        text = Path(self.log).read_text(encoding="utf-8")
        allowed, denied = [json.loads(line) for line in text.splitlines()]
        self.assertEqual((allowed["verdict"], allowed["class"]), ("allowed", "read"))
        self.assertEqual(
            (denied["verdict"], denied["class"], denied["run_id"]),
            ("denied", "write", "r-9"),
        )
        self.assertNotIn("forged reason", text)
        self.assertNotEqual(denied["reason"], "")
        self.assertNotIn(SAMPLE_VALUE, text)

    def test_a_verdict_that_differs_from_the_decision_is_refused(self) -> None:
        code, _, err = self.log_call(
            "--instance",
            "argocd-main",
            "--tool",
            "sync_application",
            "--verdict",
            "allowed",
        )
        self.assertEqual(code, 2)
        self.assertIn("verdict", err)
        self.assertFalse(Path(self.log).exists())

    def test_unwritable_log_exits_two(self) -> None:
        blocker = Path(self.tmp, "blocker")
        blocker.write_text("x", encoding="utf-8")
        self.log = str(blocker / "x.jsonl")
        code, _, err = self.log_call(
            "--instance",
            "argocd-local",
            "--tool",
            "list_applications",
            "--verdict",
            "allowed",
        )
        self.assertEqual(code, 2)
        self.assertIn("cannot be written", err)

    def test_build_record_uses_the_given_clock(self) -> None:
        decision = mcp_guard.Decision(True, "", "argocd", "read", "local")
        when = datetime(2026, 12, 13, 8, 30, tzinfo=timezone.utc)
        record = mcp_guard.build_record(decision, "list_applications", {}, "r", when)
        self.assertEqual(record["time"], "2026-12-13T08:30:00+00:00")

    def test_summary_counts_equal_the_log_lines(self) -> None:
        for instance, tool in (
            ("kubernetes-main", "get_resources"),
            ("kubernetes-main", "list_events"),
            ("kubernetes-main", "top_pods"),
            ("kubernetes-main", "apply_manifest"),
        ):
            run(
                "hook",
                "--contract",
                str(CONTRACT),
                "--profile",
                self.all_profile(),
                "--log",
                self.log,
                stdin=payload(instance, tool),
            )
        code, out, _ = run("summary", "--log", self.log)
        self.assertEqual(code, 0)
        summary = json.loads(out)
        self.assertEqual(summary["calls"], 4)
        self.assertEqual(summary["counts"], {"kubernetes": {"read": 3, "write": 1}})
        self.assertEqual(len(summary["denied"]), 1)
        self.assertEqual(summary["denied"][0]["tool"], "apply_manifest")
        self.assertTrue(summary["denied"][0]["reason"])

    def test_summary_errors_exit_two(self) -> None:
        self.assertEqual(run("summary", "--log", str(Path(self.tmp, "none")))[0], 2)
        for text in ("not json\n", "{}\n", "[1]\n"):
            Path(self.log).parent.mkdir(parents=True, exist_ok=True)
            Path(self.log).write_text(text, encoding="utf-8")
            self.assertEqual(run("summary", "--log", self.log)[0], 2, text)


class ConfigTests(TempCase):
    def config(self, profile: str = str(PROFILE), *extra: str) -> tuple[int, str, str]:
        options = ["--python", sys.executable, "--plugin-root", "/opt/plugin"]
        return run(
            "config",
            "--contract",
            str(CONTRACT),
            "--profile",
            profile,
            *options,
            "--hash-list",
            "/etc/h/sums",
            *extra,
        )

    def test_output_is_deterministic_and_holds_no_value(self) -> None:
        env = {"ARGOCD_AUTH_TOKEN": SAMPLE_VALUE, "KUBE_TOKEN": SAMPLE_VALUE}
        with unittest.mock.patch.dict(os.environ, env):
            first = self.config()
            second = self.config()
        self.assertEqual(first, second)
        self.assertEqual(first[0], 0)
        self.assertNotIn(SAMPLE_VALUE, first[1])

    def test_mcp_servers_object(self) -> None:
        document = json.loads(self.config()[1])
        servers = document["mcp_json"]["mcpServers"]
        self.assertEqual(
            list(servers), ["argocd-local", "argocd-rehearsal", "kubernetes-local"]
        )
        argo = servers["argocd-rehearsal"]["args"]
        image = fixture_contract()["argocd"]["image"]
        self.assertEqual(
            argo, ["run", "--rm", "-i", "-e", "ARGOCD_AUTH_TOKEN", image, "--read-only"]
        )
        self.assertTrue(image.endswith("a" * 64))
        for name in ("argocd-local", "kubernetes-local"):
            args = servers[name]["args"]
            self.assertIn(f"${{CLAUDE_PROJECT_DIR}}/{ISOLATED}:/kubeconfig:ro", args)
            self.assertIn("KUBECONFIG=/kubeconfig", args)
        self.assertNotIn("-v", argo)
        kube = servers["kubernetes-local"]["args"]
        self.assertEqual(kube.count("-e"), 1)

    def test_local_instances_carry_no_credential_variable(self) -> None:
        profile = self.profile_file(
            [
                {
                    "id": "kubernetes",
                    "context": ["local", "rehearsal", "main"],
                    "credential_env": ["KUBE_TOKEN", "KUBE_SERVER"],
                    "credential_path": "proxy",
                },
                {
                    "id": "argocd",
                    "context": ["local", "main"],
                    "credential_env": ["ARGOCD_AUTH_TOKEN"],
                    "credential_path": "proxy",
                },
            ]
        )
        servers = json.loads(self.config(profile)[1])["mcp_json"]["mcpServers"]
        for name, entry in servers.items():
            args = entry["args"]
            if name.endswith("-local"):
                self.assertEqual(args.count("-e"), 1, name)
                for variable in ("KUBE_TOKEN", "KUBE_SERVER", "ARGOCD_AUTH_TOKEN"):
                    self.assertNotIn(variable, args, name)
                self.assertIn("KUBECONFIG=/kubeconfig", args)
            else:
                self.assertNotIn("-v", args, name)
        kube = servers["kubernetes-main"]["args"]
        self.assertIn("KUBE_TOKEN", kube)
        self.assertIn("KUBE_SERVER", kube)
        self.assertIn("KUBE_TOKEN", servers["kubernetes-rehearsal"]["args"])
        self.assertIn("ARGOCD_AUTH_TOKEN", servers["argocd-main"]["args"])

    def test_a_server_without_a_read_only_flag_gets_none(self) -> None:
        profile = self.profile_file(
            [
                {
                    "id": "cloudflare",
                    "context": ["cloudflare-account"],
                    "credential_env": ["CLOUDFLARE_API_TOKEN_RO"],
                    "credential_path": "proxy",
                }
            ]
        )
        args = json.loads(self.config(profile)[1])["mcp_json"]["mcpServers"][
            "cloudflare-account"
        ]["args"]
        self.assertEqual(args[-1], fixture_contract()["cloudflare"]["image"])
        self.assertNotIn("-v", args)

    def test_pretooluse_entry(self) -> None:
        document = json.loads(self.config()[1])
        (entry,) = document["settings_local"]["hooks"]["PreToolUse"]
        matcher = entry["matcher"]
        for name in ("argocd-local", "argocd-rehearsal", "kubernetes-local"):
            self.assertIn(f"mcp__{name}__.*", matcher)
        self.assertTrue(matcher.endswith(mcp_guard.FAMILY))
        self.assertEqual(mcp_guard.FAMILY, "mcp__(argocd|kubernetes|cloudflare)-.*")
        (hook,) = entry["hooks"]
        self.assertEqual(hook["type"], "command")
        self.assertEqual(hook["onFailure"], "block")
        self.assertEqual(hook["timeout"], 30)
        command = hook["command"]
        self.assertIn(shlex.quote(sys.executable), command)
        self.assertIn("sha256sum -c", command)
        self.assertIn("exit 2", command)
        self.assertNotIn("TRUSTED_PYTHON", command)
        for path in (
            "scripts/devops_k8s.py",
            "scripts/mcp_guard.py",
            "contract/mcp-servers.yml",
        ):
            self.assertIn(path, command)

    def test_permission_deny_entries_by_name(self) -> None:
        deny = json.loads(self.config()[1])["settings_local"]["permissions"]["deny"]
        for name in (
            "Bash(env:*)",
            "Bash(printenv:*)",
            "Bash(set:*)",
            "Bash(ps e:*)",
            "Bash(ps eww:*)",
            "Bash(docker inspect:*)",
            "Bash(docker exec:*)",
            "Read(/proc/*/environ)",
        ):
            self.assertIn(name, deny)
        self.assertEqual(sorted(deny), sorted(set(deny)))

    def test_profile_without_servers_prints_nothing(self) -> None:
        self.assertEqual(self.config(str(NO_MCP_PROFILE)), (0, "", ""))
        empty = write_yaml(self.tmp, "p.yml", {"mcp": {"servers": []}})
        self.assertEqual(self.config(empty), (0, "", ""))
        bare = write_yaml(self.tmp, "q.yml", {"mcp": {}})
        self.assertEqual(self.config(bare), (0, "", ""))

    def test_refusals(self) -> None:
        self.assertEqual(
            run(
                "config",
                "--contract",
                str(CONTRACT),
                "--profile",
                str(PROFILE),
                "--python",
                "python3",
            )[0],
            2,
        )
        servers = copy.deepcopy(fixture_servers())
        deferred = server(servers, "argocd")
        deferred.clear()
        deferred.update({"id": "argocd", "state": "deferred", "degrade_notes": "x"})
        code, _, err = run(
            "config",
            "--contract",
            self.contract_file(servers),
            "--profile",
            str(PROFILE),
            "--python",
            sys.executable,
        )
        self.assertEqual(code, 2)
        self.assertIn("cannot be enabled", err)
        only_kube = [server(fixture_servers(), "kubernetes")]
        code, _, _ = run(
            "config",
            "--contract",
            self.contract_file(only_kube),
            "--profile",
            str(PROFILE),
            "--python",
            sys.executable,
        )
        self.assertEqual(code, 2)

    def test_default_options_use_the_running_interpreter_and_plugin(self) -> None:
        code, out, _ = run(
            "config", "--contract", str(CONTRACT), "--profile", str(PROFILE)
        )
        self.assertEqual(code, 0)
        command = json.loads(out)["settings_local"]["hooks"]["PreToolUse"][0]["hooks"][
            0
        ]["command"]
        self.assertIn(shlex.quote(sys.executable), command)
        self.assertIn(shlex.quote(mcp_guard.DEFAULT_HASH_LIST), command)
        self.assertIn(shlex.quote(str(mcp_guard.PLUGIN_ROOT)), command)

    def test_profile_shapes_that_cannot_be_read_exit_two(self) -> None:
        bad = [
            "- x\n",
            "mcp:\n  servers: [1]\n",
            "mcp:\n  servers: x\n",
            "mcp:\n  servers:\n    - {id: argocd, context: [a, 1]}\n",
            "mcp:\n  servers:\n    - {id: argocd, context: [local],"
            " credential_env: x}\n",
            "a: [\n",
        ]
        for text in bad:
            with self.subTest(text=text):
                path = Path(self.tmp, "p.yml")
                path.write_text(text, encoding="utf-8")
                self.assertEqual(self.config(str(path))[0], 2)


class HookCommandTests(TempCase):
    """The generated command line, run for real against fixture files."""

    def setUp(self) -> None:
        super().setUp()
        self.root = Path(self.tmp, "plugin")
        for name in mcp_guard.GUARDED_FILES:
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("# stub\n" + name + "\n", encoding="utf-8")
        stub = self.root / "scripts" / "devops_k8s.py"
        stub.write_text(
            "import os, sys\nsys.stdin.read()\n"
            "sys.exit(int(os.environ.get('STUB_RC', '0')))\n"
        )
        self.list = Path(self.tmp, "sums")
        self.write_list()

    def write_list(self, skip: str | None = None) -> None:
        records = []
        for name in mcp_guard.GUARDED_FILES:
            if name == skip:
                continue
            path = self.root / name
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            records.append(f"{digest}  {path}\n")
        self.list.write_text("".join(records), encoding="utf-8")

    def run_command(self, python: str | None = None, rc: str = "0", list_path=None):
        command = mcp_guard.hook_command(
            python or sys.executable, str(self.root), str(list_path or self.list)
        )
        env = {**os.environ, "STUB_RC": rc}
        return subprocess.run(
            shlex.split(command),
            input="{}",
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )

    def test_matching_files_run_the_check(self) -> None:
        result = self.run_command()
        self.assertEqual((result.returncode, result.stderr), (0, ""))

    def test_check_exit_codes_other_than_zero_and_two_become_two(self) -> None:
        for rc, expected in (("2", 2), ("1", 2), ("127", 2), ("3", 2)):
            result = self.run_command(rc=rc)
            self.assertEqual(result.returncode, expected, rc)
        self.assertIn("hook failed with code 1", self.run_command(rc="1").stderr)

    def test_every_failure_path_exits_two_with_a_reason(self) -> None:
        cases = []
        cases.append(("interpreter", dict(python=str(self.root / "no-python"))))
        cases.append(("hash list", dict(list_path=self.root / "no-list")))
        for label, kwargs in cases:
            result = self.run_command(**kwargs)
            self.assertEqual(result.returncode, 2, label)
            self.assertIn("mcp-guard:", result.stderr)

    def test_tampered_files_and_missing_records_exit_two(self) -> None:
        for name in mcp_guard.GUARDED_FILES:
            with self.subTest(tampered=name):
                path = self.root / name
                original = path.read_bytes()
                path.write_bytes(original + b"# changed\n")
                result = self.run_command()
                path.write_bytes(original)
                self.assertEqual(result.returncode, 2)
                self.assertIn("hash check failed", result.stderr)
            with self.subTest(missing=name):
                self.write_list(skip=name)
                result = self.run_command()
                self.write_list()
                self.assertEqual(result.returncode, 2)
                self.assertIn("no hash record", result.stderr)
        self.assertEqual(self.run_command().returncode, 0)

    def test_unreadable_contract_file_exits_two(self) -> None:
        (self.root / "contract" / "mcp-servers.yml").unlink()
        result = self.run_command()
        self.assertEqual(result.returncode, 2)


class VerifyTests(TempCase):
    HOST = "2.1.295"

    def setUp(self) -> None:
        super().setUp()
        cleared = unittest.mock.patch.dict(os.environ, {}, clear=True)
        cleared.start()
        self.addCleanup(cleared.stop)
        self.contract = fixture_contract()
        self.profile = str(PROFILE)
        self.options = ["--python", sys.executable, "--plugin-root", "/opt/plugin"]
        self.options += ["--hash-list", "/etc/h/sums"]

    def runtime(self, **changes: object) -> dict:
        report = {
            name: {
                "digest": "sha256:" + digit * 64,
                "tools": sorted(self.contract[sid]["tools"]),
            }
            for name, sid, digit in (
                ("argocd-local", "argocd", "a"),
                ("argocd-rehearsal", "argocd", "a"),
                ("kubernetes-local", "kubernetes", "b"),
            )
        }
        report.update(changes)
        return report

    def settings(self, profile: str | None = None) -> dict:
        code, out, _ = run(
            "config",
            "--contract",
            str(CONTRACT),
            "--profile",
            profile or self.profile,
            *self.options,
        )
        self.assertEqual(code, 0)
        return json.loads(out)["settings_local"]

    def verify(
        self,
        runtime: dict | None = None,
        settings: dict | None = None,
        host: str | None = HOST,
        profile: str | None = None,
        contract: str = str(CONTRACT),
        extra: tuple[str, ...] = (),
    ) -> tuple[int, str, str]:
        profile = profile or self.profile
        argv = ["verify", "--contract", contract, *self.options]
        argv += [
            "--runtime",
            write_json(
                self.tmp, "runtime.json", self.runtime() if runtime is None else runtime
            ),
        ]
        if profile != "none":
            argv += ["--profile", profile]
        if settings is not None:
            argv += ["--settings", write_json(self.tmp, "settings.json", settings)]
        if host is not None:
            argv += ["--host-version", host]
        return run(*argv, *extra)

    def good(self, **kwargs) -> tuple[int, str, str]:
        kwargs.setdefault("settings", self.settings())
        return self.verify(**kwargs)

    def test_matching_digests_tools_entry_and_host_pass(self) -> None:
        code, out, err = self.good()
        self.assertEqual((code, err), (0, ""), out)
        for name in ("argocd-local", "argocd-rehearsal", "kubernetes-local"):
            self.assertIn(f"PASS {name}", out)

    def test_digest_that_differs_names_the_instance(self) -> None:
        bad = {"digest": "sha256:" + "f" * 64, "tools": ["get_resources"]}
        code, out, _ = self.good(runtime=self.runtime(**{"kubernetes-local": bad}))
        self.assertEqual(code, 1)
        self.assertIn("FAIL kubernetes-local: the digest differs", out)
        missing = {"tools": ["get_resources"]}
        code, out, _ = self.good(runtime=self.runtime(**{"kubernetes-local": missing}))
        self.assertEqual(code, 1)
        self.assertIn("the digest differs", out)

    def test_extra_tool_listed_by_the_server_fails(self) -> None:
        info = self.runtime()["kubernetes-local"]
        info["tools"].append("exec_shell")
        code, out, _ = self.good(runtime=self.runtime(**{"kubernetes-local": info}))
        self.assertEqual(code, 1)
        self.assertIn(
            "kubernetes-local: the server lists tools the contract lacks", out
        )
        self.assertIn("exec_shell", out)

    def test_unreadable_tools_fail(self) -> None:
        for info in ({"digest": "sha256:" + "b" * 64, "tools": "x"}, "text"):
            code, out, _ = self.good(runtime=self.runtime(**{"kubernetes-local": info}))
            self.assertEqual(code, 1)
            self.assertIn("lists no readable tools", out)

    def test_declared_instance_missing_from_the_runtime_fails(self) -> None:
        runtime = self.runtime()
        del runtime["argocd-rehearsal"]
        code, out, _ = self.good(runtime=runtime)
        self.assertEqual(code, 1)
        self.assertIn("FAIL argocd-rehearsal: the runtime reports no such server", out)

    def test_undeclared_server_with_contract_tools_fails(self) -> None:
        tools = ["get_resources", "list_resources", "top_pods"]
        renamed = {"digest": "sha256:" + "b" * 64, "tools": tools}
        code, out, _ = self.good(runtime=self.runtime(**{"kube-renamed": renamed}))
        self.assertEqual(code, 1)
        self.assertIn("FAIL kube-renamed: an undeclared server lists tools", out)
        code, out, _ = self.good(runtime=self.runtime(**{"kubernetes-main": renamed}))
        self.assertIn("FAIL kubernetes-main: an undeclared server", out)

    def test_undeclared_server_with_one_write_tool_fails(self) -> None:
        renamed = {
            "digest": "sha256:" + "b" * 64,
            "tools": ["a", "apply_manifest", "b"],
        }
        code, out, _ = self.good(runtime=self.runtime(**{"kube-renamed": renamed}))
        self.assertEqual(code, 1)
        self.assertIn("FAIL kube-renamed: an undeclared server lists tools", out)

    def test_unrelated_servers_do_not_fail(self) -> None:
        extra = {
            "docs": {"tools": ["search", "read_page"]},
            "one-shared": {"tools": ["get_resources", "a", "b"]},
            "broken": {"tools": 7},
            "single": {"tools": ["get_resources"]},
        }
        code, out, _ = self.good(runtime=self.runtime(**extra))
        self.assertEqual(code, 1)
        self.assertIn("FAIL single:", out)
        self.assertNotIn("FAIL docs", out)
        extra.pop("single")
        code, out, _ = self.good(runtime=self.runtime(**extra))
        self.assertEqual(code, 0, out)

    def test_credential_variable_set_in_the_environment_fails(self) -> None:
        with unittest.mock.patch.dict(os.environ, {"KUBE_TOKEN": SAMPLE_VALUE}):
            code, out, err = self.good()
        self.assertEqual(code, 1)
        self.assertIn("kubernetes: the credential variable KUBE_TOKEN is set", out)
        self.assertNotIn(SAMPLE_VALUE, out + err)

    def test_pretooluse_entry_without_a_blocking_failure_mode_fails(self) -> None:
        for change, needle in (
            (lambda hook: hook.pop("onFailure"), "no onFailure of block"),
            (lambda hook: hook.update(onFailure="allow"), "no onFailure of block"),
            (lambda hook: hook.pop("timeout"), "no timeout of at most 60"),
            (lambda hook: hook.update(timeout=61), "no timeout of at most 60"),
            (lambda hook: hook.update(timeout=True), "no timeout of at most 60"),
            (lambda hook: hook.update(timeout=0), "no timeout of at most 60"),
            (lambda hook: hook.update(timeout="30"), "no timeout of at most 60"),
        ):
            with self.subTest(needle=needle):
                settings = self.settings()
                change(settings["hooks"]["PreToolUse"][0]["hooks"][0])
                code, out, _ = self.verify(settings=settings)
                self.assertEqual(code, 1)
                self.assertIn(needle, out)

    def test_timeout_of_sixty_seconds_is_the_boundary(self) -> None:
        settings = self.settings()
        settings["hooks"]["PreToolUse"][0]["hooks"][0]["timeout"] = 60
        code, out, _ = self.verify(settings=settings)
        self.assertNotIn("no timeout", out)
        self.assertIn("differs from the output of config", out)
        self.assertEqual(code, 1)

    @staticmethod
    def host_runner(hook: dict, command: list[str] | None = None) -> str:
        """Apply the documented host rule to one hook of a generated entry."""
        words = command if command is not None else shlex.split(hook["command"])
        try:
            done = subprocess.run(
                words, input=b"", capture_output=True, timeout=hook["timeout"]
            )
            failed = done.returncode not in (0, 2)
            stopped = done.returncode == 2
        except (OSError, subprocess.TimeoutExpired):
            failed, stopped = True, False
        if stopped or (failed and hook.get("onFailure") == "block"):
            return "block"
        return "allow"

    def test_host_rule_blocks_a_hook_that_cannot_start_or_runs_past_timeout(
        self,
    ) -> None:
        settings = self.settings()
        entry = settings["hooks"]["PreToolUse"][0]["hooks"][0]
        self.assertEqual(entry["onFailure"], "block")
        missing = ["/nonexistent/interpreter", *shlex.split(entry["command"])[1:]]
        sleeper = [sys.executable, "-c", "import time; time.sleep(30)"]
        short = {**entry, "timeout": 1}
        for label, hook, words in (
            ("cannot start", entry, missing),
            ("past timeout", short, sleeper),
        ):
            with self.subTest(case=label):
                self.assertEqual(self.host_runner(hook, words), "block")
                bare = {k: v for k, v in hook.items() if k != "onFailure"}
                self.assertEqual(self.host_runner(bare, words), "allow")
                broken = copy.deepcopy(settings)
                broken["hooks"]["PreToolUse"][0]["hooks"][0].pop("onFailure")
                code, out, _ = self.verify(settings=broken)
                self.assertEqual(code, 1)
                self.assertIn("no onFailure of block", out)
        failing = [sys.executable, "-c", "raise SystemExit(7)"]
        self.assertEqual(self.host_runner(entry, failing), "block")
        self.assertEqual(self.host_runner({"timeout": 5}, failing), "allow")
        passing = [sys.executable, "-c", "pass"]
        self.assertEqual(self.host_runner(entry, passing), "allow")
        denying = [sys.executable, "-c", "raise SystemExit(2)"]
        self.assertEqual(self.host_runner({"timeout": 5}, denying), "block")

    def test_altered_missing_or_incomplete_entries_fail(self) -> None:
        settings = self.settings()
        settings["hooks"]["PreToolUse"][0]["hooks"][0]["command"] = "true"
        self.assertIn("differs from the output", self.verify(settings=settings)[1])
        for broken in (
            {},
            {"hooks": {"PreToolUse": "x"}},
            {"hooks": {"PreToolUse": 7}},
            {"hooks": {"PreToolUse": {"matcher": "x"}}},
            {"hooks": {"PreToolUse": [{}]}},
        ):
            code, out, _ = self.verify(settings=broken)
            self.assertEqual(code, 1)
            self.assertIn("the PreToolUse entry is missing", out)
        settings = self.settings()
        settings["hooks"]["PreToolUse"][0]["hooks"] = "x"
        self.assertIn("no onFailure of block", self.verify(settings=settings)[1])
        settings = self.settings()
        settings["permissions"]["deny"].remove("Bash(env:*)")
        self.assertIn("permissions.deny lacks", self.verify(settings=settings)[1])
        for shape in (7, "Bash(env:*)", {"a": 1}, [["Bash(env:*)"]], None):
            settings = self.settings()
            settings["permissions"]["deny"] = shape
            code, out, _ = self.verify(settings=settings)
            self.assertEqual(code, 1, shape)
            self.assertIn("permissions.deny lacks", out)
        settings = self.settings()
        del settings["permissions"]
        self.assertIn("permissions.deny lacks", self.verify(settings=settings)[1])

    def test_missing_settings_file_fails_when_servers_are_enabled(self) -> None:
        code, out, _ = self.verify(settings=None)
        self.assertEqual(code, 1)
        self.assertIn("the settings file is not given", out)

    def test_host_version_rules(self) -> None:
        cases = {
            None: "the host version is missing",
            "": "the host version is missing",
            "2.1.294": "below 2.1.295",
            "1.99.999": "below 2.1.295",
            "garbage": "cannot be parsed",
        }
        for host, needle in cases.items():
            with self.subTest(host=host):
                code, out, _ = self.good(host=host)
                self.assertEqual(code, 1)
                self.assertIn(needle, out)
        for host in ("2.1.295", "2.2.0", "3.0.0", "Claude Code 2.1.400 (build)"):
            self.assertEqual(self.good(host=host)[0], 0, host)

    def test_no_profile_enables_nothing_and_needs_no_settings(self) -> None:
        code, out, _ = self.verify(runtime={}, profile="none")
        self.assertEqual((code, out), (0, ""))
        code, out, _ = self.verify(
            runtime={"x": {"tools": ["get_resources", "list_resources"]}},
            profile="none",
        )
        self.assertEqual(code, 1)
        self.assertIn("FAIL x: an undeclared server", out)

    def test_argocd_in_core_mode_records_not_applicable(self) -> None:
        runtime = self.runtime()
        del runtime["argocd-rehearsal"]
        code, out, _ = self.good(runtime=runtime, extra=("--no-api-server",))
        self.assertEqual(code, 0, out)
        self.assertIn("NOT APPLICABLE (no API server): argocd-rehearsal", out)
        self.assertIn("PASS argocd-local", out)
        del runtime["argocd-local"]
        code, out, _ = self.good(runtime=runtime, extra=("--no-api-server",))
        self.assertEqual(code, 1)
        self.assertIn("argocd-local: the runtime reports no such server", out)

    def test_deferred_server_row_and_refusal(self) -> None:
        servers = copy.deepcopy(fixture_servers())
        cloudflare = server(servers, "cloudflare")
        cloudflare.clear()
        cloudflare.update(
            {"id": "cloudflare", "state": "deferred", "degrade_notes": "no image"}
        )
        contract = self.contract_file(servers)
        code, out, _ = self.verify(contract=contract, settings=self.settings())
        self.assertEqual(code, 0, out)
        self.assertIn("NOT APPLICABLE (no image): cloudflare", out)
        enabling = self.profile_file(
            [
                {
                    "id": "cloudflare",
                    "context": ["cloudflare-account"],
                    "credential_env": ["CLOUDFLARE_API_TOKEN_RO"],
                    "credential_path": "proxy",
                }
            ]
        )
        code, out, _ = self.verify(
            contract=contract, profile=enabling, settings={"hooks": {}}
        )
        self.assertEqual(code, 1)
        self.assertIn("FAIL cloudflare: a deferred server is enabled", out)
        self.assertNotIn("NOT APPLICABLE (no image)", out)

    def test_instance_of_a_server_the_contract_lacks_fails(self) -> None:
        only_kube = self.contract_file([server(fixture_servers(), "kubernetes")])
        code, out, _ = self.verify(contract=only_kube, settings={"hooks": {}})
        self.assertEqual(code, 1)
        self.assertIn("argocd-local: the server is not an active contract server", out)
        odd = self.profile_file(
            [
                {
                    "id": "argocd",
                    "context": ["weird"],
                    "credential_env": ["ARGOCD_AUTH_TOKEN"],
                    "credential_path": "proxy",
                }
            ]
        )
        code, out, _ = self.verify(profile=odd, settings={"hooks": {}})
        self.assertIn("argocd-weird: the server is not an active contract server", out)

    def test_an_invalid_contract_fails_verify_with_the_server_named(self) -> None:
        servers = copy.deepcopy(fixture_servers())
        server(servers, "kubernetes")["image"] = "registry.example.test/k:latest"
        server(servers, "argocd")["commit"] = "abc"
        code, out, _ = self.verify(contract=self.contract_file(servers))
        self.assertEqual(code, 1)
        self.assertIn("FAIL kubernetes.image", out)
        self.assertIn("FAIL argocd.commit", out)
        self.assertNotIn("PASS", out)

    def test_old_review_warns_and_still_passes(self) -> None:
        servers = copy.deepcopy(fixture_servers())
        server(servers, "argocd")["reviewed_on"] = "2026-12-12"
        server(servers, "kubernetes")["reviewed_on"] = "2027-03-01"
        server(servers, "cloudflare")["reviewed_on"] = "2027-03-01"
        server(servers, "kubernetes")["tools"].pop("top_pods")
        contract = self.contract_file(servers)
        servers.append({"id": "cloudflare", "state": "deferred", "degrade_notes": "x"})
        runtime = self.runtime()
        runtime["kubernetes-local"]["tools"].remove("top_pods")
        code, out, err = self.verify(
            runtime=runtime,
            contract=contract,
            settings=self.settings(),
            extra=("--max-age-days", "90", "--now", "2027-03-13"),
        )
        self.assertEqual(code, 0, out)
        self.assertIn("WARNING argocd: reviewed 91 days ago", err)
        self.assertNotIn("WARNING kubernetes", err)
        self.assertEqual(
            self.verify(
                runtime=runtime,
                contract=contract,
                settings=self.settings(),
                extra=("--max-age-days", "400", "--now", "2027-03-13"),
            )[2],
            "",
        )

    def test_deferred_entry_without_a_review_date_is_skipped_by_the_warning(
        self,
    ) -> None:
        servers = [
            {"id": "cloudflare", "state": "deferred", "degrade_notes": "no image"}
        ]
        code, _, err = self.verify(
            contract=self.contract_file(servers),
            profile="none",
            runtime={},
            extra=("--max-age-days", "1", "--now", "2030-01-01"),
        )
        self.assertEqual((code, err), (0, ""))

    def test_usage_errors_exit_two(self) -> None:
        self.assertEqual(self.good(extra=("--now", "yesterday"))[0], 2)
        report = Path(self.tmp, "runtime.json")
        report.write_text("[1]", encoding="utf-8")
        code, _, err = run(
            "verify",
            "--contract",
            str(CONTRACT),
            "--runtime",
            str(report),
            "--host-version",
            "2.1.295",
        )
        self.assertEqual(code, 2)
        self.assertIn("must be an object", err)
        code, _, _ = run(
            "verify",
            "--contract",
            str(CONTRACT),
            "--runtime",
            str(Path(self.tmp, "none.json")),
        )
        self.assertEqual(code, 2)
        code, out, _ = run(
            "verify", "--contract", str(CONTRACT), "--host-version", "2.1.295"
        )
        self.assertEqual((code, out), (0, ""))

    def availability(self, runtime: object, *extra: str) -> tuple[int, str, str]:
        report = write_json(self.tmp, "bound.json", runtime)
        return run(
            "availability", "--profile", self.profile, "--runtime", report, *extra
        )

    def test_unbound_credential_makes_the_server_unavailable(self) -> None:
        names = ("argocd-local", "argocd-rehearsal", "kubernetes-local")
        bound = {name: {"credential": "bound"} for name in names}
        code, out, _ = self.availability(bound)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["unavailable"], [])
        self.assertEqual(json.loads(out)["available"], sorted(names))
        unset = {**bound, "argocd-rehearsal": {"credential": "unset"}}
        unset["kubernetes-local"] = {}
        del unset["argocd-local"]
        code, out, _ = self.availability(unset)
        found = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(found["available"], [])
        reasons = {item["instance"]: item["reason"] for item in found["unavailable"]}
        self.assertEqual(sorted(reasons), sorted(names))
        self.assertIn("no such server", reasons["argocd-local"])
        self.assertIn("credential unset", reasons["argocd-rehearsal"])
        self.assertTrue(
            all(note.startswith("D21: ") for note in found["degrade_notes"])
        )
        self.assertEqual(len(found["degrade_notes"]), 3)

    def test_availability_skips_argocd_without_an_api_server(self) -> None:
        code, out, _ = self.availability({}, "--no-api-server")
        found = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(
            [item["instance"] for item in found["unavailable"]],
            ["argocd-local", "kubernetes-local"],
        )

    def test_availability_needs_an_object_report(self) -> None:
        code, _, err = self.availability([1])
        self.assertEqual(code, 2)
        self.assertIn("must be an object", err)

    def test_twenty_instance_verify_is_fast(self) -> None:
        started = time.monotonic()
        self.assertEqual(self.good()[0], 0)
        self.assertLess(time.monotonic() - started, 2.0)


REAL_CONTRACT = PLUGIN / "contract" / "mcp-servers.yml"
ARGOCD_READ = (
    "get_application",
    "get_application_events",
    "get_application_managed_resources",
    "get_application_resource_tree",
    "get_application_workload_logs",
    "get_appproject",
    "get_resource_actions",
    "get_resource_events",
    "get_resources",
    "list_applications",
    "list_clusters",
)
ARGOCD_WRITE = (
    "create_application",
    "delete_application",
    "run_resource_action",
    "sync_application",
    "update_application",
)


ARGOCD_URLS = {
    "local": "http://argocd.k3d.test:8080",
    "rehearsal": "https://argocd.rehearsal.example.test",
    "main": "https://argocd.main.example.test",
}


class ArgocdPinTests(TempCase):
    """The shipped entry of the Argo CD server (Story 8.31, X-25)."""

    def setUp(self) -> None:
        super().setUp()
        self.entry = next(
            e for e in mcp_guard.load_servers(REAL_CONTRACT) if e["id"] == "argocd"
        )
        self.contract = {"argocd": self.entry}

    def decide(self, instance: str, tool: str, args=None) -> mcp_guard.Decision:
        return mcp_guard.decide(self.contract, instance, tool, args or {})

    def profile(self) -> str:
        servers = [
            {
                "id": "argocd",
                "context": ["local", "rehearsal", "main"],
                "credential_env": ["ARGOCD_API_TOKEN"],
                "credential_path": "proxy",
                "endpoint": dict(ARGOCD_URLS),
            }
        ]
        return self.profile_file(servers, contexts={"local": ["k3d-*"]})

    def test_shipped_contract_validates(self) -> None:
        code, out, err = run("validate", "--contract", str(REAL_CONTRACT))
        self.assertEqual((code, out, err), (0, "VALID\n", ""))
        self.assertEqual(mcp_guard.validate_contract([self.entry]), [])

    def test_pins_licence_and_credential_path(self) -> None:
        entry = self.entry
        self.assertRegex(entry["commit"], r"[0-9a-f]{40}\Z")
        self.assertRegex(entry["image"], r"@sha256:[0-9a-f]{64}$")
        self.assertIn(entry["licence"], mcp_guard.LICENCE_ALLOW)
        self.assertEqual(
            (entry["state"], entry["credential_path"]), ("active", "proxy")
        )
        self.assertEqual(entry["deny_args"], [{"arg": "kind", "deny": ["Secret"]}])

    def test_every_tool_is_classified(self) -> None:
        self.assertEqual(tools_of(self.entry, "read"), sorted(ARGOCD_READ))
        self.assertEqual(tools_of(self.entry, "write"), sorted(ARGOCD_WRITE))
        for name, spec in self.entry["tools"].items():
            expected = ["local"] if spec["class"] == "write" else TARGETS_OF["argocd"]
            self.assertEqual(list(spec["targets"]), list(expected), name)

    def test_whole_table_over_each_instance(self) -> None:
        for target in TARGETS_OF["argocd"]:
            instance = mcp_guard.instance_name("argocd", target)
            for tool in ARGOCD_READ:
                result = self.decide(instance, tool)
                self.assertTrue(result.allowed, (instance, tool, result.reason))
            for tool in ARGOCD_WRITE:
                result = self.decide(instance, tool, {"namespace": "test"})
                self.assertEqual(result.allowed, target == "local", (instance, tool))

    def test_secret_kind_and_unknown_tools_are_denied(self) -> None:
        result = self.decide("argocd-main", "get_application_managed_resources")
        self.assertTrue(result.allowed)
        for kind in ("Secret", "secret"):
            result = self.decide("argocd-main", "get_application", {"kind": kind})
            self.assertFalse(result.allowed, kind)
        for tool in ("rollback_application", "format_disk"):
            result = self.decide("argocd-local", tool)
            self.assertFalse(result.allowed, tool)

    def test_launch_is_read_only_on_shared_instances_only(self) -> None:
        code, out, _ = run(
            "config",
            "--contract",
            str(REAL_CONTRACT),
            "--profile",
            self.profile(),
            "--python",
            sys.executable,
            "--plugin-root",
            "/opt/plugin",
            "--hash-list",
            "/etc/h/sums",
        )
        self.assertEqual(code, 0)
        servers = json.loads(out)["mcp_json"]["mcpServers"]
        self.assertEqual(
            list(servers), ["argocd-local", "argocd-main", "argocd-rehearsal"]
        )
        for name in ("argocd-main", "argocd-rehearsal"):
            args = servers[name]["args"]
            self.assertEqual(
                args,
                ["run", "--rm", "-i", "-e", "ARGOCD_API_TOKEN=held-by-network-proxy"]
                + ["-e", f"ARGOCD_BASE_URL={ARGOCD_URLS[name.split('-')[1]]}"]
                + ["-e", "MCP_READ_ONLY=true", self.entry["image"], "stdio"],
            )
        local = servers["argocd-local"]["args"]
        self.assertNotIn("MCP_READ_ONLY=true", local)
        self.assertEqual(local[-2:], [self.entry["image"], "stdio"])
        self.assertNotIn("-v", servers["argocd-main"]["args"])

    def instance_args(self, profile: str) -> dict[str, list[str]]:
        code, out, err = run(
            "config",
            "--contract",
            str(REAL_CONTRACT),
            "--profile",
            profile,
            "--python",
            sys.executable,
            "--plugin-root",
            "/opt/plugin",
            "--hash-list",
            "/etc/h/sums",
        )
        self.assertEqual(code, 0, err)
        return {
            n: s["args"] for n, s in json.loads(out)["mcp_json"]["mcpServers"].items()
        }

    def test_each_instance_talks_to_its_own_target(self) -> None:
        args = self.instance_args(self.profile())
        urls = {}
        for name, words in args.items():
            found = [w for w in words if w.startswith("ARGOCD_BASE_URL=")]
            self.assertEqual(len(found), 1, name)
            urls[name] = found[0]
        self.assertEqual(len(set(urls.values())), 3)
        self.assertEqual(
            urls["argocd-local"], f"ARGOCD_BASE_URL={ARGOCD_URLS['local']}"
        )
        for words in args.values():
            self.assertFalse(
                [
                    w
                    for w in words
                    if "ARGOCD_API_TOKEN=" in w and mcp_guard.PROXY_PLACEHOLDER not in w
                ]
            )

    def test_a_declared_target_with_no_url_is_refused(self) -> None:
        for missing in ARGOCD_URLS:
            urls = {k: v for k, v in ARGOCD_URLS.items() if k != missing}
            servers = [
                {
                    "id": "argocd",
                    "context": ["local", "rehearsal", "main"],
                    "credential_env": ["ARGOCD_API_TOKEN"],
                    "endpoint": urls,
                }
            ]
            profile = self.profile_file(servers, contexts={"local": ["k3d-*"]})
            code, _, err = run(
                "config",
                "--contract",
                str(REAL_CONTRACT),
                "--profile",
                profile,
                "--python",
                sys.executable,
                "--plugin-root",
                "/opt/plugin",
                "--hash-list",
                "/etc/h/sums",
            )
            self.assertEqual(code, 2, missing)
            self.assertIn(f"endpoint URL for the target {missing}", err)

    def test_malformed_endpoint_declaration_is_refused(self) -> None:
        for bad in ("https://a.test", {"main": 3}):
            servers = [{"id": "argocd", "context": ["main"], "endpoint": bad}]
            with self.assertRaises(mcp_guard.GuardError):
                mcp_guard.load_profile_mcp(self.profile_file(servers))
        declaration = {"id": "argocd", "context": ["main"], "endpoint": {3: "u"}}
        self.assertFalse(mcp_guard._declarations_ok([declaration]))

    def test_base_url_argument_is_denied_on_every_instance_and_tool(self) -> None:
        for target in TARGETS_OF["argocd"]:
            instance = mcp_guard.instance_name("argocd", target)
            for tool in (*ARGOCD_READ, *ARGOCD_WRITE):
                for name in ("argocdBaseUrl", "argocdbaseurl"):
                    for value in (ARGOCD_URLS["main"], ARGOCD_URLS[target], ""):
                        result = self.decide(instance, tool, {name: value})
                        self.assertFalse(result.allowed, (instance, tool, value))
        nested = self.decide(
            "argocd-main", "get_application", {"a": {"argocdBaseUrl": "x"}}
        )
        self.assertFalse(nested.allowed)

    def application_body(self) -> dict:
        return {
            "application": {
                "metadata": {"name": "demo"},
                "spec": {
                    "project": "default",
                    "source": {"repoURL": "https://git.example.test/r.git"},
                    "destination": {
                        "server": "https://kubernetes.default.svc",
                        "namespace": "demo",
                    },
                },
            }
        }

    def test_server_argument_naming_another_target_is_still_denied(self) -> None:
        cases = [
            ("argocd-rehearsal", {"server": "main"}),
            ("argocd-local", {"server": "argocd.example.test"}),
            ("argocd-main", {"server": "argocd.example.test"}),
            ("argocd-main", {"a": {"server": "https://kubernetes.default.svc.x"}}),
        ]
        for instance, args in cases:
            with self.subTest(instance=instance, args=args):
                result = self.decide(instance, "get_application", args)
                self.assertFalse(result.allowed)

    def test_server_argument_naming_another_target_is_denied_by_name(self) -> None:
        result = self.decide("argocd-rehearsal", "get_application", {"server": "main"})
        self.assertIn("names another target", result.reason)

    def test_in_cluster_server_is_read_as_the_own_target(self) -> None:
        for value in (
            "https://kubernetes.default.svc",
            "https://kubernetes.default.svc/",
            " In-Cluster ",
        ):
            for target in ("local", "rehearsal", "main"):
                args = {"server": value, "nested": [{"Server": value}]}
                result = self.decide(f"argocd-{target}", "get_application", args)
                self.assertTrue(result.allowed, (value, target))
        other = self.decide(
            "kubernetes-main",
            "get_resources",
            {"server": "https://kubernetes.default.svc"},
        )
        self.assertFalse(other.allowed)

    def test_a_normal_application_body_is_allowed_on_local_only(self) -> None:
        for tool in ("create_application", "update_application"):
            body = self.application_body()
            self.assertTrue(self.decide("argocd-local", tool, body).allowed, tool)
            for target in ("rehearsal", "main"):
                result = self.decide(f"argocd-{target}", tool, body)
                self.assertFalse(result.allowed, (tool, target))
                self.assertIn("local only", result.reason)

    def test_every_instance_gets_a_placeholder_and_never_a_token_value(self) -> None:
        self.assertEqual(self.entry["credential_placeholder_env"], "ARGOCD_API_TOKEN")
        args = self.instance_args(self.profile())
        self.assertIn(
            f"ARGOCD_API_TOKEN={mcp_guard.PROXY_PLACEHOLDER}", args["argocd-local"]
        )
        for name, words in args.items():
            self.assertFalse([w for w in words if "_LOCAL" in w or "${ARGO" in w], name)
        for name in ("argocd-rehearsal", "argocd-main"):
            placeholder = f"ARGOCD_API_TOKEN={mcp_guard.PROXY_PLACEHOLDER}"
            self.assertEqual(args[name].count(placeholder), 1, name)
            self.assertNotIn("ARGOCD_API_TOKEN", args[name])
            self.assertFalse([w for w in args[name] if "PLACEHOLDER" in w], name)

    def test_a_bare_credential_name_equal_to_the_placeholder_is_not_repeated(
        self,
    ) -> None:
        server = {
            "id": "argocd",
            "credential_env": ["ARGOCD_API_TOKEN", "OTHER_NAME"],
            "endpoint": ARGOCD_URLS,
        }
        words = mcp_guard._launch(self.entry, "main", server)["args"]
        self.assertNotIn("ARGOCD_API_TOKEN", words)
        self.assertIn("OTHER_NAME", words)
        self.assertIn(f"ARGOCD_API_TOKEN={mcp_guard.PROXY_PLACEHOLDER}", words)

    def test_local_instance_reaches_the_host_and_shared_ones_do_not(self) -> None:
        args = self.instance_args(self.profile())
        local = args["argocd-local"]
        index = local.index("--add-host")
        self.assertEqual(local[index + 1], "host.docker.internal:host-gateway")
        for name in ("argocd-rehearsal", "argocd-main"):
            self.assertNotIn("--add-host", args[name])
            self.assertNotIn("host", args[name])

    def test_loopback_local_endpoint_is_refused_at_launch(self) -> None:
        for url in (
            "http://localhost:8080",
            "http://127.0.0.1:8080",
            "http://argocd.localhost",
        ):
            server = {"id": "argocd", "endpoint": {**ARGOCD_URLS, "local": url}}
            with self.assertRaises(mcp_guard.GuardError, msg=url) as caught:
                mcp_guard._launch(self.entry, "local", server)
            self.assertIn("host.docker.internal", str(caught.exception))
        gateway = {"local": "http://host.docker.internal:8080"}
        server = {"id": "argocd", "endpoint": {**ARGOCD_URLS, **gateway}}
        args = mcp_guard._launch(self.entry, "local", server)["args"]
        self.assertIn("ARGOCD_BASE_URL=http://host.docker.internal:8080", args)

    def test_launch_applies_the_endpoint_rule_of_the_profile(self) -> None:
        bad = {
            "rehearsal": "http://argocd.rehearsal.example.test",
            "main": "https://a.test/${ARGOCD_API_TOKEN}",
            "local": "http://127.999.0.1",
        }
        for target, url in bad.items():
            server = {"id": "argocd", "endpoint": {**ARGOCD_URLS, target: url}}
            with self.assertRaises(mcp_guard.GuardError, msg=url) as caught:
                mcp_guard._launch(self.entry, target, server)
            self.assertIn("is refused", str(caught.exception))

    def test_destination_name_is_a_target(self) -> None:
        def body(name: str) -> dict:
            return {"application": {"spec": {"destination": {"name": name}}}}

        for value in ("acme-main", "main", "rehearsal", "elsewhere"):
            result = self.decide("argocd-local", "create_application", body(value))
            self.assertFalse(result.allowed, value)
            self.assertIn("destination.name", result.reason)
        for value in ("in-cluster", "k3d-dev", "local"):
            result = self.decide("argocd-local", "create_application", body(value))
            self.assertTrue(result.allowed, value)
        listed = {"items": [{"destination": {"name": "main", "x": 1}}, {"a": 1}]}
        self.assertFalse(
            self.decide("argocd-local", "sync_application", listed).allowed
        )
        plain = {"metadata": {"name": "main"}, "destination": "main"}
        self.assertTrue(self.decide("argocd-local", "sync_application", plain).allowed)
        own = self.decide("argocd-main", "get_application", body("main"))
        self.assertTrue(own.allowed)

    def test_credential_placeholder_env_is_validated(self) -> None:
        for value in ("argocd_token", "", 3):
            entry = copy.deepcopy(self.entry)
            entry["credential_placeholder_env"] = value
            keys = [name for name, _ in mcp_guard.validate_contract([entry])]
            self.assertEqual(keys, ["argocd.credential_placeholder_env"], value)

    def test_read_roles_in_the_credential_comment_cover_every_read_tool(self) -> None:
        text = REAL_CONTRACT.read_text(encoding="utf-8")
        for resource in ("applications", "projects", "logs", "clusters"):
            self.assertIn(f"`{resource}`", text)

    def test_readonly_env_cannot_be_a_credential(self) -> None:
        entry = copy.deepcopy(self.entry)
        entry["readonly_env"] = "ARGOCD_API_TOKEN=x"
        keys = [name for name, _ in mcp_guard.validate_contract([entry])]
        self.assertEqual(keys, ["argocd.readonly_env"])
        entry["readonly_env"] = "MCP_READ_ONLY=true"
        server = {
            "id": "argocd",
            "credential_env": ["MCP_READ_ONLY"],
            "endpoint": ARGOCD_URLS,
        }
        with self.assertRaises(mcp_guard.GuardError):
            mcp_guard._launch(entry, "main", server)

    def test_endpoint_env_is_validated(self) -> None:
        for value in ("argocd_base_url", "", 3, "A-B"):
            entry = copy.deepcopy(self.entry)
            entry["endpoint_env"] = value
            keys = [name for name, _ in mcp_guard.validate_contract([entry])]
            self.assertEqual(keys, ["argocd.endpoint_env"], value)

    def test_readonly_flag_skips_local_like_readonly_env(self) -> None:
        entry = copy.deepcopy(self.entry)
        entry["readonly_flag"] = "--read-only"
        server = {"id": "argocd", "endpoint": ARGOCD_URLS}
        self.assertNotIn(
            "--read-only", mcp_guard._launch(entry, "local", server)["args"]
        )
        self.assertIn("--read-only", mcp_guard._launch(entry, "main", server)["args"])

    def test_core_mode_with_no_api_server_records_not_applicable(self) -> None:
        profile = self.profile()
        options = ["--python", sys.executable, "--plugin-root", "/opt/plugin"]
        options += ["--hash-list", "/etc/h/sums"]
        code, out, _ = run(
            "config", "--contract", str(REAL_CONTRACT), "--profile", profile, *options
        )
        settings = write_json(self.tmp, "s.json", json.loads(out)["settings_local"])
        digest = self.entry["image"].split("@", 1)[1]
        report = {
            "argocd-local": {"digest": digest, "tools": sorted(self.entry["tools"])}
        }
        code, out, _ = run(
            "verify",
            "--contract",
            str(REAL_CONTRACT),
            "--profile",
            profile,
            *options,
            "--runtime",
            write_json(self.tmp, "r.json", report),
            "--settings",
            settings,
            "--host-version",
            "2.1.295",
            "--no-api-server",
        )
        self.assertEqual(code, 0, out)
        for name in ("argocd-main", "argocd-rehearsal"):
            self.assertIn(f"NOT APPLICABLE (no API server): {name}", out)
        self.assertIn("PASS argocd-local", out)

    def test_launch_keys_are_validated(self) -> None:
        for key, value in (
            ("readonly_env", "MCP_READ_ONLY"),
            ("readonly_env", "mcp_read_only=true"),
            ("readonly_env", ["x"]),
            ("launch_args", []),
            ("launch_args", "stdio"),
            ("launch_args", ["--x"]),
            ("launch_args", [1]),
        ):
            entry = copy.deepcopy(self.entry)
            entry[key] = value
            keys = [name for name, _ in mcp_guard.validate_contract([entry])]
            self.assertEqual(keys, [f"argocd.{key}"], (key, value))
        entry = copy.deepcopy(self.entry)
        del entry["readonly_env"], entry["launch_args"]
        self.assertEqual(mcp_guard.validate_contract([entry]), [])


KUBERNETES_READ = (
    "api_resources_list",
    "configuration_contexts_list",
    "configuration_view",
    "events_list",
    "namespaces_list",
    "nodes_log",
    "nodes_stats_summary",
    "nodes_top",
    "pods_get",
    "pods_list",
    "pods_list_in_namespace",
    "pods_log",
    "pods_top",
    "projects_list",
    "resources_get",
    "resources_list",
    "targets_list",
)
KUBERNETES_WRITE = (
    "pods_delete",
    "pods_exec",
    "pods_run",
    "resources_create_or_update",
    "resources_delete",
    "resources_scale",
)
# The one read tool that prints the kubeconfig: it exists on -local only.
KUBERNETES_LOCAL_ONLY_READ = ("configuration_view",)


class KubernetesPinTests(TempCase):
    """The shipped entry of the Kubernetes server (Story 8.32, X-26)."""

    def setUp(self) -> None:
        super().setUp()
        self.entry = next(
            e for e in mcp_guard.load_servers(REAL_CONTRACT) if e["id"] == "kubernetes"
        )
        self.contract = {"kubernetes": self.entry}

    def decide(self, instance: str, tool: str, args=None) -> mcp_guard.Decision:
        return mcp_guard.decide(self.contract, instance, tool, args or {})

    def test_shipped_contract_validates(self) -> None:
        code, out, err = run("validate", "--contract", str(REAL_CONTRACT))
        self.assertEqual((code, out, err), (0, "VALID\n", ""))
        self.assertEqual(mcp_guard.validate_contract([self.entry]), [])

    def test_pins_licence_and_credential_path(self) -> None:
        entry = self.entry
        self.assertRegex(entry["commit"], r"[0-9a-f]{40}\Z")
        self.assertRegex(entry["image"], r"@sha256:[0-9a-f]{64}$")
        self.assertIn(entry["licence"], mcp_guard.LICENCE_ALLOW)
        self.assertEqual(
            (entry["state"], entry["credential_path"]), ("active", "proxy")
        )
        self.assertEqual(entry["deny_args"], [{"arg": "kind", "deny": ["Secret"]}])
        self.assertNotIn("readonly_flag", entry)
        self.assertEqual(entry["config_flag"], "--config")
        self.assertEqual(entry["readonly_toml"], "read_only = true")
        self.assertIs(entry["kubeconfig_file"], True)

    def test_every_tool_is_classified(self) -> None:
        self.assertEqual(tools_of(self.entry, "read"), sorted(KUBERNETES_READ))
        self.assertEqual(tools_of(self.entry, "write"), sorted(KUBERNETES_WRITE))
        for name, spec in self.entry["tools"].items():
            if spec["class"] == "write" or name in KUBERNETES_LOCAL_ONLY_READ:
                expected = ["local"]
            else:
                expected = TARGETS_OF["kubernetes"]
            self.assertEqual(list(spec["targets"]), list(expected), name)

    def test_whole_table_over_each_instance(self) -> None:
        for target in TARGETS_OF["kubernetes"]:
            instance = mcp_guard.instance_name("kubernetes", target)
            for tool in KUBERNETES_READ:
                result = self.decide(instance, tool, {"namespace": "demo"})
                expected = target == "local" or tool not in KUBERNETES_LOCAL_ONLY_READ
                self.assertEqual(result.allowed, expected, (instance, tool))
            for tool in KUBERNETES_WRITE:
                result = self.decide(instance, tool, {"namespace": "demo"})
                self.assertEqual(result.allowed, target == "local", (instance, tool))

    def test_write_tools_are_denied_for_shared_namespaces_and_targets(self) -> None:
        for tool in KUBERNETES_WRITE:
            for instance in ("kubernetes-main", "kubernetes-rehearsal"):
                for namespace in ("test", "prod"):
                    result = self.decide(instance, tool, {"namespace": namespace})
                    self.assertFalse(result.allowed, (instance, tool, namespace))
            result = self.decide("kubernetes-local", tool, {"context": "main"})
            self.assertFalse(result.allowed, tool)

    def test_read_of_the_kind_secret_is_denied_everywhere(self) -> None:
        for target in TARGETS_OF["kubernetes"]:
            instance = mcp_guard.instance_name("kubernetes", target)
            for tool in ("resources_get", "resources_list"):
                for kind in ("Secret", "secret", "SECRET"):
                    args = {"apiVersion": "v1", "kind": kind, "name": "x"}
                    result = self.decide(instance, tool, args)
                    self.assertFalse(result.allowed, (instance, tool, kind))
                allowed = self.decide(
                    instance, tool, {"apiVersion": "v1", "kind": "Pod"}
                )
                self.assertTrue(allowed.allowed, (instance, tool))
        nested = self.decide(
            "kubernetes-main", "resources_list", {"a": {"kind": "Secret"}}
        )
        self.assertFalse(nested.allowed)

    def test_unknown_and_other_toolset_tools_are_denied(self) -> None:
        for tool in (
            "helm_install",
            "vm_create",
            "kcp_workspaces_list",
            "apply_manifest",
        ):
            for instance in ("kubernetes-local", "kubernetes-main"):
                self.assertFalse(self.decide(instance, tool).allowed, (instance, tool))
        self.assertFalse(self.decide("kubernetes-prod", "pods_list").allowed)

    def test_context_argument_must_name_the_instance_target(self) -> None:
        self.assertFalse(
            self.decide(
                "kubernetes-main", "pods_list", {"context": "rehearsal"}
            ).allowed
        )
        self.assertTrue(
            self.decide("kubernetes-main", "pods_list", {"context": "main"}).allowed
        )

    URLS = {
        "local": "http://k3d.k3d.test:6443",
        "rehearsal": "https://k8s.rehearsal.example.test:6443",
        "main": "https://k8s.main.example.test:6443",
    }

    def profile(self, endpoint: dict | None = None) -> str:
        servers = [
            {
                "id": "kubernetes",
                "context": ["local", "rehearsal", "main"],
                "credential_env": ["KUBE_TOKEN"],
                "credential_path": "proxy",
                "endpoint": endpoint if endpoint is not None else dict(self.URLS),
            }
        ]
        return self.profile_file(servers, contexts={"local": ["k3d-*"]})

    def config(self, profile: str) -> tuple[int, str, str]:
        return run(
            "config",
            "--contract",
            str(REAL_CONTRACT),
            "--profile",
            profile,
            "--python",
            sys.executable,
            "--plugin-root",
            "/opt/plugin",
            "--hash-list",
            "/etc/h/sums",
        )

    def test_launch_is_read_only_through_a_config_file_on_shared_instances(
        self,
    ) -> None:
        code, out, err = self.config(self.profile())
        self.assertEqual(code, 0, err)
        document = json.loads(out)
        servers = document["mcp_json"]["mcpServers"]
        self.assertEqual(
            list(servers),
            ["kubernetes-local", "kubernetes-main", "kubernetes-rehearsal"],
        )
        for target in ("main", "rehearsal"):
            name = f"kubernetes-{target}"
            mount = f"${{CLAUDE_PROJECT_DIR}}/target/do-sdlc/mcp/{name}:/etc/mcp:ro"
            self.assertEqual(
                servers[name]["args"],
                ["run", "--rm", "-i", "-e", "KUBE_TOKEN=held-by-network-proxy"]
                + [
                    "-v",
                    mount,
                    self.entry["image"],
                    "--config",
                    "/etc/mcp/config.toml",
                ],
            )
            self.assertNotIn("--read-only", servers[name]["args"])
        local = servers["kubernetes-local"]["args"]
        self.assertNotIn("--config", local)
        self.assertNotIn("--read-only", local)
        self.assertIn("KUBECONFIG=/kubeconfig", local)
        # The image default config sets a port and would serve HTTP: -local clears it.
        self.assertEqual(local.count("MCP_CONFIG_PATH="), 1)
        self.assertEqual(local[local.index("MCP_CONFIG_PATH=") - 1], "-e")
        for name in ("kubernetes-main", "kubernetes-rehearsal"):
            self.assertNotIn("MCP_CONFIG_PATH=", servers[name]["args"])
        self.assertEqual(local[-1], self.entry["image"])
        for words in (s["args"] for s in servers.values()):
            self.assertEqual(
                [w for w in words if w.startswith("KUBE_TOKEN=")],
                ["KUBE_TOKEN=held-by-network-proxy"],
            )

    def test_the_contract_clears_the_image_default_config_on_local(self) -> None:
        self.assertEqual(self.entry["default_config_env"], "MCP_CONFIG_PATH")
        server = {"id": "kubernetes", "endpoint": self.URLS}
        local = mcp_guard._env_args(self.entry, "local", server)
        self.assertEqual(local[-2:], ["-e", "MCP_CONFIG_PATH="])
        plain = copy.deepcopy(self.entry)
        del plain["default_config_env"]
        self.assertNotIn(
            "MCP_CONFIG_PATH=", mcp_guard._env_args(plain, "local", server)
        )

    def test_a_bad_default_config_variable_is_a_violation(self) -> None:
        def mutate(entry: dict) -> None:
            entry["default_config_env"] = "not a name"

        keys = [key for key, _ in self.findings_of(mutate)]
        self.assertEqual(keys, ["kubernetes.default_config_env"])

    def test_a_manifest_that_only_names_a_secret_field_is_allowed(self) -> None:
        manifest = (
            "apiVersion: apps/v1\nkind: Deployment\nspec:\n  template:\n    spec:\n"
            "      imagePullSecrets:\n        - name: reg\n      containers:\n"
            "        - env:\n            - valueFrom:\n                secretKeyRef:\n"
            "                  name: a\n"
        )
        result = self.decide(
            "kubernetes-local", "resources_create_or_update", {"resource": manifest}
        )
        self.assertTrue(result.allowed, result.reason)

    def test_a_manifest_of_the_kind_secret_is_denied(self) -> None:
        for manifest in (
            "apiVersion: v1\nkind: Secret\nmetadata: {name: a}\n",
            "kind: ConfigMap\n---\nkind: 'secret'\n",
            '{"apiVersion": "v1", "kind": "Secret"}',
            "items:\n  - kind: Secret\n",
        ):
            result = self.decide(
                "kubernetes-local", "resources_create_or_update", {"resource": manifest}
            )
            self.assertFalse(result.allowed, manifest)

    def test_a_manifest_that_hides_the_kind_secret_is_denied(self) -> None:
        for manifest in (
            "kind: ConfigMap\n---\napiVersion: v1\nkind: >-\n  Secret\n",
            'kind: ConfigMap\n---\nkind: "Secr\\x65t"\n',
            'kind: ConfigMap\n---\nkind: "Secr\\u0065t"\n',
            "kind: ConfigMap\n---\nkind:\nmetadata: {name: a}\n",
            "kind: ConfigMap\n---\nkind: *alias\n",
            "kind: ConfigMap\n---\nkind: Secret # note\n",
            "kind: Secret",
            "kind: Secret  \n",
            "kind: ConfigMap\nmetadata: {kind: Secret}\n",
            "kind: ConfigMap\n---\n? kind\n: Secret\n",
            "kind: ConfigMap\n---\n- ? kind\n  : Secret\n",
        ):
            result = self.decide(
                "kubernetes-local", "resources_create_or_update", {"resource": manifest}
            )
            self.assertFalse(result.allowed, manifest)

    def test_a_multi_document_manifest_without_a_secret_is_allowed(self) -> None:
        manifest = "kind: ConfigMap\n---\nkind: 'Service' # note\n"
        result = self.decide(
            "kubernetes-local", "resources_create_or_update", {"resource": manifest}
        )
        self.assertTrue(result.allowed, result.reason)

    def test_a_resource_argument_without_a_kind_field_keeps_the_text_rule(
        self,
    ) -> None:
        for value in ("secrets", "Secret"):
            result = self.decide(
                "kubernetes-local", "resources_create_or_update", {"resource": value}
            )
            self.assertFalse(result.allowed, value)

    def test_shared_instances_get_a_read_only_config_and_a_kubeconfig(self) -> None:
        files = json.loads(self.config(self.profile())[1])["files"]
        base = "target/do-sdlc/mcp"
        self.assertEqual(
            list(files),
            [
                f"{base}/kubernetes-main/config.toml",
                f"{base}/kubernetes-main/kubeconfig.yaml",
                f"{base}/kubernetes-rehearsal/config.toml",
                f"{base}/kubernetes-rehearsal/kubeconfig.yaml",
            ],
        )
        for target in ("main", "rehearsal"):
            name = f"{base}/kubernetes-{target}"
            self.assertEqual(
                files[f"{name}/config.toml"],
                'read_only = true\nkubeconfig = "/etc/mcp/kubeconfig.yaml"\n'
                '[[denied_resources]]\ngroup = ""\nversion = "v1"\nkind = "Secret"\n',
            )
            text = files[f"{name}/kubeconfig.yaml"]
            self.assertIn(f'server: "{self.URLS[target]}"', text)
            self.assertIn('token: "held-by-network-proxy"', text)
            self.assertIn(f'current-context: "{target}"', text)
            self.assertNotIn(self.URLS["local"], text)

    def test_a_kubeconfig_instance_forwards_no_credential_name(self) -> None:
        entry = copy.deepcopy(self.entry)
        server = {
            "id": "kubernetes",
            "endpoint": self.URLS,
            "credential_env": ["KUBE_TOKEN", "KUBE_SERVER"],
        }
        shared = mcp_guard._env_args(entry, "main", server)
        self.assertEqual(shared[:2], ["-e", "KUBE_TOKEN=held-by-network-proxy"])
        self.assertNotIn("KUBE_SERVER", shared)
        del entry["kubeconfig_file"]
        self.assertIn("KUBE_SERVER", mcp_guard._env_args(entry, "main", server))

    def test_a_shared_instance_needs_an_endpoint_and_local_does_not(self) -> None:
        shared = {k: v for k, v in self.URLS.items() if k != "local"}
        self.assertEqual(self.config(self.profile(shared))[0], 0)
        for missing in ("main", "rehearsal"):
            urls = {k: v for k, v in self.URLS.items() if k != missing}
            code, _, err = self.config(self.profile(urls))
            self.assertEqual(code, 2, missing)
            self.assertIn("kubernetes", err)

    def test_the_config_files_hold_no_credential_value(self) -> None:
        with unittest.mock.patch.dict(os.environ, {"KUBE_TOKEN": SAMPLE_VALUE}):
            out = self.config(self.profile())[1]
        document = json.loads(out)
        text = json.dumps(document["files"])
        self.assertNotIn(SAMPLE_VALUE, text)
        self.assertEqual(text.count("held-by-network-proxy"), 2)

    def test_verify_compares_the_generated_files_with_config(self) -> None:
        files = json.loads(self.config(self.profile())[1])["files"]
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(mcp_guard._file_failures(None, files), [])
            self.assertEqual(
                len(mcp_guard._file_failures(tmp, files)), len(files), "all missing"
            )
            for rel, text in files.items():
                target = Path(tmp) / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text, encoding="utf-8")
            self.assertEqual(mcp_guard._file_failures(tmp, files), [])
            edited = next(iter(sorted(files)))
            (Path(tmp) / edited).write_text("read_only = false\n", encoding="utf-8")
            failures = mcp_guard._file_failures(tmp, files)
            self.assertEqual(len(failures), 1)
            self.assertIn(
                f"{edited}: differs from the file that config prints", failures[0]
            )

    def test_reviewed_by_is_a_required_text_key(self) -> None:
        servers = copy.deepcopy(mcp_guard.load_servers(str(REAL_CONTRACT)))
        for entry in servers:
            if entry["id"] == "kubernetes":
                entry["reviewed_by"] = ""
        keys = [key for key, _ in mcp_guard.validate_contract(servers)]
        self.assertEqual(keys, ["kubernetes.reviewed_by"])
        for entry in servers:
            entry.pop("reviewed_by", None)
        keys = [key for key, _ in mcp_guard.validate_contract(servers)]
        self.assertIn("argocd.reviewed_by", keys)

    def test_config_keys_are_validated(self) -> None:
        def mutate(entry: dict) -> None:
            entry["readonly_toml"] = "read_only = false"
            entry["kubeconfig_file"] = "yes"
            entry["config_flag"] = "config"

        keys = [key for key, _ in self.findings_of(mutate)]
        self.assertEqual(
            sorted(keys),
            [
                "kubernetes.config_flag",
                "kubernetes.kubeconfig_file",
                "kubernetes.readonly_toml",
            ],
        )

    def test_a_config_file_key_needs_the_config_flag(self) -> None:
        def mutate(entry: dict) -> None:
            del entry["config_flag"]

        keys = [key for key, _ in self.findings_of(mutate)]
        self.assertEqual(keys, ["kubernetes.config_flag"])

    def test_each_config_file_key_works_alone(self) -> None:
        base = {"id": "kubernetes", "endpoint": self.URLS}
        only_toml = {**self.entry}
        del only_toml["kubeconfig_file"]
        files = mcp_guard._instance_files(only_toml, base, "main")
        self.assertEqual(
            list(files.values()),
            [
                "read_only = true\n"
                '[[denied_resources]]\ngroup = ""\nversion = "v1"\nkind = "Secret"\n'
            ],
        )
        only_kube = {**self.entry}
        del only_kube["readonly_toml"]
        files = mcp_guard._instance_files(only_kube, base, "main")
        self.assertEqual(
            files["target/do-sdlc/mcp/kubernetes-main/config.toml"],
            'kubeconfig = "/etc/mcp/kubeconfig.yaml"\n'
            '[[denied_resources]]\ngroup = ""\nversion = "v1"\nkind = "Secret"\n',
        )
        self.assertEqual(mcp_guard._instance_files(self.entry, base, "local"), {})

    def findings_of(self, mutate) -> list:
        entry = copy.deepcopy(self.entry)
        mutate(entry)
        return mcp_guard.validate_contract([entry])

    def test_hook_denies_a_secret_read_and_a_shared_write(self) -> None:
        for instance, tool, args in (
            ("kubernetes-main", "resources_get", {"kind": "Secret"}),
            ("kubernetes-rehearsal", "resources_delete", {"namespace": "prod"}),
        ):
            result = self.decide(instance, tool, args)
            self.assertFalse(result.allowed, (instance, tool))


class CloudflarePinTests(TempCase):
    """The shipped entry of the Cloudflare server (Story 8.33, X-10): deferred."""

    def setUp(self) -> None:
        super().setUp()
        self.entry = next(
            e for e in mcp_guard.load_servers(REAL_CONTRACT) if e["id"] == "cloudflare"
        )
        self.contract = {"cloudflare": self.entry}

    def enabling_profile(self) -> dict:
        return {
            "mcp": {
                "servers": [
                    {
                        "id": "cloudflare",
                        "context": ["cloudflare-account"],
                        "credential_env": ["CLOUDFLARE_API_TOKEN_RO"],
                        "credential_path": "proxy",
                    }
                ]
            }
        }

    def test_shipped_contract_validates_with_the_deferred_entry(self) -> None:
        code, out, err = run("validate", "--contract", str(REAL_CONTRACT))
        self.assertEqual((code, out, err), (0, "VALID\n", ""))
        self.assertEqual(mcp_guard.validate_contract([self.entry]), [])

    def test_the_entry_is_deferred_with_the_review_and_the_reason(self) -> None:
        entry = self.entry
        self.assertEqual(entry["state"], "deferred")
        self.assertRegex(entry["reviewed_on"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertTrue(entry["reviewed_by"])
        self.assertEqual(
            entry["source"], "https://github.com/cloudflare/mcp-server-cloudflare"
        )
        for word in ("No container image", "remote", "FR-79"):
            self.assertIn(word, entry["degrade_notes"])
        for key in ("image", "commit", "tools", "credential_path"):
            self.assertNotIn(key, entry)

    def test_the_contract_holds_no_write_tool_against_the_account(self) -> None:
        self.assertEqual(self.entry.get("tools", {}), {})
        self.assertEqual(tools_of({"tools": self.entry.get("tools", {})}, "write"), [])

    def test_every_call_of_the_deferred_server_is_denied(self) -> None:
        for tool, args in (
            ("list_zones", {}),
            ("list_dns_records", {"zone": "z"}),
            ("api_request", {"method": "GET"}),
            ("api_request", {"method": "POST"}),
            ("dns_record_create", {"zone": "z"}),
        ):
            result = mcp_guard.decide(self.contract, "cloudflare-account", tool, args)
            self.assertFalse(result.allowed, tool)
            self.assertIn("is deferred", result.reason)

    def test_a_pin_added_to_the_deferred_entry_is_still_checked(self) -> None:
        entry = copy.deepcopy(self.entry)
        entry["image"] = "ghcr.io/cloudflare/mcp-server-cloudflare:latest"
        keys = [key for key, _ in mcp_guard.validate_contract([entry])]
        self.assertEqual(keys, ["cloudflare.image"])

    def test_a_profile_that_enables_the_server_is_refused(self) -> None:
        found = validate_profile.validate(self.enabling_profile())
        reasons = [(key, reason) for key, reason in found if "mcp" in key]
        self.assertIn(("mcp.servers[0].id", "the contract entry is deferred"), reasons)

    def test_verify_prints_not_applicable_only_while_no_profile_enables_it(
        self,
    ) -> None:
        runtime = write_json(self.tmp, "runtime.json", {})
        argv = ["verify", "--contract", str(REAL_CONTRACT), "--runtime", runtime]
        argv += ["--python", sys.executable, "--plugin-root", "/opt/plugin"]
        argv += ["--hash-list", "/etc/h/sums"]
        with unittest.mock.patch.dict(os.environ, {}, clear=True):
            _, out, _ = run(*argv)
            self.assertIn("NOT APPLICABLE (no image): cloudflare", out)
            enabling = write_yaml(self.tmp, "enabled.yml", self.enabling_profile())
            code, out, _ = run(*argv, "--profile", enabling)
        self.assertEqual(code, 1)
        self.assertIn("FAIL cloudflare: a deferred server is enabled", out)
        self.assertNotIn("NOT APPLICABLE (no image)", out)


class EntryPointTests(unittest.TestCase):
    def test_script_runs_as_main(self) -> None:
        old = sys.argv
        out = io.StringIO()
        with self.assertRaises(SystemExit) as caught:
            sys.argv = ["mcp_guard.py", "validate", "--contract", str(CONTRACT)]
            try:
                with contextlib.redirect_stdout(out):
                    runpy.run_path(str(SCRIPT), run_name="__main__")
            finally:
                sys.argv = old
        self.assertEqual(caught.exception.code, 0)
        self.assertEqual(out.getvalue(), "VALID\n")

    def test_default_contract_is_the_plugin_contract(self) -> None:
        self.assertEqual(
            mcp_guard.CONTRACT_PATH, PLUGIN / "contract" / "mcp-servers.yml"
        )
        self.assertEqual(mcp_guard.HOOK_MIN_HOST_VERSION, (2, 1, 295))

    def test_tool_name_split(self) -> None:
        self.assertEqual(mcp_guard.split_tool_name("mcp__a-b__c__d"), ("a-b", "c__d"))
        self.assertEqual(mcp_guard.split_tool_name("mcp__a-b"), ("a-b", ""))


if __name__ == "__main__":
    unittest.main()
