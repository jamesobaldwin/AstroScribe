"""
04_parse_corpus.py

Parse every tablet in the ADART1 corpus zip through the same CDL parser
used in 03_parse_tablet.py and write a single combined file.

Output:
  data/interim/adart1_all_lines.json    — list of all per-line records
  data/interim/adart1_corpus_stats.json — summary statistics

Usage:  uv run scripts/04_parse_corpus.py
"""
import json
import zipfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ZIP_PATH     = PROJECT_ROOT / "data" / "raw"     / "adsd-adart1.zip"
OUT_LINES    = PROJECT_ROOT / "data" / "interim" / "adart1_all_lines.json"
OUT_STATS    = PROJECT_ROOT / "data" / "interim" / "adart1_corpus_stats.json"

# ---------------------------------------------------------------------------
# CDL parser (same logic as 03_parse_tablet.py — kept inline so scripts are
# self-contained during this exploratory phase)
# ---------------------------------------------------------------------------

CELESTIAL_POS = {"CN"}
MONTH_POS     = {"MN"}
NUMBER_POS    = {"n"}
ROYAL_POS     = {"RN"}


def iter_nodes(node):
    if isinstance(node, dict):
        yield node
        for child in node.get("cdl") or []:
            yield from iter_nodes(child)
    elif isinstance(node, list):
        for item in node:
            yield from iter_nodes(item)


def get_break_counts(word_node):
    missing = damaged = 0
    f = word_node.get("f") or {}
    for gdl_item in (f.get("gdl") or []):
        items = [gdl_item]
        if "group" in gdl_item and isinstance(gdl_item["group"], list):
            items.extend(gdl_item["group"])
        for it in items:
            if isinstance(it, dict):
                b = it.get("break")
                if b == "missing":
                    missing += 1
                elif b == "damaged":
                    damaged += 1
    return missing, damaged


def word_record(node):
    f = node.get("f") or {}
    missing, damaged = get_break_counts(node)
    return {
        "ref":     node.get("ref"),
        "frag":    node.get("frag"),
        "inst":    node.get("inst"),
        "form":    f.get("form"),
        "cf":      f.get("cf"),
        "gw":      f.get("gw"),
        "sense":   f.get("sense"),
        "norm":    f.get("norm"),
        "pos":     f.get("pos", ""),
        "epos":    f.get("epos"),
        "missing": missing,
        "damaged": damaged,
    }


def parse_tablet(tablet: dict) -> list[dict]:
    all_nodes = list(iter_nodes(tablet.get("cdl", [])))

    line_start_by_ref = {}
    for node in all_nodes:
        if node.get("node") == "d" and node.get("type") == "line-start":
            line_start_by_ref[node.get("ref", "")] = node.get("label", "")

    def ref_to_line_ref(word_ref):
        parts = word_ref.rsplit(".", 1)
        return parts[0] if len(parts) == 2 else word_ref

    line_words:   dict[str, list] = {}
    line_surface: dict[str, str]  = {}
    surface_now = "unknown"

    for node in all_nodes:
        if node.get("node") == "d" and node.get("type") == "surface":
            surface_now = node.get("subtype") or node.get("label") or "unknown"
        if node.get("node") == "l":
            w = word_record(node)
            lr = ref_to_line_ref(w["ref"] or "")
            if lr not in line_words:
                line_words[lr]   = []
                line_surface[lr] = surface_now
            line_words[lr].append(w)

    seen = set()
    ordered_line_refs = []
    for node in all_nodes:
        if node.get("node") == "d" and node.get("type") == "line-start":
            lr = node.get("ref", "")
            if lr and lr not in seen:
                seen.add(lr)
                ordered_line_refs.append(lr)

    tablet_id = tablet.get("textid", "")
    project   = tablet.get("project", "")
    records   = []

    for lr in ordered_line_refs:
        words = line_words.get(lr, [])
        if not words:
            continue

        transliteration = " ".join(w["frag"] for w in words if w["frag"])
        lemmatization   = " ".join(w["inst"] for w in words if w["inst"])

        celestial_objects = [
            {k: w[k] for k in ("ref", "frag", "cf", "gw", "inst", "pos")}
            for w in words if w.get("pos") in CELESTIAL_POS
        ]
        month_names = [
            {k: w[k] for k in ("ref", "frag", "cf", "gw", "inst")}
            for w in words if w.get("pos") in MONTH_POS
        ]
        numbers = [
            {"ref": w["ref"], "frag": w["frag"], "form": w["form"]}
            for w in words if w.get("pos") in NUMBER_POS
        ]
        royal_names = [
            {k: w[k] for k in ("ref", "frag", "cf", "gw", "inst")}
            for w in words if w.get("pos") in ROYAL_POS
        ]

        total_words      = len(words)
        total_missing    = sum(w["missing"] for w in words)
        total_damaged    = sum(w["damaged"] for w in words)
        fully_lemmatized = all(w["cf"] is not None for w in words)
        lemmatized_count = sum(1 for w in words if w["cf"] is not None)

        records.append({
            "tablet_id":               tablet_id,
            "project":                 project,
            "line_ref":                lr,
            "line_label":              line_start_by_ref.get(lr, ""),
            "surface":                 line_surface.get(lr, "unknown"),
            "transliteration":         transliteration,
            "lemmatization":           lemmatization,
            "contains_celestial_name": len(celestial_objects) > 0,
            "celestial_objects":       celestial_objects,
            "month_names":             month_names,
            "numbers":                 numbers,
            "royal_names":             royal_names,
            "total_words":             total_words,
            "lemmatized_count":        lemmatized_count,
            "fully_lemmatized":        fully_lemmatized,
            "damage_missing_count":    total_missing,
            "damage_damaged_count":    total_damaged,
            "damage_fraction":         round(
                (total_missing + total_damaged) / max(total_words, 1), 3
            ),
            "words":                   words,
        })

    return records


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    if not ZIP_PATH.exists():
        raise SystemExit(f"ERROR: {ZIP_PATH} not found. Run 01_download_corpus.py first.")

    all_records  = []
    tablet_count = 0
    skipped      = 0

    with zipfile.ZipFile(ZIP_PATH) as zf:
        corpus_files = [
            n for n in zf.namelist()
            if n.startswith("adsd/adart1/corpusjson/")
            and n.endswith(".json")
            and not n.endswith("/")
        ]
        print(f"Found {len(corpus_files)} tablet files in zip.")

        for path_in_zip in sorted(corpus_files):
            try:
                raw = zf.read(path_in_zip)
                tablet = json.loads(raw)
                records = parse_tablet(tablet)
                if records:
                    all_records.extend(records)
                    tablet_count += 1
                else:
                    skipped += 1
            except Exception as e:
                tablet_id = path_in_zip.split("/")[-1].replace(".json", "")
                print(f"  WARN: failed to parse {tablet_id}: {e}")
                skipped += 1

    OUT_LINES.parent.mkdir(parents=True, exist_ok=True)
    OUT_LINES.write_text(
        json.dumps(all_records, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )

    # Corpus-level statistics.
    total_cn_lines  = sum(1 for r in all_records if r["contains_celestial_name"])
    total_cn_objects = sum(len(r["celestial_objects"]) for r in all_records)
    total_missing   = sum(r["damage_missing_count"] for r in all_records)
    total_damaged   = sum(r["damage_damaged_count"] for r in all_records)
    total_words     = sum(r["total_words"] for r in all_records)

    # Count unique celestial objects across the corpus.
    from collections import Counter
    cn_counter = Counter()
    for r in all_records:
        for obj in r["celestial_objects"]:
            key = f"{obj.get('cf') or obj.get('frag')}[{obj.get('gw')}]"
            cn_counter[key] += 1

    stats = {
        "tablets_parsed":         tablet_count,
        "tablets_skipped":        skipped,
        "total_lines":            len(all_records),
        "lines_with_cn":          total_cn_lines,
        "total_cn_objects":       total_cn_objects,
        "total_words":            total_words,
        "total_missing_signs":    total_missing,
        "total_damaged_signs":    total_damaged,
        "corpus_damage_fraction": round((total_missing + total_damaged) / max(total_words, 1), 3),
        "top_50_celestial_objects": cn_counter.most_common(50),
    }

    OUT_STATS.write_text(
        json.dumps(stats, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )

    print(f"\nParsed {tablet_count} tablets, {len(all_records)} lines → {OUT_LINES}")
    print(f"Skipped {skipped} tablets (empty or parse error)")
    print(f"\nCorpus summary:")
    print(f"  Lines with celestial objects: {total_cn_lines} / {len(all_records)}")
    print(f"  Total celestial object mentions: {total_cn_objects}")
    print(f"  Corpus damage fraction: {stats['corpus_damage_fraction']:.1%}")
    print(f"\nTop 20 celestial objects:")
    for name, count in cn_counter.most_common(20):
        print(f"  {name:<40} {count:>5}")
    print(f"\nStats written to {OUT_STATS}")


if __name__ == "__main__":
    main()
