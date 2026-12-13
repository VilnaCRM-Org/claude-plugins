"""Read the block-style YAML subset of the profile and the contract.

The reader is stdlib only (ADR-3). It accepts block mappings and sequences,
sequences of mappings, plain, single-quoted and double-quoted scalars,
comments and multi-document streams separated by ``---``. Anything else
raises ``YamlError`` with the line number, and no partial result is returned.

Scalars: ``true``, ``false``, ``null``, ``~`` (null), signed integers and finite
decimals such as ``0.001``, ``.5``, ``-.5``, ``1.`` and ``+3`` are typed; every
other scalar is a string, including ``True``, ``1e3`` and ``.inf``. A tab after the
colon separates a key from its value. Anchors, tags, aliases and complex keys
raise ``YamlError``.
"""

from __future__ import annotations

import re
from typing import Any, NamedTuple

__all__ = ["YamlError", "loads", "loads_all"]

_INT = re.compile(r"[+-]?(?:0|[1-9][0-9]*)")
_DECIMAL = re.compile(r"[+-]?(?:(?:0|[1-9][0-9]*)\.[0-9]*|\.[0-9]+)")
_SINGLE = re.compile(r"'((?:[^']|'')*)'")
_DOUBLE = re.compile(r'"((?:[^"\\]|\\.)*)"')
_ESCAPE = re.compile(r"\\(x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4}|.)")
_ESCAPES = {
    "n": "\n",
    "t": "\t",
    "r": "\r",
    "0": "\0",
    '"': '"',
    "\\": "\\",
    "/": "/",
    " ": " ",
}
MAX_DEPTH = 64
_UNSUPPORTED_START = {
    "[": "flow sequence",
    "{": "flow mapping",
    "|": "literal block scalar",
    ">": "folded block scalar",
}
_REFUSED_START = {"&": "anchor", "*": "alias", "!": "tag"}


class YamlError(ValueError):
    """A construct the reader refuses; ``line`` is the 1-based line number."""

    def __init__(self, message: str, line: int) -> None:
        super().__init__(f"line {line}: {message}")
        self.reason = message
        self.line = line


class _Line(NamedTuple):
    no: int
    indent: int
    text: str


def _quote_end(text: str, start: int) -> int:
    """Return the index after the quote opened at ``start`` (or the length)."""
    quote = text[start]
    pos = start + 1
    while pos < len(text):
        char = text[pos]
        if quote == '"' and char == "\\":
            pos += 2
        elif char != quote:
            pos += 1
        elif quote == "'" and text[pos + 1 : pos + 2] == "'":
            pos += 2
        else:
            return pos + 1
    return len(text)


def _quote_mask(text: str) -> list[bool]:
    """Mark the characters that sit inside a quoted region."""
    mask = [False] * len(text)
    pos = 0
    while pos < len(text):
        if text[pos] in "'\"" and (pos == 0 or text[pos - 1] in " \t"):
            end = _quote_end(text, pos)
            mask[pos:end] = [True] * (end - pos)
            pos = end
        else:
            pos += 1
    return mask


def _strip_comment(text: str) -> str:
    mask = _quote_mask(text)
    for pos, char in enumerate(text):
        if char == "#" and not mask[pos] and (pos == 0 or text[pos - 1] in " \t"):
            return text[:pos]
    return text


def _split_key(text: str) -> tuple[str, str] | None:
    """Split ``key: value`` at the first unquoted colon followed by a space."""
    if text[0] in _UNSUPPORTED_START:
        return None
    mask = _quote_mask(text)
    for pos, char in enumerate(text):
        if char == ":" and not mask[pos] and text[pos + 1 : pos + 2] in ("", " ", "\t"):
            return text[:pos].rstrip(), text[pos + 1 :].strip()
    return None


def _is_item(text: str) -> bool:
    return text == "-" or text.startswith("- ")


def _is_marker(no: int, body: str) -> bool:
    if not body.startswith("---"):
        return False
    rest = body[3:].strip()
    if body[3:4] not in ("", " ", "\t"):
        return False
    if rest and not rest.startswith("#"):
        raise YamlError("content after the document start marker", no)
    return True


def _make_line(no: int, body: str) -> _Line | None:
    content = body.lstrip(" \t")
    lead = body[: len(body) - len(content)]
    if "\t" in lead:
        raise YamlError("tab character in indentation", no)
    content = _strip_comment(content).rstrip()
    if not content:
        return None
    return _Line(no, len(lead), content)


def _refuse_stream_syntax(no: int, body: str) -> None:
    if body == "..." or body.startswith(("... ", "...\t")):
        raise YamlError("document end marker '...' is not supported", no)
    if body.startswith(("%YAML", "%TAG")):
        raise YamlError("directive is not supported", no)


def _documents(text: str) -> list[list[_Line]]:
    documents: list[list[_Line]] = [[]]
    for no, raw in enumerate(text.removeprefix("\ufeff").split("\n"), start=1):
        body = raw.rstrip()
        _refuse_stream_syntax(no, body)
        if _is_marker(no, body):
            documents.append([])
            continue
        line = _make_line(no, body)
        if line is not None:
            documents[-1].append(line)
    return [document for document in documents if document]


def _single(text: str, no: int) -> str:
    match = _SINGLE.fullmatch(text)
    if match is None:
        raise YamlError("malformed single-quoted scalar", no)
    return match.group(1).replace("''", "'")


def _double(text: str, no: int) -> str:
    match = _DOUBLE.fullmatch(text)
    if match is None:
        raise YamlError("malformed double-quoted scalar", no)

    def decode(found: re.Match[str]) -> str:
        escape = found.group(1)
        if escape[0] in "xu" and len(escape) > 1:
            return chr(int(escape[1:], 16))
        if escape not in _ESCAPES:
            raise YamlError(f"unknown escape sequence \\{escape}", no)
        return _ESCAPES[escape]

    return _ESCAPE.sub(decode, match.group(1))


def _plain(text: str) -> Any:
    if text in ("true", "false"):
        return text == "true"
    if text in ("null", "~"):
        return None
    if _INT.fullmatch(text):
        return int(text)
    if _DECIMAL.fullmatch(text):
        return float(text)
    return text


def _refuse_node_properties(text: str, no: int) -> None:
    """Name an anchor, alias, tag or complex key instead of reading it as text."""
    if text[0] in _REFUSED_START:
        raise YamlError(f"unsupported {_REFUSED_START[text[0]]}", no)
    if text == "?" or text.startswith(("? ", "?\t")):
        raise YamlError("unsupported complex mapping key", no)


def _scalar(text: str, no: int) -> Any:
    _refuse_node_properties(text, no)
    if text[0] in _UNSUPPORTED_START:
        raise YamlError(f"unsupported {_UNSUPPORTED_START[text[0]]}", no)
    if text[0] == "'":
        return _single(text, no)
    if text[0] == '"':
        return _double(text, no)
    if _split_key(text) is not None:
        raise YamlError("mapping value not allowed here", no)
    return _plain(text)


def _key(raw: str, no: int) -> str:
    if not raw:
        raise YamlError("empty mapping key", no)
    _refuse_node_properties(raw, no)
    if raw[0] == "'":
        return _single(raw, no)
    if raw[0] == '"':
        return _double(raw, no)
    return raw


class _Parser:
    def __init__(self, lines: list[_Line]) -> None:
        self.lines = lines
        self.pos = 0
        self.depth = 0

    def peek(self) -> _Line | None:
        return self.lines[self.pos] if self.pos < len(self.lines) else None

    def parse_document(self) -> Any:
        value = self.parse_block(self.lines[0].indent)
        stray = self.peek()
        if stray is not None:
            raise YamlError("inconsistent indentation or mixed block types", stray.no)
        return value

    def parse_block(self, indent: int) -> Any:
        line = self.lines[self.pos]
        if self.depth >= MAX_DEPTH:
            raise YamlError(f"nesting deeper than {MAX_DEPTH} levels", line.no)
        self.depth += 1
        try:
            return self._parse_block(indent, line)
        finally:
            self.depth -= 1

    def _parse_block(self, indent: int, line: _Line) -> Any:
        if _is_item(line.text):
            return self.parse_sequence(indent)
        if _split_key(line.text) is not None:
            return self.parse_mapping(indent)
        self.pos += 1
        value = _scalar(line.text, line.no)
        self.reject_continuation(line.indent)
        return value

    def reject_continuation(self, owner_indent: int) -> None:
        """Name a line that continues the scalar just read (unsupported)."""
        following = self.peek()
        if (
            following is not None
            and following.indent > owner_indent
            and not _is_item(following.text)
            and _split_key(following.text) is None
        ):
            raise YamlError(
                "multi-line plain scalar continuation is not supported", following.no
            )

    def parse_mapping(self, indent: int) -> dict[str, Any]:
        result: dict[str, Any] = {}
        line = self.peek()
        while line is not None and line.indent >= indent:
            split = None if line.indent > indent else _split_key(line.text)
            if split is None or _is_item(line.text):
                _refuse_node_properties(line.text, line.no)
                raise YamlError("inconsistent indentation in a mapping", line.no)
            key = _key(split[0], line.no)
            if key in result:
                raise YamlError(f"duplicate mapping key {key!r}", line.no)
            self.pos += 1
            result[key] = self.parse_value(split[1], line, indent)
            line = self.peek()
        return result

    def parse_value(self, rest: str, line: _Line, indent: int) -> Any:
        if rest:
            value = _scalar(rest, line.no)
            self.reject_continuation(indent)
            return value
        following = self.peek()
        if following is None or following.indent < indent:
            return None
        if following.indent == indent:
            return self.parse_sequence(indent) if _is_item(following.text) else None
        return self.parse_block(following.indent)

    def parse_sequence(self, indent: int) -> list[Any]:
        items: list[Any] = []
        line = self.peek()
        while line is not None and line.indent >= indent and _is_item(line.text):
            if line.indent > indent:
                raise YamlError("inconsistent indentation in a sequence", line.no)
            items.append(self.parse_item(line, indent))
            line = self.peek()
        return items

    def parse_item(self, line: _Line, indent: int) -> Any:
        rest = line.text[1:].lstrip(" ")
        if not rest:
            self.pos += 1
            following = self.peek()
            if following is None or following.indent <= indent:
                return None
            return self.parse_block(following.indent)
        offset = indent + len(line.text) - len(rest)
        self.lines[self.pos] = _Line(line.no, offset, rest)
        return self.parse_block(offset)


def loads_all(text: str) -> list[Any]:
    """Parse every non-empty document of a ``---`` separated stream."""
    return [_Parser(document).parse_document() for document in _documents(text)]


def loads(text: str) -> Any:
    """Parse one document; an empty text gives ``None``."""
    documents = _documents(text)
    if len(documents) > 1:
        raise YamlError("several documents: use loads_all", documents[1][0].no)
    return _Parser(documents[0]).parse_document() if documents else None
