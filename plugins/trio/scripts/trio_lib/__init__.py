"""trio: lets Claude Code, Codex and Antigravity hand each other work and talk on a shared board."""

import json
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent.parent


def version() -> str:
    try:
        return json.loads((PLUGIN_ROOT / ".claude-plugin" / "plugin.json").read_text())[
            "version"
        ]
    except (OSError, ValueError, KeyError):
        return "0"
