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

- Block widths are proportional to package size (log-scaled, median-normalized). Height is fixed. Bounds: `MIN_BLOCK_WIDTH=0.6` (never narrower than tall, or blocks tip under physics), `MAX_BLOCK_WIDTH=2.5`. `PX_PER_UNIT=56` in HTML output.
- Risk level is `0.4 * staleness + 0.6 * fragility`. Thresholds: >=0.7 = critical, >=0.4 = warning.
- Tower layout uses greedy bin-packing with variable-width blocks. Packed layers are then sorted widest-first so each layer is no wider than the one below. Wider blocks are center-weighted within each layer for visual balance (the HTML output instead puts each row's two widest blocks at its ends as cornerstones).
- Foundation score (determines bottom placement) = `0.3 * criticality + 0.4 * fragility + 0.3 * staleness`.
- HTML output uses Matter.js for physics, built so the featured "Nebraska" package (the narrowest block) is genuinely load-bearing:
  - The tower stands on a dynamic slab. The slab's left part rests on a static cliff; its right end overhangs a drop and rests only on the Nebraska package, drawn as a thin prop. The cliff edge is placed left of the tower's centre of mass, and the drop is sized (`TIP_SLOPE`) so the slab tips ~45° once the prop is gone, past the ~27° where blocks (friction 0.5) slide.
  - The slab is held static until the prop moves >3px or tilts (a free slab creeps under big towers); then it is released and sleeping is switched off.
  - The prop grips normally until grabbed, then its friction drops to 0 so it can be pulled from under the load.
  - Sleeping stays on to stop tall stacks creeping, but every body is woken each frame during a drag and for 2s after, so blocks never hover over a removed support.
  - Geometry and physics constants are emitted as `WORLD` / `PHYSICS` JSON in the page. A headless Matter.js check that reads them showed: no collapse standing for 30s, 100% collapse when the prop is pulled, and only local damage when any other bottom-row block is pulled (15–160 packages).
- Python package names are PEP 503-normalized. Pyproject.toml parsing is regex-based (no TOML library dependency).
