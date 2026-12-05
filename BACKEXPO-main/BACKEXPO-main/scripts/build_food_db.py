"""
Build data/foods.json from the USDA FoodData Central "SR Legacy" release.

Usage:
    python scripts/build_food_db.py <path-to-extracted-sr-legacy-csv-folder>

The folder is the extracted content of
https://fdc.nal.usda.gov/fdc-datasets/FoodData_Central_sr_legacy_food_csv_2018-04.zip

data/food_sources.json lists every food the planner knows about, with its local
metadata (French name, meals, glycemic index, reference price) and the USDA
fdc_id that provides its nutrient values per 100 g. A food can instead be a
"composite" of other foods (e.g. kesra = semolina + olive oil + salt).
Glycemic index is not part of USDA data: values come from the existing project
data and the international GI tables (Atkinson et al., Diabetes Care 2008/2021).
"""

from __future__ import annotations

import csv
import json
import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCES = os.path.join(BASE_DIR, "data", "food_sources.json")
OUTPUT = os.path.join(BASE_DIR, "data", "foods.json")

# USDA nutrient_id -> field name in foods.json (all values per 100 g edible portion)
NUTRIENTS = {
    1008: "calories_100g",
    1003: "proteines_100g",
    1005: "glucides_100g",
    1004: "lipides_100g",
    1079: "fibres_100g",
    2000: "sucres_100g",
    1258: "satures_100g",
    1093: "sodium_100g",          # mg
    1092: "potassium_100g",       # mg
    1091: "phosphore_100g",       # mg
    1087: "calcium_100g",         # mg
    1089: "fer_100g",             # mg
    1090: "magnesium_100g",       # mg
    1162: "vitamine_c_100g",      # mg
    1253: "cholesterol_100g",     # mg
}


def load_usda(folder: str, wanted: set[int]) -> tuple[dict[int, dict[str, float]], dict[int, str]]:
    descriptions: dict[int, str] = {}
    with open(os.path.join(folder, "food.csv"), encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            fdc_id = int(row["fdc_id"])
            if fdc_id in wanted:
                descriptions[fdc_id] = row["description"]

    values: dict[int, dict[str, float]] = {fdc_id: {} for fdc_id in wanted}
    with open(os.path.join(folder, "food_nutrient.csv"), encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            fdc_id = int(row["fdc_id"])
            if fdc_id not in wanted:
                continue
            field = NUTRIENTS.get(int(row["nutrient_id"]))
            if field and row["amount"] != "":
                values[fdc_id][field] = float(row["amount"])
    return values, descriptions


def main(folder: str) -> None:
    sources = json.load(open(SOURCES, encoding="utf-8"))
    wanted = {int(item["fdc_id"]) for item in sources if item.get("fdc_id")}
    usda, descriptions = load_usda(folder, wanted)

    missing = sorted(fdc_id for fdc_id in wanted if fdc_id not in descriptions)
    if missing:
        raise SystemExit(f"fdc_id absents de la base USDA : {missing}")

    by_id: dict[str, dict] = {}
    foods: list[dict] = []
    for item in sources:
        food = {key: item[key] for key in ("id", "food_id", "nom", "categorie", "repas", "local", "index_glycemique", "prix_ref_DA_kg")}
        if item.get("fdc_id"):
            nutrients = usda[int(item["fdc_id"])]
            food["source"] = {"base": "USDA FoodData Central SR Legacy", "fdc_id": int(item["fdc_id"]), "description": descriptions[int(item["fdc_id"])]}
        else:
            composite = item["composite"]
            nutrients = {field: 0.0 for field in NUTRIENTS.values()}
            for part in composite["parts"]:
                base = by_id[part["food_id"]]
                for field in NUTRIENTS.values():
                    nutrients[field] += float(base.get(field, 0) or 0) * float(part["fraction"])
            nutrients["sodium_100g"] += float(composite.get("sodium_ajoute_mg", 0))
            food["source"] = {"base": "composite", "description": composite["description"]}
        if item.get("proxy"):
            food["source"]["proxy"] = item["proxy"]
        for field in NUTRIENTS.values():
            food[field] = round(float(nutrients.get(field, 0.0) or 0.0), 2)
        by_id[food["food_id"]] = food
        foods.append(food)

    with open(OUTPUT, "w", encoding="utf-8") as handle:
        json.dump(foods, handle, ensure_ascii=False, indent=1)
    print(f"{len(foods)} aliments écrits dans {OUTPUT}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
