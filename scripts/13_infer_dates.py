"""
13_infer_dates.py

For each tablet in ADART1:
  1. Use Claude to read the colophon/bottom-edge lines and extract:
     - king name
     - regnal year
     - month range covered by the tablet
  2. Convert to astronomical year using the king list
  3. Look up each Babylonian month in the Parker-Dubberstein table
  4. Add the day_number from each observation to compute a Julian Day Number
  5. Convert JDN to proleptic Julian calendar date

Output:
  data/processed/adart1_observations_dated.json  — observations with julian_date added
  data/processed/tablet_dating.json              — per-tablet dating metadata

Usage:  uv run scripts/13_infer_dates.py
"""
import json
import time
from pathlib import Path

import anthropic
from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT   = Path(__file__).resolve().parent.parent
OBS_PATH       = PROJECT_ROOT / "data" / "processed" / "adart1_observations.json"
LINES_PATH     = PROJECT_ROOT / "data" / "interim"   / "adart1_all_lines_with_translation.json"
CALENDAR_PATH  = PROJECT_ROOT / "data" / "processed" / "babylonian_calendar.json"
OUT_OBS        = PROJECT_ROOT / "data" / "processed" / "adart1_observations_dated.json"
OUT_DATING     = PROJECT_ROOT / "data" / "processed" / "tablet_dating.json"
DATING_CACHE   = PROJECT_ROOT / "data" / "processed" / "dating_cache.json"

REQUEST_DELAY  = 0.3


# ---------------------------------------------------------------------------
# Calendar utilities
# ---------------------------------------------------------------------------

def load_calendar():
    return json.loads(CALENDAR_PATH.read_text(encoding="utf-8"))


def regnal_to_astro(calendar: dict, king: str, regnal_year: int) -> int | None:
    king_list = calendar["king_list"]
    king = king.strip()

    # Normalise known variants before lookup.
    KING_ALIASES = {
        # Umakuš is the Akkadian rendering of Artaxerxes
        "umakuš":   "Artaxerxes",
        "umakush":  "Artaxerxes",
        "umakus":   "Artaxerxes",
    }
    normalised = KING_ALIASES.get(king.lower(), king)

    # --- Special case 1: Seleucid co-regency ---
    # "Antiochus and Seleucus" or "Seleucus and Antiochus" use the
    # continuous Seleucid Era count starting at -311 (SE year 1).
    # Years 1-31 fall under Seleucus I; years 32+ under Antiochus I solo.
    if "seleucus" in normalised.lower() and "antiochus" in normalised.lower():
        astro = -311 + (regnal_year - 1)
        # Valid if within combined Seleucid span -311 to -261
        if -312 <= astro <= -260:
            return astro
        return None

    # --- Special case 2: Ambiguous "Artaxerxes" ---
    # Try Artaxerxes I first; if year is out of range, try Artaxerxes II.
    if normalised.lower() in ("artaxerxes", "artaxerxes i"):
        for key in ("Artaxerxes I", "Artaxerxes II", "Artaxerxes III"):
            entry = king_list.get(key)
            if not entry:
                continue
            first_year, last_year = entry
            astro = first_year + (regnal_year - 1)
            if first_year - 1 <= astro <= last_year + 1:
                return astro
        return None

    # --- Special case 3: Ambiguous "Alexander" ---
    # Try Alexander III first; if out of range, try Alexander IV.
    if normalised.lower() in ("alexander", "alexander iii"):
        for key in ("Alexander III", "Alexander IV"):
            entry = king_list.get(key)
            if not entry:
                continue
            first_year, last_year = entry
            astro = first_year + (regnal_year - 1)
            if first_year - 1 <= astro <= last_year + 1:
                return astro
        return None

    # --- General case ---
    entry = king_list.get(normalised)
    if not entry:
        for k, v in king_list.items():
            if k.lower() == normalised.lower():
                entry = v
                break
    if not entry:
        return None

    first_year, last_year = entry
    astro = first_year + (regnal_year - 1)

    # Sanity check: result must fall within known reign.
    if not (first_year - 1 <= astro <= last_year + 1):
        return None

    return astro


def oracc_month_to_number(calendar: dict, month_name: str) -> int | None:
    mapping = calendar["oracc_month_names"]
    return mapping.get(month_name) or mapping.get(month_name.strip())


def get_month_jdn(calendar: dict, astro_year: int, month_number: int) -> int | None:
    key = f"{astro_year}_{month_number}"
    entry = calendar["months"].get(key)
    return entry["jdn"] if entry else None


def jdn_to_julian(jdn: int) -> dict:
    jdn = int(jdn)
    c = jdn + 32082
    d = (4 * c + 3) // 1461
    e = c - (1461 * d) // 4
    m = (5 * e + 2) // 153
    day   = e - (153 * m + 2) // 5 + 1
    month = m + 3 - 12 * (m // 10)
    year  = d - 4800 + m // 10
    bce   = f"{1 - year} BCE" if year <= 0 else f"{year} CE"
    return {"astro_year": year, "month": month, "day": day, "bce": bce,
            "iso_approx": f"{bce} {month:02d}/{day:02d}"}


# ---------------------------------------------------------------------------
# LLM colophon extraction
# ---------------------------------------------------------------------------

COLOPHON_SYSTEM = """You are an expert in Babylonian astronomy and the 
Astronomical Diaries. You will be given the bottom-edge and colophon lines
of a diary tablet. Extract the dating information.

Return ONLY a JSON object with these fields:
{
  "king": string or null,           // e.g. "Artaxerxes", "Darius", "Seleucus"
  "regnal_year": integer or null,   // e.g. 3, 29, 7
  "month_start": string or null,    // first month covered, Babylonian name e.g. "ITU.NE", "Nisannu"
  "month_end": string or null,      // last month covered
  "month_start_number": integer or null,  // 1-13
  "month_end_number": integer or null,
  "notes": string or null           // anything else relevant
}

If a field cannot be determined, use null. No other text — only the JSON object.
"""


def extract_colophon_dating(client, tablet_id: str, lines: list[dict]) -> dict:
    """Extract dating from a tablet's colophon/bottom-edge lines using Claude."""
    # Get bottom-edge and last few reverse lines — that's where colophons live.
    colophon_lines = [
        l for l in lines
        if l.get("surface") in ("bottom", "bottom_edge", "edge", "left", "left_edge",
                                 "top", "top_edge", "right", "right_edge")
        or any(x in l.get("line_label", "").lower()
               for x in ("b.e.", "l.e.", "t.e.", "r.e."))
        or (l.get("surface") == "reverse" and l.get("line_label", "").startswith("r")
            and any(c.isdigit() for c in l.get("line_label", "")))
    ]

    # Take last 5 lines of the tablet as fallback.
    if not colophon_lines:
        colophon_lines = lines[-5:]

    # Build input text.
    text_parts = []
    for l in colophon_lines[-8:]:  # last 8 colophon-ish lines
        translit = l.get("transliteration", "")
        translation = l.get("translation_en", "")
        label = l.get("line_label", "")
        if translation:
            text_parts.append(f"{label}: {translation}")
        elif translit:
            text_parts.append(f"{label}: {translit}")

    if not text_parts:
        return {"king": None, "regnal_year": None, "month_start_number": None,
                "month_end_number": None, "notes": "No colophon lines found"}

    user_msg = f"Tablet {tablet_id} — colophon/bottom lines:\n\n" + "\n".join(text_parts)

    try:
        response = client.messages.create(
            model="claude-sonnet-4-5",
            max_tokens=256,
            system=COLOPHON_SYSTEM,
            messages=[{"role": "user", "content": user_msg}],
        )
        raw = response.content[0].text.strip()
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[1].rsplit("```", 1)[0].strip()
        return json.loads(raw)
    except Exception as e:
        return {"king": None, "regnal_year": None, "month_start_number": None,
                "month_end_number": None, "notes": f"error: {e}"}


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    observations = json.loads(OBS_PATH.read_text(encoding="utf-8"))
    all_lines    = json.loads(LINES_PATH.read_text(encoding="utf-8"))
    calendar     = load_calendar()

    # Group lines by tablet.
    lines_by_tablet: dict[str, list] = {}
    for l in all_lines:
        tid = l["tablet_id"]
        if tid not in lines_by_tablet:
            lines_by_tablet[tid] = []
        lines_by_tablet[tid].append(l)

    tablet_ids = sorted(lines_by_tablet.keys())
    print(f"Tablets to date: {len(tablet_ids)}")

    # Load or create dating cache.
    if DATING_CACHE.exists():
        dating_cache = json.loads(DATING_CACHE.read_text(encoding="utf-8"))
    else:
        dating_cache = {}

    todo = [t for t in tablet_ids if t not in dating_cache]
    print(f"Already cached: {len(dating_cache)}  To process: {len(todo)}")

    client = anthropic.Anthropic()
    errors = 0

    for i, tablet_id in enumerate(todo):
        lines = lines_by_tablet[tablet_id]
        print(f"  [{i+1:3d}/{len(todo)}] {tablet_id}", end="", flush=True)

        colophon = extract_colophon_dating(client, tablet_id, lines)

        # Try to resolve to an astronomical year.
        astro_year = None
        if colophon.get("king") and colophon.get("regnal_year"):
            astro_year = regnal_to_astro(
                calendar, colophon["king"], colophon["regnal_year"]
            )

        dating_cache[tablet_id] = {
            "tablet_id":   tablet_id,
            "colophon":    colophon,
            "astro_year":  astro_year,
            "dated":       astro_year is not None,
        }

        status = f"year={astro_year}" if astro_year else "undated"
        king   = colophon.get("king") or "?"
        ryear  = colophon.get("regnal_year") or "?"
        print(f"  → {king} yr {ryear}  ({status})")

        if (i + 1) % 10 == 0:
            DATING_CACHE.write_text(
                json.dumps(dating_cache, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        time.sleep(REQUEST_DELAY)

    DATING_CACHE.write_text(
        json.dumps(dating_cache, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    dated_count   = sum(1 for v in dating_cache.values() if v.get("dated"))
    undated_count = len(dating_cache) - dated_count
    print(f"\nDated: {dated_count}  Undated: {undated_count}")

    # ---------------------------------------------------------------------------
    # Assign Julian dates to observations.
    # ---------------------------------------------------------------------------
    print("\nAssigning Julian dates to observations...")

    obs_with_dates = []
    assigned = unassigned = 0

    for obs in observations:
        tablet_id  = obs.get("tablet_id")
        day_number = obs.get("day_number")
        dating     = dating_cache.get(tablet_id, {})
        astro_year = dating.get("astro_year")
        colophon   = dating.get("colophon", {})

        julian_date = None

        if astro_year is not None and day_number is not None:
            # Determine which Babylonian month this observation falls in.
            # Use month_start_number from the colophon as the base month.
            month_num = colophon.get("month_start_number")

            if month_num:
                month_jdn = get_month_jdn(calendar, astro_year, month_num)
                if month_jdn:
                    obs_jdn    = month_jdn + (day_number - 1)
                    julian_date = jdn_to_julian(obs_jdn)
                    assigned   += 1
                else:
                    unassigned += 1
            else:
                unassigned += 1
        else:
            unassigned += 1

        obs_out = dict(obs)
        obs_out["julian_date"]  = julian_date
        obs_out["astro_year"]   = astro_year
        obs_with_dates.append(obs_out)

    print(f"  Assigned: {assigned}  Unassigned: {unassigned}")

    # Save outputs.
    OUT_OBS.parent.mkdir(parents=True, exist_ok=True)
    OUT_OBS.write_text(
        json.dumps(obs_with_dates, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    OUT_DATING.write_text(
        json.dumps(dating_cache, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print(f"\nObservations with dates → {OUT_OBS}")
    print(f"Tablet dating metadata  → {OUT_DATING}")

    # Show a few dated eclipse examples.
    print("\nSample dated eclipse observations:")
    eclipses = [
        o for o in obs_with_dates
        if "eclipse" in (o.get("phenomenon_type") or "")
        and o.get("julian_date")
    ]
    for e in eclipses[:5]:
        print(f"  {e['tablet_id']} {e['line_label']}  "
              f"[{e['phenomenon_type']}]  "
              f"day {e.get('day_number')}  "
              f"→ {e['julian_date']['bce']} "
              f"{e['julian_date']['month']:02d}/{e['julian_date']['day']:02d}")


if __name__ == "__main__":
    main()
