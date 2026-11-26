from __future__ import annotations

import pytest

from tiedout.assumptions import YEARS
from tiedout.layout import CHECK_KEYS, ROWS, YEAR_LETTERS
from tiedout.reference import compute
from tiedout.verify import check_flags, compare, summarise, verify_workbook


@pytest.mark.parametrize("scenario", ["base", "downside"])
def test_clean_model_raises_no_flag_in_any_period(scenario_values, scenario):
    flags = check_flags(scenario_values[scenario])
    assert set(flags) == set(CHECK_KEYS) and len(CHECK_KEYS) == 12
    for key, row in flags.items():
        assert len(row) == len(YEARS) == 8
        assert all(v == 0 for v in row), key


@pytest.mark.parametrize("scenario", ["base", "downside"])
def test_recalculated_statements_equal_the_reference_within_one_dollar(
    scenario_values, assumptions, scenario
):
    ref = compute(assumptions, scenario)
    comparisons = {c.name: c for c in compare(scenario_values[scenario], ref)}
    for name in (
        "revenue",
        "EBITDA",
        "net income",
        "ending cash",
        "total debt",
        "unlevered FCF",
        "enterprise value, Gordon",
        "enterprise value, exit multiple",
    ):
        assert comparisons[name].max_abs_diff <= 1.0, name


@pytest.mark.parametrize("scenario", ["base", "downside"])
def test_no_cell_evaluates_to_an_excel_error(scenario_values, scenario):
    values = scenario_values[scenario]
    assert values.errors() == []
    assert len(list(values.items())) > 1500


def test_checks_sheet_total_is_zero_on_the_clean_model(scenario_values):
    for values in scenario_values.values():
        assert values.num("Checks", f"K{ROWS[('Checks', 'flags')]}") == 0


def test_scenario_cell_switches_the_model(base, downside):
    row = ROWS[("IS", "ebt")]
    assert base.num("IS", f"G{row}") > 15_000_000
    assert downside.num("IS", f"G{row}") == pytest.approx(-1_793_206.22, abs=1)
    assert base.get("Inputs", f"C{ROWS[('Inputs', 'scenario_name')]}") == "base"
    assert downside.get("Inputs", f"C{ROWS[('Inputs', 'scenario_name')]}") == "downside"


def test_downside_2027_workbook_pays_no_tax_and_draws_the_revolver(downside):
    assert downside.num("Tax", f"G{ROWS[('Tax', 'tax')]}") == 0
    assert downside.num("Debt", f"G{ROWS[('Debt', 'rv_delta')]}") == pytest.approx(
        3_143_478.23, abs=1
    )


def test_verify_workbook_reports_pass_for_both_scenarios(model_path, assumptions):
    results = verify_workbook(model_path, assumptions)
    assert [r.scenario for r in results] == ["base", "downside"]
    assert all(r.ok for r in results)
    base = results[0].summary
    assert base["revenue 2030"] == pytest.approx(308_656_802.51, abs=1)
    assert 0.70 < base["terminal value share of EV"] < 0.78


def test_summary_reports_headline_figures(base, assumptions):
    summary = summarise(base, compute(assumptions, "base"))
    assert summary["ending cash 2030"] == pytest.approx(12_000_000, abs=0.01)
    assert summary["enterprise value"] == pytest.approx(287_966_071.90, abs=1)


def test_balance_sheet_in_the_workbook_ties_every_year(base):
    for letter in YEAR_LETTERS:
        assets = base.num("BS", f"{letter}{ROWS[('BS', 'assets')]}")
        le = base.num("BS", f"{letter}{ROWS[('BS', 'le')]}")
        assert assets == pytest.approx(le, abs=0.01)
