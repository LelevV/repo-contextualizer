#!/usr/bin/env python3
"""
repo_context.py — Drop into any project root and run:
    python repo_context.py

Generates a single Markdown file with the full repo structure and all readable
source files, suitable as context for an LLM or coding agent.

Usage:
    python repo_context.py [--output FILE] [--max-file-kb N] [--exclude DIR ...]
"""

import argparse
import datetime
import os
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Defaults
# ---------------------------------------------------------------------------

def _default_output() -> str:
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"repo_context_{ts}.md"

DEFAULT_OUTPUT = _default_output()
DEFAULT_MAX_FILE_KB = 500

# Always-skipped directory names (anywhere in the tree)
DEFAULT_SKIP_DIRS = {
    ".git", ".hg", ".svn",
    "node_modules",
    "__pycache__", ".mypy_cache", ".pytest_cache", ".ruff_cache",
    "dist", "build", "out", "target",
    ".venv", "venv", "env", ".env",
    ".tox", ".eggs", "*.egg-info",
    ".idea", ".vscode",
    "coverage", ".nyc_output",
}

# Always-skipped file names
DEFAULT_SKIP_FILES = {
    "repo_context.py",       # never include this script itself
    ".DS_Store", "Thumbs.db",
}

# Files that contain secrets — shown in tree but never read
SECRET_FILE_PATTERNS = {
    ".env", ".env.local", ".env.development", ".env.production",
    ".env.staging", ".env.test", ".env.example",
}

def is_skipped_file(name: str, extra_skip_files: set = None) -> str | None:
    """
    Return a skip reason string if this file should be skipped, else None.
    Callers can check truthiness or inspect the reason.
    """
    import fnmatch
    if name in DEFAULT_SKIP_FILES:
        return "skipped"
    if extra_skip_files and name in extra_skip_files:
        return "skipped"
    if fnmatch.fnmatch(name, "repo_context_*.md") or name == "repo_context.md":
        return "skipped"
    if name in SECRET_FILE_PATTERNS or fnmatch.fnmatch(name, ".env.*"):
        return "secret"
    return None

# Extensions treated as binary / non-text
BINARY_EXTENSIONS = {
    # images
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".ico", ".svg", ".webp", ".tiff",
    # fonts
    ".ttf", ".otf", ".woff", ".woff2", ".eot",
    # archives
    ".zip", ".tar", ".gz", ".bz2", ".xz", ".7z", ".rar",
    # compiled / binary
    ".pyc", ".pyo", ".so", ".dylib", ".dll", ".exe", ".bin", ".o", ".a",
    # media
    ".mp3", ".mp4", ".wav", ".ogg", ".mov", ".avi", ".mkv",
    # data / model blobs
    ".pkl", ".pickle", ".npy", ".npz", ".pt", ".pth", ".h5", ".hdf5",
    # documents
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    # db
    ".db", ".sqlite", ".sqlite3",
    # Databricks archive (binary zip)
    ".dbc",
    # lock files (text but useless as context)
    # (kept as text — they're valid UTF-8 and sometimes useful)
}

# Map extension → markdown language tag
EXT_TO_LANG = {
    ".py": "python", ".pyw": "python",
    ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript",
    ".jsx": "jsx",
    ".ts": "typescript", ".mts": "typescript",
    ".tsx": "tsx",
    ".html": "html", ".htm": "html",
    ".css": "css", ".scss": "scss", ".sass": "sass", ".less": "less",
    ".json": "json", ".jsonc": "json",
    ".yaml": "yaml", ".yml": "yaml",
    ".toml": "toml",
    ".xml": "xml",
    ".sh": "bash", ".bash": "bash", ".zsh": "bash", ".fish": "bash",
    ".ps1": "powershell",
    ".rb": "ruby",
    ".rs": "rust",
    ".go": "go",
    ".java": "java",
    ".kt": "kotlin", ".kts": "kotlin",
    ".swift": "swift",
    ".c": "c", ".h": "c",
    ".cpp": "cpp", ".cc": "cpp", ".cxx": "cpp", ".hpp": "cpp",
    ".cs": "csharp",
    ".php": "php",
    ".r": "r", ".R": "r",
    ".lua": "lua",
    ".sql": "sql",
    ".md": "markdown", ".mdx": "markdown",
    ".tex": "latex",
    ".tf": "hcl", ".tfvars": "hcl",
    ".dockerfile": "dockerfile",
    ".ini": "ini", ".cfg": "ini", ".conf": "ini",
    ".env": "bash",
    ".graphql": "graphql", ".gql": "graphql",
    ".proto": "protobuf",
    ".vue": "vue",
    ".svelte": "svelte",
    ".dart": "dart",
    ".ex": "elixir", ".exs": "elixir",
    ".erl": "erlang",
    ".hs": "haskell",
    ".clj": "clojure",
    ".scala": "scala",
    ".gradle": "groovy",
    ".makefile": "makefile",
}

# Exact filenames that have a known language despite no useful extension
FILENAME_TO_LANG = {
    "Makefile": "makefile", "GNUmakefile": "makefile",
    "Dockerfile": "dockerfile",
    "Vagrantfile": "ruby",
    "Gemfile": "ruby", "Rakefile": "ruby",
    "Pipfile": "toml",
    ".gitignore": "bash", ".gitattributes": "bash",
    ".editorconfig": "ini",
    ".env": "bash", ".env.example": "bash", ".env.local": "bash",
}

# ---------------------------------------------------------------------------
# .gitignore parser (stdlib only)
# ---------------------------------------------------------------------------

def load_gitignore_patterns(root: Path) -> list:
    """Return a list of (pattern, is_dir_only, is_negation) tuples."""
    gi = root / ".gitignore"
    if not gi.exists():
        return []
    patterns = []
    for raw in gi.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        negation = line.startswith("!")
        if negation:
            line = line[1:]
        dir_only = line.endswith("/")
        if dir_only:
            line = line.rstrip("/")
        patterns.append((line, dir_only, negation))
    return patterns


def gitignore_match(rel_path: str, is_dir: bool, patterns: list) -> bool:
    """Very lightweight gitignore matcher using fnmatch."""
    import fnmatch
    matched = False
    for pattern, dir_only, negation in patterns:
        if dir_only and not is_dir:
            continue
        name = os.path.basename(rel_path)
        if fnmatch.fnmatch(name, pattern) or fnmatch.fnmatch(rel_path, pattern):
            matched = not negation
    return matched


# ---------------------------------------------------------------------------
# Tree builder
# ---------------------------------------------------------------------------

def build_tree(
    root: Path,
    skip_dirs: set,
    gitignore_patterns: list,
    max_bytes: int,
    extra_skip_dirs: set,
) -> tuple:
    """
    Walk the tree and return:
      - tree_lines: list of strings for the structure section (ALL entries)
      - file_entries: list of (rel_path, abs_path, skip_reason | None)
    skip_reason is None when the file should be included in code blocks.
    """
    all_skip_dirs = skip_dirs | extra_skip_dirs
    tree_lines = []
    file_entries = []

    def _walk(directory: Path, prefix: str):
        try:
            entries = sorted(directory.iterdir(), key=lambda p: (p.is_file(), p.name.lower()))
        except PermissionError:
            return

        for i, entry in enumerate(entries):
            is_last = i == len(entries) - 1
            connector = "└── " if is_last else "├── "
            extension = "    " if is_last else "│   "
            rel = entry.relative_to(root)
            rel_str = str(rel)

            if entry.is_dir():
                # Always show in tree
                tree_lines.append(f"{prefix}{connector}{entry.name}/")
                # Decide whether to recurse
                if entry.name in all_skip_dirs or any(
                    entry.name.endswith(s.rstrip("*")) for s in all_skip_dirs if "*" in s
                ):
                    tree_lines.append(f"{prefix}{extension}    [skipped]")
                elif gitignore_match(rel_str, True, gitignore_patterns):
                    tree_lines.append(f"{prefix}{extension}    [gitignored]")
                else:
                    _walk(entry, prefix + extension)
            else:
                skip_reason = None

                if is_skipped_file(entry.name):
                    skip_reason = is_skipped_file(entry.name)
                elif gitignore_match(rel_str, False, gitignore_patterns):
                    skip_reason = "gitignored"
                elif entry.suffix.lower() in BINARY_EXTENSIONS:
                    skip_reason = "binary"
                elif entry.stat().st_size > max_bytes:
                    size_kb = entry.stat().st_size // 1024
                    skip_reason = f"too large ({size_kb} KB)"

                label = f"  [{skip_reason}]" if skip_reason else ""
                tree_lines.append(f"{prefix}{connector}{entry.name}{label}")
                file_entries.append((rel_str, entry, skip_reason))

    tree_lines.append(f"{root.name}/")
    _walk(root, "")
    return tree_lines, file_entries


# ---------------------------------------------------------------------------
# Language detection
# ---------------------------------------------------------------------------

def detect_language(path: Path) -> str:
    lang = FILENAME_TO_LANG.get(path.name)
    if lang:
        return lang
    return EXT_TO_LANG.get(path.suffix.lower(), "")


# ---------------------------------------------------------------------------
# Jupyter notebook parser
# ---------------------------------------------------------------------------

def parse_notebook(path: Path) -> str:
    """
    Extract source from a .ipynb notebook as clean, readable text.
    Returns a single string with cells labelled by type and index.
    Skips empty cells and all output/metadata blobs.
    """
    import json

    try:
        nb = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except json.JSONDecodeError as exc:
        return f"# Could not parse notebook JSON: {exc}"

    cells = nb.get("cells", [])
    kernel = (
        nb.get("metadata", {})
          .get("kernelspec", {})
          .get("display_name", "unknown kernel")
    )

    lines = [f"# Kernel: {kernel}", f"# {len(cells)} cells", ""]

    for idx, cell in enumerate(cells, 1):
        cell_type = cell.get("cell_type", "unknown")
        source = cell.get("source", [])
        # source can be a list of lines or a single string
        if isinstance(source, list):
            source = "".join(source)
        source = source.strip()
        if not source:
            continue  # skip empty cells

        if cell_type == "markdown":
            # Prefix each markdown line with "# " so it sits naturally
            # inside a python code block without breaking fences
            commented = "\n".join(
                f"# {l}" if l.strip() else "#"
                for l in source.splitlines()
            )
            lines.append(f"# [markdown cell {idx}]")
            lines.append(commented)
        elif cell_type == "code":
            lines.append(f"# [code cell {idx}]")
            lines.append(source)
        else:
            lines.append(f"# [{cell_type} cell {idx}]")
            lines.append(source)

        lines.append("")  # blank line between cells

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Token estimator (rough: 1 token ≈ 4 chars)
# ---------------------------------------------------------------------------

def estimate_tokens(text: str) -> int:
    return len(text) // 4


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Generate a single-file Markdown context dump of a repository."
    )
    parser.add_argument(
        "--output", "-o",
        default=DEFAULT_OUTPUT,
        help=f"Output filename (default: {DEFAULT_OUTPUT})",
    )
    parser.add_argument(
        "--max-file-kb",
        type=int,
        default=DEFAULT_MAX_FILE_KB,
        help=f"Skip files larger than this many KB (default: {DEFAULT_MAX_FILE_KB})",
    )
    parser.add_argument(
        "--exclude", "-e",
        nargs="+",
        default=[],
        metavar="DIR",
        help="Additional directory names to exclude",
    )
    args, _ = parser.parse_known_args()

    root = Path.cwd()
    output_path = root / args.output
    max_bytes = args.max_file_kb * 1024
    extra_skip_dirs = set(args.exclude)

    print(f"📂 Scanning: {root}")
    gitignore_patterns = load_gitignore_patterns(root)
    if gitignore_patterns:
        print(f"   .gitignore loaded ({len(gitignore_patterns)} patterns)")

    tree_lines, file_entries = build_tree(
        root,
        DEFAULT_SKIP_DIRS,
        gitignore_patterns,
        max_bytes,
        extra_skip_dirs,
    )

    # Build markdown
    sections = []

    # Header
    sections.append(f"# Repository Context: `{root.name}`\n")
    sections.append(
        f"> Generated by `repo_context.py`  \n"
        f"> Root: `{root}`\n"
    )

    # Structure
    sections.append("## Repository Structure\n")
    sections.append("```\n" + "\n".join(tree_lines) + "\n```\n")

    # File contents
    sections.append("## File Contents\n")

    included = 0
    skipped = 0

    for rel_str, abs_path, skip_reason in file_entries:
        if skip_reason:
            if skip_reason.startswith("too large"):
                # Show a stub so the LLM knows the file exists but was omitted
                sections.append(f"### `{rel_str}`\n")
                sections.append(f"> ⚠️ File not included — {skip_reason} (limit {args.max_file_kb} KB).\n")
            elif skip_reason == "secret":
                # Show a stub so the LLM knows the file exists but was never read
                sections.append(f"### `{rel_str}`\n")
                sections.append(f"> 🔒 File not included — contains secrets.\n")
            skipped += 1
            continue

        try:
            if abs_path.suffix.lower() == ".ipynb":
                content = parse_notebook(abs_path)
                lang = "python"
            else:
                content = abs_path.read_text(encoding="utf-8", errors="replace")
                lang = detect_language(abs_path)
        except Exception as exc:
            sections.append(f"### `{rel_str}`\n\n> ⚠️ Could not read file: {exc}\n")
            skipped += 1
            continue

        sections.append(f"### `{rel_str}`\n")
        sections.append(f"```{lang}\n{content}\n```\n")
        included += 1

    # Stats footer
    total = included + skipped
    sections.append("---\n")
    sections.append(
        f"*{included} files included, {skipped} files skipped, {total} total.*\n"
    )

    full_text = "\n".join(sections)
    token_estimate = estimate_tokens(full_text)

    output_path.write_text(full_text, encoding="utf-8")

    print(f"✅ Written to:     {output_path}")
    print(f"   Files included: {included}")
    print(f"   Files skipped:  {skipped}")
    print(f"   Output size:    {len(full_text) // 1024} KB")
    print(f"   ~Token estimate: {token_estimate:,}")


if __name__ == "__main__":
    main()