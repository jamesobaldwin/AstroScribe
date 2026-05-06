"""
05b_inspect_saved_html.py

Read the already-saved X103322.html and extract everything useful:
  - all href links
  - all script src attributes
  - all form actions
  - any strings that look like API endpoints or data URLs
  - the raw text content visible on the page

No network requests. Reads local file only.

Usage:  uv run scripts/05b_inspect_saved_html.py
"""
import re
from pathlib import Path
from bs4 import BeautifulSoup

PROJECT_ROOT = Path(__file__).resolve().parent.parent
HTML_PATH    = PROJECT_ROOT / "data" / "raw" / "X103322.html"


def main():
    if not HTML_PATH.exists():
        raise SystemExit(f"ERROR: {HTML_PATH} not found. Run 05_explore_html.py first.")

    raw = HTML_PATH.read_text(encoding="utf-8", errors="replace")
    soup = BeautifulSoup(raw, "html.parser")

    # --- All href links ---
    print("=" * 70)
    print("All href links")
    print("=" * 70)
    for tag in soup.find_all(href=True):
        href = tag["href"]
        text = tag.get_text(strip=True)[:60]
        print(f"  {href:<60}  [{text}]")

    # --- All script tags ---
    print("\n" + "=" * 70)
    print("Script tags")
    print("=" * 70)
    for tag in soup.find_all("script"):
        src = tag.get("src")
        if src:
            print(f"  src: {src}")
        content = tag.string or ""
        if content.strip():
            print(f"  inline script ({len(content)} chars):")
            print("  " + content.strip()[:500].replace("\n", "\n  "))
            print()

    # --- Any string that looks like a JSON/API/REST endpoint ---
    print("\n" + "=" * 70)
    print("Strings that look like API or data endpoints")
    print("=" * 70)
    api_patterns = re.findall(
        r'["\']([^"\']*(?:json|api|rest|data|fetch|xhr|ajax|\.zip|corpusjson)[^"\']*)["\']',
        raw,
        re.IGNORECASE,
    )
    for p in sorted(set(api_patterns)):
        print(f"  {p}")

    # --- All visible text ---
    print("\n" + "=" * 70)
    print("All visible text (non-empty, under 200 chars per element)")
    print("=" * 70)
    for tag in soup.find_all(True):
        if tag.name in ("script", "style"):
            continue
        own_text = tag.get_text(separator=" ", strip=True)
        if own_text and len(own_text) < 200 and own_text not in ("", " "):
            classes = " ".join(tag.get("class", []))
            print(f"  <{tag.name} class='{classes}'> {own_text[:150]}")

    # --- Raw HTML dump (first 3000 chars) ---
    print("\n" + "=" * 70)
    print("Raw HTML (first 3000 chars)")
    print("=" * 70)
    print(raw[:3000])


if __name__ == "__main__":
    main()
