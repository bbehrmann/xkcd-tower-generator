# xkcd-tower-generator

Generate [XKCD #2347](https://xkcd.com/2347/)-style dependency tower diagrams for any project. Analyzes your dependencies, scores them by risk (staleness, maintainer count, criticality), and builds a visual tower where the most fragile packages form the foundation.

![XKCD 2347](https://imgs.xkcd.com/comics/dependency.png)

## Supported Ecosystems

- **Python**: `requirements.txt`, `pyproject.toml`, `setup.py`, `Pipfile`
- **Node.js**: `package.json`, `package-lock.json`

## Installation

```bash
pip install -e .
```

Requires Python 3.9+.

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
```

## Output Formats

| Flag | Format | Description |
|------|--------|-------------|
| *(default)* | PNG | Matplotlib image with XKCD hand-drawn style |
| `--html` | HTML | Standalone interactive page with SVG tower, sidebar details, and hover tooltips |
| `--text-only` | Text | Terminal report with risk breakdown per layer |
| `--text` | Text + PNG | Print the text report and also save the image |

## How It Works

1. **Parse** — Auto-detects dependency files and extracts direct and transitive dependencies
2. **Fetch** — Queries PyPI and npm APIs for metadata (maintainer count, last update, downloads, package size)
3. **Score** — Computes risk scores per package:
   - **Staleness** — how long since the last release
   - **Fragility** — how few maintainers the package has
   - **Criticality** — how many other dependencies rely on it
4. **Layout** — Arranges blocks into a pyramid where the most critical/fragile packages sit at the foundation
5. **Render** — Outputs the tower as PNG, interactive HTML, or text

## Risk Levels

- **Normal** — Well-maintained, multiple contributors
- **Warning** — Getting stale or few maintainers
- **Critical** — Old + solo maintainer = the "Nebraska" problem

## Dependencies

- [requests](https://pypi.org/project/requests/) — for fetching package metadata from registries
- [matplotlib](https://pypi.org/project/matplotlib/) — for generating XKCD-style PNG output

## License

MIT
