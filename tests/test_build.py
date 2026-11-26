from __future__ import annotations

from openpyxl import load_workbook

from tiedout.builder import build
from tiedout.layout import ROWS, SHEET_ORDER
from tiedout.lint import FUNCTION_WHITELIST, function_names


def test_workbook_has_the_required_sheets_in_order(model_path):
    assert load_workbook(model_path).sheetnames == [
        "Inputs",
        "Revenue",
        "IS",
        "BS",
        "CF",
        "PPE",
        "NWC",
        "Debt",
        "Tax",
        "DCF",
        "Sensitivity",
        "Checks",
    ]
    assert tuple(load_workbook(model_path).sheetnames) == SHEET_ORDER


def test_revenue_has_three_segments_built_as_volume_times_price(model_path):
    ws = load_workbook(model_path)["Revenue"]
    labels = [c.value for c in ws["A"] if c.value]
    assert {"Food", "Personal care", "Pharma packaging"} <= set(labels)
    formula = ws[f"F{ROWS[('Revenue', 'rev_food')]}"].value
    assert formula == (
        f"=F{ROWS[('Revenue', 'vol_food')]}*F{ROWS[('Revenue', 'price_food')]}*Inputs!$C$"
        f"{ROWS[('Inputs', 'unit_scale')]}"
    )


def test_only_the_inputs_sheet_holds_numeric_constants(model_path):
    wb = load_workbook(model_path)
    for ws in wb.worksheets:
        if ws.title == "Inputs":
            continue
        for row in ws.iter_rows():
            for cell in row:
                assert not isinstance(cell.value, int | float), (ws.title, cell.coordinate)


def test_scenario_is_chosen_by_one_cell_through_index(model_path):
    ws = load_workbook(model_path)["Inputs"]
    live = ws[f"F{ROWS[('Inputs', 'gm')]}"].value
    assert live.startswith("=INDEX(") and live.endswith(f",$C${ROWS[('Inputs', 'scenario')]})")
    selectors = [
        c.coordinate
        for row in ws.iter_rows()
        for c in row
        if isinstance(c.value, str) and f"$C${ROWS[('Inputs', 'scenario')]}" in c.value
    ]
    assert len(selectors) > 10  # every live driver row reads the same single cell


def test_every_formula_uses_only_whitelisted_functions(model_path):
    used = set()
    for ws in load_workbook(model_path).worksheets:
        for row in ws.iter_rows():
            for cell in row:
                if isinstance(cell.value, str) and cell.value.startswith("="):
                    used.update(function_names(cell.value))
    assert used and used <= FUNCTION_WHITELIST
    assert "OFFSET" not in used and "INDIRECT" not in used and "TABLE" not in used


def test_two_builds_are_identical_cell_by_cell(model_path, tmp_path):
    second = build(tmp_path / "second.xlsx")
    a, b = load_workbook(model_path), load_workbook(second)
    assert a.sheetnames == b.sheetnames
    for name in a.sheetnames:
        wa, wb_ = a[name], b[name]
        assert wa.dimensions == wb_.dimensions
        for row in wa.iter_rows():
            for cell in row:
                assert cell.value == wb_[cell.coordinate].value, (name, cell.coordinate)


def test_checks_sheet_has_a_flag_row_per_check_and_a_total(model_path):
    ws = load_workbook(model_path)["Checks"]
    assert ws["K4"].value == "Total"
    first = ROWS[("Checks", "bs_balance")]
    assert ws[f"C{first}"].value.startswith("=IF(ABS(")
    assert ws[f"K{first}"].value == f"=SUM(C{first}:J{first})"
    assert ws[f"C{ROWS[('Checks', 'flags')]}"].value.startswith("=SUM(")
