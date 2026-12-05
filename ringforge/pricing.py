"""Approximate price of making a ring, as a range in Korean won.

    price = metal (weight x 1.1 for casting loss x price per gram)
          + stones (carats x price per carat, a low-high range per material)
          + workshop labour (casting and finishing, setting each stone, engraving, texture)

Metal prices: Korean market quotes of Dec 1, 2026 (대한공인금거래소, reported by
topstarnews): 24K gold 683,000 won per don (3.75 g) to buy, platinum 265,200 won per don,
silver 8,930 won per don. Alloys are priced by their precious-metal content (18K = 75 %
gold, 14K = 58.5 %, Pt950 = 95 %, sterling = 92.5 % silver). Metal prices change daily:
the app lets you type today's price per gram.

Stone and labour prices are ROUGH ASSUMPTIONS for a first estimate, not quotes. Natural
diamond prices alone vary more than 10x with colour, clarity and cut. Replace them with a
workshop's real rates for anything serious.
"""
from .gems import STONES

DON = 3.75                                   # grams in one 돈
GOLD24_PER_G = 683_000 / DON                 # 182,133 won
PLATINUM_PER_G = 265_200 / DON               # 70,720 won
SILVER_PER_G = 8_930 / DON                   # 2,381 won
PRICE_DATE = "2026-12-01"

METAL_PRICE_PER_G = {
    "gold18k": 0.75 * GOLD24_PER_G,          # 136,600 won/g
    "gold14k": 0.585 * GOLD24_PER_G,         # 106,548 won/g
    "platinum950": 0.95 * PLATINUM_PER_G,    #  67,184 won/g
    "silver925": 0.925 * SILVER_PER_G,       #   2,203 won/g
}
CASTING_LOSS = 1.10                          # sprue, polishing dust

# won per carat, (low, high): rough assumptions
STONE_PRICE_PER_CT = {
    "diamond": (3_000_000, 12_000_000),
    "lab_diamond": (300_000, 1_200_000),
    "moissanite": (150_000, 600_000),
    "sapphire": (300_000, 3_000_000),
    "ruby": (300_000, 3_000_000),
    "cz": (5_000, 30_000),
    "topaz": (30_000, 200_000),
    "emerald": (300_000, 3_000_000),
    "amethyst": (20_000, 100_000),
    "opal": (50_000, 600_000),
    "tourmaline": (50_000, 500_000),
}
# won, (low, high): rough assumptions for a small workshop
LABOUR = {
    "base": (60_000, 150_000),               # casting, cleaning, polishing one ring
    "prong": (30_000, 60_000),               # setting one stone
    "bezel": (30_000, 70_000),
    "flush": (15_000, 40_000),
    "channel": (10_000, 30_000),             # per stone in the row
    "engraving": (10_000, 30_000),
    "texture": (20_000, 50_000),             # hammered / Voronoi / grooves finishing
    "hole": (2_000, 5_000),
}


def estimate(result, price_per_g=None):
    """Return {'lines': [(item, low, high)], 'low': ..., 'high': ...} in won."""
    spec, st = result.spec, result.stats
    per_g = price_per_g or spec.price_per_g or METAL_PRICE_PER_G[spec.metal]
    metal_cost = st["metal_weight_g"] * CASTING_LOSS * per_g
    lines = [(f"Metal: {st['metal_weight_g']:.2f} g × 1.1 (casting loss) × {per_g:,.0f} won/g",
              metal_cost, metal_cost)]
    carat_iter = iter(st["stone_carats"])
    for i, s in enumerate(spec.stones, start=1):
        n = s.count if s.setting == "channel" else 1
        ct = sum(next(carat_iter) for _ in range(n))
        lo, hi = STONE_PRICE_PER_CT[s.material]
        name = STONES[s.material]["name"].lower() + ("" if s.cut == "round" else f" ({s.cut} cut)")
        label = f"Stone {i}: {n} × {s.size:g} mm {name} = {ct:.2f} ct" if n > 1 else \
            f"Stone {i}: {s.size:g} mm {name}, {ct:.2f} ct"
        lines.append((label, ct * lo, ct * hi))
        slo, shi = LABOUR[s.setting]
        lines.append((f"Setting stone {i} ({s.setting}" + (f", {n} stones)" if n > 1 else ")"),
                      n * slo, n * shi))
    lo, hi = LABOUR["base"]
    lines.append(("Casting, finishing, polishing", lo, hi))
    if spec.engravings:
        lo, hi = LABOUR["engraving"]
        lines.append((f"Engraving × {len(spec.engravings)}", lo * len(spec.engravings),
                      hi * len(spec.engravings)))
    if spec.patterns:
        lo, hi = LABOUR["texture"]
        lines.append(("Surface texture finishing", lo, hi))
    n_holes = len(spec.holes) + spec.pierced
    if n_holes:
        lo, hi = LABOUR["hole"]
        lines.append((f"Holes × {n_holes}", lo * n_holes, hi * n_holes))
    low = sum(l for _, l, _ in lines)
    high = sum(h for _, _, h in lines)
    return {"lines": lines, "low": low, "high": high, "price_per_g": per_g, "date": PRICE_DATE}


def markdown(est):
    rows = "\n".join(f"| {item} | {lo:,.0f} – {hi:,.0f} |" if round(lo) != round(hi)
                     else f"| {item} | {lo:,.0f} |" for item, lo, hi in est["lines"])
    return (f"### ≈ ₩{est['low']:,.0f} – ₩{est['high']:,.0f}\n"
            "| | won |\n|---|---|\n" + rows +
            f"\n\n*Metal at {est['price_per_g']:,.0f} won/g (market price of {est['date']}, editable). "
            "Stone and labour prices are rough assumptions, not a quote; before VAT and shop margin.*")


METAL_NOTES = {
    "silver925": "Cheapest, bright white. Soft: prongs bend and the band scratches; it tarnishes "
                 "(darkens) and needs polishing now and then.",
    "gold14k": "58.5 % gold. Harder and cheaper than 18k, so it is the usual choice for "
               "everyday rings in Korea.",
    "gold18k": "75 % gold: a deeper yellow and a bit softer than 14k; costs more per gram.",
    "platinum950": "Naturally white and does not tarnish, but heavy (very dense) and cast at "
                   "about 1800 °C, so stones are always set afterwards.",
}


def compare_metals(result, price_per_g=None):
    """The same design in every metal: weight, price range and what each metal is like.

    The volume doesn't change, only the density and the price per gram:
    weight = volume (mm³) x density (g/cm³) / 1000. Example: 250.8 mm³ is 2.60 g of
    silver (10.36) and 5.19 g of platinum (20.7).
    Returns markdown.
    """
    from .sizes import METALS
    spec, st = result.spec, result.stats
    est = estimate(result, price_per_g)
    metal_now = est["lines"][0][1]
    others = est["low"] - metal_now, est["high"] - metal_now
    rows = []
    for key, m in METALS.items():
        grams = st["metal_volume_mm3"] * m["density"] / 1000
        cost = grams * CASTING_LOSS * METAL_PRICE_PER_G[key]
        mark = " ← yours" if key == spec.metal else ""
        rows.append(f"| **{m['name']}**{mark} | {grams:.2f} g | ₩{cost:,.0f} | "
                    f"₩{others[0] + cost:,.0f} – {others[1] + cost:,.0f} | {METAL_NOTES[key]} |")
    return ("| Metal | Weight | Metal cost | Whole ring | What it is like |\n"
            "|---|---|---|---|---|\n" + "\n".join(rows) +
            f"\n\n*Same design, same volume ({st['metal_volume_mm3']:.0f} mm³); market prices of "
            f"{PRICE_DATE}.*")
