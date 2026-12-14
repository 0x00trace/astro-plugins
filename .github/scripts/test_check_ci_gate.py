"""Tests for check_ci_gate.py, run with: python3 -m unittest discover -s .github/scripts"""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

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
    def test_this_repo_s_ci_needs_every_job(self):
        code, out = run(check_ci_gate.WORKFLOW.read_text(encoding="utf-8"))
        self.assertEqual((code, out), (0, ""))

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

    def test_the_gate_job_runs_this_check_itself(self):
        # Run only in the Python job, the check's failure counts only while the gate needs that
        # job, so taking python out of needs would pass CI with failing Python tests.
        jobs = check_ci_gate.jobs_of(check_ci_gate.WORKFLOW.read_text(encoding="utf-8"))
        gate = next(
            body
            for body in jobs.values()
            if ("name: CI passed" in [line for _, line in body])
        )
        self.assertTrue(any("check_ci_gate.py" in line for _, line in gate))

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

    def test_fails_when_no_job_is_named_ci_passed(self):
        code, out = run(WORKFLOW.replace("name: CI passed", "name: Gate"))
        self.assertEqual(code, 1)
        self.assertIn("No job is named CI passed", out)


if __name__ == "__main__":
    unittest.main()
