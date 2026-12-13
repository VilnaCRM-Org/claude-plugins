"""Tests for the tool allowlist and write-path guard (Story 2.5)."""

from __future__ import annotations

import io
import json
import runpy
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))

import allowlist as al  # noqa: E402

VALID = PLUGIN / "tests" / "fixtures" / "profiles" / "valid.yml"
PROFILE = {
    "contexts": {
        "local": ["k3d-*"],
        "main": ["acme-main"],
        "rehearsal": [{"name": "acme-rehearsal", "writable": False}],
    }
}
LOCAL = "k3d-dev"
MAIN = "acme-main"
REHEARSAL = "acme-rehearsal"
SHARED_CONTEXTS = (MAIN, REHEARSAL)
READ_CONTEXTS = (MAIN, REHEARSAL)


def decide(*argv: str, context: str | None = None, profile=PROFILE) -> al.Decision:
    return al.decide(list(argv), context, profile)


def run(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = al.main(argv)
    return code, out.getvalue(), err.getvalue()


class ClassifyTests(unittest.TestCase):
    def test_lists_and_patterns(self):
        self.assertEqual(al.classify(LOCAL, PROFILE), "local")
        self.assertEqual(al.classify(MAIN, PROFILE), "main")
        self.assertEqual(al.classify(REHEARSAL, PROFILE), "rehearsal")
        self.assertEqual(al.classify("other", PROFILE), "unknown")

    def test_shared_lists_win_over_local_patterns(self):
        profile = {"contexts": {"local": ["*"], "main": ["prod"]}}
        self.assertEqual(al.classify("prod", profile), "main")

    def test_missing_profile_parts_fail_closed(self):
        self.assertEqual(al.classify(LOCAL, None), "unknown")
        self.assertEqual(al.classify(LOCAL, {}), "unknown")
        self.assertEqual(al.classify(LOCAL, {"contexts": {}}), "unknown")


class VectorTests(unittest.TestCase):
    def test_empty_and_non_text_vectors(self):
        self.assertFalse(al.decide([], None, PROFILE).allowed)
        self.assertFalse(al.decide(["kubectl", 3], None, PROFILE).allowed)

    def test_unlisted_tools_and_pulumi(self):
        for tool in ("curl", "terraform", "bash", "/usr/bin/kubectl"):
            with self.subTest(tool=tool):
                self.assertFalse(decide(tool, "x").allowed)
        for verb in al.DENIED_VERBS["pulumi"]:
            with self.subTest(verb=verb):
                verdict = decide("pulumi", *verb)
                self.assertFalse(verdict.allowed)
                self.assertIn("credential", verdict.reason)
        self.assertFalse(decide("pulumi", "preview").allowed)

    def test_offline_tools(self):
        for tool in (
            "kubeconform",
            "kube-linter",
            "policy-tester",
            "trivy",
            "promtool",
        ):
            self.assertTrue(decide(tool, "x").allowed, tool)
        self.assertTrue(decide("conftest", "test", "x").allowed)
        self.assertFalse(decide("conftest", "push", "x").allowed)

    def test_cosign_reads_only(self):
        self.assertTrue(decide("cosign", "verify", "img").allowed)
        self.assertFalse(decide("cosign", "sign", "img").allowed)
        self.assertFalse(decide("cosign").allowed)

    def test_make_takes_bare_targets_only(self):
        self.assertTrue(decide("make", "helm-lint", "stack_test").allowed)
        for bad in (("make",), ("make", "-f", "x"), ("make", "KUBECONFIG=/x", "t")):
            with self.subTest(bad=bad):
                self.assertFalse(decide(*bad).allowed)
        self.assertFalse(decide("make", "../x").allowed)


class ClusterToolTests(unittest.TestCase):
    def argv(self, tool: str, context: str, verb: tuple[str, ...]) -> list[str]:
        return [tool, "--context", context, *verb, "x"]

    def test_denied_verb_matrix_is_refused_on_every_shared_context(self):
        for tool in ("kubectl", "helm", "argocd"):
            for verb in al.DENIED_VERBS[tool]:
                for context in SHARED_CONTEXTS:
                    with self.subTest(tool=tool, verb=verb, context=context):
                        verdict = al.decide(
                            self.argv(tool, context, verb), None, PROFILE
                        )
                        self.assertFalse(verdict.allowed)
                        self.assertIn("write verb", verdict.reason)

    def test_unlisted_write_verbs_are_refused_by_the_read_set(self):
        unlisted = {
            "kubectl": (
                ("autoscale",),
                ("proxy",),
                ("frobnicate",),
                ("argo", "rollouts", "promote"),
                ("argo", "rollouts", "abort"),
                ("argo", "rollouts", "undo"),
                ("argo", "rollouts", "retry"),
                ("argo", "rollouts", "restart"),
                ("argo", "rollouts", "set-image"),
                ("auth", "whoami"),
                ("argo", "other"),
            ),
            "helm": (("test",), ("repo", "update")),
            "argocd": (
                ("app", "edit"),
                ("app", "unset"),
                ("app", "delete-resource"),
                ("app", "set-x"),
                ("appset", "create"),
                ("cluster", "add"),
                ("repo", "add"),
                ("account", "update-password"),
                ("login",),
            ),
        }
        for tool, verbs in unlisted.items():
            for verb in verbs:
                for context in (*SHARED_CONTEXTS, "unknown-ctx"):
                    with self.subTest(tool=tool, verb=verb, context=context):
                        verdict = al.decide(
                            self.argv(tool, context, verb), None, PROFILE
                        )
                        self.assertFalse(verdict.allowed)

    def test_unlisted_verbs_get_the_read_set_reason(self):
        verdict = decide("kubectl", "--context", MAIN, "frobnicate")
        self.assertIn("not in the read set", verdict.reason)

    def test_read_verbs_are_allowed_on_shared_contexts(self):
        for tool, verbs in al.READ_VERBS.items():
            for verb in verbs:
                for context in READ_CONTEXTS:
                    with self.subTest(tool=tool, verb=verb, context=context):
                        argv = self.argv(tool, context, verb)
                        self.assertTrue(al.decide(argv, None, PROFILE).allowed)

    def test_any_verb_is_allowed_on_a_local_context(self):
        for tool in ("kubectl", "helm", "argocd"):
            for verb in al.DENIED_VERBS[tool]:
                argv = self.argv(tool, LOCAL, verb)
                self.assertTrue(al.decide(argv, None, PROFILE).allowed)
        self.assertTrue(decide("kubectl", "--context", LOCAL, "frobnicate").allowed)

    def test_context_may_come_from_the_caller_or_the_flag_forms(self):
        self.assertTrue(decide("kubectl", "get", "pods", context=MAIN).allowed)
        self.assertFalse(decide("kubectl", "apply", "-f", "x", context=MAIN).allowed)
        self.assertTrue(decide("kubectl", f"--context={MAIN}", "get", "pods").allowed)
        self.assertTrue(decide("helm", "--kube-context", MAIN, "list").allowed)
        self.assertTrue(
            decide("argocd", "--argocd-context", MAIN, "app", "get").allowed
        )
        same = decide("kubectl", "--context", MAIN, "get", context=MAIN)
        self.assertTrue(same.allowed)

    def test_missing_and_unknown_contexts_are_refused(self):
        for argv in (
            ("kubectl", "get", "pods"),
            ("kubectl", "--context", "stranger", "get", "pods"),
            ("kubectl", "--context", "stranger", "apply", "-f", "x"),
            ("helm", "install", "x"),
            ("argocd", "app", "get", "x"),
        ):
            with self.subTest(argv=argv):
                self.assertFalse(decide(*argv).allowed)
        self.assertIn("unknown is non-local", decide("kubectl", "get").reason)
        unknown = decide("kubectl", "--context", "stranger", "get")
        self.assertIn("no profile list", unknown.reason)

    def test_conflicting_or_empty_contexts_are_refused(self):
        mixed = decide("kubectl", "--context", LOCAL, "get", "--context", MAIN)
        self.assertIn("conflicting", mixed.reason)
        self.assertFalse(
            decide("kubectl", "get", context=LOCAL, profile=PROFILE) is None
        )
        clash = decide("kubectl", "--context", LOCAL, "get", context=MAIN)
        self.assertFalse(clash.allowed)
        self.assertIn("empty", decide("kubectl", "--context", "", "get").reason)
        self.assertIn("empty", decide("kubectl", "get", "--context").reason)

    def test_a_late_context_flag_cannot_override_the_decided_one(self):
        verdict = decide("kubectl", "--context", MAIN, "get", "--context", LOCAL)
        self.assertFalse(verdict.allowed)

    def test_global_flags_before_the_verb(self):
        ok = decide(
            "kubectl", "-n", "x", "--namespace=y", "--debug", "get", context=MAIN
        )
        self.assertTrue(ok.allowed)
        self.assertTrue(
            decide("kubectl", "--kubeconfig", "f", "get", context=MAIN).allowed
        )
        self.assertTrue(
            decide("kubectl", "--kubeconfig=f", "get", context=MAIN).allowed
        )

    def test_local_context_refuses_cluster_redirecting_flags(self):
        vectors = (
            ("kubectl", "apply", "-f", "x", "--server=https://prod.example:6443"),
            ("kubectl", "apply", "-f", "x", "--cluster", "prod"),
            ("kubectl", "--kubeconfig", "/prod.yaml", "apply", "-f", "x"),
            ("helm", "install", "x", "c", "--kubeconfig", "/prod"),
            ("argocd", "app", "sync", "x", "--server", "argocd.prod"),
            ("kubectl", "get", "pods", "-s", "https://prod"),
        )
        for vector in vectors:
            with self.subTest(vector=vector):
                verdict = decide(*vector, context=LOCAL)
                self.assertFalse(verdict.allowed)
                self.assertIn("redirect", verdict.reason)
        self.assertTrue(decide("kubectl", "apply", "-f", "x", context=LOCAL).allowed)

    def test_unknown_flags_before_the_verb_cannot_hide_a_verb(self):
        trick = decide("kubectl", "--as", "get", "delete", "x", context=MAIN)
        self.assertFalse(trick.allowed)
        self.assertFalse(decide("kubectl", "--debug=1", "get", context=MAIN).allowed)
        self.assertFalse(decide("kubectl", context=MAIN).allowed)
        self.assertFalse(decide("kubectl", "-n", context=MAIN).allowed)

    def test_flags_between_multiword_verbs_are_refused(self):
        verdict = decide("kubectl", "auth", "--x", "can-i", context=MAIN)
        self.assertFalse(verdict.allowed)

    def test_offline_helm_verbs_need_no_context(self):
        for verb in ("lint", "template", "show", "verify", "dependency"):
            self.assertTrue(decide("helm", verb, "chart").allowed, verb)
        self.assertFalse(decide("helm", "pull", "chart").allowed)


class TiltAndK3dTests(unittest.TestCase):
    def test_tilt_runs_only_against_local_contexts(self):
        self.assertTrue(decide("tilt", "up", context=LOCAL).allowed)
        self.assertTrue(decide("tilt", "up", "--context", LOCAL).allowed)
        self.assertFalse(decide("tilt", "up", "--context", MAIN).allowed)
        self.assertFalse(decide("tilt", "up", "--context", "stranger").allowed)
        self.assertFalse(decide("tilt", "up").allowed)
        self.assertFalse(decide("tilt", "up", "--context", LOCAL, context=MAIN).allowed)

    def test_k3d_runs_only_against_local_clusters(self):
        self.assertTrue(decide("k3d", "cluster", "create", "dev").allowed)
        self.assertTrue(decide("k3d", "version").allowed)
        self.assertTrue(decide("k3d", "cluster", "list", "--context", LOCAL).allowed)
        self.assertFalse(decide("k3d", "cluster", "list", "--context", MAIN).allowed)
        self.assertFalse(decide("k3d", "cluster", "get", MAIN).allowed)
        self.assertFalse(decide("k3d", "kubeconfig", "get", REHEARSAL).allowed)
        self.assertFalse(
            decide("k3d", "cluster", "list", "--context", LOCAL, context=MAIN).allowed
        )

    def test_k3d_names_the_prefixed_form_of_a_shared_context(self):
        profile = {"contexts": {"local": ["k3d-dev*"], "main": ["k3d-shared"]}}
        shared = decide("k3d", "cluster", "get", "shared", profile=profile)
        self.assertFalse(shared.allowed)
        other = decide("k3d", "cluster", "create", "other", profile=profile)
        self.assertFalse(other.allowed)
        self.assertIn("not a local context", other.reason)
        self.assertTrue(
            decide("k3d", "cluster", "create", "dev1", profile=profile).allowed
        )


class GitTests(unittest.TestCase):
    def test_safe_subcommands(self):
        for sub in ("status", "diff", "log", "add", "checkout", "fetch", "pull"):
            self.assertTrue(decide("git", sub).allowed, sub)
        self.assertTrue(decide("git", "commit", "-m", "type(#1): subject").allowed)

    def test_global_options_and_unlisted_subcommands(self):
        self.assertFalse(decide("git").allowed)
        self.assertFalse(decide("git", "-c", "core.hooksPath=/x", "push").allowed)
        for sub in ("reset", "rebase", "config", "clean", "gc"):
            self.assertFalse(decide("git", sub).allowed, sub)

    def test_hook_bypass_is_refused(self):
        self.assertFalse(decide("git", "commit", "--no-verify", "-m", "x").allowed)
        self.assertFalse(decide("git", "commit", "-n", "-m", "x").allowed)
        self.assertFalse(decide("git", "commit", "-an", "-m", "x").allowed)
        self.assertFalse(decide("git", "push", "--no-verify", "origin", "f").allowed)
        self.assertFalse(decide("git", "merge", "--no-verify=1").allowed)

    def test_push_to_a_feature_branch_is_allowed(self):
        self.assertTrue(decide("git", "push", "origin", "feature/x").allowed)
        self.assertTrue(decide("git", "push", "-u", "origin", "HEAD:feature/x").allowed)
        tag = decide("git", "push", "origin", "refs/heads/feature/x")
        self.assertTrue(tag.allowed)

    def test_push_to_protected_targets_is_refused(self):
        for target in (
            "main",
            "master",
            "develop",
            "HEAD",
            "HEAD:main",
            "feature:refs/heads/main",
            ":main",
            "deploy/prod",
            "refs/heads/deploy/prod",
            "prod/v1",
            "refs/tags/prod/v1",
            "x:",
        ):
            with self.subTest(target=target):
                verdict = decide("git", "push", "origin", target)
                self.assertFalse(verdict.allowed)
        mixed = decide("git", "push", "origin", "feature", "main")
        self.assertFalse(mixed.allowed)

    def test_push_with_force_or_unsupported_flags_is_refused(self):
        for flags in (
            ("-f",),
            ("--force",),
            ("--force-with-lease",),
            ("--force-with-lease=x",),
            ("--force-if-includes",),
            ("-fu",),
        ):
            with self.subTest(flags=flags):
                verdict = decide("git", "push", *flags, "origin", "feature")
                self.assertFalse(verdict.allowed)
                self.assertIn("force", verdict.reason)
        self.assertFalse(decide("git", "push", "origin", "+feature").allowed)
        for flag in ("--all", "--mirror", "--tags", "--delete", "--receive-pack=x"):
            self.assertFalse(decide("git", "push", flag, "origin", "f").allowed, flag)

    def test_push_needs_an_explicit_target(self):
        self.assertFalse(decide("git", "push").allowed)
        self.assertFalse(decide("git", "push", "origin").allowed)


class GhTests(unittest.TestCase):
    def test_pull_request_and_read_commands(self):
        for words in (
            ("pr", "create"),
            ("pr", "ready", "1"),
            ("pr", "view", "1"),
            ("pr", "comment", "1"),
            ("issue", "create"),
            ("run", "list"),
            ("workflow", "view", "ci.yml"),
            ("ruleset", "list"),
            ("repo", "view"),
        ):
            with self.subTest(words=words):
                self.assertTrue(decide("gh", *words).allowed)
        self.assertTrue(decide("gh", "-R", "o/r", "pr", "view", "1").allowed)
        self.assertTrue(decide("gh", "--repo=o/r", "pr", "view").allowed)

    def test_merge_review_and_dispatch_commands_are_refused(self):
        for words in (
            ("pr", "merge", "1"),
            ("pr", "merge", "--auto", "1"),
            ("pr", "review", "1", "--approve"),
            ("pr", "close", "1"),
            ("workflow", "run", "flag-kill.yml"),
            ("workflow", "enable", "x"),
            ("workflow", "disable", "x"),
        ):
            with self.subTest(words=words):
                verdict = decide("gh", *words)
                self.assertFalse(verdict.allowed)
                self.assertIn("never merge", verdict.reason)

    def test_unlisted_commands_and_ruleset_writes_are_refused(self):
        for words in (
            ("ruleset", "create"),
            ("ruleset", "edit", "1"),
            ("repo", "delete", "x"),
            ("secret", "set", "X"),
            ("alias", "set", "x", "y"),
            ("release", "create", "v1"),
        ):
            with self.subTest(words=words):
                self.assertFalse(decide("gh", *words).allowed)

    def test_gh_without_a_verb(self):
        self.assertFalse(decide("gh").allowed)
        self.assertFalse(decide("gh", "--foo", "pr", "view").allowed)


class GhApiTests(unittest.TestCase):
    def api(self, *args: str) -> al.Decision:
        return decide("gh", "api", *args)

    def test_get_is_allowed(self):
        self.assertTrue(self.api("repos/o/r/pulls/1").allowed)
        self.assertTrue(self.api("/repos/o/r/rulesets?per_page=5").allowed)
        self.assertTrue(
            self.api("-X", "GET", "repos/o/r/pulls", "-f", "state=open").allowed
        )
        self.assertTrue(self.api("--method=get", "repos/o/r").allowed)
        self.assertTrue(self.api("--paginate", "-q", ".[]", "repos/o/r/issues").allowed)
        self.assertTrue(self.api("-H", "Accept: x", "--jq=.id", "user").allowed)
        self.assertTrue(self.api("-XGET", "user").allowed)
        self.assertTrue(self.api("-X", "HEAD", "user").allowed)

    def test_allowed_writes_are_the_plugin_paths(self):
        for method, path in (
            ("POST", "repos/o/r/issues/3/comments"),
            ("PATCH", "repos/o/r/issues/comments/9"),
            ("POST", "repos/o/r/pulls/3/comments"),
            ("POST", "repos/o/r/pulls/3/comments/9/replies"),
            ("PATCH", "repos/o/r/pulls/comments/9"),
            ("POST", "repos/o/r/statuses/abcdef1234"),
            ("POST", "repos/o/r/pulls"),
            ("POST", "repos/o/r/issues"),
        ):
            with self.subTest(path=path):
                self.assertTrue(self.api("-X", method, path, "--input", "-").allowed)
        implicit = self.api("repos/o/r/issues/3/comments", "-f", "body=x")
        self.assertTrue(implicit.allowed)
        self.assertTrue(self.api("-XPOST", "repos/o/r/pulls", "-F", "x=1").allowed)

    def test_denied_endpoints_are_named(self):
        for method, path, label in (
            ("PUT", "repos/o/r/pulls/3/merge", "merge endpoint"),
            ("POST", "repos/o/r/merges", "merge endpoint"),
            ("POST", "repos/o/r/rulesets", "ruleset"),
            ("PUT", "repos/o/r/rulesets/4", "ruleset"),
            ("PUT", "repos/o/r/branches/main/protection", "branch-protection"),
            ("POST", "repos/o/r/dispatches", "dispatch"),
            ("POST", "repos/o/r/actions/workflows/x.yml/dispatches", "dispatch"),
            ("PATCH", "repos/o/r/git/refs/heads/main", "ref write"),
            ("PUT", "repos/o/r/contents/f", "contents write"),
        ):
            with self.subTest(path=path):
                verdict = self.api("-X", method, path)
                self.assertFalse(verdict.allowed)
                self.assertIn(label, verdict.reason)

    def test_other_writes_are_refused(self):
        for method, path in (
            ("DELETE", "repos/o/r/issues/comments/9"),
            ("PATCH", "repos/o/r/pulls/3"),
            ("POST", "orgs/o/repos"),
            ("PUT", "repos/o/r/issues/3/comments"),
            ("=POST", "repos/o/r/pulls"),
        ):
            with self.subTest(method=method, path=path):
                verdict = self.api(f"-X{method}", path)
                self.assertFalse(verdict.allowed)
        self.assertIn("outside", self.api("-XDELETE", "repos/o/r").reason)

    def test_odd_paths_graphql_and_flags(self):
        self.assertIn("canonical", self.api("repos/o/../x").reason)
        self.assertIn("canonical", self.api("repos/o%2Fr").reason)
        self.assertIn("graphql", self.api("graphql", "-f", "query=x").reason)
        self.assertFalse(self.api("-X", "GET", "graphql").allowed)
        self.assertIn("one endpoint", self.api("a", "b").reason)
        self.assertIn("endpoint", self.api("-X", "GET").reason)
        self.assertIn("not allowed", self.api("--unknown", "x").reason)
        self.assertIn("not allowed", self.api("--paginate=1", "x").reason)
        self.assertIn("not allowed", self.api("repos/o/r", "--method").reason)


class CommandLineTests(unittest.TestCase):
    def test_usage_errors(self):
        self.assertEqual(run([])[0], 2)
        self.assertEqual(run(["check", "kubectl"])[0], 2)
        self.assertEqual(run(["decide", "--", "kubectl"])[0], 2)

    def test_allowed_and_refused_exit_codes(self):
        code, out, _ = run(
            ["check", "--profile", str(VALID), "--context", "acme-main", "--",
             "kubectl", "get", "pods"]
        )  # fmt: skip
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out)["allowed"])
        code, out, err = run(
            ["check", "--profile", str(VALID), "--context", "acme-main", "--",
             "kubectl", "apply", "-f", "x"]
        )  # fmt: skip
        self.assertEqual(code, 2)
        self.assertFalse(json.loads(out)["allowed"])
        self.assertIn("refused:", err)

    def test_invalid_profile_exits_one(self):
        with tempfile.TemporaryDirectory() as directory:
            code, out, _ = run(["check", "--repo", directory, "--", "git", "status"])
        self.assertEqual(code, 1)
        self.assertIn("VIOLATION: profile", out)

    def test_script_entrypoint(self):
        out, err = io.StringIO(), io.StringIO()
        argv = ["allowlist.py", "check", "--profile", str(VALID), "--", "git", "status"]
        saved = sys.argv
        sys.argv = argv
        try:
            with redirect_stdout(out), redirect_stderr(err):
                with self.assertRaises(SystemExit) as stopped:
                    runpy.run_path(
                        str(PLUGIN / "scripts" / "allowlist.py"), run_name="__main__"
                    )
        finally:
            sys.argv = saved
        self.assertEqual(stopped.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
