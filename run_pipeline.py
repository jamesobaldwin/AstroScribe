"""
run_pipeline.py

AstroScribe pipeline orchestrator.

Builds the full dataset from scratch, running each step in order and
skipping steps whose outputs already exist (restartable by default).

Usage:
    uv run run_pipeline.py              # run all steps, skip completed
    uv run run_pipeline.py --force      # re-run all steps
    uv run run_pipeline.py --from 09    # resume from a specific step
    uv run run_pipeline.py --dry-run    # show what would run without doing it

Steps:
    01  Download ADART1 corpus zip from Oracc
    04  Parse all 89 tablets into per-line structured records
    07  Fetch TEI XML translations and merge into line records
    09  LLM extraction: structured observations from each line  [~$3, ~10 min]
    10  Build celestial body name index with alias coverage
    12  Download Parker-Dubberstein calendar tables
    13  LLM date inference: extract regnal dates from colophons  [~$0.50, ~2 min]
    14  Astronomical validation against JPL Horizons + Simbad   [~30 min]
"""
import argparse
import subprocess
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
SCRIPTS      = PROJECT_ROOT / "scripts"
DATA         = PROJECT_ROOT / "data"

# ---------------------------------------------------------------------------
# Pipeline step definitions
# (script, output_file_that_signals_completion, description, is_llm_step)
# ---------------------------------------------------------------------------
STEPS = [
    (
        "01_download_corpus.py",
        DATA / "raw" / "adsd-adart1.zip",
        "Download ADART1 corpus from Oracc (~5 MB)",
        False,
    ),
    (
        "04_parse_corpus.py",
        DATA / "interim" / "adart1_all_lines.json",
        "Parse 89 tablets into 2,815 per-line records",
        False,
    ),
    (
        "07_fetch_and_merge_translations.py",
        DATA / "interim" / "adart1_all_lines_with_translation.json",
        "Fetch TEI XML translations from Oracc and merge (~89 requests, ~3 min)",
        False,
    ),
    (
        "09_extract_observations.py",
        DATA / "processed" / "adart1_observations.json",
        "LLM extraction: 979 lines → structured observations  [~$3, ~10 min]",
        True,
    ),
    (
        "10_build_name_index.py",
        DATA / "processed" / "name_index.json",
        "Build celestial body name index (64 bodies, full alias coverage)",
        False,
    ),
    (
        "12_build_calendar.py",
        DATA / "processed" / "babylonian_calendar.json",
        "Download Parker–Dubberstein calendar tables",
        False,
    ),
    (
        "13_infer_dates.py",
        DATA / "processed" / "adart1_observations_dated.json",
        "LLM date inference: extract regnal dates from colophons  [~$0.50, ~2 min]",
        True,
    ),
    (
        "14_validate_observations.py",
        DATA / "processed" / "validation_results.json",
        "Astronomical validation against JPL Horizons + Simbad  [~30 min]",
        False,
    ),
]

STEP_IDS = [s[0].split("_")[0] for s in STEPS]  # ["01", "04", "07", ...]


def step_id(script_name: str) -> str:
    return script_name.split("_")[0]


def print_plan(steps_to_run: list, skip_count: int):
    print(f"\n{'='*60}")
    print("  AstroScribe Pipeline")
    print(f"{'='*60}")
    if skip_count:
        print(f"  {skip_count} step(s) already complete — skipping.\n")
    print(f"  Steps to run: {len(steps_to_run)}")
    for script, output, desc, is_llm in steps_to_run:
        llm_tag = "  [LLM]" if is_llm else ""
        print(f"    {step_id(script)}  {desc}{llm_tag}")
    print()

    llm_steps = [(s, d) for s, o, d, llm in steps_to_run if llm]
    if llm_steps:
        print("  NOTE: LLM steps require ANTHROPIC_API_KEY in your .env file.")
        print("  Estimated total LLM cost: ~$3.50  |  Time: ~12 min")
        print()


def run_step(script: str, dry_run: bool) -> bool:
    path = SCRIPTS / script
    print(f"\n{'─'*60}")
    print(f"  Running: {script}")
    print(f"{'─'*60}")
    if dry_run:
        print("  [dry-run] skipping execution")
        return True
    result = subprocess.run(
        [sys.executable, str(path)],
        cwd=PROJECT_ROOT,
    )
    return result.returncode == 0


def main():
    parser = argparse.ArgumentParser(
        description="AstroScribe pipeline orchestrator",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--force", action="store_true",
        help="Re-run all steps even if outputs exist"
    )
    parser.add_argument(
        "--from", dest="from_step", metavar="STEP",
        help="Resume from a specific step number (e.g. --from 09)"
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Show what would run without executing anything"
    )
    args = parser.parse_args()

    # Determine which steps to run.
    skip_count = 0
    steps_to_run = []
    reached_from = args.from_step is None

    for script, output, desc, is_llm in STEPS:
        sid = step_id(script)

        if args.from_step and sid == args.from_step:
            reached_from = True

        if not reached_from:
            skip_count += 1
            continue

        if not args.force and output.exists():
            skip_count += 1
            continue

        steps_to_run.append((script, output, desc, is_llm))

    if not steps_to_run:
        print("\nAll steps already complete. Use --force to re-run.")
        print("To query the dataset, run:  uv run agent.py")
        return

    print_plan(steps_to_run, skip_count)

    if args.dry_run:
        print("  [dry-run] no steps executed.")
        return

    # Confirm before running LLM steps.
    llm_count = sum(1 for _, _, _, llm in steps_to_run if llm)
    if llm_count:
        resp = input(
            f"  {llm_count} LLM step(s) will make API calls. Continue? [y/N] "
        ).strip().lower()
        if resp != "y":
            print("  Aborted.")
            return

    print()
    start_total = time.time()
    failed = False

    for script, output, desc, is_llm in steps_to_run:
        start = time.time()
        ok = run_step(script, args.dry_run)
        elapsed = time.time() - start

        if ok:
            print(f"\n  ✓ {step_id(script)} complete ({elapsed:.0f}s)")
        else:
            print(f"\n  ✗ {step_id(script)} FAILED — stopping pipeline.")
            print(f"    Fix the error and re-run; completed steps will be skipped.")
            failed = True
            break

    total = time.time() - start_total
    print(f"\n{'='*60}")
    if failed:
        print("  Pipeline stopped due to error.")
    else:
        print(f"  Pipeline complete in {total:.0f}s.")
        print(f"  To query the dataset, run:  uv run agent.py")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()
