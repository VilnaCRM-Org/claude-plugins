"""Child processes, and ending all of them.

``claude plugin eval`` starts its agents in sessions of their own, so ending
its process group leaves them alive, and the stand-ins must not disappear
under an agent that still runs. Everything that descends from a child is
therefore collected first and ended group by group.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import signal
import subprocess
import threading
import time

from _cases import EvalError

GRACE = 10.0
_KILL_WAIT = 5.0
_POLL = 0.05

# Children that are still running, so an interrupt can end them.
_RUNNING: set[subprocess.Popen] = set()
_LOCK = threading.RLock()
# Set while everything is being ended: no further child may start.
_STOPPING = threading.Event()
# Processes that outlived the last stop.
_SURVIVORS: set[int] = set()
# Descriptors every child inherits, so that the plugin locks stay held for as
# long as anything a killed suite started is alive.
INHERITED: set[int] = set()


def allow_children() -> None:
    _STOPPING.clear()


def run(argv: list[str], env: dict) -> subprocess.CompletedProcess:
    with _LOCK:
        if _STOPPING.is_set():
            raise EvalError("interrupted: no further process is started")
        # Fixed argv without a shell; every part comes from the repository or
        # flags.
        process = subprocess.Popen(  # nosec B603
            argv,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
            text=True,
            env=env,
            start_new_session=True,
            pass_fds=tuple(INHERITED),
        )
        _RUNNING.add(process)
    try:
        out, err = process.communicate()
    finally:
        # While stopping, stop_children still needs this one.
        if not _STOPPING.is_set():
            with _LOCK:
                _RUNNING.discard(process)
    return subprocess.CompletedProcess(process.args, process.returncode, out, err)


def ps_path() -> str:
    """Needed to end a run, so it is looked for before one starts."""
    executable = shutil.which("ps", path=os.defpath)
    if not executable:
        raise EvalError("ps is not installed; cannot find the processes to end")
    return executable


def _table() -> dict[int, tuple[int, int, str]]:
    """``pid: (parent, group, state)`` for every process."""
    executable = ps_path()
    done = subprocess.run(  # nosec B603
        [executable, "-A", "-o", "pid=,ppid=,pgid=,stat="],
        capture_output=True,
        text=True,
        check=False,
    )
    rows = (line.split() for line in done.stdout.splitlines())
    return {int(r[0]): (int(r[1]), int(r[2]), r[3]) for r in rows if len(r) == 4}


def _collect(known: dict[int, int]) -> set[int]:
    """Add the descendants of ``known`` (pid: group) to it; return the living."""
    table = _table()
    own = os.getpgrp()
    grown = True
    while grown:
        # Never by our own group, which holds more than what a child started.
        groups = set(known.values()) - {own}
        found = {
            pid: group
            for pid, (parent, group, _) in table.items()
            if pid not in known and (parent in known or group in groups)
        }
        found.pop(os.getpid(), None)
        known.update(found)
        grown = bool(found)
    return {p for p in known if p in table and not table[p][2].startswith("Z")}


def _signal(known: dict[int, int], alive: set[int], number: int) -> None:
    own = os.getpgrp()
    for group in {known[p] for p in alive}:
        if group != own:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(group, number)
    for pid in alive:
        if known[pid] == own:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.kill(pid, number)


def _wait(known: dict[int, int], running: list, seconds: float) -> set[int]:
    """Wait until everything known has ended; return what has not."""
    deadline = time.monotonic() + seconds
    while True:
        for process in running:
            process.poll()
        alive = _collect(known)
        if not alive or time.monotonic() >= deadline:
            return alive
        time.sleep(_POLL)


def stop_children(grace: float = GRACE) -> set[int]:
    """End every child and all its descendants; return those still alive.

    SIGTERM first, so that each can end its own work, then SIGKILL.
    """
    with _LOCK:
        _STOPPING.set()
        running = list(_RUNNING)
    table = _table()
    known = {p.pid: table.get(p.pid, (0, p.pid, ""))[1] for p in running}
    alive = _collect(known)
    if alive:
        _signal(known, alive, signal.SIGTERM)
        alive = _wait(known, running, grace)
    if alive:
        _signal(known, alive, signal.SIGKILL)
        alive = _wait(known, running, _KILL_WAIT)
    _SURVIVORS.clear()
    _SURVIVORS.update(alive)
    with _LOCK:
        _RUNNING.difference_update(running)
    return alive


def survivors() -> set[int]:
    """Processes of the last stop that are still alive now."""
    if not _SURVIVORS:
        return set()
    table = _table()
    return {p for p in _SURVIVORS if p in table and not table[p][2].startswith("Z")}
