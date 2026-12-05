"""
preferences.py
--------------
Learns what each user likes from in-app feedback and turns it into a reward
the MILP objective maximises (milp_planner.WEIGHTS["preference"]).

Signals: like (+1), eaten (+, weaker), dislike (-), swapped_out (-, weaker).

Model, per user (small data, so a simple, explainable model):
    score(o) = tanh( w_user · phi(o) + 0.5 * logit(p_population(o)) )
  * phi(o): content features of option o: its main ingredients (>= 15 % of
    the dish weight), its tags (fish, legumes, soup, traditional...), group and
    type. Disliking "adess" therefore also lowers other lentil dishes.
  * w_user: L2-regularised logistic regression fitted on that user's
    feedback (batch gradient descent, no bias term so unseen features stay 0).
  * p_population(o): like-rate of the option across all users, shrunk with a
    Beta(2, 2) prior, so popular dishes get a small boost for new users
    (cold start) and the effect fades as a user gives their own feedback.
Options a user disliked at least twice and never liked are excluded outright.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from typing import Any

try:
    from .catalog import option_specs
except ImportError:
    from catalog import option_specs

SIGNALS = {
    "like": (1.0, 1.0),
    "eaten": (1.0, 0.5),
    "dislike": (0.0, 1.0),
    "swapped_out": (0.0, 0.7),
}
L2 = 0.5
ITERATIONS = 300
LEARNING_RATE = 0.5
POPULATION_WEIGHT = 0.5
MAIN_INGREDIENT_SHARE = 0.15


def option_features(spec: dict[str, Any]) -> list[str]:
    total = sum(g for _, g in spec["ingredients"]) or 1.0
    features = [f"type:{spec['type']}", f"groupe:{spec['groupe']}"]
    features += [f"tag:{tag}" for tag in spec["tags"]]
    features += [f"ing:{fid}" for fid, g in spec["ingredients"] if g / total >= MAIN_INGREDIENT_SHARE]
    return features


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(min(x, 30.0), -30.0)))


def fit_user_weights(events: list[tuple[list[str], float, float]]) -> dict[str, float]:
    """events: (features, label in {0,1}, sample weight)."""
    weights: dict[str, float] = defaultdict(float)
    if not events:
        return {}
    total_weight = sum(w for _, _, w in events)
    for _ in range(ITERATIONS):
        grad: dict[str, float] = defaultdict(float)
        for features, label, sample_weight in events:
            error = _sigmoid(sum(weights[f] for f in features)) - label
            for f in features:
                grad[f] += sample_weight * error
        for f in set(grad) | set(weights):
            weights[f] -= LEARNING_RATE * (grad[f] / total_weight + L2 * weights[f] / total_weight)
    return {f: round(w, 4) for f, w in weights.items() if abs(w) > 1e-4}


def population_logits(all_feedback: list[dict[str, Any]]) -> dict[str, float]:
    likes: Counter = Counter()
    seen: Counter = Counter()
    for row in all_feedback:
        label, weight = SIGNALS.get(row["signal"], (None, 0.0))
        if label is None:
            continue
        seen[row["option_id"]] += weight
        likes[row["option_id"]] += weight * label
    return {
        oid: math.log((likes[oid] + 2.0) / (seen[oid] - likes[oid] + 2.0))
        for oid in seen
    }


def compute_preferences(user_feedback: list[dict[str, Any]], all_feedback: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    specs = {spec["id"]: spec for spec in option_specs()}
    features = {oid: option_features(spec) for oid, spec in specs.items()}

    events = []
    likes: Counter = Counter()
    dislikes: Counter = Counter()
    for row in user_feedback:
        if row["option_id"] not in features or row["signal"] not in SIGNALS:
            continue
        label, weight = SIGNALS[row["signal"]]
        events.append((features[row["option_id"]], label, weight))
        if row["signal"] == "like":
            likes[row["option_id"]] += 1
        elif row["signal"] == "dislike":
            dislikes[row["option_id"]] += 1

    weights = fit_user_weights(events)
    population = population_logits(all_feedback or [])
    scores = {}
    for oid, feats in features.items():
        raw = sum(weights.get(f, 0.0) for f in feats) + POPULATION_WEIGHT * population.get(oid, 0.0)
        if abs(raw) > 1e-3:
            scores[oid] = round(math.tanh(raw), 4)

    banned = sorted(oid for oid, n in dislikes.items() if n >= 2 and likes[oid] == 0)
    ranked = sorted(weights.items(), key=lambda kv: kv[1])
    return {
        "scores": scores,
        "exclus": banned,
        "n_retours": len(events),
        "facteurs_negatifs": [{"caracteristique": f, "poids": w} for f, w in ranked[:5] if w < 0],
        "facteurs_positifs": [{"caracteristique": f, "poids": w} for f, w in reversed(ranked[-5:]) if w > 0],
        "plats_preferes": [specs[oid]["nom"] for oid, _ in sorted(scores.items(), key=lambda kv: -kv[1])[:5] if scores[oid] > 0.2],
        "plats_evites": [specs[oid]["nom"] for oid, _ in sorted(scores.items(), key=lambda kv: kv[1])[:5] if scores[oid] < -0.2],
    }
