import json
import subprocess
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "skills/gamecraft/scripts/frames.py"


class FrameTests(unittest.TestCase):
    def analyze(self, trace, *flags):
        return subprocess.run(
            [sys.executable, SCRIPT, *flags],
            input=trace,
            text=True,
            check=False,
            capture_output=True,
        )

    def test_nearest_rank_with_planted_hitch(self):
        result = self.analyze("91\n" + "16\n" * 94 + "22\n" * 5, "--budget-ms", "16")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            json.loads(result.stdout),
            {
                "frames": 100,
                "p50_ms": 16,
                "p95_ms": 22,
                "p99_ms": 22,
                "max_ms": 91,
                "budget_ms": 16,
                "over_budget": 6,
            },
        )

    def test_invalid_trace_has_no_summary(self):
        for data in ("", "16\n\n", "16\nNaN", "inf", "0", "-9", "16ms"):
            result = self.analyze(data)
            self.assertEqual(result.returncode, 2)
            self.assertFalse(result.stdout)
        self.assertEqual(self.analyze("16", "--budget-ms", "inf").returncode, 2)


if __name__ == "__main__":
    unittest.main()
