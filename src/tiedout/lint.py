"""A static linter for any .xlsx workbook.

Four rules, each reported as (sheet, cell, rule, message):

hardcode      a numeric constant that sits in an unbroken run of cells with formulas
inconsistent  a formula whose relative R1C1 form differs from the row's majority form while both
              neighbours (left and right) have the majority form
empty-ref     a formula that points at a single cell that holds nothing
function      a function outside the whitelist of functions the recalculation engine is tested on

Edge cells and runs of two or more differing formulas are not reported by ``inconsistent``:
they normally mark a deliberate break such as an opening balance or the first forecast year.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.formula import Tokenizer
from openpyxl.utils import column_index_from_string, get_column_letter
from openpyxl.workbook.workbook import Workbook

# Functions this project builds with and verifies against the `formulas` engine.
FUNCTION_WHITELIST = frozenset(
    {
        "ABS",
        "AND",
        "AVERAGE",
        "COUNT",
        "IF",
        "IFERROR",
        "INDEX",
        "MATCH",
        "MAX",
        "MIN",
        "NOT",
        "OR",
        "ROUND",
        "SUM",
        "SUMPRODUCT",
    }
)

RULES = ("hardcode", "inconsistent", "empty-ref", "function")

_CELL = re.compile(r"^(\$?)([A-Za-z]{1,3})(\$?)(\d+)$")
_SHEET_PREFIX = re.compile(r"^(?P<sheet>'(?:[^']|'')+'|[^'!]+)!(?P<ref>.+)$")
MIN_MAJORITY = 3


@dataclass(frozen=True)
class Finding:
    sheet: str
    cell: str
    rule: str
    message: str

    def as_tuple(self) -> tuple[str, str, str]:
        return (self.sheet, self.cell, self.rule)


def _is_formula(value: object) -> bool:
    return isinstance(value, str) and value.startswith("=") and len(value) > 1


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _split_sheet(ref: str, own_sheet: str) -> tuple[str, str]:
    match = _SHEET_PREFIX.match(ref)
    if match is None:
        return own_sheet, ref
    return match["sheet"].strip("'").replace("''", "'"), match["ref"]


def _operand_refs(formula: str) -> list[str]:
    """Range operands of a formula, in order."""
    tokens = Tokenizer(formula).items
    return [t.value for t in tokens if t.type == "OPERAND" and t.subtype == "RANGE"]


def function_names(formula: str) -> list[str]:
    names = []
    for token in Tokenizer(formula).items:
        if token.type == "FUNC" and token.subtype == "OPEN":
            names.append(token.value[:-1].upper().removeprefix("_XLFN."))
    return names


def to_r1c1(formula: str, row: int, col: int) -> str:
    """Rewrite A1 references as offsets from the host cell so copies compare equal."""

    def one(part: str) -> str:
        m = _CELL.match(part)
        if m is None:
            return part
        c_abs, c_letters, r_abs, r_digits = m.groups()
        c, r = column_index_from_string(c_letters.upper()), int(r_digits)
        rr = f"R{r}" if r_abs else f"R[{r - row}]"
        cc = f"C{c}" if c_abs else f"C[{c - col}]"
        return rr + cc

    out = []
    for token in Tokenizer(formula).items:
        if token.type == "OPERAND" and token.subtype == "RANGE":
            sheet_match = _SHEET_PREFIX.match(token.value)
            prefix, ref = (
                (sheet_match["sheet"] + "!", sheet_match["ref"])
                if sheet_match
                else ("", token.value)
            )
            out.append(prefix + ":".join(one(p) for p in ref.split(":")))
        else:
            out.append(token.value)
    return "=" + "".join(out)


def _runs(cells: list[tuple[int, object]]) -> list[list[tuple[int, object]]]:
    """Group (column, value) pairs into runs of adjacent columns."""
    runs: list[list[tuple[int, object]]] = []
    for item in cells:
        if runs and runs[-1][-1][0] + 1 == item[0]:
            runs[-1].append(item)
        else:
            runs.append([item])
    return runs


def _lint_hardcodes(ws, out: list[Finding]) -> None:
    for row in ws.iter_rows():
        numeric = [(c.column, c.value) for c in row if _is_formula(c.value) or _is_number(c.value)]
        for run in _runs(numeric):
            if not any(_is_formula(v) for _, v in run):
                continue
            for col, value in run:
                if _is_number(value):
                    cell = f"{get_column_letter(col)}{row[0].row}"
                    out.append(
                        Finding(ws.title, cell, "hardcode", f"constant {value!r} among formulas")
                    )


def _lint_consistency(ws, out: list[Finding]) -> None:
    for row in ws.iter_rows():
        forms = {c.column: to_r1c1(c.value, c.row, c.column) for c in row if _is_formula(c.value)}
        if len(forms) < MIN_MAJORITY + 1:
            continue
        ranked = Counter(forms.values()).most_common(2)
        majority, count = ranked[0]
        if count < MIN_MAJORITY or (len(ranked) > 1 and ranked[1][1] == count):
            continue
        for col, form in forms.items():
            if form == majority:
                continue
            if forms.get(col - 1) == majority and forms.get(col + 1) == majority:
                cell = f"{get_column_letter(col)}{row[0].row}"
                out.append(
                    Finding(
                        ws.title,
                        cell,
                        "inconsistent",
                        f"formula differs from the {count} other formulas in its row "
                        f"({ws[cell].value})",
                    )
                )


def _lint_refs_and_functions(wb: Workbook, ws, out: list[Finding]) -> None:
    for row in ws.iter_rows():
        for cell in row:
            if not _is_formula(cell.value):
                continue
            for name in sorted(set(function_names(cell.value))):
                if name not in FUNCTION_WHITELIST:
                    out.append(
                        Finding(ws.title, cell.coordinate, "function", f"{name} is not whitelisted")
                    )
            for operand in _operand_refs(cell.value):
                sheet, ref = _split_sheet(operand, ws.title)
                if ":" in ref or _CELL.match(ref) is None:
                    continue
                target = wb[sheet][ref.replace("$", "")] if sheet in wb.sheetnames else None
                if target is None or target.value is None:
                    out.append(
                        Finding(
                            ws.title,
                            cell.coordinate,
                            "empty-ref",
                            f"refers to empty cell {sheet}!{ref.replace('$', '')}",
                        )
                    )


def lint_workbook(path: str | Path) -> list[Finding]:
    """Lint every sheet of a workbook; findings come back in sheet, row, column order."""
    wb = load_workbook(path)
    out: list[Finding] = []
    for ws in wb.worksheets:
        _lint_hardcodes(ws, out)
        _lint_consistency(ws, out)
        _lint_refs_and_functions(wb, ws, out)
    order = {name: i for i, name in enumerate(wb.sheetnames)}

    def sort_key(f: Finding) -> tuple[int, int, int, str]:
        m = _CELL.match(f.cell)
        assert m is not None
        return (order[f.sheet], int(m[4]), column_index_from_string(m[2]), f.rule)

    return sorted(out, key=sort_key)
