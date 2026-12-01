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
xkcd-tower . --html --ai         # Claude review (pip install -e '.[ai]')
```

No test suite or linter is configured yet.

## Architecture

The pipeline flows through four stages, orchestrated by `cli.py`:

1. **Parse** (`parsers.py`): `detect_and_parse()` auto-detects ecosystem files (requirements.txt, pyproject.toml, setup.py, Pipfile, package.json, package-lock.json) and returns a `ProjectDeps` with direct and transitive `DependencyInfo` lists.

2. **Fetch** (`registry.py`): `fetch_all_metadata()` hits PyPI/npm APIs to get `PackageMetadata` (maintainer count, last update, downloads, size). Rate-limited sequentially. Skippable with `--no-fetch`.

3. **Score & Layout** (`scoring.py`): `score_all()` computes per-package risk scores (staleness, fragility, criticality) and `assign_tower_positions()` arranges blocks into a pyramid — widest layer at bottom holds most critical/fragile packages.
   - Optional **AI review** (`ai.py`, `--ai`): `score_all(refine=...)` calls a hook after scoring and before layout. `analyze_blocks()` makes one `claude-opus-5-5` request (JSON-schema structured output, server-side refusal fallback) and returns `AIInsights` (risk overrides + notes, featured "Nebraska" package, caption lines, summary). Names are validated against the block list; any failure returns `None` and the heuristics stand. `apply_insights()` sets `risk_level`, `ai_note`, and `heuristic_risk_level` (only when changed).

4. **Render**: Three output backends:
   - `visualize.py` → matplotlib PNG with `plt.xkcd()` style
   - `html_tower.py` → standalone HTML with Matter.js physics canvas + sidebar detail panel + hover tooltips (blocks are draggable)
   - `visualize.py:generate_text_report()` → terminal text report

Key data flow: `DependencyInfo` → `PackageMetadata` → `BlockInfo` (with scores + tower position, optionally AI-adjusted) → output. Renderers take optional `caption` / `ai_summary` arguments.

## Key Design Details

- Block widths are proportional to package size (log-scaled, median-normalized). Height is fixed. Bounds: `MIN_BLOCK_WIDTH=0.4`, `MAX_BLOCK_WIDTH=2.5`. `PX_PER_UNIT=56` in HTML output.
- Risk level is `0.4 * staleness + 0.6 * fragility`. Thresholds: >=0.7 = critical, >=0.4 = warning.
- Tower layout uses greedy bin-packing with variable-width blocks. Each layer is no wider than the one below. Wider blocks are center-weighted within each layer for visual balance.
- Foundation score (determines bottom placement) = `0.3 * criticality + 0.4 * fragility + 0.3 * staleness`.
- HTML output uses Matter.js for physics. Blocks start frozen (static) and become dynamic on first drag interaction. High friction (0.9) and static friction (2.0) keep the tower stable.
- Python package names are PEP 503-normalized. Pyproject.toml parsing is regex-based (no TOML library dependency).
