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
- HTML output uses Matter.js for physics, built only from package blocks (plus the ground) so the featured "Nebraska" package (the narrowest block) is genuinely load-bearing:
  - Loose blocks can't carry tension, so pulling one only drops what's above it. A rigid member is needed: the bottom (widest) row becomes the **floor** and a column of narrow blocks under it the **pier**; both are glued into one Matter compound body (the "footing"). The rest of the tower is loose blocks on the floor, in rows inset by `LEDGE` from the floor's ends.
  - The pier's right edge sits `max(40, 0.18·(floor+60))` px left of the whole structure's centre of mass, and its height is `TIP_SLOPE·(floor right − pier edge)`. The Nebraska package is a thin post of the same height under the floor's right end (inset by `LEDGE`).
  - The footing and the prop are both held static while standing (a free footing creeps, and a free prop under a held footing carries no load, so falling debris would shove it aside). Grabbing the prop frees it. Once it moves > `releaseMove` px or turns > `releaseAngle`, the footing is released and sleeping is turned off. When the footing has tipped past `shatterAngle` (20°), its blocks are unglued with their current velocities.
  - Footing blocks can't be dragged: the mouse constraint's collision mask excludes the footing's category. Hover still works because hit-testing goes through `blockAt()`, which checks parts. Don't rebuild a compound with `Body.setParts(..., autoHull=true)` on a body away from the origin: Matter offsets the hull by the body's position and collisions stop.
  - The prop grips normally until grabbed, then its friction drops to 0 so it can be pulled from under the load.
  - Sleeping stays on to stop tall stacks creeping, but every body is woken each frame during a drag and for 2s after, so blocks never hover over a removed support.
  - The physics lives in `buildTower()` between `physics:begin` / `physics:end` markers and doesn't touch the DOM, so a headless check can run the page's own code. Across 24 synthetic towers (15–160 packages, 30s each): 0% fell standing, 95–100% fell when the prop was pulled, and pulling a loose bottom-row block took down at most 15% for 90+ packages (≤38%, i.e. a handful of blocks, for 15–40).
- Python package names are PEP 503-normalized. Pyproject.toml parsing is regex-based (no TOML library dependency).
