"""Tests for check_manifests.py, run with: python3 -m unittest discover -s .github/scripts"""

import json
import shutil
import tempfile
import unittest
import unittest.mock
from pathlib import Path

import check_manifests

REPO = Path(__file__).resolve().parents[2]


class Repo:
    """A copy of this repository's manifests in a temporary folder, to break on purpose."""

    def __init__(self, root):
        self.root = Path(root)
        shutil.copytree(REPO / ".claude-plugin", self.root / ".claude-plugin")
        for manifest in REPO.glob("plugins/*/.*-plugin/plugin.json"):
            target = self.root / manifest.relative_to(REPO)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(manifest, target)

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
        self.repo.edit(
            "plugins/long-run/.antigravity-plugin/plugin.json",
            lambda m: m.update(version="0.0.1"),
        )
        [problem] = check_manifests.check(self.repo.root)
        self.assertIn(
            "plugins/long-run: .antigravity-plugin/plugin.json has version '0.0.1'",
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
                plugins=[p for p in m["plugins"] if p["name"] != "trio"]
            ),
        )
        self.assertEqual(
            check_manifests.check(self.repo.root),
            [".claude-plugin/marketplace.json: doesn't list plugins/trio"],
        )

    def test_source_that_is_not_a_plugin_folder_fails(self):
        self.repo.edit(
            ".claude-plugin/marketplace.json",
            lambda m: m["plugins"].append({"name": "gone", "source": "./plugins/gone"}),
        )
        [problem] = check_manifests.check(self.repo.root)
        self.assertIn(
            "has source './plugins/gone', which isn't a plugin folder", problem
        )

    def test_entry_named_unlike_its_plugin_fails(self):
        def rename(m):
            entry = next(p for p in m["plugins"] if p["source"] == "./plugins/memory")
            entry["name"] = "memories"

        self.repo.edit(".claude-plugin/marketplace.json", rename)
        [problem] = check_manifests.check(self.repo.root)
        self.assertIn("is named 'memories', but plugins/memory", problem)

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
        manifest = self.repo.root / "plugins/trio/.claude-plugin/plugin.json"
        manifest.write_text("{", encoding="utf-8")
        [problem] = check_manifests.check(self.repo.root)
        self.assertIn(
            "plugins/trio/.claude-plugin/plugin.json: can't be read as JSON", problem
        )

    def test_manifest_that_is_not_an_object_fails(self):
        manifest = self.repo.root / "plugins/trio/.claude-plugin/plugin.json"
        manifest.write_text("[]", encoding="utf-8")
        self.assertEqual(
            check_manifests.check(self.repo.root),
            ["plugins/trio/.claude-plugin/plugin.json: isn't a JSON object"],
        )

    def test_sources_are_read_from_the_plugin_root(self):
        def use_plugin_root(m):
            m["metadata"] = {"pluginRoot": "./plugins"}
            for entry in m["plugins"]:
                entry["source"] = entry["source"].removeprefix("./plugins/")

        self.repo.edit(".claude-plugin/marketplace.json", use_plugin_root)
        self.assertEqual(check_manifests.check(self.repo.root), [])

    def test_dot_sources_are_read_from_the_marketplace_root_with_a_plugin_root(self):
        self.repo.edit(
            ".claude-plugin/marketplace.json",
            lambda m: m.update(metadata={"pluginRoot": "./plugins"}),
        )
        self.assertEqual(check_manifests.check(self.repo.root), [])

    def test_dot_source_outside_plugins_fails_with_a_plugin_root(self):
        def point_trio_at_the_root(m):
            m["metadata"] = {"pluginRoot": "./plugins"}
            entry = next(p for p in m["plugins"] if p["name"] == "trio")
            entry["source"] = "./trio"

        self.repo.edit(".claude-plugin/marketplace.json", point_trio_at_the_root)
        problems = check_manifests.check(self.repo.root)
        self.assertIn("has source './trio', which isn't a plugin folder", problems[0])
        self.assertEqual(len(problems), 2)  # and trio is unlisted

    def test_bare_source_without_a_plugin_root_fails(self):
        def bare_trio(m):
            entry = next(p for p in m["plugins"] if p["name"] == "trio")
            entry["source"] = "plugins/trio"

        self.repo.edit(".claude-plugin/marketplace.json", bare_trio)
        problems = check_manifests.check(self.repo.root)
        self.assertIn(
            "has source 'plugins/trio', a bare name, but sets no metadata.pluginRoot",
            problems[0],
        )

    def test_plugin_root_that_is_not_a_string_fails(self):
        self.repo.edit(
            ".claude-plugin/marketplace.json",
            lambda m: m.update(metadata={"pluginRoot": 5}),
        )
        self.assertEqual(
            check_manifests.check(self.repo.root),
            [".claude-plugin/marketplace.json: metadata.pluginRoot isn't a string"],
        )

    def test_plugins_that_is_not_a_list_fails_with_a_line(self):
        self.repo.edit(
            ".claude-plugin/marketplace.json", lambda m: m.update(plugins=None)
        )
        self.assertEqual(
            check_manifests.check(self.repo.root),
            [".claude-plugin/marketplace.json: plugins isn't a list"],
        )

    def test_plugin_folder_that_is_a_symbolic_link_fails(self):
        trio = self.repo.root / "plugins" / "trio"
        trio.rename(self.repo.root / "trio-elsewhere")
        trio.symlink_to(self.repo.root / "trio-elsewhere", target_is_directory=True)
        problems = check_manifests.check(self.repo.root)
        self.assertIn(
            "plugins/trio: is a symbolic link, and Claude Code won't install from one",
            problems,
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
        self.repo.edit(
            "plugins/long-run/.antigravity-plugin/plugin.json",
            lambda m: m.update(version="0.0.1"),
        )
        with unittest.mock.patch("builtins.print") as printed:
            self.assertEqual(check_manifests.main(["x", str(self.repo.root)]), 1)
        self.assertEqual(printed.call_count, 1)


if __name__ == "__main__":
    unittest.main()
