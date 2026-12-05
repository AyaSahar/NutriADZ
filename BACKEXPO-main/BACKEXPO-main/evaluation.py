"""
evaluation.py
-------------
Engine-independent quality metrics for a weekly plan.

Every number is recomputed from ingredient grams with the same food table and
the same city prices, whatever engine produced the plan, so the greedy
baseline and the MILP planner are judged on identical terms. Added cooking
salt is counted for dishes that declare it (the MILP recipes); the greedy
baseline declares none, which makes its sodium figures look better than they
would be in a real kitchen. The comparison is therefore conservative for the MILP.
"""

from __future__ import annotations

import statistics
from collections import Counter
from typing import Any

try:
    from .catalog import SODIUM_PER_G_SALT, food_index, nutrients_for
    from .milp_planner import lower_limits, upper_limits
    from .price_mapper import get_reference_price_per_unit
except ImportError:
    from catalog import SODIUM_PER_G_SALT, food_index, nutrients_for
    from milp_planner import lower_limits, upper_limits
    from price_mapper import get_reference_price_per_unit

LIMIT_TOLERANCE = 1.05     # a day violates an upper limit when it exceeds it by more than 5 %
FLOOR_TOLERANCE = 0.90     # a day misses a floor when it reaches less than 90 % of it
LABELS = {
    "sodium_mg": "sodium",
    "satures_g": "graisses saturées",
    "sucres_ajoutes_g": "sucres ajoutés",
    "cholesterol_mg": "cholestérol",
    "charge_glycemique": "charge glycémique",
    "potassium_mg": "potassium",
    "phosphore_mg": "phosphore",
    "proteines_g": "protéines (plafond rénal)",
    "fibres_g": "fibres",
    "fer_mg": "fer",
    "calcium_mg": "calcium",
    "vitamine_c_mg": "vitamine C",
}


def _item_ingredients(item: dict[str, Any]) -> list[tuple[str, float]]:
    if item.get("ingredients"):
        return [(ing["food_id"], float(ing["quantite_g"])) for ing in item["ingredients"]]
    return [(item["food_id"], float(item.get("quantite_g", 0) or 0))]


def day_nutrients(day: dict[str, Any], foods: dict[str, dict[str, Any]]) -> dict[str, float]:
    totals: Counter = Counter()
    for items in day.get("repas", {}).values():
        for item in items:
            for fid, grams in _item_ingredients(item):
                if fid in foods:
                    totals.update(nutrients_for(foods[fid], grams))
            totals["sodium_mg"] += float(item.get("sel_ajoute_g", 0) or 0) * SODIUM_PER_G_SALT
    return dict(totals)


def week_cost(plan_semaine: list[dict[str, Any]], city: str, foods: dict[str, dict[str, Any]]) -> float:
    cache: dict[str, float] = {}
    total = 0.0
    for day in plan_semaine:
        for items in day.get("repas", {}).values():
            for item in items:
                for fid, grams in _item_ingredients(item):
                    if fid not in foods:
                        continue
                    if fid not in cache:
                        cache[fid] = float(get_reference_price_per_unit(fid, food_category=foods[fid].get("categorie"), city=city))
                    total += cache[fid] * grams / 1000
    return total


def _pct_error(value: float, target: float) -> float:
    return abs(value - target) / target * 100 if target else 0.0


def evaluer_plan(analyse: dict[str, Any], plan_semaine: list[dict[str, Any]]) -> dict[str, Any]:
    foods = food_index()
    allowed = {food["food_id"] for food in analyse["aliments_autorises"]}
    cibles = analyse.get("cibles", {})
    macros = analyse["macros"]
    calories_target = float(analyse["calories_journalieres"])
    days = [day_nutrients(day, foods) for day in plan_semaine]
    n_days = max(len(days), 1)

    cal_errors = [_pct_error(d.get("calories", 0), calories_target) for d in days]
    macro_errors = {
        key: [_pct_error(d.get(key, 0), float(macros[key])) for d in days]
        for key in ("proteines_g", "glucides_g", "lipides_g")
    }

    limits = upper_limits(cibles)
    floors = {k: v for k, (v, _w) in lower_limits(cibles).items()}
    limit_violations = {
        key: sum(1 for d in days if d.get(key, 0) > limit * LIMIT_TOLERANCE) for key, limit in limits.items()
    }
    floor_misses = {
        key: sum(1 for d in days if d.get(key, 0) < floor * FLOOR_TOLERANCE) for key, floor in floors.items()
    }

    unsafe = sorted({
        fid
        for day in plan_semaine for items in day.get("repas", {}).values() for item in items
        for fid, _ in _item_ingredients(item) if fid not in allowed
    })

    counts = Counter(
        item["food_id"] for day in plan_semaine for items in day.get("repas", {}).values() for item in items
    )
    n_items = sum(counts.values())
    ingredient_days = Counter()
    for day in plan_semaine:
        ingredient_days.update({fid for items in day.get("repas", {}).values() for item in items for fid, _ in _item_ingredients(item)})
    city = str(analyse["profil"].get("ville") or "Alger")
    cost = week_cost(plan_semaine, city, foods)
    budget = float(analyse.get("budget_journalier") or 0) * n_days

    limit_checks = len(limits) * n_days
    return {
        "jours": n_days,
        "calories_erreur_moyenne_pct": round(statistics.mean(cal_errors), 2),
        "jours_calories_a_10pct": round(sum(1 for e in cal_errors if e <= 10) / n_days * 100, 1),
        "macros_erreur_moyenne_pct": {key: round(statistics.mean(v), 2) for key, v in macro_errors.items()},
        "macro_erreur_globale_pct": round(statistics.mean(statistics.mean(v) for v in macro_errors.values()), 2),
        "limites_medicales": {
            LABELS.get(key, key): {"plafond": round(limit, 1), "jours_depasses": limit_violations[key],
                                   "moyenne": round(statistics.mean(d.get(key, 0) for d in days), 1)}
            for key, limit in limits.items()
        },
        "taux_violation_limites_pct": round(sum(limit_violations.values()) / limit_checks * 100, 2) if limit_checks else 0.0,
        "planchers_nutritionnels": {
            LABELS.get(key, key): {"minimum": round(floor, 1), "jours_insuffisants": floor_misses[key],
                                   "moyenne": round(statistics.mean(d.get(key, 0) for d in days), 1)}
            for key, floor in floors.items()
        },
        "taux_planchers_manques_pct": round(sum(floor_misses.values()) / (len(floors) * n_days) * 100, 2) if floors else 0.0,
        "aliments_non_autorises": unsafe,
        "cout_semaine_DA": round(cost),
        "budget_semaine_DA": round(budget),
        "ratio_budget": round(cost / budget, 3) if budget else None,
        "budget_respecte": bool(cost <= budget * 1.05) if budget else True,
        "variete": {
            "elements_distincts": len(counts),
            "repetition_max": max(counts.values()) if counts else 0,
            "part_distincte_pct": round(len(counts) / n_items * 100, 1) if n_items else 0.0,
            "aliments_distincts": len(ingredient_days),
        },
    }
