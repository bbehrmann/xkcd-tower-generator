# xkcd-tower-generator

Generate [XKCD #2347](https://xkcd.com/2347/)-style dependency tower diagrams for any project. Analyzes your dependencies, scores them by risk (staleness, maintainer count, criticality), and builds a visual tower where the most fragile packages form the foundation.

![OpenClaw dependency tower](examples/openclaw_tower.png)

## Supported Ecosystems

- **Python**: `requirements.txt`, `pyproject.toml`, `setup.py`, `Pipfile`
- **Node.js**: `package.json`, `package-lock.json`

## Installation

```bash
pip install -e .
```

Requires Python 3.10+.

## Usage

```bash
# Analyze the current directory, output a PNG tower
xkcd-tower .

# Generate an interactive HTML tower with hover tooltips
xkcd-tower /path/to/project --html -o tower.html

# Text-only report in the terminal
xkcd-tower . --text-only

# Skip fetching metadata from PyPI/npm (faster, uses defaults)
xkcd-tower . --no-fetch

# Combine text report with image output
xkcd-tower . --text -o my-tower.png

# Custom title and DPI
xkcd-tower . --title "My App" --dpi 300

# Have Claude review the risk scores (see "AI review" below)
xkcd-tower . --html --ai
```

## Output Formats

| Flag | Format | Description |
|------|--------|-------------|
| *(default)* | PNG | Matplotlib image with XKCD hand-drawn style |
| `--html` | HTML | Interactive page with Matter.js physics, draggable blocks, sidebar details, and hover tooltips |
| `--text-only` | Text | Terminal report with risk breakdown per layer |
| `--text` | Text + PNG | Print the text report and also save the image |

## How It Works

1. **Parse** — Auto-detects dependency files and extracts direct and transitive dependencies
2. **Fetch** — Queries PyPI and npm APIs for metadata (maintainer count, last update, downloads, package size)
3. **Score** — Computes risk scores per package:
   - **Staleness** — how long since the last release
   - **Fragility** — how few maintainers the package has
   - **Criticality** — how many other dependencies rely on it
4. **Layout** — Arranges variable-width blocks into a rectangular tower using greedy bin-packing (wider blocks centered within each layer)
5. **Render** — Outputs the tower as PNG, interactive HTML (with physics!), or text

Block widths are proportional to package size using a log scale normalized against the median. Larger packages get wider blocks.

## Interactive Physics (HTML output)

The `--html` output uses [Matter.js](https://brm.io/matter-js/) for 2D physics simulation. Click and drag a block; the rest react with gravity, friction, and collisions.

Everything on the page is one of your packages, mortared into a tall tower like the comic's. The bottom row stands on a pier of packages on one side and, on the other, on one thin post: the project's "Nebraska" package (the one the caption points at). The tower's weight sits past the pier, so that post is load-bearing.
- Pull any other package and it comes out of the mortar, like a brick knocked out of a wall. Anything it alone was holding falls with it.
- Pull the Nebraska package and the tower tips over the pier, the mortar gives way, and the whole thing comes down.

## AI Review (`--ai`)

The heuristic scorer only sees numbers. It can't tell a *finished* ten-line
utility that hasn't needed a release since 2016 from an abandoned project, and
PyPI's "maintainer count" is just the number of distinct author/maintainer
strings. With `--ai`, the scored packages are sent to Claude (default
`claude-opus-5-5`) in a single structured-output request, which:

- **Adjusts risk levels** where the heuristic is clearly wrong, with a
  one-sentence reason (e.g. "finished, not abandoned", "organization-backed",
  or "past supply-chain incident")
- **Picks the real "Nebraska" block**, the load-bearing package most likely
  carried by one volunteer, which is drawn narrowest and annotated
- **Writes the XKCD-style caption** from that package's real facts
- **Summarizes** where the project's risk actually sits

Notes show in the HTML sidebar and the text report, and adjusted blocks say
what the heuristic had originally said. If the SDK isn't installed, no
credentials are configured, or the request fails, the tool warns and falls back to
the heuristic output.

```bash
pip install -e '.[ai]'
export ANTHROPIC_API_KEY=...        # or: ant auth login
xkcd-tower . --html --ai
xkcd-tower . --text-only --ai --ai-model claude-sonnet-5-5 --ai-effort low
```

Each run is one request. On Opus 5.5 that costs a few cents for a small
project and roughly $0.25 for a lockfile with a few hundred packages. Only
package names and registry metrics are sent, never your source code.

## Risk Levels

- **Normal** — Well-maintained, multiple contributors
- **Warning** — Getting stale or few maintainers
- **Critical** — Old + solo maintainer = the "Nebraska" problem

## Examples

Pre-built interactive towers are included in the [`examples/`](examples/) directory:

- [`openclaw_tower.html`](examples/openclaw_tower.html) — [OpenClaw](https://github.com/OpenInterpreter/OpenClaw) dependency tower
- [`express_tower.html`](examples/express_tower.html) — [Express.js](https://github.com/expressjs/express) dependency tower

Download any HTML file and open it in a browser to drag blocks around and explore the tower.

## Status

This is an early work in progress. The output is functional but there's plenty of room for improvement to get it closer to the look and feel of the [original XKCD #2347 comic](https://xkcd.com/2347/). PRs are welcome — if you can make the tower look more like Randall's hand-drawn style, please submit one!

## Dependencies

- [requests](https://pypi.org/project/requests/) — for fetching package metadata from registries
- [matplotlib](https://pypi.org/project/matplotlib/) — for generating XKCD-style PNG output
- [anthropic](https://pypi.org/project/anthropic/) *(optional, `[ai]` extra)* — for the `--ai` review

## License

Apache-2.0 — see [LICENSE](LICENSE) for details.
