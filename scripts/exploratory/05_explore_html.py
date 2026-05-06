"""
05_explore_html.py

Fetch the HTML page for one tablet and print its structure so we can
see exactly how the English translation is encoded.

Writes the raw HTML to data/raw/X103322.html for manual inspection,
and prints a structural summary to the terminal.

Usage:
    uv add beautifulsoup4
    uv run scripts/05_explore_html.py
"""
from pathlib import Path

import requests
import urllib3
from bs4 import BeautifulSoup

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUT_HTML     = PROJECT_ROOT / "data" / "raw" / "X103322.html"

# Oracc tablet page URL pattern.
TABLET_URL = "https://oracc.museum.upenn.edu/adsd/adart1/X103322"


def main():
    print(f"Fetching {TABLET_URL}")
    r = requests.get(
        TABLET_URL,
        timeout=120,
        verify=False,
        headers={"User-Agent": "babylon-astronomy-research/0.1 (educational)"},
    )
    print(f"Status: {r.status_code}  ({len(r.content):,} bytes)")
    print(f"Content-Type: {r.headers.get('Content-Type')}")

    OUT_HTML.parent.mkdir(parents=True, exist_ok=True)
    OUT_HTML.write_bytes(r.content)
    print(f"Saved raw HTML to {OUT_HTML}")

    soup = BeautifulSoup(r.content, "html.parser")

    # --- 1. Print all unique class names used in the document ---
    print("\n--- All CSS classes in this page ---")
    from collections import Counter
    class_counter = Counter()
    for tag in soup.find_all(True):
        for cls in tag.get("class", []):
            class_counter[cls] += 1
    for cls, count in class_counter.most_common(40):
        print(f"  .{cls:<35} {count:>5} occurrences")

    # --- 2. Look for anything that looks like a translation ---
    # Translations are typically in elements with classes containing
    # 'tr', 'trl', 'translation', 'en', 'eng', etc.
    print("\n--- Elements that might be translations (class contains 'tr' or 'trl') ---")
    candidates = soup.find_all(
        True,
        class_=lambda c: c and any(
            x in c for x in ("tr", "trl", "translation", " en", "eng")
        ),
    )
    print(f"  Found {len(candidates)} candidate elements")
    for el in candidates[:10]:
        text = el.get_text(strip=True)
        if text:
            print(f"  <{el.name} class='{' '.join(el.get('class', []))}'>")
            print(f"    {text[:120]}")

    # --- 3. Look for line labels we recognize ---
    # We know labels like "o 1'", "r 3", "b.e. 1" should appear somewhere.
    print("\n--- Elements containing known line labels (e.g. 'o 1') ---")
    line_label_hits = []
    for tag in soup.find_all(True):
        text = tag.get_text(strip=True)
        if text and ("o 1" in text or "r 1" in text) and len(text) < 300:
            line_label_hits.append(tag)
    print(f"  Found {len(line_label_hits)} matching elements (showing first 5)")
    for el in line_label_hits[:5]:
        text = el.get_text(strip=True)
        classes = " ".join(el.get("class", []))
        print(f"  <{el.name} class='{classes}'>  {text[:120]}")

    # --- 4. Print a small section of raw HTML around the first translation-like element ---
    print("\n--- Raw HTML around first candidate translation element ---")
    if candidates:
        first = candidates[0]
        # Get the parent and print its raw HTML for context.
        parent = first.parent
        raw = str(parent)[:2000]
        print(raw)


if __name__ == "__main__":
    main()
