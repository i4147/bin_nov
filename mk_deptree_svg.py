#!/data/data/com.termux/files/usr/bin/env python
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from importlib import metadata
    from pathlib import Path
import re


NORM_RE = re.compile(r"[-_.]+")
REQ_SPLIT_RE = re.compile(r"[<>=!~\[\s]")


def setup_logging(verbose: bool = False) -> None:
    import sys
    from loguru import logger

    logger.remove()
    level = "DEBUG" if verbose else "INFO"
    logger.add(
        sys.stderr,
        level=level,
        colorize=True,
        format="<green>{time:HH:mm:ss.SSS}</green> | <level>{level:<7}</level> | <cyan>{message}</cyan>",
    )


def normalize_name(name: str) -> str:
    return NORM_RE.sub("-", name).lower()


def get_installed_packages() -> dict[str, metadata.Distribution]:
    from importlib import metadata
    import time
    from loguru import logger

    t0 = time.perf_counter()
    logger.info("Step 1/5: Scanning installed package metadata...")
    packages: dict[str, metadata.Distribution] = {}
    for distribution in metadata.distributions():
        name = distribution.metadata.get("Name")
        if name:
            norm = normalize_name(name)
            packages[norm] = distribution
            logger.debug("Found package: {} (normalized: {})", name, norm)
    logger.info(
        "Step 1 complete: found {} packages in {:.2f} ms",
        len(packages),
        (time.perf_counter() - t0) * 1000,
    )
    return packages


def extract_dependencies(
    package_name: str,
    distribution: metadata.Distribution,
) -> list[str]:
    from loguru import logger

    deps: set[str] = set()
    for requirement in distribution.requires or ():
        dep_part = requirement.split(";", 1)[0].strip()
        if not dep_part:
            continue
        dep_name = REQ_SPLIT_RE.split(dep_part, maxsplit=1)[0].strip()
        if dep_name:
            deps.add(normalize_name(dep_name))
    sorted_deps = sorted(deps)
    logger.debug("Package '{}' -> {} deps: {}", package_name, len(sorted_deps), sorted_deps)
    return sorted_deps


def build_dependency_graph(
    packages: dict[str, metadata.Distribution],
) -> dict[str, list[str]]:
    import time
    from loguru import logger

    t0 = time.perf_counter()
    logger.info("Step 2/5: Resolving dependency graph across {} packages...", len(packages))
    installed_names = set(packages)
    raw_deps = {
        package_name: extract_dependencies(package_name, distribution)
        for package_name, distribution in packages.items()
    }

    graph: dict[str, list[str]] = {}
    edge_count = 0
    for package_name, deps in raw_deps.items():
        installed_deps = [dep for dep in deps if dep in installed_names]
        graph[package_name] = installed_deps
        edge_count += len(installed_deps)

    logger.info(
        "Step 2 complete: built graph with {} nodes and {} internal edges in {:.2f} ms",
        len(graph),
        edge_count,
        (time.perf_counter() - t0) * 1000,
    )
    return graph


def reachable_graph(
    graph: dict[str, list[str]],
    roots: list[str] | None,
) -> tuple[dict[str, list[str]], list[str]]:
    from collections import deque
    import time
    from loguru import logger

    t0 = time.perf_counter()
    logger.info("Step 3/5: Filtering reachable subgraph (roots={})...", roots or "ALL")

    if not roots:
        selected_roots = sorted(graph)
    else:
        normalized_roots = [normalize_name(r) for r in roots]
        selected_roots = sorted({r for r in normalized_roots if r in graph})
        missing = sorted({r for r in normalized_roots if r not in graph})
        if missing:
            logger.warning("Requested root packages not found in installed set: {}", missing)

    if not selected_roots:
        msg = "None of the requested root packages are installed."
        raise ValueError(msg)

    included: set[str] = set()
    queue: deque[str] = deque(selected_roots)
    while queue:
        package = queue.popleft()
        if package in included:
            continue
        included.add(package)
        for dependency in graph.get(package, ()):
            if dependency not in included:
                queue.append(dependency)

    limited_graph = {
        package: [dep for dep in graph.get(package, ()) if dep in included] for package in sorted(included)
    }
    logger.info(
        "Step 3 complete: {} reachable nodes from {} roots in {:.2f} ms",
        len(limited_graph),
        len(selected_roots),
        (time.perf_counter() - t0) * 1000,
    )
    return limited_graph, selected_roots


def find_cycles(graph: dict[str, list[str]]) -> tuple[list[list[str]], set[tuple[str, str]]]:
    """Find dependency cycles using Tarjan's strongly connected components algorithm."""
    import time
    from loguru import logger

    t0 = time.perf_counter()
    logger.info("Step 4/5: Detecting dependency cycles across {} nodes...", len(graph))

    index_counter = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    sccs: list[list[str]] = []

    def strongconnect(node: str) -> None:
        nonlocal index_counter
        indices[node] = index_counter
        lowlink[node] = index_counter
        index_counter += 1
        stack.append(node)
        on_stack.add(node)

        for neighbor in graph.get(node, ()):
            if neighbor not in indices:
                strongconnect(neighbor)
                lowlink[node] = min(lowlink[node], lowlink[neighbor])
            elif neighbor in on_stack:
                lowlink[node] = min(lowlink[node], indices[neighbor])

        if lowlink[node] == indices[node]:
            component: list[str] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                component.append(w)
                if w == node:
                    break
            sccs.append(sorted(component))

    for node in graph:
        if node not in indices:
            strongconnect(node)

    cycles: list[list[str]] = []
    cyclic_edges: set[tuple[str, str]] = set()

    for comp in sccs:
        if len(comp) > 1:
            cycles.append(comp)
            comp_set = set(comp)
            for u in comp:
                for v in graph.get(u, ()):
                    if v in comp_set:
                        cyclic_edges.add((u, v))
        elif len(comp) == 1:
            only = comp[0]
            if only in graph.get(only, ()):
                cycles.append(comp)
                cyclic_edges.add((only, only))

    elapsed_ms = (time.perf_counter() - t0) * 1000
    if cycles:
        logger.warning(
            "Step 4 complete: found {} cycle(s) involving {} edge(s) in {:.2f} ms",
            len(cycles),
            len(cyclic_edges),
            elapsed_ms,
        )
        for idx, cycle in enumerate(cycles, start=1):
            logger.warning("  Cycle #{}: {}", idx, " <-> ".join(cycle))
    else:
        logger.info("Step 4 complete: no dependency cycles detected in {:.2f} ms", elapsed_ms)

    return cycles, cyclic_edges


def topological_levels(
    graph: dict[str, list[str]],
    roots: list[str],
) -> dict[str, int]:
    from collections import deque
    from loguru import logger

    levels: dict[str, int] = dict.fromkeys(roots, 0)
    queue: deque[str] = deque(roots)
    max_allowed_level = max(0, len(graph) - 1)

    while queue:
        package = queue.popleft()
        current_level = levels[package]
        if current_level >= max_allowed_level:
            continue
        for dependency in graph.get(package, ()):
            proposed_level = current_level + 1
            if proposed_level > levels.get(dependency, -1):
                levels[dependency] = proposed_level
                queue.append(dependency)

    for package in graph:
        levels.setdefault(package, 0)

    logger.debug(
        "Computed topological levels across {} nodes (max level={})",
        len(levels),
        max(levels.values(), default=0),
    )
    return levels


def svg_text(
    x: int,
    y: int,
    text: str,
    *,
    font_size: int = 13,
    fill: str = "#202124",
    anchor: str = "middle",
    weight: str = "normal",
) -> str:
    import html

    escaped = html.escape(text)
    return (
        f'<text x="{x}" y="{y}" font-size="{font_size}" '
        f'fill="{fill}" text-anchor="{anchor}" '
        f'font-family="Arial, sans-serif" font-weight="{weight}">'
        f"{escaped}</text>"
    )


def create_svg(
    graph: dict[str, list[str]],
    roots: list[str],
    cyclic_edges: set[tuple[str, str]],
    output: Path,
    *,
    max_per_row: int = 8,
) -> None:
    from collections import defaultdict
    import time
    from dh import atomic_write
    from loguru import logger

    t0 = time.perf_counter()
    logger.info("Step 5/5: Laying out and writing SVG to {} (max_per_row={})...", output, max_per_row)

    levels = topological_levels(graph, roots)
    by_level: dict[int, list[str]] = defaultdict(list)
    for package, level in levels.items():
        by_level[level].append(package)
    for level in by_level:
        by_level[level].sort()

    # Dynamic node width based on longest package name (clamped for neatness)
    longest_name = max((len(pkg) for pkg in graph), default=10)
    node_width = max(140, min(240, longest_name * 8 + 28))
    node_height = 38
    horizontal_gap = 28 if len(graph) > 25 else 44
    subrow_gap = 24
    level_gap = 84
    header_offset = 64
    margin = 48

    # Break wide topological levels into wrapped sub-rows
    rows: list[tuple[int, list[str]]] = []
    for level in sorted(by_level):
        packages = by_level[level]
        for start in range(0, len(packages), max_per_row):
            rows.append((level, packages[start : start + max_per_row]))

    max_cols = max((len(row_pkgs) for _, row_pkgs in rows), default=1)
    width = max(
        820,
        margin * 2 + max_cols * node_width + max(0, max_cols - 1) * horizontal_gap,
    )

    positions: dict[str, tuple[int, int]] = {}
    current_y = header_offset
    prev_level: int | None = None

    for level, row_pkgs in rows:
        if prev_level is not None:
            current_y += node_height + (level_gap if level != prev_level else subrow_gap)
        total_row_width = len(row_pkgs) * node_width + max(0, len(row_pkgs) - 1) * horizontal_gap
        start_x = max(margin, (width - total_row_width) // 2)
        for index, package in enumerate(row_pkgs):
            x = start_x + index * (node_width + horizontal_gap)
            positions[package] = (x, current_y)
        prev_level = level

    height = current_y + node_height + margin
    roots_set = set(roots)
    cyclic_nodes = {node for edge in cyclic_edges for node in edge}

    parts: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        "<defs>",
        """
        <marker id="arrow" markerWidth="9" markerHeight="9"
                refX="8" refY="3" orient="auto"
                markerUnits="strokeWidth">
            <path d="M0,0 L0,6 L8,3 z" fill="#8a8f98"/>
        </marker>
        <marker id="arrow-cycle" markerWidth="9" markerHeight="9"
                refX="8" refY="3" orient="auto"
                markerUnits="strokeWidth">
            <path d="M0,0 L0,6 L8,3 z" fill="#d97706"/>
        </marker>
        """,
        "</defs>",
        '<rect width="100%" height="100%" fill="#f7f8fa"/>',
        svg_text(
            width // 2,
            34,
            f"Installed Python Package Dependencies ({len(graph)} packages)",
            font_size=18,
            weight="bold",
        ),
    ]

    edge_total = 0
    for package, dependencies in graph.items():
        pos = positions.get(package)
        if pos is None:
            continue
        px, py = pos
        start_x = px + node_width // 2
        start_y = py + node_height

        for dependency in dependencies:
            dep_pos = positions.get(dependency)
            if dep_pos is None:
                continue
            dx, dy = dep_pos
            end_x = dx + node_width // 2
            end_y = dy

            is_cycle = (package, dependency) in cyclic_edges
            stroke = "#d97706" if is_cycle else "#8a8f98"
            stroke_width = "1.8" if is_cycle else "1.2"
            dash = ' stroke-dasharray="5,3"' if is_cycle else ""
            marker = "url(#arrow-cycle)" if is_cycle else "url(#arrow)"

            if package == dependency:
                # Self-loop arc on the right side of the box
                rx = px + node_width
                ry = py + node_height // 2
                parts.append(
                    f'<path d="M {rx} {ry - 6} C {rx + 28} {ry - 18}, {rx + 28} {ry + 18}, {rx} {ry + 6}" '
                    f'fill="none" stroke="{stroke}" stroke-width="{stroke_width}"{dash} marker-end="{marker}"/>'
                )
            else:
                # Smooth cubic Bezier curve to keep wrapped rows readable
                ctrl_offset = max(24, abs(end_y - start_y) // 2)
                c1_y = start_y + ctrl_offset
                c2_y = end_y - ctrl_offset
                parts.append(
                    f'<path d="M {start_x} {start_y} C {start_x} {c1_y}, {end_x} {c2_y}, {end_x} {end_y}" '
                    f'fill="none" stroke="{stroke}" stroke-width="{stroke_width}"{dash} '
                    f'opacity="0.82" marker-end="{marker}"/>'
                )
            edge_total += 1

    for package, (x, y) in positions.items():
        is_root = package in roots_set
        is_cyclic = package in cyclic_nodes

        if is_cyclic:
            fill = "#fef3c7"
            stroke = "#d97706"
        elif is_root:
            fill = "#dbeafe"
            stroke = "#2563eb"
        else:
            fill = "#ffffff"
            stroke = "#9aa0a6"

        parts.extend([
            (
                f'<rect x="{x}" y="{y}" width="{node_width}" '
                f'height="{node_height}" rx="7" fill="{fill}" '
                f'stroke="{stroke}" stroke-width="1.6"/>'
            ),
            svg_text(
                x + node_width // 2,
                y + 24,
                package,
                font_size=12 if len(package) > 18 else 13,
                weight="bold" if (is_root or is_cyclic) else "normal",
            ),
        ])

    parts.append("</svg>")
    output.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(output, "\n".join(parts), encoding="utf-8")
    logger.info(
        "Step 5 complete: wrote {} nodes across {} rows and {} edges ({}x{}px) in {:.2f} ms",
        len(positions),
        len(rows),
        edge_total,
        width,
        height,
        (time.perf_counter() - t0) * 1000,
    )


def main() -> None:
    import argparse
    from pathlib import Path
    import time
    from loguru import logger

    parser = argparse.ArgumentParser(description="Create an SVG dependency graph for installed Python packages.")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("installed-dependencies.svg"),
        help="Output SVG path.",
    )
    parser.add_argument(
        "--root",
        nargs="+",
        help="Only show dependencies reachable from these packages.",
    )
    parser.add_argument(
        "--max-cols",
        type=int,
        default=8,
        help="Maximum packages per row before wrapping a level (default: 8).",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable detailed per-package debug logs.",
    )
    args = parser.parse_args()
    setup_logging(verbose=args.verbose)

    total_start = time.perf_counter()
    packages = get_installed_packages()
    if not packages:
        logger.error("No installed Python packages were found.")
        raise SystemExit("No installed Python packages were found.")

    packages = dict(sorted(packages.items(), key=lambda item: item[0]))
    graph = build_dependency_graph(packages)

    try:
        graph, roots = reachable_graph(graph, args.root)
    except ValueError as error:
        logger.error("Reachability check failed: {}", error)
        raise SystemExit(str(error)) from error

    _, cyclic_edges = find_cycles(graph)
    create_svg(graph, roots, cyclic_edges, args.output, max_per_row=max(1, args.max_cols))

    logger.success(
        "Finished in {:.2f} ms ({} packages -> {})",
        (time.perf_counter() - total_start) * 1000,
        len(graph),
        args.output,
    )


if __name__ == "__main__":
    raise SystemExit(main())
