"""Command line: build, verify, mutate, lint."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from .assumptions import load_assumptions
from .builder import build as build_workbook
from .layout import CHECK_KEYS, CHECK_LABELS
from .lint import lint_workbook
from .mutations import format_kill_matrix, run_mutation_tests
from .verify import Verification, verify_workbook

app = typer.Typer(add_completion=False, no_args_is_help=True, help=__doc__)

AssumptionsOpt = Annotated[
    Path | None, typer.Option("--assumptions", "-a", help="Assumptions YAML file.")
]


def _money(value: float) -> str:
    return f"{value:,.0f}"


def _print_verification(result: Verification) -> None:
    typer.echo(f"Scenario: {result.scenario}")
    typer.echo("  Checks (flags raised over 2023-2030, 0 = pass)")
    for key in CHECK_KEYS:
        typer.echo(f"    {CHECK_LABELS[key]:<28} {int(sum(result.flags[key]))}")
    typer.echo(f"  Largest gap to the Python reference: {result.worst_diff:.6f} USD")
    for comparison in result.comparisons:
        typer.echo(
            f"    {comparison.name:<32} {comparison.max_abs_diff:>12.6f}  ({comparison.worst})"
        )
    if result.error_cells:
        typer.echo(f"  Excel error values: {len(result.error_cells)}")
    typer.echo("  Summary")
    for name, value in result.summary.items():
        shown = f"{value:.1%}" if "share" in name else _money(value)
        typer.echo(f"    {name:<32} {shown:>16}")
    typer.echo(f"  Result: {'PASS' if result.ok else 'FAIL'}")


@app.command()
def build(
    out: Annotated[Path, typer.Option("--out", "-o", help="Workbook to write.")] = Path(
        "out/model.xlsx"
    ),
    assumptions: AssumptionsOpt = None,
) -> None:
    """Write the live-formula workbook."""
    path = build_workbook(out, assumptions)
    typer.echo(f"wrote {path}")


@app.command()
def verify(
    workbook: Annotated[Path, typer.Argument(help="Workbook made by `build`.")] = Path(
        "out/model.xlsx"
    ),
    assumptions: AssumptionsOpt = None,
) -> None:
    """Recalculate under both scenarios, compare with the reference, print the Checks summary."""
    results = verify_workbook(workbook, load_assumptions(assumptions))
    for result in results:
        _print_verification(result)
    if not all(r.ok for r in results):
        raise typer.Exit(1)


@app.command()
def mutate(
    assumptions: AssumptionsOpt = None,
    keep: Annotated[
        Path | None, typer.Option("--keep", help="Directory to keep mutant workbooks in.")
    ] = None,
) -> None:
    """Apply the eight mutations and print the kill matrix. Exit 1 if a mutant survives."""
    matrix = run_mutation_tests(load_assumptions(assumptions), keep_dir=keep)
    typer.echo(format_kill_matrix(matrix))
    typer.echo("")
    typer.echo(
        f"Clean model: {'no flags, no lint findings' if matrix.clean else 'NOT CLEAN'}. "
        f"Killed {len(matrix.results) - len(matrix.survivors)}/{len(matrix.results)} mutants."
    )
    for mutation in matrix.survivors:
        typer.echo(f"Survivor: {mutation.id} {mutation.title}")
    if not matrix.ok:
        raise typer.Exit(1)


@app.command()
def lint(workbook: Annotated[Path, typer.Argument(help="Any .xlsx workbook.")]) -> None:
    """Static lint: hardcodes in formula rows, inconsistent rows, empty references, functions."""
    findings = lint_workbook(workbook)
    if not findings:
        typer.echo("no findings")
        return
    typer.echo(f"{'sheet':<14}{'cell':<8}{'rule':<14}message")
    for f in findings:
        typer.echo(f"{f.sheet:<14}{f.cell:<8}{f.rule:<14}{f.message}")
    typer.echo(f"{len(findings)} finding(s)")
    raise typer.Exit(1)
