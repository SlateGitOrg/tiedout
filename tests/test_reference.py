from __future__ import annotations

import pytest

from tiedout.assumptions import SEGMENTS, YEARS
from tiedout.reference import compute


@pytest.fixture(scope="module", params=["base", "downside"])
def ref(request, assumptions):
    return compute(assumptions, request.param)


def test_2023_revenue_from_volume_times_price(assumptions):
    expected = 0.0
    for seg in SEGMENTS:
        s = assumptions.segments[seg]
        vol = s.volume_millions * (1 + assumptions.volume_growth[seg].hist[0])
        price = s.price * (1 + assumptions.price_growth[seg].hist[0])
        expected += vol * price * 1e6
    assert compute(assumptions, "base").line("revenue", 2023) == pytest.approx(expected)


def test_balance_sheet_balances_in_every_year(ref, assumptions):
    o = assumptions.opening
    common = o.common_equity
    for i, _ in enumerate(YEARS):
        assets = ref.lines["cash"][i] + ref.lines["ar"][i] + ref.lines["inventory"][i]
        assets += ref.lines["ppe"][i]
        claims = ref.lines["ap"][i] + ref.lines["total_debt"][i] + common
        claims += ref.lines["retained_earnings"][i]
        assert assets == pytest.approx(claims, abs=0.01)


def test_base_case_known_answers(assumptions):
    base = compute(assumptions, "base")
    assert base.line("revenue", 2030) == pytest.approx(308_656_802.51, abs=1)
    assert base.line("ebitda", 2030) == pytest.approx(48_658_574.27, abs=1)
    assert base.line("net_income", 2030) == pytest.approx(21_033_797.06, abs=1)
    assert base.dcf["ev_gordon"] == pytest.approx(287_966_071.90, abs=1)
    assert base.dcf["tv_share_gordon"] == pytest.approx(0.7382, abs=1e-4)


def test_base_forecast_growth_is_4_to_7_percent_with_positive_ebt(assumptions):
    base = compute(assumptions, "base")
    rev = base.lines["revenue"]
    for i in range(3, 8):
        assert 0.04 <= rev[i] / rev[i - 1] - 1 <= 0.07
    assert all(v > 0 for v in base.lines["ebt"])


def test_history_gross_margin_is_about_22_percent(assumptions):
    base = compute(assumptions, "base")
    for year in (2023, 2024, 2025):
        margin = base.line("gross_profit", year) / base.line("revenue", year)
        assert 0.215 <= margin <= 0.225


def test_downside_2027_loses_money_pays_no_tax_and_draws_the_revolver(assumptions):
    down = compute(assumptions, "downside")
    assert down.line("ebt", 2027) == pytest.approx(-1_793_206.22, abs=1)
    assert down.line("tax", 2027) == 0.0
    assert down.line("revolver_draw", 2027) == pytest.approx(3_143_478.23, abs=1)
    assert down.line("revolver", 2027) > down.line("revolver", 2026)


def test_downside_never_breaches_revolver_limit_or_minimum_cash(assumptions):
    down = compute(assumptions, "downside")
    assert max(down.lines["revolver"]) < 35_000_000
    for cash, floor in zip(down.lines["cash"], assumptions.debt.minimum_cash.values(), strict=True):
        assert cash >= floor - 0.01


def test_interest_accrues_on_opening_balances(ref, assumptions):
    rates = assumptions.debt.term_loan_rate.values()
    for i in range(len(YEARS)):
        assert ref.lines["term_loan_interest"][i] == pytest.approx(
            ref.lines["term_loan_open"][i] * rates[i]
        )


def test_implied_exit_multiple_matches_hand_calculation(assumptions):
    base = compute(assumptions, "base")
    tv = 22_445_562.31 * 1.02 / (0.09 - 0.02)
    assert base.dcf["tv_gordon"] == pytest.approx(tv, rel=1e-9)
    assert base.dcf["implied_exit_multiple"] == pytest.approx(tv / 48_658_574.27, abs=1e-6)
    assert base.dcf["implied_exit_multiple"] == pytest.approx(6.7216, abs=1e-4)


def test_mid_year_off_discounts_one_half_year_more(assumptions):
    on, off = compute(assumptions, "base", True), compute(assumptions, "base", False)
    assert on.dcf["pv_explicit"] == pytest.approx(off.dcf["pv_explicit"] * 1.09**0.5, abs=1)
