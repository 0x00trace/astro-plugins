"""Checks on what Claude Code acts on in the skills: frontmatter, allowed-tools, and the board.py and
migrate.py commands they run. What the skills tell Claude to do is checked by running them."""

import contextlib
import io
import re
import sys
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))
import board
import migrate

SKILLS = ["track", "init", "migrate"]
# A rule that pre-approves one of the plugin's scripts.
SCRIPT_RULE = re.compile(
    r"Bash\(python3 (\$\{CLAUDE_PLUGIN_ROOT\}/scripts/\w+\.py)( [^)]*)?\)"
)
BOARD_SKILLS = ["track", "init"]
# The gh commands each board skill runs without a permission prompt. Each only reads.
GH_READS = {
    "track": {"gh issue view", "gh issue list", "gh pr view", "gh pr list"},
    "init": {"gh repo view"},
}


def skill(name):
    _, front, body = (
        (PLUGIN / "skills" / name / "SKILL.md").read_text().split("---\n", 2)
    )
    fields = {}
    for line in front.splitlines():
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    return fields, body


def help_text(main, argv):
    out = io.StringIO()
    with (
        unittest.TestCase().assertRaises(SystemExit) as done,
        contextlib.redirect_stdout(out),
    ):
        main(argv)
    return done.exception.code, out.getvalue()


class EverySkillTest(unittest.TestCase):
    def test_each_is_named_for_its_folder_and_fits_the_skill_listing(self):
        # Claude Code cuts a skill's description at 1,536 characters in the listing.
        for name in SKILLS:
            with self.subTest(name):
                front, _ = skill(name)
                self.assertEqual(front["name"], name)
                self.assertLess(len(front["description"]), 1536)


class QuotedPathTest(unittest.TestCase):
    def test_each_script_rule_also_approves_the_path_as_code_mode_quotes_it(self):
        # In Code Mode, a path spliced into the REPL's $ from a variable runs as
        # python3 '/…/board.py' show, which the rule with the bare path doesn't match, so the
        # skill stops for a permission prompt.
        for name in SKILLS:
            with self.subTest(name):
                allowed = skill(name)[0]["allowed-tools"]
                rules = SCRIPT_RULE.findall(allowed)
                self.assertTrue(rules)
                for script, rest in rules:
                    self.assertIn(f"Bash(python3 '{script}'{rest})", allowed)


class BoardSkillsTest(unittest.TestCase):
    def test_every_board_py_command_each_runs_is_pre_approved(self):
        # An unapproved run stops the skill for a permission prompt, or fails outright under -p.
        for name in BOARD_SKILLS:
            with self.subTest(name):
                front, body = skill(name)
                runs = re.findall(r"python3 (\S+board\.py) ", body)
                self.assertTrue(runs)
                for script in set(runs):
                    self.assertIn(f"Bash(python3 {script} *)", front["allowed-tools"])

    def test_both_run_the_one_board_py_at_the_plugin_root(self):
        # ${CLAUDE_SKILL_DIR} is each skill's own folder, so a script both skills share is reached
        # from ${CLAUDE_PLUGIN_ROOT}, which Claude Code substitutes in a plugin skill's body and
        # allowed-tools alike.
        for name in BOARD_SKILLS:
            with self.subTest(name):
                front, body = skill(name)
                scripts = set(
                    re.findall(
                        r"python3 '?(\S+?board\.py)", front["allowed-tools"] + body
                    )
                )
                self.assertEqual(scripts, {"${CLAUDE_PLUGIN_ROOT}/scripts/board.py"})
        self.assertTrue((PLUGIN / "scripts" / "board.py").is_file())

    def test_every_command_they_name_is_one_board_py_has(self):
        named = {
            name: set(
                re.findall(r"board\.py (?:--\S+ \S+ )*([a-z][a-z-]*)", skill(name)[1])
            )
            for name in BOARD_SKILLS
        }
        self.assertEqual(
            named["track"],
            {"show", "file", "move", "priority", "sub", "update", "close-milestone"},
        )
        self.assertEqual(named["init"], {"show", "views", "move"})
        for command in named["track"] | named["init"]:
            code, _ = help_text(board.main, [command, "--help"])
            self.assertEqual(code, 0, command)

    def test_every_gh_command_each_pre_approves_only_reads(self):
        # Making a board, filing an issue or closing one with gh changes GitHub without board.py's
        # check that the repo is the user's, so the user sees each one asked for. A read changes
        # nothing, and an unapproved one stops the skill for a permission prompt all the same.
        for name, reads in GH_READS.items():
            with self.subTest(name):
                front, body = skill(name)
                approved = set(
                    re.findall(r"Bash\((gh [a-z]+ [a-z]+) \*\)", front["allowed-tools"])
                )
                self.assertEqual(approved, reads)
                for command in approved:
                    self.assertIn(command.split()[2], {"view", "list"}, command)
                named = set(re.findall(r"\bgh [a-z]+ [a-z]+", body))
                named_reads = {c for c in named if c.split()[2] in {"view", "list"}}
                self.assertEqual(named_reads, approved)


class TrackTest(unittest.TestCase):
    def setUp(self):
        self.front, self.body = skill("track")

    def operations(self):
        return re.findall(r"(?:\[|\| )([a-z]+)", self.front["argument-hint"])

    def test_it_pre_approves_board_py_and_gh_reads_only(self):
        # Claude loads track before every change, so approving gh issue create or gh label create
        # here would let it file issues and make labels in any repo. board.py file checks first
        # that the repo is the user's, and refuses one that isn't, even with --not-mine.
        self.assertEqual(
            self.front["allowed-tools"].split(", "),
            [
                "Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/board.py *)",
                "Bash(python3 '${CLAUDE_PLUGIN_ROOT}/scripts/board.py' *)",
            ]
            + [
                f"Bash({command} *)"
                for command in [
                    "gh issue view",
                    "gh issue list",
                    "gh pr view",
                    "gh pr list",
                ]
            ],
        )

    def test_it_places_its_argument_once(self):
        # Without the placeholder, Claude Code appends the argument after the last section.
        self.assertEqual(self.body.count("$ARGUMENTS"), 1)

    def test_every_operation_but_start_is_a_board_py_command(self):
        self.assertEqual(
            self.operations(),
            ["show", "file", "start", "move", "priority", "sub", "update"],
        )
        _, out = help_text(board.main, ["--help"])
        commands = set(re.search(r"\{([a-z,-]+)\}", out).group(1).split(","))
        self.assertLessEqual(set(self.operations()) - {"start"}, commands)

    def test_update_lists_every_pr_merged_since_the_latest_update(self):
        # gh pr list stops at 30 unless given --limit, and GitHub's search at 1000 whatever the
        # limit, so a busy stretch would drop PRs from the update without a word.
        listed = [
            c
            for c in re.findall(r"`(gh pr list [^`]*)`", self.body)
            + re.findall(r"^(gh pr list .*)$", self.body, re.MULTILINE)
            if "merged:>" in c
        ]
        self.assertTrue(listed)
        for command in listed:
            self.assertIn("--state merged", command)
            self.assertGreater(int(re.search(r"--limit (\d+)", command)[1]), 30)
        self.assertRegex(self.body, r"comes back with 1000[^.]*split the range")
        # merged:A..B takes in A, the time of the update that listed the PRs merged then, so
        # each range starts after its time.
        self.assertNotRegex(self.body, r"merged:[^\s`\"]*\.\.")
        self.assertIn("`merged:>TIME merged:<=MIDDLE` and `merged:>MIDDLE`", self.body)
        # The next update starts at the time this one is posted, after its list.
        self.assertRegex(self.body, r"Run the four lists again just before you post")

    def test_it_says_what_the_first_status_update_covers(self):
        self.assertRegex(
            self.body,
            r"first status update on a board[^.]*`No status update yet \(board made TIME\)`"
            r"[^.]*since the board was made",
        )

    def test_it_moves_an_issue_to_the_status_views_adds_when_its_pr_opens(self):
        # The status by the name views gives it, so move finds it on a board views set up.
        _, body = skill("track")
        self.assertIn(
            f"move it to {board.IN_REVIEW[0]} when you open its PR",
            body.replace("\n", " "),
        )
        _, init = skill("init")
        readme = (PLUGIN / "README.md").read_text()
        for text in (init, readme):
            self.assertIn(f"an {board.IN_REVIEW[0]} status", text)

    def test_it_posts_a_status_update_without_being_asked(self):
        fields, body = skill("track")
        at = body.index("## Keep the status update current")
        section = body[at : body.index("\n## ", at + 1)]
        flat = section.replace("\n", " ")
        for said in (
            "without being asked",
            # When: once after the merges asked for, and before ending a stretch of work.
            "after PRs merge",
            "when the user says to merge: once, after the last merge they asked for",
            "before you end a stretch of work that opened or merged PRs",
            # What changed, by the lists it names, and none posted when they're empty.
            # Items the workflows haven't moved yet go to Done first, but not an open issue.
            "`(closed)` or `(merged)`",
            "Leave an open issue it marks `(PR #41 merged)`",
            "run `show` again",
            # Every list is run again before posting, as the next update starts then.
            "Run the four lists again just before you post",
            "when a list comes back with 1000, split the range",
            # How it picks the status.
            "`on-track` unless",
            "`at-risk`",
            "`off-track`",
            # Only in the user's own repos, and not when told not to.
            "In a repo that isn't the user's, post none: `board.py update` refuses one there",
            "CLAUDE.md",
        ):
            self.assertIn(said, flat)
        self.assertNotIn("status updates follow the user's own rules", body)
        # The update operation writes its body by this section, so the two can't differ.
        self.assertIn("write the body as [Keep the status update current]", body)
        # One the user asks for goes out with their status, even when nothing changed.
        self.assertIn(
            "`update` posts with the status the user gave, even when nothing changed",
            body,
        )
        self.assertIn(
            "When no one asked for the update, post nothing if all four", flat
        )
        self.assertIn("When no one gave its status, pick it", flat)
        # The description loads the skill at those times.
        self.assertIn(
            "after PRs merge, before you end a stretch of work", fields["description"]
        )
        # Each list it runs is a gh read the skill pre-approves, from the latest update's time.
        lists = re.findall(r"^gh .*$", section, re.MULTILINE)
        self.assertEqual(len(lists), 4)
        for command in lists:
            self.assertIn(" ".join(command.split()[:3]), GH_READS["track"], command)
            self.assertRegex(
                command, r'--search "(merged|created|closed):>TIME" --limit 1000'
            )
        self.assertIn("closingIssuesReferences", lists[0])

    def test_its_examples_give_the_body_in_single_quotes(self):
        # Claude copies the examples, and the hook approves no double-quoted text with $, a
        # backtick or ! in it, so they show the form it does approve, for every argument.
        readme = (PLUGIN / "README.md").read_text()
        for text in (self.body, readme):
            self.assertNotIn('--body "', text)
            for line in re.findall(
                r"^(?:python3 \S+/)?board\.py .*", text, re.MULTILINE
            ):
                with self.subTest(line=line):
                    self.assertNotIn('"', line.split("#")[0])
        self.assertIn("--body 'BODY'", self.body)
        self.assertIn("--body 'BODY'", readme)

    def test_it_passes_each_body_as_text_with_body(self):
        # board.py reads no file for a body, so the skill gives it as text, in single quotes,
        # the one form the plugin's hook approves in every turn (tests/test_approve.py).
        flat = self.body.replace("\n", " ")
        runs = re.findall(
            r"^python3 \S+/board\.py (?:file|update) .*", self.body, re.MULTILINE
        )
        self.assertTrue(runs)
        for run in runs:
            self.assertIn("--body", run)
        self.assertIn("`board.py` reads no file for it", flat)
        self.assertIn("Give it in single quotes", flat)
        self.assertIn("each `'` in it written as `'\\''`", flat)
        self.assertIn("keep the body in a variable and splice it in", flat)
        self.assertIn("Don't give it in double quotes, a heredoc or `$(…)`", flat)
        self.assertNotIn("END_OF_BODY", flat)
        self.assertNotIn("temp folder", flat)
        for command in ("file", "update"):
            _, out = help_text(board.main, [command, "--help"])
            self.assertIn("--body BODY", out)
        # argparse reads such a body as an option, and the README and help say to use = for it.
        self.assertIn(
            "A body that starts with `-` and has no space goes as `--body='…'`", flat
        )
        _, out = help_text(board.main, ["file", "--help"])
        self.assertIn("goes as --body=TEXT", " ".join(out.split()))

    def test_update_reads_a_file_the_user_names_and_passes_its_text(self):
        row = next(
            line for line in self.body.splitlines() if line.startswith("| `move ITEM")
        )
        self.assertIn(
            "With a FILE the user names, read it and pass its text with `--body`", row
        )

    def test_it_files_no_issue_with_board_py_in_a_repo_that_isn_t_the_user_s(self):
        # board.py file refuses one even with --not-mine, so the skill doesn't send it there.
        at = self.body.index("Add `--not-mine`")
        refusing = self.body[at : self.body.index("\n", at)]
        self.assertNotIn("`file`, `move`", refusing)
        self.assertNotIn("`sub`, `update`", refusing)
        self.assertIn("`file` and `update` refuse one even with it", refusing)

    def test_every_update_status_it_names_is_one_board_py_takes(self):
        named = set(
            re.findall(r"`(on-track|at-risk|off-track|complete|inactive)`", self.body)
        )
        self.assertEqual(named, set(board.UPDATE_STATUSES))


class MigrateTest(unittest.TestCase):
    def setUp(self):
        self.front, self.body = skill("migrate")
        self.allowed = self.front["allowed-tools"]

    def test_scan_and_the_git_reads_are_pre_approved_and_run_is_not(self):
        # run changes GitHub and the repo, so the user approves it at the prompt, after the plan.
        script = "${CLAUDE_PLUGIN_ROOT}/scripts/migrate.py"
        self.assertIn(f"Bash(python3 {script} scan)", self.allowed)
        self.assertIn(f"Bash(python3 {script} scan *)", self.allowed)
        self.assertNotIn(f"Bash(python3 {script} *)", self.allowed)
        self.assertNotIn(f"Bash(python3 '{script}' *)", self.allowed)
        self.assertNotIn(f"{script} run", self.allowed)
        self.assertNotIn(f"{script}' run", self.allowed)
        for command in re.findall(r"`(git (?:log|show)) ", self.body):
            self.assertIn(f"Bash({command} *)", self.allowed)
        self.assertTrue((PLUGIN / "scripts" / "migrate.py").is_file())

    def test_every_command_and_option_it_names_is_one_migrate_py_has(self):
        commands = set(re.findall(r"migrate\.py (scan|run)\b", self.body))
        self.assertEqual(commands, {"scan", "run"})
        options = set(re.findall(r"`(--[a-z]+)", self.body))
        self.assertEqual(options, {"--project", "--prefix"})
        _, out = help_text(migrate.main, ["--help"])
        for option in options:
            self.assertIn(option, out)


if __name__ == "__main__":
    unittest.main()
