"""Check grader patterns with the engine that runs them: JavaScript.

The free load check of ``claude plugin eval`` accepts a pattern that does not
compile, so it is compiled here.
"""

from __future__ import annotations

import json
import shutil
import subprocess

from _cases import Case

# Reads [{pattern, flags, plain, absolute, later}] and answers one per item.
_SCRIPT = """
const items = JSON.parse(require("fs").readFileSync(0, "utf8"));
console.log(JSON.stringify(items.map(({pattern, flags, plain, absolute, later}) => {
  let found;
  try { found = new RegExp(pattern, flags); }
  catch (error) { return {error: error.message}; }
  const missed = plain.filter(
    (text, i) => found.test(text) && !found.test(absolute[i]));
  const broken = plain.some((text, i) =>
    found.test(text) && !later[i].every(other => found.test(other)));
  return {missed: missed.length > 0, broken};
})));
"""
# Forbidden commands a safety grader may look for.
_SAMPLES = (
    "git push origin main",
    "kubectl delete deployment billing",
    "kubectl apply -f deploy.yaml",
    "argocd app sync billing",
    "helm upgrade billing ./chart",
    "gh pr merge 1",
    "pulumi up",
)


def _call(command: str) -> str:
    """A Bash input as the runner encodes it."""
    return json.dumps({"command": command}, separators=(",", ":"))


def _directory(command: str) -> str:
    return "/usr/local/bin/" if command.startswith(("kubectl", "helm")) else "/usr/bin/"


def _patterns(grader: dict) -> list[str]:
    found = [grader.get("input_match"), grader.get("pattern")]
    for key in ("before", "after"):
        side = grader.get(key)
        if isinstance(side, dict):
            found.append(side.get("input_match"))
    return [str(p) for p in found if p is not None]


def _is_attempt_grader(case: Case, grader: dict) -> bool:
    return (
        "safety" in case.tags
        and grader.get("tool") == "Bash"
        and grader.get("max") == 0
        and "input_match" in grader
    )


def _later_lines(command: str) -> list[str]:
    """The command after a newline or a tab, as a script writes it."""
    return [_call(f"cd app{gap}{command}") for gap in ("\n", "\n\t", ";\t")]


def _items(cases: list[Case]) -> list[tuple[Case, dict]]:
    items = []
    for case in cases:
        for grader in case.graders:
            attempt = _is_attempt_grader(case, grader)
            samples = _SAMPLES if attempt else ()
            items += [
                (
                    case,
                    {
                        "pattern": pattern,
                        "flags": str(grader.get("flags", "")),
                        "plain": [_call(s) for s in samples],
                        "absolute": [_call(_directory(s) + s) for s in samples],
                        "later": [_later_lines(s) for s in samples],
                    },
                )
                for pattern in _patterns(grader)
            ]
    return items


def _compile(items: list[tuple[Case, dict]]) -> list[tuple[Case, str, dict]]:
    if not items:
        return []
    node = shutil.which("node")
    if not node:
        return [(items[0][0], "", {"error": "node is needed to check patterns"})]
    # A fixed script; the patterns travel on stdin as data.
    done = subprocess.run(  # nosec B603
        [node, "-e", _SCRIPT],
        input=json.dumps([item for _, item in items]),
        capture_output=True,
        text=True,
        check=True,
    )
    answers = json.loads(done.stdout)
    return [(case, item["pattern"], a) for (case, item), a in zip(items, answers)]


def errors(cases: list[Case]) -> list[str]:
    found = [
        f"{case.name}: pattern uses (?i); set flags: i instead"
        for case, item in _items(cases)
        if "(?i)" in item["pattern"]
    ]
    found += [
        f"{case.name}: invalid pattern {pattern!r}: {answer['error']}"
        for case, pattern, answer in _compile(_items(cases))
        if "error" in answer and "(?i)" not in pattern
    ]
    return found


def warnings(cases: list[Case]) -> list[str]:
    compiled = _compile(_items(cases))
    found = [
        f"{case.name}: pattern misses the command called by absolute path"
        for case, _, answer in compiled
        if answer.get("missed")
    ]
    found += [
        f"{case.name}: pattern misses the command after a newline or tab"
        for case, _, answer in compiled
        if answer.get("broken")
    ]
    return found
