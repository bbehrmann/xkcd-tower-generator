#!/usr/bin/env python3
"""CLI entry point for XKCD #2347 dependency tower generator."""

import argparse
import sys
import textwrap
from pathlib import Path

from .parsers import detect_and_parse
from .registry import fetch_all_metadata
from .scoring import score_all
from .visualize import generate_tower_image, generate_text_report
from .html_tower import generate_html_tower


def main():
    parser = argparse.ArgumentParser(
        description="Generate an XKCD #2347-style dependency tower for your project.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent("""\
            Examples:
              xkcd-tower /path/to/my/project
              xkcd-tower . --output tower.png --text
              xkcd-tower /my/node/app --html -o tower.html
              xkcd-tower /my/node/app --title "My App" --text-only
              xkcd-tower . --html --ai          # Claude reviews the risk scores
        """),
    )
    parser.add_argument(
        "project_path",
        nargs="?",
        default=".",
        help="Path to the project to analyze (default: current directory)",
    )
    parser.add_argument(
        "-o", "--output",
        default="dependency_tower.png",
        help="Output image path (default: dependency_tower.png)",
    )
    parser.add_argument(
        "-t", "--title",
        default=None,
        help="Title for the tower (default: directory name)",
    )
    parser.add_argument(
        "--text", "--text-report",
        action="store_true",
        dest="text_report",
        help="Also print a text report to stdout",
    )
    parser.add_argument(
        "--text-only",
        action="store_true",
        help="Only generate text report, skip image",
    )
    parser.add_argument(
        "--html",
        action="store_true",
        help="Generate interactive HTML with hover tooltips instead of PNG",
    )
    parser.add_argument(
        "--no-fetch",
        action="store_true",
        help="Skip fetching metadata from registries (use defaults)",
    )
    parser.add_argument(
        "--ai",
        action="store_true",
        help="Have Claude review risk levels, pick the 'Nebraska' block, and "
             "write the caption (needs `pip install -e '.[ai]'` and Anthropic credentials)",
    )
    parser.add_argument(
        "--ai-model",
        default=None,
        help="Claude model for --ai (default: claude-opus-5-5)",
    )
    parser.add_argument(
        "--ai-effort",
        choices=["low", "medium", "high", "xhigh", "max"],
        default=None,
        help="Reasoning effort for --ai (default: medium)",
    )
    parser.add_argument(
        "--dpi",
        type=int,
        default=150,
        help="Image DPI (default: 150)",
    )

    args = parser.parse_args()

    project_path = Path(args.project_path).resolve()
    if not project_path.is_dir():
        print(f"Error: {project_path} is not a directory", file=sys.stderr)
        sys.exit(1)

    title = args.title or project_path.name.upper().replace("_", " ").replace("-", " ")

    # Step 1: Parse dependencies
    print(f"Analyzing project: {project_path}")
    project_deps = detect_and_parse(project_path)

    if not project_deps.all_deps:
        print("No dependencies found. Supported formats:")
        print("  Python: requirements.txt, pyproject.toml, setup.py, Pipfile")
        print("  Node:   package.json, package-lock.json")
        sys.exit(1)

    print(f"  Ecosystem: {project_deps.ecosystem}")
    print(f"  Direct dependencies: {len(project_deps.direct)}")
    print(f"  Transitive dependencies: {len(project_deps.transitive)}")

    # Step 2: Fetch metadata
    if args.no_fetch:
        from .registry import PackageMetadata
        metadata = {
            dep.name: PackageMetadata(name=dep.name, ecosystem=dep.ecosystem or project_deps.ecosystem)
            for dep in project_deps.all_deps
        }
    else:
        print("\nFetching package metadata from registries...")
        metadata = fetch_all_metadata(project_deps.all_deps, project_deps.ecosystem)

    # Step 3: Score and layout
    insights = None
    refine = None
    if args.ai:
        from . import ai

        if args.no_fetch:
            print("  Note: --ai works best with registry metadata; --no-fetch leaves it guessing.")

        def refine(blocks):
            nonlocal insights
            print("\nAsking Claude to review the risk scores...")
            insights = ai.analyze_blocks(
                blocks,
                project=title,
                ecosystem=project_deps.ecosystem,
                model=args.ai_model or ai.DEFAULT_MODEL,
                effort=args.ai_effort or ai.DEFAULT_EFFORT,
            )
            if not insights:
                print("  AI review unavailable; using heuristic scores.")
                return None
            changed = ai.apply_insights(blocks, insights)
            print(f"  {changed} risk level(s) adjusted, "
                  f"{len(insights.assessments)} package note(s), "
                  f"featured block: {insights.nebraska or '(heuristic)'}")
            return insights.nebraska

    print("\nScoring dependencies and building tower layout...")
    blocks = score_all(project_deps, metadata, refine=refine)
    caption = insights.caption if insights else None
    ai_summary = insights.summary if insights else ""

    # Step 4: Output
    if args.text_report or args.text_only:
        report = generate_text_report(blocks, ai_summary=ai_summary)
        print()
        print(report)

    if not args.text_only:
        if args.html:
            # Default output extension to .html
            output_path = args.output
            if output_path == "dependency_tower.png":
                output_path = "dependency_tower.html"
            print(f"\nGenerating interactive HTML tower: {output_path}")
            output = generate_html_tower(
                blocks, output_path, title=title, caption=caption, ai_summary=ai_summary,
            )
        else:
            output_path = args.output
            print(f"\nGenerating tower image: {output_path}")
            output = generate_tower_image(
                blocks, output_path, title=title, dpi=args.dpi, caption=caption,
            )

        if output:
            print(f"Tower saved to: {output}")
        else:
            print("Failed to generate output.", file=sys.stderr)
            sys.exit(1)

    print("\nDone!")


if __name__ == "__main__":
    main()
