"""Recalculate a workbook with the `formulas` engine, one scenario at a time."""

from __future__ import annotations

import contextlib
import io
import numbers
import re
import warnings
from pathlib import Path
from typing import Any

from .layout import ROWS

_KEY = re.compile(r"^'\[(?P<book>[^\]]+)\](?P<sheet>[^']+)'!(?P<cell>[A-Z]+\d+)$")


class Values:
    """Recalculated cell values, addressed by sheet name and A1 address."""

    def __init__(self, cells: dict[tuple[str, str], Any]) -> None:
        self._cells = cells

    def get(self, sheet: str, address: str) -> Any:
        return self._cells[(sheet.upper(), address.replace("$", ""))]

    def num(self, sheet: str, address: str) -> float:
        value = self.get(sheet, address)
        if isinstance(value, bool) or not isinstance(value, numbers.Real):
            raise TypeError(f"{sheet}!{address} is not numeric: {value!r}")
        return float(value)

    def line(self, sheet: str, key: str, letters: str) -> list[float]:
        row = ROWS[(sheet, key)]
        return [self.num(sheet, f"{c}{row}") for c in letters]

    def errors(self) -> list[tuple[str, str, str]]:
        """Cells whose value is an Excel error."""
        return [
            (sheet, address, str(value))
            for (sheet, address), value in self._cells.items()
            if isinstance(value, str) and value.startswith("#") or type(value).__name__ == "XlError"
        ]

    def items(self):
        return self._cells.items()


def _scalar(value: Any) -> Any:
    try:
        return value[0][0]
    except (TypeError, IndexError):
        return value


class Recalculator:
    """Compile a workbook once, then evaluate it under different inputs."""

    def __init__(self, path: str | Path) -> None:
        import formulas

        self.path = Path(path)
        with warnings.catch_warnings(), contextlib.redirect_stderr(io.StringIO()):
            warnings.simplefilter("ignore")
            self._model = formulas.ExcelModel().loads(str(self.path)).finish(circular=False)

    def _address(self, sheet: str, key: str) -> str:
        return f"'[{self.path.name}]{sheet.upper()}'!C{ROWS[(sheet, key)]}"

    def run(self, scenario: int = 1, mid_year: int | None = None) -> Values:
        inputs = {self._address("Inputs", "scenario"): scenario}
        if mid_year is not None:
            inputs[self._address("Inputs", "mid")] = mid_year
        with warnings.catch_warnings(), contextlib.redirect_stderr(io.StringIO()):
            warnings.simplefilter("ignore")
            solution = self._model.calculate(inputs=inputs)
        cells: dict[tuple[str, str], Any] = {}
        for key, value in solution.items():
            match = _KEY.match(key)
            if match is None:
                continue
            cells[(match["sheet"].upper(), match["cell"])] = _scalar(getattr(value, "value", value))
        return Values(cells)
