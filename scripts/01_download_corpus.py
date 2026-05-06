"""
01_download_corpus.py

Download the ADART1 corpus zip from Oracc.

Usage:  uv run scripts/01_download_corpus.py

Idempotent: skips download if the zip already exists.

URL pattern note: Oracc serves bulk project zips from a top-level /json/
directory, NOT nested under the project path. The naming is
<project>-<subproject>.zip. So adsd/adart1 lives at /json/adsd-adart1.zip.
"""
import sys
from pathlib import Path

import requests
import urllib3

# Oracc's HTTPS cert doesn't validate cleanly. Public data, no MITM concern.
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

URL = "http://oracc.museum.upenn.edu/json/adsd-adart1.zip"

# Resolve paths relative to the project root (parent of the scripts dir).
PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)
ZIP_PATH = RAW_DIR / "adsd-adart1.zip"


def main():
    if ZIP_PATH.exists() and ZIP_PATH.stat().st_size > 1000:
        print(f"Already have {ZIP_PATH} ({ZIP_PATH.stat().st_size:,} bytes). Skipping.")
        return

    print(f"Downloading {URL}")
    r = requests.get(URL, timeout=300, verify=False)
    r.raise_for_status()

    # Sanity check: real zips start with PK\x03\x04.
    if r.content[:4] != b"PK\x03\x04":
        print(f"ERROR: response is not a zip file.")
        print(f"  status: {r.status_code}")
        print(f"  content-type: {r.headers.get('Content-Type')}")
        print(f"  first 200 bytes: {r.content[:200]!r}")
        sys.exit(1)

    ZIP_PATH.write_bytes(r.content)
    print(f"Saved {len(r.content):,} bytes to {ZIP_PATH}")


if __name__ == "__main__":
    main()
