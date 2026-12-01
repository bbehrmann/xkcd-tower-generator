"""Score dependencies and determine tower block properties."""

import math
from collections.abc import Callable
from dataclasses import dataclass
from .registry import PackageMetadata


# Block dimension bounds — width varies with package size, height is fixed.
MIN_BLOCK_WIDTH = 0.6  # never narrower than tall, or blocks tip over under physics
MAX_BLOCK_WIDTH = 2.5
DEFAULT_BLOCK_WIDTH = 1.0
EXAGGERATED_MIN_WIDTH = 0.2  # extra-narrow for the single smallest package
BLOCK_HEIGHT = 0.5


@dataclass
class BlockInfo:
    """A block in the dependency tower."""
    name: str
    ecosystem: str
    is_direct: bool

    # Raw metrics
    days_since_update: int = 0
    maintainer_count: int = 1
    size_bytes: int = 0
    weekly_downloads: int = 0

    # Computed scores (0.0 - 1.0)
    staleness_score: float = 0.0
    fragility_score: float = 0.0
    criticality_score: float = 0.0

    # Tower properties
    block_width: float = DEFAULT_BLOCK_WIDTH
    block_height: float = BLOCK_HEIGHT
    tower_layer: int = 0       # 0 = bottom (most critical)
    tower_column: int = 0      # horizontal position within layer
    risk_level: str = "normal" # "normal", "warning", "critical"

    # Display
    summary: str = ""
    label: str = ""

    # Optional Claude review (see ai.py)
    ai_note: str = ""
    heuristic_risk_level: str = ""  # set only when the AI review changed risk_level


def _clamp(val: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, val))


def score_staleness(days: int) -> float:
    if days <= 30:
        return 0.0
    elif days <= 90:
        return 0.1
    elif days <= 180:
        return 0.2
    elif days <= 365:
        return 0.4
    elif days <= 730:
        return 0.6
    elif days <= 1825:
        return 0.8
    else:
        return 1.0


def score_fragility(maintainer_count: int) -> float:
    if maintainer_count <= 1:
        return 1.0
    elif maintainer_count == 2:
        return 0.7
    elif maintainer_count <= 4:
        return 0.4
    elif maintainer_count <= 10:
        return 0.2
    else:
        return 0.05


def score_package(
    meta: PackageMetadata,
    is_direct: bool,
    reverse_deps: dict[str, set[str]],
    total_deps: int,
) -> BlockInfo:
    block = BlockInfo(
        name=meta.name,
        ecosystem=meta.ecosystem,
        is_direct=is_direct,
        days_since_update=meta.days_since_update,
        maintainer_count=meta.maintainer_count,
        size_bytes=meta.size_bytes,
        weekly_downloads=meta.weekly_downloads,
    )

    block.staleness_score = score_staleness(meta.days_since_update)
    block.fragility_score = score_fragility(meta.maintainer_count)

    # Criticality
    rev_count = len(reverse_deps.get(meta.name, set()))
    if total_deps > 0:
        block.criticality_score = rev_count / total_deps
    if is_direct:
        block.criticality_score = max(block.criticality_score, 0.3)

    # Risk level
    risk = block.staleness_score * 0.4 + block.fragility_score * 0.6
    if risk >= 0.7:
        block.risk_level = "critical"
    elif risk >= 0.4:
        block.risk_level = "warning"
    else:
        block.risk_level = "normal"

    # Summary label
    parts = [meta.name]
    if meta.latest_version:
        parts[0] += f" v{meta.latest_version}"
    if meta.days_since_update:
        if meta.days_since_update > 365:
            years = meta.days_since_update / 365
            parts.append(f"updated {years:.1f}y ago")
        else:
            parts.append(f"updated {meta.days_since_update}d ago")
    parts.append(f"{meta.maintainer_count} maintainer{'s' if meta.maintainer_count != 1 else ''}")
    if meta.weekly_downloads:
        if meta.weekly_downloads >= 1_000_000:
            parts.append(f"{meta.weekly_downloads/1_000_000:.1f}M dl/wk")
        elif meta.weekly_downloads >= 1_000:
            parts.append(f"{meta.weekly_downloads/1_000:.0f}K dl/wk")
        else:
            parts.append(f"{meta.weekly_downloads} dl/wk")
    block.summary = " | ".join(parts)
    block.label = meta.name

    return block


def build_reverse_dep_map(
    all_meta: dict[str, PackageMetadata],
    direct_names: set[str],
) -> dict[str, set[str]]:
    """Build a reverse dependency map.

    Direct deps are depended on by the project. Transitive deps are
    conservatively treated as depended on by one direct dep (not all of
    them), giving a more realistic criticality distribution.
    """
    reverse: dict[str, set[str]] = {}
    for name in direct_names:
        reverse.setdefault(name, set()).add("__project__")
    for name in all_meta:
        if name not in direct_names:
            reverse.setdefault(name, set()).add("__indirect__")
    return reverse


def compute_proportional_widths(blocks: list[BlockInfo], nebraska_name: str | None = None) -> None:
    """Set each block's width proportional to its package size.

    Uses a power curve (size^0.3) normalized to the median so that large
    packages are visibly wider than small ones — e.g. a 24 MB package will
    be roughly 4x wider than a 100 KB package.

    The single smallest package gets an exaggerated narrow width to
    emphasize the "one tiny thing holding everything up" XKCD #2347 effect.
    Pass ``nebraska_name`` to choose that package explicitly (e.g. from the
    AI review); otherwise it is picked heuristically.
    """
    import statistics

    if not blocks:
        return

    # Power curve: size^0.3 preserves dramatic differences while
    # preventing extreme outliers from dominating.
    POWER = 0.3
    sizes = [b.size_bytes for b in blocks if b.size_bytes > 0]
    median_pow = statistics.median(s ** POWER for s in sizes) if sizes else 0

    for b in blocks:
        if b.size_bytes > 0 and median_pow > 0:
            ratio = (b.size_bytes ** POWER) / median_pow
            b.block_width = max(MIN_BLOCK_WIDTH, min(MAX_BLOCK_WIDTH, ratio * DEFAULT_BLOCK_WIDTH))
        else:
            b.block_width = DEFAULT_BLOCK_WIDTH

    # Exaggerate the single highest-risk package (oldest, most fragile) to
    # make it visually tiny — the "one person in Nebraska" from XKCD #2347.
    # Among critical-risk blocks, pick the stalest; fall back to highest
    # combined risk if nothing is critical.
    critical = [b for b in blocks if b.risk_level == "critical"]
    chosen = [b for b in blocks if b.name == nebraska_name]
    if chosen:
        nebraska = chosen[0]
    elif critical:
        nebraska = max(critical, key=lambda b: b.staleness_score * 0.6 + b.fragility_score * 0.4)
    else:
        nebraska = max(blocks, key=lambda b: b.staleness_score * 0.6 + b.fragility_score * 0.4)
    nebraska.block_width = EXAGGERATED_MIN_WIDTH


def assign_tower_positions(blocks: list[BlockInfo]) -> list[BlockInfo]:
    """Assign tower positions as a rectangular tower with variable-width blocks.

    Uses greedy bin-packing with a uniform row budget so all layers are
    roughly the same width (rectangular shape, not pyramid). The most
    critical/fragile blocks go to the bottom layers.

    The single smallest block (exaggerated narrow one) is always placed at
    the far right of its layer so the annotation arrow can point to it
    without overlapping other blocks.
    """
    if not blocks:
        return blocks

    # Score blocks — most critical/fragile/stale go to the bottom
    def _foundation_score(b: BlockInfo) -> float:
        return (
            b.criticality_score * 0.3
            + b.fragility_score * 0.4
            + b.staleness_score * 0.3
        )
    sorted_blocks = sorted(blocks, key=_foundation_score, reverse=True)

    total_width = sum(b.block_width for b in sorted_blocks)
    total = len(sorted_blocks)

    # Target a rectangular tower: pick a row budget that gives roughly
    # sqrt(total) layers for a squarish overall shape.
    est_layers = max(2, math.ceil(math.sqrt(total)))
    row_budget = total_width / est_layers
    # Ensure the budget fits at least the widest block
    row_budget = max(row_budget, max(b.block_width for b in sorted_blocks))

    # The narrowest block (exaggerated one) must go on layer 0 (bottom),
    # far right, so the annotation arrow doesn't overlap the tower.
    narrowest = min(blocks, key=lambda b: b.block_width)

    # Pull the narrowest out of sorted order — we'll insert it into layer 0
    remaining = [b for b in sorted_blocks if b is not narrowest]

    # Greedy layer-filling with uniform row budget
    layers: list[list[BlockInfo]] = []
    current_layer: list[BlockInfo] = []
    current_width = 0.0

    for b in remaining:
        if current_layer and current_width + b.block_width > row_budget:
            layers.append(current_layer)
            current_layer = []
            current_width = 0.0
        current_layer.append(b)
        current_width += b.block_width

    if current_layer:
        layers.append(current_layer)

    # Greedy packing leaves rows of slightly different widths. Order them
    # widest-first so every row sits entirely over the row below it; with
    # physics on, a row that overhangs the one beneath sheds its edge blocks
    # and brings the tower down on its own. The sort is stable, so rows of
    # equal width keep their most-critical-at-the-bottom order.
    layers.sort(key=lambda layer: sum(b.block_width for b in layer), reverse=True)

    # Insert narrowest into layer 0
    if layers:
        layers[0].append(narrowest)
    else:
        layers.append([narrowest])

    # Assign positions — within each layer, place wider blocks toward the
    # center; narrowest always goes to the far right of layer 0.
    for layer_idx, layer_blocks in enumerate(layers):
        # Sort by width descending, then interleave center-out
        by_width = sorted(layer_blocks, key=lambda b: b.block_width, reverse=True)
        n = len(by_width)
        result = [None] * n
        mid = n // 2
        left = mid
        right = mid + 1
        for i, b in enumerate(by_width):
            if i % 2 == 0:
                result[left] = b
                left -= 1
            else:
                if right < n:
                    result[right] = b
                    right += 1
                else:
                    result[left] = b
                    left -= 1
        ordered = [b for b in result if b is not None]

        # Ensure the narrowest is at the far right of layer 0
        if narrowest in ordered:
            ordered.remove(narrowest)
            ordered.append(narrowest)

        for col, b in enumerate(ordered):
            b.tower_layer = layer_idx
            b.tower_column = col

    return sorted_blocks


def score_all(
    project_deps,
    metadata: dict[str, PackageMetadata],
    refine: Callable[[list[BlockInfo]], str | None] | None = None,
) -> list[BlockInfo]:
    """Score every dependency and lay out the tower.

    ``refine`` runs after per-package scoring and before layout. It may adjust
    blocks in place and returns the name of the package to feature as the
    "Nebraska" block, or None to keep the heuristic choice.
    """
    direct_names = {d.name for d in project_deps.direct}
    reverse_deps = build_reverse_dep_map(metadata, direct_names)

    total_deps = len(metadata)
    blocks = []
    for dep in project_deps.all_deps:
        meta = metadata.get(dep.name)
        if not meta:
            continue
        block = score_package(meta, dep.is_direct, reverse_deps, total_deps)
        blocks.append(block)

    nebraska_name = refine(blocks) if refine else None
    compute_proportional_widths(blocks, nebraska_name)
    blocks = assign_tower_positions(blocks)
    return blocks
