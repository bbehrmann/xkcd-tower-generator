"""Optional Claude-powered risk review for the dependency tower.

The heuristic scorer only sees numbers: days since release, a noisy maintainer
count, and download totals. It can't tell a *finished* 40-line utility that
hasn't needed a release since 2016 from an abandoned project, and the PyPI
"maintainer count" is just the number of distinct author/maintainer strings.

This module sends the scored packages to Claude, which knows what most
popular packages actually do and who stands behind them, and asks it to:

  * adjust risk levels where the heuristic is clearly wrong (with a reason),
  * pick the real "Nebraska" block — the load-bearing package most likely to
    be quietly carried by one volunteer,
  * write the XKCD-style caption that points at that block, and
  * summarize the overall shape of the tower.

Everything here is best-effort: if the SDK isn't installed, no credentials are
configured, or the request fails, callers get ``None`` and the heuristic
output is used unchanged.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from datetime import date

from .scoring import BlockInfo

DEFAULT_MODEL = "claude-opus-5-5"
DEFAULT_EFFORT = "medium"
RISK_LEVELS = ("normal", "warning", "critical")
MAX_ASSESSMENTS = 40
MAX_CAPTION_LINES = 4
MAX_CAPTION_LINE_CHARS = 32

SYSTEM_PROMPT = """\
You review software supply-chain risk for a tool that draws XKCD #2347-style \
dependency towers: a stack of blocks where the whole project rests on a few \
small, load-bearing packages kept alive by one volunteer.

You receive every dependency of one project with registry metrics and the \
scores from a simple heuristic. Treat the metrics as ground truth about the \
registry today; use your own knowledge for what each package does, how \
widely it is relied upon, whether it is feature-complete, and whether it is \
backed by a foundation, company, or large team. Where your knowledge and the \
metrics disagree, trust the metrics for dates and counts.

How the heuristic goes wrong, and what to correct:
- It flags small, finished packages (tiny utilities, polyfills, spec \
implementations) as critical just because they have not shipped a release \
in years. Finished is not abandoned; lower these unless something else is \
wrong.
- Its maintainer count for Python packages is the number of distinct \
author/maintainer strings on PyPI, so an organization-backed package can \
show 1 maintainer. Lower risk for packages you know have institutional \
backing.
- It can miss packages that look healthy on paper but are effectively one \
person's side project, deprecated in favor of a successor, or have had \
known ownership or security incidents. Raise these.

Do not name individual maintainers; describe them by role ("one volunteer", \
"a two-person team")."""

USER_TEMPLATE = """\
Project: {project}
Ecosystem: {ecosystem}
Today: {today}

Risk levels: "normal" (healthy), "warning" (stale or thinly maintained), \
"critical" (load-bearing and at real risk of being left unmaintained).

Packages (JSON; heuristic_risk is the current color of the block):
{packages}

Return:
- assessments: packages whose risk level you would change, plus any others \
where a one-sentence note tells the reader something the numbers do not. At \
most {max_assessments}; skip packages where you have nothing to add. Each \
note is one plain sentence of at most 25 words. Use names exactly as given.
- nebraska: the single package that best fits the comic's "project some \
random person in Nebraska has been thanklessly maintaining" — widely \
depended upon, small, and carried by very few people. Use the name exactly \
as given.
- caption: {min_lines}-{max_lines} short ALL-CAPS lines, each at most \
{max_chars} characters, in the voice of the comic's annotation, describing \
that package using its real facts (for example, the year it was last \
released). Do not copy the comic's wording verbatim.
- summary: two or three sentences on where this project's real risk sits."""

OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "assessments": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "risk_level": {"type": "string", "enum": list(RISK_LEVELS)},
                    "note": {"type": "string"},
                },
                "required": ["name", "risk_level", "note"],
                "additionalProperties": False,
            },
        },
        "nebraska": {"type": "string"},
        "caption": {"type": "array", "items": {"type": "string"}},
        "summary": {"type": "string"},
    },
    "required": ["assessments", "nebraska", "caption", "summary"],
    "additionalProperties": False,
}


@dataclass
class AIInsights:
    """Claude's review of the tower, validated against the block list."""
    summary: str = ""
    nebraska: str | None = None
    caption: list[str] = field(default_factory=list)
    assessments: dict[str, tuple[str, str]] = field(default_factory=dict)  # name -> (risk, note)
    model: str = ""


def _warn(msg: str) -> None:
    print(f"  [ai] {msg}", file=sys.stderr)


def _package_rows(blocks: list[BlockInfo]) -> list[dict]:
    return [
        {
            "name": b.name,
            "direct": b.is_direct,
            "days_since_release": b.days_since_update or None,
            "maintainers": b.maintainer_count,
            "weekly_downloads": b.weekly_downloads or None,
            "size_bytes": b.size_bytes or None,
            "heuristic_risk": b.risk_level,
        }
        for b in blocks
    ]


def _validate(raw: dict, blocks: list[BlockInfo], model: str) -> AIInsights:
    names = {b.name for b in blocks}
    insights = AIInsights(model=model, summary=str(raw.get("summary", "")).strip())

    for item in raw.get("assessments", [])[:MAX_ASSESSMENTS]:
        name, risk, note = item.get("name"), item.get("risk_level"), str(item.get("note", "")).strip()
        if name in names and risk in RISK_LEVELS:
            insights.assessments[name] = (risk, note)

    if raw.get("nebraska") in names:
        insights.nebraska = raw["nebraska"]
    else:
        _warn(f"ignoring unknown nebraska package {raw.get('nebraska')!r}")

    lines = [str(l).strip().upper() for l in raw.get("caption", []) if str(l).strip()]
    insights.caption = [l[:MAX_CAPTION_LINE_CHARS] for l in lines[:MAX_CAPTION_LINES]]
    return insights


def analyze_blocks(
    blocks: list[BlockInfo],
    project: str,
    ecosystem: str,
    model: str = DEFAULT_MODEL,
    effort: str = DEFAULT_EFFORT,
) -> AIInsights | None:
    """Ask Claude to review the scored blocks. Returns None on any failure."""
    if not blocks:
        return None
    try:
        import anthropic
    except ImportError:
        _warn("the 'anthropic' package is not installed; run: pip install -e '.[ai]'")
        return None

    prompt = USER_TEMPLATE.format(
        project=project,
        ecosystem=ecosystem,
        today=date.today().isoformat(),
        packages=json.dumps(_package_rows(blocks), separators=(",", ":")),
        max_assessments=MAX_ASSESSMENTS,
        min_lines=2,
        max_lines=MAX_CAPTION_LINES,
        max_chars=MAX_CAPTION_LINE_CHARS,
    )

    try:
        client = anthropic.Anthropic()
        response = client.beta.messages.create(
            model=model,
            max_tokens=16000,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": prompt}],
            output_config={
                "effort": effort,
                "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA},
            },
            # On a safety-classifier decline, retry on Anthropic's recommended
            # fallback model instead of returning a refusal.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except anthropic.AuthenticationError:
        _warn("Anthropic credentials were rejected; check ANTHROPIC_API_KEY or `ant auth login`")
        return None
    except TypeError as e:
        # Raised client-side when no credentials are configured at all.
        if "authentication" not in str(e):
            raise
        _warn("no Anthropic credentials found; set ANTHROPIC_API_KEY or run `ant auth login`")
        return None
    except anthropic.APIStatusError as e:
        _warn(f"API error {e.status_code}: {e.message} (request id: {e.request_id})")
        return None
    except anthropic.APIConnectionError:
        _warn("could not reach the Anthropic API")
        return None

    if response.stop_reason == "refusal":
        _warn("the model declined this request; using heuristic scores")
        return None
    if response.stop_reason == "max_tokens":
        _warn("response was cut off; using heuristic scores")
        return None

    text = next((b.text for b in response.content if b.type == "text"), "")
    try:
        raw = json.loads(text)
    except json.JSONDecodeError:
        _warn("could not parse the model's response; using heuristic scores")
        return None

    usage = response.usage
    print(f"  Claude ({response.model}) reviewed {len(blocks)} packages "
          f"[{usage.input_tokens} in / {usage.output_tokens} out tokens]")
    return _validate(raw, blocks, response.model)


def apply_insights(blocks: list[BlockInfo], insights: AIInsights) -> int:
    """Apply Claude's risk adjustments and notes in place. Returns # changed."""
    changed = 0
    for b in blocks:
        if b.name not in insights.assessments:
            continue
        risk, note = insights.assessments[b.name]
        b.ai_note = note
        if risk != b.risk_level:
            b.heuristic_risk_level = b.risk_level
            b.risk_level = risk
            changed += 1
    return changed
