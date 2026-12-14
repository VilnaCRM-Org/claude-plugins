"""Hygiene of every script: stdlib only, network behind a flag, no shell execution.

These checks read the scripts as syntax trees and text, so a new script is covered
without an edit here (NFR-2, NFR-5, NFR-13).
"""

import ast
import contextlib
import io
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
# Libraries that carry the opt-in as a parameter because they have no command line;
# their commands pass the parsed flag on.
NETWORK_LIBRARIES = {"gh_comments"}
# Scripts with a process call whose vector is not a literal and that are audited as
# local runners, so they need no network flag; agent_cli is the documented model-CLI
# exception (docs/execution-policy.md).
LOCAL_RUNNERS = {"agent_cli", "component_catalog", "devops"}
PROCESS_CALLS = {
    "subprocess.run",
    "subprocess.Popen",
    "subprocess.call",
    "subprocess.check_call",
    "subprocess.check_output",
    "asyncio.create_subprocess_exec",
}
PROCESS_CALL_PREFIXES = ("os.exec", "os.spawn", "os.posix_spawn")
SHELL_CALLS = {
    "os.system",
    "os.popen",
    "subprocess.getoutput",
    "subprocess.getstatusoutput",
    "pty.spawn",
    "asyncio.create_subprocess_shell",
}
DYNAMIC_IMPORT_CALLS = {
    "__import__",
    "importlib.import_module",
    "importlib.__import__",
    "importlib.util.spec_from_file_location",
    "importlib.util.spec_from_loader",
    "runpy.run_module",
    "runpy.run_path",
    "exec",
    "eval",
    "compile",
}
# Launchers that run inline code or hide the tool they start; a vector that begins
# with one of them cannot be proven local.
SHELL_LAUNCHERS = {"sh", "bash", "dash", "zsh", "env", "perl", "ruby", "node"}
INLINE_FLAGS = {"-c", "-e"}
SHELL_NAMES = {"sh", "bash", "dash", "zsh"}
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
    """An argparse option ``--allow-network`` declared through ``add_argument``."""
    return any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "add_argument"
        and any(
            isinstance(arg, ast.Constant) and arg.value == "--allow-network"
            for arg in node.args
        )
        for node in ast.walk(tree)
    )


def declares_network_parameter(tree: ast.AST) -> bool:
    """A parameter named allow_network: the opt-in of a library with no command line."""
    return any(
        isinstance(node, ast.arg) and node.arg == "allow_network"
        for node in ast.walk(tree)
    )


def dotted_calls(tree: ast.AST) -> list[tuple[ast.Call, str]]:
    """Every call with its name resolved through the imports of the module."""
    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                aliases[(alias.asname or alias.name).split(".")[0]] = (
                    alias.name if alias.asname else alias.name.split(".")[0]
                )
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            for alias in node.names:
                aliases[alias.asname or alias.name] = f"{node.module}.{alias.name}"
    calls = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        parts: list[str] = []
        target = node.func
        while isinstance(target, ast.Attribute):
            parts.append(target.attr)
            target = target.value
        if isinstance(target, ast.Name):
            parts.append(aliases.get(target.id, target.id))
            calls.append((node, ".".join(reversed(parts))))
    return calls


def is_process_call(name: str) -> bool:
    return name in PROCESS_CALLS or name.startswith(PROCESS_CALL_PREFIXES)


def call_vector(call: ast.Call, name: str) -> ast.AST | None:
    """The argument vector of a process call, or None when none is given.

    ``args=`` is read as the vector of the subprocess entry points. The string
    arguments of ``asyncio.create_subprocess_exec`` and of the variadic ``os.execl*``
    and ``os.spawnl*`` family are the vector itself, so they are gathered into one.
    """
    for keyword in call.keywords:
        if keyword.arg == "args":
            return keyword.value
    positional = call.args
    skip = 1 if name.startswith("os.spawn") else 0
    variadic = name == "asyncio.create_subprocess_exec" or name.startswith(
        ("os.execl", "os.spawnl")
    )
    if variadic:
        rest = positional[skip:]
        return ast.List(elts=rest, ctx=ast.Load()) if rest else None
    if name.startswith(("os.execv", "os.spawnv")):
        index = 1 + skip
    elif name == "os.posix_spawn" or name == "os.posix_spawnp":
        index = 1
    else:
        index = 0
    return positional[index] if len(positional) > index else None


def call_executable(call: ast.Call, name: str) -> ast.AST | None:
    """The executable path of an ``os`` starter that takes it apart from ``argv``.

    ``os.execv*``, ``os.spawnv*`` and ``os.posix_spawn*`` run the path while ``argv[0]``
    is only a label, so the path is judged on its own. The variadic starters carry the
    path in the vector already.
    """
    if name.startswith("os.execv"):
        index = 0
    elif name.startswith("os.spawnv"):
        index = 1
    elif name in ("os.posix_spawn", "os.posix_spawnp"):
        index = 0
    else:
        return None
    return call.args[index] if len(call.args) > index else None


def vectors_of(call: ast.Call, name: str) -> list[ast.AST | None]:
    """The argument vector of a process call and, apart from it, its executable path."""
    argv = call_vector(call, name)
    path = call_executable(call, name)
    if path is None:
        return [argv]
    literal = isinstance(argv, ast.List | ast.Tuple)
    rest = list(argv.elts[1:]) if literal else []
    return [argv, ast.List(elts=[path, *rest], ctx=ast.Load())]


def process_vectors(tree: ast.AST) -> list[tuple[ast.Call, ast.AST | None]]:
    """Every process call with each of its vectors."""
    return [
        (node, vector)
        for node, name in dotted_calls(tree)
        if is_process_call(name)
        for vector in vectors_of(node, name)
    ]


def process_calls(tree: ast.AST) -> list[ast.Call]:
    """Calls that start a process: the subprocess entry points and the os starters."""
    return list(dict.fromkeys(call for call, _ in process_vectors(tree)))


def runs_inline_code(vector: ast.AST | None) -> bool:
    """A literal vector of a shell, or of an interpreter with ``-c`` or ``-e``."""
    if not (
        isinstance(vector, ast.List | ast.Tuple)
        and vector.elts
        and isinstance(vector.elts[0], ast.Constant)
        and isinstance(vector.elts[0].value, str)
    ):
        return False
    tool = vector.elts[0].value.rsplit("/", 1)[-1]
    return is_shell_launcher(tool) and (
        tool in SHELL_NAMES
        or any(
            isinstance(item, ast.Constant) and item.value in INLINE_FLAGS
            for item in vector.elts[1:]
        )
    )


def shell_executions(tree: ast.AST) -> list[int]:
    """Lines of a ``shell`` keyword (any value) or of a shell-running helper call."""
    lines = []
    for node, name in dotted_calls(tree):
        if name in SHELL_CALLS:
            lines.append(node.lineno)
        elif is_process_call(name) and any(
            runs_inline_code(vector) for vector in vectors_of(node, name)
        ):
            lines.append(node.lineno)
        elif any(
            keyword.arg == "shell"
            or (
                keyword.arg is None
                and isinstance(keyword.value, ast.Dict)
                and any(
                    isinstance(key, ast.Constant) and key.value == "shell"
                    for key in keyword.value.keys
                )
            )
            for keyword in node.keywords
        ):
            lines.append(node.lineno)
    return lines


def dynamic_imports(tree: ast.AST) -> list[int]:
    """Lines of a call that imports a module by a computed name."""
    return [
        node.lineno for node, name in dotted_calls(tree) if name in DYNAMIC_IMPORT_CALLS
    ]


def is_shell_launcher(tool: str) -> bool:
    """A shell, ``env`` or an interpreter (python*, perl, ruby, node)."""
    return tool in SHELL_LAUNCHERS or tool.startswith("python")


def vector_launches(vector: ast.AST) -> str | None:
    """The tool a literal argument vector starts, or None when it cannot be proven.

    The tool is the basename of the first element, so ``/usr/bin/curl`` is curl. A
    shell or ``env``, or an interpreter given ``-c`` or ``-e``, is not proven.
    """
    if not (
        isinstance(vector, ast.List | ast.Tuple)
        and vector.elts
        and isinstance(vector.elts[0], ast.Constant)
        and isinstance(vector.elts[0].value, str)
    ):
        return None
    tool = vector.elts[0].value.rsplit("/", 1)[-1]
    inline = any(
        isinstance(item, ast.Constant) and item.value in INLINE_FLAGS
        for item in vector.elts[1:]
    )
    if tool == "env" or (is_shell_launcher(tool) and (inline or tool in SHELL_NAMES)):
        return None
    return tool


def launches_network_tool(tree: ast.AST) -> bool:
    """A literal vector starting gh, curl, kubectl or helm.

    A list counts wherever it stands, assigned or passed. A tuple counts only as the
    vector of a process call, because tuples of tool names also occur as data. A
    vector held in a variable is covered by ``unproven_launch``.
    """
    lists = (node for node in ast.walk(tree) if isinstance(node, ast.List))
    tuples = (vector for _, vector in process_vectors(tree) if vector is not None)
    return any(
        vector_launches(vector) in LAUNCHED_TOOLS for vector in (*lists, *tuples)
    )


def unproven_launch(tree: ast.AST) -> bool:
    """A process call whose argument vector is not a literal naming a local tool.

    A vector held in a variable, a subscript or a vector that starts with a name
    cannot be shown to avoid curl, gh, kubectl or helm, so the script must declare
    the flag or be audited as local in ``LOCAL_RUNNERS``.
    """
    for _, argv in process_vectors(tree):
        if argv is None or vector_launches(argv) is None:
            return True
    return False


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
                tree = ast.parse(path.read_text(encoding="utf-8"))
                self.assertEqual(dynamic_imports(tree), [])

    def test_the_dynamic_import_detector_sees_every_shape(self) -> None:
        shapes = (
            '__import__("requests")',
            'import importlib\nimportlib.import_module("requests")',
            "import importlib as il\nil.import_module(name)",
            "from importlib import import_module\nimport_module(name)",
            "from importlib import import_module as load\nload(name)",
            "import runpy\nrunpy.run_path(path)",
            "exec(code)",
            "eval(text)",
            "compile(text, 'f', 'exec')",
        )
        for source in shapes:
            with self.subTest(source=source):
                self.assertEqual(len(dynamic_imports(ast.parse(source))), 1)
        self.assertEqual(dynamic_imports(ast.parse("import json\njson.loads(x)")), [])
        self.assertEqual(dynamic_imports(ast.parse("import re\nre.compile(x)")), [])


class NetworkTests(unittest.TestCase):
    def test_network_capable_scripts_are_the_known_set(self) -> None:
        found = set()
        for path in script_files():
            tree = ast.parse(path.read_text(encoding="utf-8"))
            if (
                uses_network(tree)
                or declares_network_flag(tree)
                or declares_network_parameter(tree)
            ):
                found.add(path.stem)
        self.assertEqual(found, NETWORK_MODULES)

    def test_every_network_capable_script_declares_the_flag(self) -> None:
        for name in NETWORK_MODULES:
            with self.subTest(script=name):
                tree = ast.parse((SCRIPTS / f"{name}.py").read_text(encoding="utf-8"))
                if name in NETWORK_LIBRARIES:
                    self.assertTrue(declares_network_parameter(tree))
                    self.assertFalse(declares_network_flag(tree))
                else:
                    self.assertTrue(declares_network_flag(tree))

    def test_launchers_of_network_tools_declare_the_flag(self) -> None:
        launchers = set()
        for path in script_files():
            tree = ast.parse(path.read_text(encoding="utf-8"))
            if launches_network_tool(tree) or routes_through_cluster_script(tree):
                launchers.add(path.stem)
                with self.subTest(script=path.stem):
                    self.assertTrue(
                        declares_network_flag(tree) or path.stem in NETWORK_LIBRARIES
                    )
        # the five scripts that once had an exemption are detected and now comply
        self.assertLessEqual(NETWORK_ROUTED, launchers)

    def test_a_process_call_that_cannot_be_proven_local_declares_the_flag(self) -> None:
        unproven = set()
        for path in script_files():
            tree = ast.parse(path.read_text(encoding="utf-8"))
            if unproven_launch(tree):
                unproven.add(path.stem)
                with self.subTest(script=path.stem):
                    self.assertTrue(
                        declares_network_flag(tree)
                        or path.stem in LOCAL_RUNNERS
                        or path.stem in NETWORK_LIBRARIES
                    )
        # the audited local runners are still the ones that need the audit
        self.assertLessEqual(LOCAL_RUNNERS, unproven)
        for name in LOCAL_RUNNERS:
            self.assertNotIn(name, NETWORK_MODULES)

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
        self.assertFalse(declares_network_parameter(tree))
        self.assertNotIn("agent_cli", NETWORK_MODULES)
        static = {key for keys in qa_gates.MAKE_STEPS.values() for key in keys}
        self.assertIn("trivy_image", static)
        self.assertFalse(static & devops_k8s.NETWORK_MAKE_KEYS)

    def test_the_detector_sees_a_launcher_vector(self) -> None:
        self.assertTrue(launches_network_tool(ast.parse('run(["gh", *args])')))
        self.assertTrue(launches_network_tool(ast.parse('run(["curl", "-s", u])')))
        self.assertFalse(launches_network_tool(ast.parse('run(["make", "gh"])')))
        self.assertFalse(launches_network_tool(ast.parse("run([])")))
        call = 'import subprocess\nsubprocess.run(("kubectl", "get"))'
        self.assertTrue(launches_network_tool(ast.parse(call)))
        self.assertTrue(launches_network_tool(ast.parse('vector = ["helm", "repo"]')))
        self.assertFalse(launches_network_tool(ast.parse('names = ("gh", "git")')))
        self.assertFalse(launches_network_tool(ast.parse('vector = ("gh", *rest)')))
        self.assertFalse(launches_network_tool(ast.parse("run([tool, 'gh'])")))

    def test_the_detector_flags_a_vector_it_cannot_prove_local(self) -> None:
        for source in (
            "import subprocess\nsubprocess.run(argv)",
            "import subprocess\nsubprocess.Popen(plan['argv'])",
            "import subprocess\nsubprocess.run([tool, 'x'])",
            "import subprocess\nsubprocess.check_output(args=vector)",
            "from subprocess import run\nrun(argv)",
            "import subprocess as sp\nsp.call(argv)",
            "import subprocess\nsubprocess.run()",
            "import os\nos.execvp(name, args)",
        ):
            with self.subTest(source=source):
                self.assertTrue(unproven_launch(ast.parse(source)))
        for source in (
            "import subprocess\nsubprocess.run(['git', 'status'])",
            "import subprocess\nsubprocess.run(('git', 'status'))",
            "x = 1",
        ):
            with self.subTest(source=source):
                self.assertFalse(unproven_launch(ast.parse(source)))

    def test_the_detector_resolves_a_path_and_distrusts_launchers(self) -> None:
        self.assertTrue(launches_network_tool(ast.parse('run(["/usr/bin/curl", u])')))
        self.assertTrue(launches_network_tool(ast.parse('v = ["/opt/bin/gh", "x"]')))
        self.assertFalse(launches_network_tool(ast.parse('run(["/usr/bin/git", "x"])')))
        for source in (
            "import subprocess\nsubprocess.run(['sh', '-c', cmd])",
            "import subprocess\nsubprocess.run(['/bin/bash', 'x.sh'])",
            "import subprocess\nsubprocess.run(['dash', '-c', cmd])",
            "import subprocess\nsubprocess.run(['zsh', '-c', cmd])",
            "import subprocess\nsubprocess.run(['env', 'curl', u])",
            "import subprocess\nsubprocess.run(['/usr/bin/env', 'curl'])",
            "import subprocess\nsubprocess.run(['python3', '-c', code])",
            "import subprocess\nsubprocess.run(['python3.12', '-c', code])",
            "import subprocess\nsubprocess.run(['perl', '-e', code])",
            "import subprocess\nsubprocess.run(['ruby', '-e', code])",
            "import subprocess\nsubprocess.run(['node', '-e', code])",
        ):
            with self.subTest(source=source):
                self.assertTrue(unproven_launch(ast.parse(source)))
        for source in (
            "import subprocess\nsubprocess.run(['python3', 'tool.py'])",
            "import subprocess\nsubprocess.run(['node', 'tool.js'])",
        ):
            with self.subTest(source=source):
                self.assertFalse(unproven_launch(ast.parse(source)))

    def test_the_detector_sees_an_async_process_call_and_inline_code(self) -> None:
        for source in (
            "import asyncio\nasyncio.create_subprocess_exec(*argv)",
            "import asyncio\nasyncio.create_subprocess_exec(tool, 'x')",
            "import asyncio\nasyncio.create_subprocess_exec()",
        ):
            with self.subTest(source=source):
                self.assertTrue(unproven_launch(ast.parse(source)))
        for source in (
            "import asyncio\nasyncio.create_subprocess_exec('curl', u)",
            "import asyncio\nasyncio.create_subprocess_exec('gh', *rest)",
            "import os\nos.execlp('kubectl', 'kubectl', 'get')",
            "import os\nos.spawnl(os.P_WAIT, '/usr/bin/helm', 'helm')",
            "import os\nos.execv('/usr/bin/curl', ['curl', u])",
            "import os\nos.spawnv(os.P_WAIT, 'gh', ['gh', u])",
            "import os\nos.posix_spawn('curl', ['curl'], {})",
            "import subprocess\nsubprocess.run(args=['curl', u])",
            "import os\nos.execv('/usr/bin/curl', ['x', u])",
            "import os\nos.spawnv(os.P_WAIT, 'gh', ['x', u])",
            "import os\nos.posix_spawn('curl', ['x'], {})",
        ):
            with self.subTest(source=source):
                tree = ast.parse(source)
                self.assertFalse(unproven_launch(tree))
                self.assertTrue(launches_network_tool(tree))
        for source in (
            "import subprocess\nsubprocess.run(['bash', '-c', cmd])",
            "import subprocess\nsubprocess.run(['/usr/bin/python3', '-c', code])",
            "import subprocess\nsubprocess.run(('node', '-e', code))",
            "import subprocess\nsubprocess.run(args=['sh', '-c', cmd])",
            "import asyncio\nasyncio.create_subprocess_exec('bash', '-c', cmd)",
            "import os\nos.execlp('sh', 'sh', '-c', cmd)",
            "import os\nos.spawnl(os.P_WAIT, '/bin/sh', 'sh', '-c', cmd)",
            "import os\nos.execv('/bin/sh', ['sh', '-c', cmd])",
            "import os\nos.execv('/bin/sh', ['x', '-c', cmd])",
            "import os\nos.spawnv(os.P_WAIT, '/bin/sh', ['x', '-c', cmd])",
            "import os\nos.posix_spawn('/bin/sh', ['x', '-c', cmd], {})",
        ):
            with self.subTest(source=source):
                self.assertEqual(len(shell_executions(ast.parse(source))), 1)
        local = "import subprocess\nsubprocess.run(['python3', 'tool.py'])"
        self.assertEqual(shell_executions(ast.parse(local)), [])
        labelled = "import os\nos.execv('/usr/bin/git', ['x', 'status'])"
        self.assertEqual(shell_executions(ast.parse(labelled)), [])
        self.assertFalse(launches_network_tool(ast.parse(labelled)))
        self.assertEqual(len(process_calls(ast.parse(labelled))), 1)
        self.assertTrue(unproven_launch(ast.parse("import os\nos.execv(p, ['x'])")))
        self.assertEqual(
            shell_executions(ast.parse("import subprocess\nsubprocess.run(v)")), []
        )

    def test_the_flag_is_an_argparse_option_and_not_a_parameter(self) -> None:
        option = 'parser.add_argument("--allow-network", action="store_true")'
        self.assertTrue(declares_network_flag(ast.parse(option)))
        self.assertFalse(declares_network_flag(ast.parse("def f(allow_network): pass")))
        self.assertFalse(declares_network_flag(ast.parse('x = "--allow-network"')))
        self.assertTrue(
            declares_network_parameter(ast.parse("def f(allow_network): 1"))
        )
        self.assertFalse(declares_network_parameter(ast.parse(option)))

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
        for path in script_files():
            with self.subTest(script=path.name):
                tree = ast.parse(path.read_text(encoding="utf-8"))
                self.assertEqual(shell_executions(tree), [])

    def test_the_shell_detector_sees_every_shape(self) -> None:
        shapes = (
            "import subprocess\nsubprocess.run(cmd, shell=True)",
            "import subprocess\nsubprocess.run(cmd, shell=flag)",
            "import subprocess\nsubprocess.Popen(cmd, shell=1)",
            "import subprocess\nsubprocess.run(cmd, **{'shell': True})",
            "import subprocess\nsubprocess.check_output(cmd, shell=not False)",
            "import os\nos.system(cmd)",
            "import os\nos.popen(cmd)",
            "from os import system\nsystem(cmd)",
            "import subprocess\nsubprocess.getoutput(cmd)",
            "from subprocess import getstatusoutput as g\ng(cmd)",
            "import pty\npty.spawn(cmd)",
            "import asyncio\nasyncio.create_subprocess_shell(cmd)",
        )
        for source in shapes:
            with self.subTest(source=source):
                self.assertEqual(len(shell_executions(ast.parse(source))), 1)
        # even shell=False is rejected: the keyword has no place in these scripts
        explicit = "import subprocess\nsubprocess.run(['git', 'status'], shell=False)"
        self.assertEqual(len(shell_executions(ast.parse(explicit))), 1)
        local = "import subprocess\nsubprocess.run(['git', 'status'], check=False)"
        self.assertEqual(shell_executions(ast.parse(local)), [])
        self.assertEqual(shell_executions(ast.parse("import os\nos.getcwd()")), [])


if __name__ == "__main__":
    unittest.main()
