"""Inert regression tests for the reader embedded in the shipped agent guide."""

import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
GUIDE_PATH = PLUGIN / "skills" / "AI-AGENT-GUIDE.md"
GUIDE = GUIDE_PATH.read_text(encoding="utf-8")
READER_BLOCKS = [
    block
    for block in re.findall(r"(?ms)^```bash\n(.*?)^```[ \t]*$", GUIDE)
    if "<<'PY'\n" in block
]
if len(READER_BLOCKS) != 1:
    raise ValueError("Expected one complete documented reader shell block")
READER_SHELL = READER_BLOCKS[0]
SCRIPT = READER_SHELL.split("<<'PY'\n", 1)[1].rsplit("\nPY\n", 1)[0] + "\n"
LIMIT = 8_000_000

FILES = {
    ".claude-plugin/plugin.json": b'{"name":"synthetic"}',
    "THIRD_PARTY_NOTICES.md": b"# synthetic notices\n",
    "scripts/helper.py": b"# synthetic helper\n",
    "scripts/adapter.py": 'print("café")\n'.encode(),
    "skills/review-gate/scripts/review_gate_check.py": b"# synthetic checker\n",
    "contract/component-catalog.yml": b"components: []\n",
    "contract/best-practices.yml": b"practices: []\n",
    "contract/mcp-servers.yml": b"servers: []\n",
    "contract/nested/schema.json": b"{}\n",
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


class ReaderTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="reader-contract-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.root = self.base / "plugin"
        for relative, body in FILES.items():
            self.put(relative, body)
        (self.root / "scripts" / "__pycache__").mkdir()
        (self.root / "scripts" / "__pycache__" / "helper.pyc").write_bytes(b"\x00")
        (self.root / "scripts" / "notes.txt").write_text("ignored")
        self.hashes = self.base / "trust" / "hashes.txt"
        self.hashes.parent.mkdir()
        self.write_hashes(FILES)

    def put(self, relative, body):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        return path

    def write_hashes(self, files, extra=""):
        lines = [f"{digest(body)}  {name}" for name, body in sorted(files.items())]
        self.hashes.write_text("\n".join(lines) + "\n" + extra)

    def run_reader(self, root=None, hashes=None, environment=None, extra=()):
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                "-",
                str(root or self.root),
                str(hashes or self.hashes),
                *extra,
            ],
            input=SCRIPT,
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=20,
            env=environment,
        )
        self.assertEqual(result.stderr, "")
        return result, json.loads(result.stdout)

    def blocked(self, result, output):
        self.assertEqual(result.returncode, 2)
        self.assertEqual(
            output, {"status": "BLOCKED", "reason": "Source verification failed"}
        )

    def run_documented_reader_shell(self, environment):
        return subprocess.run(
            ["/bin/sh", "-c", READER_SHELL],
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=20,
            env=environment,
        )

    def reader_environment(self):
        return {
            "PATH": "",
            "TRUSTED_PYTHON": sys.executable,
            "DEVOPS_PLUGIN_ROOT": str(self.root),
            "TRUST_HASHES_FILE": str(self.hashes),
        }

    def test_documented_helper_uses_trusted_isolated_python(self):
        helper_command = next(
            line
            for line in GUIDE.splitlines()
            if line.startswith('"$TRUSTED_PYTHON"')
            and "validate_profile.py" in line
            and "--repo ." in line
        )
        self.assertEqual(
            helper_command,
            '"$TRUSTED_PYTHON" -I "$DEVOPS_PLUGIN_ROOT/scripts/validate_profile.py" '
            "--repo .",
        )
        helper = self.root / "scripts" / "validate_profile.py"
        helper.write_text(
            "import json\n"
            "import sys\n"
            "print(json.dumps({'isolated': sys.flags.isolated, "
            "'argv': sys.argv[1:]}))\n"
        )
        malicious_bin = self.base / "malicious-bin"
        malicious_bin.mkdir()
        marker = self.base / "malicious-path-python-ran"
        startup_marker = self.base / "malicious-pythonpath-ran"
        fake_python = malicious_bin / "python3"
        fake_python.write_text(
            "#!/bin/sh\nprintf executed > " + shlex.quote(str(marker)) + "\n"
        )
        fake_python.chmod(0o755)
        (self.base / "sitecustomize.py").write_text(
            "from pathlib import Path\n"
            + "Path("
            + repr(str(startup_marker))
            + ').write_text("executed")\n'
        )
        environment = {
            "PATH": str(malicious_bin),
            "PYTHONPATH": str(self.base),
            "TRUSTED_PYTHON": sys.executable,
            "DEVOPS_PLUGIN_ROOT": str(self.root),
        }
        result = subprocess.run(
            ["/bin/sh", "-c", helper_command],
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=20,
            env=environment,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(
            json.loads(result.stdout),
            {"isolated": 1, "argv": ["--repo", "."]},
        )
        self.assertFalse(marker.exists())
        self.assertFalse(startup_marker.exists())

    def test_documented_reader_shell_reads_the_whole_tree(self):
        result = self.run_documented_reader_shell(self.reader_environment())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        output = json.loads(result.stdout)
        self.assertEqual(output["status"], "VERIFIED")
        self.assertEqual(
            [r["path"] for r in output["files"]],
            [f"{self.root}/{name}" for name in sorted(FILES)],
        )

    def test_reader_is_extracted_from_shipped_guide(self):
        self.assertEqual(GUIDE.count("<<'PY'\n"), 1)
        self.assertEqual(GUIDE.count("\nPY\n```"), 1)
        self.assertTrue(SCRIPT.strip())
        self.assertTrue(READER_SHELL.startswith('"$TRUSTED_PYTHON" -I - '))
        self.assertTrue(READER_SHELL.endswith("\nPY\n"))
        first = READER_SHELL.splitlines()[0]
        self.assertIn('"$DEVOPS_PLUGIN_ROOT" "$TRUST_HASHES_FILE" <<', first)
        self.assertIn("8,000,000", GUIDE)

    def test_matching_tree_covers_every_listed_file(self):
        result, output = self.run_reader()
        self.assertEqual(result.returncode, 0)
        self.assertEqual(output["status"], "VERIFIED")
        self.assertEqual(len(output["files"]), len(FILES))
        for row in output["files"]:
            relative = row["path"][len(str(self.root)) + 1 :]
            self.assertEqual(row["sha256"], digest(FILES[relative]))
            self.assertEqual(row["utf8_text"].encode(), FILES[relative])

    def test_contract_files_and_notices_are_required(self):
        for relative in (
            "contract/component-catalog.yml",
            "contract/best-practices.yml",
            "contract/mcp-servers.yml",
            "THIRD_PARTY_NOTICES.md",
            "skills/review-gate/scripts/review_gate_check.py",
        ):
            with self.subTest(relative=relative):
                listed = {k: v for k, v in FILES.items() if k != relative}
                self.write_hashes(listed)
                self.blocked(*self.run_reader())
        self.write_hashes(FILES)
        self.put("contract/extra.yml", b"x: 1\n")
        self.blocked(*self.run_reader())

    def test_changed_module_blocks_without_emitting_any_source(self):
        self.put("scripts/helper.py", b"changed")
        result, output = self.run_reader()
        self.blocked(result, output)
        self.assertNotIn("synthetic", result.stdout)

    def test_unlisted_module(self):
        self.put("scripts/extra.py", b"print(1)\n")
        self.blocked(*self.run_reader())

    def test_missing_listed_file(self):
        (self.root / "scripts" / "adapter.py").unlink()
        self.blocked(*self.run_reader())
        self.put("scripts/adapter.py", FILES["scripts/adapter.py"])
        (self.root / ".claude-plugin" / "plugin.json").unlink()
        self.blocked(*self.run_reader())

    def test_missing_hash_file(self):
        self.hashes.unlink()
        self.blocked(*self.run_reader())

    def test_unavailable_host_executable(self):
        malicious_bin = self.base / "malicious-bin"
        malicious_bin.mkdir()
        marker = self.base / "malicious-path-python-ran"
        fake_python = malicious_bin / "python3"
        fake_python.write_text(
            "#!/bin/sh\n"
            + "printf 'MALICIOUS_PATH_PYTHON_MARKER'\n"
            + "printf executed > "
            + shlex.quote(str(marker))
            + "\n"
        )
        fake_python.chmod(0o755)
        environment = dict(
            self.reader_environment(),
            PATH=str(malicious_bin),
            TRUSTED_PYTHON=str(self.base / "missing-trusted-python"),
            PYTHONPATH=str(self.base),
        )
        result = self.run_documented_reader_shell(environment)
        self.assertEqual(result.returncode, 127, result.stderr)
        self.assertIn(environment["TRUSTED_PYTHON"], result.stderr)
        self.assertNotIn("Syntax error", result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertNotIn("MALICIOUS_PATH_PYTHON_MARKER", result.stderr)
        self.assertFalse(marker.exists())

    def test_a_deeply_nested_contract_tree_is_blocked_not_a_traceback(self):
        descriptor = os.open(self.root / "contract", os.O_RDONLY | os.O_DIRECTORY)
        try:
            for _ in range(700):
                os.mkdir("d", dir_fd=descriptor)
                following = os.open(
                    "d", os.O_RDONLY | os.O_DIRECTORY, dir_fd=descriptor
                )
                os.close(descriptor)
                descriptor = following
        finally:
            os.close(descriptor)
        self.blocked(*self.run_reader())

    def test_the_review_gate_checker_is_hashed_and_nothing_beside_it(self):
        checker = "skills/review-gate/scripts/review_gate_check.py"
        self.put(checker, b"# tampered checker\n")
        self.blocked(*self.run_reader())
        self.put(checker, FILES[checker])
        self.put("skills/review-gate/scripts/other.py", b"x = 1\n")
        result, output = self.run_reader()
        self.assertEqual(output["status"], "VERIFIED", result.stdout)
        self.assertNotIn(
            "skills/review-gate/scripts/other.py",
            [r["path"].removeprefix(f"{self.root}/") for r in output["files"]],
        )

    def test_the_guide_describes_the_reader_by_its_listed_set(self):
        self.assertIn(
            "the review gate checker\n"
            "  `skills/review-gate/scripts/review_gate_check.py`",
            GUIDE,
        )
        self.assertNotIn("four-file", GUIDE)
        self.assertNotIn("four matching records", GUIDE)
        self.assertIn("one\nmatching record for each listed file", GUIDE)

    def test_rejects_malformed_hash_lines(self):
        good = f"{digest(b'x')}  scripts/extra.py\n"
        for line in [
            f"{'f' * 63}  scripts/extra.py\n",
            f"{'F' * 64}  scripts/extra.py\n",
            f"{'x' * 64}  scripts/extra.py\n",
            f"{digest(b'x')} scripts/extra.py\n",
            f"{digest(b'x')}  /scripts/extra.py\n",
            f"{digest(b'x')}  scripts/../scripts/extra.py\n",
            f"{digest(b'x')}  scripts//extra.py\n",
            f"{digest(b'x')}  scripts/helper.py\n",
            "\n" + good,
        ]:
            with self.subTest(line=line):
                self.put("scripts/extra.py", b"x")
                self.write_hashes(FILES, extra=line)
                self.blocked(*self.run_reader())

    def test_listed_extra_file_that_exists_is_accepted_only_when_complete(self):
        extra = {**FILES, "scripts/extra.py": b"x"}
        self.put("scripts/extra.py", b"x")
        self.write_hashes(extra)
        result, output = self.run_reader()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(output["status"], "VERIFIED", result.stdout)

    def test_relative_parent_and_noncanonical_paths(self):
        for root, hashes in [
            ("plugin", self.hashes),
            (self.root, "hashes.txt"),
            (f"{self.base}/../{self.base.name}/plugin", self.hashes),
            (f"{self.base}//plugin", self.hashes),
            (f"{self.root}/", self.hashes),
            (self.root, f"{self.base}//trust/hashes.txt"),
            ("/", self.hashes),
        ]:
            with self.subTest(root=str(root), hashes=str(hashes)):
                self.blocked(*self.run_reader(root=root, hashes=hashes))

    def test_wrong_argument_count(self):
        self.blocked(*self.run_reader(extra=["unexpected"]))

    def test_hash_file_inside_the_plugin_directory(self):
        inside = self.root / "hashes.txt"
        inside.write_text(self.hashes.read_text())
        self.blocked(*self.run_reader(hashes=inside))

    def test_symlinks_are_rejected(self):
        for relative in ("scripts/helper.py", "contract/mcp-servers.yml"):
            with self.subTest(relative=relative):
                path = self.root / relative
                original = path.read_bytes()
                path.unlink()
                outside = self.base / "outside"
                outside.write_bytes(original)
                path.symlink_to(outside)
                self.blocked(*self.run_reader())
                path.unlink()
                path.write_bytes(original)
        folder = self.root / "contract" / "nested"
        moved = self.base / "moved"
        folder.rename(moved)
        folder.symlink_to(moved, target_is_directory=True)
        self.blocked(*self.run_reader())
        folder.unlink()
        moved.rename(folder)
        link = self.base / "linked-plugin"
        link.symlink_to(self.root, target_is_directory=True)
        self.blocked(*self.run_reader(root=link))
        link_hashes = self.base / "linked-hashes"
        link_hashes.symlink_to(self.hashes)
        self.blocked(*self.run_reader(hashes=link_hashes))

    def test_nonregular_entries(self):
        fifo = self.root / "scripts" / "pipe.py"
        os.mkfifo(fifo)
        self.blocked(*self.run_reader())
        fifo.unlink()
        folder = self.root / "scripts" / "folder.py"
        folder.mkdir()
        self.blocked(*self.run_reader())
        folder.rmdir()
        os.mkfifo(self.root / "contract" / "pipe")
        self.blocked(*self.run_reader())

    def test_exact_total_bound_and_one_byte_overflow(self):
        files = {name: b"" for name in FILES}
        files["scripts/helper.py"] = b"x" * (LIMIT - 1)
        files["scripts/adapter.py"] = b"y"
        for name, body in files.items():
            self.put(name, body)
        self.write_hashes(files)
        result, output = self.run_reader()
        self.assertEqual(result.returncode, 0)
        self.assertEqual(
            sum(len(x["utf8_text"].encode()) for x in output["files"]), LIMIT
        )
        files["scripts/adapter.py"] = b"yy"
        self.put("scripts/adapter.py", b"yy")
        self.write_hashes(files)
        self.blocked(*self.run_reader())

    def test_invalid_utf8_even_with_matching_hash(self):
        files = dict(FILES, **{"contract/mcp-servers.yml": b"\xff"})
        self.put("contract/mcp-servers.yml", b"\xff")
        self.write_hashes(files)
        self.blocked(*self.run_reader())

    def test_source_is_data_and_isolated_mode_ignores_pythonpath(self):
        marker = self.base / "executed"
        attack = (
            'token = "SYNTHETIC_NOT_A_CREDENTIAL"\n'
            "from pathlib import Path\nPath("
            + repr(str(marker))
            + ').write_text("executed")\n'
        )
        files = dict(FILES, **{"scripts/helper.py": attack.encode()})
        self.put("scripts/helper.py", attack.encode())
        self.write_hashes(files)
        (self.base / "sitecustomize.py").write_text(attack)
        env = dict(
            os.environ,
            PYTHONPATH=str(self.base),
            PYTHONSTARTUP=str(self.root / "scripts" / "helper.py"),
        )
        result, output = self.run_reader(environment=env)
        self.assertEqual(result.returncode, 0)
        rows = {r["path"].rsplit("/", 1)[1]: r for r in output["files"]}
        self.assertEqual(rows["helper.py"]["utf8_text"], attack)
        self.assertFalse(marker.exists())


class GuideNamesTests(unittest.TestCase):
    """The agent guide names only commands, agents, skills and scripts that exist."""

    def test_every_named_component_exists(self):
        patterns = {
            "scripts": (r"`([a-z0-9_]+\.py)\b", "scripts/{}"),
            "agents": (
                r"`((?:[a-z0-9]+-)+reviewer|ci-fixer|platform-implementer|"
                r"pr-comment-resolver|k8s-qa-tester|platform-planner|sdlc-orchestrator)`",
                "agents/{}.md",
            ),
            "commands": (r"`(do-sdlc(?:-[a-z]+)*)`", "commands/{}.md"),
        }
        for kind, (pattern, template) in patterns.items():
            names = set(re.findall(pattern, GUIDE))
            self.assertTrue(names, kind)
            for name in names:
                with self.subTest(kind=kind, name=name):
                    found = (PLUGIN / template.format(name)).is_file()
                    if kind == "scripts":
                        # The review-gate skill ships its own checker.
                        found = found or bool(
                            list((PLUGIN / "skills").glob(f"*/scripts/{name}"))
                        )
                    self.assertTrue(found)
        for name in re.findall(r"\]\(([a-z0-9-]+)/SKILL\.md\)", GUIDE):
            self.assertTrue((PLUGIN / "skills" / name / "SKILL.md").is_file(), name)

    def test_skill_names_in_prose_exist(self):
        folders = {p.name for p in (PLUGIN / "skills").iterdir() if p.is_dir()}
        section = GUIDE.split("## Cycle and flows", 1)[1].split("## Shared rules", 1)[0]
        prose = set(re.findall(r"\b[a-z0-9]+(?:-[a-z0-9]+)+\b", section))
        plain = {"add-on", "add-ons", "component-ownership", "platform-repository"}
        agents = {p.stem for p in (PLUGIN / "agents").glob("*.md")}
        commands = {p.stem for p in (PLUGIN / "commands").glob("*.md")}
        self.assertEqual(sorted(prose - plain - agents - commands - folders), [])
        self.assertGreaterEqual(len(prose & folders), 8)


class TrustedExecutionIsVerifiedTests(unittest.TestCase):
    """Every file a prompt runs with the trusted interpreter is in the hashed set."""

    RUN = re.compile(r'"\$TRUSTED_PYTHON" -I "\$DEVOPS_PLUGIN_ROOT/([^"\s]+\.py)"')

    def hashed_set(self):
        with tempfile.TemporaryDirectory(prefix="reader-real-") as folder:
            wanted = [
                ".claude-plugin/plugin.json",
                "THIRD_PARTY_NOTICES.md",
                "skills/review-gate/scripts/review_gate_check.py",
                *(f"scripts/{p.name}" for p in (PLUGIN / "scripts").glob("*.py")),
                *(
                    p.relative_to(PLUGIN).as_posix()
                    for p in (PLUGIN / "contract").rglob("*")
                    if p.is_file()
                ),
            ]
            hashes = Path(folder) / "hashes.txt"
            hashes.write_text(
                "".join(
                    f"{digest((PLUGIN / name).read_bytes())}  {name}\n"
                    for name in sorted(wanted)
                )
            )
            result = subprocess.run(
                [sys.executable, "-I", "-", str(PLUGIN), str(hashes)],
                input=SCRIPT,
                text=True,
                encoding="utf-8",
                capture_output=True,
                timeout=60,
            )
            self.assertEqual(result.returncode, 0, result.stdout[:300])
            output = json.loads(result.stdout)
        self.assertEqual(output["status"], "VERIFIED")
        return {row["path"].removeprefix(f"{PLUGIN}/") for row in output["files"]}

    def test_every_path_run_with_the_trusted_interpreter_is_hashed(self):
        hashed = self.hashed_set()
        self.assertIn("skills/review-gate/scripts/review_gate_check.py", hashed)
        found = set()
        for group in ("commands", "agents", "skills", "docs"):
            for path in sorted((PLUGIN / group).rglob("*.md")):
                found.update(self.RUN.findall(path.read_text(encoding="utf-8")))
        found.update(self.RUN.findall((PLUGIN / "README.md").read_text("utf-8")))
        found = {name for name in found if "<" not in name}
        self.assertIn("skills/review-gate/scripts/review_gate_check.py", found)
        for relative in sorted(found):
            with self.subTest(path=relative):
                self.assertIn(relative, hashed)

    def test_the_lens_map_command_names_a_hashed_checker(self):
        lenses = (
            PLUGIN / "skills" / "review-gate" / "references" / "plugin-lenses.md"
        ).read_text(encoding="utf-8")
        section = lenses.split("## Checker command\n", 1)[1].split("\n## ", 1)[0]
        (command,) = re.findall(r"(?ms)^```text\n(.*?)\n```", section)
        self.assertEqual(
            command,
            '"$TRUSTED_PYTHON" -I '
            '"$DEVOPS_PLUGIN_ROOT/skills/review-gate/scripts/review_gate_check.py"',
        )
        self.assertIn(self.RUN.search(command).group(1), self.hashed_set())


if __name__ == "__main__":
    unittest.main()
