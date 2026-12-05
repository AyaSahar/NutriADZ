"""
adaptive.py
-----------
Learns a user's real maintenance energy expenditure (TDEE) from the weights
they log, instead of trusting the population formula (Mifflin-St Jeor, whose
individual error is commonly ±10-15 %).

Model: a 2-state linear Kalman filter over x = [body weight W (kg), TDEE T (kcal/day)].

    prediction over dt days with planned intake I (kcal/day):
        W' = W + dt * (I - T) / rho          rho = 7700 kcal per kg of body mass
        T' = T                               (slow drift allowed by process noise)
    measurement:
        z  = W + v,   v ~ N(0, R)            daily scale fluctuation (water, gut content)

Intake is not observed directly: it is taken from the calorie target of the
plan the user was following, and its uncertainty grows when the logged
adherence score is low. The prior on T is the formula value with a 300 kcal
standard deviation, so with little data the estimate stays at the formula and
moves away only as evidence accumulates.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

RHO_KCAL_PER_KG = 7700.0
PRIOR_SD_TDEE = 300.0          # kcal/day, prior uncertainty of the formula
PRIOR_SD_WEIGHT = 0.7          # kg
MEASUREMENT_SD = 0.7           # kg, day-to-day scale noise
DRIFT_SD_TDEE = 10.0           # kcal/day per sqrt(day): metabolic adaptation
DRIFT_SD_WEIGHT = 0.02         # kg per sqrt(day): unmodelled composition change
DEFAULT_ADHERENCE = 75.0

MIN_MEASUREMENTS = 3
MIN_SPAN_DAYS = 14
MAX_POSTERIOR_SD = 200.0
MAX_RELATIVE_SHIFT = 0.25      # never move further than ±25 % from the formula


def _parse_date(value: str) -> datetime:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)  # naive dates are taken as UTC


def _intake_at(when: datetime, plans: list[dict[str, Any]], fallback: float) -> float:
    """Calorie target of the latest plan created before `when`."""
    active = None
    for plan in plans:
        if _parse_date(plan["created_at"]) <= when:
            active = plan
    return float(active["calories"]) if active else fallback


def estimer_depense_energetique(
    pesees: list[dict[str, Any]],
    plans: list[dict[str, Any]],
    depense_formule: float,
    apport_par_defaut: float | None = None,
) -> dict[str, Any]:
    """
    pesees: [{"recorded_at": iso, "weight_kg": float, "adherence_score": 0-100 | None}, ...]
    plans:  [{"created_at": iso, "calories": float}, ...] calorie targets that were followed
    """
    points = sorted(
        ({"date": _parse_date(p["recorded_at"]), "poids": float(p["weight_kg"]), "adherence": p.get("adherence_score")}
         for p in pesees if p.get("weight_kg") is not None),
        key=lambda p: p["date"],
    )
    plans = sorted(plans, key=lambda p: _parse_date(p["created_at"]))
    fallback_intake = float(apport_par_defaut or depense_formule)
    result: dict[str, Any] = {
        "methode": "filtre de Kalman (poids, dépense énergétique)",
        "depense_formule_kcal": round(depense_formule, 1),
        "n_mesures": len(points),
        "utilisable": False,
    }
    if len(points) < 2:
        result.update(raison="au moins 2 pesées nécessaires", depense_estimee_kcal=round(depense_formule, 1),
                      incertitude_kcal=PRIOR_SD_TDEE, trajectoire=[])
        return result

    w, t = points[0]["poids"], float(depense_formule)
    p11, p12, p22 = PRIOR_SD_WEIGHT ** 2, 0.0, PRIOR_SD_TDEE ** 2
    trajectory = [{"date": points[0]["date"].isoformat(), "poids_mesure": w, "poids_filtre": round(w, 2),
                   "depense_estimee_kcal": round(t, 1), "incertitude_kcal": round(p22 ** 0.5, 1)}]

    for previous, current in zip(points, points[1:]):
        dt = max((current["date"] - previous["date"]).total_seconds() / 86400.0, 0.25)
        intake = _intake_at(previous["date"], plans, fallback_intake)
        adherence = current["adherence"] if current["adherence"] is not None else (previous["adherence"] if previous["adherence"] is not None else DEFAULT_ADHERENCE)
        intake_sd = intake * (0.10 + 0.25 * (1 - float(adherence) / 100.0))

        # predict:  x' = F x + B u,  F = [[1, -dt/rho], [0, 1]]
        a = -dt / RHO_KCAL_PER_KG
        w = w + dt * (intake - t) / RHO_KCAL_PER_KG
        q11 = (dt * intake_sd / RHO_KCAL_PER_KG) ** 2 + DRIFT_SD_WEIGHT ** 2 * dt
        q22 = DRIFT_SD_TDEE ** 2 * dt
        n11 = p11 + 2 * a * p12 + a * a * p22 + q11
        n12 = p12 + a * p22
        n22 = p22 + q22
        p11, p12, p22 = n11, n12, n22

        # update with the measured weight:  H = [1, 0]
        s = p11 + MEASUREMENT_SD ** 2
        k1, k2 = p11 / s, p12 / s
        innovation = current["poids"] - w
        w, t = w + k1 * innovation, t + k2 * innovation
        p11, p12, p22 = (1 - k1) * p11, (1 - k1) * p12, p22 - k2 * p12

        trajectory.append({"date": current["date"].isoformat(), "poids_mesure": current["poids"], "poids_filtre": round(w, 2),
                           "depense_estimee_kcal": round(t, 1), "incertitude_kcal": round(max(p22, 0) ** 0.5, 1)})

    span = (points[-1]["date"] - points[0]["date"]).days
    sd = max(p22, 0) ** 0.5
    low, high = depense_formule * (1 - MAX_RELATIVE_SHIFT), depense_formule * (1 + MAX_RELATIVE_SHIFT)
    clamped = min(max(t, low), high)
    reasons = []
    if len(points) < MIN_MEASUREMENTS:
        reasons.append(f"au moins {MIN_MEASUREMENTS} pesées nécessaires")
    if span < MIN_SPAN_DAYS:
        reasons.append(f"au moins {MIN_SPAN_DAYS} jours d'historique nécessaires")
    if sd > MAX_POSTERIOR_SD:
        reasons.append("estimation encore trop incertaine")
    result.update(
        utilisable=not reasons,
        raison="; ".join(reasons) if reasons else "estimation personnelle retenue",
        depense_estimee_kcal=round(clamped, 1),
        depense_brute_kcal=round(t, 1),
        borne_appliquee=clamped != t,
        incertitude_kcal=round(sd, 1),
        ecart_formule_kcal=round(clamped - depense_formule, 1),
        periode_jours=span,
        poids_tendance_kg=round(w, 2),
        trajectoire=trajectory,
    )
    return result
