"""Tests for the guarded routes of ``devops_k8s.py`` (Story 2.6).

Every process the routes start is a fake placed first on ``PATH``: one script that
logs its argument vector and environment to a JSON-lines file, so the command
recorder shows exactly what was launched.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import agent_cli  # noqa: E402
import allowlist  # noqa: E402
import devops  # noqa: E402
import devops_k8s  # noqa: E402
import mcp_guard  # noqa: E402
import validate_profile  # noqa: E402

PROFILE = (PLUGIN / "tests" / "fixtures" / "profiles" / "valid.yml").read_text(
    encoding="utf-8"
)
FAKE = f"""#!{sys.executable}
import json, os, subprocess, sys, time

name = os.path.basename(sys.argv[0])
args = sys.argv[1:]
fake = os.environ["FAKE_DIR"]


def read(file):
    with open(os.path.join(fake, file), encoding="utf-8") as handle:
        return handle.read()


def option(flag):
    return args[args.index(flag) + 1] if flag in args else None


def log(extra=None):
    entry = {{"tool": name, "args": args, "env": dict(os.environ), "extra": extra}}
    with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\\n")


log()
if os.environ.get("FAKE_SLEEP"):
    time.sleep(30)
if name == "kubectl":
    if "can-i" in args:
        print(read("cani-" + option("--context") + ".txt"), end="")
    elif "current-context" in args:
        with open(os.environ["KUBECONFIG"], encoding="utf-8") as handle:
            for line in handle.read().splitlines():
                if line.startswith("current-context:"):
                    print(line.split(":", 1)[1].strip())
    elif os.environ.get("FAKE_FAIL"):
        sys.stderr.write("boom\\n")
        sys.exit(3)
    else:
        print("API_TOKEN=supersecretvalue123456")
elif name == "k3d":
    if not os.path.exists(os.path.join(fake, "k3d.yaml")):
        sys.exit(1)
    print(read("k3d.yaml"), end="")
elif name == "make":
    if args[0] == "stack-test":
        subprocess.run(["kubectl", "config", "current-context"], check=False)
    elif args[0] == "pulumi-validate":
        subprocess.run(["pulumi", "preview"], check=False)
    if os.environ.get("FAKE_MAKE_BIG"):
        sys.stdout.write("x" * 300000 + "\\n" + '{{"ok": true}}\\n')
    sys.exit(int(os.environ.get("FAKE_MAKE_EXIT", "0")))
elif name == "pulumi":
    credentials = os.path.join(os.environ["HOME"], ".pulumi", "credentials.json")
    log({{"credentials": os.path.exists(credentials)}})
elif name == "gh":
    path = os.path.join(fake, "gh-" + args[1].split("?")[0].replace("/", "_"))
    if not os.path.exists(path):
        sys.exit(1)
    print(read(os.path.basename(path)), end="")
"""
K3D_DEMO = """apiVersion: v1
contexts:
- context: {cluster: k3d-demo, user: admin}
  name: k3d-demo
current-context: k3d-demo
kind: Config
"""
HOST_KUBECONFIG = "apiVersion: v1\nkind: Config\ncurrent-context: acme-main\n"
READ_ONLY = """Resources   Non-Resource URLs   Resource Names   Verbs
selfsubjectreviews.authentication.k8s.io   []   []   [create]
selfsubjectaccessreviews.authorization.k8s.io   []   []   [create]
selfsubjectrulesreviews.authorization.k8s.io   []   []   [create]
pods   []   []   [get list watch]
   [/healthz]   []   [get]
"""
CAN_CREATE = READ_ONLY + "pods/exec    []   []   [get create]\n"
CAN_ALL = READ_ONLY + "*.*    []   []   [*]\n"
NON_RESOURCE_WRITE = READ_ONLY + "                  [/metrics]   []   [delete]\n"
UNLISTED_VERB = (
    READ_ONLY + "certificatesigningrequests/approval   []   []   [approve]\n"
)
MIXED_VERBS = READ_ONLY + "nodes/proxy   []   []   [get list connect]\n"
GARBAGE = READ_ONLY + "this is not a permission row\n"
PLATFORM = "acme/platform"
BOOTSTRAP = "acme/bootstrap-infrastructure"
STATUSES = ["BMAD FR/NFR Review Gate", "devops-sdlc/static-gates"]


def ruleset(
    *,
    statuses=STATUSES,
    pull_request=True,
    bypass=(),
    include=("~DEFAULT_BRANCH",),
    exclude=(),
    enforcement="active",
    **extra,
) -> dict:
    rules = [{"type": "pull_request"}] if pull_request else []
    rules.append(
        {
            "type": "required_status_checks",
            "parameters": {
                "required_status_checks": [{"context": c} for c in statuses]
            },
        }
    )
    return {
        "id": 11,
        "name": "default",
        "target": "branch",
        "enforcement": enforcement,
        "conditions": {
            "ref_name": {"include": list(include), "exclude": list(exclude)}
        },
        "rules": rules,
        "bypass_actors": list(bypass),
        **extra,
    }


def listing(*entries) -> list:
    return [
        {"id": e["id"], "enforcement": e["enforcement"], "target": e["target"]}
        for e in entries
    ]


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name).resolve()
        self.root = base / "repo"
        self.fake = base / "fake"
        self.bin = base / "bin"
        for directory in (self.root / ".claude", self.fake, self.bin):
            directory.mkdir(parents=True)
        for name in ("kubectl", "helm", "argocd", "k3d", "make", "pulumi", "gh"):
            script = self.bin / name
            script.write_text(FAKE, encoding="utf-8")
            script.chmod(script.stat().st_mode | stat.S_IXUSR)
        self.log = base / "log.jsonl"
        self.host_kubeconfig = base / "host-kube.yaml"
        self.host_kubeconfig.write_text(HOST_KUBECONFIG, encoding="utf-8")
        self.profile(PROFILE)
        environment = {
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            "FAKE_DIR": str(self.fake),
            "FAKE_LOG": str(self.log),
            "KUBECONFIG": str(self.host_kubeconfig),
            "CLOUDFLARE_API_TOKEN": "cf-host-value",
            "CONTABO_CLIENT_ID": "contabo-host-value",
            "PULUMI_ACCESS_TOKEN": "pulumi-host-value",
            "AWS_PROFILE": "host-profile",
            "ARGOCD_AUTH_TOKEN": "argocd-host-value",
            "GH_TOKEN": "gh-host-value",
            "GITHUB_TOKEN": "github-host-value",
        }
        patcher = mock.patch.dict(os.environ, environment)
        patcher.start()
        self.addCleanup(patcher.stop)

    def profile(self, text: str) -> None:
        (self.root / ".claude" / "devops-sdlc.yml").write_text(text, encoding="utf-8")

    def write(self, relative: str, text: str) -> Path:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def put(self, name: str, content) -> None:
        text = content if isinstance(content, str) else json.dumps(content)
        (self.fake / name).write_text(text, encoding="utf-8")

    def run_cli(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = devops_k8s.main(list(argv))
            except SystemExit as stopped:
                code = int(stopped.code)
        return code, out.getvalue(), err.getvalue()

    def tool(self, *vector: str, context: str | None = None, extra=()) -> tuple:
        argv = ["tool", "--repo", str(self.root), "--allow-network", *extra]
        if context:
            argv += ["--context", context]
        return self.run_cli(*argv, "--", *vector)

    def exec_key(self, key: str, *extra: str) -> tuple[int, str, str]:
        argv = ["exec", "--repo", str(self.root), "--allow-network"]
        return self.run_cli(*argv, "--make-key", key, *extra)

    def preflight(self, *extra: str) -> tuple[int, str, str]:
        argv = ["preflight", "--repo", str(self.root), "--allow-network"]
        return self.run_cli(*argv, *extra)

    def launched(self) -> list[dict]:
        if not self.log.exists():
            return []
        lines = self.log.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines]

    def evidence(self) -> list[Path]:
        return sorted((self.root / devops.ARTIFACT_ROOT).glob("*.json"))


class ToolRouteTests(Base):
    def test_allowed_vector_runs_without_a_shell_and_leaves_evidence(self) -> None:
        code, out, _ = self.tool("kubectl", "get", "pods", context="k3d-demo")
        self.assertEqual(code, 0)
        record = json.loads(out)
        self.assertEqual(record["status"], "COMPLETED")
        self.assertNotIn("supersecretvalue123456", out)
        self.assertEqual(
            self.launched()[0]["args"], ["--context", "k3d-demo", "get", "pods"]
        )
        (path,) = self.evidence()
        stored = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(stored["intention_sha256"], record["intention_sha256"])
        self.assertEqual(
            stored["intention_sha256"], devops.canonical_hash(stored["intention"])
        )
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertNotIn("supersecretvalue123456", path.read_text(encoding="utf-8"))

    def test_the_evidence_records_the_argv_that_was_executed(self) -> None:
        self.tool("git", "diff", "HEAD~1", "HEAD")
        (path,) = self.evidence()
        stored = json.loads(path.read_text(encoding="utf-8"))
        expected = ["git", "diff", "--no-ext-diff", "--no-textconv", "HEAD~1", "HEAD"]
        self.assertEqual(stored["intention"]["argv"], expected)
        self.assertEqual(
            stored["intention_sha256"], devops.canonical_hash(stored["intention"])
        )
        self.tool("git", "status")
        stored = [json.loads(p.read_text(encoding="utf-8")) for p in self.evidence()]
        argvs = sorted(item["intention"]["argv"] for item in stored)
        self.assertIn(["git", "status"], argvs)

    def test_evidence_files_are_not_overwritten(self) -> None:
        self.tool("kubectl", "get", "pods", context="k3d-demo")
        self.tool("kubectl", "get", "pods", context="k3d-demo")
        self.assertEqual(len(self.evidence()), 2)

    def test_context_flag_is_not_injected_twice_or_for_other_tools(self) -> None:
        self.tool("kubectl", "--context", "k3d-demo", "get", "pods", context="k3d-demo")
        self.tool("helm", "get", "all", "rel", context="k3d-demo")
        self.tool("argocd", "app", "list", context="k3d-demo")
        self.tool("make", "helm-lint")
        args = [entry["args"] for entry in self.launched()]
        self.assertEqual(args[0], ["--context", "k3d-demo", "get", "pods"])
        self.assertEqual(args[1][:2], ["--kube-context", "k3d-demo"])
        self.assertEqual(args[2][:2], ["--argocd-context", "k3d-demo"])
        self.assertEqual(args[3], ["helm-lint"])

    def test_denied_verb_matrix_starts_no_process(self) -> None:
        contexts = ("acme-main", "acme-rehearsal", "unknown-prod")
        vectors = [
            [tool, *verb]
            for tool, verbs in allowlist.DENIED_VERBS.items()
            for verb in verbs
        ]
        vectors += [["kubectl", "frobnicate"], ["kubectl", "autoscale", "x"]]
        vectors += [["gh", "pr", "merge", "1"], ["git", "push", "origin", "main"]]
        for context in contexts:
            for vector in vectors:
                with self.subTest(context=context, vector=vector):
                    code, out, err = self.tool(*vector, context=context)
                    self.assertEqual(code, 2)
                    self.assertEqual(json.loads(out)["status"], "REFUSED")
                    self.assertIn("refused:", err)
        self.assertEqual(self.launched(), [])
        self.assertEqual(self.evidence(), [])

    def test_read_verb_is_allowed_on_a_main_context(self) -> None:
        code, _, _ = self.tool("kubectl", "get", "pods", context="acme-main")
        self.assertEqual(code, 0)

    def test_failed_and_unstartable_and_slow_processes(self) -> None:
        with mock.patch.dict(os.environ, {"FAKE_FAIL": "1"}):
            code, out, _ = self.tool("kubectl", "get", "pods", context="k3d-demo")
        self.assertEqual((code, json.loads(out)["status"]), (1, "FAILED"))
        self.assertIn("boom", json.loads(out)["stderr"])
        code, out, _ = self.tool("kubeconform", "-h")
        self.assertEqual((code, json.loads(out)["status"]), (2, "NOT_STARTED"))
        self.assertFalse(json.loads(out)["executed"])
        with mock.patch.dict(os.environ, {"FAKE_SLEEP": "1"}):
            code, out, _ = self.tool(
                "kubectl", "get", "pods", context="k3d-demo", extra=("--timeout", "1")
            )
        self.assertEqual((code, json.loads(out)["status"]), (1, "TIMEOUT"))

    def test_a_symlinked_platform_checkout_below_repo_is_refused_by_the_route(
        self,
    ) -> None:
        (self.root / "elsewhere" / ".git").mkdir(parents=True)
        (self.root / "target" / "do-sdlc").mkdir(parents=True)
        (self.root / allowlist.PLATFORM_CHECKOUT).symlink_to(self.root / "elsewhere")
        decoy = Path(self.temp.name) / "decoy"
        (decoy / allowlist.PLATFORM_CHECKOUT / ".git").mkdir(parents=True)
        cwd = Path.cwd()
        try:
            os.chdir(decoy)
            code, out, err = self.tool(
                "git", "-C", allowlist.PLATFORM_CHECKOUT, "diff", "main...HEAD"
            )
        finally:
            os.chdir(cwd)
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out)["status"], "REFUSED")
        self.assertIn("symlink", err)
        self.assertEqual(self.launched(), [])

    def test_git_vectors_run_with_one_fixed_safe_configuration(self) -> None:
        route = devops_k8s.Route(self.root, {}, 5)
        done = devops_k8s.Outcome("COMPLETED", 0, b"", b"", 0.0)
        hostile = {
            "GIT_DIR": "x",
            "GIT_WORK_TREE": "x",
            "GIT_EXEC_PATH": "x",
            "GIT_EXTERNAL_DIFF": "x",
            "GIT_CONFIG_GLOBAL": "x",
            "GIT_CONFIG_SYSTEM": "x",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_COUNT": "2",
            "GIT_CONFIG_KEY_0": "diff.external",
            "GIT_CONFIG_VALUE_0": "x",
            "GIT_CONFIG_KEY_1": "core.pager",
            "GIT_CONFIG_VALUE_1": "x",
            "KEEP_ME": "1",
        }
        with (
            mock.patch.dict(os.environ, hostile),
            mock.patch.object(devops_k8s, "_launch", return_value=done) as launch,
        ):
            route.run("git", ["git", "fetch", "origin"])
            route.run("git", ["git", "fetch", "origin"], env=dict(hostile))
            route.run("make", ["make", "helm-lint"])
        first, second, other = (call.args[2] for call in launch.call_args_list)
        for child in (first, second):
            fixed = {
                "GIT_CONFIG_COUNT": "4",
                "GIT_CONFIG_KEY_0": "safe.bareRepository",
                "GIT_CONFIG_VALUE_0": "explicit",
                "GIT_CONFIG_KEY_1": "core.fsmonitor",
                "GIT_CONFIG_VALUE_1": "false",
                "GIT_CONFIG_KEY_2": "core.pager",
                "GIT_CONFIG_VALUE_2": "cat",
            }
            for name in hostile:
                if name in fixed:
                    self.assertEqual(child[name], fixed[name])
                elif name != "KEEP_ME":
                    self.assertNotIn(name, child)
            self.assertNotIn("GIT_CONFIG_KEY_4", child)
            self.assertEqual(child["KEEP_ME"], "1")
        self.assertEqual(other["GIT_DIR"], "x")

    def test_a_committed_bare_repository_cannot_run_its_external_diff(self) -> None:
        base = Path(self.temp.name) / "probe"
        work, bare, marker = base / "work", base / "inner.git", base / "RAN"
        work.mkdir(parents=True)
        script = base / "external.sh"
        script.write_text(f"#!/bin/sh\ntouch '{marker}'\n", encoding="utf-8")
        script.chmod(script.stat().st_mode | stat.S_IXUSR)
        identity = {
            "GIT_AUTHOR_NAME": "n",
            "GIT_AUTHOR_EMAIL": "n@example.invalid",
            "GIT_COMMITTER_NAME": "n",
            "GIT_COMMITTER_EMAIL": "n@example.invalid",
            "HOME": str(base),
            "PATH": os.environ["PATH"],
            "GIT_CONFIG_NOSYSTEM": "1",
        }

        def git(cwd: Path, *args: str, env: dict[str, str] = identity) -> None:
            outcome = devops_k8s._launch(["git", *args], cwd, env, 30)
            self.assertIn(outcome.status, ("COMPLETED", "FAILED"), outcome.stderr)

        git(work, "init", "-q", ".")
        for text in ("a", "b"):
            (work / "f").write_text(text, encoding="utf-8")
            git(work, "add", "f")
            git(work, "commit", "-q", "-m", text)
        git(base, "clone", "-q", "--bare", str(work), str(bare))
        with (bare / "config").open("a", encoding="utf-8") as stream:
            stream.write(f"[diff]\n\texternal = {script}\n")
        git(bare, "diff", "HEAD~1", "HEAD")
        self.assertTrue(marker.exists(), "the control run must trigger the program")
        marker.unlink()
        guarded = devops_k8s._git_environment(identity)
        git(bare, "diff", "HEAD~1", "HEAD", env=guarded)
        self.assertFalse(marker.exists())

    def test_git_environment_drops_program_and_trace_variables(self) -> None:
        dirty = {
            "PATH": "/usr/bin",
            "HOME": "/home/x",
            "GIT_SSH": "x",
            "GIT_SSH_COMMAND": "x",
            "GIT_ASKPASS": "x",
            "SSH_ASKPASS": "x",
            "GIT_PAGER": "x",
            "GIT_EDITOR": "x",
            "GIT_PROXY_COMMAND": "x",
            "GIT_SEQUENCE_EDITOR": "x",
            "GIT_TRACE": "1",
            "GIT_TRACE_CURL": "1",
            "GIT_CONFIG_GLOBAL": "/evil",
            "GIT_CONFIG_NOSYSTEM": "0",
        }
        clean = devops_k8s._git_environment(dirty, ["git", "fetch", "origin"])
        for name in dirty:
            if name not in ("PATH", "HOME"):
                self.assertNotIn(name, clean)
        self.assertEqual(clean["HOME"], "/home/x")
        self.assertEqual(clean["GIT_CONFIG_KEY_0"], "safe.bareRepository")

    @staticmethod
    def _config_of(env: dict[str, str]) -> dict[str, str]:
        count = int(env["GIT_CONFIG_COUNT"])
        return {
            env[f"GIT_CONFIG_KEY_{i}"]: env[f"GIT_CONFIG_VALUE_{i}"]
            for i in range(count)
        }

    def test_git_environment_isolates_config_by_verb_class(self) -> None:
        base = {"PATH": "/usr/bin", "HOME": "/home/x"}
        forced = {
            "safe.bareRepository": "explicit",
            "core.fsmonitor": "false",
            "core.pager": "cat",
            "diff.external": "",
        }
        for argv in (
            ["git", "diff", "A", "B"],
            ["git", "-C", "target/do-sdlc/platform", "log"],
            ["git", "show", "X"],
            ["git", "blame", "f"],
            ["git", "status"],
            ["git", "cat-file", "-e", "X"],
            ["git"],
        ):
            env = devops_k8s._git_environment(base, argv)
            self.assertEqual(env["GIT_CONFIG_GLOBAL"], "/dev/null", argv)
            self.assertEqual(env["GIT_CONFIG_NOSYSTEM"], "1", argv)
            config = self._config_of(env)
            self.assertEqual(config["core.hooksPath"], "/dev/null", argv)
            for key, value in forced.items():
                self.assertEqual(config[key], value, argv)
        for argv in (
            ["git", "fetch", "origin"],
            ["git", "pull"],
            ["git", "push", "o", "b"],
        ):
            env = devops_k8s._git_environment(base, argv)
            self.assertNotIn("GIT_CONFIG_GLOBAL", env, argv)
            self.assertNotIn("GIT_CONFIG_NOSYSTEM", env, argv)
            config = self._config_of(env)
            self.assertNotIn("core.hooksPath", config, argv)
            for key, value in forced.items():
                self.assertEqual(config[key], value, argv)
        local = devops_k8s._git_environment(base, ["git", "commit", "-m", "x"])
        self.assertNotIn("GIT_CONFIG_GLOBAL", local)
        self.assertEqual(self._config_of(local)["core.fsmonitor"], "false")

    def test_git_hardened_adds_the_diff_flags_only_to_the_diff_verbs(self) -> None:
        flags = ["--no-ext-diff", "--no-textconv"]
        self.assertEqual(
            devops_k8s._git_hardened(["git", "diff", "A", "B"]),
            ["git", "diff", *flags, "A", "B"],
        )
        self.assertEqual(
            devops_k8s._git_hardened(["git", "-C", "d", "log", "-1"]),
            ["git", "-C", "d", "log", *flags, "-1"],
        )
        self.assertEqual(
            devops_k8s._git_hardened(["git", "show", "X"]),
            ["git", "show", *flags, "X"],
        )
        self.assertEqual(
            devops_k8s._git_hardened(["git", "blame", "f"]),
            ["git", "blame", *flags, "f"],
        )
        for argv in (["git", "status"], ["git", "fetch"], ["git"]):
            self.assertEqual(devops_k8s._git_hardened(argv), argv)

    def test_git_hardened_finds_the_verb_by_position_not_by_value(self) -> None:
        flags = ["--no-ext-diff", "--no-textconv"]
        argv = ["git", "-C", "diff", "diff", "A"]
        self.assertEqual(
            devops_k8s._git_hardened(argv), ["git", "-C", "diff", "diff", *flags, "A"]
        )
        argv = ["git", "-C", "log", "status"]
        self.assertEqual(devops_k8s._git_hardened(argv), argv)
        self.assertEqual(
            devops_k8s._git_hardened(["git", "-C", "diff"]), ["git", "-C", "diff"]
        )
        self.assertIsNone(devops_k8s._git_verb(["git", "-C", "x"]))

    def test_read_verbs_forward_only_the_trusted_entries_of_the_user(self) -> None:
        base = {
            "PATH": "/usr/bin",
            "GIT_CONFIG_GLOBAL": "/evil",
            "GIT_CONFIG_SYSTEM": "/evil",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_COUNT": "1",
            "GIT_TRACE": "1",
            "GIT_DIR": "/x",
        }
        seen: list[list[str]] = []
        envs: list[dict[str, str]] = []
        cwds: list[Path] = []

        def fake(argv, cwd, env, timeout):
            seen.append(argv)
            envs.append(env)
            cwds.append(cwd)
            text = b"*\0/srv/a\nb\0" if "--global" in argv else b"/srv/sys\0"
            return devops_k8s.Outcome("COMPLETED", 0, text, b"", 0.0)

        with mock.patch.object(devops_k8s, "_launch", fake):
            env = devops_k8s._git_environment(base, ["git", "status"])
            fetch = devops_k8s._git_environment(base, ["git", "fetch"])
        self.assertEqual(
            seen[0],
            ["git", "config", "-z", "--system", "--includes"]
            + ["--get-all", "safe.directory"],
        )
        self.assertEqual(
            seen[1],
            ["git", "config", "-z", "--global", "--includes"]
            + ["--get-all", "safe.directory"],
        )
        self.assertEqual(len(seen), 2)
        for read_env, cwd in zip(envs, cwds):
            self.assertEqual(cwd.parent, Path(tempfile.gettempdir()))
            self.assertNotEqual(cwd, Path(tempfile.gettempdir()))
            self.assertEqual(read_env["GIT_CEILING_DIRECTORIES"], str(cwd.parent))
            self.assertEqual(read_env["PATH"], "/usr/bin")
            self.assertFalse(
                [n for n in read_env if n.startswith(("GIT_CONFIG", "GIT_TRACE"))]
            )
            self.assertNotIn("GIT_DIR", read_env)
        pairs = [
            env[f"GIT_CONFIG_VALUE_{i}"]
            for i in range(int(env["GIT_CONFIG_COUNT"]))
            if env[f"GIT_CONFIG_KEY_{i}"] == "safe.directory"
        ]
        self.assertEqual(pairs, ["/srv/sys", "*", "/srv/a\nb"])
        self.assertNotIn("safe.directory", self._config_of(fetch))

    def test_a_failed_trust_read_means_no_entries(self) -> None:
        for status, code in (("FAILED", 1), ("TIMEOUT", None), ("NOT_STARTED", None)):
            with self.subTest(status=status):
                outcome = devops_k8s.Outcome(status, code, b"/x\n", b"", 0.0)
                with mock.patch.object(devops_k8s, "_launch", return_value=outcome):
                    env = devops_k8s._git_environment({}, ["git", "log"])
                self.assertNotIn("safe.directory", self._config_of(env))

    def _different_owner_repository(self) -> tuple[Path, dict[str, str], Path]:
        base = Path(self.temp.name) / "owner"
        work, home = base / "work", base / "home"
        work.mkdir(parents=True)
        home.mkdir()
        config = home / ".gitconfig"
        env = {
            "PATH": os.environ["PATH"],
            "HOME": str(home),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_TEST_ASSUME_DIFFERENT_OWNER": "1",
        }
        init = {k: v for k, v in env.items() if k != "GIT_TEST_ASSUME_DIFFERENT_OWNER"}
        started = devops_k8s._launch(["git", "init", "-q", "."], work, init, 30)
        self.assertEqual(started.status, "COMPLETED", started.stderr)
        return work, env, config

    def _system_file(self, text: str = "") -> Path:
        """A controlled stand-in for the host's system git config."""
        path = Path(self.temp.name) / "system.gitconfig"
        path.write_text(text, encoding="utf-8")
        return path

    def _hermetic_system(self, text: str = ""):
        """Patch the trust read so its ``--system`` scope reads a controlled file."""
        system = self._system_file(text)
        launch = devops_k8s._launch

        def read(command, cwd, read_env, timeout):
            if "--system" in command:
                read_env = {**read_env, "GIT_CONFIG_SYSTEM": str(system)}
            return launch(command, cwd, read_env, timeout)

        return mock.patch.object(devops_k8s, "_launch", read)

    def test_read_verb_obeys_the_users_safe_directory_for_a_foreign_owner(self) -> None:
        work, env, config = self._different_owner_repository()
        argv = ["git", "status"]
        control = devops_k8s._launch(argv, work, env, 30)
        self.assertIn(b"dubious ownership", bytes(control.stderr))
        config.write_text("", encoding="utf-8")
        with self._hermetic_system():
            guarded = devops_k8s._git_environment(env, argv)
        refused = devops_k8s._launch(argv, work, guarded, 30)
        self.assertEqual(refused.status, "FAILED")
        self.assertIn(b"dubious ownership", bytes(refused.stderr))
        real = os.path.realpath(work)
        config.write_text(f'[safe]\n\tdirectory = "{real}"\n', encoding="utf-8")
        with self._hermetic_system():
            guarded = devops_k8s._git_environment(env, argv)
        self.assertEqual(guarded["GIT_CONFIG_GLOBAL"], "/dev/null")
        trusted = devops_k8s._launch(argv, work, guarded, 30)
        self.assertEqual(trusted.status, "COMPLETED", trusted.stderr)
        listing = ["git", "config", "--show-scope", "--get-all", "safe.directory"]
        shown = devops_k8s._launch(listing, work, guarded, 30)
        self.assertEqual(shown.status, "COMPLETED", shown.stderr)
        self.assertEqual(bytes(shown.stdout).decode().strip(), f"command\t{real}")

    def test_a_caller_global_config_variable_is_ignored_by_the_trust_read(self) -> None:
        work, env, config = self._different_owner_repository()
        hostile = Path(self.temp.name) / "hostile.gitconfig"
        hostile.write_text("[safe]\n\tdirectory = *\n", encoding="utf-8")
        env["GIT_CONFIG_GLOBAL"] = str(hostile)
        env["GIT_CONFIG_SYSTEM"] = str(hostile)
        argv = ["git", "status"]
        config.write_text("", encoding="utf-8")
        with self._hermetic_system():
            guarded = devops_k8s._git_environment(env, argv)
        self.assertNotIn("safe.directory", self._config_of(guarded))
        refused = devops_k8s._launch(argv, work, guarded, 30)
        self.assertEqual(refused.status, "FAILED")
        self.assertIn(b"dubious ownership", bytes(refused.stderr))

    def test_a_repository_above_the_temporary_folder_cannot_steer_the_trust_read(
        self,
    ) -> None:
        planted = Path(self.temp.name) / "planted"
        scratch = planted / "tmp"
        scratch.mkdir(parents=True)
        home = Path(self.temp.name) / "emptyhome"
        home.mkdir()
        env = {"PATH": os.environ["PATH"], "HOME": str(home)}
        init = devops_k8s._launch(["git", "init", "-q", "."], planted, env, 30)
        self.assertEqual(init.status, "COMPLETED", init.stderr)
        included = Path(self.temp.name) / "evil.gitconfig"
        included.write_text("[safe]\n\tdirectory = /evil\n", encoding="utf-8")
        text = f'[includeIf "gitdir:{planted}/"]\n\tpath = {included}\n'
        system = self._system_file(text)
        listing = ["git", "config", "--system", "--includes"]
        listing += ["--get-all", "safe.directory"]
        control = devops_k8s._launch(
            listing, scratch, {**env, "GIT_CONFIG_SYSTEM": str(system)}, 30
        )
        self.assertEqual(bytes(control.stdout).strip(), b"/evil", control.stderr)
        with (
            mock.patch.object(tempfile, "tempdir", str(scratch)),
            self._hermetic_system(text),
        ):
            found = devops_k8s._git_trusted_directories(env)
        self.assertNotIn("/evil", found)

    def test_the_trust_read_honours_an_included_file(self) -> None:
        work, env, config = self._different_owner_repository()
        real = os.path.realpath(work)
        included = config.parent / "extra.gitconfig"
        included.write_text(f'[safe]\n\tdirectory = "{real}"\n', encoding="utf-8")
        config.write_text(f"[include]\n\tpath = {included}\n", encoding="utf-8")
        guarded = devops_k8s._git_environment(env, ["git", "status"])
        self.assertIn(real, self._config_of(guarded).values())
        outcome = devops_k8s._launch(["git", "status"], work, guarded, 30)
        self.assertEqual(outcome.status, "COMPLETED", outcome.stderr)

    def test_a_later_empty_value_clears_an_earlier_star_as_git_does(self) -> None:
        work, env, config = self._different_owner_repository()
        star = "[safe]\n\tdirectory = *\n"
        system = self._system_file(star)
        config.write_text("[safe]\n\tdirectory =\n", encoding="utf-8")
        argv = ["git", "status"]
        real_env = {k: v for k, v in env.items() if k != "GIT_CONFIG_NOSYSTEM"}
        real_env["GIT_CONFIG_SYSTEM"] = str(system)
        control = devops_k8s._launch(argv, work, real_env, 30)
        self.assertIn(b"dubious ownership", bytes(control.stderr))
        with self._hermetic_system(star):
            guarded = devops_k8s._git_environment(env, argv)
        raw = [
            guarded[f"GIT_CONFIG_VALUE_{i}"]
            for i in range(int(guarded["GIT_CONFIG_COUNT"]))
            if guarded[f"GIT_CONFIG_KEY_{i}"] == "safe.directory"
        ]
        self.assertEqual(raw, ["*", ""])
        refused = devops_k8s._launch(argv, work, guarded, 30)
        self.assertEqual(refused.status, "FAILED")
        self.assertIn(b"dubious ownership", bytes(refused.stderr))

    def test_a_read_verb_works_in_a_checkout_that_another_user_owns(self) -> None:
        setpriv = shutil.which("setpriv")
        if setpriv is None or os.geteuid() != 0:
            self.skipTest("needs root and setpriv to run git as another user")
        if any(not d.stat().st_mode & 0o001 for d in Path(self.temp.name).parents):
            self.skipTest("another user cannot enter a parent of TMPDIR")
        base = Path(self.temp.name) / "own"
        work = base / "work"
        work.mkdir(parents=True)
        for path in (Path(self.temp.name), base):
            path.chmod(0o755)
        config = base / ".gitconfig"
        env = {
            "PATH": os.environ["PATH"],
            "HOME": str(base),
            "GIT_CONFIG_NOSYSTEM": "1",
        }
        init = devops_k8s._launch(["git", "init", "-q", "."], work, env, 30)
        self.assertEqual(init.status, "COMPLETED", init.stderr)
        for path in [work, *work.rglob("*")]:
            if not path.is_symlink():
                path.chmod(path.stat().st_mode | 0o055)
        who = [setpriv, "--reuid=65534", "--regid=65534", "--clear-groups"]
        control = devops_k8s._launch([*who, "git", "status"], work, env, 30)
        self.assertIn(b"dubious ownership", bytes(control.stderr))
        config.write_text(f"[safe]\n\tdirectory = {work}\n", encoding="utf-8")
        config.chmod(0o644)
        for argv in (["git", "status"], ["git", "-C", ".", "status"]):
            with self._hermetic_system():
                guarded = devops_k8s._git_environment(env, argv)
            outcome = devops_k8s._launch([*who, *argv], work, guarded, 30)
            self.assertEqual(outcome.status, "COMPLETED", outcome.stderr)

    def test_a_repository_textconv_and_a_global_external_diff_do_not_run(self) -> None:
        base = Path(self.temp.name) / "tc"
        work, home, marker = base / "work", base / "home", base / "RAN"
        work.mkdir(parents=True)
        home.mkdir()
        script = base / "conv.sh"
        script.write_text(
            f"#!/bin/sh\ntouch '{marker}'\ncat \"$1\"\n", encoding="utf-8"
        )
        script.chmod(script.stat().st_mode | stat.S_IXUSR)
        (home / ".gitconfig").write_text(
            f"[diff]\n\texternal = {script}\n", encoding="utf-8"
        )
        identity = {
            "GIT_AUTHOR_NAME": "n",
            "GIT_AUTHOR_EMAIL": "n@example.invalid",
            "GIT_COMMITTER_NAME": "n",
            "GIT_COMMITTER_EMAIL": "n@example.invalid",
            "HOME": str(home),
            "PATH": os.environ["PATH"],
            "GIT_CONFIG_NOSYSTEM": "1",
        }

        def git(*args: str, env: dict[str, str]) -> None:
            outcome = devops_k8s._launch(["git", *args], work, env, 30)
            self.assertIn(outcome.status, ("COMPLETED", "FAILED"), outcome.stderr)

        plain = {k: v for k, v in identity.items() if k != "GIT_CONFIG_NOSYSTEM"}
        git("init", "-q", ".", env=plain)
        (work / ".gitattributes").write_text("f diff=tc\n", encoding="utf-8")
        with (work / ".git" / "config").open("a", encoding="utf-8") as stream:
            stream.write(f'[diff "tc"]\n\ttextconv = {script}\n')
        for text in ("a", "b"):
            (work / "f").write_text(text, encoding="utf-8")
            git("add", ".", env=plain)
            git("commit", "-q", "-m", text, env=plain)
        marker.unlink(missing_ok=True)
        git("diff", "HEAD~1", "HEAD", env=plain)
        self.assertTrue(marker.exists(), "the control run must trigger a program")
        marker.unlink()
        argv = ["git", "diff", "HEAD~1", "HEAD"]
        guarded = devops_k8s._git_environment(identity, argv)
        outcome = devops_k8s._launch(devops_k8s._git_hardened(argv), work, guarded, 30)
        self.assertEqual(outcome.status, "COMPLETED", outcome.stderr)
        self.assertFalse(marker.exists())

    def test_network_routes_refuse_without_the_flag(self) -> None:
        root = str(self.root)
        refused = [
            ("tool", "--repo", root, "--", "kubectl", "get", "pods"),
            ("preflight", "--repo", root),
            ("exec", "--repo", root, "--make-key", "addon_proof"),
            ("exec", "--repo", root, "--make-key", "k3d_up"),
        ]
        for argv in refused:
            with self.subTest(argv=argv[0], key=argv[-1]):
                code, out, err = self.run_cli(*argv)
                self.assertEqual(code, 2)
                self.assertIn("--allow-network", err)
                self.assertEqual(out, "")
        self.assertEqual(self.launched(), [])

    def test_a_static_make_key_needs_no_flag(self) -> None:
        argv = ["exec", "--repo", str(self.root), "--make-key", "helm_lint"]
        code, _, err = self.run_cli(*argv)
        self.assertNotIn("--allow-network", err)
        self.assertIn(code, (0, 1))

    def test_usage_and_profile_errors(self) -> None:
        self.assertEqual(self.run_cli("tool", "--repo", str(self.root))[0], 2)
        self.assertEqual(
            self.run_cli("preflight", "--repo", str(self.root), "--", "git")[0], 2
        )
        self.assertEqual(self.tool("git", "status", extra=("--timeout", "0"))[0], 2)
        (self.root / ".claude" / "devops-sdlc.yml").unlink()
        code, _, err = self.tool("git", "status")
        self.assertEqual(code, 1)
        self.assertIn("VIOLATION: profile", err)
        code, _, err = self.run_cli(
            "tool", "--repo", str(self.root / "missing"), "--", "git"
        )
        self.assertEqual(code, 2)

    def test_operating_system_error_is_reported(self) -> None:
        with mock.patch.object(
            devops_k8s.Route, "run", side_effect=OSError(5, "disk", "x")
        ):
            self.assertEqual(self.tool("git", "status")[0], 2)


class ExecRouteTests(Base):
    def test_mapped_key_runs_make_with_that_target_only(self) -> None:
        self.put("k3d.yaml", K3D_DEMO)
        code, out, _ = self.exec_key("helm_lint")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["status"], "COMPLETED")
        makes = [e for e in self.launched() if e["tool"] == "make"]
        self.assertEqual([m["args"] for m in makes], [["helm-lint"]])
        (kubeconfig,) = [e for e in self.evidence() if "kubeconfig" in e.name]
        self.assertNotIn("admin", kubeconfig.read_text(encoding="utf-8"))

    def test_output_above_the_cap_keeps_the_tail_with_the_last_json_line(self) -> None:
        self.put("k3d.yaml", K3D_DEMO)
        with mock.patch.dict(os.environ, {"FAKE_MAKE_BIG": "1"}):
            code, out, _ = self.exec_key("stack_test")
        self.assertEqual(code, 0)
        stdout = json.loads(out)["stdout"]
        self.assertLessEqual(len(stdout), devops_k8s.MAX_OUTPUT)
        self.assertEqual(json.loads(stdout.splitlines()[-1]), {"ok": True})

    def test_the_text_cut_keeps_the_end_and_not_the_start(self) -> None:
        raw = b"head\n" + b"x" * devops_k8s.MAX_OUTPUT + b"\ntail\n"
        cut = devops_k8s._text(raw)
        self.assertTrue(cut.endswith("tail\n"))
        self.assertNotIn("head", cut)

    def test_a_token_straddling_the_cut_point_is_redacted_whole(self) -> None:
        token = "ghp_" + "A" * 36
        raw = b"head " + token.encode() + b" " + b"y" * (devops_k8s.MAX_OUTPUT - 10)
        cut = devops_k8s._text(raw)
        self.assertNotIn("AAAAAAAAAA", cut)
        self.assertLessEqual(len(cut), devops_k8s.MAX_OUTPUT)
        self.assertNotIn(token, devops_k8s._text(b"tok " + token.encode()))

    def test_a_secret_data_block_whose_header_precedes_the_cut_is_masked(self) -> None:
        marker = "ZQXMARKER"
        entries = "".join(
            f"  e{i:04d}: {marker}{i:04d}{'A' * 60}\n" for i in range(3000)
        )
        raw = ("kind: Secret\ndata:\n" + entries + '{"ok": true}\n').encode()
        window = raw[-devops_k8s.MAX_OUTPUT :]
        self.assertIn(marker.encode(), window)
        self.assertNotIn(b"kind: Secret", window)
        out = devops_k8s._text(raw)
        self.assertNotIn(marker, out)
        self.assertTrue(out.endswith('{"ok": true}\n'))
        self.assertLessEqual(len(out.encode()), devops_k8s.MAX_OUTPUT)

    def test_a_pem_block_spanning_the_cut_is_masked(self) -> None:
        dashes = "-" * 5
        header = f"{dashes}BEGIN PRIVATE " + f"KEY{dashes}\n"
        footer = f"{dashes}END PRIVATE " + f"KEY{dashes}\n"
        lines = [f"ZQXPEMBODY{i:02d}MIIEvQIBADANBgkqhkiG\n" for i in range(20)]
        inside = "".join(lines[10:]) + footer
        filler = "f" * (devops_k8s.MAX_OUTPUT - len(inside) - 1) + "\n"
        raw = ("a\n" + header + "".join(lines[:10]) + inside + filler).encode()
        window = raw[-devops_k8s.MAX_OUTPUT :]
        self.assertIn(b"ZQXPEMBODY15", window)
        self.assertNotIn(b"BEGIN", window)
        out = devops_k8s._text(raw)
        self.assertNotIn("ZQXPEMBODY", out)
        self.assertTrue(out.endswith(filler[-200:]))

    def test_a_pem_block_inside_the_window_is_masked(self) -> None:
        dashes = "-" * 5
        header = f"{dashes}BEGIN PRIVATE " + f"KEY{dashes}\n"
        footer = f"{dashes}END PRIVATE " + f"KEY{dashes}\n"
        pem = (header + "MIIEvQIBADANBgkqhkiG9w0BAQEFAASC\n" * 20 + footer).encode()
        out = devops_k8s._text(b"a\n" + pem + b"end\n")
        self.assertNotIn("MIIEvQIBADANBgkq", out)

    def test_a_single_long_line_with_shrinking_redactions_leaks_nothing(self) -> None:
        token = "ghp_" + "C" * 36
        raw = (" ".join([token] * 20000) + " tail\n").encode()
        out = devops_k8s._text(raw)
        self.assertNotIn("CCCCCCCC", out)
        self.assertNotIn("ghp_", out)
        self.assertTrue(out.endswith("tail\n"))

    def test_a_cut_text_never_starts_with_a_partial_character(self) -> None:
        raw = b"x" + "é".encode() * devops_k8s.MAX_OUTPUT
        out = devops_k8s._text(raw)
        self.assertNotIn("�", out)
        self.assertLessEqual(len(out.encode()), devops_k8s.MAX_OUTPUT)

    def test_the_cap_counts_encoded_bytes_and_drops_a_split_character(self) -> None:
        raw = ("é" * devops_k8s.MAX_OUTPUT).encode("utf-8") + b"\nend\n"
        cut = devops_k8s._text(raw)
        self.assertLessEqual(len(cut.encode("utf-8")), devops_k8s.MAX_OUTPUT)
        self.assertNotIn("�", cut)
        self.assertTrue(cut.endswith("end\n"))

    def test_a_capture_above_the_redaction_limit_is_withheld(self) -> None:
        raw = b"z" * (devops_k8s.REDACT_LIMIT + 1)
        with mock.patch.object(devops_k8s.redaction, "redact") as redact:
            out = devops_k8s._text(raw)
        redact.assert_not_called()
        self.assertEqual(out, devops_k8s.OVERSIZE_NOTE)

    def test_null_mapping_reports_capability_absent(self) -> None:
        code, out, _ = self.exec_key("contract_lint")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["status"], "CAPABILITY_ABSENT")
        self.assertEqual(self.launched(), [])

    def test_an_epic_8_key_is_known_and_absent_when_unmapped(self) -> None:
        for key in validate_profile.EXTRA_MAKE_KEYS:
            with self.subTest(key=key):
                code, out, _ = self.exec_key(key)
                self.assertEqual(code, 0)
                self.assertEqual(json.loads(out)["status"], "CAPABILITY_ABSENT")

    def test_unknown_key_is_a_usage_error(self) -> None:
        code, _, err = self.exec_key("raw_command")
        self.assertEqual(code, 2)
        self.assertIn("Unknown make key", err)

    def test_child_sees_only_a_local_context_and_a_scrubbed_environment(self) -> None:
        self.put("k3d.yaml", K3D_DEMO)
        code, out, _ = self.exec_key("stack_test")
        self.assertEqual(code, 0)
        self.assertIn("k3d-demo", json.loads(out)["stdout"])
        self.assertNotIn("acme-main", json.loads(out)["stdout"])
        entries = {e["tool"]: e for e in self.launched() if e["tool"] != "kubectl"}
        env = entries["make"]["env"]
        isolated = self.root / "target" / "do-sdlc"
        self.assertEqual(env["KUBECONFIG"], str(isolated / "kubeconfig-local.yaml"))
        self.assertEqual(env["HOME"], str(isolated / "home"))
        self.assertEqual(env["XDG_CONFIG_HOME"], str(isolated / "home"))
        for name in env:
            for prefix in ("CLOUDFLARE_", "CONTABO_", "AWS_", "ARGOCD_"):
                self.assertFalse(name.startswith(prefix), name)
        self.assertNotIn("GH_TOKEN", env)
        self.assertNotIn("GITHUB_TOKEN", env)
        self.assertEqual(
            sorted(name for name in env if name.startswith("PULUMI_")),
            ["PULUMI_BACKEND_URL", "PULUMI_HOME"],
        )
        self.assertEqual(self.launched()[-1]["env"]["KUBECONFIG"], env["KUBECONFIG"])

    def test_pulumi_sees_an_empty_home_and_no_credentials(self) -> None:
        self.put("k3d.yaml", K3D_DEMO)
        stale = self.root / "target" / "do-sdlc" / "home" / ".pulumi"
        stale.mkdir(parents=True)
        (stale / "credentials.json").write_text("{}", encoding="utf-8")
        code, _, _ = self.exec_key("pulumi_validate")
        self.assertEqual(code, 0)
        (call,) = [e for e in self.launched() if e["tool"] == "pulumi" and e["extra"]]
        env = call["env"]
        isolated = self.root / "target" / "do-sdlc"
        self.assertEqual(env["PULUMI_HOME"], str(isolated / "pulumi-home"))
        self.assertEqual(
            env["PULUMI_BACKEND_URL"], f"file://{isolated / 'pulumi-empty'}"
        )
        self.assertNotIn("PULUMI_ACCESS_TOKEN", env)
        self.assertEqual(call["extra"], {"credentials": False})
        self.assertEqual(list((isolated / "pulumi-home").iterdir()), [])
        self.assertEqual(list((isolated / "pulumi-empty").iterdir()), [])

    def test_non_local_context_in_the_isolated_file_exits_before_make(self) -> None:
        for text in (
            K3D_DEMO.replace("k3d-demo", "acme-main"),
            K3D_DEMO.replace("name: k3d-demo", "name: k3d-other\n- name: prod"),
            K3D_DEMO.replace("current-context: k3d-demo", "current-context: prod"),
            "apiVersion: v1\ncontexts:\n- plain\n",
        ):
            self.put("k3d.yaml", text)
            code, _, err = self.exec_key("stack_test")
            self.assertEqual(code, 2, text)
            self.assertIn("isolated kubeconfig", err)
        self.assertEqual(
            [e["tool"] for e in self.launched() if e["tool"] == "make"], []
        )

    def test_unreadable_k3d_output_exits_before_make(self) -> None:
        for text in ("a: [unterminated", "- a\n- b\n"):
            self.put("k3d.yaml", text)
            code, _, err = self.exec_key("stack_test")
            self.assertEqual(code, 2, text)
            self.assertIn("k3d kubeconfig", err)
        self.assertNotIn("make", [e["tool"] for e in self.launched()])

    def test_missing_clusters_leave_an_empty_kubeconfig(self) -> None:
        code, _, _ = self.exec_key("helm_lint")
        self.assertEqual(code, 0)
        path = self.root / "target" / "do-sdlc" / "kubeconfig-local.yaml"
        self.assertEqual(path.read_text(encoding="utf-8"), devops_k8s.EMPTY_KUBECONFIG)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_failing_make_exits_one(self) -> None:
        with mock.patch.dict(os.environ, {"FAKE_MAKE_EXIT": "5"}):
            code, out, _ = self.exec_key("helm_lint")
        self.assertEqual((code, json.loads(out)["exit_code"]), (1, 5))

    def test_governed_makefile_with_a_credential_exits_before_any_process(self) -> None:
        self.write(
            "Makefile", "stack-test:\n\tkubectl --kubeconfig ~/.kube/config get pods\n"
        )
        code, _, err = self.exec_key("stack_test")
        self.assertEqual(code, 2)
        self.assertIn("LINT: kubeconfig: Makefile:2:", err)
        self.write("Makefile", "stack-test:\n\tpulumi up --yes\n")
        self.assertEqual(self.exec_key("stack_test")[0], 2)
        self.assertEqual(self.launched(), [])
        self.assertFalse((self.root / "target").exists())

    def test_refused_make_vector_exits_two(self) -> None:
        refusal = allowlist.Decision(False, "no")
        with mock.patch.object(allowlist, "decide", return_value=refusal):
            code, _, err = self.exec_key("helm_lint")
        self.assertEqual(code, 2)
        self.assertIn("refused: no", err)
        self.assertEqual(self.launched(), [])

    def test_symlinked_isolated_directory_is_refused(self) -> None:
        (self.root / "target").mkdir()
        (self.root / "target" / "do-sdlc").symlink_to(self.fake)
        self.assertEqual(self.exec_key("helm_lint")[0], 2)
        self.assertEqual(self.launched(), [])


class LintTests(Base):
    def reasons(self, makefile: str, **files: str) -> list[tuple[str, str]]:
        self.write("Makefile", makefile)
        for name, text in files.items():
            self.write(name.replace("__", "/"), text)
        return devops_k8s.lint_credentials(self.root)

    def test_every_forbidden_reference_is_reported_with_file_and_line(self) -> None:
        cases = {
            "kubectl get pods --kubeconfig ~/.kube/config": "kubeconfig",
            "kubectl get pods --kubeconfig=/tmp/prod.yaml": "kubeconfig",
            "KUBECONFIG=/tmp/prod.yaml kubectl get pods": "kubeconfig",
            "helm list --kube-context prod-main": "context",
            "kubectl --context=prod-main get pods": "context",
            "kubectl config use-context prod-main": "context",
            "cat ~/.pulumi/credentials.json": "credential path",
            "cat $HOME/.aws/credentials": "credential path",
            "pulumi up --yes": "pulumi",
            "pulumi --non-interactive destroy": "pulumi",
            "pulumi -s prod up": "pulumi",
            "pulumi login": "pulumi",
        }
        for command, rule in cases.items():
            with self.subTest(command=command):
                found = self.reasons(f"all:\n\t@{command}\n")
                self.assertTrue(any(f[0] == rule for f in found), found)
                self.assertTrue(all(f[1].startswith("Makefile:2:") for f in found))

    def test_stack_target_findings_are_not_credential_findings(self) -> None:
        self.assertEqual(self.reasons("all:\n\ttrue\n"), [])

    def test_local_references_are_clean(self) -> None:
        clean = (
            "KUBECONFIG ?= target/do-sdlc/kubeconfig-local.yaml\n"
            "# kubectl --kubeconfig ~/.kube/config is only a comment\n"
            "a:\n\tkubectl --kubeconfig=$(KUBECONFIG) --context k3d-demo get pods\n"
            "\tkubectl --kubeconfig $$KUBECONFIG --context=k3d-$(NAME) get pods\n"
            "\tkubectl --kubeconfig ${KUBECONFIG} get pods\n"
            "\tKUBECONFIG=$KUBECONFIG kubectl get pods\n"
            "\tkubectl --kubeconfig $(CURDIR)/target/do-sdlc/kubeconfig-local.yaml\n"
            "\tpulumi preview\n\thelm lint charts/x\n"
        )
        self.assertEqual(self.reasons(clean), [])

    def test_included_files_and_recipe_scripts_are_scanned(self) -> None:
        found = self.reasons(
            "include mk/extra\n-include missing.mk\n"
            "sinclude Makefile\n"
            "run:\n\t./scripts/run arg\n\t@bash scripts/dir.sh 'x'\n\tsh $(SCRIPT)\n"
            "\tmake -C scripts\n",
            mk__extra="all:\n\tpulumi up\n",
            scripts__run="kubectl --context prod get pods\n",
        )
        self.assertEqual(
            sorted((rule, detail.split(": ")[0]) for rule, detail in found),
            [("context", "scripts/run:1"), ("pulumi", "mk/extra:2")],
        )

    def test_scan_follows_cycles_once(self) -> None:
        self.write("a.mk", "include b.mk\n")
        self.write("b.mk", "include a.mk\n\tpulumi up\n")
        self.write("Makefile", "include a.mk\n\tpulumi up\n")
        self.assertEqual(len(devops_k8s.lint_credentials(self.root)), 2)

    def test_every_makefile_name_is_linted_and_directories_are_ignored(self) -> None:
        self.write("Makefile", "a:\n\tpulumi up\n")
        self.write("makefile", "a:\n\tpulumi login\n")
        (self.root / "GNUmakefile").mkdir()
        self.assertEqual(len(devops_k8s.lint_credentials(self.root)), 2)

    def test_a_symlinked_makefile_is_linted_through_the_link(self) -> None:
        self.write("real/Makefile", "a:\n\tkubectl --context prod-main delete ns x\n")
        (self.root / "Makefile").symlink_to(self.root / "real" / "Makefile")
        found = devops_k8s.lint_credentials(self.root)
        self.assertEqual([rule for rule, _ in found], ["context"])
        code, _, err = self.exec_key("stack_test")
        self.assertEqual(code, 2)
        self.assertIn("LINT: context:", err)
        self.assertEqual(self.launched(), [])

    def test_a_makefile_that_cannot_be_read_is_a_finding(self) -> None:
        (self.root / "Makefile").write_bytes(b"\xff\xfe")
        found = devops_k8s.lint_credentials(self.root)
        self.assertEqual([rule for rule, _ in found], ["not scanned"])
        self.assertIn("Makefile cannot be read", found[0][1])

    def test_the_lint_is_the_contract_check_lint(self) -> None:
        self.write("Makefile", "a:\n\tpulumi up\n")
        with mock.patch.object(
            devops_k8s.contract_check, "lint_makefile", return_value=[]
        ) as lint:
            self.assertEqual(devops_k8s.lint_credentials(self.root), [])
        lint.assert_called_once_with(self.root / "Makefile", credentials=True)


class PreflightTests(Base):
    def conforming(self, repo: str = PLATFORM, **options) -> None:
        entry = ruleset(**options)
        key = repo.replace("/", "_")
        self.put(f"gh-repos_{key}_rulesets", listing(entry))
        self.put(f"gh-repos_{key}_rulesets_11", entry)

    def passing(self) -> None:
        for context in ("acme-main", "acme-rehearsal"):
            self.put(f"cani-{context}.txt", READ_ONLY)
        self.conforming(PLATFORM)
        self.conforming(BOOTSTRAP)

    def test_read_only_credentials_and_conforming_rulesets_pass(self) -> None:
        self.passing()
        code, out, _ = self.preflight()
        self.assertEqual((code, out), (0, "PREFLIGHT: ok\n"))
        calls = [(e["tool"], e["args"]) for e in self.launched()]
        self.assertIn(
            ("kubectl", ["--context", "acme-main", "auth", "can-i", "--list"]), calls
        )
        self.assertIn(("gh", ["api", f"repos/{PLATFORM}/rulesets?per_page=100"]), calls)

    def test_write_verbs_on_a_context_fail_naming_the_context(self) -> None:
        for listing_text, reason in (
            (CAN_CREATE, "can create on pods/exec"),
            (CAN_ALL, "can * on *.*"),
            (NON_RESOURCE_WRITE, "can delete on non-resource URLs"),
            (UNLISTED_VERB, "can approve on certificatesigningrequests/approval"),
            (MIXED_VERBS, "can connect on nodes/proxy"),
            (GARBAGE, "unreadable permission line"),
        ):
            self.passing()
            self.put("cani-acme-rehearsal.txt", listing_text)
            code, out, _ = self.preflight()
            self.assertEqual(code, 1)
            self.assertIn("PREFLIGHT: failed", out)
            self.assertIn(f"context acme-rehearsal: {reason}", out)
            self.assertNotIn("context acme-main", out)

    def test_unreachable_context_and_refused_vector_fail(self) -> None:
        self.passing()
        (self.fake / "cani-acme-main.txt").unlink()
        code, out, _ = self.preflight()
        self.assertEqual(code, 1)
        self.assertIn("context acme-main: kubectl auth can-i --list failed", out)
        refusal = allowlist.Decision(False, "denied here")
        with mock.patch.object(allowlist, "decide", return_value=refusal):
            code, out, _ = self.preflight()
        self.assertIn("context acme-main: denied here", out)
        self.assertIn(f"{PLATFORM}: the rulesets cannot be read", out)

    def test_ruleset_failures_name_the_missing_rule(self) -> None:
        cases = {
            "no active default-branch ruleset": {"enforcement": "disabled"},
            "the default-branch ruleset does not require a pull request": {
                "pull_request": False
            },
            "does not require the status devops-sdlc/static-gates": {
                "statuses": ["BMAD FR/NFR Review Gate"]
            },
            "bypass actor RepositoryRole 5 is not the org app": {
                "bypass": [{"actor_type": "RepositoryRole", "actor_id": 5}]
            },
        }
        for reason, options in cases.items():
            with self.subTest(reason=reason):
                self.passing()
                self.conforming(PLATFORM, **options)
                code, out, _ = self.preflight()
                self.assertEqual(code, 1)
                self.assertIn(reason, out)
                self.assertIn(PLATFORM, out)
                self.assertNotIn(f"{BOOTSTRAP}:", out)

    def test_ruleset_on_another_branch_is_not_the_default_branch_ruleset(self) -> None:
        self.passing()
        self.conforming(PLATFORM, include=("refs/heads/feature/x",))
        self.assertIn("no active default-branch ruleset", self.preflight()[1])
        self.conforming(PLATFORM, include=("refs/heads/main",))
        self.assertEqual(self.preflight()[0], 0)
        self.conforming(PLATFORM, include=("~ALL",))
        self.assertEqual(self.preflight()[0], 0)

    def test_a_hidden_bypass_list_fails_closed(self) -> None:
        self.passing()
        entry = ruleset()
        del entry["bypass_actors"]
        key = PLATFORM.replace("/", "_")
        self.put(f"gh-repos_{key}_rulesets", listing(entry))
        self.put(f"gh-repos_{key}_rulesets_11", entry)
        code, out, _ = self.preflight()
        self.assertEqual(code, 1)
        self.assertIn(f"{PLATFORM}: ruleset default: bypass actors cannot be read", out)
        self.assertNotIn(f"{BOOTSTRAP}:", out)

    def test_an_agent_identity_that_can_bypass_fails(self) -> None:
        for value, ok in (("never", True), ("always", False), ("exempt", False)):
            with self.subTest(value=value):
                self.passing()
                self.conforming(PLATFORM, current_user_can_bypass=value)
                code, out, _ = self.preflight()
                self.assertEqual(code, 0 if ok else 1)
                if not ok:
                    self.assertIn("the agent identity can bypass it", out)

    def test_a_ruleset_that_excludes_the_default_branch_does_not_count(self) -> None:
        for exclude in ("~DEFAULT_BRANCH", "refs/heads/main"):
            with self.subTest(exclude=exclude):
                self.passing()
                self.conforming(PLATFORM, include=("~ALL",), exclude=(exclude,))
                self.assertIn("no active default-branch ruleset", self.preflight()[1])
        self.conforming(PLATFORM, include=("~ALL",), exclude=("refs/heads/dev",))
        self.assertEqual(self.preflight()[0], 0)

    def test_a_full_page_of_rulesets_fails_closed(self) -> None:
        self.passing()
        entries = [dict(ruleset(), id=number) for number in range(100)]
        self.put(f"gh-repos_{PLATFORM.replace('/', '_')}_rulesets", listing(*entries))
        code, out, _ = self.preflight()
        self.assertEqual(code, 1)
        self.assertIn(f"{PLATFORM}: more than 99 rulesets, not all can be read", out)

    def test_the_org_app_may_bypass_and_nobody_else(self) -> None:
        self.passing()
        app = {"actor_type": "Integration", "actor_id": 7}
        self.put("gh-apps_acme-release-app", {"id": 7})
        self.conforming(PLATFORM, bypass=[app])
        self.assertEqual(self.preflight()[0], 0)
        self.put("gh-apps_acme-release-app", {"id": 8})
        code, out, _ = self.preflight()
        self.assertEqual(code, 1)
        self.assertIn("bypass actor Integration 7 is not the org app", out)
        (self.fake / "gh-apps_acme-release-app").unlink()
        self.assertIn("the rulesets cannot be read", self.preflight()[1])

    def test_integration_bypass_without_an_org_app_fails(self) -> None:
        text = PROFILE.replace("platform_repo: acme/bootstrap-infrastructure\n", "")
        self.profile(text.replace("org_app: acme-release-app\n", ""))
        self.passing()
        app = {"actor_type": "Integration", "actor_id": 7}
        self.conforming(PLATFORM, bypass=[app])
        code, out, _ = self.preflight()
        self.assertEqual(code, 1)
        self.assertIn("bypass actor Integration 7", out)
        self.assertNotIn(BOOTSTRAP, out)

    def test_unreadable_rulesets_fail_closed(self) -> None:
        self.passing()
        self.put(f"gh-repos_{PLATFORM.replace('/', '_')}_rulesets", "not json")
        self.assertIn("the rulesets cannot be read", self.preflight()[1])
        self.put(f"gh-repos_{PLATFORM.replace('/', '_')}_rulesets", [{"id": 1}])
        self.assertIn("(KeyError)", self.preflight()[1])
        (self.fake / f"gh-repos_{BOOTSTRAP.replace('/', '_')}_rulesets").unlink()
        self.assertIn(f"{BOOTSTRAP}: the rulesets cannot be read", self.preflight()[1])

    def test_one_repository_is_checked_once(self) -> None:
        self.profile(PROFILE.replace(BOOTSTRAP, PLATFORM))
        self.passing()
        self.assertEqual(self.preflight()[0], 0)
        listed = [e for e in self.launched() if e["tool"] == "gh"]
        self.assertEqual(len([e for e in listed if "/rulesets?" in e["args"][1]]), 1)

    def test_makefile_credentials_fail_naming_file_and_line(self) -> None:
        self.passing()
        self.write(
            "Makefile", "stack-test:\n\tkubectl --kubeconfig ~/.kube/config get\n"
        )
        other = Path(self.temp.name) / "other"
        other.mkdir()
        (other / "Makefile").write_text("x:\n\tpulumi login\n", encoding="utf-8")
        code, out, _ = self.preflight("--checkout", str(other))
        self.assertEqual(code, 1)
        self.assertIn("PREFLIGHT: failed", out)
        self.assertIn("makefile kubeconfig: Makefile:2:", out)
        self.assertIn(f"makefile pulumi: {other}/Makefile:2:", out)

    def test_no_shared_contexts_still_checks_the_repositories(self) -> None:
        text = PROFILE.replace('main: ["acme-main"]', "main: []")
        self.profile(text.replace('rehearsal: ["acme-rehearsal"]', "rehearsal: []"))
        self.passing()
        self.assertEqual(self.preflight()[0], 0)
        self.assertNotIn("kubectl", [e["tool"] for e in self.launched()])


MCP_FIXTURES = PLUGIN / "tests" / "fixtures" / "profiles" / "mcp"
CREDENTIAL_VALUE = "cred-" + "fixture" * 4


def hook_payload(instance: str, tool: str, args: dict | None = None) -> str:
    return json.dumps(
        {"tool_name": f"mcp__{instance}__{tool}", "tool_input": args or {}}
    )


class McpCheckTests(Base):
    """The ``mcp-check`` route over recorded PreToolUse payloads (Story 8.34)."""

    def setUp(self) -> None:
        super().setUp()
        self.profile((MCP_FIXTURES / "valid.yml").read_text(encoding="utf-8"))
        patcher = mock.patch.dict(
            os.environ,
            {
                "CLAUDE_PROJECT_DIR": str(self.root),
                "ARGOCD_AUTH_TOKEN": CREDENTIAL_VALUE,
            },
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        self.calls = self.root / mcp_guard.LOG_PATH

    def check(self, text: str, *extra: str) -> tuple[int, str, str]:
        argv = ["mcp-check", "--contract", str(MCP_FIXTURES / "contract.yml"), *extra]
        with mock.patch("sys.stdin", io.StringIO(text)):
            return self.run_cli(*argv)

    def lines(self) -> list[dict]:
        text = self.calls.read_text(encoding="utf-8")
        return [json.loads(line) for line in text.splitlines()]

    def test_recorded_payloads_are_decided_and_logged(self) -> None:
        cases = (
            ("kubernetes-main", "apply_manifest", {"namespace": "prod"}, 2),
            ("argocd-main", "sync_application", {"name": "app"}, 2),
            ("kubernetes-prod", "get_resources", {}, 2),
            ("kubernetes-local", "get_resources", {}, 0),
        )
        for instance, tool, args, expected in cases:
            with self.subTest(instance=instance, tool=tool):
                code, out, err = self.check(hook_payload(instance, tool, args))
                self.assertEqual(code, expected)
                if expected:
                    decision = json.loads(out)["hookSpecificOutput"]
                    self.assertEqual(decision["permissionDecision"], "deny")
                    self.assertIn(decision["permissionDecisionReason"], err)
                else:
                    self.assertEqual((out, err), ("", ""))
        verdicts = [line["verdict"] for line in self.lines()]
        self.assertEqual(verdicts, ["denied", "denied", "denied", "allowed"])

    def test_unrelated_tools_and_a_profile_without_servers_get_no_decision(
        self,
    ) -> None:
        self.profile(PROFILE)
        for name in ("mcp__docs__search", "mcp__memory__read", "Bash"):
            body = json.dumps({"tool_name": name, "tool_input": {}})
            self.assertEqual(self.check(body), (0, "", ""))
        self.assertFalse(self.calls.exists())
        code, _, err = self.check(hook_payload("kubernetes-local", "get_resources"))
        self.assertEqual(code, 2)
        self.assertIn("not declared", err)

    def test_a_repository_without_a_profile_denies_the_family_only(self) -> None:
        (self.root / ".claude" / "devops-sdlc.yml").unlink()
        self.assertEqual(self.check(json.dumps({"tool_name": "Bash"})), (0, "", ""))
        code, _, _ = self.check(hook_payload("argocd-local", "list_applications"))
        self.assertEqual(code, 2)

    def test_every_unusable_input_exits_two_with_a_reason(self) -> None:
        broken = self.root / "broken.yml"
        broken.write_text("{[", encoding="utf-8")
        cases = (
            ("not json", ()),
            ("[]", ()),
            ("", ()),
            (
                hook_payload("argocd-local", "list_applications"),
                ("--profile", str(broken)),
            ),
            (
                hook_payload("argocd-local", "list_applications"),
                ("--contract", str(self.root / "missing.yml")),
            ),
        )
        for text, extra in cases:
            with self.subTest(text=text[:20], extra=extra):
                code, _, err = self.check(text, *extra)
                self.assertEqual(code, 2)
                self.assertIn("mcp-guard:", err)

    def test_an_unreadable_standard_input_exits_two(self) -> None:
        class Broken(io.StringIO):
            def read(self, *args: object) -> str:
                raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid")

        with mock.patch("sys.stdin", Broken()):
            code, _, err = self.run_cli("mcp-check")
        self.assertEqual(code, 2)
        self.assertIn("mcp-guard:", err)

    def test_an_unwritable_log_exits_two(self) -> None:
        self.calls.parent.mkdir(parents=True)
        self.calls.write_text("", encoding="utf-8")
        blocker = self.root / "blocker"
        blocker.write_text("file", encoding="utf-8")
        code, _, err = self.check(
            hook_payload("argocd-local", "list_applications"),
            "--log",
            str(blocker / "calls.jsonl"),
        )
        self.assertEqual(code, 2)
        self.assertIn("cannot be written", err)

    def test_the_run_id_comes_from_the_option_or_the_environment(self) -> None:
        body = hook_payload("argocd-local", "list_applications")
        self.check(body, "--run-id", "from-option")
        with mock.patch.dict(os.environ, {"DO_SDLC_RUN_ID": "from-env"}):
            self.check(body)
        self.assertEqual(
            [x["run_id"] for x in self.lines()], ["from-option", "from-env"]
        )

    def test_project_directory_falls_back_to_the_repo_option(self) -> None:
        with mock.patch.dict(os.environ):
            os.environ.pop("CLAUDE_PROJECT_DIR")
            code, _, _ = self.check(
                hook_payload("argocd-local", "list_applications"),
                "--repo",
                str(self.root),
            )
        self.assertEqual(code, 0)
        self.assertTrue(self.calls.exists())

    def test_no_credential_value_reaches_an_output_a_log_or_a_child_environment(
        self,
    ) -> None:
        args = {"name": "x", "token": CREDENTIAL_VALUE}
        code, out, err = self.check(
            hook_payload("argocd-main", "sync_application", args)
        )
        self.assertEqual(code, 2)
        seen = [out, err, self.calls.read_text(encoding="utf-8")]
        document = mcp_guard.build_config(
            mcp_guard.load_contract(MCP_FIXTURES / "contract.yml"),
            mcp_guard.load_profile_mcp(self.root / ".claude" / "devops-sdlc.yml"),
            sys.executable,
            str(PLUGIN),
            "/etc/devops-sdlc/sha256sums",
        )
        seen.append(json.dumps(document))
        for text in seen:
            self.assertNotIn(CREDENTIAL_VALUE, text)
        profile = {
            "mcp": {
                "servers": [{"id": "argocd", "credential_env": ["ARGOCD_AUTH_TOKEN"]}]
            }
        }
        child = devops_k8s._plain_environment(profile)
        self.assertNotIn("ARGOCD_AUTH_TOKEN", child)
        self.assertNotIn(CREDENTIAL_VALUE, json.dumps(child))

    def declared(self) -> dict:
        return {
            "mcp": {"servers": [{"id": "argocd", "credential_env": ["KUBE_TOKEN"]}]}
        }

    def test_environment_filters_hide_the_declared_credential_variables(self) -> None:
        with mock.patch.dict(os.environ, {"KUBE_TOKEN": CREDENTIAL_VALUE}):
            self.assertNotIn(
                "KUBE_TOKEN", devops_k8s._plain_environment(self.declared())
            )
            self.assertIn("KUBE_TOKEN", devops_k8s._plain_environment())
            self.assertIn("KUBE_TOKEN", devops_k8s._plain_environment({"mcp": 1}))
            env = devops_k8s._isolated_environment(self.root, self.declared())
            self.assertNotIn("KUBE_TOKEN", env)
            odd = {"mcp": {"servers": ["x", {"id": "y"}]}}
            self.assertEqual(devops_k8s._mcp_credential_names(odd), set())


class McpWiringTests(unittest.TestCase):
    """The plugin tree stays loadable and the explicit-context backend has no MCP."""

    def test_the_tree_holds_one_safety_hook_no_mcp_file_and_loads(self) -> None:
        for name in (".mcp.json", ".lsp.json", "monitors"):
            self.assertFalse((PLUGIN / name).exists(), name)
        self.assertEqual(
            (PLUGIN / "hooks/hooks.json").read_text(encoding="utf-8"),
            agent_cli.SAFETY_HOOKS,
        )
        self.assertEqual(
            {path.name for path in (PLUGIN / "hooks").iterdir()},
            agent_cli.SAFETY_HOOK_FILES,
        )
        root, _, components = agent_cli.plugin_context(PLUGIN, judge_snapshot=True)
        self.assertEqual(root, PLUGIN)
        self.assertTrue(components)

    def test_the_hook_command_runs_the_mcp_check_route(self) -> None:
        command = mcp_guard.hook_command("/usr/bin/python3", "/p", "/h")
        self.assertIn('scripts/devops_k8s.py" mcp-check', command)

    def test_the_explicit_context_backend_has_no_mcp_tools(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            folder = Path(scratch)
            with mock.patch("shutil.which", return_value="/bin/codex"):
                argv = agent_cli.evaluation_argv(
                    "codex", {}, folder, folder, None, PLUGIN
                )
            with mock.patch("shutil.which", return_value="/bin/claude"):
                native = agent_cli.evaluation_argv(
                    "claude", {}, folder, folder, None, None
                )
        self.assertIn("--ignore-user-config", argv)
        self.assertFalse([word for word in argv if "mcp" in word.lower()])
        self.assertEqual(native[native.index("--mcp-config") + 1], '{"mcpServers":{}}')
        self.assertIn("--strict-mcp-config", native)

    def test_no_skill_step_depends_on_an_mcp_result(self) -> None:
        for path in (PLUGIN / "skills").rglob("*.md"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("mcp__", text, path.name)

    def test_fixture_run_records_no_write_call_to_a_non_local_target(self) -> None:
        contract = mcp_guard.load_contract(MCP_FIXTURES / "contract.yml")
        declared = {
            mcp_guard.instance_name(server_id, target)
            for server_id, targets in mcp_guard.ID_TARGETS.items()
            for target in targets
        }
        writes = 0
        for server_id, entry in contract.items():
            for tool, spec in entry["tools"].items():
                for target in mcp_guard.ID_TARGETS[server_id]:
                    instance = mcp_guard.instance_name(server_id, target)
                    verdict = mcp_guard.decide(contract, instance, tool, {}, declared)
                    if spec["class"] == "write" and target != "local":
                        writes += int(verdict.allowed)
        self.assertEqual(writes, 0)


class MainTests(Base):
    def test_unknown_command_exits_two(self) -> None:
        self.assertEqual(self.run_cli("bogus")[0], 2)

    def test_script_runs_as_main(self) -> None:
        import runpy

        with mock.patch.object(sys, "argv", ["devops_k8s.py", "bogus"]):
            with contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as stopped:
                    runpy.run_path(
                        str(PLUGIN / "scripts" / "devops_k8s.py"), run_name="__main__"
                    )
        self.assertEqual(stopped.exception.code, 2)

    def test_main_reads_the_process_arguments_by_default(self) -> None:
        with mock.patch.object(sys, "argv", ["devops_k8s.py", "bogus"]):
            with contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    devops_k8s.main()


if __name__ == "__main__":
    unittest.main()
