"""Model assumptions: a pydantic schema and the YAML loader.

Every time series carries three historical values (2023-2025) and five forecast values
(2026-2030). Drivers that differ between the two scenarios carry one forecast list per
scenario and share the historical values.
"""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, field_validator, model_validator

SEGMENTS: tuple[str, ...] = ("food", "personal_care", "pharma")
SEGMENT_LABELS = {"food": "Food", "personal_care": "Personal care", "pharma": "Pharma packaging"}
SCENARIOS: tuple[str, ...] = ("base", "downside")
HIST_YEARS: tuple[int, ...] = (2023, 2024, 2025)
FCST_YEARS: tuple[int, ...] = (2026, 2027, 2028, 2029, 2030)
YEARS: tuple[int, ...] = HIST_YEARS + FCST_YEARS
BASE_YEAR = 2022
N_HIST = len(HIST_YEARS)
N_FCST = len(FCST_YEARS)

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "assumptions" / "base.yaml"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _check_len(values: list[float], n: int, what: str) -> list[float]:
    if len(values) != n:
        raise ValueError(f"{what} needs {n} values, got {len(values)}")
    return values


class Series(_Strict):
    """One value per year, the same in both scenarios."""

    hist: list[float]
    fcst: list[float]

    @field_validator("hist")
    @classmethod
    def _hist_len(cls, v: list[float]) -> list[float]:
        return _check_len(v, N_HIST, "hist")

    @field_validator("fcst")
    @classmethod
    def _fcst_len(cls, v: list[float]) -> list[float]:
        return _check_len(v, N_FCST, "fcst")

    def values(self) -> list[float]:
        return [*self.hist, *self.fcst]


class ScenarioSeries(_Strict):
    """Historical values shared, one forecast list per scenario."""

    hist: list[float]
    base: list[float]
    downside: list[float]

    @field_validator("hist")
    @classmethod
    def _hist_len(cls, v: list[float]) -> list[float]:
        return _check_len(v, N_HIST, "hist")

    @field_validator("base", "downside")
    @classmethod
    def _fcst_len(cls, v: list[float]) -> list[float]:
        return _check_len(v, N_FCST, "forecast")

    def values(self, scenario: str) -> list[float]:
        if scenario not in SCENARIOS:
            raise KeyError(scenario)
        return [*self.hist, *getattr(self, scenario)]


class SegmentOpening(_Strict):
    volume_millions: float
    price: float


class OpeningBalanceSheet(_Strict):
    """Closing balance sheet at the end of 2022, the only balance sheet that is typed in."""

    cash: float
    accounts_receivable: float
    inventory: float
    net_ppe: float
    accounts_payable: float
    revolver: float
    term_loan: float
    common_equity: float
    retained_earnings: float

    @model_validator(mode="after")
    def _balanced(self) -> OpeningBalanceSheet:
        assets = self.cash + self.accounts_receivable + self.inventory + self.net_ppe
        claims = (
            self.accounts_payable
            + self.revolver
            + self.term_loan
            + self.common_equity
            + self.retained_earnings
        )
        if abs(assets - claims) > 0.01:
            raise ValueError(f"opening balance sheet is off by {assets - claims:.2f}")
        return self


class PPE(_Strict):
    useful_life_years: int
    existing_remaining_life_years: int

    @field_validator("useful_life_years", "existing_remaining_life_years")
    @classmethod
    def _positive(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("lives must be positive")
        return v


class Debt(_Strict):
    term_loan_rate: Series
    term_loan_amortisation: Series
    revolver_rate: Series
    revolver_limit: Series
    minimum_cash: Series


class DCF(_Strict):
    wacc: float
    terminal_growth: float
    exit_multiple: float
    mid_year: bool
    wacc_step: float
    growth_step: float

    @model_validator(mode="after")
    def _sane(self) -> DCF:
        if self.wacc <= self.terminal_growth + 2 * max(self.wacc_step, self.growth_step):
            raise ValueError("wacc must exceed terminal growth by more than the grid span")
        return self


class Assumptions(_Strict):
    company: str
    seed: int
    unit_scale: float
    days_in_year: int
    tolerance: float
    rate_tolerance: float
    segments: dict[str, SegmentOpening]
    opening: OpeningBalanceSheet
    volume_growth: dict[str, ScenarioSeries]
    price_growth: dict[str, Series]
    gross_margin: ScenarioSeries
    sga_fixed_opening: float
    sga_fixed_growth: Series
    sga_variable_pct: Series
    dso: Series
    dio: Series
    dpo: Series
    capex_pct_revenue: Series
    tax_rate: Series
    dividend_payout: Series
    ppe: PPE
    debt: Debt
    dcf: DCF

    @field_validator("segments", "volume_growth", "price_growth")
    @classmethod
    def _segment_keys(cls, v: dict) -> dict:
        if tuple(v) != SEGMENTS:
            raise ValueError(f"segments must be exactly {list(SEGMENTS)} in that order")
        return v

    @model_validator(mode="after")
    def _tax_is_a_fraction(self) -> Assumptions:
        if not 0 < self.tax_rate.fcst[0] < 1:
            raise ValueError("tax rate must be a fraction")
        return self


def load_assumptions(path: str | Path | None = None) -> Assumptions:
    """Read and validate an assumptions YAML file (default: assumptions/base.yaml)."""
    target = Path(path) if path else DEFAULT_PATH
    with open(target, encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)
    return Assumptions.model_validate(raw)
