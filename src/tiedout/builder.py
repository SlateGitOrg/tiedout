"""Write the workbook: sheets, live formulas, formats."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.worksheet import Worksheet

from .assumptions import YEARS, Assumptions, load_assumptions
from .layout import (
    FACTOR,
    FIRST_ROW,
    FLAG,
    GRID_AXIS_ROW,
    GRID_FIRST_ROW,
    GRID_LETTERS,
    GRID_SIZE,
    HELPER_FIRST_ROW,
    LAST_YEAR_LETTER,
    NOTE_LETTER,
    NUM,
    OPEN_LETTER,
    RATE,
    ROWS,
    SHEET_ORDER,
    SHEET_TITLES,
    SPECS,
    TOTAL_LETTER,
    XA,
    YEAR_LETTERS,
    YEAR_ROW,
    Col,
    Row,
    set_current_sheet,
)

INPUT_FONT = Font(color="0000FF")
BOLD = Font(bold=True)
HEAD_FILL = PatternFill("solid", fgColor="DDE6F0")
FAIL_FILL = PatternFill("solid", fgColor="F4B6B6")

SHEET_NOTES = {
    "Inputs": "Blue cells are typed inputs. "
    f"The scenario selector in C{ROWS[('Inputs', 'scenario')]} drives every live row.",
    "Revenue": "Revenue = volume x price. Column B holds the end-2022 starting point.",
    "IS": "Interest accrues on opening debt balances, so the model has no circular reference.",
    "BS": "Cash is the cash flow statement's ending cash. Nothing on this sheet is plugged.",
    "CF": "Indirect method. Dividends are paid on positive net income only.",
    "PPE": "Straight-line depreciation by capex vintage, starting the year after the spend.",
    "NWC": "Balances from days: receivables on revenue, inventory and payables on COGS.",
    "Debt": "Revolver draws to hold minimum cash and sweeps surplus cash, within its limit.",
    "Tax": "No loss carry-forward: a loss year pays zero tax and creates no asset (documented).",
    "DCF": "Valuation date is the end of 2025. Terminal values are discounted from end-2030.",
    "Sensitivity": "No Excel data table: each cell is a closed-form sum over helper factors.",
    "Checks": "Each row is a 0/1 flag per period. The model is clean when every flag is 0.",
}


def _style_cell(cell, fmt: str, *, constant: bool = False, bold: bool = False) -> None:
    cell.number_format = fmt
    if constant:
        cell.font = INPUT_FONT
    elif bold:
        cell.font = BOLD


def _write_header(ws: Worksheet, sheet: str) -> None:
    ws["A1"] = SHEET_TITLES[sheet]
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = SHEET_NOTES[sheet]
    ws["A2"].font = Font(italic=True, color="555555")
    if sheet == "Sensitivity":
        return
    ws.cell(YEAR_ROW, 1, "USD unless stated")
    ws.cell(YEAR_ROW, 1).font = BOLD
    letters = [OPEN_LETTER, *YEAR_LETTERS]
    for i, letter in enumerate(letters):
        cell = ws[f"{letter}{YEAR_ROW}"]
        if sheet == "Inputs":
            cell.value = 2022 if i == 0 else YEARS[i - 1]
        else:
            cell.value = f"=Inputs!{letter}${YEAR_ROW}"
        cell.number_format = "0"
        cell.font = BOLD
        cell.fill = HEAD_FILL
        cell.alignment = Alignment(horizontal="right")
    if sheet == "Checks":
        ws[f"{TOTAL_LETTER}{YEAR_ROW}"] = "Total"
        ws[f"{TOTAL_LETTER}{YEAR_ROW}"].font = BOLD


def _write_rows(ws: Worksheet, sheet: str, rows: list[Row], a: Assumptions) -> None:
    for i, row in enumerate(rows):
        r = FIRST_ROW + i
        label = ws.cell(r, 1, row.label)
        if row.header or row.bold:
            label.font = BOLD
        if row.header:
            for col in range(1, 4 + len(YEARS)):
                ws.cell(r, col).fill = HEAD_FILL
        for j, text in enumerate(row.texts):
            cell = ws.cell(r, 3 + j, text)
            cell.font = BOLD if row.header else INPUT_FONT
            cell.alignment = Alignment(horizontal="right")
        if row.cells is not None:
            for j, value in enumerate(row.cells(a)):
                cell = ws.cell(r, 3 + j, value)
                _style_cell(cell, row.fmt, constant=True)
        elif row.f is not None:
            for idx in range(row.first, row.last + 1):
                letter = YEAR_LETTERS[idx]
                prev = YEAR_LETTERS[idx - 1] if idx else OPEN_LETTER
                cell = ws[f"{letter}{r}"]
                cell.value = row.f(Col(letter, prev, idx, r))
                _style_cell(cell, row.fmt, bold=row.bold)
            opening = None
            if row.open is not None:
                opening = row.open()
            elif row.open_same:
                opening = row.f(Col(OPEN_LETTER, "A", -1, r))
            if opening is not None:
                cell = ws[f"{OPEN_LETTER}{r}"]
                cell.value = opening
                _style_cell(cell, row.fmt, bold=row.bold)
        if row.note:
            ws[f"{NOTE_LETTER}{r}"] = row.note
            ws[f"{NOTE_LETTER}{r}"].font = Font(italic=True, color="555555")


def _write_checks_totals(ws: Worksheet, rows: list[Row]) -> None:
    for i, row in enumerate(rows):
        if row.key is None:
            continue
        r = FIRST_ROW + i
        cell = ws[f"{TOTAL_LETTER}{r}"]
        cell.value = f"=SUM(C{r}:{LAST_YEAR_LETTER}{r})"
        cell.number_format = FLAG
        cell.font = BOLD
    last = FIRST_ROW + len(rows) - 1
    ws.conditional_formatting.add(
        f"C{FIRST_ROW}:{TOTAL_LETTER}{last}",
        CellIsRule(operator="greaterThan", formula=["0"], fill=FAIL_FILL),
    )


def _write_sensitivity(ws: Worksheet) -> None:
    offsets = ROWS[("Inputs", "offsets")]
    ws.cell(GRID_AXIS_ROW - 1, 1, "Rows: WACC. Columns: terminal growth.").font = BOLD
    ws.cell(GRID_AXIS_ROW, 2, "WACC / growth").font = BOLD
    wacc, g = XA("DCF", "wacc"), XA("DCF", "g")
    wstep, gstep = XA("Inputs", "wstep"), XA("Inputs", "gstep")
    ufcf_row = ROWS[("DCF", "ufcf")]
    n_row = ROWS[("DCF", "n")]
    mid, n_final = XA("DCF", "mid"), XA("DCF", "n_final")
    helper_head = HELPER_FIRST_ROW - 1
    ws.cell(helper_head, 1, "Helper: discount factors at each WACC").font = BOLD
    for j, label in enumerate(("PV of UFCF", "Terminal discount factor")):
        ws.cell(helper_head, 8 + j, label).font = BOLD
    for j, letter in enumerate(GRID_LETTERS):
        cell = ws[f"{letter}{GRID_AXIS_ROW}"]
        cell.value = f"={g}+Inputs!{letter}${offsets}*{gstep}"
        _style_cell(cell, RATE, bold=True)
        cell.fill = HEAD_FILL
        year_letter = YEAR_LETTERS[len(YEARS) - len(GRID_LETTERS) + j]
        ws[f"{letter}{helper_head}"] = f"=DCF!{year_letter}${YEAR_ROW}"
        ws[f"{letter}{helper_head}"].number_format = "0"
    for i in range(GRID_SIZE):
        r, h = GRID_FIRST_ROW + i, HELPER_FIRST_ROW + i
        axis = ws[f"B{r}"]
        axis.value = f"={wacc}+Inputs!${GRID_LETTERS[i]}${offsets}*{wstep}"
        _style_cell(axis, RATE, bold=True)
        axis.fill = HEAD_FILL
        for letter in GRID_LETTERS:
            cell = ws[f"{letter}{r}"]
            cell.value = (
                f"=$H{h}+DCF!$J${ufcf_row}*(1+{letter}${GRID_AXIS_ROW})"
                f"/($B{r}-{letter}${GRID_AXIS_ROW})*$I{h}"
            )
            cell.number_format = NUM
        ws.cell(h, 1, f"WACC row {i + 1}")
        ws[f"B{h}"] = f"=B{r}"
        ws[f"B{h}"].number_format = RATE
        for j, letter in enumerate(GRID_LETTERS):
            year_letter = YEAR_LETTERS[len(YEARS) - len(GRID_LETTERS) + j]
            cell = ws[f"{letter}{h}"]
            cell.value = f"=(1+$B{h})^(-(DCF!{year_letter}${n_row}-0.5*{mid}))"
            cell.number_format = FACTOR
        ws[f"H{h}"] = f"=SUMPRODUCT(C{h}:G{h},DCF!$F${ufcf_row}:$J${ufcf_row})"
        ws[f"H{h}"].number_format = NUM
        ws[f"I{h}"] = f"=(1+$B{h})^(-{n_final})"
        ws[f"I{h}"].number_format = FACTOR


def _finish(ws: Worksheet, sheet: str) -> None:
    ws.column_dimensions["A"].width = 46
    for letter in (OPEN_LETTER, *YEAR_LETTERS):
        ws.column_dimensions[letter].width = 16
    ws.column_dimensions[NOTE_LETTER].width = 70 if sheet == "Checks" else 14
    if sheet != "Sensitivity":
        ws.freeze_panes = f"B{FIRST_ROW}"


def build_workbook(a: Assumptions) -> Workbook:
    """Build the model workbook in memory."""
    wb = Workbook()
    wb.remove(wb.active)
    wb.properties.creator = "tiedout"
    wb.properties.created = datetime(2026, 1, 1)
    wb.properties.modified = datetime(2026, 1, 1)
    for sheet in SHEET_ORDER:
        wb.create_sheet(sheet)
    for sheet in SHEET_ORDER:
        ws = wb[sheet]
        set_current_sheet(sheet)
        _write_header(ws, sheet)
        if sheet == "Sensitivity":
            _write_sensitivity(ws)
        else:
            _write_rows(ws, sheet, SPECS[sheet], a)
        if sheet == "Checks":
            _write_checks_totals(ws, SPECS[sheet])
        _finish(ws, sheet)
    set_current_sheet("")
    return wb


def write_workbook(a: Assumptions, out_path: str | Path) -> Path:
    """Build the workbook for already-loaded assumptions and save it."""
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    build_workbook(a).save(out)
    return out


def build(out_path: str | Path, assumptions_path: str | Path | None = None) -> Path:
    """Build the workbook from an assumptions file and save it."""
    return write_workbook(load_assumptions(assumptions_path), out_path)
