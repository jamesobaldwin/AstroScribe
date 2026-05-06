"""
14_validate_observations.py

General astronomical validation pipeline.

Takes any dataset of observations with Julian dates and validates each
one against modern astronomy using JPL Horizons and the Simbad catalogue.

Validators implemented:
  eclipse_lunar           — Sun-Moon separation near 180° (full moon)
  eclipse_solar           — Sun-Moon separation near 0° (new moon)
  eclipse_stellar         — body-star angular separation
  lunar_position          — Moon-star angular separation
  planet_star_position    — planet-star angular separation
  planet_planet_position  — planet-planet angular separation
  stationary_point        — body RA velocity reversal
  first_appearance        — Sun-body elongation crosses visibility threshold
  last_appearance         — Sun-body elongation drops below visibility threshold

No astronomical check (logged but not validated):
  weather, river_level, economic, timing_measurement, other_astronomical

Not yet implemented:
  anything else

Fully general — works on any dataset using the same observation schema.

Usage:
    uv run scripts/14_validate_observations.py
"""
import json
import time
import warnings
from pathlib import Path
from collections import Counter, defaultdict

warnings.filterwarnings("ignore", category=UserWarning)
warnings.filterwarnings("ignore", message=".*dubious year.*")
warnings.filterwarnings("ignore", message=".*outside.*range.*")
warnings.filterwarnings("ignore", message=".*ERFA.*")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OBS_DATED    = PROJECT_ROOT / "data" / "processed" / "adart1_observations_dated.json"
OUT_PATH     = PROJECT_ROOT / "data" / "processed" / "validation_results.json"

# Observer: Babylon
BABYLON_LON  =  44.4275
BABYLON_LAT  =  32.5355
BABYLON_ELEV =   0.0

# Thresholds
FULL_MOON_THRESHOLD_DEG    = 8.0   # Sun-Moon sep > 180-8 = eclipse possible
NEW_MOON_THRESHOLD_DEG     = 8.0   # Sun-Moon sep < 8 = solar eclipse possible
POSITION_THRESHOLD_DEG     = 2.0   # Body-star/body-body separation
STATIONARY_THRESHOLD_DEG   = 0.5   # Max daily RA motion to count as stationary
REQUEST_DELAY_SECS         = 0.4   # Polite pause between Horizons requests

# Phenomena that have no spatial astronomical check.
NO_ASTRONOMICAL_CHECK = {
    "weather", "river_level", "economic",
    "timing_measurement", "other_astronomical",
}

# Minimum Sun-body elongation for naked-eye visibility (degrees).
VISIBILITY_ELONGATION = {
    "Mercury": 10.0,
    "Venus":    5.0,
    "Mars":    15.0,
    "Jupiter": 15.0,
    "Saturn":  15.0,
    "Moon":    10.0,
}
DEFAULT_VISIBILITY_ELONGATION = 15.0

# Solar system body names (lowercase) — used to distinguish body from star.
# Numeric Horizons IDs for standard solar system bodies.
# For ancient dates (pre-1600 CE), we must use planetary barycenters
# (single-digit IDs) which use DE431 and cover back to 9999 BCE.
# Moon and Venus use their standard body IDs which have ancient coverage.
HORIZONS_IDS = {
    "moon":    "301",
    "sun":     "10",
    "venus":   "299",
    "jupiter": "5",    # Jupiter barycenter — covers ancient dates
    "mars":    "4",    # Mars barycenter — covers ancient dates
    "saturn":  "6",    # Saturn barycenter — covers ancient dates
    "mercury": "199",
}

# Solar system body names (lowercase) — used to distinguish body from star.
SOLAR_SYSTEM_BODIES = set(HORIZONS_IDS.keys()) | {"moon's", "solar"}


# ---------------------------------------------------------------------------
# Simbad star coordinate lookup
# ---------------------------------------------------------------------------

def normalise_star_name(name: str) -> str:
    """
    Normalise star name for Simbad lookup.
    Handles Unicode variants and common formatting issues.
    """
    # Unicode theta variants: ϑ (U+03D1) → θ (U+03B8)
    name = name.replace("\u03d1", "\u03b8")
    # Strip trailing parenthetical notes like "(MAŠ.MAŠ-ár)"
    import re
    name = re.sub(r"\s*\(.*?\)\s*$", "", name).strip()
    return name


# ---------------------------------------------------------------------------
# Caches
# ---------------------------------------------------------------------------
_simbad_cache: dict[str, dict]  = {}
_horizons_cache: dict[str, dict] = {}


# ---------------------------------------------------------------------------
# Date utilities
# ---------------------------------------------------------------------------

def julian_calendar_to_jdn(astro_year: int, month: int, day: int) -> int:
    a = (14 - month) // 12
    y = astro_year + 4800 - a
    m = month + 12 * a - 3
    return day + (153 * m + 2) // 5 + 365 * y + y // 4 - 32083


def jdn_to_time(jdn: float):
    from astropy.time import Time
    return Time(float(jdn), format="jd", scale="tt")


# ---------------------------------------------------------------------------
# Simbad star coordinate lookup
# ---------------------------------------------------------------------------

def resolve_star(name: str) -> dict:
    """
    Look up a star's ICRS J2000 coordinates from Simbad.
    Returns error if name is a solar system body (should use Horizons instead)
    or if Simbad can't find it.
    """
    # Don't query Simbad for solar system bodies.
    if name.lower().strip() in SOLAR_SYSTEM_BODIES:
        return {"error": f"'{name}' is a solar system body, not a star — use Horizons"}

    normalised = normalise_star_name(name)
    if normalised in _simbad_cache:
        return _simbad_cache[normalised]

    try:
        from astroquery.simbad import Simbad
        from astropy.coordinates import SkyCoord
        import astropy.units as u

        result = Simbad.query_object(normalised)
        if result is None or len(result) == 0:
            out = {"error": f"Simbad: no result for '{normalised}'"}
        else:
            # Handle both old ("RA"/"DEC") and new ("ra"/"dec") column names.
            cols = result.colnames
            ra_col  = "RA"  if "RA"  in cols else ("ra"  if "ra"  in cols else None)
            dec_col = "DEC" if "DEC" in cols else ("dec" if "dec" in cols else None)

            if ra_col is None or dec_col is None:
                out = {"error": f"Simbad: unexpected columns {cols}"}
            else:
                coord = SkyCoord(
                    ra=result[ra_col][0], dec=result[dec_col][0],
                    unit=(u.hourangle, u.deg), frame="icrs",
                )
                out = {"ra_deg": float(coord.ra.deg), "dec_deg": float(coord.dec.deg)}
    except Exception as e:
        out = {"error": str(e)}

    _simbad_cache[normalised] = out
    return out


def star_position_at_epoch(name: str, jdn: int) -> dict:
    """Return star position precessed to the given epoch."""
    coords = resolve_star(name)
    if "error" in coords:
        return coords
    try:
        import astropy.units as u
        from astropy.coordinates import SkyCoord, FK5
        t = jdn_to_time(jdn)
        c = SkyCoord(ra=coords["ra_deg"] * u.deg,
                     dec=coords["dec_deg"] * u.deg, frame="icrs")
        c2 = c.transform_to(FK5(equinox=t))
        return {"ra_deg": float(c2.ra.deg), "dec_deg": float(c2.dec.deg)}
    except Exception as e:
        return {"error": str(e)}


# ---------------------------------------------------------------------------
# JPL Horizons body position lookup
# ---------------------------------------------------------------------------

def body_position(body: str, jdn: float) -> dict:
    """Query Horizons for apparent RA/Dec of a body from Babylon."""
    # Use numeric ID to avoid ambiguous name errors.
    horizons_id = HORIZONS_IDS.get(body.lower(), body)
    key = f"{horizons_id}_{jdn}"
    if key in _horizons_cache:
        return _horizons_cache[key]
    try:
        from astroquery.jplhorizons import Horizons
        t = jdn_to_time(jdn)
        obj = Horizons(
            id=horizons_id,
            location={"lon": BABYLON_LON, "lat": BABYLON_LAT,
                      "elevation": BABYLON_ELEV},
            epochs=t.jd,
        )
        eph = obj.ephemerides(quantities="1")
        out = {"ra_deg": float(eph["RA"][0]), "dec_deg": float(eph["DEC"][0])}
        time.sleep(REQUEST_DELAY_SECS)
    except Exception as e:
        out = {"error": str(e)}
    _horizons_cache[key] = out
    return out


# ---------------------------------------------------------------------------
# Angular separation
# ---------------------------------------------------------------------------

def separation(ra1: float, dec1: float, ra2: float, dec2: float) -> float:
    import astropy.units as u
    from astropy.coordinates import SkyCoord
    c1 = SkyCoord(ra=ra1 * u.deg, dec=dec1 * u.deg, frame="icrs")
    c2 = SkyCoord(ra=ra2 * u.deg, dec=dec2 * u.deg, frame="icrs")
    return float(c1.separation(c2).deg)


# ---------------------------------------------------------------------------
# Role identification (solar system body vs star)
# ---------------------------------------------------------------------------

def identify_roles(subject: str, reference: str) -> tuple[str, str] | None:
    """Return (solar_system_body, star_or_other_body) or None."""
    s = (subject   or "").lower()
    r = (reference or "").lower()
    s_is_body = any(b in s for b in SOLAR_SYSTEM_BODIES)
    r_is_body = any(b in r for b in SOLAR_SYSTEM_BODIES)
    if s_is_body and not r_is_body:
        return subject, reference
    if r_is_body and not s_is_body:
        return reference, subject
    if s_is_body and r_is_body:
        return subject, reference   # both bodies — subject occulting reference
    return None


# ---------------------------------------------------------------------------
# Individual validators
# ---------------------------------------------------------------------------

def validate_moon_phase(jdn: int, target_phase: str,
                        tolerance_days: int = 3) -> dict:
    """
    Check for full moon (target_phase='full') or new moon ('new')
    within ±tolerance_days of jdn.
    """
    try:
        import astropy.coordinates as coord
        results = []
        for offset in range(-tolerance_days, tolerance_days + 1):
            t = jdn_to_time(jdn + offset)
            moon = coord.get_body("moon", t)
            sun  = coord.get_body("sun",  t)
            sep  = float(moon.separation(sun).deg)
            results.append({"offset": offset, "separation": round(sep, 2)})

        if target_phase == "full":
            hits = [r for r in results if abs(r["separation"] - 180) < FULL_MOON_THRESHOLD_DEG]
            best_key = lambda r: abs(r["separation"] - 180)
        else:  # new
            hits = [r for r in results if r["separation"] < NEW_MOON_THRESHOLD_DEG]
            best_key = lambda r: r["separation"]

        closest = min(results, key=best_key)
        return {
            "phase_checked": target_phase,
            "separations":   results,
            "hits":          hits,
            "confirmed":     len(hits) > 0,
            "closest_offset": closest["offset"],
            "closest_separation": closest["separation"],
        }
    except Exception as e:
        return {"error": str(e)}


def validate_eclipse_lunar(obs: dict, jdn: int) -> dict:
    check = validate_moon_phase(jdn, "full")
    if "error" in check:
        return err(check["error"])
    if check["confirmed"]:
        best = min(check["hits"], key=lambda r: abs(r["offset"]))
        return ok(
            f"Full moon confirmed {abs(best['offset'])} day(s) from recorded date "
            f"(separation {best['separation']}°).",
            check,
        )
    return disc(
        f"No full moon within ±3 days. "
        f"Closest: {check['closest_separation']}° at offset {check['closest_offset']}.",
        check,
    )


def validate_eclipse_solar(obs: dict, jdn: int) -> dict:
    check = validate_moon_phase(jdn, "new")
    if "error" in check:
        return err(check["error"])
    if check["confirmed"]:
        best = min(check["hits"], key=lambda r: r["separation"])
        return ok(
            f"New moon confirmed {abs(best['offset'])} day(s) from recorded date "
            f"(separation {best['separation']}°).",
            check,
        )
    return partial(
        f"Closest new moon: {check['closest_separation']}° at offset "
        f"{check['closest_offset']} days. Precise solar eclipse needs conjunction check.",
        check,
    )


def validate_body_star(obs: dict, jdn: int,
                       body_name: str, star_name: str,
                       threshold: float = POSITION_THRESHOLD_DEG) -> dict:
    """General body-star separation check."""
    star_pos = star_position_at_epoch(star_name, jdn)
    if "error" in star_pos:
        return err(f"Star lookup failed: {star_pos['error']}")

    body_pos = body_position(body_name, jdn)
    if "error" in body_pos:
        return err(f"Horizons failed: {body_pos['error']}")

    sep = separation(
        body_pos["ra_deg"], body_pos["dec_deg"],
        star_pos["ra_deg"], star_pos["dec_deg"],
    )

    details = {
        "body_position": body_pos,
        "star_position": star_pos,
        "angular_separation_deg": round(sep, 4),
        "threshold_deg": threshold,
    }

    if sep <= threshold:
        return ok(
            f"{body_name} was {sep:.3f}° from {star_name} — within {threshold}° threshold.",
            details,
        )
    return disc(
        f"{body_name} was {sep:.2f}° from {star_name} — outside {threshold}° threshold.",
        details,
    )


def validate_eclipse_stellar(obs: dict, jdn: int) -> dict:
    roles = identify_roles(obs.get("subject", ""), obs.get("reference_object", ""))
    if roles is None:
        return err(f"Cannot identify occulting body vs target star.")
    body, star = roles
    return validate_body_star(obs, jdn, body, star, threshold=POSITION_THRESHOLD_DEG)


def validate_lunar_position(obs: dict, jdn: int) -> dict:
    ref = obs.get("reference_object", "")
    if not ref:
        return skip("No reference object recorded.")
    # If reference is a planet, compare two bodies rather than body vs star.
    if ref.lower().strip() in SOLAR_SYSTEM_BODIES:
        return validate_planet_planet_position(obs, jdn)
    return validate_body_star(obs, jdn, "Moon", ref)


def validate_planet_star_position(obs: dict, jdn: int) -> dict:
    roles = identify_roles(obs.get("subject", ""), obs.get("reference_object", ""))
    if roles is None:
        return err("Cannot identify planet vs star.")
    body, star = roles
    # If the "star" is actually a solar system body, do body-body comparison.
    if star.lower().strip() in SOLAR_SYSTEM_BODIES:
        return validate_planet_planet_position(obs, jdn)
    return validate_body_star(obs, jdn, body, star)


def validate_planet_planet_position(obs: dict, jdn: int) -> dict:
    subject   = obs.get("subject", "")
    reference = obs.get("reference_object", "")
    if not subject or not reference:
        return skip("Missing subject or reference.")
    body1_pos = body_position(subject, jdn)
    if "error" in body1_pos:
        return err(f"Horizons failed for {subject}: {body1_pos['error']}")
    body2_pos = body_position(reference, jdn)
    if "error" in body2_pos:
        return err(f"Horizons failed for {reference}: {body2_pos['error']}")
    sep = separation(
        body1_pos["ra_deg"], body1_pos["dec_deg"],
        body2_pos["ra_deg"], body2_pos["dec_deg"],
    )
    details = {
        f"{subject}_position": body1_pos,
        f"{reference}_position": body2_pos,
        "angular_separation_deg": round(sep, 4),
        "threshold_deg": POSITION_THRESHOLD_DEG,
    }
    if sep <= POSITION_THRESHOLD_DEG:
        return ok(f"{subject} was {sep:.3f}° from {reference}.", details)
    return disc(f"{subject} was {sep:.2f}° from {reference}.", details)


def validate_stationary_point(obs: dict, jdn: int) -> dict:
    """
    Check if a body's RA motion reverses sign near jdn (stationary point).
    Query RA at jdn-2 and jdn+2; motion near zero confirms stationary point.
    """
    body = obs.get("subject", "")
    if not body:
        return skip("No subject recorded.")

    pos_before = body_position(body, jdn - 2)
    pos_after  = body_position(body, jdn + 2)

    if "error" in pos_before:
        return err(f"Horizons failed (before): {pos_before['error']}")
    if "error" in pos_after:
        return err(f"Horizons failed (after): {pos_after['error']}")

    # RA motion over 4 days (degrees/day, accounting for wrap-around).
    ra_before = pos_before["ra_deg"]
    ra_after  = pos_after["ra_deg"]
    delta_ra  = ra_after - ra_before

    # Handle 0°/360° wraparound.
    if delta_ra > 180:
        delta_ra -= 360
    elif delta_ra < -180:
        delta_ra += 360

    daily_motion = delta_ra / 4.0   # degrees per day

    details = {
        "body": body,
        "ra_at_jdn_minus_2": round(ra_before, 4),
        "ra_at_jdn_plus_2":  round(ra_after,  4),
        "daily_ra_motion_deg": round(daily_motion, 4),
        "threshold_deg_per_day": STATIONARY_THRESHOLD_DEG,
    }

    if abs(daily_motion) <= STATIONARY_THRESHOLD_DEG:
        return ok(
            f"{body} RA motion {daily_motion:.4f}°/day — consistent with stationary point.",
            details,
        )
    return disc(
        f"{body} RA motion {daily_motion:.4f}°/day — not near stationary "
        f"(threshold {STATIONARY_THRESHOLD_DEG}°/day).",
        details,
    )


def validate_heliacal(obs: dict, jdn: int, event: str) -> dict:
    """
    Check Sun-body elongation at recorded date.
    First appearance: body should be emerging from solar glare (elongation > threshold).
    Last appearance: body should be entering solar glare (elongation near threshold).
    """
    body = obs.get("subject", "")
    if not body:
        return skip("No subject recorded.")
    if body.lower().strip() not in SOLAR_SYSTEM_BODIES:
        return skip(f"'{body}' is a star not a solar system body — heliacal check not applicable.")

    sun_pos  = body_position("Sun", jdn)
    body_pos = body_position(body, jdn)

    if "error" in sun_pos:
        return err(f"Horizons failed for Sun: {sun_pos['error']}")
    if "error" in body_pos:
        return err(f"Horizons failed for {body}: {body_pos['error']}")

    elongation = separation(
        sun_pos["ra_deg"],  sun_pos["dec_deg"],
        body_pos["ra_deg"], body_pos["dec_deg"],
    )
    threshold = VISIBILITY_ELONGATION.get(body, DEFAULT_VISIBILITY_ELONGATION)

    details = {
        "body": body,
        "sun_body_elongation_deg": round(elongation, 3),
        "visibility_threshold_deg": threshold,
        "event": event,
    }

    if event == "first_appearance":
        if elongation >= threshold:
            return ok(
                f"{body} elongation {elongation:.1f}° ≥ {threshold}° threshold — "
                f"consistent with first appearance.", details,
            )
        return disc(
            f"{body} elongation {elongation:.1f}° < {threshold}° — "
            f"still in solar glare, inconsistent with first appearance.", details,
        )
    else:  # last_appearance
        if elongation >= threshold:
            return ok(
                f"{body} elongation {elongation:.1f}° ≥ {threshold}° — "
                f"still visible, consistent with last appearance period.", details,
            )
        return disc(
            f"{body} elongation {elongation:.1f}° < {threshold}° — "
            f"already in solar glare.", details,
        )


# ---------------------------------------------------------------------------
# Result constructors
# ---------------------------------------------------------------------------

def ok(summary: str, details: dict = None) -> dict:
    return {"status": "agreement", "summary": summary, "details": details or {}}

def disc(summary: str, details: dict = None) -> dict:
    return {"status": "discrepancy", "summary": summary, "details": details or {}}

def partial(summary: str, details: dict = None) -> dict:
    return {"status": "partial", "summary": summary, "details": details or {}}

def err(reason: str) -> dict:
    return {"status": "error", "reason": reason}

def skip(reason: str) -> dict:
    return {"status": "skip", "reason": reason}

def no_check(reason: str) -> dict:
    return {"status": "no_astronomical_check", "reason": reason}

def not_impl(ptype: str) -> dict:
    return {"status": "not_yet_implemented",
            "reason": f"No validator for '{ptype}'"}


# ---------------------------------------------------------------------------
# Dispatcher
# ---------------------------------------------------------------------------

def validate_observation(obs: dict, jdn: int) -> dict:
    ptype = obs.get("phenomenon_type", "")

    if ptype in NO_ASTRONOMICAL_CHECK:
        return no_check(f"{ptype} is not spatially verifiable.")

    if ptype == "eclipse_lunar":
        return validate_eclipse_lunar(obs, jdn)
    if ptype == "eclipse_solar":
        return validate_eclipse_solar(obs, jdn)
    if ptype == "eclipse_stellar":
        return validate_eclipse_stellar(obs, jdn)
    if ptype == "lunar_position":
        return validate_lunar_position(obs, jdn)
    if ptype == "planet_star_position":
        return validate_planet_star_position(obs, jdn)
    if ptype == "planet_planet_position":
        return validate_planet_planet_position(obs, jdn)
    if ptype == "stationary_point":
        return validate_stationary_point(obs, jdn)
    if ptype == "first_appearance":
        return validate_heliacal(obs, jdn, "first_appearance")
    if ptype == "last_appearance":
        return validate_heliacal(obs, jdn, "last_appearance")

    return not_impl(ptype)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    observations = json.loads(OBS_DATED.read_text(encoding="utf-8"))

    # Only validate dated observations.
    dated = [o for o in observations if o.get("julian_date") is not None]
    print(f"Total observations:  {len(observations)}")
    print(f"Dated observations:  {len(dated)}")

    # Show breakdown by type before running.
    by_type = Counter(o.get("phenomenon_type") for o in dated)
    print("\nDated observations by type:")
    for ptype, count in by_type.most_common():
        tag = "✓" if ptype not in NO_ASTRONOMICAL_CHECK and ptype else " "
        print(f"  {tag} {ptype:<35} {count:>4}")

    print(f"\nStarting validation...\n")

    results = []
    for i, obs in enumerate(dated):
        jd_info = obs["julian_date"]
        jdn = julian_calendar_to_jdn(
            jd_info["astro_year"], jd_info["month"], jd_info["day"]
        )
        ptype = obs.get("phenomenon_type", "?")

        result = validate_observation(obs, jdn)
        result["tablet_id"]       = obs.get("tablet_id")
        result["line_label"]      = obs.get("line_label")
        result["phenomenon_type"] = ptype
        result["subject"]         = obs.get("subject")
        result["reference_object"] = obs.get("reference_object")
        result["julian_date"]     = jd_info.get("bce")
        result["babylonian_day"]  = obs.get("day_number")
        results.append(result)

        status = result["status"]
        # Only print non-trivial results.
        if status not in ("no_astronomical_check", "not_yet_implemented", "skip"):
            print(f"[{i+1:4d}/{len(dated)}] {obs.get('tablet_id')} "
                  f"{obs.get('line_label'):<8} [{ptype}]  "
                  f"{jd_info.get('bce')}")
            print(f"  {status}: {result.get('summary') or result.get('reason', '')}")

    # Save.
    def default_ser(o):
        import numpy as np
        if isinstance(o, (np.bool_, np.integer)):
            return o.item()
        if isinstance(o, np.floating):
            return float(o)
        raise TypeError(type(o))

    OUT_PATH.write_text(
        json.dumps(results, indent=2, ensure_ascii=False, default=default_ser),
        encoding="utf-8",
    )

    # Summary.
    print(f"\n{'='*60}")
    print(f"Validation complete. Results → {OUT_PATH}")
    print(f"\nResults by status:")
    for status, count in Counter(r["status"] for r in results).most_common():
        print(f"  {status:<30} {count:>4}")

    print(f"\nResults by phenomenon type:")
    by_type_status = defaultdict(Counter)
    for r in results:
        by_type_status[r["phenomenon_type"]][r["status"]] += 1
    for ptype, statuses in sorted(by_type_status.items()):
        print(f"  {ptype:<35} {dict(statuses)}")


if __name__ == "__main__":
    main()
