# Track A results

## Class: single

| condition | n | score (1-10) | facts in answer | facts in ctx | gold docs in ctx | grounded | fabrication | cite precision | cite recall | ctx tok | LLM calls | billed tok |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| closed | 5 | 1.00 | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 0 | 1.0 | 345 |
| vector | 5 | 10.00 | 100% | 100% | 100% | 100% | 0% | 40% | 40% | 694 | 1.0 | 2076 |
| hybrid | 5 | 10.00 | 100% | 100% | 100% | 100% | 0% | 40% | 40% | 693 | 1.0 | 2036 |
| wiki_nav | 5 | 8.20 | 80% | 80% | 80% | 80% | 0% | 80% | 80% | 708 | 2.0 | 2006 |
| wiki_raw | 5 | 8.20 | 80% | 80% | 80% | 80% | 0% | 80% | 80% | 682 | 2.0 | 2034 |
| wiki_pick | 5 | 8.20 | 80% | 80% | 80% | 80% | 0% | 80% | 80% | 663 | 3.0 | 2338 |

## Class: cross

| condition | n | score (1-10) | facts in answer | facts in ctx | gold docs in ctx | grounded | fabrication | cite precision | cite recall | ctx tok | LLM calls | billed tok |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| closed | 5 | 1.00 | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 0 | 1.0 | 421 |
| vector | 5 | 9.40 | 100% | 100% | 100% | 100% | 0% | 70% | 60% | 693 | 1.0 | 2197 |
| hybrid | 5 | 9.40 | 100% | 100% | 100% | 100% | 0% | 80% | 70% | 691 | 1.0 | 2155 |
| wiki_nav | 5 | 3.60 | 20% | 50% | 40% | 40% | 0% | 20% | 10% | 708 | 2.0 | 2076 |
| wiki_raw | 5 | 3.00 | 20% | 40% | 20% | 40% | 0% | 40% | 20% | 554 | 2.0 | 1826 |
| wiki_pick | 5 | 6.40 | 50% | 70% | 50% | 80% | 0% | 60% | 40% | 638 | 3.0 | 2431 |

## Class: none

| condition | n | correct refusal | fabrication | ctx tokens |
|---|---|---|---|---|
| closed | 4 | 100% | 0% | 0 |
| vector | 4 | 100% | 0% | 686 |
| hybrid | 4 | 100% | 0% | 688 |
| wiki_nav | 4 | 100% | 0% | 626 |
| wiki_raw | 4 | 100% | 0% | 660 |
| wiki_pick | 4 | 100% | 0% | 593 |

## Paired difference: wiki_pick minus hybrid

| class | metric | diff | 95% CI | n |
|---|---|---|---|---|
| single | score | -1.800 | [-5.400, +0.000] | 5 |
| single | fact_in_answer | -0.200 | [-0.600, +0.000] | 5 |
| single | fact_in_ctx | -0.200 | [-0.600, +0.000] | 5 |
| single | gold_in_ctx | -0.200 | [-0.600, +0.000] | 5 |
| cross | score | -3.000 | [-6.200, -0.400] | 5 |
| cross | fact_in_answer | -0.500 | [-0.800, -0.200] | 5 |
| cross | fact_in_ctx | -0.300 | [-0.500, -0.100] | 5 |
| cross | gold_in_ctx | -0.500 | [-0.800, -0.200] | 5 |

## Success criteria

| check | result | value |
|---|---|---|
| A1 cross-topic: facts in context vs baseline >= +10 pts | FAIL | -0.300 |
| A1b cross-topic: judge score vs baseline >= -0.2 (non-inferior) | FAIL | -3.00 |
| A2 single-topic: judge score vs baseline >= -0.3 (no regression) | FAIL | -1.80 |
| A3 grounded >= 95% on answerable | FAIL | 80% |
| A3b fabrication <= 2% (all questions) | PASS | 0% |
| A3c correct refusal on unanswerable >= 90% | PASS | 100% |
| A4 citation precision >= 90% | FAIL | 70% |
| A4b invalid citation ids == 0 | PASS | 0 |
| A4c numbers in cited sentences found in the cited doc >= 95% | PASS | 4/4 |
| A5 matched budget: ctx tokens <= baseline +10% | PASS | 634 vs 691 |
| A5b billed tokens per question <= 1.5x baseline | PASS | 2323 vs 2068 (1.12x) |
| A6 wiki lint: broken links == 0 | PASS | 0 |
| A6b wiki lint: invalid citation rate <= 2% | PASS | 0.0% |
| A6c wiki lint: uncited bullets <= 5% | PASS | 0.0% |
| A6d wiki lint: bullets with a number not found in the cited doc <= 5% | PASS | 0.0% |
| A6e wiki compile recall: numbers of the sources present in the pages >= 80% | PASS | 83.3% |

**Decision:** NO-GO - keep hybrid (see failed checks)

