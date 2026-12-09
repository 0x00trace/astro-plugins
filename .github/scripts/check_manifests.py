"""Checks what claude plugin validate doesn't: the manifest rules in REVIEW.md.

- A plugin's .antigravity-plugin/plugin.json, when it has one, gives the same version as its
  .claude-plugin/plugin.json.
- .claude-plugin/marketplace.json has no version: installs take each plugin's version from its
  own plugin.json.
- .claude-plugin/marketplace.json lists each folder in plugins/ once, as ./plugins/<folder>, under
  the name in that folder's plugin.json. claude plugin validate doesn't check where a source
  points, and this repository uses only that form, so the check doesn't follow Claude Code's
  other forms (bare names, metadata.pluginRoot).

Usage: python3 .github/scripts/check_manifests.py [REPO]

Prints one line for each problem and exits 1 if there is any. Runs on Python 3.11 with only the
standard library, like the plugins' own scripts.
"""

import json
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

    Returns the set of folder names, and {folder: the name in its plugin.json} for the folders
    whose plugin.json could be read.
    """
    folders, names = set(), {}
    if not (repo / "plugins").is_dir():
        problems.append("plugins: isn't a folder")
        return folders, names
    for folder in sorted(p for p in (repo / "plugins").iterdir() if p.is_dir()):
        folders.add(folder.name)
        manifest = folder / ".claude-plugin" / "plugin.json"
        if not manifest.is_file():
            problems.append(f"plugins/{folder.name}: has no .claude-plugin/plugin.json")
            continue
        plugin = load(manifest, repo, problems)
        if plugin is None:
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
    return folders, names


def check_marketplace(repo, folders, names, problems):
    marketplace = load(repo / MARKETPLACE, repo, problems)
    if marketplace is None:
        return
    for where in version_keys(marketplace, "marketplace.json"):
        problems.append(
            f"{MARKETPLACE}: {where} is set, but installs take each plugin's version from "
            "its own plugin.json"
        )
    entries = marketplace.get("plugins", [])
    if not isinstance(entries, list):
        problems.append(f"{MARKETPLACE}: plugins isn't a list")
        return
    seen_names, seen_folders = set(), set()
    for i, entry in enumerate(entries):
        where = f"{MARKETPLACE}: plugins[{i}]"
        if not isinstance(entry, dict):
            problems.append(f"{where} isn't a JSON object")
            continue
        name, source = entry.get("name"), entry.get("source")
        if not isinstance(name, str):
            problems.append(f"{where} has no name")
            continue
        repeated = name in seen_names
        if repeated:
            problems.append(f"{where} repeats the name {name!r}")
        seen_names.add(name)
        if isinstance(source, dict):
            continue  # a plugin from another repository or URL
        if not isinstance(source, str):
            problems.append(
                f"{where} has no source"
                if "source" not in entry
                else f"{where} has a source that is neither a path nor an object"
            )
            continue
        folder = source.removeprefix("./plugins/")
        if folder == source or "/" in folder or folder not in folders:
            problems.append(
                f"{where} has source {source!r}, but this repository lists a plugin as "
                "./plugins/<folder>, for a folder in plugins/"
            )
            continue
        if folder in seen_folders and not repeated:
            problems.append(f"{where} repeats the source {source!r}")
        seen_folders.add(folder)
        if folder in names and names[folder] != name:
            problems.append(
                f"{where} is named {name!r}, but plugins/{folder}/.claude-plugin/plugin.json "
                f"names it {names[folder]!r}"
            )
    for folder in sorted(names.keys() - seen_folders):
        problems.append(f"{MARKETPLACE}: doesn't list plugins/{folder}")


def check(repo):
    """Returns the problems found in the repository at repo, one line each."""
    problems = []
    folders, names = check_plugins(repo, problems)
    check_marketplace(repo, folders, names, problems)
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
