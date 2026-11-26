from __future__ import annotations

from pathlib import Path

import formulas
import pytest
from openpyxl import Workbook

from tiedout.lint import FUNCTION_WHITELIST, Finding, function_names, lint_workbook, to_r1c1

ROOT = Path(__file__).resolve().parents[1]


def save(tmp_path, fill) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "S"
    fill(ws)
    path = tmp_path / "w.xlsx"
    wb.save(path)
    return path


def test_broken_example_returns_exactly_the_three_planted_findings():
    findings = lint_workbook(ROOT / "examples" / "broken_model.xlsx")
    assert [f.as_tuple() for f in findings] == [
        ("Forecast", "E5", "hardcode"),
        ("Forecast", "D7", "inconsistent"),
        ("Forecast", "B19", "empty-ref"),
    ]


def test_clean_model_has_zero_findings(model_path):
    assert lint_workbook(model_path) == []


def test_to_r1c1_makes_copied_formulas_equal_and_keeps_absolute_anchors():
    assert to_r1c1("=B2*C3+$A$1", 2, 3) == to_r1c1("=C2*D3+$A$1", 2, 4)
    assert to_r1c1("=B2", 2, 3) != to_r1c1("=B3", 2, 3)
    assert to_r1c1("=Inputs!$C$5+Inputs!D6", 6, 4) == "=Inputs!R5C3+Inputs!R[0]C[0]"


def test_hardcode_inside_a_formula_run_is_flagged_but_a_constant_row_is_not(tmp_path):
    def fill(ws):
        ws["H1"] = 5
        ws["B1"] = "=$H$1+1"
        for col, prev in zip("CDEF", "BCDE", strict=True):
            ws[f"{col}1"] = f"={prev}1+1"
        ws["D1"] = 99  # typed over a formula
        for col in "ABCDE":
            ws[f"{col}3"] = 7  # a row of inputs is fine

    findings = lint_workbook(save(tmp_path, fill))
    assert [f.as_tuple() for f in findings] == [("S", "D1", "hardcode")]


def test_constant_separated_by_a_text_cell_is_not_part_of_the_formula_block(tmp_path):
    def fill(ws):
        ws["A1"] = 3
        ws["B1"] = "note"
        ws["C1"] = "=A1*2"
        ws["D1"] = "=C1*2"

    assert lint_workbook(save(tmp_path, fill)) == []


def test_inconsistent_formula_between_two_consistent_neighbours(tmp_path):
    def fill(ws):
        ws["J1"] = 1
        ws["B1"] = "=$J$1*2"
        for col, prev in zip("CDEFG", "BCDEF", strict=True):
            ws[f"{col}1"] = f"={prev}1*2"
        ws["D1"] = "=C1*3"

    findings = lint_workbook(save(tmp_path, fill))
    assert [f.as_tuple() for f in findings] == [("S", "D1", "inconsistent")]


def test_a_deliberate_break_at_the_edge_is_not_reported(tmp_path):
    def fill(ws):
        ws["H1"] = 1
        ws["B1"] = "=$H$1+100"  # opening-year formula differs from the rest
        for col, prev in zip("CDEF", "BCDE", strict=True):
            ws[f"{col}1"] = f"={prev}1*2"

    assert lint_workbook(save(tmp_path, fill)) == []


def test_reference_to_an_empty_cell_is_flagged_but_ranges_are_not(tmp_path):
    def fill(ws):
        ws["A1"] = 1
        ws["A3"] = "=A1+Z9"
        ws["A4"] = "=SUM(Y1:Y5)"

    findings = lint_workbook(save(tmp_path, fill))
    assert [f.as_tuple() for f in findings] == [("S", "A3", "empty-ref")]
    assert "S!Z9" in findings[0].message


def test_cross_sheet_empty_reference_is_resolved_on_the_target_sheet(tmp_path):
    def fill(ws):
        ws["A1"] = "=T!B2+T!B3"
        t = ws.parent.create_sheet("T")
        t["B2"] = 4

    findings = lint_workbook(save(tmp_path, fill))
    assert [(f.cell, f.rule) for f in findings] == [("A1", "empty-ref")]
    assert "T!B3" in findings[0].message


def test_function_outside_the_whitelist_is_flagged(tmp_path):
    def fill(ws):
        ws["A1"] = 1
        ws["C1"] = "=OFFSET(A1,0,0)"
        ws["C2"] = "=SUM(A1,A1)"

    findings = lint_workbook(save(tmp_path, fill))
    assert findings == [Finding("S", "C1", "function", "OFFSET is not whitelisted")]


def test_function_names_sees_nested_calls():
    assert function_names("=IF(AND(A1>0,B1<2),MAX(1,2),_xlfn.XNPV(A1,B1,C1))") == [
        "IF",
        "AND",
        "MAX",
        "XNPV",
    ]


def test_every_whitelisted_function_evaluates_in_the_recalculation_engine(tmp_path):
    cases = {
        "SUM": ("=SUM(A1:A3)", 6),
        "SUMPRODUCT": ("=SUMPRODUCT(A1:A3,A1:A3)", 14),
        "MAX": ("=MAX(A1:A3)", 3),
        "MIN": ("=MIN(A1:A3)", 1),
        "IF": ("=IF(A1>0,10,20)", 10),
        "AND": ("=IF(AND(A1>0,A2>0),1,0)", 1),
        "OR": ("=IF(OR(A1>5,A2>1),1,0)", 1),
        "ABS": ("=ABS(-A3)", 3),
        "INDEX": ("=INDEX(A1:A3,2)", 2),
        "MATCH": ("=MATCH(3,A1:A3,0)", 3),
        "ROUND": ("=ROUND(2.567,1)", 2.6),
        "AVERAGE": ("=AVERAGE(A1:A3)", 2),
        "COUNT": ("=COUNT(A1:A3)", 3),
        "NOT": ("=IF(NOT(A1>5),1,0)", 1),
        "IFERROR": ("=IFERROR(1/0,7)", 7),
    }
    assert set(cases) == FUNCTION_WHITELIST

    def fill(ws):
        ws["A1"], ws["A2"], ws["A3"] = 1, 2, 3
        for i, (_, (formula, _)) in enumerate(cases.items(), start=1):
            ws[f"C{i}"] = formula

    path = save(tmp_path, fill)
    model = formulas.ExcelModel().loads(str(path)).finish()
    solution = model.calculate()
    for i, (name, (_, expected)) in enumerate(cases.items(), start=1):
        got = solution[f"'[w.xlsx]S'!C{i}"].value[0][0]
        assert float(got) == pytest.approx(expected), name
