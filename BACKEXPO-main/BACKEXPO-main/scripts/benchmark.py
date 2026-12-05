"""
Benchmark: greedy baseline vs MILP planner on synthetic user profiles.

    python scripts/benchmark.py --n 200 --workers 8

Profiles are drawn with a fixed seed (reproducible) from distributions loosely
matched to the Algerian adult population: diabetes ~15 %, hypertension ~25 %,
dyslipidemia ~15 %, anemia (mostly women) ~12 %, chronic kidney disease ~4 %,
family history of diabetes ~25 %, monthly food budgets 6,000–25,000 DA,
2–6 meals per day, 15–90 min of cooking time. Both engines get the exact same
analysed profile; evaluation.evaluer_plan() scores both from ingredient grams.

Writes benchmark/results.json and benchmark/BENCHMARK.md.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from typing import Any

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

CITIES = ["Alger", "Oran", "Constantine", "Annaba", "Blida", "Sétif", "Béjaïa", "Tlemcen", "Batna", "Ouargla", "Adrar"]
ALLERGY_POOL = ["oeufs", "lait", "sardines", "cacahuetes", "amandes", "thon"]
PREFERENCE_POOL = ["lentilles", "poulet", "sardines", "courgettes", "pois chiches", "couscous", "oeufs", "merlan", "riz"]


def synthetic_profile(rng: random.Random, index: int) -> dict[str, Any]:
    sexe = rng.choice(["homme", "femme"])
    age = int(min(max(rng.gauss(44, 15), 18), 85))
    taille = rng.gauss(175 if sexe == "homme" else 162, 7)
    bmi = min(max(rng.gauss(27, 5), 17.5), 42)
    poids = round(bmi * (taille / 100) ** 2, 1)
    maladies = []
    if rng.random() < (0.08 + 0.004 * max(age - 30, 0)):
        maladies.append("diabete")
    if rng.random() < (0.05 + 0.007 * max(age - 25, 0)):
        maladies.append("hypertension")
    if rng.random() < 0.15:
        maladies.append("cholesterol")
    if rng.random() < (0.18 if sexe == "femme" else 0.05):
        maladies.append("anemie")
    if rng.random() < (0.02 + 0.001 * max(age - 40, 0)):
        maladies.append("insuffisance_renale")
    antecedents = []
    if rng.random() < 0.25:
        antecedents.append("diabete_familial")
    if rng.random() < 0.08 + 0.002 * max(age - 40, 0):
        antecedents.append("cardiovasculaire")
    objectif = "perte_de_poids" if bmi >= 27 and rng.random() < 0.6 else ("prise_de_masse" if bmi < 20 and rng.random() < 0.5 else "maintien")
    return {
        "user_id": f"synthetic-{index}",
        "nom": f"Profil {index}",
        "ville": rng.choice(CITIES),
        "age": age,
        "poids": poids,
        "taille": round(taille, 1),
        "sexe": sexe,
        "activite": rng.choices(["sedentaire", "leger", "modere", "actif", "tres_actif"], [35, 30, 20, 10, 5])[0],
        "type_travail": rng.choices(["bureau", "physique"], [75, 25])[0],
        "maladies": maladies,
        "antecedents": antecedents,
        "allergies": rng.sample(ALLERGY_POOL, 1) if rng.random() < 0.12 else [],
        "preferences": rng.sample(PREFERENCE_POOL, rng.randint(0, 2)),
        "objectif": objectif,
        "budget_mensuel": round(math.exp(rng.uniform(math.log(6000), math.log(25000))), -2),
        "repas_par_jour": rng.choices([2, 3, 4, 5, 6], [5, 40, 30, 20, 5])[0],
        "temps_cuisine_minutes": rng.choice([15, 20, 30, 45, 60, 90]),
        "foyer_personnes": 1,
    }


def run_one(profile: dict[str, Any]) -> dict[str, Any]:
    import medical
    import optimizer

    analyse = medical.analyser_profil(profile)
    result: dict[str, Any] = {"profil": profile, "conditions": analyse["profil"]["maladies"] + analyse["profil"]["antecedents"]}
    for engine in ("greedy", "milp"):
        started = time.perf_counter()
        try:
            programme = optimizer.optimiser_semaine(analyse, engine=engine)
        except Exception as exc:  # record the crash instead of aborting the benchmark
            result[engine] = {"temps_s": None, "moteur": engine, "repli": None, "erreur": repr(exc), "qualite": None}
            continue
        elapsed = time.perf_counter() - started
        quality = programme["qualite"]
        result[engine] = {
            "temps_s": round(elapsed, 3),
            "moteur": programme["moteur"].get("type"),
            "repli": programme["moteur"].get("repli"),
            "qualite": quality,
        }
    return result


def _stats(values: list[float]) -> dict[str, float]:
    values = sorted(values)
    if not values:
        return {}
    p90 = values[min(len(values) - 1, int(round(0.9 * (len(values) - 1))))]
    return {"moyenne": round(statistics.mean(values), 2), "mediane": round(statistics.median(values), 2), "p90": round(p90, 2)}


def aggregate(all_results: list[dict[str, Any]], engine: str) -> dict[str, Any]:
    results = [r for r in all_results if r[engine]["qualite"] is not None]
    q = [r[engine]["qualite"] for r in results]
    return {
        "calories_erreur_pct": _stats([x["calories_erreur_moyenne_pct"] for x in q]),
        "macro_erreur_pct": _stats([x["macro_erreur_globale_pct"] for x in q]),
        "proteines_erreur_pct": _stats([x["macros_erreur_moyenne_pct"]["proteines_g"] for x in q]),
        "jours_calories_a_10pct": round(statistics.mean(x["jours_calories_a_10pct"] for x in q), 1),
        "taux_violation_limites_pct": round(statistics.mean(x["taux_violation_limites_pct"] for x in q), 2),
        "plans_sans_violation_pct": round(sum(1 for x in q if all(v["jours_depasses"] == 0 for v in x["limites_medicales"].values())) / len(q) * 100, 1),
        "taux_planchers_manques_pct": round(statistics.mean(x["taux_planchers_manques_pct"] for x in q), 2),
        "ratio_budget": _stats([x["ratio_budget"] for x in q if x["ratio_budget"] is not None]),
        "plans_dans_le_budget_pct": round(sum(1 for x in q if x["budget_respecte"]) / len(q) * 100, 1),
        "elements_distincts": round(statistics.mean(x["variete"]["elements_distincts"] for x in q), 1),
        "repetition_max": round(statistics.mean(x["variete"]["repetition_max"] for x in q), 1),
        "aliments_distincts": round(statistics.mean(x["variete"]["aliments_distincts"] for x in q), 1),
        "aliments_non_autorises": sum(len(x["aliments_non_autorises"]) for x in q),
        "temps_s": _stats([r[engine]["temps_s"] for r in results]),
        "replis": sum(1 for r in results if r[engine]["repli"]),
        "plantages": len(all_results) - len(results),
    }


def by_condition(results: list[dict[str, Any]]) -> dict[str, Any]:
    table = {}
    for condition in ("diabete", "hypertension", "cholesterol", "anemie", "insuffisance_renale", "cardiovasculaire"):
        subset = [r for r in results if condition in r["conditions"] and r["greedy"]["qualite"] and r["milp"]["qualite"]]
        if not subset:
            continue
        table[condition] = {
            "n": len(subset),
            **{
                engine: {
                    "taux_violation_limites_pct": round(statistics.mean(r[engine]["qualite"]["taux_violation_limites_pct"] for r in subset), 2),
                    "calories_erreur_pct": round(statistics.mean(r[engine]["qualite"]["calories_erreur_moyenne_pct"] for r in subset), 2),
                }
                for engine in ("greedy", "milp")
            },
        }
    return table


def write_markdown(summary: dict[str, Any], path: str) -> None:
    g, m = summary["greedy"], summary["milp"]
    rows = [
        ("Calorie error, mean % (median)", f"{g['calories_erreur_pct']['moyenne']} ({g['calories_erreur_pct']['mediane']})", f"{m['calories_erreur_pct']['moyenne']} ({m['calories_erreur_pct']['mediane']})"),
        ("Days within ±10 % of calorie target", f"{g['jours_calories_a_10pct']} %", f"{m['jours_calories_a_10pct']} %"),
        ("Macro error (protein/carbs/fat), mean %", g["macro_erreur_pct"]["moyenne"], m["macro_erreur_pct"]["moyenne"]),
        ("Protein error, mean %", g["proteines_erreur_pct"]["moyenne"], m["proteines_erreur_pct"]["moyenne"]),
        ("Medical-limit violations (day × limit), %", g["taux_violation_limites_pct"], m["taux_violation_limites_pct"]),
        ("Plans with zero medical-limit violation", f"{g['plans_sans_violation_pct']} %", f"{m['plans_sans_violation_pct']} %"),
        ("Nutrient floors missed (fiber, iron, calcium…), %", g["taux_planchers_manques_pct"], m["taux_planchers_manques_pct"]),
        ("Cost / budget, mean (p90)", f"{g['ratio_budget']['moyenne']} ({g['ratio_budget']['p90']})", f"{m['ratio_budget']['moyenne']} ({m['ratio_budget']['p90']})"),
        ("Plans within budget (+5 %)", f"{g['plans_dans_le_budget_pct']} %", f"{m['plans_dans_le_budget_pct']} %"),
        ("Distinct ingredients per week", g["aliments_distincts"], m["aliments_distincts"]),
        ("Distinct served items per week (foods for greedy, dishes for MILP)", g["elements_distincts"], m["elements_distincts"]),
        ("Max times one served item appears per week", g["repetition_max"], m["repetition_max"]),
        ("Disallowed foods served", g["aliments_non_autorises"], m["aliments_non_autorises"]),
        ("Crashes (no plan returned)", g["plantages"], m["plantages"]),
        ("Planning time, median s (p90)", f"{g['temps_s']['mediane']} ({g['temps_s']['p90']})", f"{m['temps_s']['mediane']} ({m['temps_s']['p90']})"),
    ]
    lines = [
        "# Benchmark — greedy baseline vs MILP planner",
        "",
        f"{summary['n']} synthetic profiles, seed {summary['seed']}, generated {summary['date']} "
        f"(`python scripts/benchmark.py --n {summary['n']} --seed {summary['seed']}`).",
        "Both engines receive the same analysed profile; every metric is recomputed from ingredient grams by `evaluation.py`.",
        "",
        "| Metric | Greedy (before) | MILP (after) |",
        "|---|---|---|",
        *[f"| {name} | {before} | {after} |" for name, before, after in rows],
        "",
        "## Medical-limit violations by condition",
        "",
        "| Condition | n | Greedy violations % | MILP violations % | Greedy calorie err % | MILP calorie err % |",
        "|---|---|---|---|---|---|",
    ]
    for condition, row in summary["par_condition"].items():
        lines.append(
            f"| {condition} | {row['n']} | {row['greedy']['taux_violation_limites_pct']} | {row['milp']['taux_violation_limites_pct']} "
            f"| {row['greedy']['calories_erreur_pct']} | {row['milp']['calories_erreur_pct']} |"
        )
    lines += [
        "",
        "Notes: a day violates a limit when it exceeds it by more than 5 %; a floor is missed below 90 %. "
        "MILP dishes include cooking salt in their sodium; greedy items do not, which favours the greedy baseline on sodium. "
        "Costs use the same city-adjusted ingredient prices for both engines.",
    ]
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--n", type=int, default=200)
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    parser.add_argument("--out", default=os.path.join(ROOT, "benchmark"))
    args = parser.parse_args()

    rng = random.Random(args.seed)
    profiles = [synthetic_profile(rng, i) for i in range(args.n)]
    started = time.time()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        results = []
        for i, result in enumerate(pool.map(run_one, profiles, chunksize=1), start=1):
            results.append(result)
            if i % 10 == 0 or i == args.n:
                print(f"{i}/{args.n} profils ({time.time() - started:.0f} s)", flush=True)

    summary = {
        "n": args.n,
        "seed": args.seed,
        "date": time.strftime("%Y-%m-%d"),
        "greedy": aggregate(results, "greedy"),
        "milp": aggregate(results, "milp"),
        "par_condition": by_condition(results),
    }
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "results.json"), "w", encoding="utf-8") as handle:
        json.dump({"summary": summary, "results": results}, handle, ensure_ascii=False, indent=1)
    write_markdown(summary, os.path.join(args.out, "BENCHMARK.md"))
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
