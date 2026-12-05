"""
assistant.py
------------
Natural-language layer on top of the planner, powered by Claude.

Design rule: the LLM never produces numbers or meals. It only
  1. interprets a free-text request ("pas de poulet mardi soir") into a
     structured, validated change request that the MILP then solves, and
  2. writes a plain-French explanation from facts computed by the optimizer
     and evaluation.py (it is told to use only those figures), and
  3. maps free-text health notes to the canonical conditions the medical
     engine understands.
Every LLM output is validated against the real vocabulary (food ids, tags,
conditions); anything unknown is dropped. Without credentials, or if a call
fails or is refused, a deterministic rule-based fallback answers instead, so
the app works without an API key.

Credentials: `ant auth login` (or set ANTHROPIC_API_KEY). Set
NUTRI_LLM_ENABLED=0 to force the fallback, =1 to use a login profile.
"""

from __future__ import annotations

import json
import logging
import os
import re
import unicodedata
from typing import Any, Literal

from pydantic import BaseModel, Field

try:
    from .catalog import option_specs
    from .medical import ALIASES_ANTECEDENTS, ALIASES_MALADIES, ALIMENTS
    from .milp_planner import DAYS
except ImportError:
    from catalog import option_specs
    from medical import ALIASES_ANTECEDENTS, ALIASES_MALADIES, ALIMENTS
    from milp_planner import DAYS

logger = logging.getLogger(__name__)

MODEL = os.environ.get("NUTRI_LLM_MODEL", "claude-opus-5-5")
MEALS = ["petit_dejeuner", "collation_matin", "dejeuner", "collation_apres_midi", "diner", "collation_soir"]
TAGS = sorted({tag for spec in option_specs() for tag in spec["tags"]})
FOOD_IDS = sorted(food["food_id"] for food in ALIMENTS)
FOOD_NAMES = {food["food_id"]: food["nom"] for food in ALIMENTS}


# ----------------------------------------------------------------- client
def _client():
    flag = os.environ.get("NUTRI_LLM_ENABLED")
    if flag == "0":
        return None
    has_env_credentials = any(os.environ.get(k) for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"))
    if not has_env_credentials and flag != "1":
        return None
    try:
        import anthropic

        return anthropic.Anthropic(timeout=60.0)
    except Exception:  # SDK missing or credentials unusable
        logger.warning("Anthropic client unavailable, using rule-based assistant")
        return None


def llm_disponible() -> bool:
    return _client() is not None


def _strip(text: str) -> str:
    return unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode("ascii").lower()


# ----------------------------------------------------------------- 1. change requests
class DemandeModification(BaseModel):
    action: Literal["remplacer_repas", "expliquer_plan", "autre"]
    jour: int | None = Field(None, description="0 = lundi ... 6 = dimanche; null si non précisé")
    repas: Literal["petit_dejeuner", "collation_matin", "dejeuner", "collation_apres_midi", "diner", "collation_soir"] | None = None
    aliments_a_exclure: list[str] = Field(default_factory=list, description="food_id de la liste fournie")
    tags_requis: list[str] = Field(default_factory=list, description="tags de la liste fournie")
    reponse_courte: str = Field("", description="une phrase en français qui confirme ce qui va être fait")


INTENT_SYSTEM = f"""Tu es l'assistant d'une application algérienne de planification de repas.
Transforme la demande de l'utilisateur en une demande structurée. Tu ne choisis jamais les plats toi-même :
un optimiseur s'en charge à partir de ta demande.

- action "remplacer_repas" quand l'utilisateur veut changer un repas ; "expliquer_plan" quand il demande pourquoi
  le plan est ainsi ; "autre" sinon.
- jour : 0=lundi, 1=mardi, 2=mercredi, 3=jeudi, 4=vendredi, 5=samedi, 6=dimanche. "ce soir"/"aujourd'hui" : utilise
  le jour courant donné dans le message.
- repas parmi : {", ".join(MEALS)}. "soir" = diner, "midi" = dejeuner, "goûter" = collation_apres_midi.
- aliments_a_exclure : uniquement des identifiants de cette liste (choisis tous ceux qui correspondent, par ex.
  "poulet" -> poulet_blanc et poulet_cuisse) : {", ".join(FOOD_IDS)}
- tags_requis : uniquement parmi : {", ".join(TAGS)} (ex. "du poisson" -> poisson, "sans viande" -> vegetarien,
  "quelque chose de rapide" -> rapide).
- reponse_courte : une phrase en français, sans chiffres inventés."""


def _rule_based_intent(message: str, jour_courant: int | None) -> DemandeModification:
    text = _strip(message)
    jour = next((i for i, name in enumerate(DAYS) if _strip(name) in text), None)
    if jour is None and jour_courant is not None and any(w in text for w in ("aujourd", "ce soir", "ce midi", "ce matin")):
        jour = jour_courant
    repas = None
    if re.search(r"petit[ -]?d[eé]j|petit dej|matin", text):
        repas = "petit_dejeuner"
    elif "gouter" in text or "collation" in text:
        repas = "collation_apres_midi"
    elif re.search(r"\bdiner\b|\bsoir\b", text):
        repas = "diner"
    elif re.search(r"\bdejeuner\b|\bmidi\b", text):
        repas = "dejeuner"

    excluded: set[str] = set()
    for match in re.finditer(r"(?:sans|pas de|pas d'|plus de|pas du|pas des)\s+([a-z' -]+)", text):
        words = [w for w in re.split(r"[ ',-]+", match.group(1)) if len(w) > 2][:3]
        for word in words:
            root = word.rstrip("s")
            excluded.update(fid for fid in FOOD_IDS if root and (root in fid or root in _strip(FOOD_NAMES[fid])))
    tags = []
    if "poisson" in text and not re.search(r"(sans|pas de|pas d')\s+poisson", text):
        tags.append("poisson")
    if "vegetarien" in text or "sans viande" in text:
        tags.append("vegetarien")
    if "rapide" in text or "vite" in text:
        tags.append("rapide")
    if "soupe" in text or "chorba" in text:
        tags.append("soupe")

    wants_change = bool(repas or excluded or tags) or any(w in text for w in ("change", "remplace", "autre chose", "n'aime pas", "aime pas"))
    action = "remplacer_repas" if wants_change else ("expliquer_plan" if any(w in text for w in ("pourquoi", "explique")) else "autre")
    return DemandeModification(action=action, jour=jour, repas=repas, aliments_a_exclure=sorted(excluded),
                               tags_requis=tags, reponse_courte="")


def _validate_intent(demande: DemandeModification) -> DemandeModification:
    demande.aliments_a_exclure = [f for f in demande.aliments_a_exclure if f in FOOD_NAMES]
    demande.tags_requis = [t for t in demande.tags_requis if t in TAGS]
    if demande.jour is not None and not 0 <= demande.jour <= 6:
        demande.jour = None
    return demande


def interpreter_demande(message: str, jour_courant: int | None = None) -> tuple[DemandeModification, str]:
    """Returns (validated request, source) where source is 'claude' or 'regles'."""
    client = _client()
    if client is not None:
        try:
            context = f"Jour courant : {DAYS[jour_courant] if jour_courant is not None else 'inconnu'}.\nDemande : {message}"
            response = client.messages.parse(
                model=MODEL,
                max_tokens=2000,
                output_config={"effort": "low"},
                system=INTENT_SYSTEM,
                messages=[{"role": "user", "content": context}],
                output_format=DemandeModification,
            )
            if response.stop_reason != "refusal" and response.parsed_output is not None:
                return _validate_intent(response.parsed_output), "claude"
        except Exception:
            logger.exception("Claude intent parsing failed, using rules")
    return _validate_intent(_rule_based_intent(message, jour_courant)), "regles"


# ----------------------------------------------------------------- 2. explanations
def _plan_facts(analyse: dict[str, Any], programme: dict[str, Any]) -> dict[str, Any]:
    q = programme.get("qualite", {})
    return {
        "profil": {k: analyse["profil"].get(k) for k in ("age", "sexe", "objectif", "maladies", "antecedents", "repas_par_jour", "ville")},
        "cible_calories_jour": analyse["calories_journalieres"],
        "energie": {k: v for k, v in (analyse.get("energie") or {}).items() if k != "estimation"},
        "cibles_macros_g": {k: analyse["macros"][k] for k in ("proteines_g", "glucides_g", "lipides_g")},
        "limites_et_planchers": {k: v for k, v in analyse.get("cibles", {}).items() if v not in (None, False, [], 0.0)},
        "qualite_mesuree": {k: q.get(k) for k in ("calories_erreur_moyenne_pct", "macros_erreur_moyenne_pct", "limites_medicales",
                                                   "planchers_nutritionnels", "ratio_budget", "variete")},
        "budget": programme.get("budget"),
        "moteur": {k: v for k, v in (programme.get("moteur") or {}).items() if k != "details"},
        "plats_de_la_semaine": sorted({i["nom"] for d in programme.get("plan_semaine", []) for items in d["repas"].values() for i in items}),
    }


def _template_explanation(facts: dict[str, Any]) -> str:
    q = facts["qualite_mesuree"]
    lines = [
        f"Votre cible est de {round(facts['cible_calories_jour'])} kcal par jour "
        f"({'estimée à partir de vos pesées' if facts['energie'].get('methode') == 'adaptative' else 'calculée avec la formule de Mifflin-St Jeor'}).",
        f"Le plan s'en écarte en moyenne de {q['calories_erreur_moyenne_pct']} %.",
    ]
    limites = q.get("limites_medicales") or {}
    if limites:
        ok = [n for n, v in limites.items() if v["jours_depasses"] == 0]
        if ok:
            lines.append("Limites respectées tous les jours : " + ", ".join(ok) + ".")
        ko = [f"{n} ({v['jours_depasses']} jour(s))" for n, v in limites.items() if v["jours_depasses"]]
        if ko:
            lines.append("Limites dépassées certains jours : " + ", ".join(ko) + ".")
    if q.get("ratio_budget") is not None:
        lines.append(f"Le coût des ingrédients représente {round(q['ratio_budget'] * 100)} % de votre budget.")
    lines.append("Les repas sont choisis par un optimiseur mathématique qui équilibre énergie, macronutriments, "
                 "contraintes médicales, budget et variété.")
    return " ".join(lines)


EXPLAIN_SYSTEM = """Tu expliques à un utilisateur algérien, en français simple et chaleureux, pourquoi son plan de repas
hebdomadaire est construit ainsi. Utilise UNIQUEMENT les chiffres présents dans les faits JSON fournis ; n'invente
aucun chiffre, aucun plat et aucune recommandation médicale. Mentionne ce qui est bien respecté et, honnêtement,
ce qui ne l'est pas (budget serré, limites dépassées). 120 à 180 mots, sans titre ni liste à puces.
Termine par une phrase rappelant de consulter un professionnel de santé pour tout suivi médical."""


def expliquer_plan(analyse: dict[str, Any], programme: dict[str, Any]) -> dict[str, Any]:
    facts = _plan_facts(analyse, programme)
    client = _client()
    if client is not None:
        try:
            response = client.beta.messages.create(
                model=MODEL,
                max_tokens=4000,
                output_config={"effort": "low"},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                system=EXPLAIN_SYSTEM,
                messages=[{"role": "user", "content": json.dumps(facts, ensure_ascii=False, default=str)}],
            )
            text = "".join(b.text for b in response.content if b.type == "text").strip()
            if response.stop_reason != "refusal" and text:
                return {"texte": text, "source": "claude", "modele": response.model}
        except Exception:
            logger.exception("Claude explanation failed, using template")
    return {"texte": _template_explanation(facts), "source": "modele_de_texte"}


# ----------------------------------------------------------------- 3. health notes
class ProfilSante(BaseModel):
    maladies: list[str] = Field(default_factory=list)
    antecedents: list[str] = Field(default_factory=list)
    allergies: list[str] = Field(default_factory=list, description="food_id de la liste fournie")
    aliments_refuses: list[str] = Field(default_factory=list, description="food_id de la liste fournie")
    a_verifier_par_un_medecin: list[str] = Field(default_factory=list, description="éléments non reconnus, en clair")


HEALTH_SYSTEM = f"""Extrais d'une note de santé libre (français, darija ou anglais) les éléments suivants.
- maladies : uniquement parmi {", ".join(ALIASES_MALADIES)}
- antecedents (familiaux ou passés) : uniquement parmi {", ".join(ALIASES_ANTECEDENTS)}
- allergies et aliments_refuses : uniquement des identifiants de : {", ".join(FOOD_IDS)}
- a_verifier_par_un_medecin : tout autre élément médical mentionné, en clair (n'en déduis rien).
Ne pose aucun diagnostic : ne retiens que ce que la note affirme."""


FOOD_SYNONYMS = {"arachide": "cacahuetes", "cacahuete": "cacahuetes", "oeuf": "oeufs", "poisson": "sardines merlan thon maquereau anchois",
                 "lait": "lait", "gluten": "farine_ble pain_baguette pain_complet pates semoule", "fruits de mer": "anchois"}
CONDITION_STEMS = {"diabet": "diabete", "hypertens": "hypertension", "tension": "hypertension", "cholester": "cholesterol",
                   "anemi": "anemie", "renal": "insuffisance_renale", "rein": "insuffisance_renale", "obes": "obesite", "surpoids": "obesite"}


def _foods_in(fragment: str) -> set[str]:
    found: set[str] = set()
    for word in re.split(r"[^a-z_]+", fragment):
        root = word.rstrip("s")
        if len(root) < 3 or root in {"aux", "les", "des", "une", "pour", "avec"}:
            continue
        if root in FOOD_SYNONYMS:
            found.update(FOOD_SYNONYMS[root].split())
        found.update(fid for fid in FOOD_IDS if fid.startswith(root))
    return found


def _rule_based_health(texte: str) -> ProfilSante:
    text = _strip(texte)
    maladies: set[str] = set()
    antecedents: set[str] = set()
    family_map = {"diabete": "diabete_familial", "obesite": "obesite_familiale", "insuffisance_renale": "renal",
                  "hypertension": "cardiovasculaire", "cholesterol": "cardiovasculaire"}
    # Clause by clause, so "je suis diabetique, ma mere a de l'hypertension" keeps each condition with its owner.
    for clause in re.split(r"[.;!?,]|\bet\b|\bmais\b", text):
        is_family = bool(re.search(r"\b(pere|mere|famille|frere|soeur|parents?|antecedents?|oncle|tante|grand)", clause))
        for stem, condition in CONDITION_STEMS.items():
            if stem in clause:
                if is_family:
                    if condition in family_map:
                        antecedents.add(family_map[condition])
                else:
                    maladies.add(condition)
        if re.search(r"infarctus|avc|cardiaque|cardio|coeur", clause):
            antecedents.add("cardiovasculaire")
    allergies: set[str] = set()
    for match in re.finditer(r"allergi\w*\s+([^.;!?]+)", text):
        allergies |= _foods_in(match.group(1))
    refused: set[str] = set()
    for match in re.finditer(r"(?:n'aime pas|deteste|ne mange pas|pas de)\s+([^.;!?]+)", text):
        refused |= _foods_in(match.group(1))
    return ProfilSante(maladies=sorted(maladies), antecedents=sorted(antecedents), allergies=sorted(allergies),
                       aliments_refuses=sorted(refused - allergies))


def analyser_texte_sante(texte: str) -> tuple[ProfilSante, str]:
    client = _client()
    result, source = None, "regles"
    if client is not None:
        try:
            response = client.messages.parse(
                model=MODEL,
                max_tokens=2000,
                output_config={"effort": "low"},
                system=HEALTH_SYSTEM,
                messages=[{"role": "user", "content": texte}],
                output_format=ProfilSante,
            )
            if response.stop_reason != "refusal" and response.parsed_output is not None:
                result, source = response.parsed_output, "claude"
        except Exception:
            logger.exception("Claude health parsing failed, using rules")
    if result is None:
        result = _rule_based_health(texte)
    result.maladies = [m for m in result.maladies if m in ALIASES_MALADIES]
    result.antecedents = [a for a in result.antecedents if a in ALIASES_ANTECEDENTS]
    result.allergies = [f for f in result.allergies if f in FOOD_NAMES]
    result.aliments_refuses = [f for f in result.aliments_refuses if f in FOOD_NAMES]
    return result, source
