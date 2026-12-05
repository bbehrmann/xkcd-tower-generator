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
  - The HTML tower is tall and narrow like the comic: the floor is sized so the stack is ~`TOWER_ASPECT` (1.6) times taller than wide, but at least ~4 typical blocks wide. The HTML does its own layout from the scored order (most critical first); it doesn't use `tower_layer`/`tower_column`.
  - Structure, bottom to top: the **pier** (rows of narrow blocks, two or more per row when there are enough, so one pull can't cut it), the **floor** (the most critical packages, one row across pier and prop), then the **tower** rows, inset by `LEDGE` from the floor's ends. Every block except the prop is glued into one Matter compound body. A tall loose stack can't stand in the solver: it sinks ~2px per row, sways and topples within seconds.
  - The pier's right edge sits `max(40, 0.18·(floor+60))` px left of the whole structure's centre of mass (never past the floor's left end), and its height is `TIP_SLOPE·(floor right − pier edge)`. The Nebraska package is a thin post of the same height under the floor's right end (inset by `LEDGE`).
  - The compound and the prop are held static while standing. Grabbing the prop frees it. Once it moves > `releaseMove` px or turns > `releaseAngle`, the compound is released and sleeping is turned off. When it has tipped past `shatterAngle` (20°), every block is unglued with its current velocity.
  - Grabbing any other block calls `detach()`: that block is unglued and picked up. A flood fill over the mortar joints (worked out once from the layout) then finds blocks no longer joined to a pier foot; those are unglued and fall. The mouse constraint's collision mask excludes the compound's category, so the compound itself is never grabbed. Hover hit-tests parts through `blockAt()`.
  - Matter.js gotchas: `Body.create({parts})` adopts and rewrites the array you pass, so pass a copy. `Body.setParts` on a static body needs `setStatic(false)` around it. Use `autoHull=false` for a body away from the origin, otherwise Matter offsets the hull by the body's position and collisions stop.
  - The prop grips normally until grabbed, then its friction drops to 0 so it can be pulled from under the load.
  - Every body is woken each frame during a drag and for 2s after, so pulled-off pieces never hover.
  - The ground is a static body drawn as a plain line. The canvas is CSS-capped to the window height; Matter's mouse handling allows for the scaling.
  - The physics lives in `buildTower()` between `physics:begin` / `physics:end` markers and doesn't touch the DOM, so a headless check can run the page's own code. Across 24 synthetic towers (15–160 packages, 30s each, all awake):
    - Standing: 0% fell.
    - Prop pulled: 93–100% fell.
    - Any other block pulled (tower, floor or pier), 90+ packages: ≤1% fell.
    - Same, 15–40 packages: some blocks are the only link for part of the tower, so a pull can drop up to ~80%.
- Python package names are PEP 503-normalized. Pyproject.toml parsing is regex-based (no TOML library dependency).
