"""Tests for check_manifests.py, run with: python3 -m unittest discover -s .github/scripts"""

import json
import shutil
import tempfile
import unittest
import unittest.mock
from pathlib import Path

import check_manifests

REPO = Path(__file__).resolve().parents[2]
MARKETPLACE = ".claude-plugin/marketplace.json"


class Repo:
    """A copy of this repository's manifests in a temporary folder, to break on purpose."""

    def __init__(self, root):
        self.root = Path(root)
        shutil.copytree(REPO / ".claude-plugin", self.root / ".claude-plugin")
        for manifest in REPO.glob("plugins/*/.*-plugin/plugin.json"):
            target = self.root / manifest.relative_to(REPO)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(manifest, target)

    def index(self, name):
        """Returns where the entry named name is in the copy's marketplace.json."""
        file = self.root / ".claude-plugin" / "marketplace.json"
        entries = json.loads(file.read_text(encoding="utf-8"))["plugins"]
        return next(i for i, p in enumerate(entries) if p["name"] == name)

    def names(self):
        file = self.root / ".claude-plugin" / "marketplace.json"
        return [
            p["name"] for p in json.loads(file.read_text(encoding="utf-8"))["plugins"]
        ]

    def count(self):
        file = self.root / ".claude-plugin" / "marketplace.json"
        return len(json.loads(file.read_text(encoding="utf-8"))["plugins"])

    def add_antigravity(self, name, version):
        """Gives the copy's plugin an Antigravity manifest, which no plugin here has."""
        file = self.root / "plugins" / name / ".antigravity-plugin" / "plugin.json"
        file.parent.mkdir()
        file.write_text(json.dumps({"name": name, "version": version}))

    def edit(self, path, change):
        file = self.root / path
        data = json.loads(file.read_text(encoding="utf-8"))
        change(data)
        file.write_text(json.dumps(data), encoding="utf-8")


class CheckManifests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Repo(tmp.name)

    def test_this_repository_passes(self):
        self.assertEqual(check_manifests.check(REPO), [])

    def test_a_copy_passes(self):
        self.assertEqual(check_manifests.check(self.repo.root), [])

    def test_antigravity_version_that_differs_fails(self):
        self.repo.add_antigravity("gamecraft", "0.0.1")
        [problem] = check_manifests.check(self.repo.root)
        self.assertIn(
            "plugins/gamecraft: .antigravity-plugin/plugin.json has version '0.0.1'",
            problem,
        )

    def test_version_on_a_marketplace_entry_fails(self):
        self.repo.edit(
            ".claude-plugin/marketplace.json",
            lambda m: m["plugins"][0].update(version="1.0.0"),
        )
        [problem] = check_manifests.check(self.repo.root)
        self.assertIn("marketplace.json.plugins[0].version is set", problem)

    def test_version_in_marketplace_metadata_fails(self):
        self.repo.edit(
            ".claude-plugin/marketplace.json",
            lambda m: m.update(metadata={"version": "1.0.0"}),
        )
        [problem] = check_manifests.check(self.repo.root)
        self.assertIn("marketplace.json.metadata.version is set", problem)

    def test_plugin_missing_from_the_marketplace_fails(self):
        self.repo.edit(
            ".claude-plugin/marketplace.json",
            lambda m: m.update(
                plugins=[p for p in m["plugins"] if p["name"] != "drive-terminal"]
            ),
        )
        self.assertEqual(
            check_manifests.check(self.repo.root),
            [".claude-plugin/marketplace.json: doesn't list plugins/drive-terminal"],
        )

    def test_entry_named_unlike_its_plugin_fails(self):
        i = self.repo.index("memory")
        self.edit_entry("memory", lambda p: p.update(name="memories"))
        self.assertEqual(
            check_manifests.check(self.repo.root),
            [
                (
                    f"{MARKETPLACE}: plugins[{i}] is named 'memories', "
                    "but plugins/memory/.claude-plugin/plugin.json names it 'memory'"
                )
            ],
        )

    def test_source_from_another_repository_is_left_alone(self):
        self.repo.edit(
            ".claude-plugin/marketplace.json",
            lambda m: m["plugins"].append(
                {"name": "x", "source": {"source": "github", "repo": "o/x"}}
            ),
        )
        self.assertEqual(check_manifests.check(self.repo.root), [])

    def test_plugin_folder_without_a_manifest_fails(self):
        (self.repo.root / "plugins" / "stray").mkdir()
        self.assertEqual(
            check_manifests.check(self.repo.root),
            ["plugins/stray: has no .claude-plugin/plugin.json"],
        )

    def test_manifest_that_is_not_json_fails(self):
        manifest = self.repo.root / "plugins/drive-terminal/.claude-plugin/plugin.json"
        manifest.write_text("{", encoding="utf-8")
        [problem] = check_manifests.check(self.repo.root)
        self.assertIn(
            "plugins/drive-terminal/.claude-plugin/plugin.json: can't be read as JSON",
            problem,
        )

    def test_manifest_that_is_not_an_object_fails(self):
        manifest = self.repo.root / "plugins/drive-terminal/.claude-plugin/plugin.json"
        manifest.write_text("[]", encoding="utf-8")
        self.assertEqual(
            check_manifests.check(self.repo.root),
            ["plugins/drive-terminal/.claude-plugin/plugin.json: isn't a JSON object"],
        )

    def test_plugins_that_is_not_a_list_fails_with_a_line(self):
        self.repo.edit(
            ".claude-plugin/marketplace.json", lambda m: m.update(plugins=None)
        )
        self.assertEqual(
            check_manifests.check(self.repo.root),
            [".claude-plugin/marketplace.json: plugins isn't a list"],
        )

    def edit_entry(self, name, change):
        def apply(m):
            change(next(p for p in m["plugins"] if p["name"] == name))

        self.repo.edit(".claude-plugin/marketplace.json", apply)

    def test_source_outside_plugins_fails(self):
        for source in (
            "./plugins/gone",
            "./other",
            "./plugins/drive-terminal/",
            "./plugins/../drive-terminal",
            "plugins/drive-terminal",
        ):
            with self.subTest(source=source):
                self.setUp()
                i = self.repo.index("drive-terminal")
                self.edit_entry(
                    "drive-terminal", lambda p, s=source: p.update(source=s)
                )
                self.assertEqual(
                    check_manifests.check(self.repo.root),
                    [
                        (
                            f"{MARKETPLACE}: plugins[{i}] has source {source!r}, but this "
                            "repository lists a plugin as ./plugins/<folder>, for a folder in plugins/"
                        ),
                        f"{MARKETPLACE}: doesn't list plugins/drive-terminal",
                    ],
                )

    def test_entry_without_a_source_fails(self):
        i = self.repo.index("drive-terminal")
        self.edit_entry("drive-terminal", lambda p: p.pop("source"))
        self.assertEqual(
            check_manifests.check(self.repo.root),
            [
                f"{MARKETPLACE}: plugins[{i}] has no source",
                f"{MARKETPLACE}: doesn't list plugins/drive-terminal",
            ],
        )

    def test_swapped_sources_fail(self):
        i, j = sorted((self.repo.index("memory"), self.repo.index("drive-terminal")))
        first, second = self.repo.names()[i], self.repo.names()[j]

        def swap(m):
            a, b = m["plugins"][i], m["plugins"][j]
            a["source"], b["source"] = b["source"], a["source"]

        self.repo.edit(".claude-plugin/marketplace.json", swap)
        self.assertEqual(
            check_manifests.check(self.repo.root),
            [
                (
                    f"{MARKETPLACE}: plugins[{i}] is named {first!r}, but "
                    f"plugins/{second}/.claude-plugin/plugin.json names it {second!r}"
                ),
                (
                    f"{MARKETPLACE}: plugins[{j}] is named {second!r}, but "
                    f"plugins/{first}/.claude-plugin/plugin.json names it {first!r}"
                ),
            ],
        )

    def test_two_entries_with_one_source_fail(self):
        j = self.repo.index("drive-terminal")
        self.edit_entry("drive-terminal", lambda p: p.update(source="./plugins/memory"))
        self.assertEqual(
            check_manifests.check(self.repo.root),
            [
                f"{MARKETPLACE}: plugins[{j}] repeats the source './plugins/memory'",
                (
                    f"{MARKETPLACE}: plugins[{j}] is named 'drive-terminal', but "
                    "plugins/memory/.claude-plugin/plugin.json names it 'memory'"
                ),
                f"{MARKETPLACE}: doesn't list plugins/drive-terminal",
            ],
        )

    def test_two_entries_with_one_name_fail(self):
        j = self.repo.index("drive-terminal")
        self.edit_entry("drive-terminal", lambda p: p.update(name="memory"))
        self.assertEqual(
            check_manifests.check(self.repo.root),
            [
                f"{MARKETPLACE}: plugins[{j}] repeats the name 'memory'",
                (
                    f"{MARKETPLACE}: plugins[{j}] is named 'memory', but "
                    "plugins/drive-terminal/.claude-plugin/plugin.json names it 'drive-terminal'"
                ),
            ],
        )

    def test_source_of_the_wrong_type_fails(self):
        i = self.repo.index("drive-terminal")
        self.edit_entry(
            "drive-terminal", lambda p: p.update(source=["./plugins/drive-terminal"])
        )
        self.assertEqual(
            check_manifests.check(self.repo.root),
            [
                f"{MARKETPLACE}: plugins[{i}] has a source that is neither a path nor an object",
                f"{MARKETPLACE}: doesn't list plugins/drive-terminal",
            ],
        )

    def test_folder_that_shares_a_plugin_name_is_still_unlisted(self):
        shutil.copytree(
            self.repo.root / "plugins/drive-terminal",
            self.repo.root / "plugins/drive-terminal2",
        )
        self.assertEqual(
            check_manifests.check(self.repo.root),
            [f"{MARKETPLACE}: doesn't list plugins/drive-terminal2"],
        )

    def test_entries_without_a_string_name_fail_with_a_line(self):
        for names in ([["x"], ["x"]], [None, None]):
            with self.subTest(names=names):
                self.setUp()
                n = self.repo.count()
                self.repo.edit(
                    ".claude-plugin/marketplace.json",
                    lambda m, names=names: m["plugins"].extend(
                        {"name": x, "source": {"source": "github", "repo": "o/x"}}
                        for x in names
                    ),
                )
                self.assertEqual(
                    check_manifests.check(self.repo.root),
                    [
                        f"{MARKETPLACE}: plugins[{n}] has no name",
                        f"{MARKETPLACE}: plugins[{n + 1}] has no name",
                    ],
                )

    def test_entry_that_is_not_an_object_fails(self):
        n = self.repo.count()
        self.repo.edit(
            ".claude-plugin/marketplace.json", lambda m: m["plugins"].append("x")
        )
        self.assertEqual(
            check_manifests.check(self.repo.root),
            [f"{MARKETPLACE}: plugins[{n}] isn't a JSON object"],
        )

    def test_plugin_listed_twice_fails(self):
        n = self.repo.count()
        self.repo.edit(
            ".claude-plugin/marketplace.json",
            lambda m: m["plugins"].append(
                next(p for p in m["plugins"] if p["name"] == "drive-terminal")
            ),
        )
        self.assertEqual(
            check_manifests.check(self.repo.root),
            [f"{MARKETPLACE}: plugins[{n}] repeats the name 'drive-terminal'"],
        )

    def test_repository_without_a_plugins_folder_fails_with_a_line(self):
        with tempfile.TemporaryDirectory() as empty:
            problems = check_manifests.check(Path(empty))
        self.assertEqual(problems[0], "plugins: isn't a folder")
        self.assertIn(
            ".claude-plugin/marketplace.json: can't be read as JSON", problems[1]
        )
        self.assertEqual(len(problems), 2)

    def test_main_exits_1_and_prints_each_problem(self):
        self.repo.add_antigravity("gamecraft", "0.0.1")
        with unittest.mock.patch("builtins.print") as printed:
            self.assertEqual(check_manifests.main(["x", str(self.repo.root)]), 1)
        self.assertEqual(printed.call_count, 1)


if __name__ == "__main__":
    unittest.main()
