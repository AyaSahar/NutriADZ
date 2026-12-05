# Benchmark — greedy baseline vs MILP planner

200 synthetic profiles, seed 2026, generated 2026-12-05 (`python scripts/benchmark.py --n 200 --seed 2026`).
Both engines receive the same analysed profile; every metric is recomputed from ingredient grams by `evaluation.py`.

| Metric | Greedy (before) | MILP (after) |
|---|---|---|
| Calorie error, mean % (median) | 11.65 (5.9) | 5.66 (1.88) |
| Days within ±10 % of calorie target | 62.5 % | 86.4 % |
| Macro error (protein/carbs/fat), mean % | 41.99 | 17.16 |
| Protein error, mean % | 17.88 | 18.19 |
| Medical-limit violations (day × limit), % | 26.49 | 0.88 |
| Plans with zero medical-limit violation | 0.5 % | 80.0 % |
| Nutrient floors missed (fiber, iron, calcium…), % | 9.2 | 15.76 |
| Cost / budget, mean (p90) | 0.89 (1.21) | 0.9 (1.0) |
| Plans within budget (+5 %) | 73.0 % | 98.5 % |
| Distinct ingredients per week | 24.9 | 35.5 |
| Distinct served items per week (foods for greedy, dishes for MILP) | 24.9 | 21.0 |
| Max times one served item appears per week | 12.5 | 4.7 |
| Disallowed foods served | 0 | 0 |
| Crashes (no plan returned) | 0 | 0 |
| Planning time, median s (p90) | 0.61 (1.04) | 13.72 (16.61) |

## Medical-limit violations by condition

| Condition | n | Greedy violations % | MILP violations % | Greedy calorie err % | MILP calorie err % |
|---|---|---|---|---|---|
| diabete | 23 | 30.73 | 1.89 | 7.24 | 8.55 |
| hypertension | 40 | 26.43 | 1.21 | 11.82 | 6.85 |
| cholesterol | 27 | 28.78 | 0.71 | 15.5 | 6.66 |
| anemie | 23 | 28.06 | 1.75 | 10.24 | 8.29 |
| insuffisance_renale | 9 | 54.56 | 2.81 | 7.95 | 14.78 |
| cardiovasculaire | 26 | 30.69 | 1.86 | 14.53 | 9.21 |

Notes: a day violates a limit when it exceeds it by more than 5 %; a floor is missed below 90 %. MILP dishes include cooking salt in their sodium; greedy items do not, which favours the greedy baseline on sodium. Costs use the same city-adjusted ingredient prices for both engines.
