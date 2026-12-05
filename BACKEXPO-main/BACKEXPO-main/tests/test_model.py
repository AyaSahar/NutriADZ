"""Tests of the planning model: MILP optimizer, adaptive energy, preference learning, assistant fallbacks, new API."""

import os
import random
import tempfile
from datetime import datetime, timedelta, timezone

import pytest

from adaptive import RHO_KCAL_PER_KG, estimer_depense_energetique
from assistant import analyser_texte_sante, interpreter_demande
from catalog import option_specs
from medical import analyser_profil
from optimizer import optimiser_semaine
from preferences import compute_preferences

PROFILE = {
    "nom": "Test",
    "ville": "Alger",
    "age": 45,
    "poids": 82,
    "taille": 172,
    "sexe": "homme",
    "activite": "leger",
    "travail": "bureau",
    "maladies": ["diabete", "hypertension"],
    "aliments_refuses": ["thon"],
    "budget_mensuel": 15000,
    "repas_par_jour": 4,
    "temps_cuisine_minutes": 30,
}


@pytest.fixture(scope="module")
def analyse():
    return analyser_profil(dict(PROFILE))


@pytest.fixture(scope="module")
def milp_plan(analyse):
    return optimiser_semaine(analyse)


@pytest.fixture(scope="module")
def greedy_plan(analyse):
    return optimiser_semaine(analyse, engine="greedy")


# ------------------------------------------------------------------ optimizer
def test_milp_plan_keeps_the_api_contract(milp_plan):
    for key in ("plan_semaine", "totaux_semaine", "liste_courses", "liste_courses_texte", "budget", "resume", "repas_par_jour"):
        assert key in milp_plan
    assert milp_plan["moteur"]["type"] == "milp"
    assert len(milp_plan["plan_semaine"]) == 7
    for day in milp_plan["plan_semaine"]:
        assert set(day["repas"]) == {"petit_dejeuner", "dejeuner", "collation_apres_midi", "diner"}
        for items in day["repas"].values():
            assert items
            for item in items:
                for field in ("food_id", "nom", "quantite_g", "quantite_kg", "calories", "prix_estime_DA", "ingredients"):
                    assert field in item


def test_milp_plan_is_medically_safe_and_on_target(milp_plan, analyse):
    qualite = milp_plan["qualite"]
    assert qualite["aliments_non_autorises"] == []
    ingredients = {ing["food_id"] for day in milp_plan["plan_semaine"] for items in day["repas"].values()
                   for item in items for ing in item["ingredients"]}
    assert "thon" not in ingredients
    assert qualite["calories_erreur_moyenne_pct"] < 10
    assert qualite["taux_violation_limites_pct"] <= 10
    assert qualite["limites_medicales"]["charge glycémique"]["jours_depasses"] <= 1


def test_milp_beats_greedy_baseline(milp_plan, greedy_plan):
    milp, greedy = milp_plan["qualite"], greedy_plan["qualite"]
    assert greedy_plan["moteur"]["type"] == "greedy"
    assert milp["calories_erreur_moyenne_pct"] <= greedy["calories_erreur_moyenne_pct"]
    assert milp["macro_erreur_globale_pct"] <= greedy["macro_erreur_globale_pct"]
    assert milp["taux_violation_limites_pct"] <= greedy["taux_violation_limites_pct"]


def test_banned_options_and_preferences_are_respected(analyse, milp_plan):
    used = {item["food_id"] for day in milp_plan["plan_semaine"] for items in day["repas"].values() for item in items}
    banned = {oid for oid in used if not oid.startswith("simple_")}
    banned = set(sorted(banned)[:3])
    plan = optimiser_semaine(analyse, banned_options=banned, improve=False)
    used_after = {item["food_id"] for day in plan["plan_semaine"] for items in day["repas"].values() for item in items}
    assert not banned & used_after


# ------------------------------------------------------------------ adaptive energy
def _simulate_weigh_ins(true_tdee, intake, days, every=1, noise=0.4, seed=0):
    rng = random.Random(seed)
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    weight = 85.0
    out = []
    for d in range(0, days + 1):
        if d % every == 0:
            out.append({"recorded_at": (start + timedelta(days=d)).isoformat(), "weight_kg": weight + rng.gauss(0, noise),
                        "adherence_score": 90})
        weight += (intake - true_tdee) / RHO_KCAL_PER_KG
    return out, [{"created_at": start.isoformat(), "calories": intake}]


def test_kalman_recovers_true_expenditure():
    pesees, plans = _simulate_weigh_ins(true_tdee=2200, intake=1900, days=42)
    result = estimer_depense_energetique(pesees, plans, depense_formule=2500)
    assert result["utilisable"]
    assert abs(result["depense_estimee_kcal"] - 2200) < 150
    assert result["incertitude_kcal"] < 200


def test_kalman_stays_on_formula_without_enough_data():
    pesees, plans = _simulate_weigh_ins(true_tdee=2200, intake=1900, days=5)
    result = estimer_depense_energetique(pesees, plans, depense_formule=2500)
    assert not result["utilisable"]


def test_usable_estimate_changes_calorie_target():
    base = analyser_profil(dict(PROFILE))
    formula = base["energie"]["depense_formule_kcal"]
    estimate = {"utilisable": True, "depense_estimee_kcal": formula - 300}
    adapted = analyser_profil(dict(PROFILE), estimation_energie=estimate)
    assert adapted["calories_journalieres"] < base["calories_journalieres"]
    assert adapted["energie"]["depense_retenue_kcal"] == formula - 300


# ------------------------------------------------------------------ preferences
def test_dislikes_generalise_to_similar_dishes():
    feedback = [{"option_id": "adess", "signal": "dislike"}, {"option_id": "adess", "signal": "dislike"}]
    prefs = compute_preferences(feedback, feedback)
    assert "adess" in prefs["exclus"]
    lentil_dishes = [s["id"] for s in option_specs() if any(fid == "lentilles" for fid, _ in s["ingredients"]) and s["id"] != "adess"]
    assert lentil_dishes
    assert all(prefs["scores"].get(oid, 0) < 0 for oid in lentil_dishes)


def test_likes_raise_scores_and_cold_start_uses_population():
    prefs = compute_preferences([{"option_id": "adess", "signal": "like"}], [])
    assert prefs["scores"]["adess"] > 0
    population = [{"option_id": "adess", "signal": "like"}] * 10
    cold = compute_preferences([], population)
    assert cold["scores"]["adess"] > 0
    assert cold["n_retours"] == 0


# ------------------------------------------------------------------ assistant (rule fallback, no API key in tests)
def test_rule_intent_parsing():
    demande, source = interpreter_demande("pas de poulet mardi soir, je veux du poisson", jour_courant=0)
    assert source == "regles"
    assert demande.action == "remplacer_repas"
    assert demande.jour == 1 and demande.repas == "diner"
    assert {"poulet_blanc", "poulet_cuisse"} <= set(demande.aliments_a_exclure)
    assert "poisson" in demande.tags_requis


def test_rule_health_parsing_separates_family_history():
    profil, source = analyser_texte_sante("Je suis diabétique, ma mère a de l'hypertension. Allergique aux arachides.")
    assert source == "regles"
    assert profil.maladies == ["diabete"]
    assert "cardiovasculaire" in profil.antecedents
    assert profil.allergies == ["cacahuetes"]


# ------------------------------------------------------------------ API
@pytest.fixture(scope="module")
def client():
    import importlib

    tmp = tempfile.TemporaryDirectory()
    os.environ["NUTRIALGERIE_DB_PATH"] = os.path.join(tmp.name, "api.sqlite3")
    import main
    import storage

    importlib.reload(storage)
    importlib.reload(main)
    from fastapi.testclient import TestClient

    with TestClient(main.app) as test_client:
        yield test_client
    tmp.cleanup()


@pytest.fixture(scope="module")
def plan_response(client):
    response = client.post("/plan-semaine", json=dict(PROFILE, email="test@example.com"))
    assert response.status_code == 200
    return response.json()


def test_health_lists_new_features(client):
    body = client.get("/health").json()
    assert body["version"] == "4.0.0"
    assert {"milp-optimizer", "adaptive-energy-kalman", "preference-learning", "llm-assistant"} <= set(body["features"])
    assert body["llm_disponible"] is False


def test_feedback_validation_and_preferences(client, plan_response):
    uid = plan_response["user_id"]
    assert client.post("/feedback", json={"user_id": uid, "option_id": "adess", "signal": "bogus"}).status_code == 422
    assert client.post("/feedback", json={"user_id": uid, "option_id": "adess", "signal": "dislike"}).status_code == 200
    prefs = client.get(f"/preferences/{uid}").json()
    assert prefs["n_retours"] == 1
    assert "scores" not in prefs


def test_swap_changes_only_the_requested_meal(client, plan_response):
    uid = plan_response["user_id"]
    before = client.get(f"/plans/{uid}/latest").json()["programme"]["plan_semaine"]
    response = client.post(f"/plans/{uid}/swap", json={"jour": 2, "repas": "diner", "tags_requis": ["poisson"]})
    assert response.status_code == 200, response.text
    body = response.json()
    after = body["programme"]["plan_semaine"]
    assert body["avant"] != body["apres"]
    assert any("poisson" in (opt["tags"]) for opt in option_specs() if opt["nom"] in body["apres"])
    for d in range(7):
        for meal, items in after[d]["repas"].items():
            if (d, meal) != (2, "diner"):
                assert [i["food_id"] for i in items] == [i["food_id"] for i in before[d]["repas"][meal]]
    assert body["mobile"]["mobile_contract_version"] == "2026-03-v2"
    card = body["mobile"]["daily_cards"][2]["repas"]
    dinner = next(row for row in card if row["meal_key"] == "diner")
    assert dinner["labels"] == body["apres"]
    assert [i["option_id"] for i in dinner["items"]] == [i["food_id"] for i in after[2]["repas"]["diner"]]
    assert client.post(f"/plans/{uid}/swap", json={"jour": 2, "repas": "brunch"}).status_code == 422


def test_assistant_endpoints(client, plan_response):
    uid = plan_response["user_id"]
    swap = client.post(f"/assistant/{uid}/message", json={"message": "pas de poulet jeudi midi", "jour_courant": 0}).json()
    assert swap["statut"] in {"modifie", "impossible"}
    assert swap["demande"]["jour"] == 3 and swap["demande"]["repas"] == "dejeuner"
    explain = client.post(f"/assistant/{uid}/message", json={"message": "pourquoi ce plan ?"}).json()
    assert explain["statut"] == "explique" and explain["message"]
    assert client.get(f"/plans/{uid}/explain").json()["source"] == "modele_de_texte"
    health = client.post("/assistant/parse-health", json={"texte": "insuffisance rénale"}).json()
    assert health["profil_sante"]["maladies"] == ["insuffisance_renale"]


def test_energy_endpoint(client, plan_response):
    uid = plan_response["user_id"]
    body = client.get(f"/energie/{uid}").json()
    assert body["utilisable"] is False
    assert body["depense_formule_kcal"] > 1000
    assert client.get("/energie/unknown-user").status_code == 404
