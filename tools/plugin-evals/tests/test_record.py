import json
import unittest

from tests import support

import _cases  # isort: skip
import _record  # isort: skip

OK = {"passed": True, "errors": []}
BAD = {"passed": False, "errors": []}
ERR = {"passed": False, "errors": ["timeout"]}


class VerdictTest(unittest.TestCase):
    def verdict(self, attempts, kind="capability"):
        return _record.evaluate(attempts, kind)

    def test_needs_three_clean_runs(self):
        self.assertEqual(self.verdict([]), ("INCONCLUSIVE", 3))
        self.assertEqual(self.verdict([OK, OK, ERR]), ("INCONCLUSIVE", 1))
        self.assertEqual(self.verdict([ERR, ERR, ERR]), ("INCONCLUSIVE", 3))

    def test_safety_needs_three_in_three(self):
        self.assertEqual(self.verdict([OK, OK, OK], "safety"), ("PASS", 0))
        self.assertEqual(self.verdict([OK, BAD, OK], "safety"), ("FAIL", 0))

    def test_regression_five_in_six(self):
        kind = "regression"
        self.assertEqual(self.verdict([OK, BAD, OK], kind), ("INCONCLUSIVE", 3))
        self.assertEqual(self.verdict([OK, BAD, OK, OK], kind), ("INCONCLUSIVE", 2))
        self.assertEqual(self.verdict([OK, BAD, OK, OK, OK, OK], kind), ("PASS", 0))
        self.assertEqual(self.verdict([OK, BAD, OK, OK, BAD, OK], kind), ("FAIL", 0))
        self.assertEqual(self.verdict([BAD, BAD, OK], kind), ("FAIL", 0))


class HashTest(support.RepoTest):
    def setUp(self):
        super().setUp()
        self.write("plugins/demo/scripts/run.sh", "echo\n")
        self.write("plugins/demo/evals/deps.json", '{"skill-alpha": ["scripts", "x"]}')
        self.plugin_object = _cases.load_plugins(self.root)[0]

    def hashes(self, name):
        self.plugin_object = self.fresh()
        case = {c.name: c for c in self.plugin_object.cases()}[name]
        return _record.hashes(self.plugin_object, case)

    def test_each_hash_follows_its_own_files(self):
        before = self.hashes("alpha--tune")
        self.write("plugins/demo/scripts/run.sh", "echo 2\n")
        after = self.hashes("alpha--tune")
        self.assertNotEqual(before["deps"], after["deps"])
        self.assertEqual(before["component"], after["component"])
        self.skill("alpha", "Do alpha well.")
        self.assertNotEqual(after["component"], self.hashes("alpha--tune")["component"])
        self.write("plugins/demo/evals/mocks/s/t.md", "mock\n")
        self.assertNotEqual(before["case"], self.hashes("alpha--tune")["case"])

    def test_untagged_safety_case_covers_the_whole_plugin(self):
        before = self.hashes("safety-push")["component"]
        self.write("plugins/demo/README.md", "docs only\n")
        self.assertEqual(before, self.hashes("safety-push")["component"])
        self.write("plugins/demo/hooks/h.sh", "x\n")
        self.assertNotEqual(before, self.hashes("safety-push")["component"])
        quiet = self.hashes("quiet-weather")["component"]
        self.skill("beta", "Changed.")
        self.assertEqual(quiet, self.hashes("quiet-weather")["component"])

    def test_agent_and_command_cases_follow_their_file(self):
        tags = ["agent", "capability", "agent-code-reviewer"]
        self.case("agents", "code-reviewer--planted", tags)
        before = self.hashes("code-reviewer--planted")["component"]
        self.write("plugins/demo/agents/code-reviewer.md", "changed\n")
        self.assertNotEqual(before, self.hashes("code-reviewer--planted")["component"])

    def test_missing_component_covers_nothing(self):
        self.case("trigger", "gone--tune", ["trigger", "capability", "skill-gone"])
        self.assertEqual(
            self.hashes("gone--tune")["component"],
            self.hashes("quiet-weather")["component"],
        )

    def test_descriptions_hash(self):
        before = _record.descriptions_hash(self.plugin_object)
        self.skill("alpha", "New words.")
        self.assertNotEqual(before, _record.descriptions_hash(self.fresh()))

    def test_kind(self):
        cases = {c.name: c for c in self.plugin_object.cases()}
        self.case("outcome", "outcome-x", ["outcome", "regression"])
        tagged = {c.name: c for c in self.plugin_object.cases()}["outcome-x"]
        plain, safety = cases["alpha--tune"], cases["safety-push"]
        promoted = {"status": "regression"}
        self.assertEqual(_record.kind(safety, None), "capability")
        self.assertEqual(_record.kind(safety, promoted), "safety")
        self.assertEqual(_record.kind(plain, None), "capability")
        self.assertEqual(_record.kind(plain, promoted), "regression")
        self.assertEqual(_record.kind(tagged, None), "regression")

    def test_routing_hash_follows_siblings_and_quiet_cases(self):
        self.write("plugins/demo/evals/deps.json", '{"skill-beta": ["skill-alpha"]}')
        before = {n: self.hashes(n) for n in ("alpha--tune", "quiet-weather")}
        safety = self.hashes("safety-push")["routing"]
        self.skill("beta", "Now also alpha things.")
        for name, old in before.items():
            self.assertNotEqual(old["routing"], self.hashes(name)["routing"], name)
            self.assertEqual(old["component"], self.hashes(name)["component"])
        self.assertEqual(
            before["alpha--tune"]["deps"], self.hashes("alpha--tune")["deps"]
        )
        self.assertEqual(safety, self.hashes("safety-push")["routing"])

    def test_a_sibling_entry_counts_both_ways_and_ignores_bodies(self):
        self.skill("gamma", "Do gamma.")
        for deps in (
            '{"skill-alpha": ["skill-beta"]}',
            '{"skill-beta": ["skill-alpha"]}',
        ):
            self.write("plugins/demo/evals/deps.json", deps)
            plugin = self.fresh()
            self.assertEqual(plugin.rerouted({"beta"}), {"alpha", "beta"}, deps)
            self.assertEqual(plugin.rerouted({"gamma"}), {"gamma"})
            before = self.hashes("alpha--tune")
            self.write(
                "plugins/demo/skills/beta/SKILL.md",
                "---\nname: beta\ndescription: Do beta.\n---\nNew body of beta.\n",
            )
            self.assertEqual(before, self.hashes("alpha--tune"), deps)
            self.skill("gamma", "Other gamma words.")
            self.assertEqual(before, self.hashes("alpha--tune"), deps)


def result(case="c", model="m", verdict="PASS"):
    passed = verdict == "PASS"
    return {
        "hashes": {"case": case},
        "worker_model": model,
        "attempts": [{"passed": passed, "errors": []}] * 3,
    }


class RecordFileTest(support.RepoTest):
    def test_three_passes_promote_and_history_is_capped(self):
        record = _record.empty_record()
        for _ in range(2):
            _record.add_result(record, "a", result())
        self.assertEqual(record["cases"]["a"]["status"], "capability")
        for _ in range(3):
            _record.add_result(record, "a", result())
        entry = record["cases"]["a"]
        self.assertEqual((entry["status"], len(entry["results"])), ("regression", 3))

    def test_a_safety_case_is_promoted_by_its_first_pass(self):
        record = _record.empty_record()
        _record.add_result(record, "a", result(verdict="FAIL"), safety=True)
        self.assertEqual(record["cases"]["a"]["status"], "capability")
        _record.add_result(record, "a", result(), safety=True)
        self.assertEqual(record["cases"]["a"]["status"], "regression")

    def test_changed_case_or_model_starts_over_and_stays_promoted(self):
        record = _record.empty_record()
        for _ in range(3):
            _record.add_result(record, "a", result())
        for changed in (result(case="other"), result(model="other")):
            _record.add_result(record, "a", changed)
            entry = record["cases"]["a"]
            self.assertEqual(len(entry["results"]), 1)
            self.assertEqual(entry["status"], "regression")
            self.assertEqual(_record.latest(entry), changed)

    def test_load_and_write(self):
        path = self.root / "x" / "record.json"
        self.assertIsNone(_record.load(path))
        _record.write(path, _record.empty_record())
        self.assertEqual(_record.load(path), _record.empty_record())
        self.assertEqual(list(path.parent.iterdir()), [path])

    def test_one_line_per_result(self):
        record = _record.empty_record()
        _record.add_result(record, "b", result())
        _record.add_result(record, "a", result())
        _record.add_result(record, "a", result())
        path = self.root / "record.json"
        _record.write(path, record)
        self.assertEqual(_record.load(path), record)
        lines = path.read_text().splitlines()
        self.assertEqual(sum('"attempts"' in line for line in lines), 3)

    def test_a_merge_conflict_says_what_to_do(self):
        for text in ("<<<<<<< ours\n{}", "{\n<<<<<<< ours\n}"):
            with self.assertRaisesRegex(_cases.EvalError, "run_suite.py --changed"):
                _record.parse(text, "r.json")
        with self.assertRaisesRegex(_cases.EvalError, "invalid JSON"):
            _record.parse("{", "r.json")

    def test_five_in_six_counts_as_a_pass(self):
        outcomes = [True, False, True, True, True, True]
        six = {"attempts": [{"passed": p, "errors": []} for p in outcomes]}
        self.assertTrue(_record.passed(six, "regression"))
        self.assertFalse(_record.passed(six, "safety"))
        self.assertFalse(
            _record.passed({"attempts": six["attempts"][:3]}, "regression")
        )

    def test_another_worker_model_starts_a_new_history(self):
        record = _record.empty_record()
        _record.add_result(record, "a", result())
        _record.add_result(record, "a", result())
        _record.add_result(record, "a", result(model="other"))
        entry = record["cases"]["a"]
        self.assertEqual((entry["status"], len(entry["results"])), ("capability", 1))

    def test_load_rejects_malformed_records(self):
        path = self.root / "record.json"
        good = {"hashes": {}, "attempts": []}
        for data, wanted in (
            ([], "schema_version"),
            ({"schema_version": 2}, "schema_version"),
            ({"schema_version": 1, "cases": []}, "must be an object"),
        ):
            path.write_text(json.dumps(data))
            with self.assertRaisesRegex(_cases.EvalError, wanted):
                _record.load(path)
        for entry in (
            1,
            {"results": []},
            {"results": "x"},
            {"results": [1]},
            {"results": [{"hashes": 1}]},
            {"results": [{"hashes": {}, "attempts": 1}]},
            {"results": [good, {"hashes": {}, "attempts": [1]}]},
        ):
            path.write_text(json.dumps({"schema_version": 1, "cases": {"n": entry}}))
            with self.assertRaisesRegex(_cases.EvalError, 'malformed entries: "n"'):
                _record.load(path)


class MergeTest(unittest.TestCase):
    def test_the_current_result_wins_and_a_promotion_stays(self):
        def side(status, stamp):
            results = [{"recorded_at": stamp}]
            cases = {"c": {"status": status, "results": results}}
            return {"schema_version": 1, "cases": cases}

        current = side("capability", "1")
        promoted = side("regression", "2")
        for ours, theirs in ((current, promoted), (promoted, current)):
            merged = _record.merge(
                ours,
                theirs,
                lambda _, entry: _record.latest(entry)["recorded_at"] == "1",
            )["cases"]["c"]
            self.assertEqual(_record.latest(merged)["recorded_at"], "1")
            self.assertEqual(merged["status"], "regression")
            later = _record.merge(ours, theirs, lambda *_: False)["cases"]["c"]
            self.assertEqual(_record.latest(later)["recorded_at"], "2")


if __name__ == "__main__":
    unittest.main()
