"""
06_explore_tei.py

Fetch the TEI XML for tablet X103322 and explore its structure to find
where the English translation lives.

TEI URL: https://oracc.museum.upenn.edu/adsd/adart1/tei/X103322.xml

Saves raw XML to data/raw/X103322.xml and prints a structural summary.

Usage:  uv run scripts/06_explore_tei.py
"""
import re
from pathlib import Path
from collections import Counter

import requests
import urllib3
from bs4 import BeautifulSoup

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUT_XML      = PROJECT_ROOT / "data" / "raw" / "X103322.xml"

TEI_URL  = "https://oracc.museum.upenn.edu/adsd/adart1/tei/X103322.xml"
PRINT_URL = "http://oracc2.museum.upenn.edu/adsd/adart1/X103322/html"


def try_fetch(url, label):
    print(f"\nFetching {label}: {url}")
    try:
        r = requests.get(
            url, timeout=120, verify=False,
            headers={"User-Agent": "babylon-astronomy-research/0.1 (educational)"},
        )
        print(f"  Status: {r.status_code}  ({len(r.content):,} bytes)")
        print(f"  Content-Type: {r.headers.get('Content-Type')}")
        return r
    except Exception as e:
        print(f"  ERROR: {type(e).__name__}: {e}")
        return None


def main():
    # Try TEI XML first.
    r = try_fetch(TEI_URL, "TEI XML")
    if r and r.status_code == 200 and len(r.content) > 500:
        OUT_XML.write_bytes(r.content)
        print(f"  Saved to {OUT_XML}")
        explore_tei(r.content)
        return

    # If TEI fails, try the print/HTML view on oracc2.
    print("\nTEI failed or too small. Trying oracc2 print view...")
    r2 = try_fetch(PRINT_URL, "oracc2 print HTML")
    if r2 and r2.status_code == 200 and len(r2.content) > 500:
        out_html = PROJECT_ROOT / "data" / "raw" / "X103322_print.html"
        out_html.write_bytes(r2.content)
        print(f"  Saved to {out_html}")
        explore_html(r2.content)


def explore_tei(content: bytes):
    """Print structural summary of TEI XML."""
    soup = BeautifulSoup(content, "xml")

    print("\n" + "=" * 70)
    print("TEI XML Structure")
    print("=" * 70)

    # Top-level tags.
    root = soup.find()
    print(f"\nRoot tag: <{root.name}>  attrs: {dict(list(root.attrs.items())[:5])}")

    # Count all tag names.
    tag_counter = Counter(tag.name for tag in soup.find_all())
    print("\nAll tag names (by frequency):")
    for tag, count in tag_counter.most_common(30):
        print(f"  <{tag:<30}  {count:>5}")

    # Look for anything with 'transl' in name or attributes.
    print("\nElements with 'transl' or 'translation' in name or attributes:")
    for el in soup.find_all(True):
        name = el.name or ""
        attrs = str(el.attrs)
        if "transl" in name.lower() or "transl" in attrs.lower():
            text = el.get_text(strip=True)[:100]
            print(f"  <{name} attrs={attrs[:80]}>  {text}")

    # Look for English-language text nodes.
    print("\nElements with xml:lang='en' or lang='en':")
    for el in soup.find_all(attrs={"xml:lang": "en"}):
        text = el.get_text(strip=True)[:120]
        print(f"  <{el.name} xml:lang='en'>  {text}")
    for el in soup.find_all(attrs={"lang": "en"}):
        text = el.get_text(strip=True)[:120]
        print(f"  <{el.name} lang='en'>  {text}")

    # Show first 3000 chars of raw XML.
    print("\nFirst 3000 chars of raw XML:")
    print(content.decode("utf-8", errors="replace")[:3000])


def explore_html(content: bytes):
    """Print structural summary of print HTML."""
    soup = BeautifulSoup(content, "html.parser")

    print("\n" + "=" * 70)
    print("Print HTML Structure")
    print("=" * 70)

    tag_counter = Counter(tag.name for tag in soup.find_all())
    print("\nAll tag names (by frequency):")
    for tag, count in tag_counter.most_common(20):
        print(f"  <{tag:<25}  {count:>5}")

    print("\nAll CSS classes:")
    cls_counter = Counter()
    for tag in soup.find_all(True):
        for c in tag.get("class", []):
            cls_counter[c] += 1
    for c, count in cls_counter.most_common(30):
        print(f"  .{c:<30}  {count:>5}")

    print("\nAll visible text (elements with text, under 200 chars):")
    for el in soup.find_all(True):
        if el.name in ("script", "style"):
            continue
        text = el.get_text(strip=True)
        if text and len(text) < 200:
            classes = " ".join(el.get("class", []))
            print(f"  <{el.name} class='{classes}'>  {text[:150]}")

    print("\nFirst 3000 chars of raw HTML:")
    print(content.decode("utf-8", errors="replace")[:3000])


if __name__ == "__main__":
    main()
