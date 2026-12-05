from __future__ import annotations

import os
from datetime import datetime
from contextlib import asynccontextmanager
from typing import Any
from uuid import uuid4

try:
    from fastapi import FastAPI, HTTPException
    from fastapi.middleware.cors import CORSMiddleware
    from pydantic import BaseModel, Field, field_validator, model_validator
except Exception:  # pragma: no cover
    FastAPI = None
    HTTPException = Exception
    BaseModel = object
    Field = lambda default=None, **kwargs: default

    def field_validator(*args, **kwargs):
        def decorator(func):
            return func
        return decorator

    def model_validator(*args, **kwargs):
        def decorator(func):
            return func
        return decorator

try:  # package import
    from .adaptive import estimer_depense_energetique
    from .assistant import analyser_texte_sante, expliquer_plan, interpreter_demande, llm_disponible
    from .medical import analyser_profil
    from .milp_planner import DAYS
    from .optimizer import optimiser_semaine, regenerer_repas
    from .preferences import SIGNALS, compute_preferences
    from .serializers import build_mobile_payload, build_profile_summary
    from .storage import (
        find_user_by_email,
        get_calorie_targets_history,
        get_dashboard_payload,
        get_feedback,
        get_latest_plan,
        get_latest_profile,
        get_plan_history,
        get_progress_history,
        get_progress_summary,
        init_db,
        save_feedback,
        save_profile_snapshot,
        save_progress,
        save_weekly_plan,
    )
except Exception:  # script import
    from adaptive import estimer_depense_energetique
    from assistant import analyser_texte_sante, expliquer_plan, interpreter_demande, llm_disponible
    from medical import analyser_profil
    from milp_planner import DAYS
    from optimizer import optimiser_semaine, regenerer_repas
    from preferences import SIGNALS, compute_preferences
    from serializers import build_mobile_payload, build_profile_summary
    from storage import (
        find_user_by_email,
        get_calorie_targets_history,
        get_dashboard_payload,
        get_feedback,
        get_latest_plan,
        get_latest_profile,
        get_plan_history,
        get_progress_history,
        get_progress_summary,
        init_db,
        save_feedback,
        save_profile_snapshot,
        save_progress,
        save_weekly_plan,
    )


BACKEND_VERSION = "4.0.0"
API_CONTRACT_VERSION = "2026-03-v2"


class ProfilePayload(BaseModel):
    user_id: str | None = None
    email: str | None = None
    nom: str | None = None
    ville: str | None = "Alger"
    age: int = Field(ge=12, le=100)
    poids: float = Field(gt=25, lt=300)
    taille: float = Field(gt=100, lt=250)
    sexe: str
    activite: str = "sedentaire"
    travail: str | None = None
    type_travail: str | None = None
    maladies: list[str] = Field(default_factory=list)
    antecedents: list[str] = Field(default_factory=list)
    allergies: list[str] = Field(default_factory=list)
    preferences: list[str] = Field(default_factory=list)
    aliments_refuses: list[str] = Field(default_factory=list)
    objectif: str = "maintien"
    budget_mensuel: float | None = Field(default=None, gt=0)
    budget: float | None = Field(default=None, gt=0)
    temps_cuisine_minutes: int | None = Field(default=30, ge=5, le=180)
    repas_par_jour: int | None = Field(default=3, ge=2, le=6)
    foyer_personnes: int | None = Field(default=1, ge=1, le=12)

    @field_validator("sexe")
    @classmethod
    def validate_sexe(cls, value: str) -> str:
        allowed = {"homme", "femme"}
        normalized = str(value or "").strip().lower()
        if normalized not in allowed:
            raise ValueError("sexe doit être 'homme' ou 'femme'")
        return normalized

    @field_validator("activite")
    @classmethod
    def validate_activite(cls, value: str) -> str:
        allowed = {"sedentaire", "leger", "modere", "actif", "tres_actif"}
        normalized = str(value or "").strip().lower().replace("é", "e")
        if normalized == "très_actif":
            normalized = "tres_actif"
        if normalized not in allowed:
            raise ValueError("activite invalide")
        return normalized

    @model_validator(mode="after")
    def ensure_budget_present(self):
        if self.budget_mensuel is None and self.budget is None:
            self.budget_mensuel = 12000.0
        return self


class ProgressPayload(BaseModel):
    user_id: str
    recorded_at: str | None = None
    weight_kg: float | None = Field(default=None, gt=20, lt=300)
    glycemia_mg_dl: float | None = Field(default=None, gt=20, lt=600)
    systolic_mm_hg: float | None = Field(default=None, gt=50, lt=260)
    diastolic_mm_hg: float | None = Field(default=None, gt=30, lt=180)
    adherence_score: float | None = Field(default=None, ge=0, le=100)
    spent_da: float | None = Field(default=None, ge=0)
    notes: str | None = None


class FeedbackPayload(BaseModel):
    user_id: str
    option_id: str
    signal: str
    plan_id: int | None = None
    jour: int | None = Field(default=None, ge=0, le=6)
    repas: str | None = None

    @field_validator("signal")
    @classmethod
    def validate_signal(cls, value: str) -> str:
        if value not in SIGNALS:
            raise ValueError(f"signal doit être parmi {sorted(SIGNALS)}")
        return value


class SwapPayload(BaseModel):
    jour: int = Field(ge=0, le=6)
    repas: str
    aliments_a_exclure: list[str] = Field(default_factory=list)
    tags_requis: list[str] = Field(default_factory=list)


class AssistantMessagePayload(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    jour_courant: int | None = Field(default=None, ge=0, le=6)


class HealthTextPayload(BaseModel):
    texte: str = Field(min_length=1, max_length=4000)


def _model_to_dict(payload: Any) -> dict[str, Any]:
    if hasattr(payload, "model_dump"):
        return payload.model_dump(exclude_none=True)
    if hasattr(payload, "dict"):
        return payload.dict(exclude_none=True)
    return dict(payload)


def _ensure_user_id(profile: dict[str, Any]) -> str:
    existing = str(profile.get("user_id") or "").strip()
    if existing:
        return existing
    # Use email as primary identifier, fallback to name
    email = str(profile.get("email") or "").strip()
    if email:
        # Extract username from email and add random suffix
        username = email.split("@")[0].lower().replace(".", "-").replace("_", "-")
        return f"{username}-{uuid4().hex[:8]}"
    # Fallback to name if no email
    base_name = str(profile.get("nom") or "user").strip().lower().replace(" ", "-")
    return f"{base_name}-{uuid4().hex[:8]}"


def _energy_estimate(user_id: str, analyse: dict[str, Any]) -> dict[str, Any] | None:
    """Kalman estimate of the user's real expenditure from logged weights (None without weigh-ins)."""
    weigh_ins = [p for p in get_progress_history(user_id) if p.get("weight_kg") is not None]
    if len(weigh_ins) < 2:
        return None
    return estimer_depense_energetique(
        weigh_ins,
        get_calorie_targets_history(user_id),
        depense_formule=float(analyse["energie"]["depense_formule_kcal"]),
        apport_par_defaut=float(analyse["calories_journalieres"]),
    )


def _preferences(user_id: str) -> dict[str, Any] | None:
    user_feedback = get_feedback(user_id)
    all_feedback = get_feedback()
    if not user_feedback and not all_feedback:
        return None
    return compute_preferences(user_feedback, all_feedback)


def _recent_option_ids(user_id: str) -> set[str]:
    latest = get_latest_plan(user_id)
    if not latest:
        return set()
    return {
        item["food_id"]
        for day in latest.get("programme", {}).get("plan_semaine", [])
        for items in day.get("repas", {}).values()
        for item in items
    }


def _analyse_summary(analyse: dict[str, Any]) -> dict[str, Any]:
    return {
        "profil": analyse["profil"],
        "calories_journalieres": analyse["calories_journalieres"],
        "macros": analyse["macros"],
        "budget_journalier": analyse["budget_journalier"],
        "budget_hebdomadaire": analyse["budget_hebdomadaire"],
        "budget_mensuel": analyse["budget_mensuel"],
        "nb_aliments_autorises": analyse["nb_aliments_autorises"],
        "nb_aliments_exclus": analyse["nb_aliments_exclus"],
        "aliments_exclus": analyse["aliments_exclus"][:25],
        "insights": analyse["insights"],
        "contraintes": analyse.get("contraintes", {}),
        "cibles": analyse.get("cibles", {}),
        "energie": analyse.get("energie", {}),
    }


def build_weekly_plan(profile: dict[str, Any], persist: bool = True) -> dict[str, Any]:
    materialized_profile = dict(profile)
    user_id = materialized_profile["user_id"] = _ensure_user_id(materialized_profile)
    analyse = analyser_profil(materialized_profile)

    preferences = None
    recent: set[str] = set()
    if persist:
        estimate = _energy_estimate(user_id, analyse)
        if estimate and estimate.get("utilisable"):
            analyse = analyser_profil(materialized_profile, estimation_energie=estimate)
        elif estimate:
            analyse["energie"]["estimation"] = estimate
        preferences = _preferences(user_id)
        recent = _recent_option_ids(user_id)

    programme = optimiser_semaine(
        analyse,
        preference_scores=(preferences or {}).get("scores"),
        recent_option_ids=recent,
        banned_options=set((preferences or {}).get("exclus", [])),
    )
    if preferences:
        programme["personnalisation"] = {
            "n_retours": preferences["n_retours"],
            "plats_preferes": preferences["plats_preferes"],
            "plats_evites": preferences["plats_evites"],
            "exclus": preferences["exclus"],
        }
    progress_summary = get_progress_summary(user_id) if persist else None
    mobile_payload = build_mobile_payload(analyse, programme, progress_summary)

    persistence = None
    if persist:
        save_profile_snapshot(
            materialized_profile["user_id"],
            analyse["profil"],
            analyse=analyse,
            summary=build_profile_summary(analyse),
        )
        persistence = save_weekly_plan(
            materialized_profile["user_id"],
            analyse["profil"],
            analyse,
            programme,
            mobile_payload,
        )

    return {
        "user_id": materialized_profile["user_id"],
        "analyse": _analyse_summary(analyse),
        "programme": programme,
        "mobile": mobile_payload,
        "meta": {
            "backend_version": BACKEND_VERSION,
            "api_contract_version": API_CONTRACT_VERSION,
            "ville_prix": analyse["profil"].get("ville", "Alger"),
            "budget_status": programme.get("budget", {}),
            "persistence": persistence,
        },
    }


class PlanError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def swap_meal(
    user_id: str,
    jour: int,
    repas: str,
    aliments_a_exclure: list[str] | None = None,
    tags_requis: list[str] | None = None,
) -> dict[str, Any]:
    """Re-optimise one meal of the user's latest plan and save the result as a new plan version."""
    latest = get_latest_plan(user_id)
    if not latest:
        raise PlanError(404, "Aucun plan trouvé")
    analyse, programme = latest["analyse"], latest["programme"]
    week = programme.get("plan_semaine", [])
    if not 0 <= jour < len(week) or repas not in week[jour].get("repas", {}):
        raise PlanError(422, f"Repas '{repas}' introuvable le jour {jour}")

    preferences = _preferences(user_id) or {}
    replaced = [item for item in week[jour]["repas"][repas] if item.get("categorie") in {"plat", "petit_dejeuner", "collation"}]
    updated = regenerer_repas(
        analyse,
        programme,
        jour,
        repas,
        banned_foods=set(aliments_a_exclure or []),
        required_tags=set(tags_requis or []),
        banned_options=set(preferences.get("exclus", [])) | {item["food_id"] for item in replaced},
        preference_scores=preferences.get("scores"),
    )
    if updated is None:
        raise PlanError(409, "Aucun repas compatible avec ces contraintes")

    for item in replaced:  # implicit feedback: the user swapped this dish away
        save_feedback(user_id, item["food_id"], "swapped_out", plan_id=latest["plan_id"], jour=jour, repas=repas)
    mobile_payload = build_mobile_payload(analyse, updated, get_progress_summary(user_id))
    persistence = save_weekly_plan(user_id, analyse["profil"], analyse, updated, mobile_payload)
    return {
        "user_id": user_id,
        "jour": jour,
        "repas": repas,
        "avant": [item["nom"] for item in week[jour]["repas"][repas]],
        "apres": [item["nom"] for item in updated["plan_semaine"][jour]["repas"][repas]],
        "programme": updated,
        "mobile": mobile_payload,
        "meta": {"backend_version": BACKEND_VERSION, "api_contract_version": API_CONTRACT_VERSION, "persistence": persistence},
    }


if FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_db()
        yield

    app = FastAPI(title="NutriAlgerie Backend", version=BACKEND_VERSION, lifespan=lifespan)

    _cors_raw = os.environ.get(
        "CORS_ORIGINS",
        "http://localhost:8081,http://127.0.0.1:8081,http://localhost:19006,http://127.0.0.1:19006,http://localhost:3000,http://127.0.0.1:3000",
    ).strip()
    _cors_origins = [o.strip() for o in _cors_raw.split(",") if o.strip()]
    if _cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=_cors_origins,
            allow_credentials=False,
            allow_methods=["*"],
            allow_headers=["*"],
        )
else:
    app = None


if app:
    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "service": "nutrialgerie-backend",
            "version": BACKEND_VERSION,
            "contracts": ["weekly-plan-v2", "mobile-dashboard-v2"],
            "features": [
                "dynamic-meals",
                "cooking-time-aware",
                "antecedent-aware-medical-rules",
                "city-price-adjustment",
                "milp-optimizer",
                "usda-nutrient-targets",
                "recipe-catalogue",
                "adaptive-energy-kalman",
                "preference-learning",
                "meal-swap",
                "llm-assistant",
            ],
            "llm_disponible": llm_disponible(),
        }


    @app.post("/analyse-profil")
    def analyse_profil(payload: ProfilePayload) -> dict[str, Any]:
        profile = _model_to_dict(payload)
        profile["user_id"] = _ensure_user_id(profile)
        analyse = analyser_profil(profile)
        profile_summary = build_profile_summary(analyse)
        save_profile_snapshot(profile["user_id"], analyse["profil"], analyse=analyse, summary=profile_summary)
        return {
            "user_id": profile["user_id"],
            "profil": analyse["profil"],
            "calories_journalieres": analyse["calories_journalieres"],
            "macros": analyse["macros"],
            "budget_journalier": analyse["budget_journalier"],
            "budget_hebdomadaire": analyse["budget_hebdomadaire"],
            "budget_mensuel": analyse["budget_mensuel"],
            "nb_aliments_autorises": analyse["nb_aliments_autorises"],
            "nb_aliments_exclus": analyse["nb_aliments_exclus"],
            "aliments_exclus": analyse["aliments_exclus"][:25],
            "insights": analyse["insights"],
            "profile_summary": profile_summary,
            "contraintes": analyse.get("contraintes", {}),
            "cibles": analyse.get("cibles", {}),
            "energie": analyse.get("energie", {}),
        }


    @app.post("/plan-semaine")
    def plan_semaine(payload: ProfilePayload) -> dict[str, Any]:
        return build_weekly_plan(_model_to_dict(payload), persist=True)


    @app.post("/profiles/save")
    def save_profile(payload: ProfilePayload) -> dict[str, Any]:
        profile = _model_to_dict(payload)
        profile["user_id"] = _ensure_user_id(profile)
        analyse = analyser_profil(profile)
        summary = build_profile_summary(analyse)
        return save_profile_snapshot(profile["user_id"], analyse["profil"], analyse=analyse, summary=summary)


    @app.get("/profiles/{user_id}")
    def profile_latest(user_id: str) -> dict[str, Any]:
        profile = get_latest_profile(user_id)
        if not profile:
            raise HTTPException(status_code=404, detail="Profil introuvable")
        return profile


    @app.post("/login")
    def login_by_email(email: str) -> dict[str, Any]:
        """Find user by email and return their latest profile and plan"""
        user = find_user_by_email(email)
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        user_id = user["user_id"]
        profile = get_latest_profile(user_id)
        plan = get_latest_plan(user_id)
        return {
            "user_id": user_id,
            "profile": profile,
            "plan": plan
        }


    @app.post("/progression/entry")
    def add_progress(payload: ProgressPayload) -> dict[str, Any]:
        return save_progress(_model_to_dict(payload))


    @app.get("/progression/{user_id}")
    def get_progress(user_id: str) -> dict[str, Any]:
        return get_progress_summary(user_id)


    @app.get("/plans/{user_id}/latest")
    def latest_plan(user_id: str) -> dict[str, Any]:
        plan = get_latest_plan(user_id)
        if not plan:
            raise HTTPException(status_code=404, detail="Aucun plan trouvé")
        return plan


    @app.get("/plans/{user_id}/history")
    def plans_history(user_id: str, limit: int = 12) -> dict[str, Any]:
        return {"user_id": user_id, "items": get_plan_history(user_id, limit=min(max(limit, 1), 52))}


    @app.get("/dashboard/{user_id}")
    def mobile_dashboard(user_id: str) -> dict[str, Any]:
        data = get_dashboard_payload(user_id)
        latest_plan = data.get("latest_plan")
        if latest_plan and latest_plan.get("mobile"):
            return {
                "user_id": user_id,
                "mobile": latest_plan["mobile"],
                "profile": data.get("profile"),
                "progress": data.get("progress"),
            }
        raise HTTPException(status_code=404, detail="Dashboard mobile indisponible")


    @app.post("/feedback")
    def add_feedback(payload: FeedbackPayload) -> dict[str, Any]:
        return save_feedback(**_model_to_dict(payload))


    @app.get("/preferences/{user_id}")
    def user_preferences(user_id: str) -> dict[str, Any]:
        preferences = _preferences(user_id) or compute_preferences([], [])
        return {"user_id": user_id, **{k: v for k, v in preferences.items() if k != "scores"}}


    @app.get("/energie/{user_id}")
    def user_energy(user_id: str) -> dict[str, Any]:
        profile = get_latest_profile(user_id)
        if not profile:
            raise HTTPException(status_code=404, detail="Profil introuvable")
        analyse = analyser_profil(profile.get("profile") or profile)
        estimate = _energy_estimate(user_id, analyse) or estimer_depense_energetique(
            [], [], float(analyse["energie"]["depense_formule_kcal"])
        )
        return {"user_id": user_id, **estimate}


    @app.post("/plans/{user_id}/swap")
    def swap_plan_meal(user_id: str, payload: SwapPayload) -> dict[str, Any]:
        try:
            return swap_meal(user_id, payload.jour, payload.repas, payload.aliments_a_exclure, payload.tags_requis)
        except PlanError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)


    @app.get("/plans/{user_id}/explain")
    def explain_plan(user_id: str) -> dict[str, Any]:
        latest = get_latest_plan(user_id)
        if not latest:
            raise HTTPException(status_code=404, detail="Aucun plan trouvé")
        return {"user_id": user_id, **expliquer_plan(latest["analyse"], latest["programme"])}


    @app.post("/assistant/{user_id}/message")
    def assistant_message(user_id: str, payload: AssistantMessagePayload) -> dict[str, Any]:
        jour_courant = payload.jour_courant
        if jour_courant is None:
            jour_courant = datetime.now().weekday()
        demande, source = interpreter_demande(payload.message, jour_courant)
        response: dict[str, Any] = {"user_id": user_id, "demande": demande.model_dump(), "source_interpretation": source}

        if demande.action == "remplacer_repas":
            latest = get_latest_plan(user_id)
            if not latest:
                raise HTTPException(status_code=404, detail="Aucun plan trouvé")
            jour = demande.jour if demande.jour is not None else jour_courant
            meals = list(latest["programme"]["plan_semaine"][jour]["repas"])
            repas = demande.repas if demande.repas in meals else ("diner" if "diner" in meals else meals[-1])
            try:
                swap = swap_meal(user_id, jour, repas, demande.aliments_a_exclure, demande.tags_requis)
            except PlanError as exc:
                response.update(statut="impossible", message=exc.detail)
                return response
            response.update(
                statut="modifie",
                message=demande.reponse_courte or f"{DAYS[jour]}, {repas.replace('_', ' ')} : {', '.join(swap['apres'])}.",
                modification={k: swap[k] for k in ("jour", "repas", "avant", "apres")},
                mobile=swap["mobile"],
                meta=swap["meta"],
            )
        elif demande.action == "expliquer_plan":
            latest = get_latest_plan(user_id)
            if not latest:
                raise HTTPException(status_code=404, detail="Aucun plan trouvé")
            explication = expliquer_plan(latest["analyse"], latest["programme"])
            response.update(statut="explique", message=explication["texte"], explication=explication)
        else:
            response.update(
                statut="non_compris",
                message="Je peux remplacer un repas (ex. « pas de poulet ce soir ») ou expliquer votre plan.",
            )
        return response


    @app.post("/assistant/parse-health")
    def parse_health_text(payload: HealthTextPayload) -> dict[str, Any]:
        profil, source = analyser_texte_sante(payload.texte)
        return {"profil_sante": profil.model_dump(), "source": source}


if __name__ == "__main__":
    demo_profile = {
        "nom": "Karim",
        "ville": "Alger",
        "age": 42,
        "poids": 72,
        "taille": 162,
        "sexe": "homme",
        "activite": "leger",
        "travail": "bureau",
        "maladies": ["pré-diabète", "hypertension"],
        "antecedents": ["cardiovasculaire"],
        "budget_mensuel": 8000,
        "preferences": ["lentilles", "courgettes", "merlan"],
        "aliments_refuses": ["thon"],
        "temps_cuisine_minutes": 25,
        "repas_par_jour": 4,
    }
    result = build_weekly_plan(demo_profile)
    print(result["analyse"]["insights"]["resume"])
    print(result["programme"]["resume"])
    print(result["programme"]["liste_courses_texte"])
