"""Row specifications for every sheet and the cell registry built from them.

A sheet is a list of ``Row`` objects. Row numbers come from list position, so a formula can
refer to any row on any sheet by key (``X("IS", "revenue", "F")``) before that sheet is written.
Time-series sheets share one column layout: A label, B the opening (end-2022) balance, C..J the
years 2023-2030, K notes.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .assumptions import FCST_YEARS, SEGMENT_LABELS, SEGMENTS, YEARS, Assumptions

YEAR_LETTERS = "CDEFGHIJ"
OPEN_LETTER = "B"
FIRST_FCST = YEAR_LETTERS[len(YEARS) - len(FCST_YEARS)]  # "F"
LAST_HIST_LETTER = YEAR_LETTERS[len(YEARS) - len(FCST_YEARS) - 1]  # "E"
LAST_YEAR_LETTER = YEAR_LETTERS[-1]  # "J"
YEAR_ROW = 4
FIRST_ROW = 5
NOTE_LETTER = "K"

NUM = '#,##0;(#,##0);"-"'
PCT = "0.0%"
RATE = "0.00%"
DAYS = "0.0"
UNITS = "#,##0.0"
PRICE = "0.000"
MULT = '0.0"x"'
FLAG = "0"
FACTOR = "0.0000"


@dataclass(frozen=True)
class Col:
    l: str  # noqa: E741 - column letter
    p: str  # previous column letter
    i: int  # index into the eight years
    r: int  # row being written


@dataclass
class Row:
    key: str | None
    label: str = ""
    f: Callable[[Col], str] | None = None  # formula for the year columns
    cells: Callable[[Assumptions], list[Any]] | None = None  # constants from column C
    open: Callable[[], str] | None = None  # formula for column B
    open_same: bool = False  # column B uses the same formula as the year columns
    fmt: str = NUM
    header: bool = False
    first: int = 0  # first year column written (index into YEAR_LETTERS)
    last: int = 7  # last year column written
    texts: tuple[str, ...] = ()  # string cells from column C (column headings)
    note: str = ""
    bold: bool = False


ROWS: dict[tuple[str, str], int] = {}
_current_sheet = ""


def set_current_sheet(name: str) -> None:
    global _current_sheet
    _current_sheet = name


def row_of(sheet: str, key: str) -> int:
    return ROWS[(sheet, key)]


def X(sheet: str, key: str, col: str, *, ac: bool = False, ar: bool = False) -> str:
    """Reference to a keyed cell. The sheet prefix is dropped on the sheet being written."""
    cell = f"{'$' if ac else ''}{col}{'$' if ar else ''}{ROWS[(sheet, key)]}"
    return cell if sheet == _current_sheet else f"{sheet}!{cell}"


def XA(sheet: str, key: str, col: str = "C") -> str:
    """Absolute reference, used for scalars."""
    return X(sheet, key, col, ac=True, ar=True)


def cell_address(sheet: str, key: str, col: str) -> str:
    return f"{col}{ROWS[(sheet, key)]}"


def _h(label: str) -> Row:
    return Row(None, label, header=True)


def _gap() -> Row:
    return Row(None, "")


# --- Inputs ---------------------------------------------------------------------------------


def _scalar(getter: Callable[[Assumptions], Any]) -> Callable[[Assumptions], list[Any]]:
    return lambda a: [getter(a)]


def _inputs() -> list[Row]:
    rows: list[Row] = [
        _h("Scenario"),
        Row("scenario", "Scenario selector (1 = base, 2 = downside)", cells=lambda a: [1], fmt="0"),
        Row("scenario_names", "Scenario names", texts=("base", "downside")),
        Row(
            "scenario_name",
            "Selected scenario",
            f=lambda c: (
                f"=INDEX(C{ROWS[('Inputs', 'scenario_names')]}:D"
                f"{ROWS[('Inputs', 'scenario_names')]},1,$C${ROWS[('Inputs', 'scenario')]})"
            ),
            last=0,
            fmt="General",
        ),
        _gap(),
        _h("General"),
        Row("unit_scale", "Units per million", cells=_scalar(lambda a: a.unit_scale), fmt=NUM),
        Row("days", "Days in year", cells=_scalar(lambda a: a.days_in_year), fmt="0"),
        Row("tol", "Check tolerance (USD)", cells=_scalar(lambda a: a.tolerance), fmt="0.00"),
        Row("rate_tol", "Rate tolerance", cells=_scalar(lambda a: a.rate_tolerance), fmt="0.0E+00"),
        _gap(),
        _h("Opening balance sheet, end of 2022 (USD)"),
    ]
    for key, label, attr in (
        ("op_cash", "Cash", "cash"),
        ("op_ar", "Accounts receivable", "accounts_receivable"),
        ("op_inv", "Inventory", "inventory"),
        ("op_ppe", "Net PP&E", "net_ppe"),
        ("op_ap", "Accounts payable", "accounts_payable"),
        ("op_rv", "Revolver", "revolver"),
        ("op_tl", "Term loan", "term_loan"),
        ("op_common", "Common equity", "common_equity"),
        ("op_re", "Retained earnings (balancing figure)", "retained_earnings"),
    ):
        rows.append(Row(key, label, cells=lambda a, n=attr: [getattr(a.opening, n)]))
    rows += [_gap(), _h("Segment opening volume (millions of units) and price (USD per unit)")]
    for seg in SEGMENTS:
        rows.append(
            Row(
                f"vol0_{seg}",
                f"{SEGMENT_LABELS[seg]} volume",
                cells=lambda a, s=seg: [a.segments[s].volume_millions],
                fmt=UNITS,
            )
        )
        rows.append(
            Row(
                f"price0_{seg}",
                f"{SEGMENT_LABELS[seg]} price",
                cells=lambda a, s=seg: [a.segments[s].price],
                fmt=PRICE,
            )
        )
    rows += [_gap(), _h("Volume growth (scenario driven)")]
    for seg in SEGMENTS:
        lab = SEGMENT_LABELS[seg]
        rows.append(
            Row(
                f"vg_base_{seg}",
                f"{lab}: base",
                cells=lambda a, s=seg: a.volume_growth[s].values("base"),
                fmt=PCT,
            )
        )
        rows.append(
            Row(
                f"vg_down_{seg}",
                f"{lab}: downside",
                cells=lambda a, s=seg: a.volume_growth[s].values("downside"),
                fmt=PCT,
            )
        )
        rows.append(_live(f"vg_{seg}", f"{lab}: live", f"vg_base_{seg}", f"vg_down_{seg}", PCT))
    rows += [_gap(), _h("Gross margin before D&A (scenario driven)")]
    rows.append(Row("gm_base", "Base", cells=lambda a: a.gross_margin.values("base"), fmt=PCT))
    rows.append(
        Row("gm_down", "Downside", cells=lambda a: a.gross_margin.values("downside"), fmt=PCT)
    )
    rows.append(_live("gm", "Live", "gm_base", "gm_down", PCT))
    rows += [_gap(), _h("Price growth")]
    for seg in SEGMENTS:
        rows.append(
            Row(
                f"pg_{seg}",
                SEGMENT_LABELS[seg],
                cells=lambda a, s=seg: a.price_growth[s].values(),
                fmt=PCT,
            )
        )
    rows += [_gap(), _h("Costs, working capital, capex, tax and payout")]
    rows.append(
        Row("sga_fixed0", "Fixed SG&A in 2022 (USD)", cells=_scalar(lambda a: a.sga_fixed_opening))
    )
    for key, label, attr, fmt in (
        ("sga_growth", "Fixed SG&A growth", "sga_fixed_growth", PCT),
        ("sga_var", "Variable SG&A (% of revenue)", "sga_variable_pct", PCT),
        ("dso", "Receivable days (DSO)", "dso", DAYS),
        ("dio", "Inventory days (DIO, on COGS)", "dio", DAYS),
        ("dpo", "Payable days (DPO, on COGS)", "dpo", DAYS),
        ("capex_pct", "Capex (% of revenue)", "capex_pct_revenue", PCT),
        ("tax_rate", "Statutory tax rate", "tax_rate", PCT),
        ("payout", "Dividend payout (% of positive net income)", "dividend_payout", PCT),
    ):
        rows.append(Row(key, label, cells=lambda a, n=attr: getattr(a, n).values(), fmt=fmt))
    rows += [_gap(), _h("Fixed assets")]
    rows.append(
        Row(
            "ppe_life",
            "Useful life of new capex (years)",
            cells=_scalar(lambda a: a.ppe.useful_life_years),
            fmt="0",
        )
    )
    rows.append(
        Row(
            "ppe_exlife",
            "Remaining life of existing net PP&E (years)",
            cells=_scalar(lambda a: a.ppe.existing_remaining_life_years),
            fmt="0",
        )
    )
    rows += [_gap(), _h("Debt")]
    for key, label, attr, fmt in (
        ("tl_rate", "Term loan rate", "term_loan_rate", RATE),
        ("tl_amort", "Term loan mandatory amortisation (USD)", "term_loan_amortisation", NUM),
        ("rv_rate", "Revolver rate", "revolver_rate", RATE),
        ("rv_limit", "Revolver limit (USD)", "revolver_limit", NUM),
        ("min_cash", "Minimum cash (USD)", "minimum_cash", NUM),
    ):
        rows.append(Row(key, label, cells=lambda a, n=attr: getattr(a.debt, n).values(), fmt=fmt))
    rows += [_gap(), _h("Valuation (valuation date: end of 2025)")]
    rows += [
        Row("wacc", "WACC", cells=_scalar(lambda a: a.dcf.wacc), fmt=RATE),
        Row("g", "Terminal growth", cells=_scalar(lambda a: a.dcf.terminal_growth), fmt=RATE),
        Row(
            "multiple",
            "Exit multiple (EV / EBITDA)",
            cells=_scalar(lambda a: a.dcf.exit_multiple),
            fmt=MULT,
        ),
        Row(
            "mid",
            "Mid-year convention (1 = on, 0 = off)",
            cells=_scalar(lambda a: int(a.dcf.mid_year)),
            fmt="0",
        ),
        Row("wstep", "Sensitivity step, WACC", cells=_scalar(lambda a: a.dcf.wacc_step), fmt=RATE),
        Row(
            "gstep",
            "Sensitivity step, growth",
            cells=_scalar(lambda a: a.dcf.growth_step),
            fmt=RATE,
        ),
        Row(
            "offsets",
            "Sensitivity grid offsets (steps)",
            cells=lambda a: [-2, -1, 0, 1, 2],
            fmt="0",
        ),
    ]
    return rows


def _live(key: str, label: str, base_key: str, down_key: str, fmt: str) -> Row:
    return Row(
        key,
        label,
        f=lambda c: (
            f"=INDEX({c.l}{ROWS[('Inputs', base_key)]}:{c.l}{ROWS[('Inputs', down_key)]},"
            f"$C${ROWS[('Inputs', 'scenario')]})"
        ),
        fmt=fmt,
        bold=True,
    )


# --- Statements -----------------------------------------------------------------------------


def _revenue() -> list[Row]:
    rows: list[Row] = []
    for seg in SEGMENTS:
        lab = SEGMENT_LABELS[seg]
        rows.append(_h(lab))
        rows.append(
            Row(
                f"vol_{seg}",
                "Volume (millions of units)",
                f=lambda c, s=seg: (
                    f"={X('Revenue', f'vol_{s}', c.p)}*(1+{X('Inputs', f'vg_{s}', c.l)})"
                ),
                open=lambda s=seg: f"={XA('Inputs', f'vol0_{s}')}",
                fmt=UNITS,
            )
        )
        rows.append(
            Row(
                f"price_{seg}",
                "Price (USD per unit)",
                f=lambda c, s=seg: (
                    f"={X('Revenue', f'price_{s}', c.p)}*(1+{X('Inputs', f'pg_{s}', c.l)})"
                ),
                open=lambda s=seg: f"={XA('Inputs', f'price0_{s}')}",
                fmt=PRICE,
            )
        )
        rows.append(
            Row(
                f"rev_{seg}",
                f"{lab} revenue",
                f=lambda c, s=seg: (
                    f"={X('Revenue', f'vol_{s}', c.l)}*{X('Revenue', f'price_{s}', c.l)}"
                    f"*{XA('Inputs', 'unit_scale')}"
                ),
                open_same=True,
                bold=True,
            )
        )
    rows.append(_gap())
    rows.append(
        Row(
            "total",
            "Total revenue",
            f=lambda c: "=" + "+".join(X("Revenue", f"rev_{s}", c.l) for s in SEGMENTS),
            open_same=True,
            bold=True,
        )
    )
    rows.append(
        Row(
            "growth",
            "Revenue growth",
            f=lambda c: f"={X('Revenue', 'total', c.l)}/{X('Revenue', 'total', c.p)}-1",
            fmt=PCT,
        )
    )
    return rows


def _is() -> list[Row]:
    return [
        Row("revenue", "Revenue", f=lambda c: f"={X('Revenue', 'total', c.l)}", bold=True),
        Row(
            "cogs",
            "Cost of goods sold (before D&A)",
            f=lambda c: f"={X('IS', 'revenue', c.l)}*(1-{X('Inputs', 'gm', c.l)})",
        ),
        Row(
            "gross_profit",
            "Gross profit",
            f=lambda c: f"={X('IS', 'revenue', c.l)}-{X('IS', 'cogs', c.l)}",
            bold=True,
        ),
        Row(
            "sga_fixed",
            "Fixed SG&A",
            f=lambda c: f"={X('IS', 'sga_fixed', c.p)}*(1+{X('Inputs', 'sga_growth', c.l)})",
            open=lambda: f"={XA('Inputs', 'sga_fixed0')}",
        ),
        Row(
            "sga_var",
            "Variable SG&A",
            f=lambda c: f"={X('IS', 'revenue', c.l)}*{X('Inputs', 'sga_var', c.l)}",
        ),
        Row(
            "sga",
            "Total SG&A",
            f=lambda c: f"={X('IS', 'sga_fixed', c.l)}+{X('IS', 'sga_var', c.l)}",
        ),
        Row(
            "ebitda",
            "EBITDA",
            f=lambda c: f"={X('IS', 'gross_profit', c.l)}-{X('IS', 'sga', c.l)}",
            bold=True,
        ),
        Row("da", "Depreciation", f=lambda c: f"={X('PPE', 'da_total', c.l)}"),
        Row(
            "ebit", "EBIT", f=lambda c: f"={X('IS', 'ebitda', c.l)}-{X('IS', 'da', c.l)}", bold=True
        ),
        Row("int_tl", "Interest, term loan", f=lambda c: f"={X('Debt', 'tl_int', c.l)}"),
        Row("int_rv", "Interest, revolver", f=lambda c: f"={X('Debt', 'rv_int', c.l)}"),
        Row(
            "ebt",
            "Earnings before tax",
            f=lambda c: (
                f"={X('IS', 'ebit', c.l)}-{X('IS', 'int_tl', c.l)}-{X('IS', 'int_rv', c.l)}"
            ),
            bold=True,
        ),
        Row("tax", "Income tax", f=lambda c: f"={X('Tax', 'tax', c.l)}"),
        Row(
            "ni",
            "Net income",
            f=lambda c: f"={X('IS', 'ebt', c.l)}-{X('IS', 'tax', c.l)}",
            bold=True,
        ),
        _gap(),
        Row(
            "gm_pct",
            "Gross margin",
            f=lambda c: f"={X('IS', 'gross_profit', c.l)}/{X('IS', 'revenue', c.l)}",
            fmt=PCT,
        ),
        Row(
            "ebitda_pct",
            "EBITDA margin",
            f=lambda c: f"={X('IS', 'ebitda', c.l)}/{X('IS', 'revenue', c.l)}",
            fmt=PCT,
        ),
    ]


def _bs() -> list[Row]:
    def same(sheet: str, key: str) -> Callable[[Col], str]:
        return lambda c: f"={X(sheet, key, c.l)}"

    return [
        _h("Assets"),
        Row("cash", "Cash", f=same("CF", "end_cash"), open=lambda: f"={XA('Inputs', 'op_cash')}"),
        Row("ar", "Accounts receivable", f=same("NWC", "ar"), open_same=True),
        Row("inv", "Inventory", f=same("NWC", "inv"), open_same=True),
        Row("ppe", "Net PP&E", f=same("PPE", "close"), open_same=True),
        Row(
            "assets",
            "Total assets",
            f=lambda c: f"=SUM({X('BS', 'cash', c.l)}:{X('BS', 'ppe', c.l)})",
            open_same=True,
            bold=True,
        ),
        _h("Liabilities and equity"),
        Row("ap", "Accounts payable", f=same("NWC", "ap"), open_same=True),
        Row("rv", "Revolver", f=same("Debt", "rv_close"), open_same=True),
        Row("tl", "Term loan", f=same("Debt", "tl_close"), open_same=True),
        Row(
            "liabilities",
            "Total liabilities",
            f=lambda c: f"=SUM({X('BS', 'ap', c.l)}:{X('BS', 'tl', c.l)})",
            open_same=True,
            bold=True,
        ),
        Row(
            "common",
            "Common equity",
            f=lambda c: f"={X('BS', 'common', c.p)}",
            open=lambda: f"={XA('Inputs', 'op_common')}",
        ),
        Row(
            "re",
            "Retained earnings",
            f=lambda c: f"={X('BS', 're', c.p)}+{X('IS', 'ni', c.l)}+{X('CF', 'div', c.l)}",
            open=lambda: f"={XA('Inputs', 'op_re')}",
        ),
        Row(
            "equity",
            "Total equity",
            f=lambda c: f"={X('BS', 'common', c.l)}+{X('BS', 're', c.l)}",
            open_same=True,
            bold=True,
        ),
        Row(
            "le",
            "Total liabilities and equity",
            f=lambda c: f"={X('BS', 'liabilities', c.l)}+{X('BS', 'equity', c.l)}",
            open_same=True,
            bold=True,
        ),
    ]


def _cf() -> list[Row]:
    return [
        _h("Operating activities"),
        Row("ni", "Net income", f=lambda c: f"={X('IS', 'ni', c.l)}"),
        Row("da", "Add back depreciation", f=lambda c: f"={X('IS', 'da', c.l)}"),
        Row("dnwc", "Change in net working capital", f=lambda c: f"=-{X('NWC', 'change', c.l)}"),
        Row(
            "cfo",
            "Cash from operations",
            f=lambda c: f"=SUM({X('CF', 'ni', c.l)}:{X('CF', 'dnwc', c.l)})",
            bold=True,
        ),
        _h("Investing activities"),
        Row("capex", "Capital expenditure", f=lambda c: f"=-{X('PPE', 'capex', c.l)}"),
        Row("cfi", "Cash from investing", f=lambda c: f"={X('CF', 'capex', c.l)}", bold=True),
        _h("Financing activities"),
        Row("tl_repay", "Term loan repayment", f=lambda c: f"=-{X('Debt', 'tl_amort', c.l)}"),
        Row("rv", "Revolver draw / (repayment)", f=lambda c: f"={X('Debt', 'rv_delta', c.l)}"),
        Row(
            "div",
            "Dividends",
            f=lambda c: f"=-{X('Inputs', 'payout', c.l)}*MAX(0,{X('IS', 'ni', c.l)})",
        ),
        Row(
            "cff",
            "Cash from financing",
            f=lambda c: f"=SUM({X('CF', 'tl_repay', c.l)}:{X('CF', 'div', c.l)})",
            bold=True,
        ),
        _gap(),
        Row(
            "net",
            "Net change in cash",
            f=lambda c: f"={X('CF', 'cfo', c.l)}+{X('CF', 'cfi', c.l)}+{X('CF', 'cff', c.l)}",
            bold=True,
        ),
        Row("open_cash", "Opening cash", f=lambda c: f"={X('BS', 'cash', c.p)}"),
        Row(
            "end_cash",
            "Ending cash",
            f=lambda c: f"={X('CF', 'open_cash', c.l)}+{X('CF', 'net', c.l)}",
            bold=True,
        ),
    ]


def _ppe() -> list[Row]:
    rows = [
        Row(
            "capex",
            "Capital expenditure",
            f=lambda c: f"={X('Revenue', 'total', c.l)}*{X('Inputs', 'capex_pct', c.l)}",
        ),
        _gap(),
        _h("Depreciation by vintage (straight line, starting the year after the spend)"),
        Row(
            "existing",
            "Existing net PP&E at end of 2022",
            f=lambda c: (
                f"=IF({c.l}${YEAR_ROW}-Inputs!$B${YEAR_ROW}<={XA('Inputs', 'ppe_exlife')},"
                f"{XA('Inputs', 'op_ppe')}/{XA('Inputs', 'ppe_exlife')},0)"
            ),
        ),
    ]
    for v, year in enumerate(YEARS):
        rows.append(
            Row(
                f"vint{v}",
                f"Capex vintage {year}",
                f=lambda c: (
                    f"=IF(AND({c.l}${YEAR_ROW}>$B{c.r},"
                    f"{c.l}${YEAR_ROW}<=$B{c.r}+{XA('Inputs', 'ppe_life')}),"
                    f"INDEX($C${ROWS[('PPE', 'capex')]}:$J${ROWS[('PPE', 'capex')]},"
                    f"MATCH($B{c.r},$C${YEAR_ROW}:$J${YEAR_ROW},0))/{XA('Inputs', 'ppe_life')},0)"
                ),
                open=lambda v=v: f"={YEAR_LETTERS[v]}${YEAR_ROW}",
            )
        )
    rows += [
        Row(
            "vint_total",
            "Depreciation on new capex",
            f=lambda c: f"=SUM({X('PPE', 'vint0', c.l)}:{X('PPE', f'vint{len(YEARS) - 1}', c.l)})",
        ),
        Row(
            "da_total",
            "Total depreciation",
            f=lambda c: f"={X('PPE', 'existing', c.l)}+{X('PPE', 'vint_total', c.l)}",
            bold=True,
        ),
        _gap(),
        _h("Net PP&E roll-forward"),
        Row("open", "Opening net PP&E", f=lambda c: f"={X('PPE', 'close', c.p)}"),
        Row("add", "Add: capex", f=lambda c: f"={X('PPE', 'capex', c.l)}"),
        Row("less", "Less: depreciation", f=lambda c: f"={X('PPE', 'da_total', c.l)}"),
        Row(
            "close",
            "Closing net PP&E",
            f=lambda c: f"={X('PPE', 'open', c.l)}+{X('PPE', 'add', c.l)}-{X('PPE', 'less', c.l)}",
            open=lambda: f"={XA('Inputs', 'op_ppe')}",
            bold=True,
        ),
    ]
    return rows


def _nwc() -> list[Row]:
    return [
        Row("revenue", "Revenue", f=lambda c: f"={X('IS', 'revenue', c.l)}"),
        Row("cogs", "Cost of goods sold", f=lambda c: f"={X('IS', 'cogs', c.l)}"),
        Row("dso", "Receivable days", f=lambda c: f"={X('Inputs', 'dso', c.l)}", fmt=DAYS),
        Row("dio", "Inventory days", f=lambda c: f"={X('Inputs', 'dio', c.l)}", fmt=DAYS),
        Row("dpo", "Payable days", f=lambda c: f"={X('Inputs', 'dpo', c.l)}", fmt=DAYS),
        _gap(),
        Row(
            "ar",
            "Accounts receivable",
            f=lambda c: (
                f"={X('NWC', 'revenue', c.l)}*{X('NWC', 'dso', c.l)}/{XA('Inputs', 'days')}"
            ),
            open=lambda: f"={XA('Inputs', 'op_ar')}",
        ),
        Row(
            "inv",
            "Inventory",
            f=lambda c: f"={X('NWC', 'cogs', c.l)}*{X('NWC', 'dio', c.l)}/{XA('Inputs', 'days')}",
            open=lambda: f"={XA('Inputs', 'op_inv')}",
        ),
        Row(
            "ap",
            "Accounts payable",
            f=lambda c: f"={X('NWC', 'cogs', c.l)}*{X('NWC', 'dpo', c.l)}/{XA('Inputs', 'days')}",
            open=lambda: f"={XA('Inputs', 'op_ap')}",
        ),
        Row(
            "nwc",
            "Net working capital",
            f=lambda c: f"={X('NWC', 'ar', c.l)}+{X('NWC', 'inv', c.l)}-{X('NWC', 'ap', c.l)}",
            open_same=True,
            bold=True,
        ),
        Row(
            "change",
            "Increase / (decrease) in net working capital",
            f=lambda c: f"={X('NWC', 'nwc', c.l)}-{X('NWC', 'nwc', c.p)}",
        ),
    ]


def _tax() -> list[Row]:
    return [
        Row("ebt", "Earnings before tax", f=lambda c: f"={X('IS', 'ebt', c.l)}"),
        Row("rate", "Statutory rate", f=lambda c: f"={X('Inputs', 'tax_rate', c.l)}", fmt=PCT),
        Row(
            "tax",
            "Income tax = MAX(0, EBT) x rate",
            f=lambda c: f"=MAX(0,{X('Tax', 'ebt', c.l)})*{X('Tax', 'rate', c.l)}",
            bold=True,
        ),
        Row(
            "eff",
            "Effective rate",
            f=lambda c: (
                f"=IF({X('Tax', 'ebt', c.l)}>0,{X('Tax', 'tax', c.l)}/{X('Tax', 'ebt', c.l)},0)"
            ),
            fmt=PCT,
        ),
    ]


def _debt() -> list[Row]:
    return [
        _h("Term loan (mandatory amortisation, interest on opening balance)"),
        Row("tl_open", "Opening balance", f=lambda c: f"={X('Debt', 'tl_close', c.p)}"),
        Row(
            "tl_amort",
            "Mandatory amortisation",
            f=lambda c: f"=MIN({X('Debt', 'tl_open', c.l)},{X('Inputs', 'tl_amort', c.l)})",
        ),
        Row(
            "tl_close",
            "Closing balance",
            f=lambda c: f"={X('Debt', 'tl_open', c.l)}-{X('Debt', 'tl_amort', c.l)}",
            open=lambda: f"={XA('Inputs', 'op_tl')}",
            bold=True,
        ),
        Row("tl_rate", "Interest rate", f=lambda c: f"={X('Inputs', 'tl_rate', c.l)}", fmt=RATE),
        Row(
            "tl_int",
            "Interest expense",
            f=lambda c: f"={X('Debt', 'tl_open', c.l)}*{X('Debt', 'tl_rate', c.l)}",
        ),
        _gap(),
        _h("Revolver (cash sweep to a minimum cash balance, interest on opening balance)"),
        Row(
            "cash_pre",
            "Cash before revolver",
            f=lambda c: (
                f"={X('CF', 'open_cash', c.l)}+{X('CF', 'cfo', c.l)}+{X('CF', 'cfi', c.l)}"
                f"+{X('CF', 'tl_repay', c.l)}+{X('CF', 'div', c.l)}"
            ),
        ),
        Row("min_cash", "Minimum cash", f=lambda c: f"={X('Inputs', 'min_cash', c.l)}"),
        Row("rv_limit", "Revolver limit", f=lambda c: f"={X('Inputs', 'rv_limit', c.l)}"),
        Row("rv_open", "Opening balance", f=lambda c: f"={X('Debt', 'rv_close', c.p)}"),
        Row(
            "rv_delta",
            "Draw / (repayment)",
            f=lambda c: (
                f"=MAX(-{X('Debt', 'rv_open', c.l)},MIN({X('Debt', 'rv_limit', c.l)}"
                f"-{X('Debt', 'rv_open', c.l)},"
                f"{X('Debt', 'min_cash', c.l)}-{X('Debt', 'cash_pre', c.l)}))"
            ),
        ),
        Row(
            "rv_close",
            "Closing balance",
            f=lambda c: f"={X('Debt', 'rv_open', c.l)}+{X('Debt', 'rv_delta', c.l)}",
            open=lambda: f"={XA('Inputs', 'op_rv')}",
            bold=True,
        ),
        Row("rv_rate", "Interest rate", f=lambda c: f"={X('Inputs', 'rv_rate', c.l)}", fmt=RATE),
        Row(
            "rv_int",
            "Interest expense",
            f=lambda c: f"={X('Debt', 'rv_open', c.l)}*{X('Debt', 'rv_rate', c.l)}",
        ),
        _gap(),
        Row(
            "total",
            "Total debt",
            f=lambda c: f"={X('Debt', 'tl_close', c.l)}+{X('Debt', 'rv_close', c.l)}",
            open_same=True,
            bold=True,
        ),
    ]


# Checks sheet: key, label, formula builder (a 0/1 flag; 1 means the check failed).
def _tol() -> str:
    return XA("Inputs", "tol")


def _flag(expr_fn: Callable[[Col], str]) -> Callable[[Col], str]:
    return lambda c: f"=IF({expr_fn(c)},1,0)"


CHECKS: list[tuple[str, str, str, Callable[[Col], str]]] = [
    (
        "bs_balance",
        "BS balances",
        "Total assets = total liabilities and equity",
        _flag(lambda c: f"ABS({X('BS', 'assets', c.l)}-{X('BS', 'le', c.l)})>{_tol()}"),
    ),
    (
        "cash_tie",
        "CF cash = BS cash",
        "Ending cash on the cash flow statement equals cash on the balance sheet",
        _flag(lambda c: f"ABS({X('CF', 'end_cash', c.l)}-{X('BS', 'cash', c.l)})>{_tol()}"),
    ),
    (
        "re_roll",
        "Retained earnings roll",
        "Opening + net income - dividends = closing",
        _flag(
            lambda c: (
                f"ABS({X('BS', 're', c.p)}+{X('IS', 'ni', c.l)}+{X('CF', 'div', c.l)}"
                f"-{X('BS', 're', c.l)})>{_tol()}"
            )
        ),
    ),
    (
        "ppe_roll",
        "PP&E roll",
        "Opening + capex - depreciation = closing, using the statement lines",
        _flag(
            lambda c: (
                f"ABS({X('BS', 'ppe', c.p)}-{X('CF', 'capex', c.l)}-{X('IS', 'da', c.l)}"
                f"-{X('BS', 'ppe', c.l)})>{_tol()}"
            )
        ),
    ),
    (
        "tl_roll",
        "Term loan roll",
        "Opening balance in t = closing balance in t-1",
        _flag(lambda c: f"ABS({X('Debt', 'tl_open', c.l)}-{X('Debt', 'tl_close', c.p)})>{_tol()}"),
    ),
    (
        "rv_roll",
        "Revolver roll",
        "Opening balance in t = closing balance in t-1",
        _flag(lambda c: f"ABS({X('Debt', 'rv_open', c.l)}-{X('Debt', 'rv_close', c.p)})>{_tol()}"),
    ),
    (
        "tl_rate",
        "Term loan rate",
        "Interest / opening balance = input rate",
        lambda c: (
            f"=IF({X('Debt', 'tl_open', c.l)}>0,IF(ABS({X('IS', 'int_tl', c.l)}"
            f"/{X('Debt', 'tl_open', c.l)}-{X('Inputs', 'tl_rate', c.l)})"
            f">{XA('Inputs', 'rate_tol')},1,0),0)"
        ),
    ),
    (
        "rv_rate",
        "Revolver rate",
        "Interest / opening balance = input rate",
        lambda c: (
            f"=IF({X('Debt', 'rv_open', c.l)}>0,IF(ABS({X('IS', 'int_rv', c.l)}"
            f"/{X('Debt', 'rv_open', c.l)}-{X('Inputs', 'rv_rate', c.l)})"
            f">{XA('Inputs', 'rate_tol')},1,0),0)"
        ),
    ),
    (
        "tax_nonneg",
        "Tax >= 0",
        "Income tax is never negative (no refunds, no loss carry-forward)",
        _flag(lambda c: f"{X('Tax', 'tax', c.l)}<(-{_tol()})"),
    ),
    (
        "tax_eff",
        "Effective rate <= statutory",
        "Tax / EBT does not exceed the statutory rate when EBT is positive",
        lambda c: (
            f"=IF({X('Tax', 'ebt', c.l)}>0,IF({X('Tax', 'tax', c.l)}"
            f"/{X('Tax', 'ebt', c.l)}>{X('Inputs', 'tax_rate', c.l)}"
            f"+{XA('Inputs', 'rate_tol')},1,0),0)"
        ),
    ),
    (
        "rv_limit",
        "Revolver within limit",
        "Revolver closing balance between zero and the limit",
        _flag(
            lambda c: (
                f"OR({X('Debt', 'rv_close', c.l)}>{X('Inputs', 'rv_limit', c.l)}+{_tol()},"
                f"{X('Debt', 'rv_close', c.l)}<(-{_tol()}))"
            )
        ),
    ),
    (
        "min_cash",
        "Cash >= minimum",
        "Balance sheet cash is at least the minimum cash input",
        _flag(lambda c: f"{X('BS', 'cash', c.l)}<{X('Inputs', 'min_cash', c.l)}-{_tol()}"),
    ),
]
CHECK_KEYS = [k for k, _, _, _ in CHECKS]
CHECK_LABELS = {k: lab for k, lab, _, _ in CHECKS}
TOTAL_LETTER = "K"


def _checks() -> list[Row]:
    rows = [
        Row(
            key,
            label,
            f=fn,
            fmt=FLAG,
            note=note,
        )
        for key, label, note, fn in CHECKS
    ]
    rows.append(_gap())
    rows.append(
        Row(
            "flags",
            "Flags raised in the period",
            f=lambda c: f"=SUM({c.l}{FIRST_ROW}:{c.l}{FIRST_ROW + len(CHECKS) - 1})",
            fmt=FLAG,
            bold=True,
        )
    )
    return rows


# --- Valuation ------------------------------------------------------------------------------


def _fcst_only(row: Row) -> Row:
    row.first = len(YEARS) - len(FCST_YEARS)
    return row


def _dcf() -> list[Row]:
    def one(key: str, label: str, fn: Callable[[Col], str], fmt: str = NUM, **kw: Any) -> Row:
        return Row(key, label, f=fn, first=0, last=0, fmt=fmt, **kw)

    def two(key: str, label: str, fn: Callable[[Col], str], fmt: str = NUM, **kw: Any) -> Row:
        return Row(key, label, f=fn, first=0, last=1, fmt=fmt, **kw)

    def gordon_or_exit(g: Callable[[], str], x: Callable[[], str]) -> Callable[[Col], str]:
        return lambda c: g() if c.l == "C" else x()

    rows = [
        _h("Unlevered free cash flow"),
        _fcst_only(Row("ebit", "EBIT", f=lambda c: f"={X('IS', 'ebit', c.l)}")),
        _fcst_only(
            Row(
                "rate",
                "Statutory tax rate",
                f=lambda c: f"={X('Inputs', 'tax_rate', c.l)}",
                fmt=PCT,
            )
        ),
        _fcst_only(
            Row(
                "nopat",
                "NOPAT",
                f=lambda c: f"={X('DCF', 'ebit', c.l)}*(1-{X('DCF', 'rate', c.l)})",
            )
        ),
        _fcst_only(Row("da", "Add: depreciation", f=lambda c: f"={X('IS', 'da', c.l)}")),
        _fcst_only(Row("capex", "Less: capex", f=lambda c: f"={X('PPE', 'capex', c.l)}")),
        _fcst_only(Row("dnwc", "Less: increase in NWC", f=lambda c: f"={X('NWC', 'change', c.l)}")),
        _fcst_only(
            Row(
                "ufcf",
                "Unlevered free cash flow",
                f=lambda c: (
                    f"={X('DCF', 'nopat', c.l)}+{X('DCF', 'da', c.l)}-{X('DCF', 'capex', c.l)}"
                    f"-{X('DCF', 'dnwc', c.l)}"
                ),
                bold=True,
            )
        ),
        _gap(),
        _h("Discounting"),
        one("wacc", "WACC", lambda c: f"={XA('Inputs', 'wacc')}", RATE),
        one("g", "Terminal growth", lambda c: f"={XA('Inputs', 'g')}", RATE),
        one("mult", "Exit multiple", lambda c: f"={XA('Inputs', 'multiple')}", MULT),
        one("mid", "Mid-year convention (1 = on)", lambda c: f"={XA('Inputs', 'mid')}", "0"),
        _fcst_only(
            Row(
                "n",
                "Years from valuation date",
                f=lambda c: f"={c.l}${YEAR_ROW}-Inputs!${LAST_HIST_LETTER}${YEAR_ROW}",
                fmt="0",
            )
        ),
        _fcst_only(
            Row(
                "df",
                "Discount factor",
                f=lambda c: (
                    f"=(1+{XA('DCF', 'wacc')})^(-({X('DCF', 'n', c.l)}-0.5*{XA('DCF', 'mid')}))"
                ),
                fmt=FACTOR,
            )
        ),
        _fcst_only(
            Row("pv", "PV of UFCF", f=lambda c: f"={X('DCF', 'ufcf', c.l)}*{X('DCF', 'df', c.l)}")
        ),
        one(
            "pv_explicit",
            "PV of explicit-period UFCF",
            lambda c: (
                f"=SUM({FIRST_FCST}{ROWS[('DCF', 'pv')]}:{LAST_YEAR_LETTER}{ROWS[('DCF', 'pv')]})"
            ),
            bold=True,
        ),
        one(
            "ebitda_final",
            "EBITDA in final year",
            lambda c: f"=IS!{LAST_YEAR_LETTER}{ROWS[('IS', 'ebitda')]}",
        ),
        one(
            "ufcf_final",
            "UFCF in final year",
            lambda c: f"={LAST_YEAR_LETTER}{ROWS[('DCF', 'ufcf')]}",
        ),
        one(
            "n_final",
            "Years to end of final year",
            lambda c: f"={LAST_YEAR_LETTER}{ROWS[('DCF', 'n')]}",
            "0",
        ),
        _gap(),
        Row(
            "terminal_head",
            "Terminal value (discounted from the end of the final year)",
            header=True,
            texts=("Gordon growth", "Exit multiple"),
        ),
        two(
            "tv",
            "Terminal value",
            gordon_or_exit(
                lambda: (
                    f"={XA('DCF', 'ufcf_final')}*(1+{XA('DCF', 'g')})"
                    f"/({XA('DCF', 'wacc')}-{XA('DCF', 'g')})"
                ),
                lambda: f"={XA('DCF', 'ebitda_final')}*{XA('DCF', 'mult')}",
            ),
        ),
        two(
            "tv_pv",
            "PV of terminal value",
            lambda c: f"={X('DCF', 'tv', c.l)}*(1+{XA('DCF', 'wacc')})^(-{XA('DCF', 'n_final')})",
        ),
        two(
            "ev",
            "Enterprise value",
            lambda c: f"={XA('DCF', 'pv_explicit')}+{X('DCF', 'tv_pv', c.l)}",
            bold=True,
        ),
        two(
            "tv_share",
            "Terminal value share of EV",
            lambda c: f"={X('DCF', 'tv_pv', c.l)}/{X('DCF', 'ev', c.l)}",
            PCT,
        ),
        two(
            "implied_mult",
            "Implied exit multiple (TV / final-year EBITDA)",
            lambda c: f"={X('DCF', 'tv', c.l)}/{XA('DCF', 'ebitda_final')}",
            MULT,
        ),
        two(
            "implied_g",
            "Implied perpetual growth",
            gordon_or_exit(
                lambda: f"={XA('DCF', 'g')}",
                lambda: (
                    f"=({X('DCF', 'tv', 'D')}*{XA('DCF', 'wacc')}-{XA('DCF', 'ufcf_final')})"
                    f"/({X('DCF', 'tv', 'D')}+{XA('DCF', 'ufcf_final')})"
                ),
            ),
            RATE,
        ),
        _gap(),
        two(
            "net_debt",
            "Net debt at the valuation date",
            lambda c: f"=Debt!$E${ROWS[('Debt', 'total')]}-BS!$E${ROWS[('BS', 'cash')]}",
        ),
        two(
            "equity",
            "Implied equity value",
            lambda c: f"={X('DCF', 'ev', c.l)}-{X('DCF', 'net_debt', c.l)}",
            bold=True,
        ),
    ]
    return rows


SHEET_ORDER = (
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
)
SHEET_TITLES = {
    "Inputs": "Inputs and scenarios",
    "Revenue": "Revenue build: volume x price by segment",
    "IS": "Income statement",
    "BS": "Balance sheet",
    "CF": "Cash flow statement (indirect method)",
    "PPE": "Fixed assets: capex, depreciation by vintage, roll-forward",
    "NWC": "Net working capital from DSO, DIO and DPO",
    "Debt": "Debt schedule: term loan and revolver with cash sweep",
    "Tax": "Tax: MAX(0, EBT) x rate, no loss carry-forward",
    "DCF": "Discounted cash flow",
    "Sensitivity": "Enterprise value (Gordon growth): WACC x terminal growth",
    "Checks": "Integrity checks (0 = pass, 1 = fail)",
}

SPECS: dict[str, list[Row]] = {
    "Inputs": _inputs(),
    "Revenue": _revenue(),
    "IS": _is(),
    "BS": _bs(),
    "CF": _cf(),
    "PPE": _ppe(),
    "NWC": _nwc(),
    "Debt": _debt(),
    "Tax": _tax(),
    "DCF": _dcf(),
    "Checks": _checks(),
}

for _sheet, _rows in SPECS.items():
    for _i, _row in enumerate(_rows):
        if _row.key:
            ROWS[(_sheet, _row.key)] = FIRST_ROW + _i

# Sensitivity has a fixed hand-drawn layout (see sensitivity.py); its anchors live here.
GRID_AXIS_ROW = 5
GRID_FIRST_ROW = 6
GRID_SIZE = 5
HELPER_FIRST_ROW = GRID_FIRST_ROW + GRID_SIZE + 4
GRID_LETTERS = "CDEFG"
