"""Checks on what Claude Code acts on in the two skills: allowed-tools, the git commands they run,
and the files they read. What the skills tell Claude to do is checked by running them."""

import re
import unittest
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[1] / "skills"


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


def skill(name):
    _, front, body = (SKILLS / name / "SKILL.md").read_text().split("---\n", 2)
    return front, body


def field(front, key):
    return next(line for line in front.splitlines() if line.startswith(f"{key}:"))


class SkillTest(unittest.TestCase):
    def test_every_git_command_each_runs_is_pre_approved(self):
        # An unapproved run stops the skill for a permission prompt, or fails outright under -p.
        # Claude Code runs git log, diff, show and branch --show-current without a prompt, and asks
        # before one that writes a file or changes a branch, so no rule approves them (#264, #312).
        for name, expected in [
            ("init", {"rev-parse", "log"}),
            ("review", {"rev-parse", "status", "log", "diff"}),
        ]:
            with self.subTest(name):
                front, body = skill(name)
                runs = set(re.findall(r"^git ([a-z-]+)", body, re.MULTILINE))
                runs |= set(re.findall(r"`git ([a-z-]+)", body))
                self.assertEqual(runs, expected)
                allowed = field(front, "allowed-tools")
                for command in runs - {"log", "diff"}:
                    self.assertIn(f"Bash(git {command} *)", allowed)
                for command in ("log", "diff", "show", "branch"):
                    self.assertNotIn(f"Bash(git {command} *)", allowed)

    def test_no_rule_approves_a_git_command_that_writes_a_file_or_changes_a_branch(
        self,
    ):
        for name in ["init", "review"]:
            allowed = field(skill(name)[0], "allowed-tools")
            for command in WRITING_GIT:
                with self.subTest(skill=name, command=command):
                    self.assertFalse(claude_code_approves(allowed, command))

    def test_neither_reads_a_file_beside_it(self):
        # Claude Code asks before the Read tool or cat opens a file outside the project, which an
        # installed plugin always is, so each skill holds what it needs in its own text.
        for name in ["init", "review"]:
            with self.subTest(name):
                self.assertNotIn("CLAUDE_SKILL_DIR", skill(name)[1])

    def test_git_finds_the_root_project_md_from_any_folder(self):
        # A pathspec after -- is read from the current folder, so in a subfolder
        # `git log -1 -- PROJECT.md` prints nothing for a committed PROJECT.md. :/ starts at the root.
        specs = re.findall(r"git (?:log|diff)[^`\n]* -- ([^\s`]+)", skill("review")[1])
        self.assertTrue(specs)
        self.assertEqual(set(specs), {":/PROJECT.md"})


if __name__ == "__main__":
    unittest.main()
