"""Score dependencies and determine tower block properties."""

import math
from dataclasses import dataclass
from .registry import PackageMetadata


# Block dimension bounds — width varies with package size, height is fixed.
MIN_BLOCK_WIDTH = 0.4
MAX_BLOCK_WIDTH = 2.5
DEFAULT_BLOCK_WIDTH = 1.0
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
    size_score: float = 0.0
    popularity_score: float = 0.0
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
    all_meta: dict[str, PackageMetadata],
    reverse_deps: dict[str, set[str]],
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

    # Size score (log-normalized)
    all_sizes = [m.size_bytes for m in all_meta.values() if m.size_bytes > 0]
    if all_sizes and meta.size_bytes > 0:
        log_sizes = [math.log1p(s) for s in all_sizes]
        min_log, max_log = min(log_sizes), max(log_sizes)
        if max_log > min_log:
            block.size_score = (math.log1p(meta.size_bytes) - min_log) / (max_log - min_log)
        else:
            block.size_score = 0.5
    else:
        block.size_score = 0.05

    # Popularity
    all_downloads = [m.weekly_downloads for m in all_meta.values() if m.weekly_downloads > 0]
    if all_downloads and meta.weekly_downloads > 0:
        max_dl = max(all_downloads)
        block.popularity_score = meta.weekly_downloads / max_dl if max_dl else 0.0

    # Criticality
    rev_count = len(reverse_deps.get(meta.name, set()))
    total_deps = len(all_meta)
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
    reverse: dict[str, set[str]] = {}
    for name in all_meta:
        if name not in direct_names:
            reverse.setdefault(name, set()).update(direct_names)
    for name in direct_names:
        reverse.setdefault(name, set()).add("__project__")
    return reverse


def compute_proportional_widths(blocks: list[BlockInfo]) -> None:
    """Set each block's width proportional to its package size (log-scaled, median-normalized)."""
    import statistics

    sizes = [b.size_bytes for b in blocks if b.size_bytes > 0]
    if not sizes:
        return

    log_sizes = [math.log1p(s) for s in sizes]
    median_log = statistics.median(log_sizes)
    if median_log <= 0:
        return

    for b in blocks:
        if b.size_bytes > 0:
            ratio = math.log1p(b.size_bytes) / median_log
            b.block_width = max(MIN_BLOCK_WIDTH, min(MAX_BLOCK_WIDTH, ratio * DEFAULT_BLOCK_WIDTH))
        else:
            b.block_width = DEFAULT_BLOCK_WIDTH


def _center_weighted_sort(layer_blocks: list[BlockInfo]) -> list[BlockInfo]:
    """Sort blocks so wider ones are in the center for visual stability."""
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
    return [b for b in result if b is not None]


def assign_tower_positions(blocks: list[BlockInfo]) -> list[BlockInfo]:
    """Assign tower positions as a structurally-sound pyramid with variable-width blocks.

    Uses greedy bin-packing: the bottom layer is widest, each layer above is
    no wider than the layer below. Wider blocks are placed toward the center
    of each layer for visual balance.
    """
    if not blocks:
        return blocks

    # Score blocks — most critical/fragile/stale go to the bottom (widest layer)
    for b in blocks:
        b._foundation_score = (
            b.criticality_score * 0.3
            + b.fragility_score * 0.4
            + b.staleness_score * 0.3
        )
    sorted_blocks = sorted(blocks, key=lambda b: b._foundation_score, reverse=True)

    total_width = sum(b.block_width for b in sorted_blocks)
    total = len(sorted_blocks)

    # Estimate number of layers from block count (triangular number)
    est_layers = math.ceil((-1 + math.sqrt(1 + 8 * total)) / 2)
    # Base layer budget: widest layer gets proportionally more width
    base_budget = total_width * 2 / (est_layers + 1)
    # Ensure base budget can fit at least the widest block
    base_budget = max(base_budget, max(b.block_width for b in sorted_blocks))

    # Greedy layer-filling
    layers: list[list[BlockInfo]] = []
    max_row_width = base_budget
    current_layer: list[BlockInfo] = []
    current_width = 0.0

    for b in sorted_blocks:
        if current_layer and current_width + b.block_width > max_row_width:
            # Finish this layer, start next
            layers.append(current_layer)
            max_row_width = current_width  # next layer is at most as wide
            current_layer = []
            current_width = 0.0
        current_layer.append(b)
        current_width += b.block_width

    if current_layer:
        layers.append(current_layer)

    # Ensure pyramid property: each layer no wider than the one below
    for i in range(1, len(layers)):
        below_width = sum(b.block_width for b in layers[i - 1])
        above_width = sum(b.block_width for b in layers[i])
        if above_width > below_width:
            # Move excess blocks down to the previous layer
            while sum(b.block_width for b in layers[i]) > below_width and len(layers[i]) > 1:
                overflow = layers[i].pop()
                layers[i - 1].append(overflow)

    # Assign positions — center-weight each layer for balance
    for layer_idx, layer_blocks in enumerate(layers):
        centered = _center_weighted_sort(layer_blocks)
        for col, b in enumerate(centered):
            b.tower_layer = layer_idx
            b.tower_column = col

    # Clean up temp attribute
    for b in sorted_blocks:
        if hasattr(b, "_foundation_score"):
            del b._foundation_score

    return sorted_blocks


def score_all(
    project_deps,
    metadata: dict[str, PackageMetadata],
) -> list[BlockInfo]:
    direct_names = {d.name for d in project_deps.direct}
    reverse_deps = build_reverse_dep_map(metadata, direct_names)

    blocks = []
    for dep in project_deps.all_deps:
        meta = metadata.get(dep.name)
        if not meta:
            continue
        block = score_package(meta, dep.is_direct, metadata, reverse_deps)
        blocks.append(block)

    compute_proportional_widths(blocks)
    blocks = assign_tower_positions(blocks)
    return blocks
