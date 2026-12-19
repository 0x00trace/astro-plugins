"""Resolve relative links as they will be installed, independently for both hosts."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Package(unittest.TestCase):
    def test_every_pinned_topic_has_an_installed_adaptation(self):
        source = (ROOT / "UPSTREAM.md").read_text(encoding="utf-8")
        rows = [row for row in source.splitlines() if row.startswith("| [")]
        topics = set()
        for row in rows:
            upstream, local = re.findall(r"\]\(([^)]+)\)", row)
            topics.add(upstream.rsplit("/", 1)[1])
            path = (ROOT / local).resolve()
            self.assertTrue(path.is_relative_to(ROOT / "references") and path.is_file())
        self.assertEqual(len(topics), 42)
        self.assertEqual(len(rows), len(topics))

    def test_each_host_reaches_all_guides_and_runtime_helpers(self):
        for host in (ROOT, ROOT / "codex"):
            with self.subTest(host=host):
                seen = set()
                todo = [host / "skills/gamecraft/SKILL.md"]
                while todo:
                    path = todo.pop()
                    if path in seen:
                        continue
                    self.assertTrue(path.is_relative_to(ROOT) and path.is_file(), path)
                    seen.add(path)
                    if path.suffix == ".md":
                        for url in re.findall(
                            r"\]\(([^)]+)\)", path.read_text(encoding="utf-8")
                        ):
                            if not url.startswith(("https://", "#")):
                                todo.append((path.parent / url.split("#")[0]).resolve())
                self.assertFalse(set((ROOT / "references").rglob("*.md")) - seen)
                self.assertFalse(set((ROOT / "scripts").glob("*.py")) - seen)


if __name__ == "__main__":
    unittest.main()
