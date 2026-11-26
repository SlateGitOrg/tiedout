"""Mutation testing for the model's own integrity checks.

Each mutation rewrites formulas the way a rushed analyst would break them. The mutated workbook
is recalculated under both scenarios and linted. A mutant is killed when at least one check
flag (or the linter) fires; the kill matrix records which one, per scenario.
"""

from __future__ import annotations

import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from openpyxl import Workbook, load_workbook

from .assumptions import SCENARIOS, Assumptions
from .builder import write_workbook
from .layout import CHECK_KEYS, FIRST_FCST, ROWS, YEAR_LETTERS
from .lint import Finding, lint_workbook
from .recalc import Recalculator
from .reference import compute
from .verify import check_flags

LINT = "lint"
FORECAST_LETTERS = YEAR_LETTERS[YEAR_LETTERS.index(FIRST_FCST) :]


@dataclass(frozen=True)
class Context:
    assumptions: Assumptions

    def base_value(self, key: str, year: int) -> float:
        return compute(self.assumptions, "base").line(key, year)


def _cell(wb: Workbook, sheet: str, key: str, letter: str):
    return wb[sheet][f"{letter}{ROWS[(sheet, key)]}"]


def _prev(letter: str, back: int = 1) -> str:
    return YEAR_LETTERS[YEAR_LETTERS.index(letter) - back]


def _flip_nwc_sign(wb: Workbook, ctx: Context) -> None:
    for letter in FORECAST_LETTERS:
        cell = _cell(wb, "CF", "dnwc", letter)
        assert cell.value.startswith("=-")
        cell.value = "=" + cell.value[2:]


def _flip_and_plug_cash(wb: Workbook, ctx: Context) -> None:
    _flip_nwc_sign(wb, ctx)
    for letter in FORECAST_LETTERS:
        le, ar, inv, ppe = (ROWS[("BS", k)] for k in ("le", "ar", "inv", "ppe"))
        _cell(
            wb, "BS", "cash", letter
        ).value = f"={letter}{le}-{letter}{ar}-{letter}{inv}-{letter}{ppe}"


def _hardcode_da(wb: Workbook, ctx: Context) -> None:
    value = ctx.base_value("da", 2025)
    for letter in FORECAST_LETTERS:
        _cell(wb, "IS", "da", letter).value = value


def _term_loan_uses_revolver_rate(wb: Workbook, ctx: Context) -> None:
    for letter in FORECAST_LETTERS:
        _cell(
            wb, "Debt", "tl_int", letter
        ).value = f"={letter}{ROWS[('Debt', 'tl_open')]}*{letter}{ROWS[('Debt', 'rv_rate')]}"


def _paste_revenue(wb: Workbook, ctx: Context) -> None:
    _cell(wb, "Revenue", "total", "G").value = ctx.base_value("revenue", 2027)


def _capex_twice(wb: Workbook, ctx: Context) -> None:
    for letter in FORECAST_LETTERS:
        ref = f"PPE!{letter}{ROWS[('PPE', 'capex')]}"
        _cell(wb, "CF", "capex", letter).value = f"=-{ref}-{ref}"


def _drop_tax_floor(wb: Workbook, ctx: Context) -> None:
    for letter in FORECAST_LETTERS:
        ebt, rate = ROWS[("Tax", "ebt")], ROWS[("Tax", "rate")]
        _cell(wb, "Tax", "tax", letter).value = f"={letter}{ebt}*{letter}{rate}"


def _opening_debt_two_years_back(wb: Workbook, ctx: Context) -> None:
    for letter in FORECAST_LETTERS:
        _cell(
            wb, "Debt", "tl_open", letter
        ).value = f"={_prev(letter, 2)}{ROWS[('Debt', 'tl_close')]}"


@dataclass(frozen=True)
class Mutation:
    id: str
    title: str
    apply: Callable[[Workbook, Context], None]


CATALOGUE: tuple[Mutation, ...] = (
    Mutation("M1", "Sign of the change in NWC flipped in the cash flow statement", _flip_nwc_sign),
    Mutation(
        "M2",
        "M1 plus balance sheet cash replaced by a plug (liabilities and equity less other assets)",
        _flip_and_plug_cash,
    ),
    Mutation("M3", "Income statement D&A hardcoded to the 2025 value", _hardcode_da),
    Mutation("M4", "Term loan interest uses the revolver rate", _term_loan_uses_revolver_rate),
    Mutation(
        "M5", "One forecast revenue cell overwritten by its own base-case value", _paste_revenue
    ),
    Mutation("M6", "Capex subtracted twice in the cash flow statement", _capex_twice),
    Mutation("M7", "MAX(0, ...) tax floor removed", _drop_tax_floor),
    Mutation(
        "M8",
        "Opening term loan in year t linked to the closing balance of t-2",
        _opening_debt_two_years_back,
    ),
)


@dataclass
class MutantResult:
    mutation: Mutation
    # scenario -> column key (a check key or "lint") -> caught
    caught: dict[str, dict[str, bool]] = field(default_factory=dict)
    findings: list[Finding] = field(default_factory=list)

    def catchers(self, scenario: str) -> set[str]:
        return {k for k, hit in self.caught[scenario].items() if hit}

    @property
    def killed(self) -> bool:
        return any(self.catchers(s) for s in self.caught)


@dataclass
class KillMatrix:
    results: list[MutantResult]
    clean_flags: dict[str, int]  # scenario -> number of flags raised on the clean model
    clean_findings: list[Finding]

    @property
    def survivors(self) -> list[Mutation]:
        return [r.mutation for r in self.results if not r.killed]

    @property
    def clean(self) -> bool:
        return not self.clean_findings and not any(self.clean_flags.values())

    @property
    def ok(self) -> bool:
        return self.clean and not self.survivors

    def result(self, mutation_id: str) -> MutantResult:
        return next(r for r in self.results if r.mutation.id == mutation_id)


def apply_mutation(source: Path, mutation: Mutation, target: Path, ctx: Context) -> Path:
    """Write a mutated copy of ``source`` to ``target``."""
    wb = load_workbook(source)
    mutation.apply(wb, ctx)
    wb.save(target)
    return target


def _score(path: Path) -> tuple[dict[str, dict[str, bool]], list[Finding]]:
    recalc = Recalculator(path)
    findings = lint_workbook(path)
    caught: dict[str, dict[str, bool]] = {}
    for number, scenario in enumerate(SCENARIOS, start=1):
        flags = check_flags(recalc.run(scenario=number))
        row = {key: any(v > 0 for v in flags[key]) for key in CHECK_KEYS}
        row[LINT] = bool(findings)
        caught[scenario] = row
    return caught, findings


def run_mutation_tests(
    assumptions: Assumptions,
    keep_dir: str | Path | None = None,
    mutations: tuple[Mutation, ...] = CATALOGUE,
) -> KillMatrix:
    """Build the clean model, mutate it and score every mutant."""
    ctx = Context(assumptions)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(keep_dir) if keep_dir else Path(tmp)
        work.mkdir(parents=True, exist_ok=True)
        clean_path = work / "clean.xlsx"
        write_workbook(assumptions, clean_path)
        clean_caught, clean_findings = _score(clean_path)
        clean_flags = {s: sum(1 for hit in row.values() if hit) for s, row in clean_caught.items()}
        results = []
        for mutation in mutations:
            path = apply_mutation(clean_path, mutation, work / f"{mutation.id}.xlsx", ctx)
            caught, findings = _score(path)
            results.append(MutantResult(mutation, caught, findings))
    return KillMatrix(results, clean_flags, clean_findings)


def format_kill_matrix(matrix: KillMatrix) -> str:
    """Plain-text kill matrix: one row per mutation and scenario, one column per check."""
    from .layout import CHECK_LABELS

    codes = {key: f"C{i}" for i, key in enumerate(CHECK_KEYS, start=1)}
    columns = [*CHECK_KEYS, LINT]
    header = ["mutation", "scenario", *(codes.get(k, "LINT") for k in columns), "killed"]
    rows = [header]
    for result in matrix.results:
        for scenario in SCENARIOS:
            hits = result.caught[scenario]
            rows.append(
                [
                    result.mutation.id,
                    scenario,
                    *("x" if hits[k] else "." for k in columns),
                    "yes" if result.catchers(scenario) else "no",
                ]
            )
    widths = [max(len(r[i]) for r in rows) for i in range(len(header))]
    lines = ["  ".join(cell.ljust(widths[i]) for i, cell in enumerate(r)) for r in rows]
    legend = ["", "Checks:"]
    legend += [f"  {codes[k]:>3}  {CHECK_LABELS[k]}" for k in CHECK_KEYS]
    legend += ["  LINT  static linter (any finding)", "", "Mutations:"]
    legend += [f"  {r.mutation.id}  {r.mutation.title}" for r in matrix.results]
    return "\n".join([*lines, *legend])
