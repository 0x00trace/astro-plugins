"""Tests for the skill's Markdown files: each section that one of them names in quotes exists."""

import re
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills" / "orchestrate"
FILES = ("SKILL.md", "resume.md", "board.md", "author.md", "verifier.md")
# Quoted text that isn't one of these files' sections: the track skill's section, and a message.
OTHERS = {"Errors", "Running in the background as @code-review"}


class Sections(unittest.TestCase):
    def test_each_section_named_exists(self):
        texts = {name: (SKILL / name).read_text(encoding="utf-8") for name in FILES}
        headings = {
            line.lstrip("#").strip()
            for text in texts.values()
            for line in text.splitlines()
            if line.startswith("#")
        }
        for name, text in texts.items():
            for quoted in re.findall(r'"([A-Z][^"\n]{2,60})"', text):
                with self.subTest(file=name, section=quoted):
                    self.assertTrue(quoted in headings or quoted in OTHERS, quoted)


if __name__ == "__main__":
    unittest.main()
