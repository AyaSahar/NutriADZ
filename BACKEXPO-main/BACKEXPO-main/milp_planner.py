"""
milp_planner.py
---------------
Weekly meal planning as Mixed-Integer Linear Programs (the classic "diet
problem", extended with meal structure, variety and medical constraints),
solved with HiGHS (or CBC) through PuLP.

Rolling-horizon decomposition: one MILP per day, solved in order. Weekly
coupling is carried by state between days: remaining budget (savings roll
over), how often each option was already used (weekly caps) and yesterday's
main dishes (never repeated two days in a row). A single 7-day model has
~1,200 binaries and CBC needs minutes to close the gap; seven daily models
solve in about a second in total with near-identical plan quality.

Decision variables, for every meal m of the day and eligible option o:
    y[m,o] in {0,1}   option o is served at meal m
    s[m,o] >= 0       number of servings, with  min_o * y <= s <= max_o * y

Every nutrient, the cost and the glycemic load are linear in s. Constraints:
    * meal structure: breakfast = 1 breakfast dish (+ ≤1 extra), lunch/dinner =
      1 main dish (+ ≤3 sides), snack = 1–2 items; ≤1 option per group per meal
    * variety: weekly cap per option, no main dish twice in a day or on
      consecutive days
    * budget (elastic, heavily penalised)
    * medical limits: sodium, saturated fat, added sugar, cholesterol,
      glycemic load, and for kidney disease potassium/phosphorus/protein caps
      (elastic, heavily penalised so the model always returns a plan and the
      evaluation can report any violation honestly)
    * nutrient floors: fiber, iron, calcium, vitamin C, potassium
Objective (minimised, every term normalised by its target):
    calorie & macro deviations + limit/floor violations + meal-split deviation
    + cost - learned preference reward + repetition of last week's dishes
"""

from __future__ import annotations

import math
import time
from collections import Counter, defaultdict
from typing import Any

import pulp

try:
    from .catalog import ALL_FIELDS, Option, build_options, food_index
except ImportError:
    from catalog import ALL_FIELDS, Option, build_options, food_index

DAYS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]

MEAL_TEMPLATES = {
    2: {"dejeuner": 0.48, "diner": 0.52},
    3: {"petit_dejeuner": 0.25, "dejeuner": 0.40, "diner": 0.35},
    4: {"petit_dejeuner": 0.22, "dejeuner": 0.35, "collation_apres_midi": 0.10, "diner": 0.33},
    5: {"petit_dejeuner": 0.20, "collation_matin": 0.08, "dejeuner": 0.34, "collation_apres_midi": 0.08, "diner": 0.30},
    6: {"petit_dejeuner": 0.17, "collation_matin": 0.08, "dejeuner": 0.28, "collation_apres_midi": 0.08, "diner": 0.24, "collation_soir": 0.15},
}

# usage -> (min count, max count) per meal type
MEAL_STRUCTURE = {
    "petit_dejeuner": {"petit_dejeuner": (1, 1), "petit_dejeuner_extra": (0, 1)},
    "principal": {"plat": (1, 1), "accompagnement": (0, 3)},
    "collation": {"collation": (1, 2)},
}

WEIGHTS = {
    "calories": 10.0,
    "macro": 4.0,
    "calorie_band": 60.0,        # beyond ±8 % of the calorie target
    "limit": 60.0,               # medical upper limits (sodium, sat. fat, K, P ...)
    "budget": 80.0,
    "fibres": 8.0,
    "floor_default": 3.0,
    "meal_split": 1.5,
    "cost": 2.0,
    "preference": 0.4,
    "recent": 0.15,
    "cooking_time": 0.3,
}
CALORIE_BAND = 0.08
GAP_REL = 0.02


def _meal_kind(meal: str) -> str:
    if meal == "petit_dejeuner":
        return "petit_dejeuner"
    if meal.startswith("collation"):
        return "collation"
    return "principal"


def meal_ratios(repas_par_jour: int) -> dict[str, float]:
    return dict(MEAL_TEMPLATES[max(2, min(int(repas_par_jour or 3), 6))])


def _usage_for(option: Option, meal: str) -> str | None:
    for usage in MEAL_STRUCTURE[_meal_kind(meal)]:
        if usage in option.usages:
            return usage
    return None


Selections = dict[tuple[int, str], list[tuple[str, float]]]


def solver_name() -> str:
    return "HiGHS" if pulp.HiGHS().available() else "CBC"


class WarmStartHiGHS(pulp.HiGHS):
    """In-process HiGHS that is handed a starting solution (y and s values).

    HiGHS completes the partial start (it fixes the binaries and solves the
    LP for the remaining columns), so the solver always holds the current
    plan as incumbent: a time-limited re-solve can never return a worse day.
    """

    def __init__(self, start: dict[pulp.LpVariable, float] | None = None, **kwargs):
        super().__init__(**kwargs)
        self.start = start or {}

    def callSolver(self, lp):
        if self.start:
            import numpy as np

            index = np.array([var.index for var in self.start], dtype=np.int32)
            values = np.array(list(self.start.values()), dtype=np.float64)
            lp.solverModel.setSolution(len(index), index, values)
        lp.solverModel.run()
        self.proven_optimal = lp.solverModel.getModelStatus() == highspy_status_optimal()


def highspy_status_optimal():
    import highspy

    return highspy.HighsModelStatus.kOptimal


def make_solver(time_limit_s: float, start: dict[pulp.LpVariable, float] | None = None) -> pulp.LpSolver:
    """HiGHS (in-process, via highspy) when installed, CBC otherwise.

    HiGHS is preferred: it runs inside the Python process, so a solver crash
    cannot leave an orphan subprocess, it is faster on these models, and it
    accepts a warm start.
    """
    options = {"msg": False, "timeLimit": time_limit_s, "gapRel": GAP_REL, "threads": 1}
    if pulp.HiGHS().available():
        # more primal heuristics: finds good plans earlier, which matters under a 1 s limit
        return WarmStartHiGHS(start=start, mip_heuristic_effort=0.3, **options)
    return pulp.PULP_CBC_CMD(**options)


class PlanningProblem:
    """Builds and solves the daily MILPs for one analysed profile."""

    def __init__(
        self,
        analyse: dict[str, Any],
        preference_scores: dict[str, float] | None = None,
        recent_option_ids: set[str] | None = None,
        banned_options: set[str] | None = None,
        time_limit_s: float = 1.0,
        n_days: int = 7,
    ) -> None:
        self.analyse = analyse
        self.profil = analyse["profil"]
        self.cibles = analyse.get("cibles", {})
        self.macros = analyse["macros"]
        self.preference_scores = preference_scores or {}
        self.recent = recent_option_ids or set()
        self.time_limit_s = time_limit_s
        self.days = list(range(n_days))
        self.meals = meal_ratios(self.profil.get("repas_par_jour", 3))
        self.daily_budget = float(analyse.get("budget_journalier") or 0)

        allowed = {food["food_id"] for food in analyse["aliments_autorises"]}
        city = str(self.profil.get("ville") or "Alger")
        options = build_options(allowed, city, low_salt=bool(self.cibles.get("sel_reduit")))
        options = [o for o in options if o.id not in (banned_options or set())]
        self.options = self._apply_cooking_time(options)
        self.by_id = {o.id: o for o in self.options}

        counts = Counter(o.type for o in self.options)
        n_main = sum(1 for m in self.meals if _meal_kind(m) == "principal")
        self.caps = {
            "plat": max(2, math.ceil(n_main * len(self.days) / max(counts["plat"], 1))),
            "petit_dejeuner": max(2, math.ceil(len(self.days) / max(counts["petit_dejeuner"], 1))),
            "collation": 3,
        }
        self.no_consecutive = counts["plat"] >= 5
        self.solver_runs: list[dict[str, Any]] = []

    # ------------------------------------------------------------------ setup
    def _apply_cooking_time(self, options: list[Option]) -> list[Option]:
        limit = int(self.profil.get("temps_cuisine_minutes") or 30) + 15
        plats = [o for o in options if o.type == "plat"]
        quick = [o for o in plats if o.temps_min <= limit]
        if len(quick) >= 8:
            keep = {o.id for o in quick}
        else:  # too few quick dishes: keep the 8 quickest and let the soft penalty arbitrate
            keep = {o.id for o in sorted(plats, key=lambda o: o.temps_min)[:8]}
        return [o for o in options if o.type != "plat" or o.id in keep]

    def _cap(self, option: Option) -> int:
        return self.caps.get(option.type, 4)

    # ------------------------------------------------------------------ one day
    def solve_day(
        self,
        day: int,
        used: Counter,
        neighbour_plats: set[str],
        budget: float,
        fixed: dict[str, list[tuple[str, float]]] | None = None,
        banned_foods: dict[str, set[str]] | None = None,
        required_tags: dict[str, set[str]] | None = None,
        start: dict[str, list[tuple[str, float]]] | None = None,
    ) -> dict[str, list[tuple[str, float]]] | None:
        fixed = fixed or {}
        banned_foods = banned_foods or {}
        required_tags = required_tags or {}
        prob = pulp.LpProblem(f"jour_{day}", pulp.LpMinimize)
        y: dict[tuple[str, str], pulp.LpVariable] = {}
        s: dict[tuple[str, str], pulp.LpVariable] = {}
        usage_of: dict[tuple[str, str], str] = {}

        for meal in self.meals:
            pinned = dict(fixed.get(meal, []))
            banned = banned_foods.get(meal, set())
            for option in self.options:
                usage = _usage_for(option, meal)
                if usage is None:
                    continue
                if option.id not in pinned:
                    if fixed.get(meal) is not None:
                        continue
                    if used[option.id] >= self._cap(option):
                        continue
                    if option.type == "plat" and self.no_consecutive and option.id in neighbour_plats:
                        continue
                    if banned and any(fid in banned for fid, _ in option.ingredients):
                        continue
                key = (meal, option.id)
                y[key] = pulp.LpVariable(f"y_{meal}_{option.id}", cat="Binary")
                s[key] = pulp.LpVariable(f"s_{meal}_{option.id}", lowBound=0, upBound=option.max_portion)
                usage_of[key] = usage
                if option.id in pinned:
                    prob += y[key] == 1
                    prob += s[key] == pinned[option.id]
                else:
                    prob += s[key] <= option.max_portion * y[key]
                    prob += s[key] >= option.min_portion * y[key]

        for meal in self.meals:
            keys = [k for k in y if k[0] == meal]
            if meal not in fixed:
                for usage, (low, high) in MEAL_STRUCTURE[_meal_kind(meal)].items():
                    chosen = pulp.lpSum(y[k] for k in keys if usage_of[k] == usage)
                    if low:
                        prob += chosen >= low
                    prob += chosen <= high
                groups: dict[str, list] = defaultdict(list)
                for k in keys:
                    groups[self.by_id[k[1]].groupe].append(y[k])
                for members in groups.values():
                    if len(members) > 1:
                        prob += pulp.lpSum(members) <= 1
            tags = required_tags.get(meal)
            if tags:
                prob += pulp.lpSum(y[k] for k in keys if tags & set(self.by_id[k[1]].tags)) >= 1

        # the same main dish never twice in one day
        by_plat: dict[str, list] = defaultdict(list)
        for key, var in y.items():
            if self.by_id[key[1]].type == "plat":
                by_plat[key[1]].append(var)
        for members in by_plat.values():
            if len(members) > 1:
                prob += pulp.lpSum(members) <= 1

        prob += pulp.lpSum(self._objective(prob, y, s, budget))
        warm: dict[pulp.LpVariable, float] = {}
        if start:
            chosen_start = {(meal, oid): portion for meal, items in start.items() for oid, portion in items}
            if all(key in y for key in chosen_start):
                for key, var in y.items():
                    warm[var] = 1.0 if key in chosen_start else 0.0
                    warm[s[key]] = chosen_start.get(key, 0.0)
        solver = make_solver(self.time_limit_s, start=warm)
        started = time.perf_counter()
        prob.solve(solver)
        elapsed = time.perf_counter() - started
        ok = prob.sol_status in (pulp.LpSolutionOptimal, pulp.LpSolutionIntegerFeasible)
        proven = getattr(solver, "proven_optimal", prob.sol_status == pulp.LpSolutionOptimal)
        self.solver_runs.append({
            "jour": day,
            "statut": ("optimal" if proven else "limite_de_temps") if ok else pulp.LpStatus[prob.status],
            "optimal": bool(ok and proven),
            "temps_s": round(elapsed, 3),
            "variables": len(prob.variables()),
            "contraintes": len(prob.constraints),
            "objectif": round(float(pulp.value(prob.objective) or 0), 4) if ok else None,
        })
        if not ok:
            return None

        result: dict[str, list[tuple[str, float]]] = defaultdict(list)
        for key, var in y.items():
            if (var.value() or 0) > 0.5:
                option = self.by_id[key[1]]
                portion = round(max(float(s[key].value() or 0.0), option.min_portion) * 20) / 20
                result[key[0]].append((key[1], portion))
        return dict(result)

    def _objective(self, prob: pulp.LpProblem, y: dict, s: dict, budget: float) -> list:
        terms = []
        totals = {field: pulp.lpSum(self.by_id[k[1]].nutriments[field] * s[k] for k in s) for field in ALL_FIELDS}

        calories_target = float(self.analyse["calories_journalieres"])
        pos = pulp.LpVariable("cal_pos", lowBound=0)
        neg = pulp.LpVariable("cal_neg", lowBound=0)
        prob += totals["calories"] - calories_target == pos - neg
        terms.append(WEIGHTS["calories"] * (pos + neg) / calories_target)
        band = pulp.LpVariable("cal_band", lowBound=0)
        prob += pos <= CALORIE_BAND * calories_target + band
        prob += neg <= CALORIE_BAND * calories_target + band
        terms.append(WEIGHTS["calorie_band"] * band / calories_target)

        for field in ("proteines_g", "glucides_g", "lipides_g"):
            target = float(self.macros[field])
            if target <= 0:
                continue
            mp = pulp.LpVariable(f"{field}_pos", lowBound=0)
            mn = pulp.LpVariable(f"{field}_neg", lowBound=0)
            prob += totals[field] - target == mp - mn
            terms.append(WEIGHTS["macro"] * (mp + mn) / target)

        for field, limit in upper_limits(self.cibles).items():
            excess = pulp.LpVariable(f"exc_{field}", lowBound=0)
            prob += totals[field] <= float(limit) + excess
            terms.append(WEIGHTS["limit"] * excess / float(limit))

        for field, (floor, weight) in lower_limits(self.cibles).items():
            short = pulp.LpVariable(f"short_{field}", lowBound=0)
            prob += totals[field] >= float(floor) - short
            terms.append(weight * short / float(floor))

        for meal, ratio in self.meals.items():
            meal_cal = pulp.lpSum(self.by_id[k[1]].nutriments["calories"] * s[k] for k in s if k[0] == meal)
            mp = pulp.LpVariable(f"meal_pos_{meal}", lowBound=0)
            mn = pulp.LpVariable(f"meal_neg_{meal}", lowBound=0)
            prob += meal_cal - ratio * calories_target == mp - mn
            terms.append(WEIGHTS["meal_split"] * (mp + mn) / calories_target)

        if budget > 0:
            cost = pulp.lpSum(self.by_id[k[1]].cout_DA * s[k] for k in s)
            over = pulp.LpVariable("budget_over", lowBound=0)
            prob += cost <= budget + over
            terms.append(WEIGHTS["budget"] * over / budget)
            terms.append(WEIGHTS["cost"] * cost / budget)

        explicit = [str(p).lower().strip() for p in self.profil.get("preferences", []) if str(p).strip()]
        user_time = int(self.profil.get("temps_cuisine_minutes") or 30)
        for key, var in y.items():
            option = self.by_id[key[1]]
            reward = float(self.preference_scores.get(option.id, 0.0))
            if explicit:
                text = " ".join([option.nom.lower()] + [fid for fid, _ in option.ingredients])
                if any(p in text for p in explicit):
                    reward += 1.0
            if reward:
                terms.append(-WEIGHTS["preference"] * reward * var)
            if option.id in self.recent and option.type == "plat":
                terms.append(WEIGHTS["recent"] * var)
            if option.temps_min > user_time:
                terms.append(WEIGHTS["cooking_time"] * (option.temps_min - user_time) / 30.0 * var)
        return terms

    # ------------------------------------------------------------------ week
    def solve_week(self) -> Selections | None:
        used: Counter = Counter()
        selections: Selections = {}
        remaining_budget = self.daily_budget * len(self.days)
        yesterday: set[str] = set()
        for index, day in enumerate(self.days):
            budget = remaining_budget / (len(self.days) - index) if self.daily_budget else 0.0
            chosen = self.solve_day(day, used, yesterday, budget)
            if chosen is None:
                return None
            yesterday = set()
            for meal, items in chosen.items():
                selections[(day, meal)] = items
                for option_id, portion in items:
                    used[option_id] += 1
                    remaining_budget -= self.by_id[option_id].cout_DA * portion
                    if self.by_id[option_id].type == "plat":
                        yesterday.add(option_id)
        return selections

    def _plats_on(self, selections: Selections, days: set[int]) -> set[str]:
        return {
            oid for (d, _m), items in selections.items() if d in days
            for oid, _ in items if oid in self.by_id and self.by_id[oid].type == "plat"
        }

    def _cost(self, selections: Selections, days: set[int]) -> float:
        return sum(
            self.by_id[oid].cout_DA * portion
            for (d, _m), items in selections.items() if d in days
            for oid, portion in items if oid in self.by_id
        )

    def improve(self, selections: Selections, sweeps: int = 1, deadline_s: float | None = None) -> Selections:
        """Block-coordinate descent over days.

        The rolling pass is myopic: early days take the best cheap dishes and
        late days get what is left. Each sweep re-solves every day with the
        rest of the week fixed (weekly caps, neighbour days and the remaining
        weekly budget). The current choice for that day stays feasible, so a
        re-solve can only keep or improve it.
        """
        weekly_budget = self.daily_budget * len(self.days)
        started = time.perf_counter()
        for _ in range(sweeps):
            for day in self.days:
                if deadline_s is not None and time.perf_counter() - started > deadline_s:
                    return selections
                others = set(self.days) - {day}
                used: Counter = Counter()
                for (d, _m), items in selections.items():
                    if d != day:
                        for oid, _ in items:
                            used[oid] += 1
                budget = max(weekly_budget - self._cost(selections, others), 0.0) if self.daily_budget else 0.0
                current = {meal: selections.get((day, meal), []) for meal in self.meals}
                chosen = self.solve_day(day, used, self._plats_on(selections, {day - 1, day + 1}), budget, start=current)
                if chosen is not None:
                    for meal in self.meals:
                        selections[(day, meal)] = chosen.get(meal, [])
        return selections

    def resolve_meal(
        self,
        selections: Selections,
        day: int,
        meal: str,
        banned_foods: set[str] | None = None,
        banned_options: set[str] | None = None,
        required_tags: set[str] | None = None,
    ) -> Selections | None:
        """Re-optimise one meal, keeping the rest of the week as it is."""
        used: Counter = Counter()
        for (d, m), items in selections.items():
            if (d, m) == (day, meal):
                continue
            for option_id, _ in items:
                used[option_id] += 1
        current = {oid for oid, _ in selections.get((day, meal), [])}
        for option_id in (banned_options or set()) | current:
            used[option_id] = 10_000  # cannot be chosen again for this meal
        neighbours = {
            oid for (d, _m), items in selections.items() if d in (day - 1, day + 1)
            for oid, _ in items if oid in self.by_id and self.by_id[oid].type == "plat"
        }
        fixed = {m: selections.get((day, m), []) for m in self.meals if m != meal}
        kwargs = dict(
            fixed=fixed,
            banned_foods={meal: banned_foods or set()},
            required_tags={meal: required_tags} if required_tags else None,
        )
        chosen = self.solve_day(day, used, neighbours, self.daily_budget, **kwargs)
        if chosen is None:
            # The user's explicit request wins over variety: drop the weekly caps and the
            # no-consecutive-day rule, keep only the bans (current dish, disliked dishes).
            relaxed = Counter({oid: n for oid, n in used.items() if n >= 10_000})
            chosen = self.solve_day(day, relaxed, set(), self.daily_budget, **kwargs)
        if chosen is None:
            return None
        updated = dict(selections)
        updated[(day, meal)] = chosen.get(meal, [])
        return updated

    def run_info(self) -> dict[str, Any]:
        runs = self.solver_runs
        return {
            "type": "milp",
            "solver": f"{solver_name()} via PuLP",
            "decomposition": "horizon glissant (un MILP par jour, état hebdomadaire reporté)",
            "nb_options": len(self.options),
            "resolutions_optimales": sum(1 for r in runs if r["optimal"]),
            "resolutions": len(runs),
            "ecart_relatif_max": GAP_REL,
            "temps_resolution_s": round(sum(r["temps_s"] for r in runs), 3),
            "variables_par_jour": max((r["variables"] for r in runs), default=0),
            "contraintes_par_jour": max((r["contraintes"] for r in runs), default=0),
            "passe_amelioration": "descente par blocs (chaque jour ré-optimisé, reste de la semaine fixé, démarrage à chaud)",
            "details": runs,
        }


def upper_limits(cibles: dict[str, Any]) -> dict[str, float]:
    limits = {
        "sodium_mg": cibles.get("sodium_max_mg"),
        "satures_g": cibles.get("satures_max_g"),
        "sucres_ajoutes_g": cibles.get("sucres_ajoutes_max_g"),
        "cholesterol_mg": cibles.get("cholesterol_max_mg"),
        "charge_glycemique": cibles.get("charge_glycemique_max"),
        "potassium_mg": cibles.get("potassium_max_mg"),
        "phosphore_mg": cibles.get("phosphore_max_mg"),
        "proteines_g": cibles.get("proteines_max_g"),
    }
    return {k: float(v) for k, v in limits.items() if v}


def lower_limits(cibles: dict[str, Any]) -> dict[str, tuple[float, float]]:
    priorities = set(cibles.get("priorites", []))
    floors = {
        "fibres_g": (cibles.get("fibres_min_g"), WEIGHTS["fibres"]),
        "fer_mg": (cibles.get("fer_min_mg"), 30.0 if "fer" in priorities else WEIGHTS["floor_default"]),
        "calcium_mg": (cibles.get("calcium_min_mg"), WEIGHTS["floor_default"]),
        "vitamine_c_mg": (cibles.get("vitamine_c_min_mg"), 1.0),
        "potassium_mg": (cibles.get("potassium_min_mg"), 8.0 if "potassium" in priorities else 1.0),
    }
    return {k: (float(v), w) for k, (v, w) in floors.items() if v}


# ---------------------------------------------------------------------- output
def build_item(option: Option, portion: float, meal: str, foods: dict[str, dict[str, Any]]) -> dict[str, Any]:
    n = {k: v * portion for k, v in option.nutriments.items()}
    ingredients = [
        {
            "food_id": fid,
            "nom": foods[fid]["nom"],
            "categorie": foods[fid].get("categorie", ""),
            "quantite_g": round(grams * portion),
            "quantite_kg": round(grams * portion / 1000, 3),
        }
        for fid, grams in option.ingredients
    ]
    total_g = round(option.poids_g * portion)
    return {
        "food_id": option.id,
        "nom": option.nom,
        "categorie": option.type,
        "repas": meal,
        "role": option.groupe,
        "portions": portion,
        "quantite_g": total_g,
        "quantite_kg": round(total_g / 1000, 3),
        "calories": round(n["calories"]),
        "proteines_g": round(n["proteines_g"], 1),
        "glucides_g": round(n["glucides_g"], 1),
        "lipides_g": round(n["lipides_g"], 1),
        "fibres_g": round(n["fibres_g"], 1),
        "sodium_mg": round(n["sodium_mg"], 1),
        "sucres_ajoutes_g": round(n["sucres_ajoutes_g"], 1),
        "satures_g": round(n["satures_g"], 1),
        "potassium_mg": round(n["potassium_mg"]),
        "phosphore_mg": round(n["phosphore_mg"]),
        "calcium_mg": round(n["calcium_mg"]),
        "fer_mg": round(n["fer_mg"], 1),
        "vitamine_c_mg": round(n["vitamine_c_mg"], 1),
        "cholesterol_mg": round(n["cholesterol_mg"]),
        "charge_glycemique": round(n["charge_glycemique"], 1),
        "prix_estime_DA": round(option.cout_DA * portion, 1),
        "temps_preparation_min": option.temps_min,
        "sel_ajoute_g": round(option.sel_g * portion, 2),
        "ingredients": ingredients,
    }


DAY_TOTAL_FIELDS = (
    "calories", "proteines_g", "glucides_g", "lipides_g", "fibres_g", "sodium_mg", "sucres_ajoutes_g",
    "satures_g", "potassium_mg", "phosphore_mg", "calcium_mg", "fer_mg", "vitamine_c_mg", "cholesterol_mg",
    "charge_glycemique",
)
ROLE_ORDER = {"plat": 0, "petit_dejeuner": 0, "collation": 1, "salade": 1, "pain": 2, "laitier": 3, "fruit": 4, "fruit_sec": 5}


def build_week(problem: PlanningProblem, selections: Selections) -> list[dict[str, Any]]:
    foods = food_index()
    week = []
    for d in problem.days:
        repas: dict[str, list[dict[str, Any]]] = {}
        for meal in problem.meals:
            items = [build_item(problem.by_id[oid], portion, meal, foods) for oid, portion in selections.get((d, meal), [])]
            repas[meal] = sorted(items, key=lambda item: ROLE_ORDER.get(item["role"], 9))
        all_items = [item for items in repas.values() for item in items]
        totals = {field: round(sum(float(item.get(field, 0) or 0) for item in all_items), 1) for field in DAY_TOTAL_FIELDS}
        totals["calories"] = round(totals["calories"])
        cost = round(sum(float(item["prix_estime_DA"]) for item in all_items))
        week.append({
            "jour": DAYS[d],
            "repas": repas,
            "totaux": totals,
            "totaux_par_repas": {
                meal: {"calories": round(sum(i["calories"] for i in items)), "prix_estime_DA": round(sum(float(i["prix_estime_DA"]) for i in items))}
                for meal, items in repas.items()
            },
            "budget_estime_DA": cost,
            "budget_cible_DA": round(problem.daily_budget),
            "budget_ok": cost <= round(problem.daily_budget * 1.05) if problem.daily_budget else True,
            "food_ids": sorted({item["food_id"] for item in all_items}),
            "repas_count": len(problem.meals),
        })
    return week


def selections_from_week(week: list[dict[str, Any]]) -> Selections:
    """Rebuild solver selections from a stored plan (used to re-optimise one meal)."""
    selections: Selections = {}
    for d, day in enumerate(week):
        for meal, items in day.get("repas", {}).items():
            selections[(d, meal)] = [(item["food_id"], float(item.get("portions", 1.0))) for item in items]
    return selections
