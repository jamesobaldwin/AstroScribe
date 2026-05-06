"""
02_explore_structure.py

Walk the CDL tree of one tablet and print:
  - what node types exist and how often
  - the surface/column structure
  - the full line-by-line content (transliteration + lemmatization summary)
  - all "break" / damage states encountered
  - all the word-level metadata fields actually present

This is purely diagnostic. It writes nothing. Its purpose is to surface every
structural feature of the data so we can design the observation schema without
guessing.

Usage:  uv run scripts/02_explore_structure.py
"""
import json
from collections import Counter, defaultdict
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TABLET_PATH = PROJECT_ROOT / "data" / "raw" / "X103322.json"


def walk_cdl(node, callback, path=()):
    """
    Recursively walk a CDL tree, calling `callback(node, path)` on every dict.
    `path` is the chain of (node_type, subtype) tuples leading here.
    """
    if isinstance(node, dict):
        node_type = node.get("node")
        subtype = node.get("subtype") or node.get("type")
        new_path = path + ((node_type, subtype),)
        callback(node, new_path)
        # Recurse into nested 'cdl' children, if any.
        children = node.get("cdl")
        if isinstance(children, list):
            for child in children:
                walk_cdl(child, callback, new_path)
    elif isinstance(node, list):
        for item in node:
            walk_cdl(item, callback, path)


def main():
    if not TABLET_PATH.exists():
        print(f"ERROR: {TABLET_PATH} not found. Did you run 01_download_corpus.py "
              f"and extract X103322 yet?")
        return

    tablet = json.loads(TABLET_PATH.read_text(encoding="utf-8"))

    # === Top-level metadata ===
    print("=" * 70)
    print(f"Tablet: {tablet['textid']}  ({tablet['project']})")
    print(f"License: {tablet['license']}")
    print(f"Source:  {tablet['source']}")
    print(f"Stamp:   {tablet['UTC-timestamp']}")
    print("=" * 70)

    # === Node-type frequency ===
    node_type_counts = Counter()
    subtype_counts = Counter()
    word_field_keys = Counter()  # which keys appear on word ('l') nodes
    f_field_keys = Counter()      # which keys appear inside the 'f' (form) sub-object
    break_states = Counter()
    pos_tags = Counter()
    surfaces_seen = []
    line_labels = []
    word_examples = []  # save a few full word nodes for inspection

    def visit(node, path):
        ntype = node.get("node")
        stype = node.get("subtype") or node.get("type")
        node_type_counts[ntype] += 1
        if stype:
            subtype_counts[(ntype, stype)] += 1

        if ntype == "d" and node.get("type") == "surface":
            surfaces_seen.append((node.get("subtype"), node.get("label"), node.get("ref")))

        if ntype == "d" and node.get("type") == "line-start":
            line_labels.append(node.get("label"))

        if ntype == "l":  # word/lexeme node
            for k in node.keys():
                word_field_keys[k] += 1
            f = node.get("f", {}) or {}
            for k in f.keys():
                f_field_keys[k] += 1
            if f.get("pos"):
                pos_tags[f["pos"]] += 1
            # Hunt damage state inside the gdl array.
            for gdl_item in (f.get("gdl") or []):
                # gdl items can be flat or nested under 'group'
                items_to_check = [gdl_item]
                if "group" in gdl_item and isinstance(gdl_item["group"], list):
                    items_to_check.extend(gdl_item["group"])
                for it in items_to_check:
                    if isinstance(it, dict) and "break" in it:
                        break_states[it["break"]] += 1
            if len(word_examples) < 5:
                word_examples.append(node)

    walk_cdl(tablet["cdl"], visit)

    # === Print findings ===
    print("\n--- Node types (cdl 'node' field) ---")
    for k, v in node_type_counts.most_common():
        print(f"  {k!r:8s}  {v}")

    print("\n--- Node subtypes ((node, subtype/type) pairs) ---")
    for (n, s), v in subtype_counts.most_common():
        print(f"  {n!r:6s} / {s!r:20s}  {v}")

    print(f"\n--- Surfaces ({len(surfaces_seen)} found) ---")
    for s in surfaces_seen:
        print(f"  subtype={s[0]!r:12s}  label={s[1]!r:6s}  ref={s[2]!r}")

    print(f"\n--- Line labels (first 20 of {len(line_labels)}) ---")
    for lbl in line_labels[:20]:
        print(f"  {lbl}")
    if len(line_labels) > 20:
        print(f"  ... +{len(line_labels) - 20} more")

    print(f"\n--- Damage / break states encountered ---")
    for k, v in break_states.most_common():
        print(f"  {k!r:15s}  {v}")

    print(f"\n--- Part-of-speech tags on words ---")
    for k, v in pos_tags.most_common(20):
        print(f"  {k!r:8s}  {v}")
    if len(pos_tags) > 20:
        print(f"  ... +{len(pos_tags) - 20} more")

    print(f"\n--- Keys present on word ('l') nodes (frequency) ---")
    for k, v in word_field_keys.most_common():
        print(f"  {k!r:18s}  {v}")

    print(f"\n--- Keys present inside the 'f' (form) sub-object ---")
    for k, v in f_field_keys.most_common():
        print(f"  {k!r:18s}  {v}")

    print(f"\n--- 3 example word nodes (full structure) ---")
    for i, w in enumerate(word_examples[:3]):
        print(f"\n  Word #{i+1}:")
        print("  " + json.dumps(w, indent=2, ensure_ascii=False).replace("\n", "\n  "))


if __name__ == "__main__":
    main()
