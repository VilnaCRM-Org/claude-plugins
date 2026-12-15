"""Mask secret-shaped values that carry no key name worth matching (NFR-4).

``redaction.redact_text`` masks a value behind a key such as ``password`` or
``token``. Real evidence also holds secrets that sit in prose, headers, URLs,
manifests and kubeconfigs under other names. ``mask`` removes those shapes:
cloud access keys, authorization header values, private-key blocks, passwords
in URL userinfo, source-host and JWT tokens, kubeconfig client credentials,
block-YAML values under a key that ends in ``token``, ``password``, ``secret`` or
``api_key`` at any depth (every scalar below such a key that has no inline value),
passwords in URL userinfo that hold ``/`` or ``@`` (a password with a space is not
told apart from prose), and the values of Secret ``data``/``stringData`` and
SealedSecret ``encryptedData``.

Every pattern starts from a literal anchor so a long run of ordinary text is
scanned once. ``mask`` is idempotent: its own output is left unchanged.
"""

from __future__ import annotations

import re

MARKER = "[REDACTED]"
_KEYS = r"(?:data|stringData|encryptedData)"
_PEM = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----"
    r"(?:[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----|[\s\S]*)"
)
_URL_PASSWORD = re.compile(
    r"(?P<head>://[^\s/:@]*:)(?P<value>(?!\d+[/?#])[^\s\"'<>`]{1,512})(?=@)"
)
_AUTH_HEADER = re.compile(
    r"(?P<head>\bauthorization[\"']?\s*[:=]\s*[\"']?"
    r"(?:bearer|basic|token|digest)\s+)(?P<value>[^\s\"',]+)",
    re.IGNORECASE,
)
_BEARER = re.compile(
    r"(?P<head>\bBearer\s+)(?P<value>[A-Za-z0-9._~+/=-]{6,})", re.IGNORECASE
)
_AWS_PAIR = re.compile(
    r"(?P<head>\b(?:AKIA|ASIA)[A-Z0-9]{16}\b[\s,/:;=\"'|-]{1,6})"
    r"(?P<value>[A-Za-z0-9/+=]{40})(?![A-Za-z0-9/+=])"
)
_FLOW_DATA = re.compile(rf"\b{_KEYS}[ \t]*:[ \t]*\{{[^{{}}\n]*\}}")
# A key starts only at the start of a token (the lookbehind) and the value starts at a
# character that is not a blank, so no blank run can be split between two quantifiers.
_FLOW_ENTRY = re.compile(
    r"(?<![^\s{,:])(?P<head>[^\s{,:]+[ \t]*:[ \t]*)"
    r"(?P<value>(?:[^ \t,}][^,}]*)?[^\s,}])"
)
_TOKEN_SHAPES = (
    re.compile(r"\b(?:AKIA|ASIA|AGPA|AIDA|AROA|ANPA|ANVA|AIPA)[A-Z0-9]{16}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]*"),
)
_KUBE_CREDENTIAL = re.compile(
    r"(?P<head>[\"']?client-(?:key|certificate)-data[\"']?\s*:\s*)"
    r"(?P<value>\"[^\"\n]*\"|'[^'\n]*'|[^\s,}]+)",
    re.IGNORECASE,
)
_JSON_DATA = re.compile(rf"\"{_KEYS}\"\s*:\s*\{{[^{{}}]*\}}")
_JSON_ENTRY = re.compile(r"(?P<head>\"(?:[^\"\\]|\\.)*\"\s*:\s*)\"(?:[^\"\\]|\\.)*\"")
_INLINE_DATA = re.compile(
    rf"(?P<head>\b{_KEYS}[ \t]*:[ \t]*[A-Za-z0-9_.-]+[ \t]*:[ \t]*)(?P<value>[^\s,}}]+)"
)
_YAML_HEADER = re.compile(
    rf"^(?P<pad>[ \t]*(?:-[ \t]+)?)(?P<key>{_KEYS})[ \t]*:[ \t]*(?:#.*)?$"
)
_YAML_ENTRY = re.compile(
    r"^(?P<head>[ \t]*[\"']?[^\s:=\"']+[\"']?[ \t]*[:=][ \t]*)(?P<value>\S.*)$"
)
_NAMED_KEY = re.compile(
    r"^(?P<head>[ \t]*(?:-[ \t]+)?[\"']?[^\s:\"']*"
    r"(?:api[_-]?key|secret|token|password)(?:[_-][^\s:\"']*)?[\"']?[ \t]*:[ \t]+)"
    r"(?P<value>\S.*)$",
    re.IGNORECASE,
)
_NAMED_HEADER = re.compile(
    r"^[ \t]*(?:-[ \t]+)?[\"']?[^\s:\"']*"
    r"(?:api[_-]?key|secret|token|password)[\"']?[ \t]*:[ \t]*(?:#.*)?$",
    re.IGNORECASE,
)
_LIST_ITEM = re.compile(r"^(?P<head>[ \t]*-[ \t]+)(?P<value>\S.*)$")
_ENV_VALUE = re.compile(
    r"(?P<head>^[ \t]*(?:-[ \t]+)?name[ \t]*:[ \t]*[\"']?[^\s:\"']*"
    r"(?:api[_-]?key|secret|token|password)(?:[_-][^\s:\"']*)?[\"']?[ \t]*\r?\n"
    r"(?:[ \t]*(?:#.*?)?\r?\n)*[ \t]*value[ \t]*:[ \t]*)"
    r"(?P<value>[^\s#][^\r\n]*)(?=\r?$)",
    re.IGNORECASE | re.MULTILINE,
)
_AWS_SECRET = re.compile(
    r"(?P<head>(?<![A-Za-z0-9])secret(?:[ _-]?access)?(?:[ _-]?key)?\b"
    r"[\"']?[ \t]*(?:[:=][ \t]*)?[\"']?)"
    r"(?P<value>[A-Za-z0-9/+=]{40})(?![A-Za-z0-9/+=])",
    re.IGNORECASE,
)
_BLOCK_SCALAR = re.compile(r"^[|>][+-]?[0-9]?\s*(?:#.*)?$")


def _keep_head(match: re.Match[str]) -> str:
    return match["head"] + MARKER


def _mask_bearer(match: re.Match[str]) -> str:
    """Skip plain words: a bearer token holds a digit or a token punctuation mark."""
    if re.search(r"[0-9._~+/=-]", match["value"]) is None:
        return match[0]
    return _keep_head(match)


def _mask_kube(match: re.Match[str]) -> str:
    value = match["value"]
    quote = value[0] if value[0] in "\"'" else ""
    return f"{match['head']}{quote}{MARKER}{quote}"


def _mask_flow_data(match: re.Match[str]) -> str:
    opening, _, body = match[0].partition("{")
    return opening + "{" + _FLOW_ENTRY.sub(_keep_head, body)


def _mask_json_data(match: re.Match[str]) -> str:
    return _JSON_ENTRY.sub(lambda entry: f'{entry["head"]}"{MARKER}"', match[0])


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" \t"))


def _data_line(
    line: str, block: int | None, scalar: int | None
) -> tuple[str, int | None, int | None]:
    """Mask one line; return it with the open data block and block-scalar indents."""
    indent = _indent(line)
    entry = _YAML_ENTRY.match(line)
    if not line.strip():
        return line, block, scalar
    if scalar is not None and indent > scalar:
        return line[:indent] + MARKER, block, scalar
    if block is not None and indent > block and entry:
        opens = indent if _BLOCK_SCALAR.match(entry["value"]) else None
        return entry["head"] + MARKER, block, opens
    header = _YAML_HEADER.match(line)
    if header:
        return line, header.start("key"), None
    return line, _comment_keeps(block, indent, line), None


def _comment_keeps(block: int | None, indent: int, line: str) -> int | None:
    """Keep the data block open across comment lines nested inside it."""
    nested = block is not None and indent > block
    return block if nested and line.lstrip().startswith("#") else None


def _mask_yaml_data(text: str) -> str:
    """Mask the values under a ``data``, ``stringData`` or ``encryptedData`` key."""
    out: list[str] = []
    block: int | None = None
    scalar: int | None = None
    for raw in text.splitlines(keepends=True):
        body = raw.rstrip("\r\n")
        done, block, scalar = _data_line(body, block, scalar)
        out.append(done + raw[len(body) :])
    return "".join(out)


def _nested_line(line: str, indent: int) -> tuple[str, int | None]:
    """Mask a scalar nested under a secret-named key; return the block-scalar indent."""
    entry = _YAML_ENTRY.match(line) or _LIST_ITEM.match(line)
    if entry is None or line.lstrip().startswith("#"):
        return line, None
    opens = indent if _BLOCK_SCALAR.match(entry["value"]) else None
    return entry["head"] + MARKER, opens


def _named_line(
    line: str, scalar: int | None, nest: int | None
) -> tuple[str, int | None, int | None]:
    """Mask one line under a secret-named key; track the open block scalar and parent.

    ``nest`` is the indent of a secret-named key that has no inline value: every
    scalar below it is masked, whatever its own name.
    """
    indent = _indent(line)
    if not line.strip():
        return line, scalar, nest
    if scalar is not None and indent > scalar:
        return line[:indent] + MARKER, scalar, nest
    if nest is not None and indent > nest:
        done, opens = _nested_line(line, indent)
        return done, opens, nest
    entry = _NAMED_KEY.match(line)
    if entry is not None:
        opens = indent if _BLOCK_SCALAR.match(entry["value"]) else None
        return entry["head"] + MARKER, opens, None
    return line, None, indent if _NAMED_HEADER.match(line) else None


def mask_flow_data(text: str) -> str:
    """Mask the entries of a flow-style ``data``, ``stringData`` or ``encryptedData``.

    ``redaction.redact`` runs this before ``redact_text``, whose named-key scan
    would otherwise consume the closing brace and leave the other entries open.
    """
    return _FLOW_DATA.sub(_mask_flow_data, text)


def mask_named_values(text: str) -> str:
    """Mask the value of a block-YAML key that names a secret, at any depth.

    A Kubernetes ``name:`` / ``value:`` env pair is masked when the name is secret.
    """
    text = _ENV_VALUE.sub(_keep_head, text)
    out: list[str] = []
    scalar: int | None = None
    nest: int | None = None
    for raw in text.splitlines(keepends=True):
        body = raw.rstrip("\r\n")
        done, scalar, nest = _named_line(body, scalar, nest)
        out.append(done + raw[len(body) :])
    return "".join(out)


def mask(text: str) -> str:
    """Return the text with every secret shape replaced by ``[REDACTED]``."""
    text = _PEM.sub("[REDACTED PRIVATE KEY]", text)
    text = _URL_PASSWORD.sub(_keep_head, text)
    text = _AUTH_HEADER.sub(_keep_head, text)
    text = _BEARER.sub(_mask_bearer, text)
    text = _AWS_PAIR.sub(_keep_head, text)
    for shape in _TOKEN_SHAPES:
        text = shape.sub(MARKER, text)
    text = _KUBE_CREDENTIAL.sub(_mask_kube, text)
    text = _JSON_DATA.sub(_mask_json_data, text)
    text = mask_flow_data(text)
    text = _INLINE_DATA.sub(_keep_head, text)
    text = _AWS_SECRET.sub(_keep_head, text)
    return mask_named_values(_mask_yaml_data(text))
