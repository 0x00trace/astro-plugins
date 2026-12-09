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
import os
import sys
from pathlib import Path

MARKETPLACE = ".claude-plugin/marketplace.json"


def load(path, repo, problems):
    """Returns the JSON object in path, or None after adding a problem when there isn't one."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        problems.append(f"{path.relative_to(repo)}: can't be read as JSON: {e}")
        return None
    if not isinstance(data, dict):
        problems.append(f"{path.relative_to(repo)}: isn't a JSON object")
        return None
    return data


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
    """Checks each folder in plugins/.

    Returns {folder: the name in its plugin.json}, and the set of folders whose plugin.json
    is missing or broken, which already have a problem of their own.
    """
    names, broken = {}, set()
    if not (repo / "plugins").is_dir():
        problems.append("plugins: isn't a folder")
        return names, broken
    for folder in sorted(p for p in (repo / "plugins").iterdir() if p.is_dir()):
        if folder.is_symlink():
            problems.append(
                f"plugins/{folder.name}: is a symbolic link, and Claude Code won't install from one"
            )
            broken.add(folder.name)
            continue
        manifest = folder / ".claude-plugin" / "plugin.json"
        if not manifest.is_file():
            problems.append(f"plugins/{folder.name}: has no .claude-plugin/plugin.json")
            broken.add(folder.name)
            continue
        plugin = load(manifest, repo, problems)
        if plugin is None:
            broken.add(folder.name)
            continue
        names[folder.name] = plugin.get("name")
        antigravity = folder / ".antigravity-plugin" / "plugin.json"
        if not antigravity.is_file():
            continue
        other = load(antigravity, repo, problems)
        if other is not None and other.get("version") != plugin.get("version"):
            problems.append(
                f"plugins/{folder.name}: .antigravity-plugin/plugin.json has version "
                f"{other.get('version')!r}, but .claude-plugin/plugin.json has "
                f"{plugin.get('version')!r}"
            )
    return names, broken


def check_marketplace(repo, names, broken, problems):
    marketplace = load(repo / MARKETPLACE, repo, problems)
    if marketplace is None:
        return
    for where in version_keys(marketplace, "marketplace.json"):
        problems.append(
            f"{MARKETPLACE}: {where} is set, but installs take each plugin's version from "
            "its own plugin.json"
        )
    metadata = marketplace.get("metadata")
    root = metadata.get("pluginRoot") if isinstance(metadata, dict) else None
    if root is not None and not isinstance(root, str):
        problems.append(f"{MARKETPLACE}: metadata.pluginRoot isn't a string")
        root = None
    entries = marketplace.get("plugins", [])
    if not isinstance(entries, list):
        problems.append(f"{MARKETPLACE}: plugins isn't a list")
        return
    plugins = os.path.normpath(repo / "plugins")
    listed = set()
    for i, entry in enumerate(entries):
        source = entry.get("source") if isinstance(entry, dict) else None
        if not isinstance(source, str):
            continue  # a plugin from another repository or URL
        # As Claude Code reads them: a "./" source from the marketplace's root, and a bare
        # name from metadata.pluginRoot, which a bare name needs.
        if source.startswith("./"):
            path = os.path.normpath(repo / source)
        elif root is not None:
            path = os.path.normpath(repo / root / source)
        else:
            problems.append(
                f"{MARKETPLACE}: plugins[{i}] has source {source!r}, a bare name, but sets "
                "no metadata.pluginRoot"
            )
            continue
        folder = os.path.basename(path)
        if os.path.dirname(path) != plugins or folder not in names.keys() | broken:
            problems.append(
                f"{MARKETPLACE}: plugins[{i}] has source {source!r}, which isn't a plugin "
                "folder in plugins/"
            )
            continue
        listed.add(folder)
        if folder in names and entry.get("name") != names[folder]:
            problems.append(
                f"{MARKETPLACE}: plugins[{i}] is named {entry.get('name')!r}, but "
                f"plugins/{folder}/.claude-plugin/plugin.json names it {names[folder]!r}"
            )
    for folder in sorted(names.keys() - listed):
        problems.append(f"{MARKETPLACE}: doesn't list plugins/{folder}")


def check(repo):
    """Returns the problems found in the repository at repo, one line each."""
    problems = []
    names, broken = check_plugins(repo, problems)
    check_marketplace(repo, names, broken, problems)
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
