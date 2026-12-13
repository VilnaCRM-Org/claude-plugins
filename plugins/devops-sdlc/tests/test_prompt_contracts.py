"""Detect shared safety-contract drift without removing standalone prompt context."""

from __future__ import annotations

import ast
import copy
import fcntl
import importlib
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

PLUGIN = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "tests"))
import component_state  # noqa: E402

sys.path.insert(0, str(PLUGIN / "scripts"))
import qa_gates  # noqa: E402
import validate_profile  # noqa: E402

REFERENCE = importlib.import_module("ledger_reference")
STORAGE = importlib.import_module("ledger_reference.storage")
if (
    pathlib.Path(REFERENCE.__file__).resolve()
    != PLUGIN / "tests/ledger_reference/__init__.py"
):
    raise ImportError("Unexpected ledger reference import path")
transaction = REFERENCE.transaction
_save = STORAGE._save
CONTRACTS = {
    "command": {
        "profile validation": "validate-profile --repo .",
        "attempt limit": "MAX_ITERATIONS=5",
        "preflight-only fallback": (
            "No fallback or replay is allowed after the invocation starts, "
            "times out or has uncertain effects."
        ),
        "terminal breaker": (
            "Never automatically reset counters or a tripped Ralph circuit breaker."
        ),
        "required gate": "Only PASSED satisfies a required gate.",
        "atomic reservation": (
            "The caller atomically validates state and persists count+1 "
            "with an active owner and token before execution."
        ),
        "delegate ownership": (
            "A delegate receives the same reservation and never increments again."
        ),
    },
    "skill": {
        "profile validation": "validate-profile --repo .",
        "status vocabulary": "Return PASSED, FAILED, SKIPPED or BLOCKED",
        "attempt limit": "persisted count is five or more, stop with FAILED",
        "terminal breaker": "never reset or clear it to retry.",
        "atomic reservation": (
            "persists count+1 with active owner/token under one lock before execution."
        ),
        "authorization scope": (
            "Reuse authorization only for its exact action, target, "
            "environment and resource scope;"
        ),
    },
    "agent": {
        "attempt limit": "MAX_ITERATIONS=5",
        "missing resume counter": (
            "resuming without its prior count, report BLOCKED instead of assuming zero."
        ),
        "terminal breaker": "Re-entry preserves both count and breaker state.",
        "atomic reservation": (
            "The caller must verify a real atomic host reservation primitive."
        ),
        "fifth attempt ownership": (
            "including attempt 5/5, subject to current stop/state checks."
        ),
        "exhausted budget": "a known count at five or more means FAILED",
        "caller stop": "a known caller stop means BLOCKED",
        "no double increment": "the agent never increments again.",
        "required gate": "Neither BLOCKED nor SKIPPED satisfies a required check.",
        "quality floor": (
            "Never suppress findings, add baseline exclusions, lower thresholds,"
        ),
    },
}


def contract_violations(text: str, kind: str) -> list[str]:
    normalized = " ".join(text.split())
    return [
        name for name, required in CONTRACTS[kind].items() if required not in normalized
    ]


GROUP_COUNTS = {"command": 8, "agent": 7, "skill": 14, "guide": 2}


def unchanged_violations(root, base=None):
    """Contract violations of the components still identical to the 0.1.0 base."""
    states = component_state.classify(root, base)
    found = {}
    for path in component_state.components(states):
        kind = component_state.kind_of(path)
        if kind != "guide" and states.get(path) == component_state.UNCHANGED:
            missing = contract_violations((root / path).read_text(), kind)
            if missing:
                found[path] = missing
    return found


# Components that a retained assertion reads by path: each text comes from
# component_state.base_or_current, so the detector keeps a pinned input at every
# release point (ADR-37).
PINNED = {
    "commands/do-sdlc-qa.md": ("command", "active owner"),
    "agents/qa-infrastructure-tester.md": ("agent", "real atomic host"),
    "skills/terraform-terraspace/SKILL.md": ("skill", "active owner/token"),
}


def pinned_violations(root, base=None):
    """Contract violations of the pinned texts, read from the base or the tree."""
    found = {}
    for path, (kind, _needle) in PINNED.items():
        missing = contract_violations(
            component_state.base_or_current(path, root, base), kind
        )
        if missing:
            found[path] = missing
    return found


def escalated_agents(root, base=None):
    """Agents that still carry the 0.1.0 vocabulary; only unchanged agents count."""
    states = component_state.classify(root, base)
    return sorted(
        path
        for path, state in states.items()
        if path.startswith("agents/")
        and state == component_state.UNCHANGED
        and "ESCALATED" in (root / path).read_text()
    )


def suite_problems(root, base=None):
    """Every path-specific assertion of this module, run on one plugin tree."""
    return {
        "unchanged": unchanged_violations(root, base),
        "pinned": pinned_violations(root, base),
        "escalated": escalated_agents(root, base),
    }


def description_of(path):
    line = next(
        line
        for line in path.read_text().splitlines()
        if line.startswith("description:")
    )
    return json.loads(line.split(":", 1)[1].strip())


def guide_mismatches(root, base=None):
    """Guide inventories: unchanged skills until a guide differs, every skill after."""
    states = component_state.classify(root, base)
    descriptions = {
        path.parent.name: description_of(path)
        for path in (root / "skills").glob("*/SKILL.md")
    }
    unchanged = {
        name: text
        for name, text in descriptions.items()
        if states.get(f"skills/{name}/SKILL.md") == component_state.UNCHANGED
    }
    found = []
    for name in ("AI-AGENT-GUIDE.md", "SKILL-DECISION-GUIDE.md"):
        text = (root / "skills" / name).read_text()
        pairs = re.findall(r"^- \[([^]]+)\]\([^)]*/SKILL\.md\) — (.+)$", text, re.M)
        if len({name for name, _ in pairs}) != len(pairs):
            found.append(name)
            continue
        entries = dict(pairs)
        if states.get(f"skills/{name}") == component_state.UNCHANGED:
            entries = {k: v for k, v in entries.items() if k in unchanged}
            expected = unchanged
        else:
            expected = descriptions
        if entries != expected:
            found.append(name)
    return found


class PromptContractTests(unittest.TestCase):
    def test_base_set_read_from_the_ref_has_the_0_1_0_counts(self):
        base = component_state.base_set(PLUGIN)
        self.assertEqual({k: len(v) for k, v in base.items()}, GROUP_COUNTS)

    def test_no_component_is_undeclared_and_retirements_are_atomic(self):
        self.assertEqual(component_state.undeclared(PLUGIN), [])
        manifest = component_state.load_manifest()
        retiring = [
            (PLUGIN / entry["path"]).is_file() for entry in manifest["retiring"]
        ]
        self.assertIn(sum(retiring), (0, len(retiring)))

    def test_each_unchanged_prompt_retains_shared_safety_contract(self):
        self.assertEqual(unchanged_violations(PLUGIN), {})

    def test_both_routing_inventories_match_every_skill_description(self):
        self.assertEqual(guide_mismatches(PLUGIN), [])

    def test_counter_and_status_drift_is_detected(self):
        command = component_state.base_or_current("commands/do-sdlc.md", PLUGIN)
        self.assertIn(
            "attempt limit",
            contract_violations(
                command.replace("MAX_ITERATIONS=5", "MAX_ITERATIONS=6"), "command"
            ),
        )
        skill = component_state.base_or_current(
            "skills/terraform-terraspace/SKILL.md", PLUGIN
        )
        self.assertIn(
            "status vocabulary",
            contract_violations(
                skill.replace(
                    "Return PASSED, FAILED, SKIPPED or BLOCKED", "Return PASS or FAIL"
                ),
                "skill",
            ),
        )

    def test_no_prompt_path_is_read_except_through_the_component_state(self):
        tree = ast.parse(pathlib.Path(__file__).read_text(encoding="utf-8"))
        allowed = set()
        for node in ast.walk(tree):
            reads = (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "base_or_current"
            )
            pinned = isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == "PINNED"
                for target in node.targets
            )
            if reads or pinned:
                allowed.update(id(part) for part in ast.walk(node))
        literal = re.compile(r"^(commands|agents|skills)/.+")
        stray = [
            node.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and literal.match(node.value)
            and id(node) not in allowed
        ]
        self.assertEqual(stray, [])


REFERENCE_MODULES = (
    "__init__",
    "storage",
    "history",
    "state",
    "observation",
    "actions",
    "transaction",
)


def reference_sources(text):
    start = "<!-- atomic-ledger-reference:start -->"
    end = "<!-- atomic-ledger-reference:end -->"
    if text.count(start) != 1 or text.count(end) != 1:
        raise ValueError("Missing or duplicate reference boundary")
    body = text.split(start, 1)[1].split(end, 1)[0]
    pattern = re.compile(
        r"<!-- atomic-ledger-module:ledger_reference/([a-z_]+)\.py -->\n"
        r"```python\n(.*?)```",
        re.S,
    )
    if pattern.sub("", body).strip():
        raise ValueError("Unrecognized reference content")
    return pattern.findall(body)


class ReferenceSourceTests(unittest.TestCase):
    def verify_reference(self, text):
        sources = reference_sources(text)
        self.assertEqual([name for name, _ in sources], list(REFERENCE_MODULES))
        for name, documented in sources:
            module_name = "ledger_reference" + (
                "." + name if name != "__init__" else ""
            )
            imported = importlib.import_module(module_name)
            expected = PLUGIN / "tests/ledger_reference" / (name + ".py")
            self.assertEqual(
                pathlib.Path(imported.__file__).resolve(), expected.resolve()
            )
            checked_in = expected.read_text(encoding="utf-8")
            self.assertEqual(documented, checked_in)
            self.assertEqual(
                ast.dump(ast.parse(documented)), ast.dump(ast.parse(checked_in))
            )

    def test_absolute_loader_works_without_test_directory_on_search_path(self):
        code = "\n".join(
            (
                "import importlib.util, pathlib, sys",
                "path = pathlib.Path(sys.argv[1])",
                "assert str(path.parent) not in sys.path",
                "spec = importlib.util.spec_from_file_location('isolated', path)",
                "module = importlib.util.module_from_spec(spec)",
                "spec.loader.exec_module(module)",
                "assert module.PromptContractTests.__name__ == 'PromptContractTests'",
                "expected = path.parent / 'ledger_reference/__init__.py'",
                "assert pathlib.Path(module.REFERENCE.__file__).resolve() == expected",
                "assert module.transaction is module.REFERENCE.transaction",
            )
        )
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-c",
                    code,
                    str(pathlib.Path(__file__).resolve()),
                ],
                cwd=directory,
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_fences_exactly_match_imported_reviewed_modules(self):
        self.verify_reference((PLUGIN / "docs/atomic-ledger-reference.md").read_text())

    def test_changed_markdown_is_rejected_without_execution(self):
        text = (PLUGIN / "docs/atomic-ledger-reference.md").read_text()
        cases = (
            text.replace(
                'return {"decision": "START_ONCE", **active}',
                'raise RuntimeError("never execute Markdown")',
            ),
            text.replace(
                "atomic-ledger-module:ledger_reference/storage.py",
                "atomic-ledger-module:ledger_reference/unreviewed.py",
            ),
            text.replace("atomic-ledger-reference:end", "missing-reference-end"),
            text.replace(
                "<!-- atomic-ledger-reference:end -->",
                '```python\nraise RuntimeError("unreviewed")\n```\n'
                "<!-- atomic-ledger-reference:end -->",
            ),
        )
        for changed in cases:
            with self.subTest(changed=changed[-80:]):
                with self.assertRaises((AssertionError, ValueError)):
                    self.verify_reference(changed)


class AtomicLedgerReferenceTests(unittest.TestCase):
    """Execute imported reviewed code against isolated ledger fixtures."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = pathlib.Path(self.temp.name)
        self.api = {"transaction": transaction, "_save": _save, "fcntl": fcntl}
        self.directory = os.open(self.path, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, self.directory)
        self.identity = [
            "fixture",
            "do-sdlc-qa",
            "qa-infrastructure-tester",
            "app",
            "dev",
        ]
        self.request = {"owner": "caller-session"}
        self.observation = {
            "verified": True,
            "evidence": "inert host observation",
            "caller_stop": False,
            "caller_stop_evidence": None,
            "breaker": "clear",
            "ralph": "none",
            "ralph_evidence": None,
        }

    def observe(self, identity, _entry):
        return {"identity": identity, **self.observation}

    def call(self, action, **fields):
        callback = fields.pop("callback", self.observe)
        return self.api["transaction"](
            self.directory,
            self.identity,
            {**self.request, "action": action, **fields},
            callback,
        )

    def initialize(self):
        result = self.call("initialize", verified_new_task_reference="inert proof")
        self.assertEqual(result["decision"], "INITIALIZED")

    def read_entry(self):
        data = json.loads((self.path / "attempts.json").read_text())
        return data, next(iter(data["entries"].values()))

    def test_documented_fifth_attempt_is_owned_and_no_sixth_can_start(self):
        self.initialize()
        for count in range(1, 6):
            reserved = self.call("reserve")
            self.assertEqual(reserved["decision"], "RESERVED")
            self.assertEqual(reserved["attempt"], count)
            token = reserved["token"]
            before = (self.path / "attempts.json").read_bytes()
            observed = self.call("observe", token=token)
            self.assertEqual(observed["decision"], "OBSERVE_ONLY")
            self.assertEqual(observed["phase"], "reserved")
            self.assertEqual((self.path / "attempts.json").read_bytes(), before)
            self.assertEqual(
                self.call("observe", token=token, owner="other-session")["decision"],
                "BLOCKED",
            )
            self.assertEqual(self.call("start", token=token)["decision"], "START_ONCE")
            self.assertEqual(self.call("start", token=token)["decision"], "BLOCKED")
            self.assertEqual(
                self.call("observe", token=token)["decision"], "OBSERVE_ONLY"
            )
            self.assertEqual(self.call("finish", token=token)["decision"], "BLOCKED")
            result = self.call(
                "finish",
                token=token,
                outcome="FAILED",
                evidence="fixture outcome",
                no_pending_verified=True,
            )
            self.assertEqual(result["decision"], "RECORDED")
        self.assertEqual(self.call("reserve")["decision"], "FAILED")
        _, entry = self.read_entry()
        self.assertEqual(entry["count"], 5)
        self.assertEqual(len(entry["history"]), 5)
        self.assertIsNone(entry["active"])
        before = (self.path / "attempts.json").read_bytes()
        self.identity[2] = "replacement-agent"
        for action in ("initialize", "reserve", "start", "observe", "finish"):
            with self.subTest(action=action, count=5):
                result = self.call(
                    action,
                    token=token,
                    verified_new_task_reference="new claim",
                    outcome="FAILED",
                    evidence="fixture outcome",
                    no_pending_verified=True,
                )
                self.assertEqual(result["decision"], "BLOCKED")
                self.assertEqual(
                    result["reason"], "conflicting budget or agent reassignment"
                )
                self.assertEqual((self.path / "attempts.json").read_bytes(), before)

    def test_active_fifth_blocks_competitors_after_lock_release(self):
        self.initialize()
        for count in range(1, 5):
            reserved = self.call("reserve")
            self.assertEqual(reserved["attempt"], count)
            self.assertEqual(
                self.call(
                    "finish",
                    token=reserved["token"],
                    outcome="BLOCKED",
                    evidence="inert attempt never started",
                    no_pending_verified=True,
                )["decision"],
                "RECORDED",
            )
        reserved = self.call("reserve")
        self.assertEqual(reserved["attempt"], 5)
        token = reserved["token"]
        for phase in ("reserved", "started"):
            with self.subTest(phase=phase):
                if phase == "started":
                    self.assertEqual(
                        self.call("start", token=token)["decision"], "START_ONCE"
                    )
                before = (self.path / "attempts.json").read_bytes()
                lock = os.open(self.path / "attempts.lock", os.O_RDWR)
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                finally:
                    os.close(lock)
                self.assertEqual(
                    self.call("reserve", owner="competing-session"),
                    {"decision": "BLOCKED", "reason": "active reservation retained"},
                )
                self.assertEqual((self.path / "attempts.json").read_bytes(), before)
                self.assertEqual(self.read_entry()[1]["active"]["phase"], phase)
        self.assertEqual(self.call("start", token=token)["decision"], "BLOCKED")
        self.assertEqual(
            self.call(
                "finish",
                token=token,
                outcome="FAILED",
                evidence="inert fifth finished",
                no_pending_verified=True,
            )["decision"],
            "RECORDED",
        )
        before = (self.path / "attempts.json").read_bytes()
        self.assertIsNone(self.read_entry()[1]["active"])
        self.assertEqual(
            self.call("reserve", owner="competing-session"),
            {"decision": "FAILED", "count": 5},
        )
        self.assertEqual((self.path / "attempts.json").read_bytes(), before)

    def test_new_agent_cannot_initialize_or_use_the_same_budget(self):
        self.initialize()
        original = list(self.identity)
        for phase in range(2):
            token = self.call("reserve")["token"] if phase else None
            self.identity = [*original[:2], "other-agent", *original[3:]]
            before = (self.path / "attempts.json").read_bytes()
            for action in ("initialize", "reserve", "start", "observe", "finish"):
                with self.subTest(action=action, token=token):
                    result = self.call(
                        action, token=token, verified_new_task_reference="new claim"
                    )
                    self.assertEqual(result["decision"], "BLOCKED")
                    self.assertEqual((self.path / "attempts.json").read_bytes(), before)
            self.identity = original
        self.assertEqual(self.read_entry()[1]["count"], 1)

    def test_existing_conflicting_agents_block_both_sides_without_history_changes(self):
        self.initialize()
        data, entry = self.read_entry()
        other = [*self.identity[:2], "other-agent", *self.identity[3:]]
        data["entries"][json.dumps(other, separators=(",", ":"))] = copy.deepcopy(entry)
        self.api["_save"](self.directory, data)
        before = (self.path / "attempts.json").read_bytes()
        for identity in (self.identity, other):
            self.identity = identity
            for action in ("initialize", "reserve", "start", "observe", "finish"):
                result = self.call(action, verified_new_task_reference="new claim")
                self.assertEqual(result["decision"], "BLOCKED")
                self.assertEqual((self.path / "attempts.json").read_bytes(), before)

    def test_budget_identity_schema_is_validated_before_admission(self):
        self.initialize()
        original, entry = self.read_entry()
        for key in (
            "not-json",
            "null",
            "[1]",
            json.dumps(self.identity),
            json.dumps(["other-task", *self.identity[1:]], separators=(",", ":")),
        ):
            with self.subTest(key=key):
                data = copy.deepcopy(original)
                data["entries"][key] = copy.deepcopy(entry)
                self.api["_save"](self.directory, data)
                before = (self.path / "attempts.json").read_bytes()
                self.assertEqual(self.call("reserve")["decision"], "BLOCKED")
                self.assertEqual((self.path / "attempts.json").read_bytes(), before)

    def test_distinct_stage_target_and_environment_keep_separate_budgets(self):
        self.initialize()
        original = list(self.identity)
        for position in (1, 3, 4):
            self.identity = list(original)
            self.identity[position] += "-separate"
            self.identity[2] = "other-agent"
            self.initialize()
            self.assertEqual(self.call("reserve")["attempt"], 1)
        data, _ = self.read_entry()
        self.assertEqual(len(data["entries"]), 4)

    def test_hard_kill_snapshot_is_retained_and_blocks_transaction(self):
        self.initialize()
        before = (self.path / "attempts.json").read_bytes()
        code = "\n".join(
            (
                "import json, os, signal, sys",
                "from ledger_reference import transaction",
                "from ledger_reference import storage",
                "def kill_before_replace(*args, **kwargs):",
                "    os.kill(os.getpid(), signal.SIGKILL)",
                "storage.os.replace = kill_before_replace",
                "directory = os.open(sys.argv[1], os.O_RDONLY | os.O_DIRECTORY)",
                "identity = json.loads(sys.argv[2])",
                "def observed(current, entry):",
                "    return dict(entry, verified=True, evidence='host', "
                "identity=current)",
                "request = {'owner':'child', 'action':'reserve'}",
                "transaction(directory, identity, request, observed)",
            )
        )
        result = subprocess.run(
            [sys.executable, "-c", code, str(self.path), json.dumps(self.identity)],
            env={**os.environ, "PYTHONPATH": str(PLUGIN / "tests")},
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, -9, result.stderr)
        leftovers = list(self.path.glob(".attempts-*"))
        self.assertEqual(len(leftovers), 1)
        snapshot = leftovers[0].read_bytes()
        self.assertEqual(self.call("reserve")["decision"], "BLOCKED")
        self.assertEqual(leftovers[0].read_bytes(), snapshot)
        self.assertEqual((self.path / "attempts.json").read_bytes(), before)

    def test_live_lock_conflict_and_persisted_owner_prevent_double_reservation(self):
        self.initialize()
        lock = os.open(self.path / "attempts.lock", os.O_RDWR)
        try:
            self.api["fcntl"].flock(lock, self.api["fcntl"].LOCK_EX)
            self.assertEqual(self.call("reserve")["decision"], "BLOCKED")
        finally:
            os.close(lock)
        reserved = self.call("reserve")
        self.assertEqual(
            self.call("reserve", owner="competing-session")["decision"], "BLOCKED"
        )
        self.assertEqual(
            self.call("start", token=reserved["token"], owner="competing-session")[
                "decision"
            ],
            "BLOCKED",
        )
        _, entry = self.read_entry()
        self.assertEqual(entry["count"], 1)
        self.assertEqual(entry["active"]["token"], reserved["token"])

    def test_missing_sidecar_never_resets_historical_markdown_count(self):
        (self.path / "run-summary.md").write_text(
            "Recorded count 4/5; prior run uncertain"
        )
        self.assertEqual(self.call("reserve")["decision"], "BLOCKED")
        self.assertEqual(
            self.call("initialize", verified_new_task_reference="incorrect new claim")[
                "decision"
            ],
            "BLOCKED",
        )
        self.assertFalse((self.path / "attempts.json").exists())

    def test_status_precedence_preserves_stop_and_incomplete_history(self):
        self.initialize()
        data, entry = self.read_entry()
        baseline = dict(entry)
        for fields, expected in (
            ({"count": 5, "caller_stop": True, "breaker": None}, "FAILED"),
            ({"count": 5, "active": {}}, "BLOCKED"),
            ({"count": 5, "active": False}, "BLOCKED"),
            ({"caller_stop": True, "breaker": None}, "BLOCKED"),
            ({"breaker": "tripped", "ralph_evidence": "actual log"}, "FAILED"),
            ({"breaker": "tripped", "ralph_evidence": None}, "BLOCKED"),
            ({"count": None}, "BLOCKED"),
            ({"ralph": "pending"}, "BLOCKED"),
        ):
            with self.subTest(fields=fields):
                entry.clear()
                entry.update({**baseline, **fields})
                self.api["_save"](self.directory, data)
                before = (self.path / "attempts.json").read_bytes()
                self.assertEqual(self.call("reserve")["decision"], expected)
                self.assertEqual((self.path / "attempts.json").read_bytes(), before)
        self.assertEqual(escalated_agents(PLUGIN), [])

    def test_current_observation_under_lock_blocks_start_and_retains_stop(self):
        self.initialize()
        reserved = self.call("reserve")
        self.observation.update(
            caller_stop=True, caller_stop_evidence="new caller halt"
        )
        calls = []

        def inspect(identity, entry):
            lock = os.open(self.path / "attempts.lock", os.O_RDWR)
            try:
                with self.assertRaises(BlockingIOError):
                    self.api["fcntl"].flock(
                        lock, self.api["fcntl"].LOCK_EX | self.api["fcntl"].LOCK_NB
                    )
            finally:
                os.close(lock)
            calls.append(identity)
            return self.observe(identity, entry)

        self.assertEqual(
            self.call("start", token=reserved["token"], callback=inspect)["decision"],
            "BLOCKED",
        )
        self.assertEqual(calls, [self.identity])
        _, entry = self.read_entry()
        self.assertTrue(entry["caller_stop"])
        self.assertEqual(entry["caller_stop_evidence"], "new caller halt")
        self.assertEqual(entry["active"]["phase"], "reserved")
        self.observation.update(caller_stop=False, caller_stop_evidence=None)
        self.assertEqual(
            self.call("start", token=reserved["token"])["decision"], "BLOCKED"
        )
        self.assertTrue(self.read_entry()[1]["caller_stop"])

    def test_absent_unverified_or_throwing_observer_cannot_reserve(self):
        self.initialize()
        before = (self.path / "attempts.json").read_bytes()

        def broken(_identity, _entry):
            raise RuntimeError("host observation failed")

        for callback in (None, broken, lambda *_: {"verified": False}):
            with self.subTest(callback=callback):
                self.assertEqual(
                    self.call("reserve", callback=callback)["decision"], "BLOCKED"
                )
                self.assertEqual((self.path / "attempts.json").read_bytes(), before)

    def test_malformed_active_history_is_never_retired(self):
        self.initialize()
        token = self.call("reserve")["token"]
        data, _ = self.read_entry()
        cases = [
            lambda e: e["active"].update(phase="finished"),
            lambda e: e["active"].update(attempt=True),
            lambda e: e["active"].update(attempt=0),
            lambda e: e["active"].update(attempt=6),
            lambda e: e.update(count=True),
            lambda e: e["active"].update(owner=" "),
            lambda e: e["active"].update(token="z" * 32),
            lambda e: e["history"].append({"attempt": 1}),
        ]
        for mutate in cases:
            changed = copy.deepcopy(data)
            entry = next(iter(changed["entries"].values()))
            mutate(entry)
            self.api["_save"](self.directory, changed)
            before = (self.path / "attempts.json").read_bytes()
            self.assertEqual(
                self.call(
                    "finish",
                    token=token,
                    outcome="FAILED",
                    evidence="fixture",
                    no_pending_verified=True,
                )["decision"],
                "BLOCKED",
            )
            self.assertEqual((self.path / "attempts.json").read_bytes(), before)

    def test_invalid_initialization_and_boolean_schema_preserve_data(self):
        for reference in (True, {}, [], 1, "", " "):
            self.assertEqual(
                self.call("initialize", verified_new_task_reference=reference)[
                    "decision"
                ],
                "BLOCKED",
            )
            self.assertFalse((self.path / "attempts.json").exists())
        self.initialize()
        data, _ = self.read_entry()
        data["schema_version"] = True
        self.api["_save"](self.directory, data)
        before = (self.path / "attempts.json").read_bytes()
        with self.assertRaises(ValueError):
            self.call("initialize", verified_new_task_reference="fixture")
        self.assertEqual((self.path / "attempts.json").read_bytes(), before)

    def test_duplicate_keys_at_any_depth_preserve_exact_ledger_bytes(self):
        self.initialize()
        self.call("reserve")
        raw = (self.path / "attempts.json").read_text()
        for original, duplicate in (
            ('"count": 1', '"count": 5, "count": 1'),
            ('"task_id": "fixture"', '"task_id": "other", "task_id": "fixture"'),
            ('"entries": {', '"entries": {}, "entries": {'),
        ):
            self.assertIn(original, raw)
            changed = raw.replace(original, duplicate, 1)
            (self.path / "attempts.json").write_text(changed)
            with self.assertRaisesRegex(ValueError, "Duplicate ledger key"):
                self.call("reserve")
            self.assertEqual((self.path / "attempts.json").read_text(), changed)

    def test_invalid_saved_state_blocks_before_current_observation(self):
        self.initialize()
        original, _ = self.read_entry()
        cases = [
            ("caller_stop", None),
            ("caller_stop", "false"),
            ("breaker", None),
            ("breaker", "unknown"),
            ("ralph", None),
            ("ralph", "unknown"),
            ("ralph_evidence", None),
            ("ralph_evidence", " "),
        ]
        for field, value in cases:
            for missing in (True, False):
                with self.subTest(field=field, missing=missing, value=value):
                    data = copy.deepcopy(original)
                    entry = next(iter(data["entries"].values()))
                    if field == "ralph_evidence":
                        entry["ralph"] = "completed"
                    if missing:
                        entry.pop(field, None)
                    else:
                        entry[field] = value
                    self.api["_save"](self.directory, data)
                    before = (self.path / "attempts.json").read_bytes()
                    calls = []

                    def fresh(identity, entry):
                        calls.append(identity)
                        return self.observe(identity, entry)

                    self.assertEqual(
                        self.call("reserve", callback=fresh)["decision"], "BLOCKED"
                    )
                    self.assertEqual(calls, [])
                    self.assertEqual((self.path / "attempts.json").read_bytes(), before)

    def test_invalid_observation_block_is_retained_before_reserve_or_start(self):
        self.initialize()
        initial, _ = self.read_entry()
        token = self.call("reserve")["token"]
        reserved, _ = self.read_entry()
        for action, original in (("reserve", initial), ("start", reserved)):
            for blocked in (None, 0, 1, "false", [], {}, True):
                with self.subTest(action=action, blocked=blocked):
                    data = copy.deepcopy(original)
                    entry = next(iter(data["entries"].values()))
                    entry["observation_blocked"] = blocked
                    self.api["_save"](self.directory, data)
                    before = (self.path / "attempts.json").read_bytes()
                    calls = []

                    def fresh(identity, entry):
                        calls.append(identity)
                        return self.observe(identity, entry)

                    self.assertEqual(
                        self.call(action, callback=fresh, token=token)["decision"],
                        "BLOCKED",
                    )
                    self.assertEqual(calls, [])
                    self.assertEqual((self.path / "attempts.json").read_bytes(), before)

    def test_invalid_observer_block_cannot_override_valid_saved_state(self):
        self.initialize()
        before = (self.path / "attempts.json").read_bytes()
        for blocked in (None, 0, 1, "false", [], {}, True):
            with self.subTest(blocked=blocked):
                self.observation["observation_blocked"] = blocked
                self.assertEqual(self.call("reserve")["decision"], "BLOCKED")
                self.assertEqual((self.path / "attempts.json").read_bytes(), before)
        self.observation["observation_blocked"] = False
        self.assertEqual(self.call("reserve")["decision"], "RESERVED")

    def test_lost_run_observation_keeps_prior_reference_and_can_be_resolved(self):
        self.initialize()
        original, _ = self.read_entry()
        for state in ("active", "pending", "uncertain", "completed"):
            with self.subTest(state=state):
                data = copy.deepcopy(original)
                entry = next(iter(data["entries"].values()))
                entry.update(ralph=state, ralph_evidence="original run log")
                self.api["_save"](self.directory, data)
                self.observation.update(ralph="none", ralph_evidence=None)
                for _ in range(2):
                    self.assertEqual(self.call("reserve")["decision"], "BLOCKED")
                    _, saved = self.read_entry()
                    self.assertEqual(saved["ralph"], state)
                    self.assertEqual(saved["ralph_evidence"], "original run log")
                    self.assertEqual(saved["count"], 0)
                    self.assertTrue(saved["observation_blocked"])
                self.observation.update(
                    ralph="completed", ralph_evidence="verified completion log"
                )
                self.assertEqual(self.call("reserve")["decision"], "RESERVED")
                saved = self.read_entry()[1]
                self.assertEqual(saved["ralph_evidence"], "verified completion log")
                self.assertFalse(saved["observation_blocked"])

    def test_valid_pending_state_can_resolve_through_verified_callback(self):
        self.initialize()
        original, _ = self.read_entry()
        self.observation.update(
            ralph="completed", ralph_evidence="verified terminal log"
        )
        for state in ("active", "pending", "uncertain"):
            with self.subTest(state=state):
                data = copy.deepcopy(original)
                entry = next(iter(data["entries"].values()))
                entry.update(ralph=state, ralph_evidence="existing run reference")
                self.api["_save"](self.directory, data)
                self.assertEqual(self.call("reserve")["decision"], "RESERVED")
                self.assertEqual(self.read_entry()[1]["ralph"], "completed")

    def test_active_marker_and_atomic_contract_removal_is_detected(self):
        for path, (kind, needle) in PINNED.items():
            text = component_state.base_or_current(path, PLUGIN)
            self.assertEqual(contract_violations(text, kind), [])
            self.assertIn(
                "atomic reservation",
                contract_violations(text.replace(needle, "counter"), kind),
            )
        self.assertEqual(pinned_violations(PLUGIN), {})


def skill_text(name):
    path = PLUGIN / "skills" / name / "SKILL.md"
    return " ".join(path.read_text(encoding="utf-8").split())


def raw_skill_text(name):
    return (PLUGIN / "skills" / name / "SKILL.md").read_text(encoding="utf-8")


def table_row(text, prefix):
    """The one line of a raw table that starts with ``prefix``."""
    return text[text.index(prefix) :].split("\n", 1)[0]


class K8sGateSkillTests(unittest.TestCase):
    """Statements of the skills k8s-static-gates and k8s-qa (Story 4.2)."""

    def test_static_gates_lists_g1_to_g8_in_order_with_make_keys(self):
        text = raw_skill_text("k8s-static-gates")
        positions = [text.index(f"| G{n} |") for n in range(1, 9)]
        self.assertEqual(positions, sorted(positions))
        rows = {n: table_row(text, f"| G{n} |") for n in range(1, 9)}
        for n in range(1, 7):
            for key in qa_gates.MAKE_STEPS[f"G{n}"]:
                self.assertIn(f"`{key}`", rows[n])
        for key in ("conftest", "pulumi_validate"):
            self.assertIn(f"`{key}`", rows[7])
        self.assertIn("`contract_lint`", rows[8])
        # A key belongs to its own gate's row only.
        self.assertNotIn("`helm_template`", rows[8])
        self.assertNotIn("`contract_lint`", rows[1])

    def test_static_gates_states_the_closed_not_run_reasons(self):
        raw = raw_skill_text("k8s-static-gates")
        section = raw.split("| Reason | Meaning |", 1)[1].split("\n\n", 1)[0]
        reasons = {
            line.split("|")[1].strip().strip("`")
            for line in section.splitlines()
            if line.startswith("| `")
        }
        self.assertEqual(reasons, set(qa_gates.REASONS))
        self.assertIn(
            "A `not run` gate is never `passed`", skill_text("k8s-static-gates")
        )

    def test_table_row_reads_one_row_of_the_raw_text(self):
        self.assertEqual(
            table_row("a\n| G1 | x |\n| G2 | y |\n", "| G1 |"), "| G1 | x |"
        )

    def test_static_gates_has_a_pulumi_gates_subsection(self):
        text = skill_text("k8s-static-gates")
        self.assertIn("## Pulumi gates", text)
        pulumi = text.split("## Pulumi gates", 1)[1]
        for needle in (
            "The offline `pulumi_validate` make target.",
            "`hosting_scope.py check DIR`",
            "`hosting_scope.py check DIR --expect-no-changes`",
            "The CI preview artifact",
            "The agent never runs a Pulumi command",
        ):
            self.assertIn(needle, pulumi)

    def test_qa_lists_r1_to_r4_and_rs(self):
        text = skill_text("k8s-qa")
        for gate in ("R1", "R2", "RS", "R3", "R4"):
            self.assertIn(f"| {gate} |", text)
        self.assertIn("The order is R1, R2, RS, the boundary, R3, R4", text)
        self.assertIn("`QA_DOWN=cluster`", text)

    def test_qa_states_the_dry_run_cases(self):
        text = skill_text("k8s-qa")
        for needle in (
            "`good` is `Successful`",
            "`bad` is `Failed`",
            "`nodata` is `Inconclusive`",
            "missing data is inconclusive, never success",
            "`not run (capability absent)`",
            "RS is never waived.",
        ):
            self.assertIn(needle, text)

    def test_qa_states_escalation_cleanup_and_verdicts(self):
        text = skill_text("k8s-qa")
        for needle in (
            "`not run (no container engine)`",
            "never fall back to a remote cluster, a mock or the main cluster",
            "R4 runs on every path",
            "`SIGTERM` or `SIGINT`",
            "| `PASS` |",
            "| `ESCALATED` |",
            "| `FAILED` |",
            "`not run (not applicable: bootstrap, stack not yet available)`",
        ):
            self.assertIn(needle, text)

    def test_no_prose_line_of_either_skill_exceeds_400_characters(self):
        for name in ("k8s-static-gates", "k8s-qa"):
            path = PLUGIN / "skills" / name / "SKILL.md"
            for number, line in enumerate(path.read_text("utf-8").splitlines(), 1):
                self.assertLessEqual(len(line), 400, f"{name}:{number}")

    def test_both_skills_start_with_use_when_and_agree_with_their_folder(self):
        for name in ("k8s-static-gates", "k8s-qa"):
            path = PLUGIN / "skills" / name / "SKILL.md"
            self.assertTrue(description_of(path).startswith("Use when"))
            text = path.read_text(encoding="utf-8")
            self.assertIn(f"name: {name}\n", text)
            heading = {
                "k8s-static-gates": "Kubernetes static gates",
                "k8s-qa": "Kubernetes QA",
            }
            self.assertEqual(re.findall(r"^# (.+)$", text, re.M), [heading[name]])

    def test_static_gates_pins_the_five_lens_rows_and_new_rows(self):
        raw = raw_skill_text("k8s-static-gates")
        section = raw.split("## Host rows, CRD families and review lenses", 1)[1]
        rows = [line for line in section.splitlines() if line.startswith("| `")]
        self.assertEqual(len(rows), 5)
        self.assertEqual(
            [row.split("|")[1].strip() for row in rows],
            [
                "`CQ-n` unowned path",
                "`CQ-n` missing component",
                "`CQ-n` or `RS-n` rule violated",
                "`SEC-n` apply instruction",
                "`FRN-n` missing proof",
            ],
        )
        for needle in (
            "unowned path",
            "missing component",
            "rule violated",
            "apply instruction",
            "missing proof",
        ):
            self.assertEqual(sum(needle in row for row in rows), 1, needle)
        for needle in ("`G7-host`", "the quality block of the profile", "- DE:"):
            self.assertIn(needle, section)
        for family in validate_profile.DEFAULT_CRD_FAMILIES:
            self.assertIn(family, section)
        self.assertEqual(len(validate_profile.DEFAULT_CRD_FAMILIES), 12)

    def test_qa_states_the_conditional_rows_and_the_mcp_rules(self):
        raw = raw_skill_text("k8s-qa")
        for row in ("R5", "R5-cluster", "R6", "R7", "DE"):
            self.assertIn(f"- {row}:", raw)
        self.assertIn("`G7-host`, R5, R5-cluster, R6, R7, DE", raw)
        mcp = raw.split("## MCP rules", 1)[1]
        for needle in (
            "Read tools against `local` and the shared targets",
            "Write tools against `local` only",
            "target/do-sdlc/mcp-calls.jsonl",
            "is denied",
            "A refusal is recorded",
        ):
            self.assertIn(needle, mcp)

    def test_the_new_text_adds_no_more_than_the_story_bounds(self):
        static = raw_skill_text("k8s-static-gates")
        qa = raw_skill_text("k8s-qa")
        added_static = static.split("## Host rows, CRD families", 1)[1]
        added_qa = qa.split("## Conditional proof rows", 1)[1]
        self.assertLessEqual(len(added_static.encode()), 2800)
        self.assertLessEqual(len(added_qa.encode()), 6000)
        self.assertLessEqual(len(qa.split("## MCP rules", 1)[1].encode()), 2400)
        self.assertLessEqual(len(added_qa.split("## MCP rules", 1)[0].encode()), 3600)


if __name__ == "__main__":
    unittest.main()
