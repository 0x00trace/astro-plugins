"""Check who supplies the Unreal automation process exit status."""

import shlex
import unittest
from pathlib import Path


class UnrealCommand(unittest.TestCase):
    def test_exit_status_comes_from_automation(self):
        plugin = Path(__file__).resolve().parents[1]
        guide = plugin / "skills/gamecraft/references/engines/unreal.md"
        example = guide.read_text(encoding="utf-8").split("```sh\n")[1].split("```")[0]
        args = shlex.split(example.replace("\\\n", ""))
        flags = dict(arg[1:].partition("=")[::2] for arg in args if arg.startswith("-"))
        # UE 5.9 Linux forces exit 1 when the log matches TestExit, even on success.
        self.assertNotIn(
            "TestExit", flags, "queue completion forces exit 1 even for a passing test"
        )
        commands = [part.strip() for part in flags["ExecCmds"].split(";")]
        self.assertEqual(commands[0], "Automation RunTests $TEST")
        self.assertIn(commands[-1], ("Quit", "SoftQuit"))
        self.assertEqual(flags["ReportExportPath"], "$OUT")


if __name__ == "__main__":
    unittest.main()
