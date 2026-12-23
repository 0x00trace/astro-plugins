"""Check the documented command boundaries without running game or upload commands."""

import re
import shlex
import unittest
from pathlib import Path

GUIDES = Path(__file__).resolve().parents[1] / "skills/gamecraft/references"


class OpenGamePreflight(unittest.TestCase):
    def setUp(self):
        text = (GUIDES / "publishing/opengame.md").read_text(encoding="utf-8")
        self.preflight = text.split("After an authorized deploy")[0]

    def test_live_preview_excludes_submit_capability(self):
        # Default login has submit and a reviewed update can then publish automatically.
        rules = [s for s in self.preflight.splitlines() if "OPENGAME_TOKEN" in s]
        self.assertTrue(
            rules, "no verified preview credential required before live update"
        )
        rule = rules[0].lower()
        self.assertIn("preview", rule)
        self.assertIn("`deploy` alone", rule)
        self.assertIn("`submit`", rule)
        self.assertIn("stop", rule)

    def test_external_data_changes_require_new_approval(self):
        # A Unity data file may be delivered outside the unchanged boot ZIP.
        fields = set(re.findall(r"`(data\.[\w.]+)`", self.preflight))
        checked = {
            "data.packaging.treeSha256": "same-boot",
            "data.delivery": "unity-assets-v1",
            "data.inputDigest": "approved",
        }
        for key in ("data.inputDigest", "data.delivery"):
            with self.subTest(changed=key):
                updated = {**checked, key: "different"}
                self.assertTrue(
                    any(checked.get(k) != updated.get(k) for k in fields),
                    f"approved fields {fields} miss a change to {key}",
                )

    def test_digest_approval_does_not_allow_an_implicit_rebuild(self):
        # A default deploy may rerun a nondeterministic manifest build.
        rules = [s for s in self.preflight.splitlines() if "--no-build" in s]
        self.assertTrue(
            rules, "no preflight for a deploy that rebuilds after digest approval"
        )
        rule = rules[0].lower()
        self.assertIn("digest", rule)
        self.assertIn("rebuild", rule)
        self.assertIn("stop", rule)
        for snippet in re.findall(r"```sh\n(.*?)```", self.preflight, re.DOTALL):
            for line in snippet.splitlines():
                self.assertNotIn(
                    shlex.split(line)[:2],
                    [["opengame", "deploy"], ["opengame", "publish"]],
                )


if __name__ == "__main__":
    unittest.main()
