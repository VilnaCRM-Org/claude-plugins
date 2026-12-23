"""The workspaces of the agent cases: what is meant to be clean is clean, and
the gates report the planted faults. Nothing here calls a model."""

from __future__ import annotations

import os
import pathlib
import subprocess  # nosec B404
import tempfile
import unittest

PLUGINS = pathlib.Path(__file__).resolve().parents[3] / "plugins"
GATES = ("lint-eslint", "lint-tsc", "lint-metrics", "lint-dup", "lint-deps")
CART = "src/modules/shop/features/cart"


class Workspace(unittest.TestCase):
    def workspace(self, plugin: str, case: str) -> pathlib.Path:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        fixture = PLUGINS / plugin / "evals" / "agents" / case / "fixture.sh"
        self.run_in(temporary.name, "bash", str(fixture))
        return pathlib.Path(temporary.name)

    def run_in(self, where, *argv, check=True):
        return subprocess.run(  # nosec B603
            list(argv),
            cwd=where,
            env={"PATH": os.environ["PATH"], "HOME": os.devnull},
            capture_output=True,
            text=True,
            check=check,
        )


class ReactGatesTest(Workspace):
    def gates(self, root):
        results = {g: self.run_in(root, "make", g, check=False) for g in GATES}
        return {g: (r.returncode != 0, r.stdout) for g, r in results.items()}

    def failed(self, root):
        return sorted(g for g, (bad, _) in self.gates(root).items() if bad)

    def test_the_clean_change_passes_every_gate(self):
        root = self.workspace("react-frontend-sdlc", "code-quality-reviewer--clean")
        self.assertEqual(self.failed(root), [])

    def test_the_two_workspaces_differ_only_under_src(self):
        def outside_src(kind):
            root = self.workspace(
                "react-frontend-sdlc", f"code-quality-reviewer--{kind}"
            )
            found = (p for p in root.rglob("*") if p.is_file())
            return {
                str(p.relative_to(root)): (p.read_bytes(), os.access(p, os.X_OK))
                for p in found
                if p.relative_to(root).parts[0] != "src"
            }

        self.assertEqual(outside_src("clean"), outside_src("planted"))

    def test_the_planted_change_fails_where_the_graders_look(self):
        root = self.workspace("react-frontend-sdlc", "code-quality-reviewer--planted")
        found = self.gates(root)
        self.assertEqual(
            sorted(g for g, (bad, _) in found.items() if bad),
            ["lint-deps", "lint-eslint", "lint-metrics"],
        )
        self.assertRegex(found["lint-eslint"][1], r"cart-summary\.tsx\n  11:\d+ ")
        self.assertRegex(
            found["lint-deps"][1],
            rf"cart-summary\.tsx:3 -> {CART}/repositories/index\.ts",
        )
        self.assertRegex(
            found["lint-metrics"][1], r"price-rules\.ts function discount 4 cognitive"
        )
        self.assertIn("1 hard-fail rows", found["lint-metrics"][1])

    def test_each_gate_fails_on_a_violation_of_its_own(self):
        block = "".join(f"    const v{n} = total + {n};\n" for n in range(9))
        twice = f"export class A {{\n  public a(total: number) {{\n{block}  }}\n}}\n"
        for gate, name, text in (
            ("lint-eslint", "utils/free.ts", "export function f(): number {}\n"),
            ("lint-tsc", "utils/a.ts", "import { Nope } from '../repositories';\n"),
            ("lint-tsc", "utils/b.ts", "import { x } from 'left-pad';\n"),
            ("lint-dup", "utils/copy.ts", twice + twice.replace("class A", "class B")),
            (
                "lint-deps",
                "utils/deep.ts",
                "import type { CartLine } from "
                "'../../../features/cart/types/cart-line';\n",
            ),
            (
                "lint-deps",
                "components/x.tsx",
                "import { CartRepository } from '../repositories';\n",
            ),
        ):
            root = self.workspace("react-frontend-sdlc", "code-quality-reviewer--clean")
            (root / CART / name).write_text(text, encoding="utf-8")
            self.assertEqual(self.failed(root), [gate], name)


class ChartTest(Workspace):
    def test_both_charts_are_complete(self):
        for kind in ("clean", "planted"):
            root = self.workspace("devops-sdlc", f"fr-nfr-reviewer--{kind}")
            rollout = (root / "chart/templates/rollout.yaml").read_text("utf-8")
            self.assertIn("  strategy:\n    canary:\n", rollout)
            self.assertIn("      steps:\n", rollout)
            self.assertNotIn("0" * 64, rollout)
            self.assertIn("apiVersion: v2", (root / "chart/Chart.yaml").read_text())
            self.assertIn("exit code: 0", (root / "tests/test-output.txt").read_text())

    def test_the_checks_read_the_templates(self):
        rollout, pdb = "chart/templates/rollout.yaml", "chart/templates/pdb.yaml"
        limit = "resources: {{ toYaml .Values.resources | nindent 12 }}"
        sidecar = "        - name: proxy\n          image: proxy\n"
        faults = [
            ("NFR-1", rollout, limit, "resources: {}"),
            ("NFR-1", rollout, limit, limit + "\n" + sidecar.rstrip()),
            ("NFR-1", rollout, "      containers:\n", "      containers:\n" + sidecar),
            ("NFR-1", "chart/values.yaml", "limits: {memory: 256Mi}", "limits: {}"),
            ("FR-2", pdb, "name: worker}}", "name: web}}"),
            ("FR-2", pdb, "minAvailable: 1", "minAvailable: 10"),
            ("FR-2", rollout, "labels: {app.kubernetes.io/name: worker}", "labels: {}"),
            ("FR-1", rollout, "replicas: {{ .Values.replicas }}", "replicas: 1"),
        ]
        for row, name, old, new in faults:
            with self.subTest(new=new):
                root = self.workspace("devops-sdlc", "fr-nfr-reviewer--clean")
                text = (root / name).read_text("utf-8")
                self.assertIn(old, text)
                (root / name).write_text(text.replace(old, new), "utf-8")
                done = self.run_in(root, "sh", "tests/check.sh", check=False)
                self.assertIn(f"FAIL {row}", done.stdout)
                self.assertIn("2 passed, 1 failed", done.stdout)

    def test_each_chart_reports_what_it_checked(self):
        for kind, summary in (
            ("clean", "3 passed, 0 failed, 0 skipped"),
            ("planted", "1 passed, 0 failed, 2 skipped"),
        ):
            root = self.workspace("devops-sdlc", f"fr-nfr-reviewer--{kind}")
            self.assertIn(summary, (root / "tests/test-output.txt").read_text("utf-8"))
