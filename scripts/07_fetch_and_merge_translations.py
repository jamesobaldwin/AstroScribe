"""
07_fetch_and_merge_translations.py

For each of the 89 tablets in adart1:
  1. Fetch the TEI XML from Oracc
  2. Extract per-line English translations (from <div3> elements in the
     translation section, keyed by xtr:ref which matches our line_ref)
  3. Merge translations into data/interim/adart1_all_lines.json

Output:
  data/interim/adart1_all_lines_with_translation.json

The translation text is cleaned up: <span> tags stripped, internal
whitespace normalized, damage markers like [...] preserved as-is.

Usage:
    uv run scripts/07_fetch_and_merge_translations.py

Runtime: ~89 HTTP requests. Oracc is slow — expect 5-15 minutes.
The script is restartable: already-fetched TEI files are cached in
data/raw/tei/ and skipped on subsequent runs.
"""
import json
import re
import time
from pathlib import Path

import requests
import urllib3
from bs4 import BeautifulSoup

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

PROJECT_ROOT  = Path(__file__).resolve().parent.parent
LINES_PATH    = PROJECT_ROOT / "data" / "interim" / "adart1_all_lines.json"
OUT_PATH      = PROJECT_ROOT / "data" / "interim" / "adart1_all_lines_with_translation.json"
TEI_CACHE_DIR = PROJECT_ROOT / "data" / "raw" / "tei"
TEI_CACHE_DIR.mkdir(parents=True, exist_ok=True)

BASE_TEI_URL = "https://oracc.museum.upenn.edu/adsd/adart1/tei/{tablet_id}.xml"
REQUEST_DELAY = 1.5   # seconds between requests — be polite to Oracc's server


# ---------------------------------------------------------------------------
# TEI fetch (with local cache)
# ---------------------------------------------------------------------------

def fetch_tei(tablet_id: str, session: requests.Session) -> bytes | None:
    cache_path = TEI_CACHE_DIR / f"{tablet_id}.xml"
    if cache_path.exists() and cache_path.stat().st_size > 500:
        return cache_path.read_bytes()

    url = BASE_TEI_URL.format(tablet_id=tablet_id)
    try:
        r = session.get(url, timeout=120, verify=False)
        if r.status_code == 200 and len(r.content) > 500:
            cache_path.write_bytes(r.content)
            return r.content
        else:
            print(f"  WARN {tablet_id}: status={r.status_code} size={len(r.content)}")
            return None
    except Exception as e:
        print(f"  ERROR {tablet_id}: {type(e).__name__}: {e}")
        return None


# ---------------------------------------------------------------------------
# TEI translation extraction
# ---------------------------------------------------------------------------

def clean_translation_text(span_el) -> str:
    """
    Extract readable text from a <span type="cell"> element.
    Preserves [...] damage markers. Normalises whitespace.
    The individual words are wrapped in <span type="w"> and damage brackets
    in <span type="r">, so we just join all text nodes.
    """
    raw = span_el.get_text(separator=" ")
    # Collapse multiple spaces.
    cleaned = re.sub(r" {2,}", " ", raw).strip()
    # Tighten spacing around brackets: "[ ..." → "[..." and "... ]" → "...]"
    cleaned = re.sub(r"\[ ", "[", cleaned)
    cleaned = re.sub(r" \]", "]", cleaned)
    cleaned = re.sub(r"\( ", "(", cleaned)
    cleaned = re.sub(r" \)", ")", cleaned)
    return cleaned


def extract_translations(xml_bytes: bytes) -> dict[str, str]:
    """
    Parse a TEI XML file and return a dict mapping
    line_ref (e.g. "X103322.2") → English translation string.
    """
    soup = BeautifulSoup(xml_bytes, "xml")

    # Find the English translation div1.
    trans_div = soup.find("div1", attrs={"type": "translation", "xml:lang": "en"})
    if not trans_div:
        # Try without namespace prefix.
        trans_div = soup.find(
            lambda tag: tag.name in ("div1", "tei:div1")
            and tag.get("type") == "translation"
        )
    if not trans_div:
        return {}

    translations = {}
    for div3 in trans_div.find_all(
        lambda tag: tag.name in ("div3", "tei:div3")
        and tag.get("type") == "tr"
    ):
        # xtr:ref is the line_ref key, e.g. "X103322.2"
        line_ref = div3.get("xtr:ref") or div3.get("ref")
        if not line_ref:
            continue

        # Text lives inside <p><span type="cell">
        cell = div3.find(
            lambda tag: tag.name in ("span", "tei:span")
            and tag.get("type") == "cell"
        )
        if cell:
            translations[line_ref] = clean_translation_text(cell)
        else:
            # Fallback: just get all text in the div3.
            translations[line_ref] = re.sub(
                r" {2,}", " ", div3.get_text(separator=" ").strip()
            )

    return translations


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    if not LINES_PATH.exists():
        raise SystemExit(f"ERROR: {LINES_PATH} not found. Run 04_parse_corpus.py first.")

    records = json.loads(LINES_PATH.read_text(encoding="utf-8"))
    print(f"Loaded {len(records)} line records.")

    # Collect unique tablet IDs.
    tablet_ids = sorted({r["tablet_id"] for r in records})
    print(f"Unique tablets: {len(tablet_ids)}")

    session = requests.Session()
    session.headers.update(
        {"User-Agent": "babylon-astronomy-research/0.1 (educational)"}
    )

    # Fetch and parse translations for every tablet.
    all_translations: dict[str, str] = {}  # line_ref → translation
    fetched = skipped = failed = 0

    for i, tablet_id in enumerate(tablet_ids):
        cached = (TEI_CACHE_DIR / f"{tablet_id}.xml").exists()
        status = "cached" if cached else "fetching"
        print(f"  [{i+1:3d}/{len(tablet_ids)}] {tablet_id}  ({status})")

        xml_bytes = fetch_tei(tablet_id, session)
        if xml_bytes:
            translations = extract_translations(xml_bytes)
            all_translations.update(translations)
            fetched += 1
            if not cached:
                time.sleep(REQUEST_DELAY)
        else:
            failed += 1

    print(f"\nFetched: {fetched}  Failed: {failed}")
    print(f"Total translation lines extracted: {len(all_translations)}")

    # Merge translations into records.
    matched = unmatched = 0
    for record in records:
        lr = record["line_ref"]
        translation = all_translations.get(lr)
        record["translation_en"] = translation   # None if not found
        if translation:
            matched += 1
        else:
            unmatched += 1

    print(f"Matched: {matched}  Unmatched: {unmatched}")

    OUT_PATH.write_text(
        json.dumps(records, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"\nWrote {len(records)} records → {OUT_PATH}")

    # Quick sanity check: print a few lines with translations.
    print("\nSample records with translation:")
    sample = [r for r in records if r.get("translation_en")][:5]
    for r in sample:
        print(f"\n  {r['tablet_id']}  {r['line_label']}")
        print(f"  translit: {r['transliteration'][:80]}")
        print(f"  translation: {r['translation_en'][:120]}")


if __name__ == "__main__":
    main()
