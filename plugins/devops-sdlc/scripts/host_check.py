#!/usr/bin/env python3
"""Offline host-layer contract checks: the k3s flag file and the nftables rules.

``host_check.py flags FILE`` reads a k3s flag file (``config.yaml`` style
``key: value`` lines, ``--key=value`` lines or a mix) and reports one named
finding for each contract item that is missing (FR-62, NFR-28): secrets
encryption on, the bundled load balancer (``servicelb``) and the bundled ingress
(``traefik``) disabled, the network policy controller not disabled, ``etcd-s3``
on and an etcd snapshot schedule set. Values are never printed, so a flag file
that carries a bucket key cannot leak it.

``host_check.py nft FILE`` reads an nftables rule set and checks every chain that
hooks ``input``: the policy is ``drop``, and the only accepts are loopback,
established traffic and sources from a peer set: a named set, or a literal that
overlaps an element of a declared set and is no wider than IPv4 /16 or IPv6 /48.
A rule that accepts the SSH port or the WireGuard port from any address is named
with its line (FR-62, NFR-25).

The script opens only the path argument for reading, writes nothing, starts no
process and makes no network call, so it never connects to a node.

Exit codes: 0 pass, 1 at least one finding, 2 usage error or unreadable file.
"""

from __future__ import annotations

import argparse
import ipaddress
import re
import sys
from collections.abc import Callable
from pathlib import Path

__all__ = ["check_flags", "check_nft", "main", "parse_flags"]

Finding = tuple[str, str]

TRUTHY = ("true", "1", "yes", "on")
WIREGUARD_PORT = 51820
SSH_PORT = 22
GUARDED_PORTS = {SSH_PORT: "SSH", WIREGUARD_PORT: "WireGuard"}
SERVICE_PORTS = {"ssh": "22"}
ANY_SOURCES = ("0.0.0.0/0", "::/0")

_FLAG_LINE = re.compile(r"^(?:--)?([A-Za-z][A-Za-z0-9-]*)(?:\s*[:=]\s*|\s+|$)(.*)$")
_TABLE = re.compile(r"^table\s+(\w+\s+\S+)\s*\{")
_CHAIN = re.compile(r"^chain\s+([^\s{]+)\s*\{(.*)$")
_DECLARATION = re.compile(r"^(?:type\s.*\bhook\b.*|policy\s+\w+)$")
_HOOK_INPUT = re.compile(r"\bhook\s+input\b")
_CT_VMAP = re.compile(r"\bct\s+state\s+vmap\s*\{([^}]*)\}")
_POLICY = re.compile(r"\bpolicy\s+(\w+)")
_DPORT = re.compile(r"\bdport\s+(\{[^}]*\}|[\w-]+)")
_SADDR = re.compile(r"\bsaddr\s+(!=\s*)?(\{[^}]*\}|\S+)")
_LOOPBACK = re.compile(r"\biif(?:name)?\s+\"?lo\"?(?:\s|$)")
_CT_STATE = re.compile(r"\bct\s+state\s+(\{[^}]*\}|[\w,]+)")
_JUMP = re.compile(r"\b(?:jump|goto)\s+([^\s;]+)")
SWITCHES = ("secrets-encryption", "disable-network-policy", "etcd-s3")
CT_EXEMPT = {"established", "related"}


def _scalar(text: str) -> str:
    return text.strip().strip("'\"").strip()


def _values(text: str) -> list[str]:
    inner = text.strip()
    if inner.startswith("[") and inner.endswith("]"):
        inner = inner[1:-1]
    return [item for item in (_scalar(part) for part in inner.split(",")) if item]


def _strip_comment(raw: str) -> str:
    """Cut a trailing comment at the first '#' that is outside quotes."""
    quote = ""
    for index, char in enumerate(raw):
        if quote:
            quote = "" if char == quote else quote
        elif char in "'\"":
            quote = char
        elif char == "#":
            return raw[:index]
    return raw


def parse_flags(text: str) -> dict[str, list[str]]:
    """Map each flag name to the list of values it was given, in file order."""
    flags: dict[str, list[str]] = {}
    key: str | None = None
    for raw in text.splitlines():
        line = _strip_comment(raw).strip()
        if not line or line == "---":
            continue
        if line.startswith("- "):
            if key is not None:
                flags[key].extend(_values(line[2:]))
            continue
        match = _FLAG_LINE.match(line)
        if match is None:
            continue
        key = match[1].lower()
        given = _values(match[2])
        bare_switch = line.startswith("--") and not given and key in SWITCHES
        flags.setdefault(key, []).extend(["true"] if bare_switch else given)
    return flags


def _enabled(flags: dict[str, list[str]], key: str) -> bool:
    values = flags.get(key)
    return bool(values) and values[-1].lower() in TRUTHY


_CRON_MACROS = ("@hourly", "@daily", "@weekly", "@monthly", "@yearly", "@annually")
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_DAYS = "sun mon tue wed thu fri sat".split()
_CRON_BOUNDS = (
    (0, 59, ()),
    (0, 23, ()),
    (1, 31, ()),
    (1, 12, _MONTHS),
    (0, 7, _DAYS),
)


_ASCII_NUMBER = re.compile(r"[0-9]+")


def _cron_number(text: str, bounds: tuple) -> int | None:
    """The value of an ASCII number inside the bounds or a name, else None."""
    low, high, names = bounds
    if _ASCII_NUMBER.fullmatch(text):
        return int(text) if low <= int(text) <= high else None
    if text in names:
        return names.index(text) + (1 if low == 1 else 0)
    return None


def _cron_term(term: str, bounds: tuple) -> bool:
    """True for ``*``, ``?``, a value or a range, with an optional ``/step``."""
    base, slash, step = term.partition("/")
    if slash and not (_ASCII_NUMBER.fullmatch(step) and int(step) > 0):
        return False
    if base in ("*", "?"):
        return True
    first, dash, last = base.partition("-")
    values = [
        _cron_number(item, bounds) for item in ([first, last] if dash else [first])
    ]
    if None in values:
        return False
    return values == sorted(values)


def _cron_field_ok(field: str, bounds: tuple) -> bool:
    return all(_cron_term(item, bounds) for item in field.lower().split(","))


def _schedule_ok(value: str) -> bool:
    """True for a valid five-field cron expression or an ``@`` macro."""
    text = value.strip()
    if text.lower() in _CRON_MACROS:
        return True
    fields = text.split()
    return len(fields) == 5 and all(
        _cron_field_ok(item, bounds) for item, bounds in zip(fields, _CRON_BOUNDS)
    )


def check_flags(text: str) -> list[Finding]:
    flags = parse_flags(text)
    disabled = {item.lower() for item in flags.get("disable", [])}
    findings: list[Finding] = []
    if not _enabled(flags, "secrets-encryption"):
        findings.append(
            ("secrets-encryption-off", "secrets-encryption is not set to true")
        )
    if "servicelb" not in disabled:
        findings.append(("servicelb-not-disabled", "disable does not list servicelb"))
    if "traefik" not in disabled:
        findings.append(("traefik-not-disabled", "disable does not list traefik"))
    if _enabled(flags, "disable-network-policy"):
        findings.append(
            (
                "network-policy-disabled",
                "disable-network-policy switches the controller off",
            )
        )
    if not _enabled(flags, "etcd-s3"):
        findings.append(("etcd-s3-missing", "etcd-s3 is not set to true"))
    if not _schedule_ok(",".join(flags.get("etcd-snapshot-schedule-cron", []))):
        findings.append(
            (
                "snapshot-schedule-missing",
                "etcd-snapshot-schedule-cron is not a valid five-field cron or @ macro",
            )
        )
    return findings


Chains = dict[tuple[str, str], list[tuple[int, str]]]


def _scan(text: str, depth: int) -> tuple[list[str], int]:
    """Split chain-body text into statements on ';' outside braces and quotes.

    ``depth`` is the brace depth on entry (1 inside a chain). Scanning stops at
    the brace that closes the chain, so the returned depth is then 0 or less.
    """
    statements: list[str] = []
    current: list[str] = []
    quoted = False
    for char in text:
        quoted ^= char == '"'
        depth += 0 if quoted else (char == "{") - (char == "}")
        if depth <= 0:
            break
        if char == ";" and depth == 1 and not quoted:
            statements.append("".join(current))
            current = []
        else:
            current.append(char)
    statements.append("".join(current))
    return [item.strip() for item in statements if item.strip()], depth


def _chains(text: str) -> Chains:
    """Return the statements (line number, text) of each chain by table and name."""
    chains: Chains = {}
    body: list[tuple[int, str]] | None = None
    table = ""
    depth = 0
    for number, raw in enumerate(text.splitlines(), start=1):
        line = _strip_comment(raw).strip()
        if not line:
            continue
        if body is None:
            found = _TABLE.match(line)
            table = found[1] if found else table
            match = _CHAIN.match(line)
            if match is None:
                continue
            body = chains.setdefault((table, match[1]), [])
            depth, line = 1, match[2]
        statements, depth = _scan(line, depth)
        body.extend((number, item) for item in statements)
        if depth <= 0:
            body = None
    return chains


def _is_input(chain: list[tuple[int, str]]) -> bool:
    return any(_HOOK_INPUT.search(text) for _, text in chain)


def _reached(chains: Chains, roots: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Keys of the regular chains that a jump or goto from the roots reaches."""
    seen = set(roots)
    queue = list(roots)
    reached: list[tuple[str, str]] = []
    while queue:
        table, name = queue.pop()
        for _, line in chains[(table, name)]:
            match = _JUMP.search(line)
            target = (table, match[1]) if match else None
            if target is None or target in seen or target not in chains:
                continue
            seen.add(target)
            reached.append(target)
            queue.append(target)
    return reached


def _port_set(spec: str) -> set[int]:
    ports: set[int] = set()
    for word in spec.strip("{} ").replace(",", " ").split():
        item = SERVICE_PORTS.get(word, word)
        low, _, high = item.partition("-")
        if low.isdigit() and (not high or high.isdigit()):
            ports.update(
                port for port in GUARDED_PORTS if int(low) <= port <= int(high or low)
            )
    return ports


_ELEMENTS = re.compile(r"\belements\s*=\s*\{([^}]*)\}")
_SET_START = re.compile(r"\bset\s+([\w.-]+)\s*\{")

Network = ipaddress.IPv4Network | ipaddress.IPv6Network
# Elements of each declared set by (table, name); None when an element is unreadable.
Sets = dict[tuple[str, str], list[Network] | None]


def _network(token: str) -> Network | None:
    try:
        return ipaddress.ip_network(token, strict=False)
    except ValueError:
        return None


def _set_elements(body: str) -> list[Network] | None:
    """The networks a set body lists, or None when an address token is unreadable."""
    networks: list[Network] = []
    for match in _ELEMENTS.finditer(body):
        for word in match[1].replace(",", " ").split():
            network = _network(word)
            if network is not None:
                networks.append(network)
            elif re.search(r"[.:/-]", word):
                return None
    return networks


def _set_body(text: str, start: int) -> str:
    """The text from ``start`` up to the brace that closes the set."""
    depth = 1
    for index in range(start, len(text)):
        depth += (text[index] == "{") - (text[index] == "}")
        if depth == 0:
            return text[start:index]
    return text[start:]


def _sets(text: str) -> Sets:
    """Every named set of the rule set with its elements, keyed by table and name."""
    clean = "\n".join(_strip_comment(raw) for raw in text.splitlines())
    sets: Sets = {}
    table = ""
    for part in re.split(r"(?m)^(?=\s*table\s)", clean):
        found = _TABLE.match(part.strip())
        table = found[1] if found else table
        for match in _SET_START.finditer(part):
            sets[(table, match[1])] = _set_elements(_set_body(part, match.end()))
    return sets


def _too_wide(network: Network) -> bool:
    """True for a prefix wider than a site range (IPv4 /16, IPv6 /48)."""
    return network.prefixlen < (16 if network.version == 4 else 48)


def _peer_networks(sets: Sets, table: str) -> list[Network]:
    """The elements of the sets of ``table`` that are no wider than a site range."""
    return [
        network
        for (owner, _), elements in sets.items()
        if owner == table
        for network in elements or []
        if not _too_wide(network)
    ]


def _named_set_ok(name: str, table: str, sets: Sets) -> bool:
    """True for a declared, non-empty set with no element wider than a site range."""
    elements = sets.get((table, name)) or []
    return bool(elements) and not any(_too_wide(item) for item in elements)


def _inside(network: Network, peer: Network) -> bool:
    return (
        peer.version == network.version
        and int(peer.network_address) <= int(network.network_address)
        and int(network.broadcast_address) <= int(peer.broadcast_address)
    )


def _outside_peers(network: Network, peers: list[Network]) -> bool:
    """True when a literal source is too wide or not inside a peer element."""
    return _too_wide(network) or not any(_inside(network, peer) for peer in peers)


def _range_networks(word: str) -> list[Network] | None:
    """The networks that cover an ``a-b`` address range, or None when not a range."""
    low, _, high = word.partition("-")
    try:
        first, last = ipaddress.ip_address(low), ipaddress.ip_address(high)
        return list(ipaddress.summarize_address_range(first, last))
    except (ValueError, TypeError):
        return None


def _word_outside(word: str, table: str, sets: Sets, peers: list[Network]) -> bool:
    """True when a source word is not a readable, narrow address of a peer set."""
    if word.startswith("@"):
        return not _named_set_ok(word[1:], table, sets)
    network = _network(word)
    if network is not None:
        return _outside_peers(network, peers)
    parts = _range_networks(word)
    if parts is None:
        return True
    return any(_outside_peers(part, peers) for part in parts)


def _words_from_any(words: list[str], table: str, sets: Sets) -> bool:
    peers = _peer_networks(sets, table)
    return any(_word_outside(word, table, sets, peers) for word in words)


def _from_any(line: str, table: str, sets: Sets) -> bool:
    match = _SADDR.search(line)
    if match is None or match[1]:
        return True
    words = match[2].strip("{} ").replace(",", " ").replace(";", " ").split()
    return any(source in match[2] for source in ANY_SOURCES) or _words_from_any(
        words, table, sets
    )


def _vmap_accepts_only_established(entries: str) -> bool:
    """True when every `state : accept` entry of a ct state vmap is exempt."""
    for entry in entries.split(","):
        states, _, verdict = entry.partition(":")
        if verdict.strip() != "accept":
            continue
        if not {word.lower() for word in states.split()} <= CT_EXEMPT:
            return False
    return True


def _established_only(line: str) -> bool:
    """True when a ct state rule matches nothing but established or related."""
    vmap = _CT_VMAP.search(line)
    if vmap is not None:
        return _vmap_accepts_only_established(vmap[1])
    match = _CT_STATE.search(line)
    if match is None:
        return False
    states = {word.lower() for word in re.split(r"[\s,{}]+", match[1]) if word}
    return states <= CT_EXEMPT


_COMMENT = re.compile(r"\bcomment\s+(?:\"[^\"]*\"|\S+)")


def _rule_finding(raw: str, table: str, sets: Sets) -> tuple[str, str] | None:
    line = _COMMENT.sub("", raw)
    if not re.search(r"\baccept\b", line):
        return None
    if _LOOPBACK.search(line) or _established_only(line):
        return None
    sources_any = _from_any(line, table, sets)
    dport = _DPORT.search(line)
    guarded = _port_set(dport[1]) if dport else set()
    if guarded and sources_any:
        names = "/".join(GUARDED_PORTS[port] for port in sorted(guarded))
        return ("public-port-open", f"{names} port accepted from any address")
    if sources_any:
        return (
            "accept-outside-contract",
            "accept is not loopback, established or a peer set",
        )
    return None


def _policy(chain: list[tuple[int, str]]) -> str:
    for _, text in chain:
        match = _POLICY.search(text) if _DECLARATION.match(text) else None
        if match is not None:
            return match[1]
    return "null"


def _chain_findings(
    chain: list[tuple[int, str]], check_policy: bool, table: str, sets: Sets
) -> list[Finding]:
    findings: list[Finding] = []
    if check_policy and _policy(chain) != "drop":
        findings.append(("input-policy-not-drop", f"input policy is {_policy(chain)}"))
    for number, line in chain:
        verdict = None if _DECLARATION.match(line) else _rule_finding(line, table, sets)
        if verdict is not None:
            findings.append((verdict[0], f"line {number}: {line}: {verdict[1]}"))
    return findings


def check_nft(text: str) -> list[Finding]:
    chains = _chains(text)
    roots = [key for key, chain in chains.items() if _is_input(chain)]
    if not roots:
        return [("input-chain-missing", "no chain hooks input")]
    sets = _sets(text)
    findings: list[Finding] = []
    for key in roots:
        findings.extend(_chain_findings(chains[key], True, key[0], sets))
    for key in _reached(chains, roots):
        findings.extend(_chain_findings(chains[key], False, key[0], sets))
    return findings


def _run(label: str, checker: Callable[[str], list[Finding]], path: str) -> int:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        print(
            f"host_check {label}: cannot read input: {type(exc).__name__}",
            file=sys.stderr,
        )
        return 2
    findings = checker(text)
    for name, detail in findings:
        print(f"host_check {label}: finding {name}: {detail}")
    if findings:
        return 1
    print(f"host_check {label}: pass")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline host-layer contract checks.")
    commands = parser.add_subparsers(dest="command", required=True)
    flags_cmd = commands.add_parser("flags", help="check a k3s flag file")
    flags_cmd.add_argument("file")
    flags_cmd.set_defaults(label="flags", checker=check_flags)
    nft_cmd = commands.add_parser("nft", help="check an nftables rule set")
    nft_cmd.add_argument("file")
    nft_cmd.set_defaults(label="nft", checker=check_nft)
    args = parser.parse_args(argv)
    return _run(args.label, args.checker, args.file)


if __name__ == "__main__":
    sys.exit(main())
