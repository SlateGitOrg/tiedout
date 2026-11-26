"""Recalculate the workbook under both scenarios and compare it with the reference."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .assumptions import FCST_YEARS, SCENARIOS, YEARS, Assumptions
from .layout import (
    CHECK_KEYS,
    GRID_FIRST_ROW,
    GRID_LETTERS,
    GRID_SIZE,
    LAST_YEAR_LETTER,
    ROWS,
    YEAR_LETTERS,
)
from .recalc import Recalculator, Values
from .reference import ReferenceResult, compute

TOLERANCE = 1.0  # USD, as required of the recalculated statements

# (label, sheet, workbook key, reference key, years the line covers)
LINES = [
    ("revenue", "IS", "revenue", "revenue", YEARS),
    ("EBITDA", "IS", "ebitda", "ebitda", YEARS),
    ("net income", "IS", "ni", "net_income", YEARS),
    ("ending cash", "CF", "end_cash", "cash", YEARS),
    ("total debt", "Debt", "total", "total_debt", YEARS),
    ("depreciation", "IS", "da", "da", YEARS),
    ("interest, term loan", "IS", "int_tl", "term_loan_interest", YEARS),
    ("interest, revolver", "IS", "int_rv", "revolver_interest", YEARS),
    ("income tax", "Tax", "tax", "tax", YEARS),
    ("net working capital", "NWC", "nwc", "nwc", YEARS),
    ("net PP&E", "PPE", "close", "ppe", YEARS),
    ("cash from operations", "CF", "cfo", "cfo", YEARS),
    ("unlevered FCF", "DCF", "ufcf", "ufcf", FCST_YEARS),
]
# (label, DCF row key, column, reference dcf key)
SCALARS = [
    ("PV of explicit UFCF", "pv_explicit", "C", "pv_explicit"),
    ("terminal value, Gordon", "tv", "C", "tv_gordon"),
    ("terminal value, exit multiple", "tv", "D", "tv_exit"),
    ("enterprise value, Gordon", "ev", "C", "ev_gordon"),
    ("enterprise value, exit multiple", "ev", "D", "ev_exit"),
    ("implied exit multiple", "implied_mult", "C", "implied_exit_multiple"),
    ("implied growth", "implied_g", "D", "implied_growth"),
]


@dataclass
class Comparison:
    name: str
    max_abs_diff: float
    worst: str  # the year or cell where the gap is largest


@dataclass
class Verification:
    scenario: str
    comparisons: list[Comparison] = field(default_factory=list)
    flags: dict[str, list[float]] = field(default_factory=dict)
    error_cells: list[tuple[str, str, str]] = field(default_factory=list)
    summary: dict[str, float] = field(default_factory=dict)

    @property
    def checks_clean(self) -> bool:
        return all(v == 0 for flags in self.flags.values() for v in flags)

    @property
    def worst_diff(self) -> float:
        return max((c.max_abs_diff for c in self.comparisons), default=0.0)

    @property
    def matches_reference(self) -> bool:
        return self.worst_diff <= TOLERANCE and not self.error_cells

    @property
    def ok(self) -> bool:
        return self.checks_clean and self.matches_reference


def check_flags(values: Values) -> dict[str, list[float]]:
    """The 0/1 flags on the Checks sheet, one list of eight periods per check.

    A flag that evaluates to an error counts as raised: a broken model must not look clean.
    """
    flags: dict[str, list[float]] = {}
    for key in CHECK_KEYS:
        row = ROWS[("Checks", key)]
        flags[key] = []
        for letter in YEAR_LETTERS:
            try:
                flags[key].append(values.num("Checks", f"{letter}{row}"))
            except TypeError:
                flags[key].append(1.0)
    return flags


def _ratio_tolerance(name: str) -> float:
    return 1e-6 if "multiple" in name or "growth" in name else TOLERANCE


def compare(values: Values, ref: ReferenceResult) -> list[Comparison]:
    out: list[Comparison] = []
    for label, sheet, key, ref_key, years in LINES:
        row = ROWS[(sheet, key)]
        worst, where = 0.0, ""
        for year in years:
            letter = YEAR_LETTERS[YEARS.index(year)]
            diff = abs(values.num(sheet, f"{letter}{row}") - ref.line(ref_key, year))
            if diff >= worst:
                worst, where = diff, str(year)
        out.append(Comparison(label, worst, where))
    for label, key, col, ref_key in SCALARS:
        diff = abs(values.num("DCF", f"{col}{ROWS[('DCF', key)]}") - ref.dcf[ref_key])
        out.append(Comparison(label, diff, f"DCF!{col}{ROWS[('DCF', key)]}"))
    worst, where = 0.0, ""
    for i in range(GRID_SIZE):
        for j, letter in enumerate(GRID_LETTERS):
            address = f"{letter}{GRID_FIRST_ROW + i}"
            diff = abs(values.num("Sensitivity", address) - ref.grid[i][j])
            if diff >= worst:
                worst, where = diff, f"Sensitivity!{address}"
    out.append(Comparison("sensitivity grid", worst, where))
    return out


def summarise(values: Values, ref: ReferenceResult) -> dict[str, float]:
    last = LAST_YEAR_LETTER
    return {
        "revenue 2030": values.num("IS", f"{last}{ROWS[('IS', 'revenue')]}"),
        "EBITDA 2030": values.num("IS", f"{last}{ROWS[('IS', 'ebitda')]}"),
        "net income 2030": values.num("IS", f"{last}{ROWS[('IS', 'ni')]}"),
        "ending cash 2030": values.num("CF", f"{last}{ROWS[('CF', 'end_cash')]}"),
        "total debt 2030": values.num("Debt", f"{last}{ROWS[('Debt', 'total')]}"),
        "enterprise value": values.num("DCF", f"C{ROWS[('DCF', 'ev')]}"),
        "terminal value share of EV": values.num("DCF", f"C{ROWS[('DCF', 'tv_share')]}"),
        "enterprise value, exit multiple": values.num("DCF", f"D{ROWS[('DCF', 'ev')]}"),
    }


def verify_workbook(path: str | Path, assumptions: Assumptions) -> list[Verification]:
    """Recalculate under every scenario and compare with the Python reference."""
    recalc = Recalculator(path)
    results = []
    for number, scenario in enumerate(SCENARIOS, start=1):
        values = recalc.run(scenario=number)
        ref = compute(assumptions, scenario)
        result = Verification(scenario)
        result.comparisons = compare(values, ref)
        result.flags = check_flags(values)
        result.error_cells = values.errors()
        result.summary = summarise(values, ref)
        results.append(result)
    return results
