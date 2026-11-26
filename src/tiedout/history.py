"""Seeded driver model that produces the assumptions file.

The historical years are not typed statements. They are observed drivers (volume and price
growth, margins, days, capex, debt service) with seeded noise around a trend. The workbook
and the reference run the same equations over 2023-2030, so the historical statements balance
and tie because the model does. The only typed balance sheet is the end-2022 opening one, whose
retained earnings are the balancing figure.
"""

from __future__ import annotations

import random
from typing import Any

import yaml

from .assumptions import FCST_YEARS, HIST_YEARS, SEGMENTS

DEFAULT_SEED = 2026

# End-2022 volumes (millions of units) and prices (USD per unit).
_OPENING_SEGMENTS = {
    "food": (135.0, 0.52),
    "personal_care": (80.0, 0.78),
    "pharma": (34.0, 1.52),
}
# Trend volume growth per year, historical and forecast.
_VOL_TREND = {
    "food": (0.032, 0.034),
    "personal_care": (0.045, 0.045),
    "pharma": (0.072, 0.065),
}
_PRICE_TREND = {
    "food": (0.019, 0.017),
    "personal_care": (0.017, 0.016),
    "pharma": (0.021, 0.019),
}
# Downside 2027: volume -18% in every segment, then a partial recovery.
_DOWNSIDE_VOLUME = {2027: -0.18, 2028: 0.07, 2029: 0.05, 2030: 0.04}
_DOWNSIDE_MARGIN_POINTS = {2027: -0.05, 2028: -0.025, 2029: -0.010, 2030: 0.0}


def _round(values: list[float], digits: int = 4) -> list[float]:
    return [round(v, digits) for v in values]


def _jitter(rng: random.Random, centre: float, spread: float, n: int) -> list[float]:
    return [centre + rng.uniform(-spread, spread) for _ in range(n)]


def generate_assumptions(seed: int = DEFAULT_SEED) -> dict[str, Any]:
    """Return the assumptions as a plain dict, ready for yaml.safe_dump."""
    rng = random.Random(seed)
    n_h, n_f = len(HIST_YEARS), len(FCST_YEARS)

    volume_growth: dict[str, dict[str, list[float]]] = {}
    price_growth: dict[str, dict[str, list[float]]] = {}
    for seg in SEGMENTS:
        hist = _round(_jitter(rng, _VOL_TREND[seg][0], 0.006, n_h))
        base = _round(_jitter(rng, _VOL_TREND[seg][1], 0.004, n_f))
        down = [_DOWNSIDE_VOLUME.get(y, b) for y, b in zip(FCST_YEARS, base, strict=True)]
        volume_growth[seg] = {"hist": hist, "base": base, "downside": _round(down)}
        price_growth[seg] = {
            "hist": _round(_jitter(rng, _PRICE_TREND[seg][0], 0.003, n_h)),
            "fcst": _round(_jitter(rng, _PRICE_TREND[seg][1], 0.002, n_f)),
        }

    gm_hist = _round(_jitter(rng, 0.220, 0.004, n_h))
    gm_base = _round([0.225, 0.225, 0.226, 0.226, 0.226])
    gm_down = _round(
        [b + _DOWNSIDE_MARGIN_POINTS.get(y, 0.0) for y, b in zip(FCST_YEARS, gm_base, strict=True)]
    )

    dso = {"hist": _round(_jitter(rng, 45.0, 1.0, n_h), 1), "fcst": [45.0] * n_f}
    dio = {"hist": _round(_jitter(rng, 51.0, 1.0, n_h), 1), "fcst": [50.0] * n_f}
    dpo = {"hist": _round(_jitter(rng, 41.0, 1.0, n_h), 1), "fcst": [41.0] * n_f}

    # Opening (end-2022) balance sheet, derived from 2022 activity so the ratios are plausible.
    revenue_2022 = sum(v * p for v, p in _OPENING_SEGMENTS.values()) * 1e6
    cogs_2022 = revenue_2022 * (1 - 0.218)
    ar = round(revenue_2022 * 45.5 / 365)
    inventory = round(cogs_2022 * 51.5 / 365)
    ap = round(cogs_2022 * 40.5 / 365)
    cash, net_ppe, revolver, term_loan, common = (
        13_500_000,
        72_000_000,
        6_000_000,
        105_000_000,
        42_000_000,
    )
    retained = (cash + ar + inventory + net_ppe) - (ap + revolver + term_loan + common)

    return {
        "company": "Contract packaging manufacturer (food, personal care, pharma), synthetic",
        "seed": seed,
        "unit_scale": 1000000,
        "days_in_year": 365,
        "tolerance": 0.01,
        "rate_tolerance": 0.000000001,
        "segments": {
            seg: {"volume_millions": v, "price": p} for seg, (v, p) in _OPENING_SEGMENTS.items()
        },
        "opening": {
            "cash": cash,
            "accounts_receivable": ar,
            "inventory": inventory,
            "net_ppe": net_ppe,
            "accounts_payable": ap,
            "revolver": revolver,
            "term_loan": term_loan,
            "common_equity": common,
            "retained_earnings": retained,
        },
        "volume_growth": volume_growth,
        "price_growth": price_growth,
        "gross_margin": {"hist": gm_hist, "base": gm_base, "downside": gm_down},
        "sga_fixed_opening": 13_000_000,
        "sga_fixed_growth": {"hist": [0.03] * n_h, "fcst": [0.03] * n_f},
        "sga_variable_pct": {"hist": [0.015] * n_h, "fcst": [0.015] * n_f},
        "dso": dso,
        "dio": dio,
        "dpo": dpo,
        "capex_pct_revenue": {
            "hist": _round(_jitter(rng, 0.048, 0.003, n_h)),
            "fcst": [0.050] * n_f,
        },
        "tax_rate": {"hist": [0.25] * n_h, "fcst": [0.25] * n_f},
        "dividend_payout": {"hist": [0.25] * n_h, "fcst": [0.25] * n_f},
        "ppe": {"useful_life_years": 10, "existing_remaining_life_years": 9},
        "debt": {
            "term_loan_rate": {"hist": [0.075] * n_h, "fcst": [0.075] * n_f},
            "term_loan_amortisation": {
                "hist": [6_000_000, 6_000_000, 7_000_000],
                "fcst": [9_000_000] * n_f,
            },
            "revolver_rate": {"hist": [0.06] * n_h, "fcst": [0.06] * n_f},
            "revolver_limit": {"hist": [35_000_000] * n_h, "fcst": [35_000_000] * n_f},
            "minimum_cash": {
                "hist": [10_000_000, 11_000_000, 12_000_000],
                "fcst": [12_000_000] * n_f,
            },
        },
        "dcf": {
            "wacc": 0.09,
            "terminal_growth": 0.02,
            "exit_multiple": 8.0,
            "mid_year": True,
            "wacc_step": 0.005,
            "growth_step": 0.005,
        },
    }


def dump_assumptions(data: dict[str, Any]) -> str:
    """Render the assumptions dict as YAML with short lists on one line."""
    header = (
        "# Synthetic assumptions for a contract packaging manufacturer.\n"
        "# Regenerate with: python scripts/generate_assumptions.py\n"
        "# hist = 2023-2025 observed drivers; fcst/base/downside = 2026-2030.\n"
    )
    return header + yaml.safe_dump(data, sort_keys=False, default_flow_style=None, width=100)
