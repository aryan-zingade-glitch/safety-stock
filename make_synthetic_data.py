"""
Generate a synthetic Build-Ready workbook for public hosting.

The real Mansons workbook carries proprietary data: their internal part numbers,
their supplier relationships (real OEM brand names), their actual demand volumes,
prices and stock positions. None of that can ship in a public repo.

This script produces a statistically equivalent stand-in. Every distribution
below was measured off the real file and hard-coded here, so this generator is
self-contained — the real workbook is never read and never needs to exist
alongside it.

What is preserved (shape, so the dashboard behaves identically):
  - 748 A-class rows, identical 39-column schema, sheet name, header layout
  - product-group mix, lead-time mix, MOQ ladder
  - heavy right-skewed unit-price distribution, calibrated per product group
  - demand level spread (log-normal), demand volatility spread (CV log-normal)
  - intermittency: the distribution of how many months a part sees zero orders
  - overall fill rate (delivered / booked) around 88%
  - the identity Position = On Hand + On Order - PSO, negatives included

What is replaced (anything identifying):
  - item codes        -> synthetic code families, different numeric ranges
  - brands            -> fictional brand names
  - item groups       -> generic taxonomy labels
  - company name      -> fictional
  - all quantities, prices, stock positions
  - the provenance note in A1
  - month-to-month seasonality uses a generic curve, not the real fingerprint

Run:  python make_synthetic_data.py
Out:  Synthetic_Build_Ready_748.xlsx
"""
from __future__ import annotations

import numpy as np
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

SEED = 20260819
OUT = "Synthetic_Build_Ready_748.xlsx"
N_PARTS = 748

MONTHS = ["Jul-25", "Aug-25", "Sep-25", "Oct-25", "Nov-25", "Dec-25",
          "Jan-26", "Feb-26", "Mar-26", "Apr-26", "May-26", "Jun-26"]

# --------------------------------------------------------------------------- #
#  MEASURED DISTRIBUTIONS (from the real file; only shape survives here)
# --------------------------------------------------------------------------- #
PRODUCT_GROUPS = [
    ("HARDWARE", 192), ("SUSPENSION", 165), ("STEERING AND FRONT END", 137),
    ("AXLE", 127), ("FIFTH WHEEL", 40), ("ENGINE AND TRANSMISSION", 31),
    ("CABIN", 16), ("BODY", 13), ("TOOLS", 9),
    ("CHEMICAL, OIL AND LUBRICANT", 6), ("LITERATURE", 6),
    ("EXHAUST", 2), ("DRIVELINE", 2), ("INTERMODAL", 1), ("AIR BRAKE", 1),
]

# generic taxonomy in place of the internal group codes
ITEM_GROUPS = [
    ("COMPONENT", 354), ("COMMON", 128), ("CHILD", 117), ("MFG-LINE-1", 79),
    ("MFG-LINE-2", 29), ("MFG-LINE-3", 20), ("MFG-LINE-4", 10),
    ("SUBCONTRACT", 7), ("JOBWORK", 4),
]

# fictional brands, real count profile
BRANDS = [
    ("NORTHGATE", 102), ("VANTIS AXLE", 93), ("IRONBROOK", 74), ("CASTELLA", 56),
    ("REDFERN MOTIVE", 51), ("ATLAS FORGE", 48), ("KELVIN HAUL", 35),
    ("BRAMFORD", 31), ("OAKRIDGE", 28), ("GENERAL PURPOSE", 27),
    ("STRATOS RIG", 25), ("LUMEN DRIVE", 23), ("HALDEN", 22), ("TRAVENT", 20),
    ("WESTMARK", 18), ("ORION HAUL", 14), ("CRESTLINE", 12), ("GRANITE PEAK", 8),
    ("DELTAWORKS", 8), ("SUMMIT TRUCK", 7), ("ARGENT", 7), ("BLACKMOOR", 6),
    ("VERTEX MOTIVE", 5), ("NORDHAVN", 4), ("CALDERA", 3), ("TITANFORGE", 3),
    ("EASTVALE", 3), ("LONGVIEW", 2), ("SABLE", 2), ("QUARRY", 2),
    ("HELIOS FREIGHT", 2), ("MARLOW", 2), ("KESTREL", 1), ("AMBERLINE", 1),
    ("FJORD", 1), ("PENROSE", 1), ("SILVERBECK", 1),
]

LEAD_TIMES = [(2.0, 652), (2.5, 53), (1.5, 27), (3.0, 15), (1.0, 1)]
MOQ_LADDER = [(500, 277), (0, 123), (1000, 122), (200, 40), (100, 38),
              (2000, 29), (250, 29), (3000, 17), (300, 15), (50, 11),
              (10, 10), (5000, 7), (25, 5), (20, 5), (5, 5), (1, 5),
              (750, 3), (1500, 3), (400, 2), (150, 2)]

# how many of the 12 months a part sees zero booked orders
ZERO_MONTH_PROFILE = ([0]*393 + [1]*125 + [2]*80 + [3]*54 + [4]*30 + [5]*30 +
                      [6]*11 + [7]*13 + [8]*8 + [9]*1 + [10]*2 + [12]*1)

# median unit price per product group (INR) and a plausible ceiling
PRICE_BY_GROUP = {
    "HARDWARE":                    (7.4,   620),
    "SUSPENSION":                  (232.0, 41000),
    "STEERING AND FRONT END":      (35.0,  705),
    "AXLE":                        (62.6,  4600),
    "FIFTH WHEEL":                 (95.2,  1520),
    "ENGINE AND TRANSMISSION":     (132.7, 5900),
    "CABIN":                       (204.9, 655),
    "BODY":                        (55.0,  1600),
    "TOOLS":                       (434.8, 1093),
    "CHEMICAL, OIL AND LUBRICANT": (53.5,  2900),
    "LITERATURE":                  (3.4,   21),
    "EXHAUST":                     (22.7,  29),
    "DRIVELINE":                   (362.2, 449),
    "INTERMODAL":                  (425.3, 425),
    "AIR BRAKE":                   (177.5, 178),
}

# generic industry part vocabulary, by product group
DESC_BY_GROUP = {
    "HARDWARE": ["WASHER", "BOLT", "NUT", "SHIM", "CIRCLIP", "O RING",
                 "GREASE NIPPLE", "FLANGE BOLT", "LOCK NUT", "SPRING PIN",
                 "STUD", "RIVET", "SPLIT PIN", "PLAIN WASHER", "DOWEL"],
    "SUSPENSION": ["TORQUE ROD BUSH", "SPRING EYE BUSH", "EQUALIZER BUSH",
                   "HANGER", "TORQUE ROD", "SPRING", "EQUALIZER", "SHACKLE",
                   "U BOLT", "BUSH ISOLATOR", "SPRING PIN", "PIVOT BUSH"],
    "STEERING AND FRONT END": ["KING PIN", "KING PIN BUSH", "KING PIN SEAL",
                               "KING PIN BEARING", "KING PIN CAP", "TIE ROD END",
                               "DRAG LINK", "STEERING ARM", "THRUST BEARING"],
    "AXLE": ["AXLE END NUT", "CAMSHAFT BUSH", "CAMSHAFT SEAL", "WHEEL BEARING",
             "WHEEL BOLT", "HUB SEAL", "ROLLER, BRAKE SHOE", "SLACK ADJUSTER",
             "AXLE NUT WASHER", "BEARING", "SEAL", "SLEEVE"],
    "FIFTH WHEEL": ["LOCK PIN", "LOCK JAW", "MOUNTING PLATE", "KING PIN LOCK",
                    "RELEASE HANDLE", "WEAR PLATE, FIFTH WHEEL", "BRACKET"],
    "ENGINE AND TRANSMISSION": ["MOTOR MOUNT", "GASKET", "OIL SEAL",
                                "FILTER ELEMENT", "MOUNTING RUBBER", "SEAL RING"],
    "CABIN": ["CABIN MOUNT", "DOOR HINGE", "WINDOW SEAL", "MIRROR ARM",
              "LATCH ASSEMBLY"],
    "BODY": ["BODY BOLT", "PANEL CLIP", "MUD FLAP BRACKET", "RETAINER PLATE"],
    "TOOLS": ["SOCKET SET", "TORQUE WRENCH", "BEARING PULLER", "PRESS TOOL"],
    "CHEMICAL, OIL AND LUBRICANT": ["GREASE CARTRIDGE", "THREAD LOCKER",
                                    "BRAKE CLEANER", "GEAR OIL"],
    "LITERATURE": ["SERVICE MANUAL", "PARTS CATALOGUE", "FITMENT GUIDE"],
    "EXHAUST": ["EXHAUST CLAMP", "EXHAUST BRACKET"],
    "DRIVELINE": ["UNIVERSAL JOINT", "CENTRE BEARING"],
    "INTERMODAL": ["TWIST LOCK"],
    "AIR BRAKE": ["AIR CHAMBER BRACKET"],
}

# a generic seasonal curve — deliberately NOT the real month-by-month fingerprint
SEASONALITY = np.array([0.92, 1.02, 0.97, 1.05, 1.00, 0.90,
                        0.95, 1.08, 1.12, 1.04, 1.10, 0.85])

HEADERS = (["Item Code", "Description", "Item Group", "Brand", "Product Group",
            "Class", "Active Demand Months", "Avg Monthly Demand",
            "Lead Time (mo)", "MOQ", "Unit Price (INR)", "On Hand", "On Order",
            "PSO", "Position"]
           + MONTHS + [f"Booked {m}" for m in MONTHS])

NOTE = (
    "SYNTHETIC BUILD READY — DEMONSTRATION DATA: 748 A-class parts. "
    "This workbook contains no real company data. Item codes, brand names, "
    "quantities, prices and stock positions are all randomly generated. The "
    "statistical structure (demand level and volatility spread, intermittency, "
    "price skew, lead-time and MOQ mix, ~88% fill rate, and the identity "
    "Position = On Hand + On Order - PSO) mirrors a real distribution profile "
    "so the planning model behaves realistically. Two 12-month histories are "
    "included per part: DELIVERED (what went out) and Booked (what customers "
    "asked for), Jul-25 through Jun-26. Generated by make_synthetic_data.py."
)


# --------------------------------------------------------------------------- #
#  HELPERS
# --------------------------------------------------------------------------- #
def expand(pairs):
    """[(value, count), ...] -> flat list."""
    out = []
    for value, count in pairs:
        out.extend([value] * count)
    return out


def pad_to(seq, n, rng):
    """Pad a category list up to n by resampling, then trim."""
    seq = list(seq)
    while len(seq) < n:
        seq.append(seq[rng.integers(0, len(seq))])
    return seq[:n]


def make_codes(n, rng):
    """Synthetic code families. Numeric ranges and letter prefixes are chosen
    to not overlap the real catalogue."""
    prefixes_num = [110, 120, 230, 340, 410, 520, 630, 720, 810, 920]
    prefixes_alpha = ["ZR", "QN", "KD", "VX", "HF", "TP", "JW", "CE"]
    prefixes_alpha3 = ["ZRB", "QNT", "KDS", "VXP", "HFL"]
    seen, codes = set(), []
    while len(codes) < n:
        shape = rng.random()
        if shape < 0.36:
            c = f"{rng.choice(prefixes_num)}.{rng.integers(1, 999):03d}"
        elif shape < 0.63:
            c = f"{rng.choice(prefixes_num)}.{rng.integers(1, 999):03d}.{rng.integers(1, 9)}"
        elif shape < 0.71:
            c = f"{rng.integers(11, 99)}.{rng.integers(1, 999):03d}"
        elif shape < 0.78:
            c = f"{rng.integers(11, 99)}.{rng.integers(1, 999):03d}.{rng.integers(1, 9)}"
        elif shape < 0.86:
            c = f"{rng.choice(prefixes_alpha)}{rng.integers(10, 999)}"
        elif shape < 0.92:
            c = f"{rng.choice(prefixes_alpha3)}{rng.integers(1, 9999)}"
        elif shape < 0.97:
            c = f"{rng.choice(prefixes_num)}.{rng.integers(1, 999):03d}{rng.choice(list('ABCS'))}"
        else:
            c = f"{rng.choice(prefixes_alpha)}{rng.integers(1, 99)}SS"
        if c not in seen:
            seen.add(c)
            codes.append(c)
    return codes


def lognormal_from(median, p95, rng, size):
    """Log-normal drawn from a median and a 95th percentile."""
    mu = np.log(median)
    sigma = max(np.log(p95 / median) / 1.645, 1e-6)
    return rng.lognormal(mu, sigma, size)


# --------------------------------------------------------------------------- #
#  GENERATE
# --------------------------------------------------------------------------- #
def main() -> None:
    rng = np.random.default_rng(SEED)
    n = N_PARTS

    # --- identity -----------------------------------------------------------
    codes = make_codes(n, rng)

    pgroups = pad_to(expand(PRODUCT_GROUPS), n, rng)
    rng.shuffle(pgroups)
    igroups = pad_to(expand(ITEM_GROUPS), n, rng)
    rng.shuffle(igroups)
    brands = pad_to(expand(BRANDS), n, rng)
    rng.shuffle(brands)

    descs = [f"{rng.choice(DESC_BY_GROUP[pg])}" for pg in pgroups]

    # --- planning params ----------------------------------------------------
    leads = pad_to(expand(LEAD_TIMES), n, rng)
    rng.shuffle(leads)
    moqs = pad_to(expand(MOQ_LADDER), n, rng)
    rng.shuffle(moqs)

    # unit price: log-normal per product group, clipped to that group's ceiling
    prices = np.empty(n)
    for i, pg in enumerate(pgroups):
        med, ceiling = PRICE_BY_GROUP[pg]
        p95 = min(ceiling, med * 12)
        prices[i] = float(lognormal_from(med, max(p95, med * 1.2), rng, 1)[0])
    prices = np.clip(prices, 0.25, [PRICE_BY_GROUP[pg][1] for pg in pgroups])

    # --- demand -------------------------------------------------------------
    # base monthly level: median 278, mean ~936 (heavy right tail)
    level = lognormal_from(278.0, 3150.0, rng, n)
    # volatility: CV median 0.95, q95 1.83
    cv = np.clip(lognormal_from(0.95, 1.83, rng, n), 0.10, 3.2)

    zero_counts = rng.choice(ZERO_MONTH_PROFILE, size=n)

    booked = np.zeros((n, 12))
    for i in range(n):
        # gamma keeps values non-negative and right-skewed at the given CV
        k = 1.0 / (cv[i] ** 2)
        seasonal = SEASONALITY * rng.normal(1.0, 0.05, 12)
        series = rng.gamma(k, level[i] / k, 12) * seasonal
        # knock out the intermittent months
        z = int(zero_counts[i])
        if z > 0:
            idx = rng.choice(12, size=min(z, 12), replace=False)
            series[idx] = 0.0
        booked[i] = np.round(series)

    # delivered: same part, own timing, ~88% of booked overall
    delivered = np.zeros((n, 12))
    for i in range(n):
        total_b = booked[i].sum()
        if total_b <= 0:
            continue
        fill = np.clip(rng.normal(0.86, 0.16), 0.25, 1.30)
        shape = rng.gamma(2.2, 1.0, 12)
        shape = shape / shape.sum()
        delivered[i] = np.round(total_b * fill * shape)

    active_months = (booked > 0).sum(axis=1)

    # AOP/12 plan: sits near, but not on, realised mean demand
    mean_booked = booked.mean(axis=1)
    avg_demand = np.round(mean_booked * np.clip(rng.normal(0.93, 0.22, n), 0.35, 1.9), 2)

    # --- stock position -----------------------------------------------------
    # each bucket runs roughly one month of demand, with wide spread
    # Calibrated so Position lands at roughly 2.4x mean monthly demand in the
    # median with a wide spread (q25 ~0.8x, q75 ~5.7x). pso sits below on-hand
    # so on-hand + on-order clears it ~90% of the time, which reproduces the
    # real ~10% negative-position rate and a realistic alert mix.
    on_hand = np.round(mean_booked * np.clip(rng.lognormal(0.79, 1.00, n), 0.02, 40))
    on_order = np.round(mean_booked * np.clip(rng.lognormal(0.53, 1.20, n), 0.0, 45))
    pso = np.round(mean_booked * np.clip(rng.lognormal(0.41, 1.00, n), 0.02, 38))
    on_order[rng.random(n) < 0.15] = 0.0          # ~15% have nothing inbound
    position = on_hand + on_order - pso           # identity; negatives are real

    # --- write --------------------------------------------------------------
    wb = Workbook()
    ws = wb.active
    ws.title = "Build Ready"

    ws.cell(1, 1, NOTE).alignment = Alignment(wrap_text=False, vertical="top")

    head_fill = PatternFill("solid", fgColor="1E2761")
    for c, h in enumerate(HEADERS, start=1):
        cell = ws.cell(2, c, h)
        cell.font = Font(bold=True, color="FFFFFF", size=10)
        cell.fill = head_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for i in range(n):
        r = 3 + i
        row = ([codes[i], descs[i], igroups[i], brands[i], pgroups[i], "A",
                int(active_months[i]), float(avg_demand[i]), float(leads[i]),
                int(moqs[i]), round(float(prices[i]), 2), float(on_hand[i]),
                float(on_order[i]), float(pso[i]), float(position[i])]
               + [float(x) for x in delivered[i]]
               + [float(x) for x in booked[i]])
        for c, v in enumerate(row, start=1):
            ws.cell(r, c, v)

    widths = [14, 26, 14, 20, 26, 7, 10, 14, 12, 9, 14, 11, 11, 11, 11]
    for c, w in enumerate(widths, start=1):
        ws.column_dimensions[ws.cell(2, c).column_letter].width = w
    for c in range(16, 40):
        ws.column_dimensions[ws.cell(2, c).column_letter].width = 11
    ws.freeze_panes = "C3"

    wb.save(OUT)

    # --- report -------------------------------------------------------------
    tb, td = booked.sum(), delivered.sum()
    print(f"wrote {OUT}")
    print(f"  rows              {n}")
    print(f"  booked total      {tb:,.0f}")
    print(f"  delivered total   {td:,.0f}   (fill {td/tb:5.1%})")
    print(f"  booked mean/part  {mean_booked.mean():,.0f}  median {np.median(mean_booked):,.0f}")
    cv_real = np.where(mean_booked > 0, booked.std(axis=1, ddof=1) / np.maximum(mean_booked, 1e-9), 0)
    print(f"  CV  median {np.median(cv_real):.2f}  mean {cv_real.mean():.2f}")
    print(f"  price median {np.median(prices):,.2f}  max {prices.max():,.0f}")
    print(f"  active months median {np.median(active_months):.0f}  12/12 parts {(active_months==12).sum()}")
    print(f"  negative positions {(position < 0).sum()}")


if __name__ == "__main__":
    main()
