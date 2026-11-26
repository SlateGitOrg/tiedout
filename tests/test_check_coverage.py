"""The checks the eight catalogue mutations never trigger still have to be able to fire."""

from __future__ import annotations

import pytest
from openpyxl import load_workbook

from tiedout.layout import ROWS
from tiedout.recalc import Recalculator
from tiedout.verify import check_flags


def r(sheet: str, key: str) -> int:
    return ROWS[(sheet, key)]


def drop_dividends_from_retained_earnings(wb):
    ws = wb["BS"]
    for col, prev in zip("FGHIJ", "EFGHI", strict=True):
        ws[f"{col}{r('BS', 're')}"] = f"={prev}{r('BS', 're')}+IS!{col}{r('IS', 'ni')}"


def revolver_opening_two_years_back(wb):
    wb["Debt"][f"H{r('Debt', 'rv_open')}"] = f"=F{r('Debt', 'rv_close')}"


def revolver_interest_at_term_rate(wb):
    ws = wb["Debt"]
    for col in "FGHIJ":
        ws[f"{col}{r('Debt', 'rv_int')}"] = (
            f"={col}{r('Debt', 'rv_open')}*{col}{r('Debt', 'tl_rate')}"
        )


def tax_at_thirty_percent(wb):
    ws = wb["Tax"]
    for col in "FGHIJ":
        ws[f"{col}{r('Tax', 'tax')}"] = f"=MAX(0,{col}{r('Tax', 'ebt')})*0.3"


def uncapped_revolver_with_small_limit(wb):
    ws = wb["Debt"]
    for col in "FGHIJ":
        opening, floor, pre = (r("Debt", k) for k in ("rv_open", "min_cash", "cash_pre"))
        ws[f"{col}{r('Debt', 'rv_delta')}"] = f"=MAX(-{col}{opening},{col}{floor}-{col}{pre})"
        wb["Inputs"][f"{col}{r('Inputs', 'rv_limit')}"] = 5_000_000


CASES = [
    ("re_roll", drop_dividends_from_retained_earnings),
    ("rv_roll", revolver_opening_two_years_back),
    ("rv_rate", revolver_interest_at_term_rate),
    ("tax_eff", tax_at_thirty_percent),
    ("rv_limit", uncapped_revolver_with_small_limit),
]


@pytest.mark.parametrize(("check", "mutate"), CASES, ids=[c for c, _ in CASES])
def test_check_fires_on_the_error_it_guards(check, mutate, model_path, tmp_path):
    wb = load_workbook(model_path)
    mutate(wb)
    path = tmp_path / f"{check}.xlsx"
    wb.save(path)
    flags = check_flags(Recalculator(path).run(scenario=1))
    assert sum(flags[check]) > 0
