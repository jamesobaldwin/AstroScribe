"""
06b_inspect_tei_translation.py

Read the saved X103322.xml and print the translation section in detail
so we understand exactly how translation lines map to line labels.

No network requests. Reads local file only.

Usage:  uv run scripts/06b_inspect_tei_translation.py
"""
from pathlib import Path
from bs4 import BeautifulSoup

PROJECT_ROOT = Path(__file__).resolve().parent.parent
XML_PATH     = PROJECT_ROOT / "data" / "raw" / "X103322.xml"


def main():
    if not XML_PATH.exists():
        raise SystemExit(f"ERROR: {XML_PATH} not found. Run 06_explore_tei.py first.")

    content = XML_PATH.read_bytes()
    soup = BeautifulSoup(content, "xml")

    # --- Find the translation div ---
    translation_div = soup.find("div1", attrs={"type": "translation"})
    if not translation_div:
        print("No translation div1 found.")
        return

    print("Found translation div1")
    print(f"  xml:lang: {translation_div.get('xml:lang')}")
    print(f"  subtype:  {translation_div.get('subtype')}")

    # --- Print all child elements of translation div ---
    print("\n--- All direct and nested elements in translation div ---")
    from collections import Counter
    tag_counter = Counter(el.name for el in translation_div.find_all())
    for tag, count in tag_counter.most_common():
        print(f"  <{tag:<15}  {count}")

    # --- Print each <p> element with its content ---
    print("\n--- Each <p> in the translation div ---")
    for i, p in enumerate(translation_div.find_all("p")):
        print(f"\n  <p #{i+1}>")
        # Print child elements of this <p>
        for child in p.children:
            if hasattr(child, 'name') and child.name:
                text = child.get_text(separator="", strip=True)
                attrs = dict(list(child.attrs.items())[:4])
                print(f"    <{child.name} {attrs}>  {text[:120]}")

    # --- Print raw XML of just the translation div (first 4000 chars) ---
    print("\n--- Raw XML of translation div (first 4000 chars) ---")
    raw = str(translation_div)
    print(raw[:4000])

    # --- Now find the transliteration div and check lb elements ---
    print("\n\n--- Line breaks (lb) in transliteration div ---")
    translit_div = soup.find("text", attrs={"type": "transliteration"})
    if translit_div:
        for lb in translit_div.find_all("lb"):
            n = lb.get("n")
            # Get text that follows this lb until the next lb
            print(f"  lb n='{n}'")

    # --- Check lb elements in translation div ---
    print("\n--- Line breaks (lb) in translation div ---")
    for lb in translation_div.find_all("lb"):
        n = lb.get("n")
        # Get following text
        following = ""
        for sib in lb.next_siblings:
            if hasattr(sib, 'name') and sib.name == "lb":
                break
            text = sib.get_text(strip=True) if hasattr(sib, 'get_text') else str(sib).strip()
            following += text + " "
        print(f"  lb n='{n}'  ->  {following[:120]}")


if __name__ == "__main__":
    main()
