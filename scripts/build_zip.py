"""Build the installable KiraAI plugin zip.

Usage: python scripts/build_zip.py [--out dist]
"""

from __future__ import annotations

import argparse
import json
import zipfile
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
INCLUDE_ROOT_FILES = (
    "manifest.json",
    "main.py",
    "schema.json",
    "requirements.txt",
    "README.md",
    "CHANGELOG.md",
    "LICENSE",
    "default_lorebook.yaml",
    "logo.png",
)
INCLUDE_DIRS = ("core", "web")
EXCLUDED_PARTS = {".git", "__pycache__", "tests", "docs", "scripts", "dist", "_tmp"}
EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".tmp", ".log"}


def iter_plugin_files() -> list[Path]:
    files: list[Path] = []
    for name in INCLUDE_ROOT_FILES:
        path = PLUGIN_ROOT / name
        if not path.is_file():
            raise SystemExit(f"missing required file: {name}")
        files.append(path)

    for dirname in INCLUDE_DIRS:
        base = PLUGIN_ROOT / dirname
        if not base.is_dir():
            raise SystemExit(f"missing required directory: {dirname}")
        for path in sorted(base.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(PLUGIN_ROOT)
            if EXCLUDED_PARTS.intersection(relative.parts):
                continue
            if path.suffix in EXCLUDED_SUFFIXES:
                continue
            files.append(path)
    return files


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the plugin install zip")
    parser.add_argument("--out", default="dist", help="output directory")
    args = parser.parse_args()

    manifest = json.loads((PLUGIN_ROOT / "manifest.json").read_text(encoding="utf-8"))
    plugin_id = manifest["plugin_id"]
    version = manifest["version"]
    out_dir = (PLUGIN_ROOT / args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"{plugin_id}-{version}.zip"

    files = iter_plugin_files()
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in files:
            zf.write(path, path.relative_to(PLUGIN_ROOT).as_posix())

    print(f"built {target}")
    print(f"files: {len(files)}, size: {target.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
