"""
12_build_calendar.py

Download the Parker-Dubberstein TSV from GitHub and build a calendar
conversion table that maps (astronomical_year, babylonian_month_number)
→ Julian Day Number of month day 1.

Also embeds the Achaemenid/Hellenistic king list covering ADART1's range
(~650–100 BCE) so we can convert regnal years to astronomical years.

Output: data/processed/babylonian_calendar.json

Usage:  uv run scripts/12_build_calendar.py
"""
import csv
import json
from pathlib import Path

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TSV_CACHE    = PROJECT_ROOT / "data" / "raw" / "parker_dubberstein.tsv"
OUT_PATH     = PROJECT_ROOT / "data" / "processed" / "babylonian_calendar.json"

TSV_URL = "https://raw.githubusercontent.com/seanredmond/parker_and_dubberstein/main/parker_and_dubberstein.tsv"

# ---------------------------------------------------------------------------
# Babylonian month names → month number mapping
# ---------------------------------------------------------------------------

MONTH_NAME_TO_NUMBER = {
    "Nisannu":   1,
    "Nisannu₂":  1,  # intercalary (rare)
    "Aiaru":     2,
    "Simanu":    3,
    "Dumuzu":    4,
    "Abu":       5,
    "Ululu":     6,
    "Ululu₂":    6,  # intercalary Ululu
    "Tashritu":  7,
    "Arakhsamna": 8,
    "Kislimu":   9,
    "Tebetu":    10,
    "Shabatu":   11,
    "Addaru":    12,
    "Addaru₂":   13,  # intercalary Addaru
}

# Oracc uses different transliterations — map those too.
ORACC_MONTH_TO_NUMBER = {
    "Nisannu":    1,  "NI":  1,  "ITU.BARA₂":  1,
    "Aiaru":      2,  "AI":  2,  "ITU.GU₄":    2,
    "Simanu":     3,  "SI":  3,  "ITU.SIG₄":   3,
    "Dumuzu":     4,  "DU":  4,  "ITU.ŠU":     4,
    "Abu":        5,  "AB":  5,  "ITU.NE":     5,
    "Ululu":      6,  "UL":  6,  "ITU.KIN":    6,
    "Tashritu":   7,  "TA":  7,  "ITU.DU₆":    7,
    "Arakhsamna": 8,  "AR":  8,  "ITU.APIN":   8,
    "Kislimu":    9,  "KI":  9,  "ITU.GAN":    9,
    "Tebetu":    10,  "TE": 10,  "ITU.AB":    10,
    "Shabatu":   11,  "SH": 11,  "ITU.ZÍZ":   11,
    "Addaru":    12,  "AD": 12,  "ITU.ŠE":    12,
    "Addaru₂":   13,             "ITU.ŠE₂":   13,
    "Ululu₂":     6,
}

# ---------------------------------------------------------------------------
# King list: regnal name → (first_astronomical_year, last_astronomical_year)
# Astronomical year: 1 BCE = 0, 2 BCE = -1, etc.
# Covers Neo-Babylonian, Achaemenid, and early Hellenistic periods.
# Sources: Parker-Dubberstein pp. 10-17; Sachs & Hunger ADART introductions.
# ---------------------------------------------------------------------------

KING_LIST = {
    # Neo-Babylonian
    "Nabopolassar":         (-625, -605),
    "Nebuchadnezzar":       (-604, -562),
    "Nebuchadnezzar II":    (-604, -562),
    "Amel-Marduk":          (-561, -560),
    "Evil-Merodach":        (-561, -560),
    "Neriglissar":          (-559, -556),
    "Nabonidus":            (-555, -539),

    # Achaemenid
    "Cyrus":                (-538, -530),
    "Cambyses":             (-529, -522),
    "Darius":               (-521, -486),
    "Darius I":             (-521, -486),
    "Xerxes":               (-485, -465),
    "Xerxes I":             (-485, -465),
    "Artabanus":            (-465, -464),
    "Artaxerxes":           (-464, -424),
    "Artaxerxes I":         (-464, -424),
    "Darius II":            (-423, -405),
    "Artaxerxes II":        (-404, -359),
    "Artaxerxes III":       (-358, -338),
    "Arses":                (-337, -336),
    "Artaxerxes IV":        (-337, -336),  # = Arses
    "Darius III":           (-335, -331),

    # Macedonian / early Seleucid
    "Alexander":            (-330, -323),
    "Alexander III":        (-330, -323),
    "Philip Arrhidaeus":    (-322, -317),
    "Philip":               (-322, -317),
    "Alexander IV":         (-316, -305),
    "Antigonus":            (-305, -301),
    "Seleucus":             (-311, -281),
    "Seleucus I":           (-311, -281),
    "Antiochus":            (-280, -261),
    "Antiochus I":          (-280, -261),
    "Antiochus II":         (-260, -246),
    "Seleucus II":          (-245, -226),
    "Seleucus III":         (-225, -223),
    "Antiochus III":        (-222, -187),
    "Seleucus IV":          (-186, -175),
    "Antiochus IV":         (-174, -164),
    "Antiochus V":          (-163, -162),
    "Demetrius I":          (-161, -150),
    "Alexander Balas":      (-150, -145),
    "Demetrius II":         (-145, -138),
    "Antiochus VI":         (-144, -142),
    "Antiochus VII":        (-138, -129),
}


def regnal_to_astronomical(king: str, regnal_year: int) -> int | None:
    """
    Convert a regnal year to an astronomical year.
    e.g. "Artaxerxes", year 3 → -462 (= 463 BCE astronomical year 0-based)
    Returns None if king not found.
    """
    king_clean = king.strip()
    entry = KING_LIST.get(king_clean)
    if not entry:
        # Try case-insensitive match.
        for k, v in KING_LIST.items():
            if k.lower() == king_clean.lower():
                entry = v
                break
    if not entry:
        return None
    first_year, _ = entry
    # Regnal year 1 = first_year, year 2 = first_year + 1, etc.
    return first_year + (regnal_year - 1)


def jdn_to_julian_calendar(jdn: int) -> dict:
    """
    Convert a Julian Day Number to proleptic Julian calendar date.
    Returns {"year": int, "month": int, "day": int, "bce": str}
    Year is astronomical (0 = 1 BCE, -1 = 2 BCE, etc.)
    """
    # Standard algorithm (valid for proleptic Julian calendar)
    jdn = int(jdn)
    b = 0
    c = jdn + 32082
    d = (4 * c + 3) // 1461
    e = c - (1461 * d) // 4
    m = (5 * e + 2) // 153
    day   = e - (153 * m + 2) // 5 + 1
    month = m + 3 - 12 * (m // 10)
    year  = d - 4800 + m // 10
    # Format BCE/CE label
    if year <= 0:
        bce = f"{1 - year} BCE"
    else:
        bce = f"{year} CE"
    return {"year": year, "month": month, "day": day, "bce": bce}


def main():
    # Download TSV if not cached.
    if not TSV_CACHE.exists():
        print(f"Downloading Parker-Dubberstein TSV from GitHub...")
        r = requests.get(TSV_URL, timeout=60, verify=False)
        r.raise_for_status()
        TSV_CACHE.parent.mkdir(parents=True, exist_ok=True)
        TSV_CACHE.write_bytes(r.content)
        print(f"  Saved {len(r.content):,} bytes to {TSV_CACHE}")
    else:
        print(f"Using cached TSV: {TSV_CACHE}")

    # Parse TSV.
    # Columns: jdn, julian_year, julian_month, julian_day, month_number,
    #          month_name, month_days, new_moon, diff
    rows = []
    with open(TSV_CACHE, encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t")
        for row in reader:
            rows.append({
                "jdn":          int(row["jdn"]),
                "astro_year":   int(row["julian_year"]),
                "julian_month": int(row["julian_month"]),
                "julian_day":   int(row["julian_day"]),
                "month_number": int(row["month_number"]),
                "month_name":   row["month_name"],
                "month_days":   int(row["month_days"]),
            })

    print(f"Loaded {len(rows)} month entries spanning "
          f"{rows[0]['astro_year']} to {rows[-1]['astro_year']} (astronomical)")

    # Build lookup: (astro_year, month_number) → row
    # Note: intercalary months have month_number 6 (Ululu₂) or 13 (Addaru₂)
    calendar = {}
    for row in rows:
        key = f"{row['astro_year']}_{row['month_number']}"
        calendar[key] = row

    # Build output structure.
    output = {
        "description": (
            "Parker-Dubberstein Babylonian calendar conversion table. "
            "Key format: '{astronomical_year}_{month_number}' where "
            "astronomical_year uses 0 = 1 BCE, -1 = 2 BCE, etc. "
            "month_number 1-12 = Nisannu-Addaru; 13 = Addaru₂; 6₂ = Ululu₂."
        ),
        "coverage": {
            "first_year": rows[0]["astro_year"],
            "last_year":  rows[-1]["astro_year"],
            "total_months": len(rows),
        },
        "king_list": KING_LIST,
        "oracc_month_names": ORACC_MONTH_TO_NUMBER,
        "months": calendar,
    }

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(
        json.dumps(output, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"Written to {OUT_PATH}")

    # Sanity checks.
    print("\nSanity checks:")

    # Artaxerxes year 3 = astronomical -462
    astro = regnal_to_astronomical("Artaxerxes", 3)
    print(f"  Artaxerxes year 3 → astronomical year {astro}  (expect -462)")

    # Look up month 7 (Tashritu) of that year.
    key = f"{astro}_7"
    if key in calendar:
        entry = calendar[key]
        cal = jdn_to_julian_calendar(entry["jdn"])
        print(f"  Month 7 of year {astro}: JDN={entry['jdn']}  "
              f"→ Julian {cal['bce']} ({cal['month']}/{cal['day']})")
    else:
        print(f"  Month 7 of year {astro} not found in table")

    # Our tablet X103322 is AD -332B — year 29 of Arses? Let's check.
    # Arses reigned -337 to -336, year 29 doesn't fit. 
    # The tablet label "AD -332B" means 332 BCE, let's find that year.
    # -332 BCE = astronomical year -331
    key2 = f"-331_7"
    if key2 in calendar:
        entry2 = calendar[key2]
        cal2 = jdn_to_julian_calendar(entry2["jdn"])
        print(f"  Month 7 of astro -331 (332 BCE): JDN={entry2['jdn']}  "
              f"→ Julian {cal2['bce']} ({cal2['month']}/{cal2['day']})")


if __name__ == "__main__":
    main()
