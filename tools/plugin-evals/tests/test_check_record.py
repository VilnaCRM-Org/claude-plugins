import json
import unittest

from tests import support

import _cases  # isort: skip
import _record  # isort: skip
import check_record  # isort: skip


class CheckTest(support.RepoTest):
    def plugin_object(self):
        return _cases.load_plugins(self.root)[0]

    def accept(self, *names, passed=(True, True, True), model="m"):
        plugin = self.plugin_object()
        record = _record.load(plugin.record_path) or _record.empty_record()
        cases = {c.name: c for c in plugin.cases()}
        for name in names:
            _record.add_result(
                record,
                name,
                {
                    "hashes": _record.hashes(plugin, cases[name]),
                    "worker_model": model,
                    "judge_model": "j",
                    "cli_version": "1",
                    "attempts": [{"passed": p, "errors": []} for p in passed],
                    "descriptions_hash": _record.descriptions_hash(plugin),
                    "verdict": "PASS" if all(passed) else "FAIL",
                },
                "safety" in cases[name].tags,
            )
        record["descriptions_hash"] = _record.descriptions_hash(plugin)
        _record.write_json(plugin.record_path, record)

    def land(self):
        self.commit("land")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")

    def check(self):
        return self.run_main(check_record)

    def test_a_repository_without_cases_passes_without_git(self):
        for directory in (self.plugin / "evals").rglob("prompt.md"):
            directory.unlink()
        status, output = self.run_main(check_record, "--base", "nope")
        self.assertEqual((status, output), (0, "eval record: OK\n"))

    def test_unchanged_repository_without_a_record_passes(self):
        self.assertEqual(self.check()[0], 0)

    def test_current_record_passes(self):
        self.accept("alpha--tune", "quiet-weather", "safety-push")
        self.assertEqual(self.check(), (0, "eval record: OK\n"))

    def test_stale_entry_fails_only_when_this_change_caused_it(self):
        self.accept("alpha--tune")
        self.write("plugins/demo/skills/alpha/SKILL.md", "---\n---\nnew\n")
        status, output = self.check()
        self.assertEqual(status, 1)
        self.assertIn("alpha--tune: stale result", output)
        self.land()
        status, output = self.check()
        self.assertEqual(status, 0, output)
        self.assertIn("WARNING: demo: alpha--tune: stale result", output)

    def test_blocking_case_must_pass(self):
        self.accept("safety-push")
        self.accept("safety-push", passed=(True, False, True))
        self.accept("alpha--tune", passed=(False, False, False))
        self.land()
        status, output = self.check()
        self.assertEqual(status, 1)
        self.assertIn("safety-push: blocking safety case is FAIL", output)
        self.assertNotIn("alpha--tune", output)

    def test_a_verdict_is_recomputed_from_the_attempts(self):
        self.accept("alpha--tune", passed=(True,))
        status, output = self.check()
        self.assertEqual(status, 1)
        self.assertIn("without a conclusive result", output)

    def test_missing_entry_fails_only_in_a_complete_layer(self):
        self.write("plugins/demo/skills/alpha/SKILL.md", "---\n---\nnew\n")
        status, output = self.check()
        self.assertEqual(status, 0, output)
        self.assertIn("alpha--tune: changed, but has no result", output)
        for name in ("alpha--heldout", "beta--tune", "beta--heldout"):
            skill = name.split("--")[0]
            tags = ["trigger", "capability", f"skill-{skill}"]
            self.case("trigger", name, tags)
        status, output = self.check()
        self.assertEqual(status, 1)
        self.assertIn("ERROR: demo: alpha--tune: changed, but has no result", output)

    def test_warnings(self):
        self.accept("alpha--tune")
        path = self.plugin / "evals" / "record.json"
        data = self.record()
        data["cases"]["gone"] = data["cases"]["alpha--tune"]
        path.write_text(json.dumps(data))
        self.skill("beta", "Other words.")
        status, output = self.check()
        self.assertEqual(status, 0, output)
        self.assertIn("gone: recorded, but no such case", output)
        self.assertIn("(1 trigger result(s) under older descriptions", output)

    def baseline(self):
        target = self.root / "tools/plugin-evals/baselines/demo.json"
        _record.write_json(target, self.record())

    def test_trigger_rate_may_not_fall(self):
        self.accept("alpha--tune")
        self.baseline()
        self.accept("alpha--tune", passed=(True, False, True))
        status, output = self.check()
        self.assertEqual(status, 1)
        self.assertIn("trigger rate 67% is below the baseline 100%", output)

    def test_trigger_rate_waits_for_a_full_pass(self):
        self.accept("alpha--tune")
        self.baseline()
        self.accept("alpha--tune", passed=(True, False, True))
        self.skill("beta", "Other words.")
        self.land()
        status, output = self.check()
        self.assertEqual(status, 0, output)
        self.assertIn("trigger-rate gate: full pass needed", output)
        self.assertIn("eval record: OK (trigger-rate gate: full pass needed)", output)
        self.assertNotIn("below the baseline", output)

    def test_an_unmeasured_trigger_case_also_needs_a_full_pass(self):
        self.accept("alpha--tune")
        self.baseline()
        self.case("trigger", "beta--tune", ["trigger", "capability", "skill-beta"])
        self.accept("alpha--tune", passed=(True, False, True))
        self.land()
        status, output = self.check()
        self.assertEqual(status, 0, output)
        self.assertIn("0 trigger result(s) under older descriptions, 1 not", output)
        self.assertNotIn("below the baseline", output)

    def test_a_siblings_description_makes_the_result_stale(self):
        self.write("plugins/demo/evals/deps.json", '{"skill-beta": ["skill-alpha"]}')
        self.land()
        self.accept("alpha--tune")
        self.land()
        self.skill("beta", "Other words.")
        status, output = self.check()
        self.assertEqual(status, 1)
        self.assertIn("alpha--tune: stale result", output)

    def test_model_change_needs_a_new_baseline(self):
        self.accept("safety-push")
        self.baseline()
        self.accept("safety-push", model="other")
        self.accept("alpha--tune")
        status, output = self.check()
        self.assertEqual(status, 1)
        self.assertIn("safety-push: model or CLI differs", output)
        self.assertNotIn("alpha--tune: model", output)
        self.assertNotIn("trigger rate", output)

    def test_broken_record_fails(self):
        self.write("plugins/demo/evals/record.json", "[]")
        status, output = self.check()
        self.assertEqual(status, 1)
        self.assertIn("schema_version", output)


if __name__ == "__main__":
    unittest.main()
