"""Ending children that start sessions of their own."""

from __future__ import annotations

import os
import signal
import sys
import threading
import time
import unittest
from unittest import mock

from tests import support

import _cases  # isort: skip
import _procs  # isort: skip
import _runner  # isort: skip

# The shape of `claude plugin eval`: a process whose agent has its own session.
CHILD = """\
import os, signal, subprocess, sys, time

ignore = "ignore" in sys.argv
code = "import os, signal, sys, time\\n"
if ignore:
    code += "signal.signal(signal.SIGTERM, signal.SIG_IGN)\\n"
code += "open(sys.argv[1], 'w').write(f'{os.getpid()} {os.getsid(0)}')\\n"
code += "time.sleep(60)\\n"
worker = subprocess.Popen(
    [sys.executable, "-c", code, sys.argv[1]], start_new_session=True
)
worker.wait()
"""


def alive(pid: int) -> bool:
    table = _procs._table()
    return pid in table and not table[pid][2].startswith("Z")


class ProcsTest(support.RepoTest):
    def start(self, *extra: str) -> tuple[int, int, threading.Thread, list]:
        script = self.write("child.py", CHILD)
        note = self.root / "worker"
        argv = [sys.executable, str(script), str(note), *extra]
        done: list = []
        thread = threading.Thread(
            target=lambda: done.append(_procs.run(argv, dict(os.environ))),
            daemon=True,
        )
        thread.start()
        with support.deadline():
            while not (note.is_file() and len(note.read_text().split()) == 2):
                time.sleep(0.01)
        pid, session = map(int, note.read_text().split())
        self.addCleanup(self.kill, pid)
        return pid, session, thread, done

    def kill(self, pid: int) -> None:
        if alive(pid):
            os.kill(pid, signal.SIGKILL)

    def stopped(self, grace: float, *extra: str) -> float:
        worker, session, thread, done = self.start(*extra)
        (child,) = _procs._RUNNING
        # Its own session, and the child its own too.
        self.assertEqual(session, worker)
        self.assertEqual(os.getsid(child.pid), child.pid)
        began = time.monotonic()
        with support.deadline():
            self.assertEqual(_procs.stop_children(grace), set())
            thread.join()
        self.assertFalse(alive(worker))
        self.assertEqual((_procs._RUNNING, len(done)), (set(), 1))
        return time.monotonic() - began

    def test_a_worker_in_its_own_session_ends_on_sigterm(self):
        self.assertLess(self.stopped(10.0), 5.0)

    def test_a_worker_that_ignores_sigterm_is_killed(self):
        self.assertGreaterEqual(self.stopped(0.3, "ignore"), 0.3)

    def test_nothing_starts_once_stopping(self):
        _procs.stop_children()
        with self.assertRaisesRegex(_cases.EvalError, "no further process"):
            _procs.run(["true"], {})
        _procs.allow_children()
        self.assertEqual(_procs.run(["true"], dict(os.environ)).returncode, 0)

    def test_a_shared_group_is_never_signalled(self):
        own = os.getpgrp()
        with (
            mock.patch.object(os, "killpg") as group,
            mock.patch.object(os, "kill") as one,
        ):
            _procs._signal({7: own}, {7}, signal.SIGTERM)
        group.assert_not_called()
        one.assert_called_once_with(7, signal.SIGTERM)

    def test_a_survivor_keeps_the_stand_ins(self):
        plugin = self.fresh()
        with mock.patch.object(_procs, "survivors", return_value={4242}):
            with mock.patch("builtins.print") as said:
                with _runner.stubs(plugin) as directory:
                    pass
        self.assertTrue(directory.is_dir())
        self.assertIn("still alive: 4242", said.call_args[0][0])

    def test_survivors_are_those_still_alive(self):
        self.assertEqual(_procs.survivors(), set())
        _procs._SURVIVORS.update({os.getpid(), 999999999})
        self.addCleanup(_procs._SURVIVORS.clear)
        self.assertEqual(_procs.survivors(), {os.getpid()})

    def test_children_hold_the_plugin_lock(self):
        with _runner.plugin_lock(self.fresh()):
            (descriptor,) = _procs.INHERITED
            code = f"import os; os.fstat({descriptor})"
            done = _procs.run([sys.executable, "-c", code], dict(os.environ))
        self.assertEqual((done.returncode, _procs.INHERITED), (0, set()))

    def test_without_ps_it_says_so(self):
        with mock.patch.object(_procs.shutil, "which", return_value=None):
            with self.assertRaisesRegex(_cases.EvalError, "ps is not installed"):
                _procs._table()


if __name__ == "__main__":
    unittest.main()
