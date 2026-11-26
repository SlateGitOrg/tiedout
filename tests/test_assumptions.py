from __future__ import annotations

import copy

import pytest
import yaml
from pydantic import ValidationError

from tiedout.assumptions import DEFAULT_PATH, SEGMENTS, YEARS, Assumptions, load_assumptions
from tiedout.history import generate_assumptions


def raw() -> dict:
    return copy.deepcopy(yaml.safe_load(DEFAULT_PATH.read_text()))


def test_loads_three_historical_and_five_forecast_years(assumptions):
    assert YEARS == tuple(range(2023, 2031))
    assert len(assumptions.dso.hist) == 3 and len(assumptions.dso.fcst) == 5
    assert len(assumptions.gross_margin.values("base")) == 8
    assert tuple(assumptions.segments) == SEGMENTS


def test_committed_yaml_is_what_the_seeded_generator_produces(assumptions):
    regenerated = Assumptions.model_validate(generate_assumptions(assumptions.seed))
    assert regenerated == assumptions


def test_generator_is_deterministic_and_seed_sensitive():
    assert generate_assumptions(7) == generate_assumptions(7)
    assert generate_assumptions(7) != generate_assumptions(8)


def test_opening_balance_sheet_balances_to_the_cent(assumptions):
    o = assumptions.opening
    assets = o.cash + o.accounts_receivable + o.inventory + o.net_ppe
    claims = o.accounts_payable + o.revolver + o.term_loan + o.common_equity + o.retained_earnings
    assert assets == pytest.approx(claims, abs=0.01)


def test_unbalanced_opening_sheet_is_rejected():
    data = raw()
    data["opening"]["cash"] += 5
    with pytest.raises(ValidationError, match="off by"):
        Assumptions.model_validate(data)


def test_wrong_series_length_is_rejected():
    data = raw()
    data["dso"]["hist"] = [45.0, 45.0]
    with pytest.raises(ValidationError, match="needs 3 values"):
        Assumptions.model_validate(data)


def test_unknown_field_is_rejected():
    data = raw()
    data["surprise"] = 1
    with pytest.raises(ValidationError):
        Assumptions.model_validate(data)


def test_downside_shock_is_volume_minus_18_percent_and_margin_minus_5_points(assumptions):
    for seg in SEGMENTS:
        assert assumptions.volume_growth[seg].values("downside")[4] == pytest.approx(-0.18)
    base = assumptions.gross_margin.values("base")
    down = assumptions.gross_margin.values("downside")
    assert base[4] - down[4] == pytest.approx(0.05)
    assert down[3] == base[3]  # nothing changes before 2027


def test_grid_must_stay_inside_wacc_above_growth():
    data = raw()
    data["dcf"]["terminal_growth"] = 0.085
    with pytest.raises(ValidationError, match="wacc must exceed"):
        Assumptions.model_validate(data)


def test_load_accepts_an_explicit_path(tmp_path):
    target = tmp_path / "copy.yaml"
    target.write_text(DEFAULT_PATH.read_text())
    assert load_assumptions(target).seed == load_assumptions().seed
