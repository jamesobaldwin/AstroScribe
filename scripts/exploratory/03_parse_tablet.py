"""
03_parse_tablet.py

Parse a single tablet's CDL JSON into per-line structured records.

One record per line. Each record contains:
  - tablet and line identity
  - surface (obverse / reverse / edge)
  - raw transliteration (joined frag fields)
  - lemmatization string (joined inst fields)
  - extracted celestial objects (CN-tagged words)
  - extracted month names (MN-tagged words)
  - extracted numbers (n-tagged words)
  - extracted royal names (RN-tagged words)
  - damage counts and fraction
  - whether all words are fully lemmatized

Output: data/interim/X103322_lines.json

Usage:  uv run scripts/03_parse_tablet.py
"""
import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TABLET_PATH  = PROJECT_ROOT / "data" / "raw"     / "X103322.json"
OUT_PATH     = PROJECT_ROOT / "data" / "interim" / "X103322_lines.json"

# POS tags we want to pull out explicitly.
CELESTIAL_POS  = {"CN"}                        # Celestial Names
MONTH_POS      = {"MN"}                        # Month Names
NUMBER_POS     = {"n"}                          # Numbers
ROYAL_POS      = {"RN"}                        # Royal Names


# ---------------------------------------------------------------------------
# CDL tree walking
# ---------------------------------------------------------------------------

def iter_nodes(node):
    """Yield every node in the CDL tree, depth-first."""
    if isinstance(node, dict):
        yield node
        for child in node.get("cdl") or []:
            yield from iter_nodes(child)
    elif isinstance(node, list):
        for item in node:
            yield from iter_nodes(item)


def get_break_counts(word_node):
    """Return (missing, damaged) counts from the gdl array of a word node."""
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
    """Extract all relevant fields from a single word ('l') node."""
    f     = node.get("f") or {}
    pos   = f.get("pos", "")
    missing, damaged = get_break_counts(node)
    return {
        "ref":     node.get("ref"),
        "frag":    node.get("frag"),          # transliterated surface form
        "inst":    node.get("inst"),          # lemma string e.g. "mūšu[night]N"
        "form":    f.get("form"),
        "cf":      f.get("cf"),               # citation form (only if lemmatized)
        "gw":      f.get("gw"),               # guide word
        "sense":   f.get("sense"),
        "norm":    f.get("norm"),
        "pos":     pos,
        "epos":    f.get("epos"),
        "missing": missing,
        "damaged": damaged,
    }


# ---------------------------------------------------------------------------
# Main parse
# ---------------------------------------------------------------------------

def parse_tablet(tablet: dict) -> list[dict]:
    """
    Walk the CDL tree and return a list of per-line records.
    """
    records = []

    # We need to track current surface as we walk.
    current_surface = None

    # Collect all nodes once so we can do a single pass.
    all_nodes = list(iter_nodes(tablet.get("cdl", [])))

    # Build an index from line-start ref → label so we can label every word.
    line_start_by_ref = {}   # ref → label  e.g. "X103322.2" → "o 1'"
    for node in all_nodes:
        if node.get("node") == "d" and node.get("type") == "line-start":
            ref = node.get("ref", "")
            # The ref for a line-start is like "X103322.2"; word refs are "X103322.2.1" etc.
            line_start_by_ref[ref] = node.get("label", "")

    def ref_to_line_ref(word_ref):
        """Given "X103322.2.1" return "X103322.2"."""
        parts = word_ref.rsplit(".", 1)
        return parts[0] if len(parts) == 2 else word_ref

    # Group word nodes by their line ref.
    # Also track surface changes as we encounter surface discontinuity nodes.
    line_words: dict[str, list] = {}      # line_ref → [word_record, ...]
    line_surface: dict[str, str] = {}     # line_ref → surface label

    surface_now = "unknown"
    for node in all_nodes:
        if node.get("node") == "d" and node.get("type") == "surface":
            surface_now = node.get("subtype") or node.get("label") or "unknown"
        if node.get("node") == "l":
            w = word_record(node)
            line_ref = ref_to_line_ref(w["ref"] or "")
            if line_ref not in line_words:
                line_words[line_ref] = []
                line_surface[line_ref] = surface_now
            line_words[line_ref].append(w)

    # Build one record per line, in tablet order.
    # We preserve order by using the order of line-start nodes.
    seen = set()
    ordered_line_refs = []
    for node in all_nodes:
        if node.get("node") == "d" and node.get("type") == "line-start":
            lr = node.get("ref", "")
            if lr and lr not in seen:
                seen.add(lr)
                ordered_line_refs.append(lr)

    tablet_id    = tablet.get("textid", "")
    project      = tablet.get("project", "")

    for lr in ordered_line_refs:
        words = line_words.get(lr, [])
        if not words:
            continue

        transliteration  = " ".join(w["frag"] for w in words if w["frag"])
        lemmatization    = " ".join(w["inst"] for w in words if w["inst"])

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
            "tablet_id":              tablet_id,
            "project":                project,
            "line_ref":               lr,
            "line_label":             line_start_by_ref.get(lr, ""),
            "surface":                line_surface.get(lr, "unknown"),
            "transliteration":        transliteration,
            "lemmatization":          lemmatization,
            "contains_celestial_name": len(celestial_objects) > 0,
            "celestial_objects":      celestial_objects,
            "month_names":            month_names,
            "numbers":                numbers,
            "royal_names":            royal_names,
            "total_words":            total_words,
            "lemmatized_count":       lemmatized_count,
            "fully_lemmatized":       fully_lemmatized,
            "damage_missing_count":   total_missing,
            "damage_damaged_count":   total_damaged,
            "damage_fraction":        round(
                (total_missing + total_damaged) / max(total_words, 1), 3
            ),
            "words":                  words,   # full word-level detail
        })

    return records


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    if not TABLET_PATH.exists():
        raise SystemExit(f"ERROR: {TABLET_PATH} not found.")

    tablet = json.loads(TABLET_PATH.read_text(encoding="utf-8"))
    records = parse_tablet(tablet)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(
        json.dumps(records, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )
    print(f"Parsed {len(records)} line records → {OUT_PATH}")

    # Print a quick summary to the terminal.
    print(f"\n{'LINE':<12} {'SURF':<10} {'CN':>4} {'DMISS':>6} {'DDMG':>6}  TRANSLITERATION[:60]")
    print("-" * 100)
    for r in records:
        cn_count = len(r["celestial_objects"])
        print(
            f"{r['line_label']:<12} "
            f"{r['surface']:<10} "
            f"{cn_count:>4} "
            f"{r['damage_missing_count']:>6} "
            f"{r['damage_damaged_count']:>6}  "
            f"{r['transliteration'][:60]}"
        )

    total_cn_lines = sum(1 for r in records if r["contains_celestial_name"])
    print(f"\nTotal lines:              {len(records)}")
    print(f"Lines with celestial CN:  {total_cn_lines}")
    print(f"Total celestial objects:  {sum(len(r['celestial_objects']) for r in records)}")


if __name__ == "__main__":
    main()
