"""Generate XKCD-style dependency tower visualizations."""

import random
import textwrap
from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # non-interactive backend
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.patches import FancyBboxPatch

from .scoring import BlockInfo


# Color schemes for risk levels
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


def generate_tower_image(
    blocks: list[BlockInfo],
    output_path: str = "dependency_tower.png",
    title: str = "YOUR PROJECT",
    dpi: int = 150,
) -> str:
    """Generate an XKCD-style dependency tower PNG."""
    if not blocks:
        print("No dependencies to visualize.")
        return ""

    with plt.xkcd(scale=1, length=100, randomness=2):
        # Group blocks by layer
        layers: dict[int, list[BlockInfo]] = {}
        for b in blocks:
            layers.setdefault(b.tower_layer, []).append(b)

        max_layer = max(layers.keys()) if layers else 0
        num_layers = max_layer + 1

        # Scale everything to unit coordinates then size the figure
        BLOCK_HEIGHT = 0.55
        LAYER_GAP = 0.12
        layer_total_h = BLOCK_HEIGHT + LAYER_GAP

        # Find the widest layer to set x-axis scale
        max_layer_width = 0.0
        for layer_blocks in layers.values():
            w = sum(b.block_width for b in layer_blocks) + 0.08 * (len(layer_blocks) - 1)
            max_layer_width = max(max_layer_width, w)

        PLOT_WIDTH = max(max_layer_width + 4.0, 10.0)  # extra room for annotations
        CENTER_X = PLOT_WIDTH / 2 - 1.0  # shift left to leave annotation room on right
        PLOT_HEIGHT = num_layers * layer_total_h + 3.0

        # Figure aspect ratio: aim for roughly comic-panel proportions
        fig_width = 14
        fig_height = max(10, min(28, fig_width * (PLOT_HEIGHT / PLOT_WIDTH)))

        fig, ax = plt.subplots(1, 1, figsize=(fig_width, fig_height))
        ax.set_xlim(-1, PLOT_WIDTH - 1)
        ax.set_ylim(-1.2, PLOT_HEIGHT - 1)
        ax.set_aspect("equal")
        ax.axis("off")

        # Draw ground / platform
        platform_width = max_layer_width + 1.5
        platform_x = CENTER_X - platform_width / 2
        platform = FancyBboxPatch(
            (platform_x, -0.5), platform_width, 0.35,
            boxstyle="round,pad=0.05",
            facecolor="#AAAAAA",
            edgecolor="#555555",
            linewidth=2.5,
        )
        ax.add_patch(platform)

        # Track positions for annotation arrows
        critical_blocks_pos = []

        # Draw each layer
        for layer_idx in range(num_layers):
            layer_blocks = layers.get(layer_idx, [])
            if not layer_blocks:
                continue

            y = layer_idx * layer_total_h

            # Calculate total width of blocks in this layer
            total_width = sum(b.block_width for b in layer_blocks)
            gap_width = 0.08 * (len(layer_blocks) - 1) if len(layer_blocks) > 1 else 0
            total_with_gaps = total_width + gap_width

            # Center the layer
            x = CENTER_X - total_with_gaps / 2

            for block in layer_blocks:
                # Slight random wobble for hand-drawn feel
                random.seed(hash(block.name) % 2**31)
                wobble_x = random.uniform(-0.02, 0.02)
                wobble_y = random.uniform(-0.015, 0.015)

                bx = x + wobble_x
                by = y + wobble_y

                color = COLORS[block.risk_level]
                edge_color = EDGE_COLORS[block.risk_level]

                rect = FancyBboxPatch(
                    (bx, by), block.block_width, BLOCK_HEIGHT,
                    boxstyle="round,pad=0.02",
                    facecolor=color,
                    edgecolor=edge_color,
                    linewidth=1.5,
                )
                ax.add_patch(rect)

                # Label inside block — fit text to block width
                label = block.label
                max_chars = int(block.block_width * 8)
                if len(label) > max_chars:
                    label = label[:max_chars - 1] + "…"

                fontsize = min(9.5, max(5.5, block.block_width * 5.0))

                ax.text(
                    bx + block.block_width / 2,
                    by + BLOCK_HEIGHT / 2,
                    label,
                    ha="center", va="center",
                    fontsize=fontsize,
                    fontweight="bold" if block.risk_level == "critical" else "normal",
                    color="#333333",
                    clip_on=True,
                )

                # Track critical blocks for annotations
                if block.risk_level == "critical":
                    critical_blocks_pos.append((
                        bx + block.block_width / 2,
                        by + BLOCK_HEIGHT / 2,
                        block,
                    ))

                x += block.block_width + 0.08

        # --- Title with bracket at top ---
        top_y = num_layers * layer_total_h + 0.3
        bracket_half = min(max_layer_width / 2 + 0.3, PLOT_WIDTH / 2 - 1)

        # Bracket lines
        brace_left = CENTER_X - bracket_half
        brace_right = CENTER_X + bracket_half
        brace_top = top_y + 0.15

        ax.plot([brace_left, brace_left], [top_y - 0.3, brace_top], color="#333", lw=1.8)
        ax.plot([brace_right, brace_right], [top_y - 0.3, brace_top], color="#333", lw=1.8)
        ax.plot([brace_left, brace_right], [brace_top, brace_top], color="#333", lw=1.8)

        ax.text(
            CENTER_X, brace_top + 0.25,
            title,
            fontsize=13, fontweight="bold",
            ha="center", va="bottom",
            color="#333333",
        )

        # --- Annotate the most critical block at the base ---
        if critical_blocks_pos:
            # Pick the critical block on the lowest layer
            critical_blocks_pos.sort(key=lambda t: t[1])
            cx, cy, cblock = critical_blocks_pos[0]

            # Build annotation text in XKCD style
            annotation_lines = []
            if cblock.maintainer_count <= 1:
                annotation_lines.append("A PROJECT SOME")
                annotation_lines.append("RANDOM PERSON")
                if cblock.days_since_update > 1825:
                    years = int(cblock.days_since_update / 365)
                    annotation_lines.append("HAS BEEN THANKLESSLY")
                    annotation_lines.append(f"MAINTAINING SINCE ~{2026 - years}")
                elif cblock.days_since_update > 365:
                    annotation_lines.append("HAS BEEN THANKLESSLY")
                    annotation_lines.append("MAINTAINING")
                else:
                    annotation_lines.append("IS MASS-MAINTAINING")
            else:
                annotation_lines.append(f"{cblock.maintainer_count} PEOPLE")
                if cblock.days_since_update > 365:
                    annotation_lines.append("QUIETLY MAINTAINING")
                    annotation_lines.append("THIS SINCE FOREVER")
                else:
                    annotation_lines.append("QUIETLY MAINTAINING")
                    annotation_lines.append("THIS CRITICAL PIECE")

            # Place annotation to the right of the tower
            ann_x = CENTER_X + max_layer_width / 2 + 1.2
            ann_y = cy

            ax.annotate(
                "\n".join(annotation_lines),
                xy=(cx, cy),
                xytext=(ann_x, ann_y),
                fontsize=9,
                ha="left",
                va="center",
                arrowprops=dict(
                    arrowstyle="->",
                    color="#333333",
                    lw=1.5,
                    connectionstyle="arc3,rad=-0.2",
                ),
                bbox=dict(boxstyle="round,pad=0.3", facecolor="white", edgecolor="none"),
            )

        # --- Legend at bottom ---
        legend_y = -1.0
        legend_items = [
            (COLORS["normal"], "Well-maintained"),
            (COLORS["warning"], "Getting stale / few maintainers"),
            (COLORS["critical"], "Critical risk (old + solo maintainer)"),
        ]
        legend_x_start = CENTER_X - 4.0
        for i, (color, desc) in enumerate(legend_items):
            lx = legend_x_start + i * 3.2
            ax.add_patch(mpatches.Rectangle(
                (lx, legend_y), 0.3, 0.2,
                facecolor=color, edgecolor="#666", linewidth=1,
            ))
            ax.text(lx + 0.4, legend_y + 0.1, desc, fontsize=7, va="center")

        plt.tight_layout()
        plt.savefig(output_path, dpi=dpi, bbox_inches="tight", facecolor="white")
        plt.close()

    return output_path


def generate_text_report(blocks: list[BlockInfo]) -> str:
    """Generate a text-based tower listing."""
    if not blocks:
        return "No dependencies found."

    lines = []
    lines.append("=" * 80)
    lines.append("XKCD #2347 DEPENDENCY TOWER REPORT")
    lines.append("=" * 80)

    # Group by layer
    layers: dict[int, list[BlockInfo]] = {}
    for b in blocks:
        layers.setdefault(b.tower_layer, []).append(b)

    max_layer = max(layers.keys()) if layers else 0

    # Print from top to bottom (highest layer first)
    for layer_idx in range(max_layer, -1, -1):
        layer_blocks = layers.get(layer_idx, [])
        if not layer_blocks:
            continue

        layer_label = "TOP" if layer_idx == max_layer else (
            "FOUNDATION" if layer_idx == 0 else f"LAYER {layer_idx}"
        )
        lines.append("")
        lines.append(f"--- {layer_label} {'─' * (70 - len(layer_label))}")

        for b in sorted(layer_blocks, key=lambda x: x.block_width, reverse=True):
            risk_marker = {
                "critical": "🔴",
                "warning": "🟡",
                "normal": "🟢",
            }[b.risk_level]

            width_bar = "█" * max(1, int(b.block_width * 4))
            direct_marker = "[DIRECT]" if b.is_direct else "[transitive]"

            lines.append(f"  {risk_marker} {b.summary}")
            lines.append(f"     {direct_marker}  Block size: [{width_bar:<12}]  "
                        f"Fragility: {b.fragility_score:.1%}  "
                        f"Staleness: {b.staleness_score:.1%}  "
                        f"Criticality: {b.criticality_score:.1%}")

    # Summary stats
    lines.append("")
    lines.append("=" * 80)
    lines.append("SUMMARY")
    lines.append("-" * 80)
    total = len(blocks)
    critical = sum(1 for b in blocks if b.risk_level == "critical")
    warning = sum(1 for b in blocks if b.risk_level == "warning")
    normal = total - critical - warning

    lines.append(f"  Total dependencies: {total}")
    lines.append(f"  🟢 Well-maintained:  {normal}")
    lines.append(f"  🟡 Getting stale:    {warning}")
    lines.append(f"  🔴 Critical risk:    {critical}")

    if critical:
        lines.append("")
        lines.append("  ⚠️  NEBRASKA ALERT: The following packages are critical risks —")
        lines.append("     old, few maintainers, and your project depends on them:")
        for b in blocks:
            if b.risk_level == "critical":
                lines.append(f"     → {b.name} ({b.maintainer_count} maintainer, "
                           f"{b.days_since_update}d since update)")

    lines.append("=" * 80)
    return "\n".join(lines)
