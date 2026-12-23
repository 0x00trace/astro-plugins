"""Suggest Gamecraft guides from one project root. No recursion or game execution."""

import argparse
import json
from pathlib import Path

ENGINES = ("godot", "unity", "unreal", "web")


def detect(root):
    if not root.is_dir():
        raise ValueError("expected a game project directory")
    engines = []
    if (root / "project.godot").is_file():
        engines.append("godot")
    if (root / "ProjectSettings/ProjectVersion.txt").is_file():
        engines.append("unity")
    if any(p.suffix.lower() == ".uproject" and p.is_file() for p in root.iterdir()):
        engines.append("unreal")
    # An HTML shell or a JS toolchain often lives alongside a native project.
    if not engines and (root / "index.html").is_file():
        engines.append("web")
    return engines


def route(root, engine=None, target=None, destination=None):
    candidates = detect(root)
    if not engine and len(candidates) == 1:
        engine = candidates[0]
    if destination == "opengame" and target not in (None, "browser"):
        raise ValueError(
            "OpenGame needs a browser export, route native builds separately"
        )
    if target is None and (engine == "web" or destination == "opengame"):
        target = "browser"
    guides = [f"engines/{engine}.md"] if engine else []
    if target:
        guides.append(f"platforms/{target}.md")
    if destination:
        guides.append(f"publishing/{destination}.md")
    return {
        "candidates": candidates,
        "engine": engine,
        "target": target,
        "destination": destination,
        "guides": guides,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="selected game directory")
    parser.add_argument("--engine", choices=ENGINES, help="explicit workflow override")
    parser.add_argument("--target", choices=("desktop", "mobile", "browser"))
    parser.add_argument(
        "--destination", choices=("opengame",), help="optional hosting guide only"
    )
    args = parser.parse_args()
    try:
        result = route(**vars(args))
    except (ValueError, OSError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
