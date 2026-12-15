"""Checks on what Claude Code acts on in the init skill's frontmatter."""

import re
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills" / "init" / "SKILL.md"


# A git command that writes a file with --output, or deletes, moves or makes a branch. Claude Code
# runs git's plain reads without a prompt and asks before these, unless a skill's broad rule, such
# as Bash(git log *), approves them in the skill's own turn (#264, #312).
WRITING_GIT = [
    "git log -1 --output=/tmp/x",
    "git log --output=/tmp/x -1",
    "git diff --output=/tmp/x HEAD~1",
    "git show --output=/tmp/x HEAD",
    "git branch -D main",
    "git branch -d main",
    "git branch -f main HEAD~1",
    "git branch -M main",
    "git branch -c main",
    "git branch new",
]


def claude_code_approves(allowed, command):
    """Whether a Bash rule in allowed-tools approves command, as Claude Code matches one:
    Bash(PREFIX *) approves PREFIX alone or followed by a space and anything, and Bash(COMMAND)
    approves only that command."""
    for rule in re.findall(r"Bash\(([^)]*)\)", allowed):
        if rule.endswith(" *"):
            if command == rule[:-2] or command.startswith(rule[:-1]):
                return True
        elif command == rule:
            return True
    return False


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

    def test_no_rule_approves_a_git_command_that_writes_a_file_or_changes_a_branch(
        self,
    ):
        for command in WRITING_GIT:
            with self.subTest(command=command):
                self.assertFalse(claude_code_approves(self.allowed, command))

    def test_every_check_py_it_runs_is_pre_approved(self):
        # An unapproved run stops the skill for a permission prompt, or fails under -p.
        runs = re.findall(r"^python3 '?(\S+?check\.py)'?", self.body, re.MULTILINE)
        self.assertTrue(runs)
        for script in set(runs):
            self.assertIn(f"Bash(python3 {script} *)", self.allowed)


if __name__ == "__main__":
    unittest.main()
