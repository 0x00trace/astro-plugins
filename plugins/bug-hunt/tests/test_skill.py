"""Checks on what Claude Code acts on in the skill and its agent: frontmatter, allowed-tools, the
agent's tools, and the numbers the map script defines. What the skill tells Claude to do is checked
by running it, with the cases in evals/."""

import json
import re
import sys
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
SKILL = PLUGIN / "skills" / "hunt" / "SKILL.md"
HUNTER = PLUGIN / "agents" / "hunter.md"
sys.path.insert(0, str(SKILL.parent / "scripts"))
import inventory

# A gh pr view that sends what it names to another host, opens a browser at a URL that holds it,
# or runs jq or a template, which read the environment, such as GH_TOKEN (#263).
LEAKY_PR_VIEWS = [
    "gh pr view 1 --json title --jq env",
    "gh pr view 1 --json title --jq '$ENV.GH_TOKEN'",
    "gh pr view 1 --json title --template '{{.title}}'",
    "gh pr view 1 --web",
    "gh pr view 1 -w",
    "gh pr view -R example.invalid/o/r 1",
    "gh pr view https://example.invalid/o/r/pull/1",
    "gh pr view --json number --jq env",
    "gh pr view --json number --web",
]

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
        self.hunter_front, _ = split(HUNTER)

    def section(self, start, end):
        begin = self.body.index(start)
        return self.body[begin : self.body.index(end, begin)]

    def test_each_script_rule_also_approves_the_path_as_code_mode_quotes_it(self):
        # In Code Mode, a path spliced into the REPL's $ from a variable runs as
        # python3 '/…/inventory.py', which the rule with the bare path doesn't match, so the skill
        # stops for a permission prompt. The bare rules stay, for sessions without Code Mode.
        rules = re.findall(
            r"Bash\(python3 (\$\{CLAUDE_SKILL_DIR\}/scripts/[\w.]+)((?: \*)?)\)",
            self.allowed,
        )
        self.assertEqual(
            rules,
            [
                ("${CLAUDE_SKILL_DIR}/scripts/inventory.py", ""),
                ("${CLAUDE_SKILL_DIR}/scripts/inventory.py", " *"),
            ],
        )
        for script, rest in rules:
            self.assertIn(f"Bash(python3 '{script}'{rest})", self.allowed)

    def test_the_description_fits_the_skill_listing(self):
        # Claude Code cuts a skill's description at 1,536 characters in the listing.
        self.assertLess(len(self.front["description"]), 1536)
        self.assertEqual(self.front["name"], SKILL.parent.name)

    def test_every_git_and_gh_command_it_runs_is_pre_approved(self):
        # An unapproved command stops the skill for a permission prompt, or fails under -p.
        # Claude Code runs git log, diff, show and branch --show-current without a prompt, and asks
        # before one that writes a file or changes a branch, so no rule approves them (#264, #312).
        runs = set(re.findall(r"`(git [a-z-]+)", self.body)) | set(
            re.findall(r"^(git [a-z-]+)", self.body, re.MULTILINE)
        )
        forbidden = {
            "git checkout",
            "git restore",
            "git reset",
            "git stash",
            "git clean",
        }
        self.assertEqual(
            runs - forbidden,
            {
                "git rev-parse",
                "git status",
                "git branch",
                "git ls-files",
                "git merge-base",
            },
        )
        for command in runs - forbidden - {"git branch"}:
            self.assertIn(f"Bash({command} *)", self.allowed)
        # A gh command is approved only as the skill runs it, whole, so a flag added to it, such
        # as --jq, --web or -R, asks first (#263).
        self.assertEqual(
            set(re.findall(r"`(gh [^`]*)`", self.body)), {"gh pr view --json number"}
        )
        self.assertIn("Bash(gh pr view --json number)", self.allowed)
        self.assertNotIn("Bash(gh pr view *)", self.allowed)
        for command in ("git log", "git diff", "git show", "git branch"):
            self.assertNotIn(f"Bash({command} *)", self.allowed)

    def test_commands_that_lose_uncommitted_work_are_never_pre_approved(self):
        for command in ("checkout", "restore", "reset", "stash", "clean"):
            self.assertNotIn(f"git {command}", self.allowed)

    def test_no_rule_approves_a_git_command_that_writes_a_file_or_changes_a_branch(
        self,
    ):
        for command in WRITING_GIT:
            with self.subTest(command=command):
                self.assertFalse(claude_code_approves(self.allowed, command))

    def test_the_map_script_is_pre_approved_with_and_without_paths(self):
        run = "python3 ${CLAUDE_SKILL_DIR}/scripts/inventory.py"
        self.assertIn(run, self.body)
        self.assertIn(f"Bash({run})", self.allowed)
        self.assertIn(f"Bash({run} *)", self.allowed)
        self.assertTrue((SKILL.parent / "scripts" / "inventory.py").is_file())

    def test_no_gh_pr_view_that_leaves_github_com_or_reads_the_environment_is_approved(
        self,
    ):
        # The skill's allowed-tools approve a command that matches them in the turn it was invoked
        # in, whatever its arguments. Claude loads the skill on its own after a change, so text it
        # read, such as a PR body, could steer it to one of these in that turn (#263).
        for command in LEAKY_PR_VIEWS:
            with self.subTest(command=command):
                self.assertFalse(claude_code_approves(self.allowed, command))

    def test_claude_code_approves_as_the_rules_say(self):
        allowed = "Bash(git log *), Bash(gh pr view --json number)"
        for command, approved in (
            ("git log", True),
            ("git log --oneline", True),
            ("git logx", False),
            ("gh pr view --json number", True),
            ("gh pr view --json number --web", False),
            ("gh pr view 1 --json number", False),
        ):
            with self.subTest(command=command):
                self.assertEqual(claude_code_approves(allowed, command), approved)

    def test_the_hunter_it_sends_is_the_plugins_own_agent(self):
        manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())
        agent = f"{manifest['name']}:{self.hunter_front['name']}"
        self.assertEqual(agent, "bug-hunt:hunter")
        self.assertIn(f"`{agent}`", self.section("## 3. Hunt", "## 4."))

    def test_hunters_can_only_read(self):
        # Hunters run side by side in the user's working tree: one that wrote a file could break
        # another's reading or the user's work, and Bash would bring permission prompts.
        tools = {t.strip() for t in self.hunter_front["tools"].split(",")}
        self.assertEqual(tools, {"Read", "Grep", "Glob"})

    def test_the_component_size_is_the_scripts_budget(self):
        budget = f"{inventory.DEFAULT_BUDGET:,}"
        self.assertIn(budget, self.section("## 2. Map", "## 3."))


if __name__ == "__main__":
    unittest.main()
