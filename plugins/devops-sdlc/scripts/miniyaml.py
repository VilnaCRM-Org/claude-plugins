"""Read the YAML subset of the profile, the contract and rendered manifests.

The reader is stdlib only (ADR-3). It accepts block mappings and sequences,
sequences of mappings, plain, single-quoted and double-quoted scalars,
single-line flow mappings and sequences such as ``{a: 1, b: [x, y]}``, literal
``|`` and folded ``>`` block scalars with ``-`` and ``+`` chomping and an
indentation digit, comments and multi-document streams separated by ``---``.
Anything else raises ``YamlError`` with the line number, and no partial result
is returned. A block scalar that ends the text without a final line break is
read as if it had one, and a whitespace-only line inside one is an empty line.

Scalars: ``true``, ``false``, ``null``, ``~`` (null), signed integers and finite
decimals such as ``0.001``, ``.5``, ``-.5``, ``1.`` and ``+3`` are typed; every
other scalar is a string, including ``True``, ``1e3`` and ``.inf``. A tab after the
colon separates a key from its value. Anchors, tags, aliases, the merge key
``<<``, directives, complex keys, a block sequence that starts on the line of
its mapping key (``a: - x``) and a flow collection that spans lines raise
``YamlError``.

``dumps`` writes the same subset deterministically: block mappings and
sequences in insertion order with two-space indentation, one final newline,
empty containers as ``{}`` and ``[]``, and strings in plain style only when
they read back as the same string, otherwise double-quoted. ``loads(dumps(x))``
equals ``x`` for every supported value; anything else (a set, bytes, a
non-finite float, a non-string key) raises ``TypeError`` naming the path.
"""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any, NamedTuple

__all__ = ["YamlError", "dumps", "loads", "loads_all"]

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
_UNSUPPORTED_START = {"|": "literal block scalar", ">": "folded block scalar"}
_NOT_A_KEY = "[{|>"
_HEADER = re.compile(r"([|>])(?:([1-9])([-+]?)|([-+])([1-9]?))?")
_FLOW_END = ",[]{}"
_FLOW_AFTER_COLON = ("", " ", "\t", ",", "]", "}")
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
    block: str | None = None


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
        if text[pos] in "'\"" and (pos == 0 or text[pos - 1] in " \t[{,"):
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
    if text[0] in _NOT_A_KEY:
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


def _block_header(line: _Line) -> tuple[int, re.Match[str]] | None:
    """Return the parent indent and header of a ``|`` or ``>`` scalar, if any."""
    column, rest, parent = line.indent, line.text, line.indent - 1
    while _is_item(rest):
        parent = column
        following = rest[1:].lstrip(" ")
        column += len(rest) - len(following)
        rest = following
    if not rest:
        return None
    split = _split_key(rest)
    value, owner = (rest, parent) if split is None else (split[1], column)
    found = _HEADER.fullmatch(value)
    return None if found is None else (owner, found)


def _is_boundary(raw: str) -> bool:
    body = raw.rstrip()
    return body in ("---", "...") or body.startswith(("--- ", "---\t", "... ", "...\t"))


def _block_lines(
    raws: list[str], pos: int, owner: int, width: int | None
) -> tuple[list[str], int]:
    """Collect the content lines of a block scalar; blank lines are ``""``."""
    lines: list[str] = []
    while pos < len(raws):
        raw = raws[pos].rstrip("\r")
        if not raw.strip():
            lines.append("")
        else:
            indent = len(raw) - len(raw.lstrip(" "))
            if width is None and indent > owner:
                width = indent
            if width is None or indent < width or (indent == 0 and _is_boundary(raw)):
                break
            lines.append(raw[width:])
        pos += 1
    return lines, pos


def _fold(lines: list[str]) -> str:
    """Fold the lines of a ``>`` scalar; more-indented lines keep their breaks."""
    out: list[str] = []
    previous = None
    blanks = 0
    for line in lines:
        if not line:
            blanks += 1
            continue
        if previous is None:
            out.append("\n" * blanks)
        elif previous[0] in " \t" or line[0] in " \t":
            out.append("\n" * (blanks + 1))
        else:
            out.append(" " if blanks == 0 else "\n" * blanks)
        out.append(line)
        previous, blanks = line, 0
    return "".join(out)


def _chomp(body: str, indicator: str, trailing: int) -> str:
    if indicator == "-":
        return body
    if indicator == "+":
        return body + "\n" * (trailing + 1) if body else "\n" * trailing
    return body + "\n" if body else ""


def _read_block(
    line: _Line, header: tuple[int, re.Match[str]], raws: list[str], pos: int
) -> tuple[_Line, int]:
    owner, found = header
    kind, digit_first, chomp_first, chomp_second, digit_second = found.groups()
    digit = digit_first or digit_second
    lines, pos = _block_lines(raws, pos, owner, owner + int(digit) if digit else None)
    trailing = 0
    while lines and not lines[-1]:
        lines.pop()
        trailing += 1
    body = "\n".join(lines) if kind == "|" else _fold(lines)
    value = _chomp(body, chomp_first or chomp_second or "", trailing)
    return line._replace(block=value), pos


def _documents(text: str) -> list[list[_Line]]:
    documents: list[list[_Line]] = [[]]
    raws = text.removeprefix("\ufeff").split("\n")
    if raws[-1] == "":
        raws.pop()
    pos = 0
    while pos < len(raws):
        no, body = pos + 1, raws[pos].rstrip()
        pos += 1
        _refuse_stream_syntax(no, body)
        if _is_marker(no, body):
            documents.append([])
            continue
        line = _make_line(no, body)
        if line is None:
            continue
        header = _block_header(line)
        if header is not None:
            line, pos = _read_block(line, header, raws, pos)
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


class _FlowReader:
    """Read one single-line flow collection such as ``{a: 1, b: [x, y]}``."""

    def __init__(self, text: str, no: int) -> None:
        self.text = text
        self.no = no
        self.pos = 0

    def fail(self, message: str) -> YamlError:
        return YamlError(message, self.no)

    def skip(self) -> None:
        while self.text[self.pos : self.pos + 1] in (" ", "\t"):
            self.pos += 1

    def peek(self) -> str:
        self.skip()
        return self.text[self.pos : self.pos + 1]

    def ends_plain(self) -> bool:
        char = self.text[self.pos]
        after = self.text[self.pos + 1 : self.pos + 2]
        return char in _FLOW_END or (char == ":" and after in _FLOW_AFTER_COLON)

    def token(self) -> str:
        if self.peek() in ("'", '"'):
            end = _quote_end(self.text, self.pos)
            raw, self.pos = self.text[self.pos : end], end
            return raw
        start = self.pos
        while self.pos < len(self.text) and not self.ends_plain():
            self.pos += 1
        raw = self.text[start : self.pos].rstrip()
        if not raw:
            raise self.fail("empty entry in a flow collection")
        return raw

    def value(self, depth: int) -> Any:
        char = self.peek()
        if not char:
            raise self.fail("unterminated flow collection")
        if depth >= MAX_DEPTH:
            raise self.fail(f"nesting deeper than {MAX_DEPTH} levels")
        if char == "[":
            return self.sequence(depth)
        if char == "{":
            return self.mapping(depth)
        raw = self.token()
        if (raw + " ").startswith(("- ", "-\t")):
            raise self.fail("block sequence entry not allowed in a flow collection")
        return _scalar(raw, self.no)

    def separator(self, close: str) -> None:
        char = self.peek()
        if char == ",":
            self.pos += 1
        elif not char:
            raise self.fail("unterminated flow collection")
        elif char != close:
            raise self.fail(f"expected ',' or '{close}' in a flow collection")

    def sequence(self, depth: int) -> list[Any]:
        self.pos += 1
        items: list[Any] = []
        while self.peek() != "]":
            items.append(self.value(depth + 1))
            self.separator("]")
        self.pos += 1
        return items

    def mapping(self, depth: int) -> dict[str, Any]:
        self.pos += 1
        result: dict[str, Any] = {}
        while self.peek() != "}":
            if self.peek() in ("[", "{"):
                raise self.fail("unsupported flow collection as a mapping key")
            key = _key(self.token(), self.no)
            if key in result:
                raise self.fail(f"duplicate mapping key {key!r}")
            result[key] = None
            if self.peek() == ":":
                self.pos += 1
                if self.peek() not in (",", "}"):
                    result[key] = self.value(depth + 1)
            self.separator("}")
        self.pos += 1
        return result


def _flow(text: str, no: int) -> Any:
    reader = _FlowReader(text, no)
    value = reader.value(0)
    if reader.peek():
        raise YamlError("unexpected text after the flow collection", no)
    return value


def _scalar(text: str, no: int) -> Any:
    _refuse_node_properties(text, no)
    if text[0] in "[{":
        return _flow(text, no)
    if text[0] in _UNSUPPORTED_START:
        raise YamlError(f"unsupported {_UNSUPPORTED_START[text[0]]}", no)
    if text[0] == "'":
        return _single(text, no)
    if text[0] == '"':
        return _double(text, no)
    if text == "<<":
        raise YamlError("unsupported merge key '<<'", no)
    if _split_key(text) is not None:
        raise YamlError("mapping value not allowed here", no)
    return _plain(text)


def _key(raw: str, no: int) -> str:
    if not raw:
        raise YamlError("empty mapping key", no)
    _refuse_node_properties(raw, no)
    if raw == "<<":
        raise YamlError("unsupported merge key '<<'", no)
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
        if line.block is not None:
            return line.block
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
            if line.block is not None:
                return line.block
            if _is_item(rest):
                raise YamlError(
                    "block sequence on the line of its mapping key is not allowed",
                    line.no,
                )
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
        self.lines[self.pos] = line._replace(indent=offset, text=rest)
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


_PLAIN_STRING = re.compile(r"[A-Za-z0-9_/.][A-Za-z0-9_/. @%=+-]*")
_RESERVED = frozenset(
    {"true", "false", "null", "yes", "no", "on", "off", "y", "n", "~"}
)
_DUMP_ESCAPES = {
    "\\": "\\\\",
    '"': '\\"',
    "\n": "\\n",
    "\t": "\\t",
    "\r": "\\r",
    "\0": "\\0",
}
_INDENT = "  "
_INFINITE = (float("inf"), float("-inf"))


def _escape_char(char: str) -> str:
    code = ord(char)
    if char in _DUMP_ESCAPES:
        return _DUMP_ESCAPES[char]
    if (
        code < 0x20
        or 0x7F <= code <= 0x9F
        or 0xD800 <= code <= 0xDFFF
        or code in (0x2028, 0x2029, 0xFEFF)
    ):
        return f"\\u{code:04x}"
    return char


def _is_plain_safe(text: str) -> bool:
    return (
        _PLAIN_STRING.fullmatch(text) is not None
        and not text.endswith(" ")
        and not text.startswith("...")
        and text.lower() not in _RESERVED
        and _INT.fullmatch(text) is None
        and _DECIMAL.fullmatch(text) is None
    )


def _dump_string(text: str) -> str:
    if _is_plain_safe(text):
        return text
    return '"' + "".join(_escape_char(char) for char in text) + '"'


def _dump_float(value: float, path: str) -> str:
    if value != value or value in _INFINITE:
        raise TypeError(f"{path}: non-finite float {value!r} is not supported")
    text = format(Decimal(repr(value)), "f")
    return text if "." in text else text + ".0"


def _dump_scalar(value: Any, path: str) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(int(value))
    if isinstance(value, float):
        return _dump_float(value, path)
    if isinstance(value, str):
        return _dump_string(value)
    raise TypeError(f"{path}: unsupported type {type(value).__name__}")


def _dump_mapping(value: dict[Any, Any], depth: int, path: str) -> list[str]:
    if depth >= MAX_DEPTH:
        raise ValueError(f"{path}: nesting deeper than {MAX_DEPTH} levels")
    out: list[str] = []
    for key, child in value.items():
        where = f"{path}.{key}"
        if not isinstance(key, str):
            raise TypeError(f"{where}: mapping key {key!r} is not a string")
        head = f"{_INDENT * depth}{_dump_string(key)}:"
        out.extend(_dump_entry(head, child, depth + 1, where, False))
    return out


def _dump_sequence(value: list[Any], depth: int, path: str) -> list[str]:
    if depth >= MAX_DEPTH:
        raise ValueError(f"{path}: nesting deeper than {MAX_DEPTH} levels")
    out: list[str] = []
    for index, child in enumerate(value):
        head = f"{_INDENT * depth}-"
        out.extend(_dump_entry(head, child, depth + 1, f"{path}[{index}]", True))
    return out


def _dump_entry(
    head: str, value: Any, depth: int, path: str, compact: bool
) -> list[str]:
    """Dump ``value`` after ``head``; a sequence item starts on the dash line."""
    if isinstance(value, dict) and value:
        nested = _dump_mapping(value, depth, path)
    elif isinstance(value, (list, tuple)) and value:
        nested = _dump_sequence(list(value), depth, path)
    else:
        return [f"{head} {_dump_leaf(value, path)}"]
    if compact:
        return [f"{head} {nested[0].lstrip(' ')}", *nested[1:]]
    return [head, *nested]


def _dump_leaf(value: Any, path: str) -> str:
    """Dump a scalar or an empty container for the inline position."""
    if isinstance(value, dict):
        return "{}"
    if isinstance(value, (list, tuple)):
        return "[]"
    return _dump_scalar(value, path)


def dumps(value: Any) -> str:
    """Write ``value`` as the YAML subset, deterministically, ending in a newline."""
    if isinstance(value, dict) and value:
        lines = _dump_mapping(value, 0, "$")
    elif isinstance(value, (list, tuple)) and value:
        lines = _dump_sequence(list(value), 0, "$")
    else:
        lines = [_dump_leaf(value, "$")]
    return "\n".join(lines) + "\n"
