from __future__ import annotations

import pytest

from tiedout.layout import GRID_FIRST_ROW, GRID_LETTERS, GRID_SIZE, ROWS


def grid(values) -> list[list[float]]:
    return [
        [values.num("Sensitivity", f"{c}{GRID_FIRST_ROW + i}") for c in GRID_LETTERS]
        for i in range(GRID_SIZE)
    ]


def dcf(values, key: str, col: str = "C") -> float:
    return values.num("DCF", f"{col}{ROWS[('DCF', key)]}")


def test_grid_centre_equals_the_base_case_ev(scenario_values):
    for values in scenario_values.values():
        assert grid(values)[2][2] == pytest.approx(dcf(values, "ev"), abs=1)


def test_ev_falls_with_wacc_and_rises_with_growth_in_every_row_and_column(scenario_values):
    for values in scenario_values.values():
        g = grid(values)
        for i in range(GRID_SIZE):
            row = g[i]
            col = [g[k][i] for k in range(GRID_SIZE)]
            assert all(a < b for a, b in zip(row, row[1:], strict=False)), "EV must rise with g"
            assert all(a > b for a, b in zip(col, col[1:], strict=False)), "EV must fall with WACC"


def test_grid_axes_step_around_the_base_inputs(base):
    waccs = [base.num("Sensitivity", f"B{GRID_FIRST_ROW + i}") for i in range(GRID_SIZE)]
    growth = [base.num("Sensitivity", f"{c}{GRID_FIRST_ROW - 1}") for c in GRID_LETTERS]
    assert waccs == pytest.approx([0.08, 0.085, 0.09, 0.095, 0.10])
    assert growth == pytest.approx([0.01, 0.015, 0.02, 0.025, 0.03])


@pytest.mark.parametrize("scenario", [1, 2])
def test_mid_year_on_is_off_times_one_plus_wacc_to_the_half(recalc, scenario):
    on, off = recalc.run(scenario, mid_year=1), recalc.run(scenario, mid_year=0)
    wacc = dcf(on, "wacc")
    assert dcf(on, "pv_explicit") == pytest.approx(
        dcf(off, "pv_explicit") * (1 + wacc) ** 0.5, abs=1
    )
    assert dcf(on, "mid") == 1 and dcf(off, "mid") == 0


def test_implied_exit_multiple_is_gordon_tv_over_final_year_ebitda(base):
    # Hand calculation: TV = 22,445,562.31 x 1.02 / (0.09 - 0.02); EBITDA 2030 = 48,658,574.27.
    tv = 22_445_562.31 * 1.02 / 0.07
    assert dcf(base, "tv") == pytest.approx(tv, abs=1)
    assert dcf(base, "implied_mult") == pytest.approx(tv / 48_658_574.27, abs=1e-6)
    assert dcf(base, "implied_mult") == pytest.approx(6.7216, abs=1e-4)


def test_exit_multiple_tv_and_implied_growth_are_consistent(base):
    tv_exit = dcf(base, "tv", "D")
    assert tv_exit == pytest.approx(8.0 * 48_658_574.27, abs=1)
    g = dcf(base, "implied_g", "D")
    ufcf = dcf(base, "ufcf_final")
    # Plugging the implied growth back into the Gordon formula returns the exit-multiple TV.
    assert ufcf * (1 + g) / (0.09 - g) == pytest.approx(tv_exit, rel=1e-9)
    assert dcf(base, "implied_mult", "D") == pytest.approx(8.0)


def test_ufcf_is_nopat_plus_da_less_capex_and_nwc(base):
    col = "H"  # 2028
    parts = {
        k: base.num("DCF", f"{col}{ROWS[('DCF', k)]}")
        for k in ("ebit", "rate", "da", "capex", "dnwc")
    }
    expected = parts["ebit"] * (1 - parts["rate"]) + parts["da"] - parts["capex"] - parts["dnwc"]
    assert base.num("DCF", f"{col}{ROWS[('DCF', 'ufcf')]}") == pytest.approx(expected, abs=0.01)


def test_terminal_value_share_and_equity_bridge(base):
    share = dcf(base, "tv_share")
    assert share == pytest.approx(dcf(base, "tv_pv") / dcf(base, "ev"))
    assert 0.70 < share < 0.78
    assert dcf(base, "equity") == pytest.approx(dcf(base, "ev") - 84_419_759.35, abs=1)
