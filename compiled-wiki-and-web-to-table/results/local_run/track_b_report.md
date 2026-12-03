# Track B results

| metric | p1 | p2 | p3 |
|---|---|---|---|
| cell accuracy (attribute-averaged, empty = wrong) | 64.3% | 21.4% | 46.4% |
| output density | 93.8% | 34.4% | 71.9% |
| precision of filled cells | 60.0% | 54.5% | 56.5% |
| null recall (no value -> left empty) | 0.0% | 100.0% | 75.0% |
| fully-correct rows | 0.0% | 0.0% | 0.0% |
| accuracy easy | 50.0% | 33.3% | 75.0% |
| accuracy medium | 83.3% | 8.3% | 16.7% |
| accuracy hard | 50.0% | 25.0% | 50.0% |
| accuracy time-sensitive attributes | 75.0% | 0.0% | 0.0% |
| filled cells with a source | 100.0% | 100.0% | 100.0% |
| value literally in cited doc (categorical/date/retention) | 100.0% | 75.0% | 91.7% |
| searches | 32 | 4 | 15 |
| LLM calls | 32 | 4 | 23 |
| tokens | 21856 | 4552 | 14997 |

## Accuracy per attribute

| attribute | difficulty | p1 | p2 | p3 |
|---|---|---|---|---|
| owner_team | easy | 75.0% | 25.0% | 100.0% |
| refresh_hours | easy | 25.0% | 25.0% | 25.0% |
| contains_pii | easy | 50.0% | 50.0% | 100.0% |
| retention_days | medium | 100.0% | 0.0% | 0.0% |
| schema_version | medium | 50.0% | 0.0% | 0.0% |
| upstream_dataset | medium | 100.0% | 25.0% | 50.0% |
| slower_than_upstream | hard | 50.0% | 25.0% | 50.0% |
| deprecation_date | hard | - | - | - |

## Confidence calibration (accuracy of filled cells by confidence)

| pipeline | high | medium | low |
|---|---|---|---|
| p1 | 100.0% (n=1) | 68.0% (n=25) | - |
| p2 | - | 50.0% (n=6) | 60.0% (n=5) |
| p3 | - | 61.1% (n=18) | 50.0% (n=4) |

## Success criteria

| check | result | value |
|---|---|---|
| B1 accuracy: design >= P1 - 1.0 pt | FAIL | 46.4% vs 64.3% |
| B2 searches: design <= 75% of P1 | PASS | 15 vs 32 (47%) |
| B5 fully-correct rows: design >= P1 | PASS | 0.0% vs 0.0% |
| B6 LLM calls: design <= P1 | PASS | 23 vs 32 |
| B7 time-sensitive accuracy: design >= P1 - 10 pts | FAIL | 0.0% vs 75.0% |
| B1b accuracy: design >= P2 + 8 pts | PASS | 46.4% vs 21.4% |
| B3 precision of filled cells >= 93% | FAIL | 56.5% |
| B3b null recall >= 90% | FAIL | 75.0% |
| B4 every filled cell has a source (100%) | PASS | 100.0% |
| B4b value literally in cited doc >= 97% | FAIL | 91.7% |

**Decision:** NO-GO / investigate (see failed checks)

