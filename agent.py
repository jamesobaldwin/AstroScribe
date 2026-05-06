"""
agent.py

AstroScribe conversational agent.

Query the Babylonian Astronomical Diaries dataset in plain English.
Resolves celestial body names in any language (modern, Bayer, or Akkadian),
searches 2,821 structured observations, and cross-references with modern
astronomical validation results.

Usage:
    uv run agent.py

Requires: data/processed/ directory populated by run_pipeline.py
          ANTHROPIC_API_KEY in .env
"""
import importlib.util
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent

# Check that the pipeline has been run before launching.
REQUIRED = [
    PROJECT_ROOT / "data" / "processed" / "adart1_observations_dated.json",
    PROJECT_ROOT / "data" / "processed" / "name_index.json",
    PROJECT_ROOT / "data" / "processed" / "validation_results.json",
]

missing = [str(p.relative_to(PROJECT_ROOT)) for p in REQUIRED if not p.exists()]
if missing:
    print("\nMissing dataset files. Run the pipeline first:\n")
    print("    uv run run_pipeline.py\n")
    print("Missing files:")
    for m in missing:
        print(f"  {m}")
    sys.exit(1)

# Load scripts/11_agent.py via importlib (can't import directly — name starts with digit).
agent_path = PROJECT_ROOT / "scripts" / "11_agent.py"
spec = importlib.util.spec_from_file_location("agent_module", agent_path)
agent_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(agent_module)

# exec_module runs the module top-level code (loads data, starts REPL).
