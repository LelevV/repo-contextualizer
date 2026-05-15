# repo_context

A zero-dependency Python script that generates a single Markdown file containing your entire repository — structure and source code — ready to drop into any LLM or coding agent as context.

## What it does

Running `python repo_context.py` in any project root produces a timestamped file like `repo_context_20260514_143022.md` containing:

1. **Repository structure** — a full file tree including skipped/binary/secret files, clearly labelled
2. **File contents** — every readable source file as a language-tagged code block, with its path as the heading
3. **Stats footer** — files included, skipped, and a rough token estimate

## Usage

Drop `repo_context.py` into your project root and run:

```bash
python repo_context.py
```

No installation, no dependencies — standard library only.

### Options

```
--output FILE        Output filename (default: repo_context_<timestamp>.md)
--max-file-kb N      Skip files larger than N KB (default: 500)
--exclude DIR ...    Additional directory names to skip
```

Examples:

```bash
python repo_context.py --output context.md
python repo_context.py --max-file-kb 200
python repo_context.py --exclude logs tmp cache
```

## What gets skipped

### Directories (never recursed into)
`.git`, `node_modules`, `__pycache__`, `dist`, `build`, `out`, `target`, `.venv`, `venv`, `.tox`, `.idea`, `.vscode`, and more — plus anything you pass via `--exclude`.

### Files (shown in tree, omitted from contents)
| Reason | Label in tree | Contents section |
|---|---|---|
| Binary file (image, archive, compiled, etc.) | `[binary]` | — |
| Exceeds size limit | `[too large (X KB)]` | ⚠️ stub with size info |
| Secret file (`.env`, `.env.*`) | `[secret]` | 🔒 stub |
| Gitignored | `[gitignored]` | — |
| Script itself (`repo_context.py`) | `[skipped]` | — |
| Previous output files | `[skipped]` | — |

### `.gitignore` support
If a `.gitignore` exists at the project root, its patterns are respected automatically.

## Jupyter notebook support

`.ipynb` files are parsed and rendered cleanly — only cell source is extracted, with outputs and metadata stripped. Markdown cells are shown as comments, code cells as plain code. Empty cells are skipped.

```python
# Kernel: Python 3
# 3 cells

# [markdown cell 1]
# ## My Analysis

# [code cell 2]
df = spark.read.parquet('/data/input')
display(df)
```

Databricks `.dbc` archives are treated as binary and skipped. Databricks Python notebooks (`.py` files with `# COMMAND ----------` separators) are included as-is.

The script handles Databricks' injected runtime arguments gracefully — it won't crash when run inside a notebook cell. All CLI flags work normally when run from a terminal outside Databricks.

## Output format

Each run produces a new timestamped file so you can track context across time:

```
repo_context_20260514_090000.md
repo_context_20260514_153022.md
```

Previous output files are always excluded from new runs — they will never embed each other.

## Tips for LLM use

- **Check the token estimate** printed to stdout before pasting — most models have context limits
- **Use `--max-file-kb`** to tighten the limit if the output is too large
- **Use `--exclude`** to drop directories irrelevant to your task (e.g. `tests`, `docs`)
- The tree section is always complete, so the LLM knows what exists even if a file wasn't included