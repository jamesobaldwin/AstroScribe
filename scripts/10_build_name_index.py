"""
10_build_name_index.py

Build a unified celestial body name index from:
  1. The corpus itself (every unique Akkadian name + guide word pair)
  2. A curated mapping of Bayer designations to IAU proper names

Output: data/processed/name_index.json

Structure of each entry:
{
  "canonical": "α Virginis",        # Bayer designation as canonical ID
  "proper_name": "Spica",           # IAU proper name if one exists
  "akkadian_cf": "SA₄-šá-ABSIN",   # Akkadian citation form from Oracc
  "akkadian_gw": "α Virginis",      # Oracc guide word (modern ID)
  "aliases": ["Spica", "α Vir", "alpha Virginis", "SA₄-šá-ABSIN", ...]
  "body_type": "normal_star",       # planet / normal_star / zodiac / luminary
  "corpus_count": 99                # occurrences in ADART1
}

Usage:  uv run scripts/10_build_name_index.py
"""
import json
from collections import Counter, defaultdict
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
LINES_PATH   = PROJECT_ROOT / "data" / "interim" / "adart1_all_lines_with_translation.json"
OBS_PATH     = PROJECT_ROOT / "data" / "processed" / "adart1_observations.json"
OUT_PATH     = PROJECT_ROOT / "data" / "processed" / "name_index.json"

# ---------------------------------------------------------------------------
# Curated mapping: Oracc guide word → canonical Bayer + IAU proper name
# This covers the bodies that actually appear in the corpus.
# ---------------------------------------------------------------------------

CURATED = {
    # Planets
    "Venus":   {"canonical": "Venus",   "proper_name": "Venus",   "body_type": "planet"},
    "Jupiter": {"canonical": "Jupiter", "proper_name": "Jupiter", "body_type": "planet"},
    "Mars":    {"canonical": "Mars",    "proper_name": "Mars",    "body_type": "planet"},
    "Saturn":  {"canonical": "Saturn",  "proper_name": "Saturn",  "body_type": "planet"},
    "Mercury": {"canonical": "Mercury", "proper_name": "Mercury", "body_type": "planet"},

    # Luminaries
    "moon":    {"canonical": "Moon",    "proper_name": "Moon",    "body_type": "luminary"},
    "sun":     {"canonical": "Sun",     "proper_name": "Sun",     "body_type": "luminary"},

    # Zodiac signs
    "Aries":       {"canonical": "Aries",       "proper_name": "Aries",       "body_type": "zodiac"},
    "Taurus":      {"canonical": "Taurus",       "proper_name": "Taurus",      "body_type": "zodiac"},
    "Gemini":      {"canonical": "Gemini",       "proper_name": "Gemini",      "body_type": "zodiac"},
    "Cancer":      {"canonical": "Cancer",       "proper_name": "Cancer",      "body_type": "zodiac"},
    "Leo":         {"canonical": "Leo",          "proper_name": "Leo",         "body_type": "zodiac"},
    "Virgo":       {"canonical": "Virgo",        "proper_name": "Virgo",       "body_type": "zodiac"},
    "Libra":       {"canonical": "Libra",        "proper_name": "Libra",       "body_type": "zodiac"},
    "Scorpio":     {"canonical": "Scorpio",      "proper_name": "Scorpio",     "body_type": "zodiac"},
    "Sagittarius": {"canonical": "Sagittarius",  "proper_name": "Sagittarius", "body_type": "zodiac"},
    "Capricorn":   {"canonical": "Capricorn",    "proper_name": "Capricorn",   "body_type": "zodiac"},
    "Aquarius":    {"canonical": "Aquarius",     "proper_name": "Aquarius",    "body_type": "zodiac"},
    "Pisces":      {"canonical": "Pisces",       "proper_name": "Pisces",      "body_type": "zodiac"},

    # Normal Stars (Bayer → proper name)
    "α Virginis":    {"canonical": "α Virginis",  "proper_name": "Spica",    "body_type": "normal_star"},
    "β Virginis":    {"canonical": "β Virginis",  "proper_name": "Zavijava", "body_type": "normal_star"},
    "γ Virginis":    {"canonical": "γ Virginis",  "proper_name": "Porrima",  "body_type": "normal_star"},
    "α Leonis":      {"canonical": "α Leonis",    "proper_name": "Regulus",  "body_type": "normal_star"},
    "β Leonis":      {"canonical": "β Leonis",    "proper_name": "Denebola", "body_type": "normal_star"},
    "α Tauri":       {"canonical": "α Tauri",     "proper_name": "Aldebaran","body_type": "normal_star"},
    "η Tauri":       {"canonical": "η Tauri",     "proper_name": "Alcyone",  "body_type": "normal_star"},
    "ζ Tauri":       {"canonical": "ζ Tauri",     "proper_name": "Tianguan", "body_type": "normal_star"},
    "β Tauri":       {"canonical": "β Tauri",     "proper_name": "Elnath",   "body_type": "normal_star"},
    "α Scorpii":     {"canonical": "α Scorpii",   "proper_name": "Antares",  "body_type": "normal_star"},
    "β Scorpii":     {"canonical": "β Scorpii",   "proper_name": "Acrab",    "body_type": "normal_star"},
    "α Librae":      {"canonical": "α Librae",    "proper_name": "Zubenelgenubi", "body_type": "normal_star"},
    "β Librae":      {"canonical": "β Librae",    "proper_name": "Zubeneschamali", "body_type": "normal_star"},
    "α Capricorni":  {"canonical": "α Capricorni","proper_name": "Algedi",   "body_type": "normal_star"},
    "β Capricorni":  {"canonical": "β Capricorni","proper_name": "Dabih",    "body_type": "normal_star"},
    "η Piscium":     {"canonical": "η Piscium",   "proper_name": None,       "body_type": "normal_star"},
    "α Arietis":     {"canonical": "α Arietis",   "proper_name": "Hamal",    "body_type": "normal_star"},
    "β Arietis":     {"canonical": "β Arietis",   "proper_name": "Sheratan", "body_type": "normal_star"},
    "η Geminorum":   {"canonical": "η Geminorum", "proper_name": "Propus",   "body_type": "normal_star"},
    "β Geminorum":   {"canonical": "β Geminorum", "proper_name": "Pollux",   "body_type": "normal_star"},
    "α Geminorum":   {"canonical": "α Geminorum", "proper_name": "Castor",   "body_type": "normal_star"},
    "δ Capricorni":  {"canonical": "δ Capricorni","proper_name": "Deneb Algedi", "body_type": "normal_star"},
    "δ Cancri":      {"canonical": "δ Cancri",    "proper_name": "Asellus Australis", "body_type": "normal_star"},
    "θ Ophiuchi":    {"canonical": "θ Ophiuchi",  "proper_name": None,       "body_type": "normal_star"},
    "ϑ Ophiuchi":    {"canonical": "θ Ophiuchi",  "proper_name": None,       "body_type": "normal_star"},  # variant Unicode
    "α Ophiuchi":    {"canonical": "α Ophiuchi",  "proper_name": "Rasalhague","body_type": "normal_star"},
    "ε Leonis":      {"canonical": "ε Leonis",    "proper_name": "Ras Elased Australis", "body_type": "normal_star"},
    "θ Leonis":      {"canonical": "θ Leonis",    "proper_name": "Chertan",  "body_type": "normal_star"},
    "ϑ Leonis":      {"canonical": "θ Leonis",    "proper_name": "Chertan",  "body_type": "normal_star"},  # variant Unicode
    "Sirius":        {"canonical": "α Canis Majoris", "proper_name": "Sirius","body_type": "star"},  # not a canonical Normal Star
}

# Alternate spellings / common variants to add to aliases.
EXTRA_ALIASES = {
    "α Virginis":  ["alpha Virginis", "Alpha Virginis", "Spica", "α Vir"],
    "α Leonis":    ["alpha Leonis", "Alpha Leonis", "Regulus", "α Leo"],
    "α Tauri":     ["alpha Tauri", "Alpha Tauri", "Aldebaran", "α Tau"],
    "α Scorpii":   ["alpha Scorpii", "Alpha Scorpii", "Antares", "α Sco"],
    "β Capricorni":["beta Capricorni", "Beta Capricorni", "Dabih", "β Cap"],
    "η Tauri":     ["eta Tauri", "Alcyone", "Pleiades"],
    "Venus":       ["Dilbat", "dele-bat", "Evening Star", "Morning Star"],
    "Jupiter":     ["Kakkabu-peṣû", "MUL₂.BABBAR"],
    "Mars":        ["Ṣalbaṭānu", "AN"],
    "Saturn":      ["Kayyamānu", "GENNA"],
    "Mercury":     ["Šihṭu", "GU₄.UD"],
    "Moon":        ["Sîn", "sin", "lunar"],
    "Sun":         ["Šamaš", "šamaš₂", "solar"],
}


# ---------------------------------------------------------------------------
# Build index from corpus
# ---------------------------------------------------------------------------

def main():
    lines = json.loads(LINES_PATH.read_text(encoding="utf-8"))

    # Count occurrences of each (cf, gw) pair across the corpus.
    cn_counter: Counter = Counter()
    cf_to_gw: dict = {}

    for record in lines:
        for obj in record.get("celestial_objects", []):
            cf  = obj.get("cf") or obj.get("frag", "")
            gw  = obj.get("gw", "")
            if cf and gw:
                cn_counter[gw] += 1
                # Map cf → gw (multiple cf can share a gw e.g. constellation signs)
                if gw not in cf_to_gw:
                    cf_to_gw[gw] = set()
                cf_to_gw[gw].add(cf)

    print(f"Unique guide words (celestial bodies) in corpus: {len(cn_counter)}")
    print(f"Total CN mentions: {sum(cn_counter.values())}")

    # Build index entries.
    index = {}

    for gw, count in cn_counter.most_common():
        curated = CURATED.get(gw, {})
        canonical  = curated.get("canonical", gw)
        proper_name = curated.get("proper_name")
        body_type  = curated.get("body_type", "unknown")
        akk_forms  = sorted(cf_to_gw.get(gw, set()))

        # Build alias list: all the ways someone might refer to this body.
        aliases = set()
        aliases.add(gw)                    # guide word itself
        aliases.add(canonical)             # canonical Bayer/name
        if proper_name:
            aliases.add(proper_name)
        aliases.update(akk_forms)          # Akkadian citation forms
        aliases.update(EXTRA_ALIASES.get(canonical, []))
        aliases.update(EXTRA_ALIASES.get(gw, []))
        # Lowercase variants.
        aliases.update({a.lower() for a in list(aliases)})
        aliases.discard("")

        index[canonical] = {
            "canonical":    canonical,
            "proper_name":  proper_name,
            "akkadian_forms": akk_forms,
            "guide_word":   gw,
            "body_type":    body_type,
            "corpus_count": count,
            "aliases":      sorted(aliases),
        }

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(
        json.dumps(index, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"\nWrote {len(index)} entries → {OUT_PATH}")

    # Print summary.
    print(f"\nTop 20 bodies by corpus frequency:")
    by_count = sorted(index.values(), key=lambda x: x["corpus_count"], reverse=True)
    for entry in by_count[:20]:
        proper = f" ({entry['proper_name']})" if entry['proper_name'] else ""
        print(f"  {entry['canonical']:<25}{proper:<20}  {entry['corpus_count']:>5}  "
              f"[{entry['body_type']}]  akk: {', '.join(entry['akkadian_forms'][:2])}")

    # Show alias coverage for a few key bodies.
    print(f"\nAlias coverage for key bodies:")
    for key in ["α Virginis", "Venus", "Moon", "Jupiter"]:
        if key in index:
            print(f"\n  {key}:")
            for alias in sorted(index[key]["aliases"])[:12]:
                print(f"    '{alias}'")


if __name__ == "__main__":
    main()