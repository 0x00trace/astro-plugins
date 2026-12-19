"""Check the Codex subset and the paths available after each plugin is installed."""

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CATALOG = json.loads((ROOT / ".agents/plugins/marketplace.json").read_text())
PLUGINS = ROOT / "plugins"


class CodexMarketplace(unittest.TestCase):
    def test_list_each_codex_package_once(self):
        names = [p.parents[1].name for p in PLUGINS.glob("*/.codex-plugin/plugin.json")]
        self.assertEqual(CATALOG["name"], "astro-plugins")
        self.assertCountEqual([entry["name"] for entry in CATALOG["plugins"]], names)
        self.assertTrue(
            {"brainstorm", "bug-hunt", "drive-terminal", "github-tracking"}
            <= set(names)
        )
        for entry in CATALOG["plugins"]:
            name = entry["name"]
            self.assertEqual(
                entry["source"], {"source": "local", "path": f"./plugins/{name}"}
            )
            self.assertNotIn("version", entry)

    def test_packages_match_claude_and_resolve_installed_links(self):
        for entry in CATALOG["plugins"]:
            with self.subTest(plugin=entry["name"]):
                root = ROOT / entry["source"]["path"]
                manifest = json.loads((root / ".codex-plugin/plugin.json").read_text())
                claude = json.loads((root / ".claude-plugin/plugin.json").read_text())
                self.assertEqual(manifest["name"], entry["name"])
                self.assertEqual(manifest["version"], claude["version"])
                skills = root / manifest["skills"]
                self.assertEqual(skills, root / "codex/skills")
                files = list(skills.glob("*/SKILL.md"))
                self.assertTrue(files)
                for skill in files:
                    text = skill.read_text(encoding="utf-8")
                    self.assertTrue(
                        text.startswith(f"---\nname: {skill.parent.name}\n")
                    )
                    self.assertNotIn("CLAUDE_PLUGIN_ROOT", text)
                    self.assertNotIn("CLAUDE_SKILL_DIR", text)
                    for link in re.findall(r"\]\((\.{1,2}/[^)]+)\)", text):
                        target = (skill.parent / link).resolve()
                        self.assertTrue(
                            target.is_relative_to(root) and target.is_file(), target
                        )

    def test_tracking_skills_and_hooks_are_host_specific(self):
        root = PLUGINS / "github-tracking"
        manifest = json.loads((root / ".codex-plugin/plugin.json").read_text())
        self.assertEqual(manifest["hooks"], "./codex/hooks.json")
        self.assertCountEqual(
            [p.parent.name for p in (root / manifest["skills"]).glob("*/SKILL.md")],
            [p.parent.name for p in (root / "skills").glob("*/SKILL.md")],
        )

    def test_shared_plugin_readmes_show_the_installed_commands(self):
        for entry in CATALOG["plugins"]:
            name = entry["name"]
            root = ROOT / entry["source"]["path"]
            readme = (root / "README.md").read_text(encoding="utf-8")
            for prefix, folder in (("$", "codex/skills"), ("/", "skills")):
                with self.subTest(plugin=name, folder=folder):
                    installed = {
                        p.parent.name for p in (root / folder).glob("*/SKILL.md")
                    }
                    command = re.escape(f"{prefix}{name}:")
                    documented = set(re.findall(rf"{command}([\w-]+)", readme))
                    self.assertEqual(documented, installed)

    def test_overview_lists_codex_plugins_and_links_release_rules(self):
        overview = (ROOT / "README.md").read_text(encoding="utf-8")
        examples = re.findall(r"\$([\w-]+):([\w-]+)", overview)
        self.assertEqual(
            {name for name, _ in examples}, {p["name"] for p in CATALOG["plugins"]}
        )
        for name, skill in examples:
            self.assertTrue(
                (PLUGINS / name / "codex/skills" / skill / "SKILL.md").is_file()
            )
        # The same release instructions cover all supported client manifests.
        links = re.findall(r"\]\(([^)]+)\)", overview)
        self.assertIn("AGENTS.md#releasing", links)


if __name__ == "__main__":
    unittest.main()
