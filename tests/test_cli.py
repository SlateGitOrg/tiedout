from __future__ import annotations

from pathlib import Path

from openpyxl import load_workbook
from typer.testing import CliRunner

from tiedout.cli import app

runner = CliRunner()
ROOT = Path(__file__).resolve().parents[1]


def test_build_writes_the_workbook(tmp_path):
    out = tmp_path / "nested" / "m.xlsx"
    result = runner.invoke(app, ["build", "--out", str(out)])
    assert result.exit_code == 0, result.output
    assert load_workbook(out).sheetnames[0] == "Inputs"


def test_verify_prints_checks_and_passes_on_the_clean_model(model_path):
    result = runner.invoke(app, ["verify", model_path])
    assert result.exit_code == 0, result.output
    assert "Scenario: base" in result.output and "Scenario: downside" in result.output
    assert result.output.count("Result: PASS") == 2
    assert "BS balances" in result.output


def test_lint_exits_one_and_lists_the_planted_errors():
    result = runner.invoke(app, ["lint", str(ROOT / "examples" / "broken_model.xlsx")])
    assert result.exit_code == 1
    assert "3 finding(s)" in result.output
    assert "hardcode" in result.output and "empty-ref" in result.output


def test_lint_on_the_clean_model_exits_zero(model_path):
    result = runner.invoke(app, ["lint", model_path])
    assert result.exit_code == 0
    assert "no findings" in result.output


def test_mutate_exits_one_when_a_mutant_survives_and_uses_the_given_assumptions(
    tmp_path, monkeypatch
):
    import yaml

    from tiedout import cli
    from tiedout.assumptions import DEFAULT_PATH
    from tiedout.layout import ROWS
    from tiedout.mutations import Mutation, run_mutation_tests

    data = yaml.safe_load(DEFAULT_PATH.read_text())
    data["dcf"]["wacc"] = 0.10
    custom = tmp_path / "custom.yaml"
    custom.write_text(yaml.safe_dump(data))

    noop = Mutation("N0", "Changes nothing", lambda wb, ctx: None)
    monkeypatch.setattr(
        cli,
        "run_mutation_tests",
        lambda a, keep_dir=None: run_mutation_tests(a, keep_dir=keep_dir, mutations=(noop,)),
    )
    keep = tmp_path / "kept"
    result = runner.invoke(app, ["mutate", "--assumptions", str(custom), "--keep", str(keep)])
    assert result.exit_code == 1, result.output
    assert "Survivor: N0" in result.output
    assert "Killed 0/1 mutants" in result.output
    clean = load_workbook(keep / "clean.xlsx")
    assert clean["Inputs"][f"C{ROWS[('Inputs', 'wacc')]}"].value == 0.10
