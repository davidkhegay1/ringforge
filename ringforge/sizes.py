"""Ring sizes and metals: everything becomes an inner diameter in mm, and a weight in g.

Inner diameter (mm) is RingForge's single source of truth. Every size system converts
into it:

    US / Canada   d = 11.63 + 0.8128 * size          US 7   -> 17.32 mm
                  (one whole size = 0.032 in = 0.8128 mm of diameter)
    Korea (호)    d = 13.0 + (size - 1) / 3           14호   -> 17.33 mm (= US 7)
    Japan (JIS)   the same formula                    JP 14  -> 17.33 mm
                  (Korean KS "new gauge" = Japanese JIS S 4700: No. 1 = 13.0 mm,
                  +1/3 mm per size. Some Korean shops instead list a loosely measured
                  finger circumference, about 43 mm + size, which is not the ring's size.)
    mm            "17.3mm" = inner diameter, "c54" = inner circumference 54 mm

Sources are listed in the README References.
"""
import math
import re

# Metals. density in g/cm^3 (typical values; alloys vary by a few percent).
# Rules of thumb used by the manufacturability checks (checks.py):
#   min_feature  thinnest wall or wire that casts reliably (mm)
#   min_band     band thickness recommended for daily wear (mm)
#   cast_temp    approximate casting temperature (C)
#   soft         bends easily (prongs open, bands go oval)
METALS = {
    "silver925": {"name": "Sterling silver 925", "density": 10.36, "min_feature": 0.7,
                  "min_band": 1.4, "cast_temp": 1000, "soft": True},
    "gold14k": {"name": "14k gold", "density": 13.07, "min_feature": 0.6,
                "min_band": 1.2, "cast_temp": 1000, "soft": False},
    "gold18k": {"name": "18k gold", "density": 15.58, "min_feature": 0.6,
                "min_band": 1.2, "cast_temp": 1050, "soft": False},
    "platinum950": {"name": "Platinum 950", "density": 20.7, "min_feature": 0.5,
                    "min_band": 1.2, "cast_temp": 1800, "soft": False},
}


def us_to_diameter(size):
    return 11.63 + 0.8128 * size


def kr_to_diameter(size):
    return jp_to_diameter(size)          # KS new gauge = JIS S 4700


def jp_to_diameter(size):
    return 13.0 + (size - 1) / 3.0


def parse_size(text):
    """Turn a size string into an inner diameter in mm.

    Accepted: "US7", "US 7.5", "KR14", "14호", "JP14", "17.3mm", "c54" / "circ54".
    Raises ValueError for anything else, or for a diameter outside 12-25 mm
    (US 0.5 to about US 16).
    """
    s = str(text).strip().lower().replace(" ", "")
    patterns = [
        (r"^us(\d+(\.\d+)?)$", us_to_diameter),
        (r"^kr(\d+(\.\d+)?)$", kr_to_diameter),
        (r"^(\d+(\.\d+)?)호$", kr_to_diameter),
        (r"^jp(\d+(\.\d+)?)$", jp_to_diameter),
        (r"^(\d+(\.\d+)?)mm$", float),
        (r"^c(?:irc)?(\d+(\.\d+)?)$", lambda c: c / math.pi),
    ]
    for pattern, convert in patterns:
        m = re.match(pattern, s)
        if m:
            d = convert(float(m.group(1)))
            if not 12.0 <= d <= 25.0:
                raise ValueError(f"size {text!r} gives an inner diameter of {d:.2f} mm; "
                                 "rings must be between 12 and 25 mm")
            return d
    raise ValueError(f"unknown ring size {text!r}; use e.g. US7, KR14, 14호, JP14, "
                     "17.3mm or c54")


def describe_size(d):
    """All systems for one inner diameter, e.g. for the app's info panel."""
    c = math.pi * d
    return {"diameter_mm": d, "circumference_mm": c,
            "us": (d - 11.63) / 0.8128, "kr": (d - 13.0) * 3 + 1, "jp": (d - 13.0) * 3 + 1}


def metal_weight(volume_mm3, metal):
    """Grams of metal: volume (mm^3) / 1000 x density (g/cm^3).

    Example: 248.4 mm^3 of 18k gold -> 0.2484 cm^3 x 15.58 = 3.87 g.
    """
    if metal not in METALS:
        raise ValueError(f"unknown metal {metal!r}; choose from {', '.join(METALS)}")
    return volume_mm3 / 1000.0 * METALS[metal]["density"]
