"""Checks on what Claude Code acts on in the init skill's frontmatter."""

import re
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills" / "init" / "SKILL.md"


def split(path):
    _, front, body = path.read_text().split("---\n", 2)
    fields = {}
    for line in front.splitlines():
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    return fields, body


class SkillTest(unittest.TestCase):
    def setUp(self):
        self.front, self.body = split(SKILL)
        self.allowed = self.front["allowed-tools"]

    def test_each_script_rule_also_approves_the_path_as_code_mode_quotes_it(self):
        # In Code Mode, a path spliced into the REPL's $ from a variable runs as
        # python3 '/…/check.py', which the rule with the bare path doesn't match, so the skill
        # stops for a permission prompt. The bare rules stay, for sessions without Code Mode.
        rules = re.findall(
            r"Bash\(python3 (\$\{CLAUDE_SKILL_DIR\}/scripts/[\w.]+)((?: \*)?)\)",
            self.allowed,
        )
        self.assertEqual(
            rules,
            [
                ("${CLAUDE_SKILL_DIR}/scripts/check.py", ""),
                ("${CLAUDE_SKILL_DIR}/scripts/check.py", " *"),
            ],
        )
        for script, rest in rules:
            self.assertIn(f"Bash(python3 '{script}'{rest})", self.allowed)

    def test_every_check_py_it_runs_is_pre_approved(self):
        # An unapproved run stops the skill for a permission prompt, or fails under -p.
        runs = re.findall(r"^python3 '?(\S+?check\.py)'?", self.body, re.MULTILINE)
        self.assertTrue(runs)
        for script in set(runs):
            self.assertIn(f"Bash(python3 {script} *)", self.allowed)


if __name__ == "__main__":
    unittest.main()
