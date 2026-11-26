from __future__ import annotations

import pytest

from tiedout.assumptions import Assumptions, load_assumptions
from tiedout.builder import build
from tiedout.mutations import KillMatrix, run_mutation_tests
from tiedout.recalc import Recalculator, Values


@pytest.fixture(scope="session")
def assumptions() -> Assumptions:
    return load_assumptions()


@pytest.fixture(scope="session")
def model_path(tmp_path_factory) -> str:
    return str(build(tmp_path_factory.mktemp("model") / "model.xlsx"))


@pytest.fixture(scope="session")
def recalc(model_path) -> Recalculator:
    return Recalculator(model_path)


@pytest.fixture(scope="session")
def base(recalc) -> Values:
    return recalc.run(scenario=1)


@pytest.fixture(scope="session")
def downside(recalc) -> Values:
    return recalc.run(scenario=2)


@pytest.fixture(scope="session")
def scenario_values(base, downside) -> dict[str, Values]:
    return {"base": base, "downside": downside}


@pytest.fixture(scope="session")
def kill_matrix(assumptions) -> KillMatrix:
    return run_mutation_tests(assumptions)
