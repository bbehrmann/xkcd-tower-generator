"""Generate an interactive HTML/SVG dependency tower with hover tooltips."""

import html
import json
import random
from .scoring import BlockInfo

COLORS = {
    "normal": "#D4D4D4",
    "warning": "#FFD699",
    "critical": "#FF9999",
}

EDGE_COLORS = {
    "normal": "#888888",
    "warning": "#CC8800",
    "critical": "#CC3333",
}

HOVER_COLORS = {
    "normal": "#BEBEBE",
    "warning": "#FFCA70",
    "critical": "#FF7777",
}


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
    }
    if block.days_since_update:
        data["last_updated_year"] = 2026 - (block.days_since_update // 365)
    return data


def generate_html_tower(
    blocks: list[BlockInfo],
    output_path: str = "dependency_tower.html",
    title: str = "YOUR PROJECT",
) -> str:
    """Generate a standalone interactive HTML file with SVG tower."""
    if not blocks:
        return ""

    # --- Layout constants (SVG pixels) ---
    BLOCK_W_PX = 56   # uniform block width
    BLOCK_H_PX = 32   # uniform block height
    BLOCK_GAP = 3      # gap between blocks in a row
    LAYER_GAP = 2      # gap between layers
    PADDING = 60

    # Group blocks by layer
    layers: dict[int, list[BlockInfo]] = {}
    for b in blocks:
        layers.setdefault(b.tower_layer, []).append(b)

    max_layer = max(layers.keys()) if layers else 0
    num_layers = max_layer + 1

    # Layer 0 is widest (bottom), each layer above is narrower → pyramid
    max_blocks_in_layer = max(len(lb) for lb in layers.values()) if layers else 1
    max_layer_px = max_blocks_in_layer * BLOCK_W_PX + (max_blocks_in_layer - 1) * BLOCK_GAP
    total_tower_h = num_layers * (BLOCK_H_PX + LAYER_GAP)

    svg_w = max_layer_px + PADDING * 2 + 320
    svg_h = total_tower_h + PADDING * 2 + 80
    center_x = PADDING + max_layer_px / 2

    # Build SVG elements — layer 0 at bottom of SVG
    svg_rects = []
    critical_annotation = None

    for layer_idx in range(num_layers):
        layer_blocks = layers.get(layer_idx, [])
        if not layer_blocks:
            continue

        n = len(layer_blocks)
        row_w = n * BLOCK_W_PX + (n - 1) * BLOCK_GAP

        # Y: layer 0 at bottom
        y = svg_h - PADDING - (layer_idx + 1) * (BLOCK_H_PX + LAYER_GAP)
        x = center_x - row_w / 2

        for block in layer_blocks:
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

            svg_rects.append(
                f'<rect id="{html.escape(bid)}" class="dep-block" '
                f'x="{bx:.1f}" y="{by:.1f}" '
                f'width="{BLOCK_W_PX}" height="{BLOCK_H_PX}" '
                f'rx="3" ry="3" '
                f'fill="{color}" stroke="{edge}" stroke-width="1.5" '
                f'data-hover="{hover}" data-fill="{color}" '
                f'data-info=\'{html.escape(json.dumps(td))}\' '
                f'/>'
            )

            if block.risk_level == "critical":
                if critical_annotation is None or layer_idx < critical_annotation[2]:
                    critical_annotation = (bx + BLOCK_W_PX / 2, by + BLOCK_H_PX / 2, layer_idx, block)

            x += BLOCK_W_PX + BLOCK_GAP

    # Platform
    plat_w = max_layer_px + 60
    plat_x = center_x - plat_w / 2
    plat_y = svg_h - PADDING - 4
    platform_svg = (
        f'<rect x="{plat_x:.1f}" y="{plat_y:.1f}" width="{plat_w:.1f}" height="10" '
        f'rx="3" fill="#AAAAAA" stroke="#555" stroke-width="2"/>'
    )

    # Title bracket at top
    top_y = PADDING - 30
    bracket_half = min(max_layer_px / 2 + 20, svg_w / 2 - 80)
    title_svg = (
        f'<line x1="{center_x - bracket_half:.1f}" y1="{top_y + 20}" '
        f'x2="{center_x - bracket_half:.1f}" y2="{top_y}" stroke="#333" stroke-width="2"/>'
        f'<line x1="{center_x + bracket_half:.1f}" y1="{top_y + 20}" '
        f'x2="{center_x + bracket_half:.1f}" y2="{top_y}" stroke="#333" stroke-width="2"/>'
        f'<line x1="{center_x - bracket_half:.1f}" y1="{top_y}" '
        f'x2="{center_x + bracket_half:.1f}" y2="{top_y}" stroke="#333" stroke-width="2"/>'
        f'<text x="{center_x:.1f}" y="{top_y - 8}" text-anchor="middle" '
        f'font-size="18px" font-weight="bold" fill="#333" '
        f'font-family="\'xkcd Script\', \'Comic Neue\', \'Comic Sans MS\', cursive">'
        f'{html.escape(title)}</text>'
    )

    # Annotation arrow for most critical block
    annotation_svg = ""
    if critical_annotation:
        cx, cy, _, cblock = critical_annotation
        ann_x = center_x + max_layer_px / 2 + 30
        ann_y = cy

        if cblock.maintainer_count <= 1 and cblock.days_since_update > 365:
            years = cblock.days_since_update // 365
            ann_lines = [
                "A PROJECT SOME RANDOM PERSON",
                "HAS BEEN THANKLESSLY",
                f"MAINTAINING SINCE ~{2026 - years}",
            ]
        elif cblock.maintainer_count <= 1:
            ann_lines = [
                "A PROJECT SOME RANDOM",
                "PERSON IS QUIETLY MAINTAINING",
            ]
        else:
            ann_lines = [
                f"{cblock.maintainer_count} PEOPLE QUIETLY",
                "MAINTAINING THIS CRITICAL PIECE",
            ]

        annotation_svg = (
            f'<line x1="{cx:.1f}" y1="{cy:.1f}" x2="{ann_x:.1f}" y2="{ann_y:.1f}" '
            f'stroke="#333" stroke-width="1.5" marker-end="url(#arrowhead)"/>'
        )
        for i, line in enumerate(ann_lines):
            annotation_svg += (
                f'<text x="{ann_x + 10:.1f}" y="{ann_y - 10 + i * 16:.1f}" '
                f'font-size="11px" fill="#333" '
                f'font-family="\'xkcd Script\', \'Comic Neue\', \'Comic Sans MS\', cursive">'
                f'{html.escape(line)}</text>'
            )

    # Build legend
    legend_y = svg_h - 18
    legend_items = [
        (COLORS["normal"], "Well-maintained"),
        (COLORS["warning"], "Getting stale / few maintainers"),
        (COLORS["critical"], "Critical risk (old + solo maintainer)"),
    ]
    legend_svg = ""
    lx = PADDING
    for color, desc in legend_items:
        legend_svg += (
            f'<rect x="{lx}" y="{legend_y}" width="14" height="14" rx="2" '
            f'fill="{color}" stroke="#666" stroke-width="1"/>'
            f'<text x="{lx + 20}" y="{legend_y + 11}" font-size="11px" fill="#555" '
            f'font-family="sans-serif">{html.escape(desc)}</text>'
        )
        lx += 20 + len(desc) * 6.5 + 30

    # --- Assemble full SVG ---
    svg_content = "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{svg_w:.0f}" height="{svg_h:.0f}" '
        f'viewBox="0 0 {svg_w:.0f} {svg_h:.0f}" '
        f'style="background: white; font-family: \'Comic Neue\', \'Comic Sans MS\', cursive;">',
        '  <defs>',
        '    <marker id="arrowhead" markerWidth="8" markerHeight="6" refX="8" refY="3" orient="auto">',
        '      <polygon points="0 0, 8 3, 0 6" fill="#333"/>',
        '    </marker>',
        '    <!-- Hand-drawn wobble filter -->',
        '    <filter id="sketchy" x="-2%" y="-2%" width="104%" height="104%">',
        '      <feTurbulence type="turbulence" baseFrequency="0.03" numOctaves="3" seed="1" result="noise"/>',
        '      <feDisplacementMap in="SourceGraphic" in2="noise" scale="1.8" xChannelSelector="R" yChannelSelector="G"/>',
        '    </filter>',
        '  </defs>',
        '  <g filter="url(#sketchy)">',
        f'  {platform_svg}',
        f'  {title_svg}',
        "\n".join(f"  {r}" for r in svg_rects),
        f'  {annotation_svg}',
        '  </g>',
        f'  {legend_svg}',
        '</svg>',
    ])

    # Summary stats for the header
    total = len(blocks)
    critical = sum(1 for b in blocks if b.risk_level == "critical")
    warning = sum(1 for b in blocks if b.risk_level == "warning")
    normal = total - critical - warning

    nebraska_blocks = sorted(
        [b for b in blocks if b.risk_level == "critical"],
        key=lambda b: b.days_since_update,
        reverse=True,
    )[:10]

    nebraska_html_parts = []
    for b in nebraska_blocks:
        years_ago = b.days_since_update // 365
        year_label = f"~{2026 - years_ago}" if years_ago else "recently"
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

    full_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)} — Dependency Tower</title>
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
  }}
  header h1 {{ font-size: 20px; font-weight: 700; }}
  header .stats {{
    display: flex; gap: 18px; font-size: 13px; color: #666;
  }}
  header .stats .stat {{ display: flex; align-items: center; gap: 5px; }}
  header .stats .dot {{
    width: 10px; height: 10px; border-radius: 50%; display: inline-block;
  }}
  .main {{ display: flex; flex: 1; overflow: hidden; }}
  .tower-container {{
    flex: 1; overflow: auto; padding: 20px;
    display: flex; justify-content: center;
  }}
  .tower-container svg {{ max-width: 100%; height: auto; }}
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
  #tooltip {{
    display: none; position: fixed;
    background: rgba(30,30,30,0.92); color: white;
    padding: 10px 14px; border-radius: 8px; font-size: 12px;
    pointer-events: none; z-index: 1000; max-width: 280px;
    box-shadow: 0 4px 12px rgba(0,0,0,0.3); line-height: 1.5;
  }}
  .dep-block {{ cursor: pointer; transition: filter 0.1s; }}
  .dep-block:hover {{ filter: brightness(0.92); }}
  @media (max-width: 800px) {{ .sidebar {{ display: none; }} }}
</style>
</head>
<body>

<header>
  <h1>XKCD #2347 &mdash; {html.escape(title)}</h1>
  <div class="stats">
    <div class="stat"><span class="dot" style="background:#D4D4D4"></span> {normal} healthy</div>
    <div class="stat"><span class="dot" style="background:#FFD699"></span> {warning} stale</div>
    <div class="stat"><span class="dot" style="background:#FF9999"></span> {critical} critical</div>
    <div class="stat" style="color:#333; font-weight:600;">{total} total deps</div>
  </div>
</header>

<div class="main">
  <div class="tower-container">
    {svg_content}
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
    </div>

    <div class="sidebar-section">
      <h3>Nebraska Alert &mdash; Top Risks</h3>
      {nebraska_section}
    </div>

    <div class="sidebar-section">
      <h3>About</h3>
      <div style="font-size:12px; color:#777; line-height:1.6;">
        Inspired by <a href="https://xkcd.com/2347/" target="_blank" rel="noopener noreferrer"
        style="color:#555;">XKCD #2347</a>.
        Block area is proportional to package size.
        Shapes vary randomly for an organic, hand-stacked look.
        Position in tower reflects criticality &amp; risk &mdash;
        the most fragile, critical dependencies form the foundation.
        Hover over any block for details.
      </div>
    </div>
  </div>
</div>

<div id="tooltip"></div>

<script>
(function() {{
  'use strict';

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

  function updateDetail(info) {{
    var yearStr = info.last_updated_year ? '~' + info.last_updated_year : 'Unknown';
    var typeLabel = (info.direct ? 'Direct' : 'Transitive') + ' \u00b7 ' + info.ecosystem;

    detailPanel.classList.add('active');
    detailName.style.color = '#333';
    detailName.textContent = info.name;

    // Clear and rebuild type line with badge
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
  }}

  function updateTooltip(info) {{
    var yearStr = info.last_updated_year ? '~' + info.last_updated_year : 'Unknown';
    tooltip.textContent = '';

    var b = document.createElement('strong');
    b.textContent = info.name;
    tooltip.appendChild(b);
    tooltip.appendChild(document.createElement('br'));
    tooltip.appendChild(document.createTextNode('Last updated: ' + yearStr));
    tooltip.appendChild(document.createElement('br'));
    tooltip.appendChild(document.createTextNode('Maintainers: ' + info.maintainers));

    tooltip.style.display = 'block';
  }}

  document.querySelectorAll('.dep-block').forEach(function(el) {{
    var info = JSON.parse(el.getAttribute('data-info'));

    el.addEventListener('mouseenter', function() {{
      el.setAttribute('fill', el.getAttribute('data-hover'));
      updateDetail(info);
      updateTooltip(info);
    }});

    el.addEventListener('mousemove', function(e) {{
      tooltip.style.left = (e.clientX + 14) + 'px';
      tooltip.style.top = (e.clientY - 10) + 'px';
    }});

    el.addEventListener('mouseleave', function() {{
      el.setAttribute('fill', el.getAttribute('data-fill'));
      tooltip.style.display = 'none';
    }});
  }});
}})();
</script>

</body>
</html>"""

    with open(output_path, "w") as f:
        f.write(full_html)

    return output_path
