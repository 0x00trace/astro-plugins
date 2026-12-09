"""Checks the plugin manifests for the mistakes that REVIEW.md lists.

- A plugin's .antigravity-plugin/plugin.json, when it has one, gives the same version as its
  .claude-plugin/plugin.json.
- .claude-plugin/marketplace.json has no version: installs take each plugin's version from its
  own plugin.json.
- .claude-plugin/marketplace.json lists every folder in plugins/, each local source it names is a
  plugin folder, and each entry has the name in that folder's plugin.json.

Usage: python3 .github/scripts/check_manifests.py [REPO]

Prints one line for each problem and exits 1 if there is any. Runs on Python 3.11 with only the
standard library, like the plugins' own scripts.
"""

import json
import sys
from pathlib import Path


def load(path, repo, problems):
    """Returns the JSON in path, or None after adding a problem when it can't be read."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        problems.append(f"{path.relative_to(repo)}: can't be read as JSON: {e}")
        return None


def version_keys(value, where):
    """Yields where each "version" key is in a JSON value."""
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "version":
                yield f"{where}.version"
            else:
                yield from version_keys(item, f"{where}.{key}")
    elif isinstance(value, list):
        for i, item in enumerate(value):
            yield from version_keys(item, f"{where}[{i}]")


def check_plugins(repo, problems):
    """Checks each folder in plugins/, and returns {folder: name in its plugin.json}."""
    names = {}
    for folder in sorted(p for p in (repo / "plugins").iterdir() if p.is_dir()):
        manifest = folder / ".claude-plugin" / "plugin.json"
        if not manifest.is_file():
            problems.append(f"plugins/{folder.name}: has no .claude-plugin/plugin.json")
            continue
        plugin = load(manifest, repo, problems)
        if not isinstance(plugin, dict):
            continue
        names[folder.name] = plugin.get("name")
        antigravity = folder / ".antigravity-plugin" / "plugin.json"
        if not antigravity.is_file():
            continue
        other = load(antigravity, repo, problems)
        if isinstance(other, dict) and other.get("version") != plugin.get("version"):
            problems.append(
                f"plugins/{folder.name}: .antigravity-plugin/plugin.json has version "
                f"{other.get('version')!r}, but .claude-plugin/plugin.json has "
                f"{plugin.get('version')!r}"
            )
    return names


def check_marketplace(repo, names, problems):
    marketplace = load(repo / ".claude-plugin" / "marketplace.json", repo, problems)
    if not isinstance(marketplace, dict):
        return
    for where in version_keys(marketplace, "marketplace.json"):
        problems.append(
            f".claude-plugin/marketplace.json: {where} is set, but installs take each "
            "plugin's version from its own plugin.json"
        )
    listed = set()
    for i, entry in enumerate(marketplace.get("plugins", [])):
        source = entry.get("source") if isinstance(entry, dict) else None
        if not isinstance(source, str):
            continue  # a plugin from another repository or URL
        path = (repo / source).resolve()
        if path.parent != (repo / "plugins").resolve() or path.name not in names:
            problems.append(
                f".claude-plugin/marketplace.json: plugins[{i}] has source {source!r}, "
                "which isn't a plugin folder in plugins/"
            )
            continue
        listed.add(path.name)
        if entry.get("name") != names[path.name]:
            problems.append(
                f".claude-plugin/marketplace.json: plugins[{i}] is named {entry.get('name')!r}, "
                f"but plugins/{path.name}/.claude-plugin/plugin.json names it "
                f"{names[path.name]!r}"
            )
    for folder in sorted(set(names) - listed):
        problems.append(
            f".claude-plugin/marketplace.json: doesn't list plugins/{folder}"
        )


def check(repo):
    """Returns the problems found in the repository at repo, one line each."""
    problems = []
    names = check_plugins(repo, problems)
    check_marketplace(repo, names, problems)
    return problems


def main(argv):
    repo = Path(argv[1] if len(argv) > 1 else Path(__file__).resolve().parents[2])
    problems = check(repo)
    for problem in problems:
        print(problem)
    if not problems:
        print("The manifests agree.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
