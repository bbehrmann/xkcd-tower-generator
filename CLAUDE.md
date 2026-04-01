# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Generates XKCD #2347-style dependency tower diagrams showing which packages a project depends on, scored by risk (staleness, maintainer count, criticality). Supports Python and Node.js ecosystems. Outputs PNG (matplotlib), interactive HTML/SVG, or text reports.

## Commands

```bash
# Install in development mode
pip install -e .

# Run the CLI
xkcd-tower /path/to/project
xkcd-tower . --html -o tower.html
xkcd-tower . --text-only
xkcd-tower . --no-fetch --text   # skip registry API calls
```

No test suite or linter is configured yet.

## Architecture

The pipeline flows through four stages, orchestrated by `cli.py`:

1. **Parse** (`parsers.py`): `detect_and_parse()` auto-detects ecosystem files (requirements.txt, pyproject.toml, setup.py, Pipfile, package.json, package-lock.json) and returns a `ProjectDeps` with direct and transitive `DependencyInfo` lists.

2. **Fetch** (`registry.py`): `fetch_all_metadata()` hits PyPI/npm APIs to get `PackageMetadata` (maintainer count, last update, downloads, size). Rate-limited sequentially. Skippable with `--no-fetch`.

3. **Score & Layout** (`scoring.py`): `score_all()` computes per-package risk scores (staleness, fragility, criticality) and `assign_tower_positions()` arranges blocks into a pyramid — widest layer at bottom holds most critical/fragile packages.

4. **Render**: Three output backends:
   - `visualize.py` → matplotlib PNG with `plt.xkcd()` style
   - `html_tower.py` → standalone HTML with SVG tower + sidebar detail panel + hover tooltips
   - `visualize.py:generate_text_report()` → terminal text report

Key data flow: `DependencyInfo` → `PackageMetadata` → `BlockInfo` (with scores + tower position) → output.

## Key Design Details

- All tower blocks are uniform size (`BLOCK_WIDTH=1.0, BLOCK_HEIGHT=0.5`). Package size is only shown in tooltips, not block dimensions.
- Risk level is `0.4 * staleness + 0.6 * fragility`. Thresholds: ≥0.7 = critical, ≥0.4 = warning.
- Tower pyramid shape: base width derived from `base*(base+1)/2 >= total_deps`. Each layer narrows by one block.
- Foundation score (determines bottom placement) = `0.3 * criticality + 0.4 * fragility + 0.3 * staleness`.
- Python package names are PEP 503-normalized. Pyproject.toml parsing is regex-based (no TOML library dependency).
