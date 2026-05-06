"""
09_extract_observations.py

Send each line record to Claude and extract structured astronomical
observation records.

Input:  data/interim/adart1_all_lines_with_translation.json
Output: data/processed/adart1_observations.json

Only lines with celestial objects AND translations are sent to the LLM.
Lines with damage_fraction > 0.6 are skipped (too broken to extract reliably).

Each line may produce 0 or more observation records. A single line like
"Jupiter was in Libra; Venus was in Aquarius" produces two records.

The script is restartable: already-processed line_refs are cached in
data/processed/extraction_cache.json and skipped on re-runs.

Usage:
    uv run scripts/09_extract_observations.py

Cost estimate: ~1235 lines × ~500 tokens avg = ~620k tokens input
At claude-sonnet-4-20250514 pricing this is roughly $2-4 total.
"""
import json
import time
from pathlib import Path

from dotenv import load_dotenv
load_dotenv()

import anthropic

PROJECT_ROOT   = Path(__file__).resolve().parent.parent
LINES_PATH     = PROJECT_ROOT / "data" / "interim" / "adart1_all_lines_with_translation.json"
OUT_PATH       = PROJECT_ROOT / "data" / "processed" / "adart1_observations.json"
CACHE_PATH     = PROJECT_ROOT / "data" / "processed" / "extraction_cache.json"

MAX_DAMAGE     = 0.6     # skip lines more damaged than this
REQUEST_DELAY  = 0.3     # seconds between API calls
MAX_TOKENS     = 4096    # per response

# ---------------------------------------------------------------------------
# System prompt — defines the extraction task for Claude
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """You are an expert in Babylonian astronomy assisting with a
research pipeline that extracts structured observation records from the
Babylonian Astronomical Diaries.

You will receive a single line from a diary tablet. Each line may contain
zero or more distinct astronomical observations. Your job is to extract each
observation as a structured JSON record.

OBSERVATION TYPES:
- lunar_position: Moon's position relative to a Normal Star or planet
- planet_position: Planet located IN a zodiac sign (monthly position statement only)
- planet_star_position: Planet's position relative to a Normal Star (distance/direction)
- planet_planet_position: One planet's position relative to another planet
- eclipse_lunar: Lunar eclipse observed or predicted
- eclipse_solar: Solar eclipse observed or predicted
- eclipse_stellar: Star or planet occulted/eclipsed
- first_appearance: First visibility of a planet or star after invisibility
- last_appearance: Last visibility before invisibility
- stationary_point: Planet reaches its stationary point (stops, reverses direction)
- conjunction: Two bodies at closest approach
- weather: Meteorological observation (clouds, rain, wind, halo)
- river_level: Tigris/Euphrates water level
- economic: Commodity prices (barley, dates, wool, etc.)
- timing_measurement: Time interval between celestial events (moonset to sunrise, etc.)
- other_astronomical: Any other astronomical observation not covered above

CRITICAL RULE: planet_position means ONLY "planet X was in zodiac sign Y" 
monthly statements. Any positional relationship involving a distance (cubits, 
fingers) uses lunar_position, planet_star_position, or planet_planet_position.

OUTPUT FORMAT:
Return ONLY a JSON array. Each element is one observation record with these fields:

{
  "phenomenon_type": string (one of the types above),
  "subject": string (primary celestial body, e.g. "Moon", "Venus", "Jupiter"),
  "reference_object": string or null (star/zodiac sign/body being referenced),
  "relationship": string or null (e.g. "in front of", "below", "in", "eclipsed"),
  "distance_value": number or null (numeric distance if given),
  "distance_unit": string or null ("cubit", "finger", "degree", etc.),
  "direction": string or null ("east", "west", "north", "south" if given),
  "watch": string or null ("first part of night", "middle of night", "last part of night",
           "morning", "afternoon", "sunset", "sunrise" — when in the day/night),
  "day_number": integer or null (day of Babylonian month if given, e.g. 8 for "Night of the 8th"),
  "confidence": float (0.0-1.0, your confidence in this extraction),
  "notes": string or null (anything ambiguous, damaged, or worth flagging)
}

RULES:
1. One JSON array per response, no other text.
2. If a line contains no extractable observations, return [].
3. Economic data and weather are valid observation types — extract them too.
4. For monthly summaries ("At that time, Jupiter was in Libra"), create one
   planet_position record per planet.
5. If damage makes a field unrecoverable, use null — do not guess.
6. The English translation is the authoritative source for meaning.
   Use transliteration and lemmatization for disambiguation only.
7. distance_value should be a decimal number: "2 1/2 cubits" → 2.5
8. day_number is the Babylonian calendar day number (1-30), not a Julian date.
"""

# ---------------------------------------------------------------------------
# Per-line prompt
# ---------------------------------------------------------------------------

def make_user_prompt(record: dict) -> str:
    cn_list = ", ".join(
        f"{o['gw']} ({o['cf']})" for o in record["celestial_objects"]
    )
    return f"""Tablet: {record['tablet_id']}  Line: {record['line_label']}  Surface: {record['surface']}

TRANSLITERATION:
{record['transliteration']}

LEMMATIZATION:
{record['lemmatization']}

ENGLISH TRANSLATION:
{record['translation_en']}

PRE-IDENTIFIED CELESTIAL OBJECTS (from lemmatization tags):
{cn_list}

Damage fraction: {record['damage_fraction']:.1%}

Extract all observations from this line as a JSON array."""


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def load_cache() -> dict:
    if CACHE_PATH.exists():
        return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    return {}


def save_cache(cache: dict):
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8")


def main():
    records = json.loads(LINES_PATH.read_text(encoding="utf-8"))

    # Filter to lines worth sending to the LLM.
    candidates = [
        r for r in records
        if r["contains_celestial_name"]
        and r.get("translation_en")
        and r["damage_fraction"] <= MAX_DAMAGE
    ]
    print(f"Total records:     {len(records)}")
    print(f"LLM candidates:    {len(candidates)}")

    cache = load_cache()
    already_done = len(cache)
    todo = [
        r for r in candidates
        if r["line_ref"] not in cache
        or "error" in cache[r["line_ref"]]
    ]    
    print(f"Already cached:    {already_done}")
    print(f"To process:        {len(todo)}")

    if not todo:
        print("Nothing to do — all candidates already processed.")
    else:
        client = anthropic.Anthropic()
        errors = 0

        for i, record in enumerate(todo):
            lr = record["line_ref"]
            print(f"  [{i+1:4d}/{len(todo)}] {record['tablet_id']} {record['line_label']}", end="", flush=True)

            try:
                response = client.messages.create(
                    model="claude-sonnet-4-6",
                    max_tokens=MAX_TOKENS,
                    system=SYSTEM_PROMPT,
                    messages=[{"role": "user", "content": make_user_prompt(record)}],
                )
                raw = response.content[0].text.strip()

                # Strip markdown fences if present.
                if raw.startswith("```"):
                    raw = raw.split("\n", 1)[1].rsplit("```", 1)[0].strip()

                # Skip any preamble text before the JSON array starts.
                bracket = raw.find("[")
                if bracket == -1:
                    raise json.JSONDecodeError("No JSON array found", raw, 0)
                observations, _ = json.JSONDecoder().raw_decode(raw[bracket:])
                cache[lr] = {
                    "tablet_id":    record["tablet_id"],
                    "line_label":   record["line_label"],
                    "line_ref":     lr,
                    "observations": observations,
                    "input_tokens": response.usage.input_tokens,
                    "output_tokens": response.usage.output_tokens,
                }
                print(f"  → {len(observations)} obs")

            except json.JSONDecodeError as e:
                print(f"  → JSON ERROR: {e}  raw={raw[:100]!r}")
                cache[lr] = {"tablet_id": record["tablet_id"], "line_ref": lr,
                             "observations": [], "error": f"json: {e}"}
                errors += 1
            except Exception as e:
                print(f"  → ERROR: {type(e).__name__}: {e}")
                cache[lr] = {"tablet_id": record["tablet_id"], "line_ref": lr,
                             "observations": [], "error": str(e)}
                errors += 1

            # Save cache every 25 records so progress isn't lost.
            if (i + 1) % 25 == 0:
                save_cache(cache)

            time.sleep(REQUEST_DELAY)

        save_cache(cache)
        print(f"\nDone. Errors: {errors}")

    # Assemble final output — flatten all observations with their provenance.
    all_observations = []
    for lr, entry in cache.items():
        for obs in entry.get("observations", []):
            obs["tablet_id"]  = entry["tablet_id"]
            obs["line_ref"]   = entry["line_ref"]
            obs["line_label"] = entry.get("line_label", "")
            all_observations.append(obs)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(
        json.dumps(all_observations, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"\nTotal observations extracted: {len(all_observations)}")
    print(f"Written to: {OUT_PATH}")

    # Quick summary by phenomenon type.
    from collections import Counter
    by_type = Counter(o.get("phenomenon_type", "unknown") for o in all_observations)
    print("\nObservations by type:")
    for ptype, count in by_type.most_common():
        print(f"  {ptype:<30}  {count:>5}")


if __name__ == "__main__":
    main()
