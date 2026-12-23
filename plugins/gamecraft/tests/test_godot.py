"""Check where the documented Godot scenario writes evidence."""

import itertools
import shlex
import unittest
from pathlib import Path

GUIDES = Path(__file__).resolve().parents[1] / "skills/gamecraft/references"


class GodotCommand(unittest.TestCase):
    def test_scenario_does_not_overwrite_project_reports(self):
        text = (GUIDES / "engines/godot.md").read_text(encoding="utf-8")
        command = next(
            s for s in text.splitlines() if s.startswith("gdh scenario run ")
        )
        args = shlex.split(command)
        root = Path("/game")
        output = Path("/scratch/new-take")
        flags = dict(itertools.pairwise(args))
        destination = flags.get("--out", "./captures/scenarios")
        actual = root / destination.replace("$OUT", str(output))
        self.assertTrue(
            actual.is_relative_to(output), f"would replace {actual}/results.json"
        )
        self.assertEqual(flags.get("--project"), "$PROJECT")


if __name__ == "__main__":
    unittest.main()
