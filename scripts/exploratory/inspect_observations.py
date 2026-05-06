"""
inspect_observations.py

Print the extracted observations in a readable format for quality checking.

Usage:  uv run scripts/inspect_observations.py
"""
import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OBS_PATH     = PROJECT_ROOT / "data" / "processed" / "adart1_observations.json"
LINES_PATH   = PROJECT_ROOT / "data" / "interim" / "adart1_all_lines_with_translation.json"

def main():
    observations = json.loads(OBS_PATH.read_text(encoding="utf-8"))
    lines = {r["line_ref"]: r for r in json.loads(LINES_PATH.read_text(encoding="utf-8"))}

    print(f"Total observations: {len(observations)}\n")

    current_tablet = None
    for obs in observations:
        tablet = obs["tablet_id"]
        if tablet != current_tablet:
            print(f"\n{'='*70}")
            print(f"Tablet: {tablet}")
            print(f"{'='*70}")
            current_tablet = tablet

        line = lines.get(obs["line_ref"], {})
        print(f"\n  Line {obs['line_label']}  [{obs['phenomenon_type']}]  confidence={obs.get('confidence', '?')}")
        print(f"  Translation: {(line.get('translation_en') or '')[:100]}")
        print(f"  → subject:    {obs.get('subject')}")
        print(f"  → reference:  {obs.get('reference_object')}")
        print(f"  → relation:   {obs.get('relationship')}")
        if obs.get('distance_value') is not None:
            print(f"  → distance:   {obs.get('distance_value')} {obs.get('distance_unit')}")
        if obs.get('direction'):
            print(f"  → direction:  {obs.get('direction')}")
        if obs.get('watch'):
            print(f"  → watch:      {obs.get('watch')}")
        if obs.get('day_number') is not None:
            print(f"  → day:        {obs.get('day_number')}")
        if obs.get('notes'):
            print(f"  → notes:      {obs.get('notes')}")

if __name__ == "__main__":
    main()
