"""Portable inference for numeric LambdaRank trees and pooled two-tower embeddings."""

import json
import logging
import math
from functools import lru_cache
from ..portal.repository import query
from flask import current_app

FEATURES = [
    "bm25",
    "bge_m3",
    "itemcf",
    "two_tower",
    "popular",
    "rrf",
    "title",
    "resume",
    "long",
    "short",
    "fresh",
    "search",
]


def tree_score(trees, features):
    score = 0.0
    for node in trees:
        while isinstance(node, list):
            i, threshold, left, right = node
            node = left if features[i] <= threshold else right
        score += node
    return score


def tower_weights(towers, context):
    if not towers:
        return {}
    vectors = [towers["user"][w] for w in context if w in towers["user"]]
    if not vectors:
        return {}
    user = [sum(axis) / math.sqrt(len(vectors)) for axis in zip(*vectors)]
    return {w: sum(a * b for a, b in zip(user, v)) for w, v in towers["item"].items()}


def validate(model):
    if model["features"] != FEATURES or not model["trees"]:
        raise ValueError("incompatible ranker")

    def visit(node):
        if isinstance(node, list):
            i, t, a, b = node
            if type(i) != int or not 0 <= i < len(FEATURES) or not math.isfinite(t):
                raise ValueError("invalid split")
            visit(a)
            visit(b)
        elif not math.isfinite(node):
            raise ValueError("invalid leaf")

    for tree in model["trees"]:
        visit(tree)
    if model["towers"]:
        for side in ("user", "item"):
            vectors = model["towers"][side]
            if not vectors or any(
                len(v) != 16 or not all(map(math.isfinite, v)) for v in vectors.values()
            ):
                raise ValueError("invalid tower")
    return model


@lru_cache(maxsize=2)
def load_model(database, version):
    rows = query("SELECT artifact FROM rec_models WHERE id=%s", (version,))
    return validate(json.loads(rows[0]["artifact"]))


def current_model():
    active = query("SELECT id FROM rec_models WHERE active=1")
    if active:
        try:
            version = active[0]["id"]
            database = tuple(
                current_app.config[k]
                for k in ("MYSQL_HOST", "MYSQL_PORT", "MYSQL_DATABASE")
            )
            return version, load_model(database, version)
        except (IndexError, KeyError, TypeError, ValueError, OverflowError):
            logging.warning("Invalid recommendation model. Falling back to rules.")
    return None, dict(trees=[], towers=None)
