# AstroScribe

An AI-assisted pipeline for extracting, dating, and validating astronomical observations from the Babylonian Astronomical Diaries (ADART1, ~600–100 BCE).

## What it does

The Babylonian Astronomical Diaries are the longest continuous observational dataset in human history — 89 cuneiform tablets from ancient Babylon recording nightly sky observations over 400 years. The corpus is digitized and accessible, but no open, queryable, observation-level dataset exists.

AstroScribe builds one:

- **2,821 structured observations** extracted from 89 tablets using Claude (phenomenon type, celestial bodies, distances, time of night, day number, confidence)
- **842 observations dated** to absolute Julian calendar dates via Parker–Dubberstein calendar conversion and LLM-assisted colophon parsing
- **Astronomical validation** against JPL Horizons modern ephemeris — 2/2 eclipses confirmed, 10/10 planetary stationary points confirmed
- **Conversational agent** for natural-language queries in plain English, resolving body names across Akkadian, Bayer, and IAU conventions

## Setup

```bash
git clone https://github.com/YOUR_USERNAME/AstroScribe.git
cd AstroScribe

uv venv --python 3.12
source .venv/bin/activate

uv add requests anthropic python-dotenv beautifulsoup4 lxml astroquery astropy
```

Create a `.env` file with your Anthropic API key:

```
ANTHROPIC_API_KEY=sk-ant-...
```

## Build the dataset

```bash
uv run run_pipeline.py
```

This runs all pipeline steps in order, skipping any that are already complete. LLM steps will prompt for confirmation before making API calls.

Estimated cost: ~$3.50 in API credits. Estimated time: ~45 minutes (dominated by Horizons queries in step 14).

To resume after an interruption:

```bash
uv run run_pipeline.py          # automatically skips completed steps
uv run run_pipeline.py --from 09  # resume from a specific step
uv run run_pipeline.py --force    # re-run everything from scratch
```

## Query the dataset

```bash
uv run agent.py
```

Example queries:

- *"Are there any references to Spica in the dataset?"*
- *"Show me all confirmed stationary points"*
- *"How many times was Venus recorded in Sagittarius?"*
- *"What eclipses have been validated by modern astronomy?"*
- *"Show me observations from the reign of Artaxerxes"*

## Data sources

| Source | Role |
|--------|------|
| [Oracc/ADsD ADART1](http://oracc.museum.upenn.edu/adsd/) (CC0) | Cuneiform corpus — transliteration, lemmatization, TEI translations |
| [Parker–Dubberstein tables](https://github.com/seanredmond/parker_and_dubberstein) | Babylonian-to-Julian calendar conversion, 625 BCE–75 CE |
| [JPL Horizons](https://ssd.jpl.nasa.gov/horizons/) | Modern planetary and lunar ephemeris |
| [Simbad](http://simbad.u-strasbg.fr/simbad/) | Fixed star coordinates (J2000 ICRS) |

## Pipeline steps

```
01  Download ADART1 corpus from Oracc
04  Parse 89 tablets into per-line structured records
07  Fetch TEI XML translations and merge
09  LLM extraction: observations from each line          [API cost]
10  Build celestial body name index
12  Download Parker–Dubberstein calendar tables
13  LLM date inference from colophons                    [API cost]
14  Astronomical validation (JPL Horizons + Simbad)
```

Individual scripts in `scripts/` are self-contained and can be run standalone.
Exploratory/diagnostic scripts used during development are in `scripts/exploratory/`.

## Key results

- **Corpus coverage:** 89 tablets, 2,815 line records, 38.6% damage fraction
- **Observation types:** lunar_position (969), weather (644), planet_star_position (244), timing_measurement (229), first/last appearance (196), stationary_point (39), eclipses (21)
- **Dating:** 25 of 89 tablets dated (28%); 64 tablets have damaged or missing colophons
- **Validation:** 53 agreements, 315 discrepancies (mostly attributable to approximate dating methodology — see report)

## Report

See `AstroScribe_Report.docx` for the full methodology, results, and limitations.

## Limitations

- ADART1 only (~25% of the full Astronomical Diaries corpus)
- 64 tablets undatable due to damaged colophons
- Dating applied at month-start level; observations from later months in multi-month tablets are incorrectly dated
- Descriptive star names in the oldest tablets (e.g. "elbow of Sagittarius") cannot be resolved by Simbad

## License

Code: MIT. Dataset outputs: CC0. Source data: Oracc/ADsD CC0.
