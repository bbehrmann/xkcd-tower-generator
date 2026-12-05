"""Generate an interactive HTML dependency tower with Matter.js physics."""

import html
import json
import math
import random
from datetime import datetime, timezone
from .scoring import BlockInfo
from .colors import COLORS, EDGE_COLORS

HOVER_COLORS = {
    "normal": "#BEBEBE",
    "warning": "#FFCA70",
    "critical": "#FF7777",
}

PX_PER_UNIT = 56  # pixels per 1.0 block_width unit


def _block_tooltip_data(block: BlockInfo) -> dict:
    """Build the data dict that the JS tooltip will display."""
    data = {
        "name": block.name,
        "ecosystem": block.ecosystem,
        "direct": block.is_direct,
        "risk": block.risk_level,
        "maintainers": block.maintainer_count,
        "days_since_update": block.days_since_update,
        "weekly_downloads": block.weekly_downloads,
        "size_bytes": block.size_bytes,
        "staleness": round(block.staleness_score * 100),
        "fragility": round(block.fragility_score * 100),
        "criticality": round(block.criticality_score * 100),
        "ai_note": block.ai_note,
        "heuristic_risk": block.heuristic_risk_level,
    }
    if block.days_since_update:
        current_year = datetime.now(timezone.utc).year
        data["last_updated_year"] = current_year - (block.days_since_update // 365)
    return data


def generate_html_tower(
    blocks: list[BlockInfo],
    output_path: str = "dependency_tower.html",
    title: str = "YOUR PROJECT",
    caption: list[str] | None = None,
    ai_summary: str = "",
) -> str:
    """Generate a standalone interactive HTML file with Matter.js physics tower.

    ``caption`` (annotation lines for the featured block) and ``ai_summary``
    come from the optional AI review; without them the template annotation
    is used and the AI section is omitted.
    """
    if not blocks:
        return ""

    # --- Layout constants (pixels) ---
    BLOCK_H_PX = 32
    BLOCK_GAP = 3
    PADDING = 60
    GROUND_H = 20
    MIN_PIER_ROWS = 4
    TOWER_ASPECT = 1.6   # loose tower height / width
    LEDGE = 0.5 * PX_PER_UNIT  # floor showing either side of the loose rows; also the prop's inset
    TIP_SLOPE = 0.5      # pier height / overhang: room for the footing to tip ~27 degrees, past
                         # PHYSICS.shatterAngle (20), once the prop is gone

    # Everything on the page is a package, mortared together into a tall,
    # narrow tower like the comic's. Loose blocks can't hold each other up
    # (there's no tension in a stack, and a tall loose stack topples in the
    # solver anyway), so the mortar is what lets one tiny package carry it:
    #
    #   * the pier: a column of blocks, two or more wide, left of the
    #     tower's centre of mass;
    #   * the floor: the most critical packages, in the row across the pier;
    #   * the tower: everything else, stacked on the floor;
    #   * the prop: the "Nebraska" package (the narrowest block), drawn as a
    #     thin post under the floor's overhanging right end.
    #
    # The centre of mass is past the pier, so the prop is load-bearing. Pull
    # it and the tower tips over the pier's foot; past PHYSICS.shatterAngle
    # the mortar gives way and the whole thing comes down. Pulling any other
    # block just takes that block out (and whatever it alone joined to the
    # ground; see detach() in the page).
    nebraska = min(blocks, key=lambda b: b.block_width)
    tower_blocks = [b for b in blocks if b is not nebraska]

    layers: dict[int, list[BlockInfo]] = {}
    for b in tower_blocks:
        layers.setdefault(b.tower_layer, []).append(b)
    rows = [sorted(layers[k], key=lambda b: b.tower_column) for k in sorted(layers)]

    def _px(b: BlockInfo) -> float:
        return b.block_width * PX_PER_UNIT

    def _row_px(row: list[BlockInfo]) -> float:
        return sum(_px(b) for b in row) + max(0, len(row) - 1) * BLOCK_GAP

    def _pack(items: list[BlockInfo], budget: float) -> list[list[BlockInfo]]:
        packed: list[list[BlockInfo]] = []
        for b in items:
            if packed and _row_px(packed[-1]) + BLOCK_GAP + _px(b) <= budget:
                packed[-1].append(b)
            else:
                packed.append([b])
        return packed

    # A tall, narrow tower like the comic's: size the floor so the stack on
    # it comes out about TOWER_ASPECT times taller than it is wide. Small
    # projects would make that a one-block column, so keep room for about
    # four typical blocks per row (and the widest block), plus the ledges.
    ordered = [b for row in rows for b in row]          # most critical first
    total_px = sum(_px(b) + BLOCK_GAP for b in ordered)
    widths = sorted(_px(b) for b in ordered) or [PX_PER_UNIT]
    typical_px = widths[len(widths) // 2]
    target_px = max(math.sqrt(BLOCK_H_PX * total_px / TOWER_ASPECT),
                    4 * (typical_px + BLOCK_GAP) + 2 * LEDGE,
                    widths[-1] + 2 * LEDGE)

    # The floor takes the most critical blocks that fit that width; the pier
    # and the loose tower are filled from the rest, most critical first.
    floor: list[BlockInfo] = []
    for b in ordered:
        if not floor or _row_px(floor) + BLOCK_GAP + _px(b) <= target_px:
            floor.append(b)
    in_floor = {id(b) for b in floor}
    rest = [b for b in ordered if id(b) not in in_floor]
    if not rest and len(floor) > 1:
        rest = [floor.pop()]
    floor_px = _row_px(floor) if floor else PX_PER_UNIT
    # At least two blocks wide, so pulling one pier block can't cut the
    # tower off from the ground.
    pier_budget = max(0.25 * floor_px, 2 * PX_PER_UNIT + BLOCK_GAP)
    margin = max(40.0, 0.18 * (floor_px + 60))

    ANNOTATION_MARGIN = 260  # right-side space for annotation text
    canvas_w = int(floor_px + PADDING * 2 + ANNOTATION_MARGIN)
    center_x = PADDING + floor_px / 2
    floor_left = center_x - floor_px / 2
    floor_right = center_x + floor_px / 2
    neb_w = nebraska.block_width * PX_PER_UNIT

    def _plan(n_pier_rows: int):
        """Split ``rest`` into pier and tower rows; place the pier's right edge."""
        # The pier is built from blocks narrow enough that every row holds at
        # least two, so no single pulled block cuts the tower off from the
        # ground. Wider ones go into the tower, where they make good
        # cornerstones.
        narrow = [b for b in rest if _px(b) <= (pier_budget - BLOCK_GAP) / 2]
        pier_rows = [r for r in _pack(narrow, pier_budget) if len(r) >= 2][:n_pier_rows]
        if len(pier_rows) < n_pier_rows:
            # Small projects run short of narrow packages; the pier still
            # needs its height, so top it up with whatever fits.
            used = {id(b) for r in pier_rows for b in r}
            spare = [b for b in rest if id(b) not in used]
            pier_rows += _pack([b for b in spare if _px(b) <= pier_budget] or spare,
                               pier_budget)[:n_pier_rows - len(pier_rows)]
        in_pier = {id(b) for r in pier_rows for b in r}
        # Loose rows stop short of the floor's ends, so a block knocked off
        # the edge lands on the floor instead of dropping past it onto the prop.
        tower_rows = sorted(_pack([b for b in rest if id(b) not in in_pier], floor_px - 2 * LEDGE),
                            key=_row_px, reverse=True)
        # Floor and tower are centred; the pier hangs off its right edge
        # (``pivot``). Put the pivot ``margin`` left of the centre of mass of
        # the whole thing, which itself depends on where the pier is, but
        # never so far left that the pier sticks out past the floor.
        fixed = sum(_row_px(r) for r in tower_rows) + floor_px
        pier = [_row_px(r) for r in pier_rows]
        lowest = floor_left + max(pier, default=0)
        pivot = center_x - margin
        for _ in range(8):
            moment = fixed * center_x + sum(w * (pivot - w / 2) for w in pier)
            pivot = max(lowest, moment / (fixed + sum(pier)) - margin)
        return pier_rows, tower_rows, pivot

    n_pier = MIN_PIER_ROWS
    for _ in range(6):
        pier_rows, tower_rows, pivot = _plan(n_pier)
        wanted = max(MIN_PIER_ROWS, math.ceil(TIP_SLOPE * (floor_right - pivot) / BLOCK_H_PX))
        if wanted == n_pier:
            break
        n_pier = wanted
    pier_rows, tower_rows, pivot = _plan(n_pier)
    if not floor:
        pier_rows = []
    prop_h = len(pier_rows) * BLOCK_H_PX

    # Cornerstones: put each loose row's two widest blocks at its ends. Narrow
    # blocks are taller than they are wide and tip over at an unbraced row
    # edge once physics is running; inside the row their neighbours brace them.
    for i, row in enumerate(tower_rows):
        if len(row) >= 3:
            widest = sorted(row, key=_px, reverse=True)[:2]
            middle = [b for b in row if b not in widest]
            tower_rows[i] = [widest[0], *middle, widest[1]]

    def _block_entry(block: BlockInfo, cx: float, cy: float, w: float, h: float) -> dict:
        return {
            "id": f"block-{block.name.replace('@', '_at_').replace('/', '_')}",
            "x": round(cx, 1),
            "y": round(cy, 1),
            "width": round(w, 1),
            "height": h,
            "color": COLORS[block.risk_level],
            "edge": EDGE_COLORS[block.risk_level],
            "hover": HOVER_COLORS[block.risk_level],
            "label": block.label,
            "risk": block.risk_level,
            "info": _block_tooltip_data(block),
        }

    # Vertical datums (y grows downward). Rows touch (no vertical gap) so
    # waking the physics doesn't drop every row onto the one below.
    n_levels = len(pier_rows) + (1 if floor else 0) + len(tower_rows)
    canvas_h = int(n_levels * BLOCK_H_PX + PADDING * 2 + 40)  # + room for the title
    ground_top = canvas_h - PADDING

    def _level_y(level: int) -> float:
        return round(ground_top - (level + 0.5) * BLOCK_H_PX, 1)

    block_data_list = []
    for level, row in enumerate(pier_rows):
        x = pivot - _row_px(row)
        for block in row:
            e = _block_entry(block, x + _px(block) / 2, _level_y(level), _px(block), BLOCK_H_PX)
            e["foundation"] = "pier"
            e["foot"] = level == 0
            block_data_list.append(e)
            x += _px(block) + BLOCK_GAP
    level = len(pier_rows)
    x = floor_left
    for block in floor:
        e = _block_entry(block, x + _px(block) / 2, _level_y(level), _px(block), BLOCK_H_PX)
        if pier_rows:
            e["foundation"] = "floor"
        block_data_list.append(e)
        x += _px(block) + BLOCK_GAP
    for i, row in enumerate(tower_rows):
        level = len(pier_rows) + 1 + i
        x = center_x - _row_px(row) / 2
        for block in row:
            # Slight horizontal wobble for a hand-stacked feel
            rng = random.Random(hash(block.name) % 2**31)
            bx = x + rng.uniform(-1.2, 1.2)
            e = _block_entry(block, bx + _px(block) / 2, _level_y(level), _px(block), BLOCK_H_PX)
            if pier_rows:
                e["foundation"] = "tower"
            block_data_list.append(e)
            x += _px(block) + BLOCK_GAP

    if pier_rows:
        nebraska_entry = _block_entry(nebraska, floor_right - LEDGE - neb_w / 2,
                                      ground_top - prop_h / 2, neb_w, prop_h)
        nebraska_entry["prop"] = True
    else:
        # Too few packages for a footing: the featured block just sits at the
        # end of the bottom row.
        nebraska_entry = _block_entry(nebraska, floor_right + BLOCK_GAP + neb_w / 2,
                                      _level_y(0), neb_w, BLOCK_H_PX)
    block_data_list.append(nebraska_entry)

    plat_x = center_x
    plat_w = floor_px + 60

    annotation_target = {
        "cx": nebraska_entry["x"],
        "cy": nebraska_entry["y"],
        "name": nebraska.name,
        "maintainers": nebraska.maintainer_count,
        "days": nebraska.days_since_update,
        "lines": list(caption or []),
    }

    world = {
        "ground": {"x": round(canvas_w / 2, 1), "y": round(ground_top + GROUND_H / 2, 1),
                   "w": canvas_w + 40, "h": GROUND_H},
    }
    physics = {
        "gravity": 1.5,
        "positionIterations": 20,
        "velocityIterations": 10,
        # Blocks start sliding at ~27 degrees, well short of how far the
        # footing tips, so a pulled prop brings the tower down rather than
        # tilting it.
        "block": {"friction": 0.5, "frictionStatic": 0.6, "restitution": 0.05, "density": 0.005},
        # The prop grips like any block until grabbed; see 'startdrag'.
        "prop": {"friction": 0.8, "frictionStatic": 1.0, "restitution": 0.05, "density": 0.005},
        # The glued pier + floor, and the ground it stands on.
        "foundation": {"friction": 0.8, "frictionStatic": 1.0, "restitution": 0.0},
        "ground": {"friction": 0.8, "frictionStatic": 1.0},
        # The mortar gives way once the footing has tipped this far (radians).
        "shatterAngle": 0.35,
        # The footing is let go once the prop (held until grabbed) has moved
        # this far (px) or turned this much (radians). A real pull blows past
        # both at once; a nudge while grabbing it doesn't.
        "releaseMove": 12,
        "releaseAngle": 0.15,
    }

    # Summary stats
    total = len(blocks)
    critical_count = sum(1 for b in blocks if b.risk_level == "critical")
    warning_count = sum(1 for b in blocks if b.risk_level == "warning")
    normal_count = total - critical_count - warning_count

    nebraska_blocks = sorted(
        [b for b in blocks if b.risk_level == "critical"],
        key=lambda b: b.days_since_update,
        reverse=True,
    )[:10]

    current_year = datetime.now(timezone.utc).year

    nebraska_html_parts = []
    for b in nebraska_blocks:
        years_ago = b.days_since_update // 365
        year_label = f"~{current_year - years_ago}" if years_ago else "recently"
        nebraska_html_parts.append(
            f'<div class="nebraska-item">'
            f'<strong>{html.escape(b.name)}</strong> &mdash; '
            f'{b.maintainer_count} maintainer{"s" if b.maintainer_count != 1 else ""}, '
            f'last updated {html.escape(year_label)}'
            f'</div>'
        )
    nebraska_section = "\n".join(nebraska_html_parts) if nebraska_html_parts else (
        '<div style="color:#999; font-size:12px;">No critical risks found</div>'
    )

    ai_section = ""
    if ai_summary:
        ai_section = (
            '<div class="sidebar-section">\n'
            '      <h3>AI Review</h3>\n'
            f'      <div class="ai-summary">{html.escape(ai_summary)}</div>\n'
            '    </div>'
        )

    # Annotation data — escape '</' to prevent </script> injection
    def _safe_json(obj):
        return json.dumps(obj).replace("</", "<\\/")

    annotation_json = _safe_json(annotation_target) if annotation_target else "null"
    block_data_json = _safe_json(block_data_list)
    world_json = _safe_json(world)
    physics_json = _safe_json(physics)
    title_json = _safe_json(title)

    full_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)} — Dependency Tower</title>
<script src="https://cdnjs.cloudflare.com/ajax/libs/matter-js/0.20.0/matter.min.js" integrity="sha512-6+7rTBmR6pRFe9fa0vCFjFaHZj/XYa7774bEBzRtxgdpIJOS++R3cKd6Prg/eJmxtsJotd8KAg4g57uuVQsZKA==" crossorigin="anonymous" referrerpolicy="no-referrer"></script>
<style>
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
    background: #f5f5f0;
    color: #333;
    display: flex;
    flex-direction: column;
    min-height: 100vh;
  }}
  header {{
    background: white;
    border-bottom: 2px solid #ddd;
    padding: 16px 24px;
    display: flex;
    align-items: center;
    gap: 16px;
    flex-wrap: wrap;
  }}
  header h1 {{ font-size: 20px; font-weight: 700; }}
  header .stats {{
    display: flex; gap: 18px; font-size: 13px; color: #666;
  }}
  header .stats .stat {{ display: flex; align-items: center; gap: 5px; }}
  header .stats .dot {{
    width: 10px; height: 10px; border-radius: 50%; display: inline-block;
  }}
  .hint {{
    font-size: 12px; color: #999; margin-left: auto;
    font-style: italic;
  }}
  .main {{ display: flex; flex: 1; overflow: hidden; }}
  .tower-container {{
    flex: 1; overflow: auto; padding: 20px;
    display: flex; justify-content: center; align-items: flex-start;
  }}
  /* Tall towers shrink to fit the window (Matter's mouse handling allows for the scaling). */
  .tower-container canvas {{
    border-radius: 8px; max-width: 100%; max-height: calc(100vh - 110px);
    width: auto; height: auto;
  }}
  .sidebar {{
    width: 320px; background: white; border-left: 2px solid #ddd;
    overflow-y: auto; flex-shrink: 0;
  }}
  .sidebar-section {{
    padding: 16px; border-bottom: 1px solid #eee;
  }}
  .sidebar-section h3 {{
    font-size: 13px; text-transform: uppercase;
    letter-spacing: 0.5px; color: #888; margin-bottom: 10px;
  }}
  #hover-detail {{
    padding: 16px; border-bottom: 2px solid #eee;
    min-height: 160px; transition: background 0.15s;
  }}
  #hover-detail.active {{ background: #fafaf5; }}
  .pkg-name {{ font-size: 18px; font-weight: 700; margin-bottom: 4px; word-break: break-all; }}
  .pkg-type {{ font-size: 11px; color: #999; text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 12px; }}
  .metrics {{ display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }}
  .metric {{ background: #f5f5f0; border-radius: 6px; padding: 8px 10px; }}
  .metric .label {{ font-size: 10px; text-transform: uppercase; letter-spacing: 0.3px; color: #999; }}
  .metric .value {{ font-size: 16px; font-weight: 700; margin-top: 2px; }}
  .risk-badge {{
    display: inline-block; padding: 2px 8px; border-radius: 10px;
    font-size: 11px; font-weight: 600; text-transform: uppercase;
  }}
  .risk-normal {{ background: #D4D4D4; color: #555; }}
  .risk-warning {{ background: #FFD699; color: #8B6914; }}
  .risk-critical {{ background: #FF9999; color: #993333; }}
  .nebraska-item {{
    padding: 6px 0; font-size: 12px; border-bottom: 1px solid #f0f0f0;
  }}
  .nebraska-item:last-child {{ border-bottom: none; }}
  .ai-note {{ margin-top: 12px; font-size: 12px; line-height: 1.5; color: #555; }}
  .ai-note:empty {{ display: none; }}
  .ai-summary {{ font-size: 12px; line-height: 1.6; color: #555; }}
  #tooltip {{
    display: none; position: fixed;
    background: rgba(30,30,30,0.92); color: white;
    padding: 10px 14px; border-radius: 8px; font-size: 12px;
    pointer-events: none; z-index: 1000; max-width: 280px;
    box-shadow: 0 4px 12px rgba(0,0,0,0.3); line-height: 1.5;
  }}
  @media (max-width: 800px) {{ .sidebar {{ display: none; }} }}
</style>
</head>
<body>

<header>
  <h1>XKCD #2347 &mdash; {html.escape(title)}</h1>
  <div class="stats">
    <div class="stat"><span class="dot" style="background:#D4D4D4"></span> {normal_count} healthy</div>
    <div class="stat"><span class="dot" style="background:#FFD699"></span> {warning_count} stale</div>
    <div class="stat"><span class="dot" style="background:#FF9999"></span> {critical_count} critical</div>
    <div class="stat" style="color:#333; font-weight:600;">{total} total deps</div>
  </div>
  <div class="hint">Drag blocks to interact with the tower</div>
</header>

<div class="main">
  <div class="tower-container">
    <canvas id="tower-canvas" width="{canvas_w}" height="{canvas_h}"></canvas>
  </div>

  <div class="sidebar">
    <div id="hover-detail">
      <div class="pkg-name" id="detail-name" style="color:#aaa;">Hover over a block</div>
      <div class="pkg-type" id="detail-type">to see package details</div>
      <div class="metrics" id="detail-metrics">
        <div class="metric"><div class="label">Last Updated</div><div class="value" id="m-updated">&mdash;</div></div>
        <div class="metric"><div class="label">Maintainers</div><div class="value" id="m-maintainers">&mdash;</div></div>
        <div class="metric"><div class="label">Downloads/wk</div><div class="value" id="m-downloads">&mdash;</div></div>
        <div class="metric"><div class="label">Package Size</div><div class="value" id="m-size">&mdash;</div></div>
        <div class="metric"><div class="label">Staleness</div><div class="value" id="m-staleness">&mdash;</div></div>
        <div class="metric"><div class="label">Fragility</div><div class="value" id="m-fragility">&mdash;</div></div>
        <div class="metric"><div class="label">Criticality</div><div class="value" id="m-criticality">&mdash;</div></div>
        <div class="metric"><div class="label">Days Stale</div><div class="value" id="m-days">&mdash;</div></div>
      </div>
      <div class="ai-note" id="detail-note"></div>
    </div>

    {ai_section}

    <div class="sidebar-section">
      <h3>Nebraska Alert &mdash; Top Risks</h3>
      {nebraska_section}
    </div>

    <div class="sidebar-section">
      <h3>About</h3>
      <div style="font-size:12px; color:#777; line-height:1.6;">
        Inspired by <a href="https://xkcd.com/2347/" target="_blank" rel="noopener noreferrer"
        style="color:#555;">XKCD #2347</a>.
        Block width reflects package size (log-scaled relative to median).
        Position in tower reflects criticality &amp; risk &mdash;
        the most fragile, critical dependencies form the foundation.
        <strong>Drag any block</strong> to see what happens when you
        remove a piece of the tower.
      </div>
    </div>
  </div>
</div>

<div id="tooltip"></div>

<script>
(function() {{
  'use strict';

  var BLOCK_DATA = {block_data_json};
  var ANNOTATION = {annotation_json};
  var CANVAS_W = {canvas_w};
  var CANVAS_H = {canvas_h};
  var PLAT_X = {plat_x:.1f};
  var PLAT_W = {plat_w:.1f};
  var TITLE = {title_json};
  var WORLD = {world_json};
  var PHYSICS = {physics_json};
  var CURRENT_YEAR = {current_year};

  // --- Physics (physics:begin) ---
  // Builds the world from BLOCK_DATA / WORLD / PHYSICS. It doesn't touch the
  // page, so a headless check can run exactly this code.
  var FOUNDATION_CATEGORY = 0x0002;  // every other body is in the default 0x0001

  function buildTower(Matter, BLOCK_DATA, WORLD, PHYSICS, CANVAS_W, CANVAS_H) {{
    var Engine = Matter.Engine, Bodies = Matter.Bodies, Body = Matter.Body,
        Sleeping = Matter.Sleeping, Composite = Matter.Composite,
        Events = Matter.Events, Vertices = Matter.Vertices, Bounds = Matter.Bounds;

    // Bodies start asleep so the tower holds still until someone touches it.
    var engine = Engine.create({{
      gravity: {{ x: 0, y: PHYSICS.gravity }},
      enableSleeping: true,
    }});
    // Extra solver passes keep tall stacks from jittering apart.
    engine.positionIterations = PHYSICS.positionIterations;
    engine.velocityIterations = PHYSICS.velocityIterations;

    var g = WORLD.ground;
    var hidden = {{ visible: false }};
    Composite.add(engine.world, [
      Bodies.rectangle(g.x, g.y, g.w, g.h, Object.assign({{
        isStatic: true, label: '__ground__',
        render: hidden,  // drawn as a plain ground line in afterRender
      }}, PHYSICS.ground)),
      Bodies.rectangle(-10, CANVAS_H / 2, 20, CANVAS_H * 2, {{ isStatic: true, render: hidden, label: '__wall__' }}),
      Bodies.rectangle(CANVAS_W + 10, CANVAS_H / 2, 20, CANVAS_H * 2, {{ isStatic: true, render: hidden, label: '__wall__' }}),
      // Catches anything that falls off the end of the ground.
      Bodies.rectangle(CANVAS_W / 2, CANVAS_H + 50, CANVAS_W * 3, 100, {{ isStatic: true, render: hidden, label: '__floor__' }}),
    ]);

    function makeBlock(b, x, y, extra) {{
      var body = Bodies.rectangle(x, y, b.width, b.height, Object.assign({{
        render: {{ fillStyle: b.color, strokeStyle: b.edge, lineWidth: 1.5 }},
        label: b.id,
      }}, b.prop ? PHYSICS.prop : PHYSICS.block, extra || {{}}));
      body._blockData = b;
      return body;
    }}

    // One entry per package: either a body of its own, or a part of the
    // glued foundation (then its `parent` is the foundation body).
    var blocks = [], loose = [], glued = [];
    BLOCK_DATA.forEach(function(b) {{
      var body = makeBlock(b, b.x, b.y, b.foundation ? {{}} : {{ isSleeping: true }});
      blocks.push(body);
      (b.foundation ? glued : loose).push(body);
    }});
    Composite.add(engine.world, loose);

    // Every package but the prop is mortared into one rigid body: a tall
    // stack of loose blocks can't stand in the solver (it sinks, sways and
    // topples within seconds), and mortar is what lets one prop carry it all.
    // The body is held fixed while the prop stands; created dynamic first so
    // setStatic(false) can restore its mass later. The mouse never grabs the
    // body itself (it ignores FOUNDATION_CATEGORY); grabbing a block pulls
    // that block out of the mortar instead (see detach).
    var foundation = null;
    if (glued.length) {{
      foundation = Body.create(Object.assign({{
        // A copy: Matter adopts the array it's given and rewrites it in place.
        parts: glued.slice(), label: '__foundation__',
        collisionFilter: {{ group: 0, category: FOUNDATION_CATEGORY, mask: 0xFFFFFFFF }},
      }}, PHYSICS.foundation));
      Composite.add(engine.world, foundation);
      Body.setStatic(foundation, true);
    }}

    // Which blocks are mortared to which: stacked with some overlap, or side
    // by side in a row. Worked out once from the starting layout.
    function touching(a, b) {{
      var ox = Math.min(a.x + a.width / 2, b.x + b.width / 2) - Math.max(a.x - a.width / 2, b.x - b.width / 2);
      var oy = Math.min(a.y + a.height / 2, b.y + b.height / 2) - Math.max(a.y - a.height / 2, b.y - b.height / 2);
      return (ox > 4 && oy > -1) || (oy > 4 && ox > -8);
    }}
    var joints = new Map();
    glued.forEach(function(p) {{ joints.set(p, []); }});
    for (var i = 0; i < glued.length; i++) {{
      for (var j = i + 1; j < glued.length; j++) {{
        if (touching(glued[i]._blockData, glued[j]._blockData)) {{
          joints.get(glued[i]).push(glued[j]);
          joints.get(glued[j]).push(glued[i]);
        }}
      }}
    }}
    var prop = loose.filter(function(b) {{ return b._blockData.prop; }})[0] || null;

    // The prop is held in place as well. Under a held footing nothing
    // actually bears down on it, so a free prop would be shoved aside by the
    // first block that tumbles against it. Grabbing it lets it go.
    if (prop) Body.setStatic(prop, true);
    function freeProp() {{
      if (!prop || !prop.isStatic) return;
      Body.setStatic(prop, false);
      Sleeping.set(prop, false);
    }}

    function release() {{
      if (foundation && foundation.isStatic) Body.setStatic(foundation, false);
    }}

    // A glued block becomes a body of its own, carrying on as it was moving.
    function unglue(part) {{
      var base = part.parent;
      var v = Body.getVelocity(base), w = Body.getAngularVelocity(base);
      var rx = part.position.x - base.position.x, ry = part.position.y - base.position.y;
      var body = makeBlock(part._blockData, part.position.x, part.position.y, {{ angle: base.angle }});
      Body.setVelocity(body, {{ x: v.x - w * ry, y: v.y + w * rx }});
      Body.setAngularVelocity(body, w);
      blocks[blocks.indexOf(part)] = body;
      Composite.add(engine.world, body);
      return body;
    }}

    // Pull one block out of the mortar (someone grabbed it). Whatever is no
    // longer joined, through other blocks, to the pier's foot breaks off and
    // falls as loose blocks; the rest stays mortared and in place.
    function detach(part) {{
      if (!foundation || part.parent !== foundation || part === foundation) return part;
      var body = unglue(part);
      var rest = foundation.parts.slice(1).filter(function(p) {{ return p !== part; }});
      var inRest = new Set(rest);
      var held = new Set();
      var queue = rest.filter(function(p) {{ return p._blockData.foot; }});
      queue.forEach(function(p) {{ held.add(p); }});
      while (queue.length) {{
        joints.get(queue.pop()).forEach(function(q) {{
          if (inRest.has(q) && !held.has(q)) {{ held.add(q); queue.push(q); }}
        }});
      }}
      rest.filter(function(p) {{ return !held.has(p); }}).forEach(unglue);
      var keep = rest.filter(function(p) {{ return held.has(p); }});
      var wasStatic = foundation.isStatic;
      if (keep.length) {{
        // Matter can't recompute mass for a static body; and no new hull: its
        // hull rebuild assumes the body sits at the origin and would shift the
        // outline (and the collision bounds) away from the parts.
        if (wasStatic) Body.setStatic(foundation, false);
        Body.setParts(foundation, keep, false);
        if (wasStatic) Body.setStatic(foundation, true);
      }} else {{
        Composite.remove(engine.world, foundation);
        foundation = null;
      }}
      return body;
    }}

    // The mortar gives way: every glued block goes its own way.
    function shatter() {{
      if (!foundation) return;
      foundation.parts.slice(1).forEach(unglue);
      Composite.remove(engine.world, foundation);
      foundation = null;
    }}

    function wakeAll() {{
      Composite.allBodies(engine.world).forEach(function(body) {{
        if (!body.isStatic) Sleeping.set(body, false);
      }});
    }}

    Events.on(engine, 'afterUpdate', function() {{
      // Once the prop moves (pulled out, or knocked by a thrown block) the
      // footing has lost the support under its overhang: let it go, turn
      // sleeping off, and let the whole tower come down.
      if (foundation && foundation.isStatic && prop) {{
        var moved = Math.hypot(prop.position.x - prop._blockData.x, prop.position.y - prop._blockData.y);
        if (moved > PHYSICS.releaseMove || Math.abs(prop.angle) > PHYSICS.releaseAngle) {{
          release();
          engine.enableSleeping = false;
          wakeAll();
        }}
      }}
      // A footing tipping over doesn't stay in one piece.
      if (foundation && Math.abs(foundation.angle) > PHYSICS.shatterAngle) shatter();
    }});

    // The block (glued or loose) under a point, if any.
    function blockAt(point) {{
      for (var i = 0; i < blocks.length; i++) {{
        var p = blocks[i];
        if (Bounds.contains(p.bounds, point) && Vertices.contains(p.vertices, point)) return p;
      }}
      return null;
    }}

    return {{
      engine: engine, blocks: blocks, prop: prop,
      wakeAll: wakeAll, blockAt: blockAt, freeProp: freeProp, detach: detach,
      foundation: function() {{ return foundation; }},
    }};
  }}
  // --- (physics:end) ---

  var Render = Matter.Render,
      Runner = Matter.Runner,
      Composite = Matter.Composite,
      Mouse = Matter.Mouse,
      MouseConstraint = Matter.MouseConstraint,
      Events = Matter.Events;

  var canvas = document.getElementById('tower-canvas');
  var tower = buildTower(Matter, BLOCK_DATA, WORLD, PHYSICS, CANVAS_W, CANVAS_H);
  var engine = tower.engine;

  var render = Render.create({{
    canvas: canvas,
    engine: engine,
    options: {{
      width: CANVAS_W,
      height: CANVAS_H,
      wireframes: false,
      background: '#ffffff',
      pixelRatio: 1,
    }}
  }});

  // --- Mouse interaction ---
  var mouse = Mouse.create(render.canvas);
  var mouseConstraint = MouseConstraint.create(engine, {{
    mouse: mouse,
    // Loose blocks only: the mortared footing can't be grabbed.
    collisionFilter: {{ group: 0, category: 0x0001, mask: 0x0001 }},
    constraint: {{
      stiffness: 0.2,
      render: {{ visible: false }},
    }}
  }});
  Composite.add(engine.world, mouseConstraint);
  render.mouse = mouse;

  // Just before the mouse picks a block up (Matter's own listener, added
  // above, has already updated mouse.position): grabbing the prop lets it go,
  // and grabbing a mortared block pulls it out of the mortar.
  function onPress() {{
    var hit = tower.blockAt(mouse.position);
    if (!hit) return;
    if (hit === tower.prop) tower.freeProp();
    else if (hit.parent !== hit) tower.detach(hit);
  }}
  canvas.addEventListener('mousedown', onPress);
  canvas.addEventListener('touchstart', onPress);

  // The prop grips like any block until someone grabs it; then it slides
  // free (contact friction is the lower of the two bodies' values), so it
  // can be pulled out from under the full weight of the tower.
  Events.on(mouseConstraint, 'startdrag', function(e) {{
    if (e.body && e.body._blockData && e.body._blockData.prop) {{
      e.body.friction = 0;
    }}
  }});

  // Sleeping keeps the stacked tower from slowly creeping apart, but a
  // sleeping body only wakes when something hits it: pull a support out and
  // the blocks above would hover. So while anything is being dragged, and
  // for two seconds after, keep every body awake; settled blocks fall back
  // asleep on their own.
  var wakeUntil = 0;
  Events.on(engine, 'beforeUpdate', function() {{
    if (mouseConstraint.body) wakeUntil = engine.timing.timestamp + 2000;
    if (engine.timing.timestamp < wakeUntil) tower.wakeAll();
  }});

  // --- Sidebar and tooltip DOM references ---
  var tooltip = document.getElementById('tooltip');
  var detailPanel = document.getElementById('hover-detail');
  var detailName = document.getElementById('detail-name');
  var detailType = document.getElementById('detail-type');
  var mUpdated = document.getElementById('m-updated');
  var mMaintainers = document.getElementById('m-maintainers');
  var mDownloads = document.getElementById('m-downloads');
  var mSize = document.getElementById('m-size');
  var mStaleness = document.getElementById('m-staleness');
  var mFragility = document.getElementById('m-fragility');
  var mCriticality = document.getElementById('m-criticality');
  var mDays = document.getElementById('m-days');
  var detailNote = document.getElementById('detail-note');

  function formatDownloads(n) {{
    if (!n) return '\u2014';
    if (n >= 1e6) return (n/1e6).toFixed(1) + 'M';
    if (n >= 1e3) return (n/1e3).toFixed(0) + 'K';
    return n.toString();
  }}

  function formatSize(bytes) {{
    if (!bytes) return '\u2014';
    if (bytes >= 1e6) return (bytes/1e6).toFixed(1) + ' MB';
    if (bytes >= 1e3) return (bytes/1e3).toFixed(0) + ' KB';
    return bytes + ' B';
  }}

  var hoveredBody = null;

  // --- Draw labels, title, and handle hover on top of physics bodies ---
  Events.on(render, 'afterRender', function() {{
    var ctx = render.context;

    // The ground: just a line, as in the comic.
    var groundY = WORLD.ground.y - WORLD.ground.h / 2;
    ctx.save();
    ctx.strokeStyle = '#333';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(10, groundY);
    ctx.lineTo(CANVAS_W - 10, groundY);
    ctx.stroke();
    ctx.restore();

    // Draw title with bracket
    var topY = 30;
    var bracketHalf = Math.min(PLAT_W / 2, CANVAS_W / 2 - 60);
    var cx = PLAT_X;

    ctx.save();
    ctx.strokeStyle = '#333';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(cx - bracketHalf, topY + 20);
    ctx.lineTo(cx - bracketHalf, topY);
    ctx.lineTo(cx + bracketHalf, topY);
    ctx.lineTo(cx + bracketHalf, topY + 20);
    ctx.stroke();

    ctx.font = "bold 16px 'Comic Neue', 'Comic Sans MS', cursive";
    ctx.fillStyle = '#333';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'bottom';
    ctx.fillText(TITLE, cx, topY - 4);
    ctx.restore();

    // Draw block labels (a glued block turns with the foundation it's part of)
    tower.blocks.forEach(function(body) {{
      var b = body._blockData;
      ctx.save();
      ctx.translate(body.position.x, body.position.y);
      ctx.rotate(body.parent.angle);
      var fontSize = Math.min(10, Math.max(6, b.width / 7));
      ctx.font = (b.risk === 'critical' ? 'bold ' : '') + fontSize + "px 'Comic Neue', 'Comic Sans MS', cursive";
      ctx.fillStyle = '#333';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      var maxChars = Math.floor(b.width / (fontSize * 0.6));
      var label = b.label.length > maxChars ? b.label.slice(0, maxChars - 1) + '\u2026' : b.label;
      ctx.fillText(label, 0, 0);
      ctx.restore();
    }});

    // Draw annotation arrow if present — arrow goes from the block
    // (which is at the far right of its layer) rightward to the text.
    if (ANNOTATION) {{
      var annBody = null;
      tower.blocks.forEach(function(b) {{
        if (b._blockData.info && b._blockData.info.name === ANNOTATION.name) {{
          annBody = b;
        }}
      }});
      if (annBody) {{
        var ax = annBody.position.x;
        var ay = annBody.position.y;
        var bw = annBody._blockData.width;
        // Start arrow from the right edge of the block
        var arrowStartX = ax + bw / 2 + 4;
        var annTextX = arrowStartX + 40;
        var annTextY = ay;

        ctx.save();
        ctx.strokeStyle = '#333';
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.moveTo(arrowStartX, ay);
        ctx.lineTo(annTextX - 5, annTextY);
        ctx.stroke();

        // Arrowhead pointing left (toward the block)
        ctx.fillStyle = '#333';
        ctx.beginPath();
        ctx.moveTo(arrowStartX, ay);
        ctx.lineTo(arrowStartX + 7, ay - 4);
        ctx.lineTo(arrowStartX + 7, ay + 4);
        ctx.fill();

        ctx.font = "11px 'Comic Neue', 'Comic Sans MS', cursive";
        ctx.fillStyle = '#333';
        ctx.textAlign = 'left';

        var lines = [];
        if (ANNOTATION.lines && ANNOTATION.lines.length) {{
          lines = ANNOTATION.lines;
        }} else if (ANNOTATION.maintainers <= 1 && ANNOTATION.days > 365) {{
          var yearsAgo = Math.floor(ANNOTATION.days / 365);
          lines = ['A PROJECT SOME RANDOM PERSON', 'HAS BEEN THANKLESSLY', 'MAINTAINING SINCE ~' + (CURRENT_YEAR - yearsAgo)];
        }} else if (ANNOTATION.maintainers <= 1) {{
          lines = ['A PROJECT SOME RANDOM', 'PERSON IS QUIETLY MAINTAINING'];
        }} else {{
          lines = [ANNOTATION.maintainers + ' PEOPLE QUIETLY', 'MAINTAINING THIS CRITICAL PIECE'];
        }}
        lines.forEach(function(line, i) {{
          ctx.fillText(line, annTextX, annTextY - 10 + i * 16);
        }});
        ctx.restore();
      }}
    }}

    // Legend at bottom
    var legendY = CANVAS_H - 20;
    var legendItems = [
      ['#D4D4D4', 'Well-maintained'],
      ['#FFD699', 'Getting stale / few maintainers'],
      ['#FF9999', 'Critical risk (old + solo maintainer)'],
    ];
    var lx = 20;
    ctx.save();
    legendItems.forEach(function(item) {{
      ctx.fillStyle = item[0];
      ctx.strokeStyle = '#666';
      ctx.lineWidth = 1;
      ctx.fillRect(lx, legendY, 14, 14);
      ctx.strokeRect(lx, legendY, 14, 14);
      ctx.fillStyle = '#555';
      ctx.font = '11px sans-serif';
      ctx.textAlign = 'left';
      ctx.textBaseline = 'middle';
      ctx.fillText(item[1], lx + 20, legendY + 7);
      lx += 20 + ctx.measureText(item[1]).width + 30;
    }});
    ctx.restore();

    // --- Hover detection (runs each frame inside the single afterRender) ---
    var mousePos = mouse.position;
    var newHovered = tower.blockAt(mousePos);

    if (newHovered !== hoveredBody) {{
      if (hoveredBody && hoveredBody._blockData) {{
        hoveredBody.render.fillStyle = hoveredBody._blockData.color;
      }}
      hoveredBody = newHovered;
      if (hoveredBody && hoveredBody._blockData) {{
        hoveredBody.render.fillStyle = hoveredBody._blockData.hover;
        var info = hoveredBody._blockData.info;
        var yearStr = info.last_updated_year ? '~' + info.last_updated_year : 'Unknown';
        var typeLabel = (info.direct ? 'Direct' : 'Transitive') + ' \u00b7 ' + info.ecosystem;

        detailPanel.classList.add('active');
        detailName.style.color = '#333';
        detailName.textContent = info.name;

        while (detailType.firstChild) detailType.removeChild(detailType.firstChild);
        detailType.appendChild(document.createTextNode(typeLabel + ' '));
        var badge = document.createElement('span');
        badge.className = 'risk-badge risk-' + info.risk;
        badge.textContent = info.risk.charAt(0).toUpperCase() + info.risk.slice(1);
        detailType.appendChild(badge);

        mUpdated.textContent = yearStr;
        mMaintainers.textContent = info.maintainers;
        mDownloads.textContent = formatDownloads(info.weekly_downloads);
        mSize.textContent = formatSize(info.size_bytes);
        mStaleness.textContent = info.staleness + '%';
        mFragility.textContent = info.fragility + '%';
        mCriticality.textContent = info.criticality + '%';
        mDays.textContent = info.days_since_update || '\u2014';
        var note = info.ai_note || '';
        if (info.heuristic_risk) {{
          note = 'AI review changed risk from ' + info.heuristic_risk + '. ' + note;
        }}
        detailNote.textContent = note ? '\U0001F916 ' + note : '';
      }}
    }}

    if (hoveredBody && hoveredBody._blockData) {{
      var info = hoveredBody._blockData.info;
      var rect = canvas.getBoundingClientRect();
      var mx = mousePos.x * (rect.width / CANVAS_W) + rect.left;
      var my = mousePos.y * (rect.height / CANVAS_H) + rect.top;
      tooltip.textContent = '';
      var strong = document.createElement('strong');
      strong.textContent = info.name;
      tooltip.appendChild(strong);
      tooltip.appendChild(document.createElement('br'));
      tooltip.appendChild(document.createTextNode('Maintainers: ' + info.maintainers));
      tooltip.appendChild(document.createElement('br'));
      tooltip.appendChild(document.createTextNode('Last updated: ' + (info.last_updated_year ? '~' + info.last_updated_year : 'Unknown')));
      tooltip.style.display = 'block';
      tooltip.style.left = (mx + 14) + 'px';
      tooltip.style.top = (my - 10) + 'px';
    }} else {{
      tooltip.style.display = 'none';
    }}
  }});

  // --- Start ---
  Render.run(render);
  var runner = Runner.create();
  Runner.run(runner, engine);

}})();
</script>

</body>
</html>"""

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(full_html)

    return output_path
