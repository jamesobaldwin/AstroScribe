"""
11_agent.py

The AstroScribe conversational agent.

Answers natural language queries about the Babylonian Astronomical Diaries
dataset using three tools:
  - resolve_name: maps any name variant to a canonical identifier
  - search_observations: queries the structured observation records
  - get_line_context: retrieves surrounding lines from a tablet for context

Usage:
    uv run scripts/11_agent.py

The agent runs as an interactive REPL. Type 'quit' or 'exit' to stop.
"""
import json
import re
from pathlib import Path

import anthropic
from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OBS_PATH     = PROJECT_ROOT / "data" / "processed" / "adart1_observations_dated.json"
INDEX_PATH   = PROJECT_ROOT / "data" / "processed" / "name_index.json"
LINES_PATH   = PROJECT_ROOT / "data" / "interim"   / "adart1_all_lines_with_translation.json"
VAL_PATH     = PROJECT_ROOT / "data" / "processed" / "validation_results.json"

# ---------------------------------------------------------------------------
# Load data into memory once
# ---------------------------------------------------------------------------

print("Loading dataset...", end="", flush=True)
OBSERVATIONS = json.loads(OBS_PATH.read_text(encoding="utf-8"))
NAME_INDEX   = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
LINES        = {r["line_ref"]: r for r in json.loads(LINES_PATH.read_text(encoding="utf-8"))}
VALIDATION   = json.loads(VAL_PATH.read_text(encoding="utf-8")) if VAL_PATH.exists() else []

# Build reverse alias lookup: any alias string → canonical key
ALIAS_LOOKUP: dict[str, str] = {}
for canonical, entry in NAME_INDEX.items():
    for alias in entry.get("aliases", []):
        ALIAS_LOOKUP[alias.lower()] = canonical

print(f" done. ({len(OBSERVATIONS)} observations, {len(NAME_INDEX)} bodies, {len(LINES)} lines, {len(VALIDATION)} validation results)")


# ---------------------------------------------------------------------------
# Tool implementations
# ---------------------------------------------------------------------------

def resolve_name(name: str) -> dict:
    """
    Resolve any name variant to its canonical entry in the name index.
    Returns the full index entry if found, or a list of close matches.
    """
    key = name.lower().strip()

    # Exact alias match.
    if key in ALIAS_LOOKUP:
        canonical = ALIAS_LOOKUP[key]
        return {"found": True, "entry": NAME_INDEX[canonical]}

    # Partial match — find entries where any alias contains the query string.
    partial = []
    for alias, canonical in ALIAS_LOOKUP.items():
        if key in alias or alias in key:
            entry = NAME_INDEX[canonical]
            if entry not in partial:
                partial.append(entry)

    if partial:
        return {
            "found": False,
            "message": f"No exact match for '{name}'. Partial matches:",
            "partial_matches": [
                {
                    "canonical": e["canonical"],
                    "proper_name": e["proper_name"],
                    "corpus_count": e["corpus_count"],
                }
                for e in partial[:5]
            ]
        }

    return {"found": False, "message": f"No match found for '{name}'."}


def search_observations(
    body: str = None,
    reference_object: str = None,
    phenomenon_type: str = None,
    tablet_id: str = None,
    day_number: int = None,
    min_confidence: float = 0.0,
    max_results: int = 20,
) -> dict:
    """
    Search the observations dataset with optional filters.
    All string comparisons are case-insensitive.
    body and reference_object are resolved through the name index first.
    """
    # Resolve body name if provided.
    canonical_body = None
    if body:
        resolved = resolve_name(body)
        if resolved["found"]:
            entry = resolved["entry"]
            canonical_body = entry["canonical"]
            all_body_aliases = set(a.lower() for a in entry["aliases"])
        else:
            return {"error": f"Could not resolve body name '{body}'.", "details": resolved}

    # Resolve reference object if provided.
    canonical_ref = None
    ref_aliases = set()
    if reference_object:
        resolved = resolve_name(reference_object)
        if resolved["found"]:
            canonical_ref = resolved["entry"]["canonical"]
            ref_aliases = set(a.lower() for a in resolved["entry"]["aliases"])
        else:
            return {"error": f"Could not resolve reference name '{reference_object}'.", "details": resolved}

    results = []
    for obs in OBSERVATIONS:
        # Filter by phenomenon type.
        if phenomenon_type and obs.get("phenomenon_type") != phenomenon_type:
            continue

        # Filter by tablet.
        if tablet_id and obs.get("tablet_id") != tablet_id:
            continue

        # Filter by day number.
        if day_number is not None and obs.get("day_number") != day_number:
            continue

        # Filter by confidence.
        if (obs.get("confidence") or 0) < min_confidence:
            continue

        # Filter by body.
        if canonical_body:
            subj = (obs.get("subject") or "").lower()
            if subj not in all_body_aliases:
                continue

        # Filter by reference object.
        if canonical_ref:
            ref = (obs.get("reference_object") or "").lower()
            if ref not in ref_aliases:
                continue

        results.append(obs)

    # Attach source translation for context.
    enriched = []
    for obs in results[:max_results]:
        line = LINES.get(obs.get("line_ref"), {})
        enriched.append({
            **obs,
            "source_translation": line.get("translation_en", ""),
        })

    return {
        "total_found": len(results),
        "returned": len(enriched),
        "results": enriched,
    }


def get_line_context(line_ref: str, context_lines: int = 3) -> dict:
    """
    Return a line and its surrounding context from the same tablet.
    Useful for understanding what else was recorded on the same night.
    """
    if line_ref not in LINES:
        return {"error": f"Line ref '{line_ref}' not found."}

    target = LINES[line_ref]
    tablet_id = target["tablet_id"]

    # Get all lines from this tablet in order.
    tablet_lines = [l for l in LINES.values() if l["tablet_id"] == tablet_id]
    tablet_lines.sort(key=lambda l: l.get("line_ref", ""))

    # Find position of target.
    refs = [l["line_ref"] for l in tablet_lines]
    try:
        idx = refs.index(line_ref)
    except ValueError:
        return {"error": "Line not found in tablet."}

    start = max(0, idx - context_lines)
    end   = min(len(tablet_lines), idx + context_lines + 1)

    context = []
    for i, line in enumerate(tablet_lines[start:end], start=start):
        context.append({
            "line_ref":     line["line_ref"],
            "line_label":   line["line_label"],
            "surface":      line["surface"],
            "translation":  line.get("translation_en", ""),
            "is_target":    line["line_ref"] == line_ref,
        })

    return {
        "tablet_id": tablet_id,
        "target_line": line_ref,
        "context": context,
    }


def get_validation_results(
    status: str = None,
    phenomenon_type: str = None,
    tablet_id: str = None,
    max_results: int = 20,
) -> dict:
    """
    Query the astronomical validation results.
    Returns observations cross-referenced against modern calculations.
    """
    from collections import Counter

    results = []
    for r in VALIDATION:
        if status and r.get("status") != status:
            continue
        if phenomenon_type and r.get("phenomenon_type") != phenomenon_type:
            continue
        if tablet_id and r.get("tablet_id") != tablet_id:
            continue
        results.append(r)

    summary = Counter(r.get("status") for r in VALIDATION)
    by_type = Counter(
        f"{r.get('phenomenon_type')}:{r.get('status')}"
        for r in VALIDATION
        if r.get("status") not in ("no_astronomical_check", "not_yet_implemented", "skip")
    )

    return {
        "total_validation_results": len(VALIDATION),
        "status_summary": dict(summary),
        "filtered_count": len(results),
        "returned": len(results[:max_results]),
        "results": results[:max_results],
        "notable_agreements": [
            r for r in VALIDATION
            if r.get("status") == "agreement"
        ][:10],
    }


# ---------------------------------------------------------------------------
# Tool definitions for Claude
# ---------------------------------------------------------------------------

TOOLS = [
    {
        "name": "resolve_name",
        "description": (
            "Resolve any celestial body name — modern (Spica, Aldebaran, Jupiter), "
            "Bayer (α Virginis, β Capricorni), or Akkadian (Dilbat, SA₄-šá-ABSIN) — "
            "to its canonical identifier and return all known aliases and corpus statistics."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "The name to resolve."}
            },
            "required": ["name"],
        },
    },
    {
        "name": "search_observations",
        "description": (
            "Search the structured observation records extracted from the Babylonian "
            "Astronomical Diaries. All name parameters are resolved through the name index "
            "automatically. Returns matching observations with source translations."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "body": {
                    "type": "string",
                    "description": "Primary celestial body (subject of the observation). "
                                   "Any name variant accepted."
                },
                "reference_object": {
                    "type": "string",
                    "description": "Reference body the subject is measured against. "
                                   "Any name variant accepted."
                },
                "phenomenon_type": {
                    "type": "string",
                    "description": "One of: lunar_position, planet_position, "
                                   "planet_star_position, planet_planet_position, "
                                   "eclipse_lunar, eclipse_solar, eclipse_stellar, "
                                   "first_appearance, last_appearance, stationary_point, "
                                   "conjunction, weather, river_level, economic, "
                                   "timing_measurement, other_astronomical",
                },
                "tablet_id": {
                    "type": "string",
                    "description": "Oracc tablet ID, e.g. X102611"
                },
                "day_number": {
                    "type": "integer",
                    "description": "Babylonian calendar day number (1-30)"
                },
                "min_confidence": {
                    "type": "number",
                    "description": "Minimum extraction confidence (0.0-1.0). Default 0."
                },
                "max_results": {
                    "type": "integer",
                    "description": "Maximum results to return. Default 20."
                },
            },
        },
    },
    {
        "name": "get_line_context",
        "description": (
            "Retrieve a tablet line and its surrounding lines for context. "
            "Useful for understanding what else was recorded on the same night "
            "or in the same diary entry."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "line_ref": {
                    "type": "string",
                    "description": "The Oracc line reference, e.g. X102611.5"
                },
                "context_lines": {
                    "type": "integer",
                    "description": "Number of lines before and after to include. Default 3."
                },
            },
            "required": ["line_ref"],
        },
    },
    {
        "name": "get_validation_results",
        "description": (
            "Query the astronomical validation results — observations cross-referenced "
            "against modern JPL Horizons calculations and Simbad star positions. "
            "Use to answer questions about which observations have been confirmed, "
            "which show discrepancies, and what the validation found."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "description": "Filter by validation status: agreement, discrepancy, "
                                   "error, skip, no_astronomical_check, not_yet_implemented"
                },
                "phenomenon_type": {
                    "type": "string",
                    "description": "Filter by phenomenon type, e.g. eclipse_lunar, stationary_point"
                },
                "tablet_id": {
                    "type": "string",
                    "description": "Filter by tablet ID, e.g. X102611"
                },
                "max_results": {
                    "type": "integer",
                    "description": "Maximum results to return. Default 20."
                },
            },
        },
    },
]


# ---------------------------------------------------------------------------
# Tool dispatcher
# ---------------------------------------------------------------------------

def dispatch_tool(name: str, inputs: dict) -> str:
    if name == "resolve_name":
        result = resolve_name(**inputs)
    elif name == "search_observations":
        result = search_observations(**inputs)
    elif name == "get_line_context":
        result = get_line_context(**inputs)
    elif name == "get_validation_results":
        result = get_validation_results(**inputs)
    else:
        result = {"error": f"Unknown tool: {name}"}
    return json.dumps(result, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# Agent REPL
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """You are AstroScribe, an expert assistant for the Babylonian 
Astronomical Diaries dataset. You have access to 2,821 structured astronomical 
observations extracted from 89 cuneiform tablets spanning roughly 400 BCE to 
roughly 100 BCE, covering the reigns of Achaemenid and Hellenistic kings.

You have four tools:
- resolve_name: look up any celestial body by any name (modern, Bayer, or Akkadian)
- search_observations: query the structured observation records (now includes Julian dates)
- get_line_context: get surrounding diary lines for context
- get_validation_results: query astronomical validation results from JPL Horizons

Always resolve body names before searching. When presenting results:
- Give counts and representative examples
- Translate Akkadian terms for the user
- Note confidence levels and damage where relevant
- Note Julian dates where available
- Be precise about what the dataset does and does not contain
- The dataset covers ADART1 only (89 tablets). Other volumes exist but are not 
  in this dataset.
- Validation note: discrepancies in lunar/planetary positions are mostly due to 
  approximate dating (month-start applied across multi-month tablets), not errors 
  in the ancient records. Eclipse and stationary point validations are most reliable.

Corpus statistics for reference:
- 2,821 total observations across 89 tablets
- 64 unique celestial bodies indexed
- Most common: Venus (317), Jupiter (250), Mars (249), Mercury (243), Saturn (207)
- Most referenced Normal Star: α Virginis / Spica (99 mentions)
"""


def run_agent(user_message: str, conversation_history: list) -> tuple[str, list]:
    """Run one turn of the agent. Returns (response_text, updated_history)."""
    client = anthropic.Anthropic()

    conversation_history.append({"role": "user", "content": user_message})
    messages = conversation_history.copy()

    while True:
        response = client.messages.create(
            model="claude-sonnet-4-5",
            max_tokens=4096,
            system=SYSTEM_PROMPT,
            tools=TOOLS,
            messages=messages,
        )

        # Collect any text content.
        text_parts = [b.text for b in response.content if b.type == "text"]

        # If no tool use, we're done.
        if response.stop_reason != "tool_use":
            final_text = "\n".join(text_parts)
            conversation_history.append(
                {"role": "assistant", "content": response.content}
            )
            return final_text, conversation_history

        # Process tool calls.
        tool_results = []
        for block in response.content:
            if block.type == "tool_use":
                print(f"  [tool: {block.name}({json.dumps(block.input)[:80]}...)]")
                result_str = dispatch_tool(block.name, block.input)
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": result_str,
                })

        # Add assistant turn + tool results to messages and loop.
        messages.append({"role": "assistant", "content": response.content})
        messages.append({"role": "user", "content": tool_results})


def main():
    print("\n" + "=" * 60)
    print("AstroScribe — Babylonian Astronomical Diaries Agent")
    print("=" * 60)
    print("Ask anything about the dataset. Type 'quit' to exit.\n")

    history = []
    while True:
        try:
            user_input = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye.")
            break

        if not user_input:
            continue
        if user_input.lower() in ("quit", "exit", "q"):
            print("Goodbye.")
            break

        response, history = run_agent(user_input, history)
        print(f"\nAstroScribe: {response}\n")


if __name__ == "__main__":
    main()
