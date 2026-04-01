"""Score dependencies and determine tower block properties."""

import math
from dataclasses import dataclass
from .registry import PackageMetadata


# Uniform block size — all blocks are the same dimensions.
# Package size info is conveyed through the hover tooltip.
BLOCK_WIDTH = 1.0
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
    block_width: float = BLOCK_WIDTH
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


def assign_tower_positions(blocks: list[BlockInfo]) -> list[BlockInfo]:
    """Assign tower positions as a structurally-sound pyramid.

    Every layer is at most as wide as the layer below it.
    Layer 0 (bottom) is widest — holds the most critical/fragile packages.
    Each layer above has one fewer block, narrowing to a peak.
    """
    if not blocks:
        return blocks

    # Sort: most critical/fragile/stale first → they go to the bottom (widest layer)
    for b in blocks:
        b._foundation_score = (
            b.criticality_score * 0.3
            + b.fragility_score * 0.4
            + b.staleness_score * 0.3
        )
    sorted_blocks = sorted(blocks, key=lambda b: b._foundation_score, reverse=True)

    # Build a pyramid: figure out how many blocks per layer.
    # Start with the widest layer at the bottom and decrease by 1 each layer.
    # Solve for base_width: sum(base, base-1, ..., 1) >= total
    # base*(base+1)/2 >= total → base = ceil((-1 + sqrt(1 + 8*total)) / 2)
    total = len(sorted_blocks)
    base_width = math.ceil((-1 + math.sqrt(1 + 8 * total)) / 2)

    # Assign blocks to layers, widest at bottom
    layer_sizes = []
    remaining = total
    current_width = base_width
    while remaining > 0:
        count = min(current_width, remaining)
        layer_sizes.append(count)
        remaining -= count
        current_width -= 1
        current_width = max(1, current_width)

    # Assign blocks in sorted order to layers (bottom-up = layer 0, 1, 2...)
    idx = 0
    for layer_idx, count in enumerate(layer_sizes):
        for col in range(count):
            sorted_blocks[idx].tower_layer = layer_idx
            sorted_blocks[idx].tower_column = col
            idx += 1

    # Clean up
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

    blocks = assign_tower_positions(blocks)
    return blocks
