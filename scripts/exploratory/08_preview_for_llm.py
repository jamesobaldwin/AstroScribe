"""
08_preview_for_llm.py

Preview the merged records that we'll send to the LLM.
Shows lines with celestial objects, their translations, and damage info.
Helps us design the LLM prompt with real examples.

No network requests. Reads local file only.

Usage:  uv run scripts/08_preview_for_llm.py
"""
import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
LINES_PATH   = PROJECT_ROOT / "data" / "interim" / "adart1_all_lines_with_translation.json"


def main():
    records = json.loads(LINES_PATH.read_text(encoding="utf-8"))

    # Focus on lines that have celestial objects and translations.
    cn_lines = [
        r for r in records
        if r["contains_celestial_name"] and r.get("translation_en")
    ]
    print(f"Total records:                    {len(records)}")
    print(f"Lines with CN + translation:      {len(cn_lines)}")

    # Show a diverse sample: one from each phenomenon type we expect.
    # Pick lines based on keywords in translation.
    keywords = {
        "lunar_position":   ["moon was", "moon stood"],
        "planet_position":  ["Venus", "Jupiter", "Mars", "Saturn", "Mercury"],
        "eclipse":          ["eclipse"],
        "conjunction":      ["conjunction", "passed"],
        "first_appearance": ["first appearance", "last appearance"],
        "monthly_summary":  ["at that time", "end of the month"],
    }

    print("\n" + "=" * 80)
    print("SAMPLE LINES BY PHENOMENON TYPE")
    print("=" * 80)

    shown = set()
    for phenomenon, kws in keywords.items():
        candidates = [
            r for r in cn_lines
            if any(kw.lower() in (r.get("translation_en") or "").lower() for kw in kws)
            and r["line_ref"] not in shown
            and r["damage_fraction"] < 0.5   # prefer less damaged lines
        ]
        if not candidates:
            print(f"\n[{phenomenon}] — no candidates found")
            continue

        # Pick the least damaged example.
        example = sorted(candidates, key=lambda x: x["damage_fraction"])[0]
        shown.add(example["line_ref"])

        print(f"\n[{phenomenon}]  {example['tablet_id']}  {example['line_label']}")
        print(f"  damage:      missing={example['damage_missing_count']}  "
              f"damaged={example['damage_damaged_count']}  "
              f"fraction={example['damage_fraction']:.1%}")
        print(f"  translit:    {example['transliteration'][:100]}")
        print(f"  lemma:       {example['lemmatization'][:100]}")
        print(f"  translation: {example['translation_en'][:120]}")
        print(f"  CN objects:  {[o['gw'] for o in example['celestial_objects']]}")
        if example["month_names"]:
            print(f"  months:      {[m['gw'] for m in example['month_names']]}")
        if example["numbers"]:
            print(f"  numbers:     {[n['frag'] for n in example['numbers']][:10]}")

    # Also show the worst-case: a dense monthly summary line.
    dense = sorted(cn_lines, key=lambda x: len(x["celestial_objects"]), reverse=True)[:3]
    print("\n" + "=" * 80)
    print("DENSEST LINES (most celestial objects) — LLM stress test")
    print("=" * 80)
    for r in dense:
        print(f"\n  {r['tablet_id']}  {r['line_label']}  "
              f"({len(r['celestial_objects'])} CN objects)")
        print(f"  translation: {(r.get('translation_en') or '')[:200]}")
        print(f"  CN objects:  {[o['gw'] for o in r['celestial_objects']]}")

    # Show the exact JSON we'll send to the LLM for one clean line.
    print("\n" + "=" * 80)
    print("EXACT LLM INPUT FORMAT (one clean example)")
    print("=" * 80)
    clean = sorted(
        [r for r in cn_lines if r["damage_fraction"] < 0.2],
        key=lambda x: len(x["celestial_objects"]),
        reverse=True,
    )
    if clean:
        example = clean[0]
        llm_input = {
            "tablet_id":       example["tablet_id"],
            "line_label":      example["line_label"],
            "surface":         example["surface"],
            "transliteration": example["transliteration"],
            "lemmatization":   example["lemmatization"],
            "translation_en":  example["translation_en"],
            "celestial_objects": example["celestial_objects"],
            "numbers":         example["numbers"],
            "damage_fraction": example["damage_fraction"],
        }
        print(json.dumps(llm_input, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
