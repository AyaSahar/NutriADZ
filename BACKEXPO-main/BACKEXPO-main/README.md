# NutriAlgérie backend: personalised meal planning engine

FastAPI service that builds a 7-day meal plan for an Algerian user from their profile (age, weight, activity,
medical conditions, family history, allergies, budget in DA, city, cooking time). The plan respects the user's
calorie and macro targets, their medical nutrient limits and their budget, using local dishes priced at city level.

The mobile app (`FRONTEXPO-main`) uses the same response contract as before (`weekly-plan-v2`, `mobile-dashboard-v2`).

## Architecture

```
profile ──► medical.py ──────────► nutrient targets (EFSA/WHO, ADA, KDIGO, DASH, ESC)
               ▲                   allowed / excluded foods
               │ adaptive.py       energy target (Mifflin-St Jeor, or Kalman estimate from logged weights)
               │
feedback ──► preferences.py ─────► per-dish preference scores, banned dishes
               │
catalog.py ◄── data/foods.json (USDA FoodData Central, 15 nutrients, GI) + data/recipes.json (64 dishes)
   │           price_mapper.py (city-adjusted DA prices)
   ▼
milp_planner.py ─► one MILP per day (HiGHS) + warm-started improvement pass
   ▼
optimizer.py ────► API contract + evaluation.py quality report (+ greedy fallback)
   ▼
assistant.py ────► Claude: natural-language meal swaps, plan explanations, health-note parsing
                   (rule-based fallback when no credentials)
```

| Module | Role |
|---|---|
| `medical.py` | Profile normalisation, energy expenditure, macro split, per-condition nutrient targets, food exclusion |
| `catalog.py` | Builds the options the optimizer chooses from: 64 recipes + single foods, with nutrients, cost and glycemic load per serving |
| `milp_planner.py` | Mixed-integer formulation and solver plumbing |
| `optimizer.py` | Public entry point (`optimiser_semaine`, `regenerer_repas`), keeps the API contract, falls back to the greedy baseline |
| `baseline_greedy.py` | The original greedy heuristic, kept as the baseline for the benchmark |
| `evaluation.py` | Engine-independent metrics, recomputed from ingredient grams |
| `adaptive.py` | Kalman filter that learns the user's real energy expenditure |
| `preferences.py` | Preference learning from likes, dislikes and swaps |
| `assistant.py` | LLM layer (Claude) with structured outputs and rule-based fallbacks |
| `scripts/benchmark.py` | Greedy vs MILP benchmark on synthetic profiles |
| `scripts/build_food_db.py` | Regenerates `data/foods.json` from the USDA SR Legacy CSV export |

## 1. Optimization model (`milp_planner.py`)

The plan is a diet problem extended with meal structure, variety and medical constraints, solved as
mixed-integer linear programs with [HiGHS](https://highs.dev) through PuLP.

**Variables**, for every meal *m* of the day and every eligible option *o*:
`y[m,o] ∈ {0,1}` (option served) and `s[m,o] ≥ 0` (servings), with `min_o·y ≤ s ≤ max_o·y` (semi-continuous portions).
Every nutrient, the cost and the glycemic load are linear in `s`.

**Constraints**
- Meal structure: breakfast = one breakfast dish (+ at most one extra), lunch and dinner = one main dish (+ up to three sides),
  snack = one or two items, at most one option per group per meal.
- Variety: weekly cap per option, no main dish twice in a day or on consecutive days.
- Medical upper limits: sodium, saturated fat, added sugar, cholesterol, glycemic load; for kidney disease also potassium,
  phosphorus and protein.
- Nutrient floors: fiber, iron, calcium, vitamin C, potassium.
- Budget.

Limits, floors and budget are **elastic**: each has a slack variable with a large normalised penalty. The model therefore
always returns a plan, and any violation is reported by the evaluation rather than hidden.

**Objective** (minimised, every term normalised by its target): calorie and macro deviations, a ±8 % calorie band,
limit and floor violations, deviation from the meal calorie split, cost, cooking time, minus the learned preference
reward, plus a penalty for repeating last week's dishes.

**Solving.** A single 7-day model (about 1,200 binaries) took CBC minutes to close the gap. The planner uses a
rolling-horizon decomposition instead: one MILP per day, solved in order, with weekly state carried between days
(remaining budget, how often each option was used, yesterday's main dishes). A block-coordinate improvement pass then
re-solves each day with the others fixed, warm-started from the current solution through HiGHS `setSolution`. The
relative gap is 2 %, and each solve reports whether HiGHS proved optimality (`moteur` in the response).

**Meal swap.** `regenerer_repas` re-solves a single meal with the rest of the week fixed, with extra constraints (excluded
foods, required tags such as `poisson`, banned dishes). It runs in about 0.2 s.

## 2. Nutrition data and medical rules

- `data/foods.json`: 93 foods. Nutrients come from **USDA FoodData Central SR Legacy** (energy, protein, carbs, fat, fiber,
  sugars, saturated fat, sodium, potassium, phosphorus, calcium, iron, magnesium, vitamin C, cholesterol). Each food stores
  its `fdc_id`; local foods with no exact USDA entry use a documented proxy (`source.proxy`). Glycemic index values come
  from published GI tables.
- Glycemic load per serving = GI × (carbs − fiber) / 100.
- Added cooking salt is declared per recipe (393 mg sodium per gram); low-sodium profiles keep 35 % of it.
- Targets (`calcul_cibles_nutritionnelles`): sodium ≤ 2,300 mg (1,500 mg for hypertension or kidney disease, 1,700 mg
  with cardiovascular history), added sugar ≤ 25 g (15 g for diabetes), saturated fat < 10 % of energy (7 % for
  cholesterol or cardiovascular history), glycemic load ≤ 100 per day for diabetes (120 with family history), fiber
  ≥ 28–30 g, potassium ≥ 3,000 mg (3,500 mg for hypertension, DASH), iron 11–16 mg (× 1.3 for anemia), calcium and
  vitamin C at adult reference intakes; for kidney disease potassium ≤ 2,400 mg, phosphorus ≤ 1,000 mg and protein
  ≤ 0.8 g/kg (KDIGO).
- Prices: city-adjusted reference prices in DA, matched to scraped market products with a plausibility filter (unit,
  banned product words, price ratio). Where no product matches, the price is an estimate and is flagged `prix_estime` in the shopping list.

## 3. Adaptive energy target (`adaptive.py`)

Population formulas such as Mifflin-St Jeor are often wrong by 10–15 % for a given person. The backend learns the real value
from the weights the user logs, with a 2-state Kalman filter over `[weight, TDEE]`:

```
predict   W' = W + dt·(I − T)/7700        T' = T          (I = calorie target of the plan being followed)
measure   z  = W + v,  v ~ N(0, 0.7² kg)
```

Intake uncertainty grows as logged adherence falls. The prior is the formula value ± 300 kcal. The estimate replaces the
formula only when there are at least 3 weigh-ins over at least 14 days and the posterior standard deviation is ≤ 200 kcal.
It is also clamped to ±25 % of the formula. In simulation, with daily weigh-ins for 6 weeks, it recovers the true value
within 150 kcal (`tests/test_model.py`).

## 4. Preference learning (`preferences.py`)

Feedback (`like`, `eaten`, `dislike`, and `swapped_out`, recorded automatically when a meal is swapped) trains an
L2-regularised logistic regression per user on content features: main ingredients, tags, dish type. Disliking *adess*
therefore also lowers other lentil dishes. A Beta(2,2)-smoothed population like-rate handles cold start. Scores feed the
MILP objective. A dish disliked twice and never liked is excluded.

## 5. LLM assistant (`assistant.py`)

Claude (`claude-opus-5-5`, official `anthropic` SDK) never chooses dishes. It turns language into structured requests,
which the optimizer then solves:

- **Meal swaps**: "pas de poulet mardi soir, je veux du poisson" → `{action, jour, repas, aliments_a_exclure, tags_requis}`
  through structured outputs (`messages.parse` with a Pydantic model). Every field is checked against the food and tag
  vocabulary before it reaches the optimizer.
- **Plan explanations**: Claude writes them from the plan's computed facts only, with server-side model fallbacks enabled.
- **Health notes**: free text → conditions, family history and allergies, mapped to the medical vocabulary.

Every feature has a rule-based fallback, so the service works offline and in CI (`NUTRI_LLM_ENABLED=0`).
Configuration: `ANTHROPIC_API_KEY` (or `ant auth login` locally), `NUTRI_LLM_MODEL`, `NUTRI_LLM_ENABLED`.

## API

| Method | Path | Description |
|---|---|---|
| POST | `/plan-semaine` | Build and save a weekly plan (uses the energy estimate, preferences and last week's dishes) |
| POST | `/analyse-profil` | Targets, exclusions and energy breakdown |
| POST | `/plans/{user_id}/swap` | Re-optimise one meal: `{jour, repas, aliments_a_exclure, tags_requis}` |
| GET | `/plans/{user_id}/explain` | Plain-language explanation of the latest plan |
| POST | `/assistant/{user_id}/message` | Natural-language request → swap or explanation |
| POST | `/assistant/parse-health` | Free-text health note → structured profile fields |
| POST | `/feedback` | `{user_id, option_id, signal}` with signal ∈ like, eaten, dislike, swapped_out |
| GET | `/preferences/{user_id}` | Learned preferences (top factors, preferred and avoided dishes) |
| GET | `/energie/{user_id}` | Kalman energy estimate and trajectory |
| … | | Unchanged: `/health`, `/profiles/*`, `/login`, `/progression/*`, `/plans/{user_id}/latest`, `/history`, `/dashboard/{user_id}` |

Each plan response also carries `programme.moteur` (solver statistics) and `programme.qualite` (evaluation report).

## Benchmark

200 synthetic profiles (age, sex, BMI, activity, age-dependent condition prevalence, family history, allergies, budget 6,000–25,000 DA
per month, city), seed 2026. Both engines receive the same analysed profile, and `evaluation.py` recomputes every metric
from ingredient grams. Full table, with a breakdown by condition: [benchmark/BENCHMARK.md](benchmark/BENCHMARK.md).

| Metric | Greedy (before) | MILP (after) |
|---|---|---|
| Calorie error, mean % (median) | 11.65 (5.9) | **5.66 (1.88)** |
| Days within ±10 % of calorie target | 62.5 % | **86.4 %** |
| Macro error (protein/carbs/fat), mean % | 41.99 | **17.16** |
| Medical-limit violations (day × limit) | 26.49 % | **0.88 %** |
| Plans with zero medical-limit violation | 0.5 % | **80.0 %** |
| Plans within budget (+5 %) | 73.0 % | **98.5 %** |
| Distinct ingredients per week | 24.9 | **35.5** |
| Max times one item appears per week | 12.5 | **4.7** |
| Nutrient floors missed (fiber, iron, calcium…) | **9.2 %** | 15.76 % |
| Protein error, mean % | **17.88** | 18.19 |
| Planning time, median s (p90) | **0.61 (1.04)** | 13.72 (16.61) |
| Disallowed foods served / crashes | 0 / 0 | 0 / 0 |

MILP sodium includes the cooking salt each recipe declares. Greedy items declare none, which favours the baseline on sodium.

## Running

```bash
python -m venv .venv && .venv/Scripts/pip install -r requirements-dev.txt   # .venv/bin/pip on Linux/macOS
.venv/Scripts/python -m pytest -q
.venv/Scripts/uvicorn main:app --reload
.venv/Scripts/python scripts/benchmark.py --n 200 --out benchmark
```

Environment variables: `NUTRI_ENGINE` (`milp` | `greedy`), `NUTRI_DAY_TIME_LIMIT_S` (default 1.0),
`NUTRI_IMPROVE_DEADLINE_S` (default 8), `NUTRIALGERIE_DB_PATH`, `CORS_ORIGINS`.

## Limitations

- **Nutrient floors and protein.** The MILP misses more nutrient floors than the greedy baseline (15.8 % vs 9.2 % of
  day × floor checks), and its protein error is no better (18 %). Floors carry a lower penalty than medical limits, budget
  and calories, so on tight budgets (under about 10,000 DA/month) the model gives up iron, calcium and protein first. With the current
  prices, these targets cannot all be met at that budget; raising the floor weights trades them against cost and calorie
  accuracy.
- **Kidney disease** (n = 9) remains the hardest profile. Calorie error is 14.8 %, because the potassium, phosphorus,
  protein and sodium caps leave few compatible dishes.
- **Planning time.** About 10 s per weekly plan on one core (13.7 s median in the benchmark, which ran 6 profiles in
  parallel), against under 1 s for the greedy heuristic. Most of this is the improvement pass, capped by
  `NUTRI_IMPROVE_DEADLINE_S`. Swaps take about 0.2 s. During development, two solver runs stalled for more than 80 s and
  could not be reproduced; the deadline bounds the improvement pass, but not the first day-by-day pass.
- **Data.** Prices are reference estimates adjusted by city, not live market data. Some local foods use the closest USDA
  entry as a proxy. GI values come from published tables, not lab measurements of Algerian recipes. Recipe compositions
  are typical home versions.
- **Adaptive energy** needs regular weigh-ins. With weekly weigh-ins over 4 weeks, the estimate is still too uncertain
  (SD ≈ 220 kcal) to replace the formula, by design.
- **Not medical advice.** Targets follow public guidelines; anyone with a condition should have the plan checked by a
  clinician or dietitian.
