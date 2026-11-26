from __future__ import annotations

import pytest
from openpyxl import load_workbook

from tiedout.layout import CHECK_KEYS, ROWS
from tiedout.mutations import (
    CATALOGUE,
    LINT,
    Context,
    KillMatrix,
    Mutation,
    apply_mutation,
    format_kill_matrix,
    run_mutation_tests,
)

# The catching checks for every mutation, per scenario. "lint" is the static linter.
# M3 and M6 also trip the cash minimum or PP&E roll because a wrong depreciation or capex line
# changes the cash the revolver sweep sees; the table pins the observed, explained behaviour.
EXPECTED = {
    "M1": {"base": {"bs_balance"}, "downside": {"bs_balance"}},
    "M2": {"base": {"cash_tie", "min_cash"}, "downside": {"cash_tie", "min_cash"}},
    "M3": {
        "base": {"bs_balance", "ppe_roll", LINT},
        "downside": {"bs_balance", "ppe_roll", LINT},
    },
    "M4": {"base": {"tl_rate"}, "downside": {"tl_rate"}},
    "M5": {"base": {LINT}, "downside": {LINT}},
    "M6": {
        "base": {"bs_balance", "ppe_roll", "min_cash"},
        "downside": {"bs_balance", "ppe_roll", "min_cash"},
    },
    "M7": {"base": set(), "downside": {"tax_nonneg"}},
    "M8": {"base": {"bs_balance", "tl_roll"}, "downside": {"bs_balance", "tl_roll"}},
}


def test_catalogue_has_eight_mutations():
    assert [m.id for m in CATALOGUE] == [f"M{i}" for i in range(1, 9)]


def test_clean_model_trips_nothing(kill_matrix):
    assert kill_matrix.clean_flags == {"base": 0, "downside": 0}
    assert kill_matrix.clean_findings == []
    assert kill_matrix.clean


def test_kill_rate_is_eight_of_eight(kill_matrix):
    assert kill_matrix.survivors == []
    assert all(r.killed for r in kill_matrix.results)
    assert kill_matrix.ok


@pytest.mark.parametrize("mutation_id", list(EXPECTED))
def test_each_mutation_is_caught_by_the_expected_checks(kill_matrix, mutation_id):
    result = kill_matrix.result(mutation_id)
    for scenario, expected in EXPECTED[mutation_id].items():
        assert result.catchers(scenario) == expected, (mutation_id, scenario)


def test_m2_is_hidden_from_the_balance_check_but_caught_by_the_cash_tie(kill_matrix):
    m2 = kill_matrix.result("M2")
    for scenario in ("base", "downside"):
        assert "bs_balance" not in m2.catchers(scenario)
        assert "cash_tie" in m2.catchers(scenario)
    # The unplugged sign flip on its own is what the balance check does see.
    assert "bs_balance" in kill_matrix.result("M1").catchers("base")


def test_m5_pasted_value_is_caught_only_by_the_linter(kill_matrix):
    m5 = kill_matrix.result("M5")
    for scenario in ("base", "downside"):
        assert m5.catchers(scenario) == {LINT}
    assert [(f.sheet, f.cell, f.rule) for f in m5.findings] == [
        ("Revenue", f"G{ROWS[('Revenue', 'total')]}", "hardcode")
    ]


def test_m7_tax_floor_removal_is_invisible_in_base_and_caught_in_downside(kill_matrix):
    m7 = kill_matrix.result("M7")
    assert m7.catchers("base") == set()
    assert m7.catchers("downside") == {"tax_nonneg"}
    assert m7.findings == []


def test_every_check_column_catches_something(kill_matrix):
    seen = set()
    for r in kill_matrix.results:
        for scenario in r.caught:
            seen |= r.catchers(scenario)
    never = set(CHECK_KEYS) - seen
    # These five guard errors the eight mutations do not make; test_check_coverage.py shows each
    # one can fire, and the clean-model test shows they stay quiet otherwise.
    assert never == {"re_roll", "rv_roll", "rv_rate", "tax_eff", "rv_limit"}


def test_apply_mutation_edits_only_the_intended_cells(tmp_path, model_path, assumptions):
    m3 = next(m for m in CATALOGUE if m.id == "M3")
    target = apply_mutation(model_path, m3, tmp_path / "m3.xlsx", Context(assumptions))
    before, after = load_workbook(model_path), load_workbook(target)
    changed = {
        (ws.title, c.coordinate)
        for ws in before.worksheets
        for row in ws.iter_rows()
        for c in row
        if c.value != after[ws.title][c.coordinate].value
    }
    row = ROWS[("IS", "da")]
    assert changed == {("IS", f"{col}{row}") for col in "FGHIJ"}
    assert after["IS"][f"F{row}"].value == pytest.approx(10_000_000, rel=0.2)
    assert after["IS"][f"F{row}"].value == after["IS"][f"J{row}"].value


def test_kill_matrix_prints_one_row_per_mutation_and_scenario(kill_matrix):
    text = format_kill_matrix(kill_matrix)
    lines = text.splitlines()
    assert lines[0].split()[:2] == ["mutation", "scenario"]
    body = [ln for ln in lines[1:17]]
    assert len(body) == 16
    m7_down = next(ln for ln in body if ln.startswith("M7") and "downside" in ln)
    assert m7_down.split()[-1] == "yes"
    assert next(ln for ln in body if ln.startswith("M7") and " base " in ln).split()[-1] == "no"
    assert "C9  Tax >= 0" in text


def _noop() -> Mutation:
    return Mutation("N0", "Changes nothing", lambda wb, ctx: None)


def test_a_surviving_mutant_makes_the_matrix_not_ok(assumptions):
    matrix = run_mutation_tests(assumptions, mutations=(_noop(),))
    assert matrix.clean
    assert [m.id for m in matrix.survivors] == ["N0"]
    assert matrix.ok is False


def test_a_clean_model_that_trips_a_check_makes_the_matrix_not_ok():
    matrix = KillMatrix(results=[], clean_flags={"base": 1, "downside": 0}, clean_findings=[])
    assert not matrix.clean and not matrix.ok
    matrix = KillMatrix(results=[], clean_flags={"base": 0, "downside": 0}, clean_findings=[])
    assert matrix.ok


def test_the_matrix_is_built_from_the_given_assumptions_not_the_default(assumptions, tmp_path):
    custom = assumptions.model_copy(
        update={"dcf": assumptions.dcf.model_copy(update={"wacc": 0.10})}
    )
    m3 = next(m for m in CATALOGUE if m.id == "M3")
    run_mutation_tests(custom, keep_dir=tmp_path, mutations=(m3,))
    wacc_row = ROWS[("Inputs", "wacc")]
    for name in ("clean.xlsx", "M3.xlsx"):
        assert load_workbook(tmp_path / name)["Inputs"][f"C{wacc_row}"].value == 0.10
