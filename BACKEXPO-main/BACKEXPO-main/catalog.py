"""
catalog.py
----------
Builds the "meal options" the optimizer chooses from: every recipe of
data/recipes.json plus single foods (fruit, dairy, bread, dried fruit) offered
as sides, breakfast extras or snacks.

Each option carries its nutrient vector, cost and glycemic load for ONE
serving, computed from the USDA-based food table (data/foods.json) and the
city-adjusted prices of price_mapper. The optimizer scales servings
continuously, so all these quantities enter the model linearly.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

try:
    from .medical import ALIMENTS
    from .price_mapper import get_reference_price_per_unit
except ImportError:
    from medical import ALIMENTS
    from price_mapper import get_reference_price_per_unit

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# output key -> foods.json field (per 100 g)
NUTRIENT_FIELDS: dict[str, str] = {
    "calories": "calories_100g",
    "proteines_g": "proteines_100g",
    "glucides_g": "glucides_100g",
    "lipides_g": "lipides_100g",
    "fibres_g": "fibres_100g",
    "sucres_g": "sucres_100g",
    "satures_g": "satures_100g",
    "sodium_mg": "sodium_100g",
    "potassium_mg": "potassium_100g",
    "phosphore_mg": "phosphore_100g",
    "calcium_mg": "calcium_100g",
    "fer_mg": "fer_100g",
    "magnesium_mg": "magnesium_100g",
    "vitamine_c_mg": "vitamine_c_100g",
    "cholesterol_mg": "cholesterol_100g",
}
# Derived quantities, also linear in servings.
DERIVED_FIELDS = ("sucres_ajoutes_g", "charge_glycemique")
ALL_FIELDS = tuple(NUTRIENT_FIELDS) + DERIVED_FIELDS

ADDED_SUGAR_FOODS = {"sucre", "miel"}
SODIUM_PER_G_SALT = 393.0          # mg of sodium in 1 g of table salt
LOW_SALT_FACTOR = 0.35             # salt kept in recipes for low-sodium profiles

SERVING_BOUNDS = {
    "plat": (0.7, 1.8),
    "petit_dejeuner": (0.7, 1.6),
    "collation": (0.6, 1.5),
    "accompagnement": (0.5, 1.5),
    "simple": (0.5, 1.5),
}

EXCLUDED_SINGLE_FRUITS = {"citron"}


@dataclass
class Option:
    id: str
    nom: str
    type: str                     # plat | petit_dejeuner | collation | accompagnement | simple
    groupe: str                   # at most one option per group and meal
    usages: tuple[str, ...]       # meal slots: plat, petit_dejeuner, petit_dejeuner_extra, accompagnement, collation
    temps_min: int
    sel_g: float
    tags: tuple[str, ...]
    ingredients: tuple[tuple[str, float], ...]   # (food_id, grams per serving)
    min_portion: float
    max_portion: float
    nutriments: dict[str, float] = field(default_factory=dict)   # per serving
    cout_DA: float = 0.0                                        # per serving
    poids_g: float = 0.0                                        # per serving

    def to_public(self) -> dict[str, Any]:
        return {"id": self.id, "nom": self.nom, "type": self.type, "groupe": self.groupe, "tags": list(self.tags)}


@lru_cache(maxsize=1)
def _recipes_raw() -> dict[str, Any]:
    with open(os.path.join(BASE_DIR, "data", "recipes.json"), encoding="utf-8") as handle:
        return json.load(handle)


def food_index() -> dict[str, dict[str, Any]]:
    return {food["food_id"]: food for food in ALIMENTS}


def _category(food: dict[str, Any]) -> str:
    return food.get("categorie_normalisee", "")


def nutrients_for(food: dict[str, Any], grams: float) -> dict[str, float]:
    factor = grams / 100.0
    values = {key: float(food.get(src, 0) or 0) * factor for key, src in NUTRIENT_FIELDS.items()}
    available_carbs = max(float(food.get("glucides_100g", 0) or 0) - float(food.get("fibres_100g", 0) or 0), 0.0)
    values["charge_glycemique"] = float(food.get("index_glycemique", 0) or 0) * available_carbs * factor / 100.0
    values["sucres_ajoutes_g"] = values["sucres_g"] if food["food_id"] in ADDED_SUGAR_FOODS else 0.0
    return values


def _single_food_options(raw: dict[str, Any], foods: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Wrap single foods (fruit, dairy, bread, dried fruit) as one-ingredient options."""
    config = raw.get("aliments_simples", {})
    usage_map = {"accompagnement": "accompagnement", "petit_dejeuner_extra": "petit_dejeuner_extra", "collation": "collation"}
    options = []
    listed_elsewhere = {fid for g, spec in config.items() if not g.startswith("_") for fid in spec.get("food_ids", [])}
    for groupe, spec in config.items():
        if groupe.startswith("_"):
            continue
        if groupe == "fruit":
            food_ids = [
                fid for fid, food in foods.items()
                if _category(food) == "fruit" and fid not in EXCLUDED_SINGLE_FRUITS and fid not in listed_elsewhere
            ]
        else:
            food_ids = spec["food_ids"]
        for fid in food_ids:
            if fid not in foods:
                continue
            portion = spec["portion_g"][fid] if isinstance(spec["portion_g"], dict) else spec["portion_g"]
            options.append({
                "id": f"simple_{fid}",
                "nom": foods[fid]["nom"],
                "type": "simple",
                "groupe": groupe,
                "usages": [usage_map[t] for t in spec["types"]],
                "temps_min": 0,
                "sel_g": 0.0,
                "tags": [groupe],
                "ingredients": [{"food_id": fid, "g": portion}],
            })
    return options


def _usages_for_recipe(recipe: dict[str, Any]) -> list[str]:
    kind = recipe["type"]
    if kind == "plat":
        return ["plat"]
    if kind == "petit_dejeuner":
        return ["petit_dejeuner"]
    if kind == "collation":
        return ["collation"]
    return ["accompagnement"]


def build_options(allowed_food_ids: set[str], city: str, low_salt: bool = False) -> list[Option]:
    """Options whose every ingredient is allowed for this profile, priced for this city."""
    foods = food_index()
    raw = _recipes_raw()
    price_cache: dict[str, float] = {}

    def price_per_kg(fid: str) -> float:
        if fid not in price_cache:
            food = foods[fid]
            price_cache[fid] = float(get_reference_price_per_unit(fid, food_category=food.get("categorie"), city=city))
        return price_cache[fid]

    specs = [dict(r, usages=_usages_for_recipe(r)) for r in raw["recettes"]] + _single_food_options(raw, foods)
    options: list[Option] = []
    for spec in specs:
        ingredients = tuple((item["food_id"], float(item["g"])) for item in spec["ingredients"])
        if any(fid not in foods for fid, _ in ingredients):
            continue
        if any(fid not in allowed_food_ids for fid, _ in ingredients):
            continue
        kind = spec["type"]
        groupe = spec.get("groupe") or {"plat": "plat", "petit_dejeuner": "petit_dejeuner", "collation": "collation"}.get(kind, kind)
        salt = float(spec.get("sel_g", 0)) * (LOW_SALT_FACTOR if low_salt else 1.0)

        totals = {key: 0.0 for key in ALL_FIELDS}
        cost = 0.0
        weight = 0.0
        for fid, grams in ingredients:
            for key, value in nutrients_for(foods[fid], grams).items():
                totals[key] += value
            cost += price_per_kg(fid) * grams / 1000.0
            weight += grams
        totals["sodium_mg"] += salt * SODIUM_PER_G_SALT

        low, high = SERVING_BOUNDS.get(kind, SERVING_BOUNDS["simple"])
        options.append(Option(
            id=spec["id"],
            nom=spec["nom"],
            type=kind,
            groupe=groupe,
            usages=tuple(spec["usages"]),
            temps_min=int(spec.get("temps_min", 0)),
            sel_g=round(salt, 2),
            tags=tuple(spec.get("tags", [])),
            ingredients=ingredients,
            min_portion=low,
            max_portion=high,
            nutriments=totals,
            cout_DA=cost,
            poids_g=weight,
        ))
    return options


@lru_cache(maxsize=1)
def option_specs() -> tuple[dict[str, Any], ...]:
    """Every option of the catalogue, independent of any profile (for preference learning)."""
    foods = food_index()
    raw = _recipes_raw()
    specs = []
    for spec in [dict(r, usages=_usages_for_recipe(r)) for r in raw["recettes"]] + _single_food_options(raw, foods):
        kind = spec["type"]
        specs.append({
            "id": spec["id"],
            "nom": spec["nom"],
            "type": kind,
            "groupe": spec.get("groupe") or {"plat": "plat", "petit_dejeuner": "petit_dejeuner", "collation": "collation"}.get(kind, kind),
            "tags": list(spec.get("tags", [])),
            "ingredients": [(item["food_id"], float(item["g"])) for item in spec["ingredients"]],
        })
    return tuple(specs)


def all_option_ids() -> list[str]:
    return [spec["id"] for spec in option_specs()]
