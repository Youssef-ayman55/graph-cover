# Hidden cover cases: run.py against the reference

Every result here was written by `python hidden_tests/run_hidden.py` with the submitted `run.py` (no other code).  Exact match = the output equals the reference line for line (trailing spaces and blank lines at the end ignored).

| case | nodes | command | our AREA | reference AREA | our DELAY | reference DELAY | exact match | run.py time (s) |
|---|---|---|---|---|---|---|---|---|
| mixed | 15 | `run.py map` | 25 | 25 | - | - | PASS | 0.17 |
| tie | 13 | `run.py map` | 15 | 15 | - | - | PASS | 0.16 |
| adder | 18 | `run.py map` | 22 | 22 | - | - | PASS | 0.17 |
| dmix | 30 | `run.py delay` | 39 | 39 | 8 | 8 | PASS | 0.17 |

4 of 4 hidden cases match the reference exactly.

Pictures: `<case>.svg` (`run.py draw` of each output); outputs: `<case>.out`; references: `<case>.expected`.

Official grader (`grade.py cover --sub . --tests <the full test set>`, hidden cases included), last lines; the full report is `grade.txt`:

```
  visualization           2/2   10.0 / 10
  total                         50.0 / 50
cover final submission: 12/12 passed
```
