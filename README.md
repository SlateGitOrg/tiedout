# tiedout

[![CI](https://github.com/SlateGitOrg/tiedout/actions/workflows/ci.yml/badge.svg)](https://github.com/SlateGitOrg/tiedout/actions/workflows/ci.yml)

![tiedout](assets/hero.png)

tiedout builds a five-year three-statement model and DCF as a live-formula Excel workbook, then tests the workbook's own integrity checks. Eight classic modelling errors are injected into the formulas one at a time. Each mutant is recalculated under a base and a downside scenario and linted, and a kill matrix shows which named check caught which error. The model is also computed in plain Python and the recalculated workbook has to agree with it to the dollar. All data is synthetic.

## The problem

FP&A and corporate development teams at a private-equity-backed contract packaging manufacturer keep a five-year three-statement model and DCF for refinancing and add-on acquisitions. The costly errors are rarely the assumptions. They are broken links: a balance sheet forced to balance with a plug, a working-capital change with the wrong sign, a number typed over a formula. Every model has a checks tab, but nobody has shown which errors those checks actually catch. This project does that for one model, and the answer is not "all of them": a cash plug hides from the balance check, a pasted value that equals the formula's result changes no number, and a missing tax floor is invisible until a loss year.

## How it works

```mermaid
flowchart TD
    Y["assumptions/base.yaml<br/>validated by pydantic"] --> B["build<br/>openpyxl writes live formulas"]
    Y --> R["tiedout.reference<br/>the same model in plain Python"]
    B --> W["model.xlsx<br/>12 sheets, 12 checks"]
    W --> C["recalculate with formulas<br/>scenario cell set to base, then downside"]
    R --> V["verify<br/>compare to the reference, print Checks summary"]
    C --> V
    W --> M["mutate<br/>8 mutations rewrite formula strings"]
    M --> X["mutant workbooks"]
    X --> K["recalculate under both scenarios<br/>read the Checks sheet"]
    X --> L["lint"]
    K --> T["kill matrix<br/>mutation x check x scenario"]
    L --> T
    A["any .xlsx"] --> L
    L --> F["findings: sheet, cell, rule, message"]
```

The workbook has the sheets `Inputs`, `Revenue`, `IS`, `BS`, `CF`, `PPE`, `NWC`, `Debt`, `Tax`, `DCF`, `Sensitivity` and `Checks`. One cell on `Inputs` (1 = base, 2 = downside) selects the scenario through `INDEX`. Everything outside `Inputs` is a formula.

## Quick start

```bash
uv venv --python 3.12 .venv            # any Python 3.11+ works
uv pip install --python .venv/bin/python -e ".[dev]"

.venv/bin/tiedout build --out out/model.xlsx     # write the workbook
.venv/bin/tiedout verify out/model.xlsx          # recalculate both scenarios, compare to the reference
.venv/bin/tiedout mutate                         # kill matrix; exit code 1 if a mutant survives
.venv/bin/tiedout lint examples/broken_model.xlsx
.venv/bin/pytest -q
```

`lint` works on any workbook, not only this model. It exits 1 when it finds something. To regenerate the committed inputs and the broken example:

```bash
.venv/bin/python scripts/generate_assumptions.py
.venv/bin/python scripts/make_broken_example.py
```

## Example output

Every figure below was printed by the commands above on the seeded data. Amounts are US dollars.

`tiedout verify out/model.xlsx`, summary of each scenario (all 12 checks are 0 in all 8 periods in both; the largest gap to the Python reference is under one cent):

| | base | downside |
|---|---:|---:|
| revenue 2030 | 308,656,803 | 246,297,008 |
| EBITDA 2030 | 48,658,574 | 35,500,658 |
| net income 2030 | 21,033,797 | 11,118,683 |
| ending cash 2030 | 12,000,000 | 12,000,000 |
| total debt 2030 | 44,992,673 | 64,223,294 |
| enterprise value (Gordon growth) | 287,966,072 | 206,842,692 |
| terminal value share of EV | 73.8% | 74.7% |
| enterprise value (exit multiple) | 328,394,850 | 236,983,938 |

`tiedout mutate` (`x` = caught, `.` = not caught; the linter result does not depend on the scenario):

```text
mutation  scenario  C1  C2  C3  C4  C5  C6  C7  C8  C9  C10  C11  C12  LINT  killed
M1        base      x   .   .   .   .   .   .   .   .   .    .    .    .     yes
M1        downside  x   .   .   .   .   .   .   .   .   .    .    .    .     yes
M2        base      .   x   .   .   .   .   .   .   .   .    .    x    .     yes
M2        downside  .   x   .   .   .   .   .   .   .   .    .    x    .     yes
M3        base      x   .   .   x   .   .   .   .   .   .    .    .    x     yes
M3        downside  x   .   .   x   .   .   .   .   .   .    .    .    x     yes
M4        base      .   .   .   .   .   .   x   .   .   .    .    .    .     yes
M4        downside  .   .   .   .   .   .   x   .   .   .    .    .    .     yes
M5        base      .   .   .   .   .   .   .   .   .   .    .    .    x     yes
M5        downside  .   .   .   .   .   .   .   .   .   .    .    .    x     yes
M6        base      x   .   .   x   .   .   .   .   .   .    .    x    .     yes
M6        downside  x   .   .   x   .   .   .   .   .   .    .    x    .     yes
M7        base      .   .   .   .   .   .   .   .   .   .    .    .    .     no
M7        downside  .   .   .   .   .   .   .   .   x   .    .    .    .     yes
M8        base      x   .   .   .   x   .   .   .   .   .    .    .    .     yes
M8        downside  x   .   .   .   x   .   .   .   .   .    .    .    .     yes

Checks:
   C1  BS balances
   C2  CF cash = BS cash
   C3  Retained earnings roll
   C4  PP&E roll
   C5  Term loan roll
   C6  Revolver roll
   C7  Term loan rate
   C8  Revolver rate
   C9  Tax >= 0
  C10  Effective rate <= statutory
  C11  Revolver within limit
  C12  Cash >= minimum
  LINT  static linter (any finding)

Mutations:
  M1  Sign of the change in NWC flipped in the cash flow statement
  M2  M1 plus balance sheet cash replaced by a plug (liabilities and equity less other assets)
  M3  Income statement D&A hardcoded to the 2025 value
  M4  Term loan interest uses the revolver rate
  M5  One forecast revenue cell overwritten by its own base-case value
  M6  Capex subtracted twice in the cash flow statement
  M7  MAX(0, ...) tax floor removed
  M8  Opening term loan in year t linked to the closing balance of t-2

Clean model: no flags, no lint findings. Killed 8/8 mutants.
```

M7 survives the base scenario by construction and is killed only in the downside, so the 8/8 kill rate counts both scenarios together.

`tiedout lint examples/broken_model.xlsx`:

```text
sheet         cell    rule          message
Forecast      E5      hardcode      constant 1124864 among formulas
Forecast      D7      inconsistent  formula differs from the 4 other formulas in its row (=D5-D8)
Forecast      B19     empty-ref     refers to empty cell Forecast!B18
3 finding(s)
```

## Design decisions

- **Interest on opening balances, no circularity.** Average-balance interest needs iterative calculation, which recalculation engines handle inconsistently, and a circular model makes a mutation test ambiguous because the loop can mask an error. Opening-balance interest overstates interest on a balance that is being repaid and understates it on a growing revolver; the choice is stated on the `IS` sheet.
- **Historical years run through the same formulas.** Only the end-2022 balance sheet is typed. 2023-2025 are driven by observed volume and price growth, margins, days, capex and debt service, so the historical statements balance and tie because the model does, and every row has one formula across all eight columns. The cost is that the historical statements are not independent data to reconcile against.
- **Reference model and workbook share equations, not code.** The plain-Python model in `tiedout.reference` is written without any spreadsheet types and compared on 13 statement lines, seven DCF outputs and the 25 sensitivity cells. It catches transcription errors in formulas, but a conceptual error made in both would not be found.
- **No Excel data table for the sensitivity grid.** Data tables are not evaluated by any recalculation engine, so the grid is built from helper rows of discount factors and `SUMPRODUCT`. Each cell is a closed-form EV, which is auditable and testable, at the cost of repeating the Gordon formula.
- **Tax is `MAX(0, EBT) x rate` with no loss carry-forward.** A loss year creates no tax asset. This overstates tax paid after a loss; it is documented on the `Tax` sheet and it is exactly the simplification the tax-floor check (C9) needs in order to be meaningful.
- **The linter reports only unambiguous breaks.** An inconsistent formula is flagged only when it differs from the row's majority and both neighbours match the majority. Opening-balance columns and the first forecast year legitimately differ, so edge cells and runs of two or more are left alone. That means a whole-row mutation such as M1 is invisible to the linter by design; the checks catch it.
- **Terminal values are discounted from the end of the final year under both methods.** The mid-year convention applies to the explicit-period flows only. This keeps the implied exit multiple exactly Gordon TV divided by final-year EBITDA, and is slightly conservative for the Gordon value.

## Testing

```bash
.venv/bin/pytest -q
```

91 tests, offline. They assert the clean model raises no flag in any of 8 periods under both scenarios; that revenue, EBITDA, net income, ending cash, total debt, UFCF and enterprise value match the reference within $1; the expected catching checks for every mutation (M2 not caught by the balance check but caught by the cash tie, M5 only by the linter, M7 only in the downside); that the five checks no mutation triggers can still fire on a purpose-built error; the sensitivity grid (centre equals base EV, monotone in every row and column); the mid-year identity `PV(on) = PV(off) x (1 + WACC)^0.5`; the implied exit multiple against a hand calculation; that every formula uses only whitelisted functions and no recalculated cell is an Excel error; and that two builds agree cell by cell. The linter has its own tests, including one that evaluates every whitelisted function in the recalculation engine. A full run takes well under a minute because each mutant workbook is compiled by the `formulas` engine.

## Project layout

```text
assumptions/base.yaml          seeded synthetic inputs, validated on load
examples/broken_model.xlsx     three planted lint errors
scripts/generate_assumptions.py
scripts/make_broken_example.py
src/tiedout/
  assumptions.py               pydantic schema and loader
  history.py                   seeded driver model that writes the YAML
  reference.py                 the model in plain Python
  layout.py                    row specifications for every sheet, and the check definitions
  builder.py                   writes the workbook
  recalc.py                    recalculation with the formulas engine
  verify.py                    workbook vs reference, Checks summary
  mutations.py                 the eight mutations and the kill matrix
  lint.py                      static linter
  cli.py                       build, verify, mutate, lint
tests/
```

## License

MIT. See `LICENSE`.
