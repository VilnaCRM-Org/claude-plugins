"""Hygiene of every script: stdlib only, network behind a flag, no shell execution.

These checks read the scripts as syntax trees and text, so a new script is covered
without an edit here (NFR-2, NFR-5, NFR-13).
"""

import ast
import contextlib
import io
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import devops_k8s  # noqa: E402
import drill_evidence  # noqa: E402
import gh_comments  # noqa: E402
import hosting_scope  # noqa: E402
import observe  # noqa: E402
import pin_versions  # noqa: E402
import qa_gates  # noqa: E402
import result_record  # noqa: E402
import state_comment  # noqa: E402

NETWORK_MODULES = {
    "addon_proof",
    "analysis_dryrun",
    "datatier_proof",
    "devops_k8s",
    "drill_evidence",
    "fr_nfr_gate",
    "gh_comments",
    "hosting_scope",
    "observe",
    "pin_versions",
    "pipeline_proof",
    "qa_gates",
    "result_record",
    "state_comment",
}
# Scripts that reach the network by way of the cluster entry script or a literal
# vector and once needed an exemption. They and every other launcher declare
# --allow-network (NFR-13, NFR-32 of the infra bundle); there is no exemption.
NETWORK_ROUTED = {
    "addon_proof",
    "analysis_dryrun",
    "datatier_proof",
    "devops_k8s",
    "pipeline_proof",
    "qa_gates",
}
LAUNCHED_TOOLS = ("gh", "curl", "kubectl", "helm")
NETWORK_IMPORTS = (
    "urllib.request",
    "socket",
    "http",
    "ftplib",
    "smtplib",
    "ssl",
    "requests",
)


def script_files() -> list[Path]:
    return sorted(SCRIPTS.glob("*.py"))


def imported_modules(tree: ast.AST) -> set[str]:
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            modules.add(node.module)
            modules.update(f"{node.module}.{alias.name}" for alias in node.names)
    return modules


def imported_roots(tree: ast.AST) -> set[str]:
    return {name.split(".")[0] for name in imported_modules(tree)}


def declares_network_flag(tree: ast.AST) -> bool:
    """A parameter named allow_network or an argparse option --allow-network."""
    for node in ast.walk(tree):
        if isinstance(node, ast.arg) and node.arg == "allow_network":
            return True
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "add_argument"
            and any(
                isinstance(arg, ast.Constant) and arg.value == "--allow-network"
                for arg in node.args
            )
        ):
            return True
    return False


def launches_network_tool(tree: ast.AST) -> bool:
    """An argument vector whose first element is gh, curl, kubectl or helm."""
    return any(
        isinstance(node, ast.List)
        and node.elts
        and isinstance(node.elts[0], ast.Constant)
        and node.elts[0].value in LAUNCHED_TOOLS
        for node in ast.walk(tree)
    )


def routes_through_cluster_script(tree: ast.AST) -> bool:
    """A script that starts, or imports, the cluster entry script devops_k8s.py.

    Its ``exec`` and ``tool`` routes create clusters and install charts, so a caller
    reaches the network even when it never names gh, curl, kubectl or helm itself.
    """
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and node.value == "devops_k8s.py":
            return True
        if isinstance(node, ast.Import) and any(
            alias.name == "devops_k8s" for alias in node.names
        ):
            return True
    return False


def uses_network(tree: ast.AST) -> bool:
    return any(
        name == prefix or name.startswith(prefix + ".")
        for name in imported_modules(tree)
        for prefix in NETWORK_IMPORTS
    )


class ImportTests(unittest.TestCase):
    def test_scripts_exist(self) -> None:
        self.assertGreater(len(script_files()), 0)

    def test_no_non_stdlib_import(self) -> None:
        local = {path.stem for path in script_files()}
        allowed = set(sys.stdlib_module_names) | local
        for path in script_files():
            roots = imported_roots(ast.parse(path.read_text(encoding="utf-8")))
            with self.subTest(script=path.name):
                self.assertEqual(roots - allowed, set())

    def test_dynamic_imports_are_not_used(self) -> None:
        for path in script_files():
            with self.subTest(script=path.name):
                text = path.read_text(encoding="utf-8")
                self.assertNotIn("__import__(", text)


class NetworkTests(unittest.TestCase):
    def test_network_capable_scripts_are_the_known_set(self) -> None:
        found = set()
        for path in script_files():
            tree = ast.parse(path.read_text(encoding="utf-8"))
            if uses_network(tree) or declares_network_flag(tree):
                found.add(path.stem)
        self.assertEqual(found, NETWORK_MODULES)

    def test_every_network_capable_script_declares_the_flag(self) -> None:
        for name in NETWORK_MODULES:
            with self.subTest(script=name):
                tree = ast.parse((SCRIPTS / f"{name}.py").read_text(encoding="utf-8"))
                self.assertTrue(declares_network_flag(tree))

    def test_launchers_of_network_tools_declare_the_flag(self) -> None:
        launchers = set()
        for path in script_files():
            tree = ast.parse(path.read_text(encoding="utf-8"))
            if launches_network_tool(tree) or routes_through_cluster_script(tree):
                launchers.add(path.stem)
                with self.subTest(script=path.stem):
                    self.assertTrue(declares_network_flag(tree))
        # the five scripts that once had an exemption are detected and now comply
        self.assertLessEqual(NETWORK_ROUTED, launchers)

    def test_no_script_is_exempt_from_the_flag(self) -> None:
        self.assertNotIn("FLAG_EXEMPT", globals())
        for name in ("hosting_scope", "drill_evidence", "fr_nfr_gate", "devops_k8s"):
            self.assertIn(name, NETWORK_MODULES)

    def test_the_documented_network_exemptions_are_explicit(self) -> None:
        # NFR-13 trail in docs/execution-policy.md: the static make keys and the
        # model command line are exempt on purpose, and nothing else is.
        policy = (SCRIPTS.parent / "docs" / "execution-policy.md").read_text("utf-8")
        self.assertIn("## Network use (NFR-13)", policy)
        for needle in ("static quality keys", "agent_cli.py run", "trivy_image"):
            self.assertIn(needle, policy)
        tree = ast.parse((SCRIPTS / "agent_cli.py").read_text(encoding="utf-8"))
        self.assertFalse(declares_network_flag(tree))
        self.assertNotIn("agent_cli", NETWORK_MODULES)
        static = {key for keys in qa_gates.MAKE_STEPS.values() for key in keys}
        self.assertIn("trivy_image", static)
        self.assertFalse(static & devops_k8s.NETWORK_MAKE_KEYS)

    def test_the_detector_sees_a_launcher_vector(self) -> None:
        self.assertTrue(launches_network_tool(ast.parse('run(["gh", *args])')))
        self.assertTrue(launches_network_tool(ast.parse('run(["curl", "-s", u])')))
        self.assertFalse(launches_network_tool(ast.parse('run(["make", "gh"])')))
        self.assertFalse(launches_network_tool(ast.parse("run([])")))

    def test_the_detector_sees_a_route_through_the_cluster_script(self) -> None:
        path = 'script = Path(__file__).parent / "devops_k8s.py"'
        self.assertTrue(routes_through_cluster_script(ast.parse(path)))
        self.assertTrue(routes_through_cluster_script(ast.parse("import devops_k8s")))
        self.assertFalse(routes_through_cluster_script(ast.parse("import devops")))
        self.assertFalse(routes_through_cluster_script(ast.parse('x = "other.py"')))

    def test_hosting_scope_fetch_refuses_without_the_flag(self) -> None:
        code, errors = self.refused(
            lambda: hosting_scope.main(
                ["fetch", "--repo", "o/r", "--sha", "0" * 40]
                + ["--profile", "p", "--out", "o"]
            )
        )
        self.assertEqual(code, 2)
        self.assertIn("--allow-network", errors)

    def test_the_script_counts_follow_the_plan(self) -> None:
        # 36 scripts after the Story 7.1 cutover; devops.py goes with that story.
        names = {path.stem for path in script_files()}
        self.assertEqual(len(names - {"devops"}), 36)

    def test_the_test_module_count_equals_the_pinned_count(self) -> None:
        # Exact pin (owner decision 2026-12-14): the stories split the tests by
        # script, command, skill and gate, so the count is 78 (77 plus test_docs_set.py
        # of Story 7.2), not the 44 first planned. A deleted module fails here.
        # Story 7.5 re-pins the final number.
        modules = list(Path(__file__).resolve().parent.glob("test_*.py"))
        self.assertEqual(len(modules), 78)

    def refused(self, call) -> tuple[int, str]:
        errors = io.StringIO()
        with (
            contextlib.redirect_stderr(errors),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            code = call()
        return code, errors.getvalue()

    def test_observe_refuses_without_the_flag(self) -> None:
        code, errors = self.refused(
            lambda: observe.main(
                [
                    "query",
                    "--env",
                    "e",
                    "--endpoint",
                    "m",
                    "--path",
                    "/x",
                    "--profile",
                    "/nonexistent",
                ]
            )
        )
        self.assertEqual(code, 2)
        self.assertNotIn("Traceback", errors)
        with self.assertRaises(observe.ObserveError) as raised:
            observe.query({}, "e", "m", "/x")
        self.assertIn("--allow-network", str(raised.exception))

    def test_pin_versions_refuses_a_url_without_the_flag(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory) / "profile.yml"
            profile.write_text("version: 2\n", encoding="utf-8")
            code, errors = self.refused(
                lambda: pin_versions.main(
                    [
                        "--profile",
                        str(profile),
                        "--registry",
                        "https://example.invalid/r.json",
                    ]
                )
            )
        self.assertEqual(code, 2)
        self.assertIn("--allow-network", errors)
        with self.assertRaises(pin_versions.NetworkRefusedError):
            pin_versions.load_registry("https://example.invalid/r.json")

    def test_drill_evidence_fetch_refuses_without_the_flag(self) -> None:
        code, errors = self.refused(
            lambda: drill_evidence.main(
                ["fetch", "--repo", "o/r", "--profile", "p", "--out", "o"]
            )
        )
        self.assertEqual(code, 2)
        self.assertIn("--allow-network", errors)

    def test_gh_comments_refuses_a_post_without_the_flag(self) -> None:
        with self.assertRaises(gh_comments.NetworkRefusedError):
            gh_comments.upsert("o/r", 1, "<!-- m -->", "me", "body")

    def test_state_comment_sync_refuses_without_the_flag(self) -> None:
        with self.assertRaises(gh_comments.NetworkRefusedError):
            state_comment.sync(
                {"issue": 1},
                "o/r",
                gate1_login=None,
                allow_network=False,
                cache=None,
                runner=gh_comments.default_runner,
            )

    def test_state_comment_resume_refuses_without_the_flag(self) -> None:
        errors = io.StringIO()
        runner = mock.MagicMock()
        with contextlib.redirect_stderr(errors):
            code = state_comment.main(
                ["resume", "--repo", "o/r", "--issue", "1"], runner=runner
            )
        self.assertEqual(code, 2)
        self.assertIn("--allow-network", errors.getvalue())
        runner.assert_not_called()

    def test_every_state_comment_subcommand_with_a_repo_declares_the_flag(self) -> None:
        subparsers = state_comment._parser()._subparsers._group_actions[0].choices
        for name, sub in subparsers.items():
            options = {opt for action in sub._actions for opt in action.option_strings}
            if "--repo" in options:
                self.assertIn("--allow-network", options, name)

    def test_result_record_post_refuses_without_the_flag(self) -> None:
        with (
            mock.patch.object(result_record, "validate", return_value=[]),
            self.assertRaises(gh_comments.NetworkRefusedError),
        ):
            result_record.post(
                {},
                mock.MagicMock(mcp_log="log"),
                repo="o/r",
                issue=1,
                pr=None,
                allow_network=False,
            )

    def test_qa_gates_status_post_refuses_without_the_flag(self) -> None:
        args = mock.MagicMock(
            scope="deploy",
            author="a",
            diff="d",
            body="b",
            sha="s",
            post_status=True,
            allow_network=False,
        )
        problem = qa_gates._static_problem(args)
        self.assertIn("--allow-network", problem or "")


class ShellTests(unittest.TestCase):
    def test_no_shell_execution_in_scripts(self) -> None:
        pattern = re.compile(r"shell\s*=\s*True|os\.system")
        for path in script_files():
            with self.subTest(script=path.name):
                text = path.read_text(encoding="utf-8")
                self.assertIsNone(pattern.search(text))


if __name__ == "__main__":
    unittest.main()
