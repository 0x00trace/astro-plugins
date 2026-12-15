"""Tests for the check_ci_gate.py the plugin ships, which the gate pull request init offers adds to a
repo's .github/scripts/."""

import contextlib
import io
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_ci_gate

WORKFLOW = """name: CI
on:
  pull_request:

jobs:
  python:
    name: Python ${{ matrix.python }}
    runs-on: ubuntu-latest
    steps:
      - run: echo "needs: [this isn't a job's needs]"  # a comment
  ruff:
    name: Ruff
    runs-on: ubuntu-latest
    steps:
      - run: ruff check .
  ci-passed:
    name: CI passed
    if: ${{ always() }}
    needs: [python, ruff]
    runs-on: ubuntu-latest
    steps:
      - if: ${{ contains(needs.*.result, 'failure') }}
        run: exit 1
"""


def run(text):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "ci.yml"
        path.write_text(text, encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = check_ci_gate.main([str(path)])
    return code, out.getvalue()


class CheckCiGate(unittest.TestCase):
    def test_init_s_gate_job_needs_every_job_and_runs_this_check(self):
        # The yaml the init skill and the README give, with the jobs it names.
        plugin = Path(__file__).resolve().parents[1]
        for doc in (plugin / "skills" / "init" / "SKILL.md", plugin / "README.md"):
            with self.subTest(doc.name):
                text = doc.read_text(encoding="utf-8")
                gate = re.search(r"```yaml\n(  ci-passed:\n.*?)```", text, re.DOTALL)[1]
                self.assertIn(
                    "run: python3 .github/scripts/check_ci_gate.py .github/workflows/ci.yml",
                    gate,
                )
                jobs = "".join(
                    f"  {job}:\n    runs-on: ubuntu-latest\n"
                    for job in ("lint", "test")
                )
                workflow = f"on:\n  pull_request:\njobs:\n{jobs}{gate}"
                self.assertEqual(run(workflow), (0, ""))
                code, out = run(workflow.replace("[lint, test]", "[lint]"))
                self.assertEqual(code, 1)
                self.assertIn("doesn't need test.", out)

    def test_passes_when_the_gate_needs_every_job(self):
        self.assertEqual(run(WORKFLOW), (0, ""))

    def test_names_a_job_left_out_of_a_flow_list(self):
        text = WORKFLOW.replace("needs: [python, ruff]", "needs: [python]")
        code, out = run(text)
        self.assertEqual(code, 1)
        self.assertEqual(
            out,
            "ci.yml: The CI passed job (ci-passed) doesn't need ruff. Add it to its needs, or a "
            "pull request can merge while it fails.\n",
        )

    def test_names_a_new_job_left_out_of_a_block_list(self):
        text = (
            WORKFLOW.replace(
                "    needs: [python, ruff]\n",
                "    needs:\n      - python\n      - 'ruff'\n",
            )
            + "  docs:\n    runs-on: ubuntu-latest\n    steps:\n      - run: make docs\n"
        )
        code, out = run(text)
        self.assertEqual(code, 1)
        self.assertIn("doesn't need docs.", out)

    def test_names_every_job_a_single_need_leaves_out(self):
        code, out = run(WORKFLOW.replace("needs: [python, ruff]", "needs: python"))
        self.assertEqual(code, 1)
        self.assertIn("doesn't need ruff.", out)

    def test_a_gate_with_no_needs_misses_every_job(self):
        code, out = run(WORKFLOW.replace("    needs: [python, ruff]\n", ""))
        self.assertEqual(code, 1)
        self.assertIn("doesn't need python, ruff. Add them", out)

    def test_finds_the_gate_by_a_quoted_name_after_other_keys(self):
        text = WORKFLOW.replace("    name: CI passed\n", "").replace(
            "    if: ${{ always() }}\n",
            '    if: ${{ always() }}\n    name: "CI passed"\n',
        )
        self.assertEqual(run(text), (0, ""))

    def test_names_a_job_written_on_one_line(self):
        text = (
            WORKFLOW + "  docs: {runs-on: ubuntu-latest, steps: [{run: make docs}]}\n"
        )
        code, out = run(text)
        self.assertEqual(code, 1)
        self.assertIn("doesn't need docs.", out)

    def test_names_a_job_with_an_anchor(self):
        text = (
            WORKFLOW + "  docs: &base\n    runs-on: ubuntu-latest\n    needs: [ruff]\n"
        )
        code, out = run(text)
        self.assertEqual(code, 1)
        self.assertIn("doesn't need docs.", out)

    def test_a_job_that_runs_after_the_gate_needn_t_be_in_its_needs(self):
        # Needing it would make a cycle, which GitHub rejects, so no change could fix the check.
        text = (
            WORKFLOW
            + "  deploy:\n    needs: [ci-passed]\n    runs-on: ubuntu-latest\n"
            + "  announce:\n    needs: deploy\n    runs-on: ubuntu-latest\n"
        )
        self.assertEqual(run(text), (0, ""))

    def test_reads_a_flow_list_of_needs_over_several_lines(self):
        text = WORKFLOW.replace(
            "    needs: [python, ruff]\n",
            "    needs: [\n      python,\n      ruff,\n    ]\n",
        )
        self.assertEqual(run(text), (0, ""))
        code, out = run(text.replace("      ruff,\n", ""))
        self.assertEqual(code, 1)
        self.assertIn("doesn't need ruff.", out)

    def test_init_s_check_step_runs_from_the_repo_s_root_with_a_pinned_checkout(self):
        # A workflow's defaults.run.working-directory would move it into a folder, and a tag can
        # be moved to another commit.
        plugin = Path(__file__).resolve().parents[1]
        for doc in (plugin / "skills" / "init" / "SKILL.md", plugin / "README.md"):
            with self.subTest(doc.name):
                text = doc.read_text(encoding="utf-8")
                gate = re.search(r"```yaml\n(  ci-passed:\n.*?)```", text, re.DOTALL)[1]
                self.assertIn("working-directory: ${{ github.workspace }}", gate)
                self.assertRegex(gate, r"uses: actions/checkout@[0-9a-f]{40} # v")

    def test_fails_when_no_job_is_named_ci_passed(self):
        code, out = run(WORKFLOW.replace("name: CI passed", "name: Gate"))
        self.assertEqual(code, 1)
        self.assertIn(
            "No job is named CI passed, the check the default branch requires", out
        )


if __name__ == "__main__":
    unittest.main()
