import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
ROUTE = PLUGIN / "skills/gamecraft/scripts/route.py"


class RouteTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="game project ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def project(self, *files):
        for name in files:
            marker = self.root / name
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.touch()

    def route(self, *args):
        raw = subprocess.check_output([sys.executable, ROUTE, self.root, *args])
        result = json.loads(raw)
        for guide in result["guides"]:
            self.assertTrue(
                (PLUGIN / "skills/gamecraft/references" / guide).is_file(), guide
            )
        return result

    def test_engine_markers(self):
        for marker, name in [
            ("project.godot", "godot"),
            ("Game.uproject", "unreal"),
            ("index.html", "web"),
        ]:
            with self.subTest(marker=marker):
                self.project(marker)
                r = self.route()
                self.assertEqual(r["engine"], name)
                self.assertIn(f"engines/{name}.md", r["guides"])
                (self.root / marker).unlink()

    def test_hybrid(self):
        self.project(
            "ProjectSettings/ProjectVersion.txt", "index.html", "opengame.json"
        )
        self.assertIsNone(self.route()["target"])
        for target in ("desktop", "mobile", "browser"):
            r = self.route("--target", target)
            self.assertEqual((r["engine"], r["target"]), ("unity", target))

            self.assertEqual(
                r["guides"], ["engines/unity.md", f"platforms/{target}.md"]
            )
            self.assertIsNone(r["destination"])

    def test_open_game_is_explicit_and_keeps_the_source_engine(self):
        self.project("project.godot")
        result = self.route("--destination", "opengame")
        self.assertEqual(
            result["guides"],
            ["engines/godot.md", "platforms/browser.md", "publishing/opengame.md"],
        )
        self.assertEqual(result["target"], "browser")

    def test_no_native_publish_route(self):
        for target in ["desktop", "mobile"]:
            result = subprocess.run(
                [
                    sys.executable,
                    ROUTE,
                    self.root,
                    "--target",
                    target,
                    "--destination",
                    "opengame",
                ],
                check=False,
                capture_output=True,
            )
            self.assertEqual(result.returncode, 2)
            self.assertIn(b"browser export", result.stderr)
            self.assertFalse(result.stdout)

    def test_multiple_and_unknown(self):
        self.project("package.json", "nested/project.godot")
        self.assertIsNone(self.route()["engine"])
        self.project("project.godot", "Game.uproject")
        r = self.route()
        self.assertIsNone(r["engine"])
        self.assertCountEqual(r["candidates"], ["godot", "unreal"])
        self.assertEqual(self.route("--engine", "unreal")["engine"], "unreal")

    def test_bad_directory(self):
        p = subprocess.run(
            [sys.executable, ROUTE, self.root / "missing"],
            check=False,
            capture_output=True,
        )
        self.assertEqual(p.returncode, 2)
        self.assertFalse(p.stdout)


if __name__ == "__main__":
    unittest.main()
