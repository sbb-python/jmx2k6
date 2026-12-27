#!/usr/bin/env python3
"""Export repository source files into one readable text bundle."""

import argparse
import os
from pathlib import Path
import subprocess
import sys


SOURCE_SUFFIXES = {
    ".bat",
    ".cfg",
    ".css",
    ".html",
    ".ini",
    ".jmx",
    ".js",
    ".json",
    ".py",
    ".ps1",
    ".sh",
    ".sql",
    ".toml",
    ".txt",
    ".xml",
    ".yaml",
    ".yml",
}
SOURCE_FILENAMES = {"dockerfile", "makefile"}


def is_source_file(path: Path) -> bool:
    name = path.name.casefold()
    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        return False
    return path.suffix.casefold() in SOURCE_SUFFIXES or name in SOURCE_FILENAMES


def list_source_files(root: Path) -> list[Path]:
    result = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=root,
        capture_output=True,
        check=True,
    )
    paths = (
        Path(os.fsdecode(item))
        for item in result.stdout.split(b"\0")
        if item
    )
    return sorted(
        (
            path
            for path in paths
            if is_source_file(path)
            and not (root / path).is_symlink()
            and (root / path).is_file()
        ),
        key=lambda path: path.as_posix().casefold(),
    )


def build_bundle(root: Path, files: list[Path], output_path: Path) -> str:
    root = root.resolve()
    output_path = output_path.resolve()
    sections = []
    for relative_path in files:
        source_path = (root / relative_path).resolve()
        if source_path == output_path:
            continue
        try:
            display_path = source_path.relative_to(root).as_posix()
        except ValueError:
            continue
        if not is_source_file(source_path):
            continue
        content = source_path.read_text(encoding="utf-8")
        if content and not content.endswith("\n"):
            content += "\n"
        sections.append(f"===== FILE: {display_path} =====\n{content}")
    return "\n".join(sections)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Combine non-ignored repository source files into one text file."
    )
    parser.add_argument(
        "--output",
        default="source_bundle.txt",
        help="output path (relative paths are resolved from the repository root)",
    )
    args = parser.parse_args()

    root = Path(__file__).resolve().parent
    output_path = Path(args.output)
    if not output_path.is_absolute():
        output_path = root / output_path

    try:
        files = list_source_files(root)
    except FileNotFoundError:
        print("Git is required to list repository files.", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as error:
        detail = error.stderr.decode(errors="replace").strip()
        print(
            f"Could not list repository files with Git: {detail or error}",
            file=sys.stderr,
        )
        return 1

    included_files = [
        path for path in files if (root / path).resolve() != output_path.resolve()
    ]
    bundle = build_bundle(root, included_files, output_path)
    if not bundle:
        print("No source files were found to export.", file=sys.stderr)
        return 1

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(bundle, encoding="utf-8")
    print(f"Exported {len(included_files)} files to {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
