"""Write examples/broken_model.xlsx: a small P&L with exactly three planted lint errors.

1. a hardcode      Forecast!E5 is a typed number in a row of formulas
2. an inconsistency Forecast!D7 sums the wrong rows while its neighbours do not
3. an empty reference Forecast!B19 divides by a cell nobody filled in
"""

from __future__ import annotations

import sys
from pathlib import Path

from openpyxl import Workbook


def build_broken_workbook() -> Workbook:
    wb = Workbook()
    ws = wb.active
    ws.title = "Forecast"
    ws["A1"] = "Quarterly P&L (USD)"
    ws["A3"] = "Quarter"
    for i, letter in enumerate("BCDEF", start=1):
        ws[f"{letter}3"] = f"Q{i}"
    ws["A4"] = "Revenue growth"
    ws["A5"] = "Revenue"
    ws["A6"] = "Cost of sales"
    ws["A7"] = "Gross profit"
    ws["A8"] = "Opex"
    ws["A9"] = "Operating profit"
    ws["A10"] = "Marketing"
    ws["A11"] = "Total opex"
    # Inputs: quarterly growth, a typed opening revenue and a typed cost ratio.
    for letter in "CDEF":
        ws[f"{letter}4"] = 0.04
    ws["A15"] = "Opening revenue"
    ws["B15"] = 1_000_000
    ws["B5"] = "=$B$15"
    ws["A13"] = "Cost ratio"
    ws["B13"] = 0.62
    ws["A14"] = "Opex per quarter"
    ws["B14"] = 210_000
    for letter, prev in zip("CDEF", "BCDE", strict=True):
        ws[f"{letter}5"] = f"={prev}5*(1+{letter}4)"
        ws[f"{letter}6"] = f"={letter}5*$B$13"
        ws[f"{letter}7"] = f"={letter}5-{letter}6"
        ws[f"{letter}8"] = "=$B$14"
        ws[f"{letter}10"] = f"={letter}5*0.02"
        ws[f"{letter}11"] = f"={letter}8+{letter}10"
        ws[f"{letter}9"] = f"={letter}7-{letter}11"
    ws["B6"] = "=B5*$B$13"
    ws["B7"] = "=B5-B6"
    ws["B8"] = "=$B$14"
    ws["B10"] = "=B5*0.02"
    ws["B11"] = "=B8+B10"
    ws["B9"] = "=B7-B11"
    # Planted error 1: a pasted value where the formula should be.
    ws["E5"] = 1_124_864
    # Planted error 2: the gross profit formula in D7 subtracts the wrong row.
    ws["D7"] = "=D5-D8"
    # Planted error 3: the margin divides by a full-year revenue cell that was never filled in.
    ws["A17"] = "Full-year operating profit"
    ws["B17"] = "=SUM(B9:F9)"
    ws["A18"] = "Full-year revenue"
    ws["A19"] = "Operating margin"
    ws["B19"] = "=B17/B18"
    for letter in "BCDEF":
        for row in (5, 6, 7, 8, 9, 10, 11):
            ws[f"{letter}{row}"].number_format = "#,##0"
    ws.column_dimensions["A"].width = 22
    return wb


def main(argv: list[str]) -> None:
    target = (
        Path(argv[1])
        if len(argv) > 1
        else Path(__file__).resolve().parents[1] / "examples" / "broken_model.xlsx"
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    build_broken_workbook().save(target)
    print(f"wrote {target.name}")


if __name__ == "__main__":
    main(sys.argv)
