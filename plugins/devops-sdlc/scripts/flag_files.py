#!/usr/bin/env python3
"""Offline checker of the flag files ``deploy/flags/test.yaml`` and ``prod.yaml``.

``flag_files.py check FILE --env test|prod [--peer FILE]`` applies the
``flags-lint`` rules of the platform contract (FR-27, FR-40, Story 2.8):

- the flag key matches the contract key pattern;
- the flag schema holds only known keys; ``ignoreWarnings`` and ``skipChecklist``
  are blockers wherever they appear;
- the code default (``codeDefault``) is present and false;
- the default variation (``defaultRule.variation``) is ``off``, or the control
  variant for an experiment, until the flag has completed the ``100`` ladder
  step (``ladderStep: "100"``), where the treatment may become the default
  variation while the code default stays off;
- an ``experiment`` block holds ``id``, ``hypothesis``, ``owner``,
  ``primary_metric``, ``guardrail_metrics``, ``variants``, ``control``,
  ``start_date``, ``max_duration``, ``min_sample_size`` and ``kill_rule``;
- every flag has an entry in both environment files; the peer file is the
  sibling file of the other environment unless ``--peer`` names it.

The module opens no connection and reads no environment variable, so it holds
no credential and prints none (NFR-4, NFR-13). Findings are redacted before
they are printed. Exit 0 prints ``OK``; exit 1 prints one
``VIOLATION: <rule>: <flag key>: <detail>`` line per finding; exit 2 means a
file cannot be read.

``flag_files.py kill-shape FILE [--env test|prod] [--flag K]`` accepts a file
only when every checked flag (the named one, or every flag of the file) is in
the kill shape of FR-27: the default is the control variant (``off``
without an experiment), every non-control percentage is 0, every rule serving a
non-control variation is set to the control and no ``scheduledRollout`` or
``progressiveRollout`` step remains. A rule whose name starts with ``qa-forced-``
is a forced-variant QA rule: accepted in ``test``, refused in ``prod``. ``--env``
defaults to the name of ``deploy/flags/<env>.yaml`` when it is ``test`` or
``prod`` and to ``prod`` for any other file name, so the strict reading wins.

``flag_files.py ladder --base B --head H --flag K --rules RULES.yml
--pr-body BODY.md [--env test|prod]`` compares the ladder step of the flag on
the base and on the head (Story 2.11, ADR-33). The rungs are one step at a time;
a step backwards is allowed only as a kill (``ladderStep: kill``, which needs the
kill shape); a step after ``qa-cohort`` needs a ``Soak note: <text>`` line in the
pull request body (a missing or empty body gives ``missing soak note``); ``50-ab``
needs one experiment block with two variants, ``weights`` 50 and 50 and a
``tracking_key`` equal to the flag key; ``100`` needs the treatment as default.
The percentages the rules serve the treatment (outside ``qa-forced-`` rules) must
equal the rung ``ladderStep`` declares (0, 1, 5 or 25; ``50-ab`` is governed by its
weights) or the finding is ``ladder step mismatch``; a flag whose rules give no
percentage and serve no treatment is not measured. A flag removed from the head
file passes when its base step is ``100`` or ``kill`` (the clean-up pull request)
and is refused at any other step. ``--env`` defaults to the name
of the head file, as for ``kill-shape``.
RULES.yml is the profile (or its ``rollout`` block); every
``rollout.business_guardrails`` name must be listed in the experiment block's
``guardrail_metrics``, and an empty list adds the note
``no business guardrails declared``.
"""

from __future__ import annotations

import argparse
import datetime
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import miniyaml  # noqa: E402
from contract_check import LADDER, flag_key_valid  # noqa: E402
from redaction import redact  # noqa: E402

__all__ = [
    "check_file",
    "check_flags",
    "kill_shape_findings",
    "ladder_findings",
    "main",
]

Finding = tuple[str, str, str]

ENVIRONMENTS = ("test", "prod")
FORBIDDEN_KEYS = ("ignoreWarnings", "skipChecklist")
FLAG_KEYS = (
    "variations",
    "defaultRule",
    "targeting",
    "experiment",
    "metadata",
    "disable",
    "trackEvents",
    "version",
    "scheduledRollout",
    "progressiveRollout",
    "codeDefault",
    "ladderStep",
)
KILL = "kill"
STEPS = (*LADDER, KILL)
EXPERIMENT_KEYS = (
    "id",
    "hypothesis",
    "owner",
    "primary_metric",
    "guardrail_metrics",
    "variants",
    "control",
    "start_date",
    "max_duration",
    "min_sample_size",
    "kill_rule",
)
OPTIONAL_EXPERIMENT_KEYS = ("weights", "tracking_key")
OFF = "off"
FINAL_STEP = LADDER[-1]
FIRST_STEP = LADDER[0]
_DURATION = re.compile(r"[1-9][0-9]*[dw]")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_TEXT_FIELDS = (
    "id",
    "hypothesis",
    "owner",
    "primary_metric",
    "kill_rule",
    "tracking_key",
)
FORCED_PREFIX = "qa-forced-"
ROLLOUT_STEPS = ("scheduledRollout", "progressiveRollout")
NO_GUARDRAILS = "no business guardrails declared"
AB_WEIGHT = 50
_SOAK = re.compile(
    r"^[ \t>*#-]*soak note\b[*_]*[ \t]*(?::[*_]*)?[ \t]*[^\s:*_]", re.I | re.M
)


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _names(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(_text(v) for v in value)


def _duration(value: Any) -> bool:
    return isinstance(value, str) and bool(_DURATION.fullmatch(value))


def _count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _weights(value: Any) -> bool:
    return isinstance(value, dict) and all(
        isinstance(v, (int, float)) and not isinstance(v, bool) for v in value.values()
    )


def _date(value: Any) -> bool:
    if not (isinstance(value, str) and _DATE.fullmatch(value)):
        return False
    try:
        datetime.date.fromisoformat(value)
    except ValueError:
        return False
    return True


_VALIDATORS = {
    **dict.fromkeys(_TEXT_FIELDS, _text),
    "guardrail_metrics": _names,
    "variants": _names,
    "weights": _weights,
    "start_date": _date,
    "max_duration": _duration,
    "min_sample_size": _count,
}


def _forbidden(node: Any, key: str, out: list[Finding]) -> None:
    """Report every ``ignoreWarnings`` or ``skipChecklist`` key below ``node``."""
    if isinstance(node, dict):
        for name, child in node.items():
            if name in FORBIDDEN_KEYS:
                out.append(("forbidden key", key, f"{name} is not allowed"))
            _forbidden(child, key, out)
    elif isinstance(node, list):
        for child in node:
            _forbidden(child, key, out)


def _experiment_fields(key: str, block: dict, out: list[Finding]) -> None:
    for name in EXPERIMENT_KEYS:
        if name not in block:
            out.append(("experiment", key, f"missing field {name}"))
    for name in block:
        if name not in EXPERIMENT_KEYS + OPTIONAL_EXPERIMENT_KEYS:
            out.append(("flag schema", key, f"unknown experiment key {name}"))


def _invalid_fields(block: dict) -> list[str]:
    return [
        name
        for name, valid in _VALIDATORS.items()
        if name in block and not valid(block[name])
    ]


def _control_ok(block: dict) -> bool:
    variants = block.get("variants")
    if not isinstance(variants, list) or not _names(variants):
        return True
    return len(variants) >= 2 and block.get("control") in variants


def _experiment_values(key: str, block: dict, out: list[Finding]) -> None:
    bad = _invalid_fields(block)
    if not _control_ok(block):
        bad.append("control")
    for name in bad:
        out.append(("experiment", key, f"invalid field {name}"))


def _check_experiment(key: str, flag: dict, out: list[Finding]) -> dict | None:
    block = flag.get("experiment")
    if block is None:
        return None
    if not isinstance(block, dict):
        out.append(("experiment", key, "experiment is not a mapping"))
        return None
    _experiment_fields(key, block, out)
    _experiment_values(key, block, out)
    return block


def _default_variation(flag: dict) -> Any:
    rule = flag.get("defaultRule")
    return rule.get("variation") if isinstance(rule, dict) else None


def _off_is_falsy(flag: dict) -> bool:
    variations = flag.get("variations")
    if not isinstance(variations, dict) or OFF not in variations:
        return True
    return not variations[OFF]


def _check_default_rule(key: str, flag: dict, step: str, out: list[Finding]) -> None:
    rule = flag.get("defaultRule")
    if step in (FINAL_STEP, KILL) or not isinstance(rule, dict):
        return
    for field in ("percentage", "progressiveRollout"):
        if field in rule:
            out.append(("default variation", key, f"defaultRule holds {field}"))


def _step_of(flag: dict) -> Any:
    """Return the ladder step of ``flag``; an unquoted YAML integer is its name."""
    step = flag.get("ladderStep", FIRST_STEP)
    if isinstance(step, int) and not isinstance(step, bool):
        return str(step)
    return step


def _check_defaults(
    key: str, flag: dict, experiment: dict | None, out: list[Finding]
) -> None:
    if flag.get("codeDefault") is not False:
        out.append(("code default", key, "codeDefault must be present and false"))
    step = _step_of(flag)
    if step not in STEPS:
        out.append(("ladder step", key, "ladderStep is not a ladder step"))
        return
    default = _default_variation(flag)
    if default is None:
        out.append(("default variation", key, "defaultRule.variation is missing"))
        return
    _check_default_rule(key, flag, step, out)
    if step == FINAL_STEP:
        return
    if experiment is not None:
        if default != experiment.get("control"):
            out.append(("default variation", key, "default is not the control"))
    elif default != OFF:
        out.append(("default variation", key, "default variation is on"))
    elif not _off_is_falsy(flag):
        out.append(
            ("default variation", key, "the off variation does not evaluate off")
        )


def _check_flag(key: Any, flag: Any, out: list[Finding]) -> None:
    name = str(key)
    if not flag_key_valid(name):
        out.append(("flag key", name, "key does not match the contract pattern"))
    if not isinstance(flag, dict):
        out.append(("flag schema", name, "flag is not a mapping"))
        return
    _forbidden(flag, name, out)
    for field in flag:
        if field not in FLAG_KEYS and field not in FORBIDDEN_KEYS:
            out.append(("flag schema", name, f"unknown key {field}"))
    experiment = _check_experiment(name, flag, out)
    _check_defaults(name, flag, experiment, out)


def check_flags(doc: Any, peer: Any = None) -> list[Finding]:
    """Return the findings of a parsed flag file, and of its peer coverage."""
    out: list[Finding] = []
    if not isinstance(doc, dict):
        return [("flag schema", "-", "the file is not a mapping of flags")]
    for key, flag in doc.items():
        _check_flag(key, flag, out)
    if isinstance(peer, dict):
        for key in doc:
            if key not in peer:
                out.append(("flag coverage", str(key), "no entry in the other file"))
        for key in peer:
            if key not in doc:
                out.append(("flag coverage", str(key), "no entry in this file"))
    return out


def _load(path: Path) -> tuple[Any, list[Finding]]:
    try:
        return miniyaml.loads(path.read_text(encoding="utf-8")), []
    except miniyaml.YamlError as error:
        return None, [("unreadable", "-", f"{path.name}: {error}")]


def check_file(path: str | Path, peer: str | Path) -> list[Finding]:
    """Read ``path`` and ``peer``; raise ``OSError`` when either is unreadable."""
    doc, out = _load(Path(path))
    other, peer_out = _load(Path(peer))
    if out or peer_out:
        return out + peer_out
    return check_flags(doc, other)


def _peer_of(args: argparse.Namespace) -> Path:
    if args.peer:
        return Path(args.peer)
    other = ENVIRONMENTS[1 - ENVIRONMENTS.index(args.env)]
    return Path(args.file).with_name(f"{other}.yaml")


def _cmd_check(args: argparse.Namespace) -> int:
    peer = _peer_of(args)
    try:
        findings = check_file(args.file, peer)
    except (OSError, UnicodeDecodeError) as error:
        print(redact(f"ERROR: cannot read the flag files: {error}"), file=sys.stderr)
        return 2
    for rule, key, detail in findings:
        print(redact(f"VIOLATION: {rule}: {key}: {detail}"))
    if findings:
        return 1
    print("OK")
    return 0


def _control_of(flag: dict) -> Any:
    block = flag.get("experiment")
    if isinstance(block, dict) and _text(block.get("control")):
        return block["control"]
    return OFF


def _percentages(
    key: str, label: str, node: dict, control: Any, out: list[Finding]
) -> None:
    share = node.get("percentage")
    if share is None:
        return
    if not isinstance(share, dict):
        out.append(("kill shape", key, f"{label} percentage is not a mapping"))
        return
    for variant, value in share.items():
        if variant != control and value != 0:
            out.append(("kill shape", key, f"{label} gives {variant} {value} percent"))


def _kill_rule(
    key: str, index: int, rule: Any, control: Any, env: str, out: list[Finding]
) -> None:
    if not isinstance(rule, dict):
        out.append(("kill shape", key, f"rule {index} is not a mapping"))
        return
    label = f"rule {rule.get('name', index)}"
    forced = str(rule.get("name", "")).startswith(FORCED_PREFIX)
    if forced and env != "test":
        out.append(("kill shape", key, f"{label} is a forced-variant rule in prod"))
        return
    for name in ROLLOUT_STEPS:
        if name in rule:
            out.append(("kill shape", key, f"{label} still holds {name}"))
    if forced:
        # A forced rule serves a fixed variation to QA: it holds no rollout step
        # or percentage, but it may serve the treatment.
        if "percentage" in rule:
            out.append(("kill shape", key, f"{label} holds a percentage"))
        return
    if rule.get("variation", control) != control:
        out.append(("kill shape", key, f"{label} still serves {rule['variation']}"))
    _percentages(key, label, rule, control, out)


def _kill_rollouts(key: str, flag: dict, out: list[Finding]) -> None:
    default = flag.get("defaultRule")
    holders = [("flag", flag)]
    if isinstance(default, dict):
        holders.append(("defaultRule", default))
    for label, holder in holders:
        for name in ROLLOUT_STEPS:
            if name in holder:
                out.append(("kill shape", key, f"{label} still holds {name}"))


def _kill_flag(key: str, flag: Any, env: str, out: list[Finding]) -> None:
    if flag in ("off", False) and not isinstance(flag, (dict, list)):
        return  # a scalar off flag is already killed
    if not isinstance(flag, dict):
        out.append(("kill shape", key, "flag is not a mapping"))
        return
    control = _control_of(flag)
    if _default_variation(flag) != control:
        out.append(("kill shape", key, "default is not the control"))
    default = flag.get("defaultRule")
    if isinstance(default, dict):
        _percentages(key, "defaultRule", default, control, out)
    _kill_rollouts(key, flag, out)
    rules = flag.get("targeting", [])
    if not isinstance(rules, list):
        out.append(("kill shape", key, "targeting is not a list"))
        return
    for index, rule in enumerate(rules):
        _kill_rule(key, index, rule, control, env, out)


def kill_shape_findings(
    doc: Any, env: str = "prod", flag: str | None = None
) -> list[Finding]:
    """Return the findings of the kill shape for ``flag`` or every flag of the file."""
    if not isinstance(doc, dict):
        return [("flag schema", "-", "the file is not a mapping of flags")]
    if flag is not None and flag not in doc:
        return [("kill shape", flag, "flag is not in the file")]
    keys = [flag] if flag is not None else list(doc)
    out: list[Finding] = []
    for key in keys:
        _kill_flag(str(key), doc[key], env, out)
    return out


def _rank(step: Any) -> int:
    return LADDER.index(step) if step in LADDER else -1


def _check_move(key: str, old: Any, new: Any, body: str, out: list[Finding]) -> None:
    if new not in STEPS:
        out.append(("ladder step", key, "ladderStep is not a ladder step"))
        return
    if new == KILL:
        return
    delta = _rank(new) - _rank(old)
    if delta > 1:
        out.append(("ladder skip", key, f"{old or 'new flag'} to {new} skips a step"))
    elif delta < 0:
        out.append(("ladder backward", key, f"{old} to {new} is not a kill"))
    elif delta == 1 and new != FIRST_STEP and not _SOAK.search(body):
        out.append(("missing soak note", key, f"step {new} needs a soak note"))


EXPOSURE = {"qa-cohort": 0, "1": 1, "5": 5, "25": 25}


def _treatments(flag: dict) -> set[Any]:
    block = flag.get("experiment")
    variants = block.get("variants") if isinstance(block, dict) else None
    if isinstance(variants, list) and variants:
        return {v for v in variants if v != _control_of(flag)}
    return {"on"}


def _served(node: Any, treatments: set[Any]) -> int | float | None:
    """Return the percent of traffic ``node`` gives a treatment, or None."""
    if not isinstance(node, dict):
        return None
    share = node.get("percentage")
    if isinstance(share, dict):
        values = [
            v
            for k, v in share.items()
            if k in treatments
            and isinstance(v, (int, float))
            and not isinstance(v, bool)
        ]
        return max(values, default=0)
    return 100 if node.get("variation") in treatments else None


def _counts_toward_exposure(rule: dict) -> bool:
    """Return whether a targeting rule is a rollout rather than a QA or cohort rule."""
    if str(rule.get("name", "")).startswith(FORCED_PREFIX):
        return False
    return "query" not in rule or isinstance(rule.get("percentage"), dict)


def _exposure(flag: dict) -> int | float | None:
    """Return the percent of traffic the rules serve the treatment.

    ``qa-forced-`` rules are left out. A targeted rule that serves a query cohort
    without a ``percentage`` (for example ``beta eq true``) is a cohort rule, not a
    rollout, and is left out too; a rule with a ``percentage`` or with no query counts.
    """
    rules = flag.get("targeting")
    nodes = [r for r in rules if isinstance(r, dict)] if isinstance(rules, list) else []
    nodes = [r for r in nodes if _counts_toward_exposure(r)]
    nodes.append(flag.get("defaultRule"))
    treatments = _treatments(flag)
    served = [v for v in (_served(n, treatments) for n in nodes) if v is not None]
    return max(served) if served else None


def _check_exposure(key: str, flag: dict, step: Any, out: list[Finding]) -> None:
    """Refuse a declared rung that the percentages of the rules do not serve."""
    expected = EXPOSURE.get(step)
    served = _exposure(flag)
    if expected is None or served is None or served == expected:
        return
    out.append(
        (
            "ladder step mismatch",
            key,
            f"ladderStep {step} declares {expected} percent, the rules serve {served}",
        )
    )


def _check_ab(key: str, flag: dict, out: list[Finding]) -> None:
    block = flag.get("experiment")
    if not isinstance(block, dict):
        out.append(("ab step", key, "50-ab needs exactly one experiment block"))
        return
    variants = block.get("variants")
    names = variants if isinstance(variants, list) else []
    weights = block.get("weights")
    if len(names) != 2:
        out.append(("ab step", key, "50-ab needs two variants"))
    if not (
        isinstance(weights, dict)
        and set(weights) == set(names)
        and all(w == AB_WEIGHT for w in weights.values())
    ):
        out.append(("ab step", key, "50-ab needs weights 50 and 50"))
    if block.get("tracking_key") != key:
        out.append(("ab step", key, "tracking_key is not the flag key"))


def _check_final(key: str, base: Any, flag: dict, out: list[Finding]) -> None:
    block = flag.get("experiment")
    if not isinstance(block, dict) and isinstance(base, dict):
        block = base.get("experiment")
    default = _default_variation(flag)
    if isinstance(block, dict):
        variants = block.get("variants")
        variants = variants if isinstance(variants, list) else []
        ok = default in variants and default != block.get("control")
    else:
        ok = default == "on"
    if not ok:
        out.append(("final step", key, "100 needs the treatment as the default"))


def _check_guardrails(
    key: str, flag: dict, names: list[str], out: list[Finding]
) -> None:
    """Require each business guardrail among the metrics of the flag experiment.

    The rule applies only to a flag with an ``experiment`` block; a plain boolean
    flag has no metrics to guard and puts no requirement on the profile.
    """
    block = flag.get("experiment")
    if not isinstance(block, dict):
        return
    listed = block.get("guardrail_metrics")
    listed = listed if isinstance(listed, list) else []
    for name in names:
        if name not in listed:
            out.append(("business guardrail", key, f"{name} is not a guardrail metric"))


def _clean_up(base: Any, head: Any, key: str) -> bool:
    """Return whether the flag was removed from a head file after its last step.

    A removed flag passes only when the base had it at step ``100`` or ``kill``;
    a flag that is absent from both files, or removed mid-ladder, is refused.
    """
    if not isinstance(head, dict) or not isinstance(base, dict):
        return False
    before = base.get(key)
    return isinstance(before, dict) and _step_of(before) in (FINAL_STEP, KILL)


def ladder_findings(
    base: Any,
    head: Any,
    key: str,
    guardrails: list[str],
    body: str,
    env: str = "prod",
) -> list[Finding]:
    """Return the findings of one flag moving from ``base`` to ``head``."""
    if not isinstance(head, dict) or not isinstance(head.get(key), dict):
        if _clean_up(base, head, key):
            return []
        return [("ladder", key, "flag is not in the head file")]
    flag = head[key]
    before = base.get(key) if isinstance(base, dict) else None
    old = _step_of(before) if isinstance(before, dict) else None
    new = _step_of(flag)
    out: list[Finding] = []
    _check_move(key, old, new, body, out)
    _check_exposure(key, flag, new, out)
    if new == "50-ab":
        _check_ab(key, flag, out)
    elif new == FINAL_STEP:
        _check_final(key, before, flag, out)
    elif new == KILL:
        _kill_flag(key, flag, env, out)
    _check_guardrails(key, flag, guardrails, out)
    return out


def _guardrail_names(doc: Any) -> tuple[list[str], list[Finding]]:
    node = doc.get("rollout", doc) if isinstance(doc, dict) else None
    if not isinstance(node, dict):
        return [], [("rules", "-", "the rules file is not a mapping")]
    entries = node.get("business_guardrails", [])
    if not isinstance(entries, list):
        return [], [("rules", "-", "business_guardrails is not a list")]
    names = [e["name"] for e in entries if isinstance(e, dict) and _text(e.get("name"))]
    if len(names) != len(entries):
        return [], [("rules", "-", "a business guardrail entry has no name")]
    return names, []


def _read_body(path: str | None) -> str:
    if not path:
        return ""
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def _report(findings: list[Finding], notes: list[str]) -> int:
    for rule, key, detail in findings:
        print(redact(f"VIOLATION: {rule}: {key}: {detail}"))
    for note in notes:
        print(f"NOTE: {note}")
    if findings:
        return 1
    print("OK")
    return 0


def _env_of(file: str) -> str:
    """Return the environment a ``deploy/flags/<env>.yaml`` name stands for."""
    stem = Path(file).stem
    return stem if stem in ENVIRONMENTS else "prod"


def _cmd_kill_shape(args: argparse.Namespace) -> int:
    try:
        doc, out = _load(Path(args.file))
    except (OSError, UnicodeDecodeError) as error:
        print(redact(f"ERROR: cannot read the flag file: {error}"), file=sys.stderr)
        return 2
    env = args.env or _env_of(args.file)
    return _report(out or kill_shape_findings(doc, env, args.flag), [])


def _cmd_ladder(args: argparse.Namespace) -> int:
    try:
        base, out = _load(Path(args.base))
        head, head_out = _load(Path(args.head))
        rules, rules_out = _load(Path(args.rules))
    except (OSError, UnicodeDecodeError) as error:
        print(redact(f"ERROR: cannot read the ladder files: {error}"), file=sys.stderr)
        return 2
    out = out + head_out + rules_out
    if out:
        return _report(out, [])
    names, out = _guardrail_names(rules)
    if out:
        return _report(out, [])
    body = _read_body(args.pr_body)
    notes = [] if names else [NO_GUARDRAILS]
    env = args.env or _env_of(args.head)
    findings = ladder_findings(base, head, args.flag, names, body, env)
    return _report(findings, notes)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the offline flag files.")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="check one flag file")
    check.add_argument("file", help="path of deploy/flags/<env>.yaml")
    check.add_argument("--env", required=True, choices=ENVIRONMENTS)
    check.add_argument("--peer", help="flag file of the other environment")
    check.set_defaults(func=_cmd_check)
    kill = commands.add_parser("kill-shape", help="check the kill shape")
    kill.add_argument("file", help="path of deploy/flags/<env>.yaml")
    kill.add_argument("--env", choices=ENVIRONMENTS)
    kill.add_argument("--flag", help="check only this flag")
    kill.set_defaults(func=_cmd_kill_shape)
    ladder = commands.add_parser("ladder", help="check one ladder step")
    ladder.add_argument("--base", required=True, help="flag file on the base")
    ladder.add_argument("--head", required=True, help="flag file on the head")
    ladder.add_argument("--flag", required=True, help="flag key")
    ladder.add_argument("--rules", required=True, help="profile or rollout YAML")
    ladder.add_argument("--pr-body", help="pull request body with the soak note")
    ladder.add_argument("--env", choices=ENVIRONMENTS)
    ladder.set_defaults(func=_cmd_ladder)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
