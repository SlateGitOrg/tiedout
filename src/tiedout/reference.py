"""The same model in plain Python.

This is the oracle the recalculated workbook is compared against. It follows the workbook's
equations one for one, with no spreadsheet engine involved:

* interest accrues on opening balances, so there is no circular reference;
* depreciation is straight-line by capex vintage, starting the year after the spend;
* tax is MAX(0, EBT) x rate with no loss carry-forward;
* the revolver draws to hold minimum cash and repays from surplus cash (a full sweep).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .assumptions import BASE_YEAR, FCST_YEARS, SEGMENTS, YEARS, Assumptions

N = len(YEARS)
N_HIST = 3


@dataclass
class ReferenceResult:
    scenario: str
    # Annual lines, one value per year in YEARS (2023-2030).
    lines: dict[str, list[float]] = field(default_factory=dict)
    # Scalar DCF outputs and the sensitivity grid.
    dcf: dict[str, float] = field(default_factory=dict)
    grid: list[list[float]] = field(default_factory=list)
    wacc_axis: list[float] = field(default_factory=list)
    growth_axis: list[float] = field(default_factory=list)

    def line(self, key: str, year: int) -> float:
        return self.lines[key][YEARS.index(year)]


def compute(
    a: Assumptions, scenario: str = "base", mid_year: bool | None = None
) -> ReferenceResult:
    """Run the three statements and the DCF for one scenario."""
    mid = a.dcf.mid_year if mid_year is None else mid_year
    out = ReferenceResult(scenario)
    L = out.lines

    def put(key: str, values: list[float]) -> None:
        L[key] = values

    # Revenue: volume x price, by segment.
    seg_rev = {}
    for seg in SEGMENTS:
        vol, price = a.segments[seg].volume_millions, a.segments[seg].price
        vg = a.volume_growth[seg].values(scenario)
        pg = a.price_growth[seg].values()
        revs = []
        for t in range(N):
            vol *= 1 + vg[t]
            price *= 1 + pg[t]
            revs.append(vol * price * a.unit_scale)
        seg_rev[seg] = revs
        put(f"revenue_{seg}", revs)
    revenue = [sum(seg_rev[s][t] for s in SEGMENTS) for t in range(N)]
    put("revenue", revenue)

    gm = a.gross_margin.values(scenario)
    cogs = [revenue[t] * (1 - gm[t]) for t in range(N)]
    gross_profit = [revenue[t] - cogs[t] for t in range(N)]
    sga_fixed, prev = [], a.sga_fixed_opening
    for t in range(N):
        prev = prev * (1 + a.sga_fixed_growth.values()[t])
        sga_fixed.append(prev)
    sga = [sga_fixed[t] + revenue[t] * a.sga_variable_pct.values()[t] for t in range(N)]
    ebitda = [gross_profit[t] - sga[t] for t in range(N)]
    put("cogs", cogs)
    put("gross_profit", gross_profit)
    put("sga", sga)
    put("ebitda", ebitda)

    # Working capital.
    days = a.days_in_year
    ar = [revenue[t] * a.dso.values()[t] / days for t in range(N)]
    inv = [cogs[t] * a.dio.values()[t] / days for t in range(N)]
    ap = [cogs[t] * a.dpo.values()[t] / days for t in range(N)]
    nwc = [ar[t] + inv[t] - ap[t] for t in range(N)]
    nwc_open = a.opening.accounts_receivable + a.opening.inventory - a.opening.accounts_payable
    d_nwc = [nwc[t] - (nwc[t - 1] if t else nwc_open) for t in range(N)]
    put("ar", ar)
    put("inventory", inv)
    put("ap", ap)
    put("nwc", nwc)
    put("change_nwc", d_nwc)

    # PP&E and depreciation.
    capex = [revenue[t] * a.capex_pct_revenue.values()[t] for t in range(N)]
    life = a.ppe.useful_life_years
    da = []
    for t in range(N):
        year = YEARS[t]
        existing = 0.0
        if year - BASE_YEAR <= a.ppe.existing_remaining_life_years:
            existing = a.opening.net_ppe / a.ppe.existing_remaining_life_years
        vintages = sum(capex[v] / life for v in range(N) if YEARS[v] < year <= YEARS[v] + life)
        da.append(existing + vintages)
    ppe, prev = [], a.opening.net_ppe
    for t in range(N):
        prev = prev + capex[t] - da[t]
        ppe.append(prev)
    put("capex", capex)
    put("da", da)
    put("ppe", ppe)

    # Sequential year loop: debt, tax, cash.
    tl_open_l, tl_close_l, tl_int_l, rv_open_l, rv_close_l, rv_int_l = [], [], [], [], [], []
    amort_l, delta_l = [], []
    interest_l, ebt_l, tax_l, ni_l, div_l = [], [], [], [], []
    cfo_l, cash_l, re_l = [], [], []
    tl_close, rv_close = a.opening.term_loan, a.opening.revolver
    cash, retained = a.opening.cash, a.opening.retained_earnings
    for t in range(N):
        tl_open, rv_open = tl_close, rv_close
        tl_int = tl_open * a.debt.term_loan_rate.values()[t]
        rv_int = rv_open * a.debt.revolver_rate.values()[t]
        interest = tl_int + rv_int
        ebit = ebitda[t] - da[t]
        ebt = ebit - interest
        tax = max(0.0, ebt) * a.tax_rate.values()[t]
        ni = ebt - tax
        dividends = max(0.0, ni) * a.dividend_payout.values()[t]
        cfo = ni + da[t] - d_nwc[t]
        amort = min(tl_open, a.debt.term_loan_amortisation.values()[t])
        cash_pre = cash + cfo - capex[t] - amort - dividends
        limit = a.debt.revolver_limit.values()[t]
        delta = max(-rv_open, min(limit - rv_open, a.debt.minimum_cash.values()[t] - cash_pre))
        tl_close = tl_open - amort
        rv_close = rv_open + delta
        cash = cash_pre + delta
        retained = retained + ni - dividends
        for lst, v in (
            (tl_open_l, tl_open), (tl_close_l, tl_close), (tl_int_l, tl_int),
            (rv_open_l, rv_open), (rv_close_l, rv_close), (rv_int_l, rv_int),
            (amort_l, amort), (delta_l, delta), (interest_l, interest), (ebt_l, ebt),
            (tax_l, tax), (ni_l, ni), (div_l, dividends), (cfo_l, cfo), (cash_l, cash),
            (re_l, retained),
        ):  # fmt: skip
            lst.append(v)
    put("term_loan_open", tl_open_l)
    put("term_loan", tl_close_l)
    put("term_loan_interest", tl_int_l)
    put("revolver_open", rv_open_l)
    put("revolver", rv_close_l)
    put("revolver_interest", rv_int_l)
    put("term_loan_amortisation", amort_l)
    put("revolver_draw", delta_l)
    put("interest", interest_l)
    put("ebt", ebt_l)
    put("tax", tax_l)
    put("net_income", ni_l)
    put("dividends", div_l)
    put("cfo", cfo_l)
    put("cash", cash_l)
    put("retained_earnings", re_l)
    put("total_debt", [tl_close_l[t] + rv_close_l[t] for t in range(N)])
    put("ebit", [ebitda[t] - da[t] for t in range(N)])

    # DCF at the end of 2025 over 2026-2030.
    fi = [YEARS.index(y) for y in FCST_YEARS]
    ufcf_all = [0.0] * N
    for t in fi:
        tax_rate = a.tax_rate.values()[t]
        ufcf_all[t] = L["ebit"][t] * (1 - tax_rate) + da[t] - capex[t] - d_nwc[t]
    put("ufcf", ufcf_all)
    ufcf = [ufcf_all[t] for t in fi]
    wacc, g = a.dcf.wacc, a.dcf.terminal_growth

    def pv_explicit(w: float) -> float:
        shift = 0.5 if mid else 0.0
        return sum(u * (1 + w) ** -(n + 1 - shift) for n, u in enumerate(ufcf))

    def ev_gordon(w: float, growth: float) -> float:
        tv = ufcf[-1] * (1 + growth) / (w - growth)
        return pv_explicit(w) + tv * (1 + w) ** -len(ufcf)

    pv = pv_explicit(wacc)
    tv_g = ufcf[-1] * (1 + g) / (wacc - g)
    tv_x = ebitda[fi[-1]] * a.dcf.exit_multiple
    df_n = (1 + wacc) ** -len(ufcf)
    ev_g, ev_x = pv + tv_g * df_n, pv + tv_x * df_n
    net_debt = L["total_debt"][N_HIST - 1] - cash_l[N_HIST - 1]
    out.dcf = {
        "pv_explicit": pv,
        "tv_gordon": tv_g,
        "tv_exit": tv_x,
        "ev_gordon": ev_g,
        "ev_exit": ev_x,
        "tv_share_gordon": tv_g * df_n / ev_g,
        "tv_share_exit": tv_x * df_n / ev_x,
        "implied_exit_multiple": tv_g / ebitda[fi[-1]],
        "implied_growth": (tv_x * wacc - ufcf[-1]) / (tv_x + ufcf[-1]),
        "net_debt": net_debt,
        "equity_gordon": ev_g - net_debt,
        "equity_exit": ev_x - net_debt,
    }
    out.wacc_axis = [wacc + k * a.dcf.wacc_step for k in (-2, -1, 0, 1, 2)]
    out.growth_axis = [g + k * a.dcf.growth_step for k in (-2, -1, 0, 1, 2)]
    out.grid = [[ev_gordon(w, gr) for gr in out.growth_axis] for w in out.wacc_axis]
    return out
