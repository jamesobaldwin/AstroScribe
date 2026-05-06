"""
inspect_dating.py

Print the dating cache results to understand what the LLM extracted
and why so many tablets are undated.

Usage:  uv run scripts/inspect_dating.py
"""
import json
from pathlib import Path

PROJECT_ROOT  = Path(__file__).resolve().parent.parent
DATING_CACHE  = PROJECT_ROOT / "data" / "processed" / "dating_cache.json"
LINES_PATH    = PROJECT_ROOT / "data" / "interim"   / "adart1_all_lines_with_translation.json"


def main():
    cache = json.loads(DATING_CACHE.read_text(encoding="utf-8"))
    lines_all = json.loads(LINES_PATH.read_text(encoding="utf-8"))

    lines_by_tablet: dict[str, list] = {}
    for l in lines_all:
        tid = l["tablet_id"]
        if tid not in lines_by_tablet:
            lines_by_tablet[tid] = []
        lines_by_tablet[tid].append(l)

    dated   = {k: v for k, v in cache.items() if v.get("dated")}
    undated = {k: v for k, v in cache.items() if not v.get("dated")}

    print(f"Dated: {len(dated)}  Undated: {len(undated)}\n")

    print("=" * 70)
    print("DATED TABLETS")
    print("=" * 70)
    for tid, entry in sorted(dated.items()):
        c = entry["colophon"]
        print(f"\n  {tid}  astro_year={entry['astro_year']}")
        print(f"    king={c.get('king')}  regnal_year={c.get('regnal_year')}")
        print(f"    month_start={c.get('month_start')} ({c.get('month_start_number')})"
              f"  month_end={c.get('month_end')} ({c.get('month_end_number')})")
        if c.get("notes"):
            print(f"    notes: {c['notes']}")
        # Show the actual colophon lines.
        tablet_lines = lines_by_tablet.get(tid, [])
        bottom_lines = [l for l in tablet_lines
                       if l.get("surface") in ("bottom", "bottom_edge", "edge")]
        last_lines   = tablet_lines[-3:] if not bottom_lines else bottom_lines[-3:]
        for l in last_lines:
            t = l.get("translation_en") or l.get("transliteration") or ""
            print(f"    [{l['line_label']}] {t[:100]}")

    print("\n" + "=" * 70)
    print("UNDATED — showing what the LLM found (king != null)")
    print("=" * 70)
    has_king = {k: v for k, v in undated.items() if v["colophon"].get("king")}
    for tid, entry in sorted(has_king.items()):
        c = entry["colophon"]
        print(f"\n  {tid}  king={c.get('king')}  regnal_year={c.get('regnal_year')}")
        if c.get("notes"):
            print(f"    notes: {c['notes']}")
        tablet_lines = lines_by_tablet.get(tid, [])
        last_lines   = tablet_lines[-3:]
        for l in last_lines:
            t = l.get("translation_en") or l.get("transliteration") or ""
            print(f"    [{l['line_label']}] {t[:120]}")

    print("\n" + "=" * 70)
    print("UNDATED — no king found (first 10)")
    print("=" * 70)
    no_king = {k: v for k, v in undated.items() if not v["colophon"].get("king")}
    for tid, entry in list(sorted(no_king.items()))[:10]:
        c = entry["colophon"]
        print(f"\n  {tid}  notes={c.get('notes')}")
        tablet_lines = lines_by_tablet.get(tid, [])
        last_lines   = tablet_lines[-4:]
        for l in last_lines:
            t = l.get("translation_en") or l.get("transliteration") or ""
            print(f"    [{l['line_label']}] {t[:120]}")


if __name__ == "__main__":
    main()
