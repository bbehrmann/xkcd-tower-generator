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
    LAYER_GAP = 2
    PADDING = 60

    # Group blocks by layer
    layers: dict[int, list[BlockInfo]] = {}
    for b in blocks:
        layers.setdefault(b.tower_layer, []).append(b)

    max_layer = max(layers.keys()) if layers else 0
    num_layers = max_layer + 1

    # Compute max layer pixel width
    max_layer_px = 0
    for lb in layers.values():
        row_w = sum(b.block_width * PX_PER_UNIT for b in lb) + max(0, len(lb) - 1) * BLOCK_GAP
        max_layer_px = max(max_layer_px, row_w)

    total_tower_h = num_layers * (BLOCK_H_PX + LAYER_GAP)

    ANNOTATION_MARGIN = 260  # right-side space for annotation text
    canvas_w = int(max_layer_px + PADDING * 2 + ANNOTATION_MARGIN)
    canvas_h = int(total_tower_h + PADDING * 2 + 120)
    center_x = PADDING + max_layer_px / 2

    # Find the narrowest block (the exaggerated one) — it's always placed
    # at the far right of its layer by assign_tower_positions, so the
    # annotation arrow won't overlap other blocks.
    narrowest_block = min(blocks, key=lambda b: b.block_width)

    # Build block data as JSON for Matter.js
    block_data_list = []
    annotation_target = None

    for layer_idx in range(num_layers):
        layer_blocks = layers.get(layer_idx, [])
        if not layer_blocks:
            continue

        # Sort by column so blocks render left-to-right in assigned order
        # (narrowest block is last column = far right)
        layer_blocks.sort(key=lambda b: b.tower_column)

        n = len(layer_blocks)
        row_w = sum(b.block_width * PX_PER_UNIT for b in layer_blocks) + max(0, n - 1) * BLOCK_GAP

        # Y: layer 0 at bottom
        y = canvas_h - PADDING - (layer_idx + 1) * (BLOCK_H_PX + LAYER_GAP)
        x = center_x - row_w / 2

        for block in layer_blocks:
            block_w_px = block.block_width * PX_PER_UNIT
            bid = f"block-{block.name.replace('@', '_at_').replace('/', '_')}"
            color = COLORS[block.risk_level]
            edge = EDGE_COLORS[block.risk_level]
            hover = HOVER_COLORS[block.risk_level]
            td = _block_tooltip_data(block)

            # Slight wobble for hand-stacked feel
            rng = random.Random(hash(block.name) % 2**31)
            wobble_x = rng.uniform(-1.2, 1.2)
            wobble_y = rng.uniform(-0.5, 0.5)
            bx = x + wobble_x
            by = y + wobble_y

            block_data_list.append({
                "id": bid,
                "x": round(bx + block_w_px / 2, 1),  # center x for Matter.js
                "y": round(by + BLOCK_H_PX / 2, 1),   # center y for Matter.js
                "width": round(block_w_px, 1),
                "height": BLOCK_H_PX,
                "color": color,
                "edge": edge,
                "hover": hover,
                "label": block.label,
                "risk": block.risk_level,
                "info": td,
            })

            # Track the narrowest block for annotation
            if block is narrowest_block:
                annotation_target = {
                    "cx": round(bx + block_w_px / 2, 1),
                    "cy": round(by + BLOCK_H_PX / 2, 1),
                    "layer": layer_idx,
                    "name": block.name,
                    "maintainers": block.maintainer_count,
                    "days": block.days_since_update,
                    "lines": list(caption or []),
                }

            x += block_w_px + BLOCK_GAP

    # Platform
    plat_w = max_layer_px + 60
    plat_x = center_x
    plat_y = canvas_h - PADDING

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
  .tower-container canvas {{ border-radius: 8px; }}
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
  var PLAT_Y = {plat_y:.1f};
  var PLAT_W = {plat_w:.1f};
  var TITLE = {title_json};
  var CURRENT_YEAR = {current_year};

  // --- Matter.js setup ---
  var Engine = Matter.Engine,
      Render = Matter.Render,
      Runner = Matter.Runner,
      Bodies = Matter.Bodies,
      Body = Matter.Body,
      Sleeping = Matter.Sleeping,
      Composite = Matter.Composite,
      Mouse = Matter.Mouse,
      MouseConstraint = Matter.MouseConstraint,
      Events = Matter.Events,
      Query = Matter.Query;

  var canvas = document.getElementById('tower-canvas');

  // Enable sleeping so bodies rest without being static
  var engine = Engine.create({{
    gravity: {{ x: 0, y: 1.5 }},
    enableSleeping: true,
  }});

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

  // --- Ground platform ---
  var ground = Bodies.rectangle(PLAT_X, PLAT_Y + 10, PLAT_W, 20, {{
    isStatic: true,
    render: {{ fillStyle: '#AAAAAA', strokeStyle: '#555555', lineWidth: 2 }},
    chamfer: {{ radius: 3 }},
    label: '__ground__',
  }});

  // Invisible walls
  var wallL = Bodies.rectangle(-10, CANVAS_H / 2, 20, CANVAS_H * 2, {{
    isStatic: true, render: {{ visible: false }}, label: '__wall__',
  }});
  var wallR = Bodies.rectangle(CANVAS_W + 10, CANVAS_H / 2, 20, CANVAS_H * 2, {{
    isStatic: true, render: {{ visible: false }}, label: '__wall__',
  }});
  // Floor below ground to catch falling blocks
  var floor = Bodies.rectangle(CANVAS_W / 2, CANVAS_H + 50, CANVAS_W * 3, 100, {{
    isStatic: true, render: {{ visible: false }}, label: '__floor__',
  }});

  Composite.add(engine.world, [ground, wallL, wallR, floor]);

  // --- Create block bodies as sleeping (not static) ---
  // Sleeping bodies stay still until something collides with them.
  // This avoids the explosive overlap-resolution that happens when
  // switching many bodies from static to dynamic at once.
  var blockBodies = [];
  BLOCK_DATA.forEach(function(b) {{
    var body = Bodies.rectangle(b.x, b.y, b.width, b.height, {{
      chamfer: {{ radius: 3 }},
      render: {{
        fillStyle: b.color,
        strokeStyle: b.edge,
        lineWidth: 1.5,
      }},
      friction: 0.9,
      frictionStatic: 2.0,
      restitution: 0.05,
      density: 0.005,
      label: b.id,
      isSleeping: true,
    }});
    body._blockData = b;
    blockBodies.push(body);
    Composite.add(engine.world, body);
  }});

  // --- Mouse interaction ---
  var mouse = Mouse.create(render.canvas);
  var mouseConstraint = MouseConstraint.create(engine, {{
    mouse: mouse,
    constraint: {{
      stiffness: 0.2,
      render: {{ visible: false }},
    }}
  }});
  Composite.add(engine.world, mouseConstraint);
  render.mouse = mouse;

  // Wake up the dragged body (sleeping neighbours wake naturally on collision)
  Events.on(mouseConstraint, 'startdrag', function(e) {{
    if (e.body) {{
      Sleeping.set(e.body, false);
    }}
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

    // Draw block labels
    blockBodies.forEach(function(body) {{
      if (!body._blockData) return;
      var b = body._blockData;
      ctx.save();
      ctx.translate(body.position.x, body.position.y);
      ctx.rotate(body.angle);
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
      blockBodies.forEach(function(b) {{
        if (b._blockData && b._blockData.info && b._blockData.info.name === ANNOTATION.name) {{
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
    var bodies = Composite.allBodies(engine.world);
    var found = Query.point(bodies, mousePos);
    var newHovered = null;

    for (var i = 0; i < found.length; i++) {{
      if (found[i]._blockData) {{
        newHovered = found[i];
        break;
      }}
    }}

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
