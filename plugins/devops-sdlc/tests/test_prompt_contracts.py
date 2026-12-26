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
    "agents/ci-fixer.md": ("agent", "real atomic host"),
    "skills/security-iam/SKILL.md": ("skill", "active owner/token"),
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


def scalar(raw):
    """A frontmatter value: a JSON string, or the plain text of a synced shared file."""
    raw = raw.strip()
    return json.loads(raw) if raw.startswith('"') else raw


def description_of(path):
    line = next(
        line
        for line in path.read_text().splitlines()
        if line.startswith("description:")
    )
    return scalar(line.split(":", 1)[1])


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
        text = re.sub(r"\n  (?=\S)", " ", (root / "skills" / name).read_text())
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
        skill = component_state.base_or_current("skills/security-iam/SKILL.md", PLUGIN)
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
            "k8s-qa-tester",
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


# Story 6.2: the structural contract of the final component set. The classes below
# read the real tree; the retiring components of the manifest are tolerated together,
# all or none, until Story 7.1 removes them.
COMMANDS = PLUGIN / "commands"
AGENTS = PLUGIN / "agents"
SKILLS = PLUGIN / "skills"
GUIDE = SKILLS / "AI-AGENT-GUIDE.md"
DECISION_GUIDE = SKILLS / "SKILL-DECISION-GUIDE.md"
READER_LINK = "AI-AGENT-GUIDE.md#claude-and-codex-backend-contract"
H2S = (
    "Inputs",
    "Procedure",
    "Loop & exit condition",
    "Iteration guard",
    "Failure escalation",
)
ESCALATION_FIELDS = (
    "stage",
    "iteration",
    "exit_condition",
    "status",
    "blocking_finding",
    "iteration_log",
    "recommended_action",
)
COMMAND_NAMES = {
    "do-sdlc",
    "do-sdlc-issue",
    "do-sdlc-plan",
    "do-sdlc-implement",
    "do-sdlc-review",
    "do-sdlc-qa",
    "do-sdlc-finish-pr",
    "do-sdlc-review-gate",
    "do-sdlc-setup",
}
# Commands that run a `make` target: each one polls it in the background (NFR-7).
RUNS_MAKE = {
    "do-sdlc",
    "do-sdlc-implement",
    "do-sdlc-review",
    "do-sdlc-qa",
    "do-sdlc-finish-pr",
}
NO_WRITE_COMMANDS = {"do-sdlc-review", "do-sdlc-qa"}
READ_ONLY = {"Read", "Glob", "Grep"}
READ_WRITE = READ_ONLY | {"Bash", "Write", "Edit"}
REVIEWER = READ_ONLY | {"Bash"}
ROSTER = {
    "platform-planner": ("sonnet", READ_WRITE),
    "platform-implementer": ("sonnet", READ_WRITE),
    "k8s-qa-tester": ("opus", REVIEWER),
    "ci-fixer": ("sonnet", READ_WRITE),
    "pr-comment-resolver": ("sonnet", READ_WRITE),
    "fr-nfr-reviewer": ("opus", READ_ONLY),
    "security-reviewer": ("opus", REVIEWER),
    "k8s-quality-reviewer": ("opus", REVIEWER),
    "rollout-safety-reviewer": ("opus", REVIEWER),
    "sdlc-orchestrator": ("opus", REVIEWER | {"Task"}),
}
# The six reviewers of the shared review gate: the routing table of the gate, all on
# opus (no fable anywhere). The agent files are synced from
# shared/review-gate and are never edited here.
GATE_ROSTER = {
    "gate-fr-nfr-reviewer": ("opus", REVIEWER),
    "gate-code-reviewer": ("opus", REVIEWER),
    "gate-security-reviewer": ("opus", REVIEWER),
    "gate-performance-reviewer": ("opus", REVIEWER),
    "gate-architecture-reviewer": ("opus", REVIEWER),
    "gate-qa-ops-reviewer": ("opus", REVIEWER),
}
GATE_COMMAND = "do-sdlc-review-gate"
SKILL_NAMES = {
    "review-gate",
    "alert-path",
    "backup-recovery",
    "bmad-autonomous-planning",
    "ci-operations",
    "cloudflare-edge",
    "cluster-operations",
    "contabo-hosting",
    "cost-optimization",
    "delivery-coordination",
    "drift-management",
    "edge-gateway",
    "environment-lifecycle",
    "evidence-and-coverage",
    "feature-flags",
    "gitops-platform",
    "gitops-promotion",
    "helm-chart-conventions",
    "incident-response",
    "infrastructure-best-practices",
    "k3s-cluster",
    "k8s-qa",
    "k8s-static-gates",
    "local-stack",
    "messaging-and-cache",
    "observability",
    "observability-stack",
    "platform-contract",
    "postgres-platform",
    "progressive-delivery",
    "python-pulumi",
    "security-iam",
    "supply-chain",
    "zero-downtime-database",
}
EPIC8_SKILLS = {
    "contabo-hosting",
    "k3s-cluster",
    "cluster-operations",
    "cloudflare-edge",
    "edge-gateway",
    "gitops-platform",
    "observability-stack",
    "alert-path",
    "postgres-platform",
    "messaging-and-cache",
    "infrastructure-best-practices",
}
CONTRACT_FILES = (
    "component-catalog.yml",
    "best-practices.yml",
    "mcp-servers.yml",
    "platform-contract.yml",
)
COMMIT_LITERAL = re.compile(
    r"^(feat|fix|refactor|build|chore|ci|docs|style|perf|test)\(#[0-9]+\): \S.*"
)
COMMIT_PLACEHOLDER = "type(#N): subject"
COMMIT_TEMPLATE = re.compile(
    r"^(feat|fix|refactor|build|chore|ci|docs|style|perf|test)"
    r"\(#<issue>\): [^<]*<[a-z]+>\S*$"
)
PROHIBITION = re.compile(
    r"\b(never|no|not|refus\w*|den(?:y|ied|ies)|forbid\w*|prohibit\w*|without|"
    r"must not|blocked|reject\w*|cannot|outside|do not|stops?)\b",
    re.I,
)
GIT_FLAG = re.compile(r"(?<![\w-])(-n|-f|--force(?:-with-lease)?)(?![\w-])")
ALWAYS_FORBIDDEN = re.compile(r"--no-verify|core\.hooksPath")


def unguarded_span(line: str) -> bool:
    """A mutating command span whose own sentence holds no prohibition word."""
    for match in MUTATING_SPAN.finditer(line):
        start = max(line.rfind(". ", 0, match.start()) + 1, 0)
        end = line.find(". ", match.end())
        sentence = line[start : end if end >= 0 else len(line)]
        if not PROHIBITION.search(sentence):
            return True
    return False


def is_prohibition(line: str) -> bool:
    """A prohibition word left once the forbidden tokens and flags are removed."""
    return bool(PROHIBITION.search(ALWAYS_FORBIDDEN.sub("", GIT_FLAG.sub("", line))))


RAW_TOOLS = (
    "helm|kubectl|kubeconform|kube-linter|trivy|pulumi|terraform|terraspace|"
    "conftest|promtool|k3d|docker|argocd|flux|kustomize|cosign|tflint|checkov|"
    "kubescape|curl|wget|npm|pip|uv|uvx|cargo|aws|gcloud|az|ssh|scp|rsync|psql|"
    "valkey-cli|redis-cli|k6|ansible|packer|vault|sops"
)
RAW_PREFIX = (
    r"(?:(?:env|command|exec|sudo|nohup|time)\s+(?:-\S+\s+(?:[^-\s]\S*\s+)?)*"
    r"|[A-Z_][A-Z0-9_]*=\S*\s+)*"
)
RAW_FENCE_LINE = re.compile(rf"^\s*(?:\$ |! )?{RAW_PREFIX}(?:{RAW_TOOLS})\b")
MUTATING_SPAN = re.compile(
    r"`(?:pulumi (?:up|destroy|import|refresh|cancel)|"
    r"helm (?:install|upgrade|rollback|uninstall)|"
    r"kubectl (?:apply|delete|patch|replace|create|edit|scale|autoscale|rollout|"
    r"drain|cordon|annotate|label)|argocd app (?:sync|edit|rollback|delete|set)|"
    r"terraform (?:apply|destroy)|gh workflow run|gh pr merge)\b[^`]*`"
)
LATEST_TAG = re.compile(r":latest\b|\btag[:=] *latest\b|\blatest tag\b")
BARE_PYTHON = re.compile(r"(?<![\w$\"/-])python3\b")
# The one place that runs `python3` on purpose: the workflow template of the platform
# repository, executed by a GitHub runner that holds no host trust contract.
WORKFLOW_PYTHON = "python3 -I devops-sdlc-plugin/plugins/devops-sdlc/scripts/"
FLAG_STATEMENTS = {
    "feature-flags": (
        "Every new behaviour ships behind a flag",
        "Evaluation fails closed",
        "never through a vendor SDK",
        "The agent holds no flag credential",
        "`qa-cohort`, `1`, `5`, `25`, `50-ab`, `100`",
        "Soak note:",
        "Never add `ignoreWarnings` or `skipChecklist`",
    ),
    "progressive-delivery": ("canary",),
}
SUPPLY_STATEMENTS = {
    "supply-chain": (
        "ghcr.io/<org>/<service>@sha256:<64 hex>",
        "A reference to any registry other than GHCR is a blocking finding",
        "A tag-only image, with no digest, is a blocking finding",
        "Dual cosign signing",
        "never holds a signing key",
        "A Kyverno resource of any kind in a diff is a blocking finding",
        "A plain `Secret` with data in a test or prod render set is a blocking finding",
    ),
}
OPERATIONAL_STATEMENTS = {
    "incident-response": (
        "Never runs `kubectl` with a write verb",
        "Never runs `argocd app sync`",
        "Never dispatches `flag-kill.yml`",
        "Never reads, prints or rotates a secret",
    ),
    "backup-recovery": (
        "Backup is proven by a restore, not by a schedule",
        "an archive gap or a failing archive command is a blocking finding",
    ),
    "drift-management": (
        "Git is the source of truth",
        "never accepted silently",
        "never changed to hide a drift",
    ),
    "cost-optimization": (
        "125 USD a month",
        "a fourth main node fails",
    ),
}


def flat_text(path):
    return " ".join(path.read_text(encoding="utf-8").split())


def fenced(text):
    """Yield (line, inside_fence, fence_info) for every line of a Markdown text."""
    inside, info = False, ""
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            inside = not inside
            info = line.lstrip()[3:].strip() if inside else ""
            continue
        yield line, inside, info


def prompt_files():
    """Every Markdown file of the commands, the agents and the skills."""
    return sorted(
        path
        for group in (COMMANDS, AGENTS, SKILLS)
        for path in group.rglob("*.md")
        if "__pycache__" not in path.parts
    )


def frontmatter(path):
    head = path.read_text(encoding="utf-8").split("---")[1]
    found = {}
    for line in head.strip().splitlines():
        key, _, value = line.partition(": ")
        found[key] = value.strip()
    return found


def description(path):
    return scalar(frontmatter(path)["description"])


def manifest_retiring(kind):
    manifest = component_state.load_manifest()
    return [e["path"] for e in manifest["retiring"] if e["kind"] == kind]


def retiring_present():
    """True when the retiring components are on disk; the test makes it all or none."""
    flags = {
        (PLUGIN / entry["path"]).is_file()
        for entry in component_state.load_manifest()["retiring"]
    }
    if len(flags) > 1:
        raise AssertionError("retiring components must be present all or none")
    return flags == {True}


def retiring_names(kind):
    return {
        pathlib.Path(p).parent.name if kind == "skill" else pathlib.Path(p).stem
        for p in manifest_retiring(kind)
    }


def first_helper(text):
    match = re.search(
        r'"\$TRUSTED_PYTHON" -I "\$DEVOPS_PLUGIN_ROOT/scripts/(\w+)\.py"', text
    )
    return match.group(1) if match else None


def escalation_fields(text):
    block = text.split("=== SDLC ESCALATION ===", 1)[1].split("=== END ===", 1)[0]
    return [line.split(":", 1)[0] for line in block.strip().splitlines()]


def h2_titles(text):
    return [
        line[3:]
        for line, inside, _ in fenced(text)
        if line.startswith("## ") and not inside
    ]


class CommandStructureTests(unittest.TestCase):
    """The eight commands (Story 6.2, FR-1, NFR-7)."""

    def commands(self):
        return {path.stem: path for path in sorted(COMMANDS.glob("*.md"))}

    def test_exactly_the_nine_command_files_exist(self):
        self.assertEqual(set(self.commands()), COMMAND_NAMES)

    def test_frontmatter_has_description_argument_hint_and_tools(self):
        for name, path in self.commands().items():
            with self.subTest(name=name):
                meta = frontmatter(path)
                self.assertGreaterEqual(len(description(path)), 20)
                self.assertTrue(meta["argument-hint"])
                self.assertIn("Bash", json.loads(meta["allowed-tools"]))

    def test_five_h2s_the_attempt_limit_and_the_seven_escalation_fields(self):
        for name, path in self.commands().items():
            text = path.read_text(encoding="utf-8")
            with self.subTest(name=name):
                self.assertEqual(h2_titles(text), list(H2S))
                self.assertIn("MAX_ITERATIONS=5", text)
                self.assertEqual(escalation_fields(text), list(ESCALATION_FIELDS))
                self.assertIn(f"stage: {name}", text)

    def test_every_command_links_the_single_reader_block(self):
        for name, path in self.commands().items():
            with self.subTest(name=name):
                text = path.read_text(encoding="utf-8")
                self.assertIn(READER_LINK, " ".join(text.split()))
                self.assertNotIn("<<'PY'", text)

    def test_profile_validation_is_the_first_helper_except_in_setup(self):
        for name, path in self.commands().items():
            text = path.read_text(encoding="utf-8")
            with self.subTest(name=name):
                self.assertIn(
                    '"$TRUSTED_PYTHON" -I "$DEVOPS_PLUGIN_ROOT/scripts/'
                    'validate_profile.py"',
                    text,
                )
                if name == "do-sdlc-setup":
                    self.assertIn("skips only `validate_profile.py`", flat_text(path))
                else:
                    self.assertEqual(first_helper(text), "validate_profile")

    def test_review_and_qa_hold_neither_write_nor_edit(self):
        for name in sorted(NO_WRITE_COMMANDS):
            tools = json.loads(frontmatter(self.commands()[name])["allowed-tools"])
            with self.subTest(name=name):
                self.assertFalse({"Write", "Edit"} & set(tools))

    def test_make_runs_in_the_background_with_a_log_path_and_a_poll(self):
        for name in sorted(RUNS_MAKE):
            text = flat_text(self.commands()[name])
            with self.subTest(name=name):
                self.assertRegex(text, r"in the background")
                self.assertIn("target/do-sdlc/logs/", text)
                self.assertRegex(text, r"\bpoll")

    def test_the_detectors_name_each_missing_part(self):
        text = self.commands()["do-sdlc-qa"].read_text(encoding="utf-8")
        broken = text.replace("recommended_action:", "next:")
        self.assertNotEqual(escalation_fields(broken), list(ESCALATION_FIELDS))
        self.assertNotEqual(
            h2_titles(text.replace("## Procedure", "## Steps")), list(H2S)
        )
        self.assertIsNone(first_helper("no helper here"))


class CommitAndFlagLiteralTests(unittest.TestCase):
    """Commit literals and forbidden flags (Story 6.2, FR-3)."""

    def test_every_commit_literal_matches_the_commit_regex(self):
        found = []
        for path in prompt_files():
            for literal in re.findall(r"`([a-z]+\(#[^`]*)`", flat_text(path)):
                found.append(literal)
                with self.subTest(path=path.name, literal=literal):
                    self.assertTrue(
                        literal == COMMIT_PLACEHOLDER
                        or COMMIT_LITERAL.match(literal)
                        or COMMIT_TEMPLATE.match(literal)
                    )
        self.assertIn("feat(#31): add canary rollout", found)

    def test_forbidden_flags_occur_only_on_prohibition_lines(self):
        for path in prompt_files():
            for number, line in enumerate(path.read_text("utf-8").splitlines(), 1):
                flagged = ALWAYS_FORBIDDEN.search(line) or (
                    re.search(r"\bgit\b", line) and GIT_FLAG.search(line)
                )
                if flagged:
                    with self.subTest(path=path.name, line=number):
                        self.assertTrue(is_prohibition(line), line)

    def test_the_matchers_catch_an_unguarded_line(self):
        self.assertTrue(ALWAYS_FORBIDDEN.search("git commit --no-verify"))
        self.assertTrue(GIT_FLAG.search("git push -f origin"))
        self.assertFalse(GIT_FLAG.search("git push --follow-tags"))
        self.assertFalse(PROHIBITION.search("git commit -n"))
        self.assertFalse(is_prohibition("Then run git commit --no-verify -m x."))
        self.assertFalse(is_prohibition("Then set core.hooksPath to a new folder."))
        self.assertTrue(is_prohibition("Never run git commit --no-verify."))
        self.assertFalse(COMMIT_LITERAL.match("update(#3): x"))
        self.assertFalse(COMMIT_LITERAL.match("feat(#<issue>): real subject"))
        self.assertFalse(COMMIT_LITERAL.match("feat(#3): "))
        self.assertFalse(COMMIT_TEMPLATE.match("feat(#<issue>): real subject"))
        self.assertTrue(COMMIT_TEMPLATE.match("docs(#<issue>): add story <n>"))
        self.assertTrue(COMMIT_LITERAL.match("feat(#3): add a rollout"))

    def test_raw_tool_and_mutating_span_matchers_see_wrapped_commands(self):
        for line in (
            "env HELM_DEBUG=1 helm upgrade x",
            "command kubectl apply -f a",
            "! kubectl get pods",
            "$ sudo kubectl get pods",
            "sudo -n kubectl apply -f a",
            "env -i helm upgrade x",
            "time -p sudo -n kubectl get pods",
            "KUBECONFIG=k kubectl get pods",
            "sudo -u root kubectl get pods",
            "env -u X helm upgrade x",
            "$ sudo -u root -n env -u X kubectl apply -f a",
            "exec kubectl apply -f a",
            "nohup helm upgrade x",
        ):
            self.assertTrue(RAW_FENCE_LINE.match(line), line)
        self.assertFalse(RAW_FENCE_LINE.match("$ sudo -n true"))
        self.assertFalse(RAW_FENCE_LINE.match("sudo -u root true"))
        self.assertFalse(RAW_FENCE_LINE.match("echo helm"))
        self.assertTrue(unguarded_span("Never merge. Then run `kubectl apply -f a`."))
        self.assertFalse(unguarded_span("Never run `kubectl apply -f a`. Then wait."))
        self.assertFalse(unguarded_span("No span here."))


class ReviewGateWiringTests(unittest.TestCase):
    """The review gate is wired into every finish path and mapped to this plugin."""

    LENSES = SKILLS / "review-gate" / "references" / "plugin-lenses.md"
    ROLES = ("fr-nfr", "code", "security", "performance", "architecture", "qa-ops")

    def test_every_link_of_the_lens_map_resolves(self):
        text = self.LENSES.read_text(encoding="utf-8")
        links = re.findall(r"\]\((\.\./[^)#]+)", text)
        self.assertGreaterEqual(len(links), 30)
        for link in links:
            with self.subTest(link=link):
                self.assertTrue((self.LENSES.parent / link).resolve().is_file())

    def test_the_lens_map_has_one_section_per_role_and_names_the_hooks(self):
        text = self.LENSES.read_text(encoding="utf-8")
        for role in self.ROLES:
            with self.subTest(role=role):
                self.assertIn(f"\n### {role}\n", text)
        for needle in (
            "platform-implementer",
            "do-sdlc-finish-pr",
            "sdlc-orchestrator",
            "fr_nfr_gate.py",
            "BMAD FR/NFR Review Gate",
            "specs/<N>-<slug>/",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, text)
        self.assertNotRegex(text, r"(?i)vilnacrm")

    def test_the_standalone_command_runs_the_skill_and_the_six_roles(self):
        text = flat_text(COMMANDS / f"{GATE_COMMAND}.md")
        self.assertIn("review-gate skill", text)
        self.assertIn("review_gate_check.py", text)
        for name in GATE_ROSTER:
            with self.subTest(name=name):
                self.assertIn(f"devops-sdlc:{name}", text)
        self.assertIn("platform-implementer", text)
        self.assertIn("stage: review-gate n/5", text)

    def test_every_finish_path_names_the_gate(self):
        for name in ("do-sdlc-finish-pr", "do-sdlc"):
            with self.subTest(name=name):
                text = flat_text(COMMANDS / f"{name}.md")
                self.assertIn("review gate", text)
                self.assertIn("review_gate_check.py", text)
        agent = flat_text(AGENTS / "sdlc-orchestrator.md")
        self.assertIn("review_gate_check.py", agent)

    def test_every_gate_file_states_the_reuse_rule(self):
        files = [
            COMMANDS / "do-sdlc-finish-pr.md",
            COMMANDS / f"{GATE_COMMAND}.md",
            COMMANDS / "do-sdlc.md",
            AGENTS / "sdlc-orchestrator.md",
            self.LENSES,
            PLUGIN / "docs" / "sdlc-loop.md",
        ]
        for path in files:
            with self.subTest(path=path.name):
                text = flat_text(path)
                self.assertRegex(text, r"(?i)reuse")
                self.assertIn("no round", text.lower())
                self.assertIn("attempts.json", text)
                self.assertRegex(text, r"(?i)no passing record exists for the head")

    def test_the_target_identity_agrees_everywhere(self):
        files = [
            COMMANDS / "do-sdlc-finish-pr.md",
            COMMANDS / f"{GATE_COMMAND}.md",
            COMMANDS / "do-sdlc.md",
            AGENTS / "sdlc-orchestrator.md",
            self.LENSES,
            PLUGIN / "docs" / "sdlc-loop.md",
        ]
        for path in files:
            with self.subTest(path=path.name):
                text = flat_text(path)
                self.assertIn("PR #<n>", text)
                self.assertIn("branch <name>", text)
                self.assertNotIn("issue #<N>", text)
                self.assertNotIn("`PR #N`", text)
        for path in (
            COMMANDS / "do-sdlc-finish-pr.md",
            COMMANDS / f"{GATE_COMMAND}.md",
            self.LENSES,
        ):
            with self.subTest(counts=path.name):
                text = flat_text(path)
                self.assertNotIn("count toward that branch's", text)
                self.assertNotIn("highest across both", text)
                self.assertIn("always `branch <name>`", text)
                self.assertRegex(text, r"(?i)no restart|restarts nothing")
        for path in (
            COMMANDS / "do-sdlc.md",
            AGENTS / "sdlc-orchestrator.md",
            PLUGIN / "docs" / "sdlc-loop.md",
        ):
            with self.subTest(key=path.name):
                text = flat_text(path)
                self.assertNotIn("count toward that branch's", text)
                self.assertIn("always `branch <name>`", text)
                self.assertRegex(text, r"(?i)no restart|restarts nothing")
        guide = flat_text(PLUGIN / "skills" / "AI-AGENT-GUIDE.md")
        self.assertIn(
            "ledger `target` of stage `review-gate` is always `branch <name>`", guide
        )
        self.assertIn("`round` equals the count reserved under that branch key", guide)
        self.assertIn("A passing record for the head reserves nothing", guide)

    def test_the_governance_block_requires_the_gate_before_finish(self):
        sys.path.insert(0, str(PLUGIN / "scripts"))
        import inject_governance

        block = "\n".join(inject_governance.BLOCK_LINES)
        self.assertIn("Review gate required before finish", block)
        self.assertIn("/do-sdlc-review-gate", block)

    def test_the_manifest_version_is_the_release_version(self):
        data = json.loads(
            (PLUGIN / ".claude-plugin" / "plugin.json").read_text("utf-8")
        )
        self.assertEqual(data["version"], "0.3.0")


class AgentRosterTests(unittest.TestCase):
    """The ten agents (Story 6.2, FR-22, FR-23, NFR-9)."""

    def agents(self):
        return {path.stem: path for path in sorted(AGENTS.glob("*.md"))}

    def test_the_agent_files_are_the_roster_plus_the_retiring_three(self):
        expected = set(ROSTER) | set(GATE_ROSTER)
        if retiring_present():
            expected |= retiring_names("agent")
        self.assertEqual(set(self.agents()), expected)
        self.assertEqual(len(retiring_names("agent")), 3)

    def test_each_agent_has_its_model_and_tool_set(self):
        for name, (model, tools) in ROSTER.items():
            meta = frontmatter(self.agents()[name])
            with self.subTest(name=name):
                self.assertEqual(meta["model"], model)
                self.assertEqual(set(meta["tools"].split(", ")), tools)

    def test_only_sonnet_and_opus_occur_outside_the_gate_reviewers(self):
        models = {
            frontmatter(path)["model"]
            for name, path in self.agents().items()
            if name not in GATE_ROSTER
        }
        self.assertLessEqual(models, {"sonnet", "opus"})

    def test_the_gate_reviewers_follow_the_gate_routing_table(self):
        for name, (model, tools) in GATE_ROSTER.items():
            meta = frontmatter(self.agents()[name])
            with self.subTest(name=name):
                self.assertEqual(meta["model"], model)
                self.assertEqual(set(meta["tools"].split(", ")), tools)
                self.assertFalse({"Write", "Edit"} & tools)
        table = (SKILLS / "review-gate" / "references" / "record-format.md").read_text(
            encoding="utf-8"
        )
        routed = dict(
            re.findall(r"^\| `[a-z-]+` \| `(gate-[a-z-]+)` \| `(\w+)` \|$", table, re.M)
        )
        self.assertEqual(routed, {n: m for n, (m, _) in GATE_ROSTER.items()})
        self.assertEqual({m for m in routed.values()}, {"opus"})
        workflow = (
            PLUGIN.parents[1] / ".github/workflows/devops-quality.yml"
        ).read_text(encoding="utf-8")
        self.assertIn("sonnet|opus", workflow)
        self.assertNotIn("fable", workflow)

    def test_reviewers_the_qa_tester_and_the_lead_hold_no_write_or_edit(self):
        for name in (
            "k8s-qa-tester",
            "fr-nfr-reviewer",
            "security-reviewer",
            "k8s-quality-reviewer",
            "rollout-safety-reviewer",
            "sdlc-orchestrator",
        ):
            with self.subTest(name=name):
                tools = set(frontmatter(self.agents()[name])["tools"].split(", "))
                self.assertFalse({"Write", "Edit"} & tools)

    def test_name_heading_and_file_agree_and_the_budget_is_five(self):
        for name in ROSTER:
            path = self.agents()[name]
            text = path.read_text(encoding="utf-8")
            with self.subTest(name=name):
                self.assertEqual(frontmatter(path)["name"], name)
                self.assertEqual(text.split("\n# ", 1)[1].split("\n", 1)[0], name)
                self.assertIn("## Iteration discipline", text)
                self.assertIn("MAX_ITERATIONS=5", text)

    def test_every_description_is_one_sentence_that_names_a_role(self):
        for name in ROSTER:
            text = description(self.agents()[name])
            with self.subTest(name=name):
                self.assertTrue(text.startswith("Use when "))
                self.assertTrue(text.endswith("."))
                self.assertIsNone(re.search(r"[.!?]\s+\S", text))
                self.assertRegex(text, r"\brole\b")

    def test_removed_agent_names_stay_inside_the_allowed_files(self):
        names = retiring_names("agent")
        documents = {
            pathlib.Path(p).stem
            for p in json.loads(
                (PLUGIN / "tests/component_manifest.json").read_text("utf-8")
            )["retired_documents"]
        }
        self.assertEqual(documents, {"preview-" + "authorization"})
        retired = names | retiring_names("skill") | documents
        allowed = {PLUGIN / "tests/component_manifest.json"}
        found = []
        for path in sorted(PLUGIN.rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts or path in allowed:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            if any(name in text for name in retired):
                found.append(path.relative_to(PLUGIN).as_posix())
        self.assertEqual(found, [])
        rows = [
            line
            for line in DECISION_GUIDE.read_text(encoding="utf-8").splitlines()
            if any(name in line for name in retired)
        ]
        self.assertEqual(rows, [])

    def test_the_retired_json_profile_stays_inside_the_migration_files(self):
        # NFR-17, narrowed by the W38 plan amendment: the 0.1.0 path is named only by
        # the migration document, the setup command's migration step, tests/fixtures
        # and the tests of these.
        allowed = {
            "docs/migration-from-0.1.md",
            "/".join(("commands", "do-sdlc-setup.md")),
            "tests/test_prompt_contracts.py",
        }
        found = []
        for path in sorted(PLUGIN.rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            rel = path.relative_to(PLUGIN).as_posix()
            if rel in allowed or rel.startswith("tests/fixtures/"):
                continue
            if "devops-sdlc.json" in path.read_text(encoding="utf-8", errors="ignore"):
                found.append(rel)
        self.assertEqual(found, [])


class SkillSetTests(unittest.TestCase):
    """The skill folders, the guides and the statements (Story 6.2)."""

    def folders(self):
        return {path.parent.name for path in SKILLS.glob("*/SKILL.md")}

    def test_the_folders_are_the_34_skills_plus_the_four_retiring(self):
        expected = set(SKILL_NAMES)
        if retiring_present():
            expected |= retiring_names("skill")
        self.assertEqual(self.folders(), expected)
        self.assertEqual(len(SKILL_NAMES), 34)
        self.assertEqual(len(retiring_names("skill")), 4)
        self.assertLessEqual(EPIC8_SKILLS, self.folders())

    def test_names_descriptions_and_the_reader_link(self):
        for name in sorted(self.folders()):
            path = SKILLS / name / "SKILL.md"
            with self.subTest(name=name):
                self.assertEqual(frontmatter(path)["name"], name)
                self.assertTrue(description(path).startswith("Use when "))
                if name == "review-gate":
                    # Synced from shared/review-gate: it names the lens map instead.
                    self.assertIn("references/plugin-lenses.md", flat_text(path))
                    continue
                self.assertIn("claude-and-codex-backend-contract", flat_text(path))

    def test_every_skill_is_in_the_decision_guide_and_the_agent_guide(self):
        for guide in (DECISION_GUIDE, GUIDE):
            rows = re.findall(
                r"^- \[([^]]+)\]\([^)]*/SKILL\.md\)", guide.read_text("utf-8"), re.M
            )
            with self.subTest(guide=guide.name):
                self.assertEqual(sorted(rows), sorted(self.folders()))

    def test_the_guides_hold_exactly_one_reader_block_that_commands_link(self):
        text = GUIDE.read_text(encoding="utf-8")
        self.assertEqual(text.count("<<'PY'"), 1)
        self.assertEqual(text.count("\n## Claude and Codex backend contract\n"), 1)
        others = [
            path.name
            for path in prompt_files()
            if path != GUIDE and "<<'PY'" in path.read_text("utf-8")
        ]
        self.assertEqual(others, [])

    def test_the_guard_flags_occur_only_on_prohibition_lines(self):
        for path in prompt_files():
            for number, line in enumerate(path.read_text("utf-8").splitlines(), 1):
                if "ignoreWarnings" in line or "skipChecklist" in line:
                    with self.subTest(path=path.name, line=number):
                        self.assertRegex(line, PROHIBITION)

    def test_the_flag_supply_chain_and_operational_statements_exist(self):
        for table in (FLAG_STATEMENTS, SUPPLY_STATEMENTS, OPERATIONAL_STATEMENTS):
            for name, needles in table.items():
                text = flat_text(SKILLS / name / "SKILL.md")
                for needle in needles:
                    with self.subTest(skill=name, needle=needle):
                        self.assertIn(needle, text)

    def test_the_three_new_contract_files_and_the_platform_contract_exist(self):
        for name in CONTRACT_FILES:
            path = PLUGIN / "contract" / name
            with self.subTest(name=name):
                self.assertTrue(path.is_file())
                self.assertGreater(path.stat().st_size, 0)


class GrepTests(unittest.TestCase):
    """No shell, raw tool, bare interpreter or floating tag (NFR-5, NFR-10, NFR-16)."""

    def test_scripts_use_no_shell_and_no_os_system(self):
        for path in sorted((PLUGIN / "scripts").glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                shell = (
                    isinstance(node, ast.keyword)
                    and node.arg == "shell"
                    and (
                        isinstance(node.value, ast.Constant)
                        and node.value.value is True
                    )
                )
                system = (
                    isinstance(node, ast.Attribute)
                    and node.attr in {"system", "popen"}
                    and isinstance(node.value, ast.Name)
                    and node.value.id == "os"
                )
                with self.subTest(path=path.name, line=getattr(node, "lineno", 0)):
                    self.assertFalse(shell or system)

    def test_prompts_name_no_shell_escape_on_an_unguarded_line(self):
        for path in prompt_files():
            for number, line in enumerate(path.read_text("utf-8").splitlines(), 1):
                if "shell=True" in line or "os.system" in line:
                    with self.subTest(path=path.name, line=number):
                        self.assertRegex(line, PROHIBITION)

    def test_no_raw_tool_invocation_in_a_prompt(self):
        for path in prompt_files():
            for number, (line, inside, _) in enumerate(
                fenced(path.read_text("utf-8")), 1
            ):
                raw = (inside and RAW_FENCE_LINE.match(line)) or unguarded_span(line)
                with self.subTest(path=path.name, line=number):
                    self.assertFalse(raw)

    def test_no_bare_python3_outside_a_prohibition_or_the_workflow_template(self):
        for path in prompt_files():
            for number, (line, inside, info) in enumerate(
                fenced(path.read_text("utf-8")), 1
            ):
                if not BARE_PYTHON.search(line) or PROHIBITION.search(line):
                    continue
                template = (
                    path.parent.name == "gitops-promotion"
                    and inside
                    and info == "yaml"
                    and line.strip().startswith(WORKFLOW_PYTHON)
                )
                with self.subTest(path=path.name, line=number):
                    self.assertTrue(template)

    def test_no_latest_image_tag_outside_a_prohibition_line(self):
        for path in prompt_files():
            for number, line in enumerate(path.read_text("utf-8").splitlines(), 1):
                if LATEST_TAG.search(line):
                    with self.subTest(path=path.name, line=number):
                        self.assertRegex(line, PROHIBITION)

    def test_the_grep_matchers_catch_a_planted_violation(self):
        self.assertTrue(RAW_FENCE_LINE.match("  kubectl apply -f x.yaml"))
        self.assertFalse(
            RAW_FENCE_LINE.match('"$TRUSTED_PYTHON" -I x.py -- kubectl get')
        )
        self.assertTrue(MUTATING_SPAN.search("run `helm upgrade x` now"))
        self.assertTrue(BARE_PYTHON.search("python3 -I x.py"))
        self.assertFalse(BARE_PYTHON.search('"$TRUSTED_PYTHON" -I x.py'))
        self.assertTrue(LATEST_TAG.search("image: nginx:latest"))
        self.assertFalse(LATEST_TAG.search("runs-on: ubuntu-latest"))


class PluginQualityConformanceTests(unittest.TestCase):
    """The prompt-quality lint and the manifest checks (Story 6.7, NFR-1, FR-33)."""

    REPO = PLUGIN.parents[1]
    LINT = REPO / "tools/plugin-quality/lint/lint_all.py"

    def lint(self, *paths):
        return subprocess.run(
            [sys.executable, "-I", str(self.LINT), "--json", *paths],
            capture_output=True,
            text=True,
            check=False,
            cwd=self.REPO,
        )

    def test_the_lint_reports_no_finding_for_the_plugin_and_the_repository(self):
        for paths in (("plugins/devops-sdlc",), ()):
            result = self.lint(*paths)
            with self.subTest(paths=paths):
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(json.loads(result.stdout), [])

    def escalation_module(self):
        lint_dir = str(self.REPO / "tools/plugin-quality/lint")
        if lint_dir not in sys.path:
            sys.path.insert(0, lint_dir)
        import _model
        import check_escalation

        return _model, check_escalation

    def test_the_escalation_rules_ran_over_the_plugin(self):
        model, escalation = self.escalation_module()
        artifacts = model.discover(PLUGIN)
        commands = [art for art in artifacts if art.kind == "command"]
        self.assertGreaterEqual(len(commands), 8)
        guarded = [
            art
            for art in commands
            if model.section_text(art.body, escalation.GUARD_SECTION["command"])
            is not None
        ]
        self.assertTrue(guarded)  # L26 evaluated these guard sections
        for art in guarded:
            section = model.section_text(art.body, "Iteration guard")
            with self.subTest(command=art.rel):
                self.assertTrue(escalation._has_iteration_bound(section))
        banners = [
            block
            for art in commands
            for block in escalation._escalation_blocks(art.body)
            if block[1] == escalation.ESCALATION_BANNER
        ]
        self.assertTrue(banners)  # L27 evaluated these blocks
        for _, _, fields in banners:
            self.assertTrue(set(escalation.REQUIRED_FIELDS) <= fields)
        self.assertEqual(escalation.check(PLUGIN), [])

    def test_the_escalation_rules_flag_a_planted_violation(self):
        _, escalation = self.escalation_module()
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            (root / "commands").mkdir()
            (root / "commands" / "x.md").write_text(
                "---\ndescription: x\n---\n\n## Iteration guard\n\n"
                "No cap is stated here.\n\n## Failure escalation\n\n"
                "=== SDLC ESCALATION ===\nstage: x\n=== END ===\n",
                encoding="utf-8",
            )
            checks = {finding.check for finding in escalation.check(root)}
        self.assertEqual(checks, {"L26", "L27"})

    def test_no_prompt_file_carries_a_lint_suppression(self):
        pattern = re.compile(r"plugin-quality\s*:\s*(ignore|disable|skip)", re.I)
        found = [
            path.name
            for path in prompt_files()
            if pattern.search(path.read_text(encoding="utf-8"))
        ]
        self.assertEqual(found, [])

    def test_the_manifest_names_the_plugin_and_the_component_folders_exist(self):
        manifest = json.loads(
            (PLUGIN / ".claude-plugin/plugin.json").read_text(encoding="utf-8")
        )
        self.assertEqual(manifest["name"], PLUGIN.name)
        for key in ("version", "description", "license"):
            self.assertTrue(manifest[key])
        for key in ("commands", "agents", "skills"):
            with self.subTest(key=key):
                self.assertTrue((PLUGIN / key).is_dir())

    def test_command_agent_and_skill_names_agree_with_their_files(self):
        commands = sorted(COMMANDS.glob("*.md"))
        self.assertTrue(commands)
        for path in commands:
            meta = frontmatter(path)
            with self.subTest(command=path.stem):
                self.assertTrue(path.stem.startswith("do-sdlc"))
                self.assertTrue(description(path).endswith("."))
                self.assertIn("allowed-tools", meta)
                heading = path.read_text(encoding="utf-8").split("\n# ", 1)[1]
                self.assertTrue(heading.startswith("/" + path.stem))
        for path in sorted(AGENTS.glob("*.md")):
            with self.subTest(agent=path.stem):
                self.assertEqual(frontmatter(path)["name"], path.stem)
        for path in sorted(SKILLS.glob("*/SKILL.md")):
            with self.subTest(skill=path.parent.name):
                self.assertEqual(frontmatter(path)["name"], path.parent.name)
                self.assertTrue(description(path).endswith("."))

    def test_the_model_values_are_the_routing_table(self):
        sonnet = {n for n, (model, _) in ROSTER.items() if model == "sonnet"}
        self.assertEqual(
            sonnet,
            {
                "platform-planner",
                "platform-implementer",
                "ci-fixer",
                "pr-comment-resolver",
            },
        )
        for name, (model, _) in {**ROSTER, **GATE_ROSTER}.items():
            with self.subTest(name=name):
                self.assertEqual(frontmatter(AGENTS / f"{name}.md")["model"], model)
        self.assertEqual(len(set(ROSTER) - sonnet), 6)
        self.assertEqual({model for model, _ in GATE_ROSTER.values()}, {"opus"})


if __name__ == "__main__":
    unittest.main()
