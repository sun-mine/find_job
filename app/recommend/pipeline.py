"""Shared search and recommendation funnel. Scores stay separate from resume coverage."""

from collections import Counter
import math
from time import perf_counter
import logging
from ..catalog import ACTIVE, FIELDS, norm, concepts
from ..matching.scoring import ranked
from ..discovery import parse, rerank
from ..matching.rules import has_match_sections
from ..core.features import query, jobs_by_keys
from .models import current_model, tree_score
from .recall import CHANNELS, portrait, recall


def fuse(channels, search):
    weights = (1.4, 1, 0.3, 0.45, 0.15) if search else (0.65, 0.9, 1, 1, 0.45)
    scores = Counter()
    positions = {}
    for name, weight in zip(CHANNELS, weights):
        positions[name] = {
            i: 61 / (60 + rank) for rank, i in enumerate(channels[name], 1)
        }
        for i, value in positions[name].items():
            scores[i] += weight * value
    return scores, positions


def rule_score(x):
    lex, sem, cf, tower, hot, rrf, title, resume, long, short, fresh, search = x
    return (
        0.44 * rrf
        + 0.26 * title
        + 0.14 * lex
        + 0.08 * sem
        + 0.05 * resume
        + 0.03 * fresh
        if search
        else 0.34 * rrf
        + 0.16 * resume
        + 0.09 * long
        + 0.13 * short
        + 0.09 * title
        + 0.08 * cf
        + 0.06 * tower
        + 0.05 * fresh
    )


def features(doc, profile, words, positions, rrf, search):
    tags = set(doc["tags"])

    def overlap(values):
        return sum(values.get(w, 0) for w in tags) / max(1, len(tags))

    return [p.get(doc["id"], 0) for p in positions.values()] + [
        rrf,
        sum(norm(w) in norm(doc["title"]) for w in words) / max(1, len(words)),
        len(tags & profile["resume"]) / max(1, len(tags)),
        overlap(profile["long"]),
        overlap(profile["short"]),
        2 ** (-max(0, doc["age"] or 0) / 14),
        int(search),
    ]


def candidates(channels, profile, opts, search):
    scores, positions = fuse(channels, search)
    if not scores:
        return []
    docs = query(
        f"""SELECT {FIELDS},DATEDIFF(CURRENT_DATE,COALESCE(d.published_at,
        DATE(d.first_seen_at))) AS age FROM recruitment_jobs d
        WHERE {ACTIVE} AND search_id IN %s""",
        (tuple(scores),),
    )
    by_id = {d["id"]: d for d in docs}
    selected = {}
    best = max(scores.values())
    for i in sorted(scores, key=lambda i: (-scores[i], i)):
        doc = by_id.get(i)
        if not doc or doc["cluster"] in selected:
            continue
        doc["tags"] = sorted(filter(None, doc["tags"].split(","))) or sorted(
            concepts(doc["title"] + " " + doc["body"][:4000])
        )
        doc["features"] = features(
            doc, profile, opts["keywords"], positions, scores[i] / best, search
        )
        selected[doc["cluster"]] = doc
        if len(selected) >= 200:
            break
    return list(selected.values())


def similarity(a, b):
    x, y = set(a["tags"]), set(b["tags"])
    return (
        0.6 * len(x & y) / max(1, len(x | y))
        + 0.25 * (a["company"] == b["company"])
        + 0.15 * (norm(a["title"]) == norm(b["title"]))
    )


def mmr(rows, limit, weight=0.8):
    pool = list(rows)
    selected = []
    while pool and len(selected) < limit:

        def utility(r):
            penalty = max((similarity(r, other) for other in selected), default=0.0)
            return weight * r["utility"] - (1 - weight) * penalty

        winner = max(pool, key=utility)
        selected.append(winner)
        pool.remove(winner)
    return selected


def attach_jobs(rows, profile, threshold):
    keys = [(d["source"], d["job"]) for d in rows]
    jobs = ranked(jobs_by_keys(keys), profile)["jobs"]
    by_key = {(j["source"], j["source_job_id"]): j for j in jobs}
    result = []
    for doc, key in zip(rows, keys):
        job = by_key.get(key)
        if not job or (job["score"] or 0) < threshold:
            continue
        doc["detail"] = job
        result.append(doc)
    return result


def rank(rows, profile, opts, context, model, search):
    trees = model["trees"]
    for d in rows:
        x = d["features"]
        d["raw"] = tree_score(trees, x) if trees else rule_score(x)
    rows.sort(key=lambda d: -d["raw"])
    threshold = opts.get("threshold", 0)
    if threshold:
        accepted = []
        for start in range(0, len(rows), 30):
            accepted.extend(attach_jobs(rows[start:start + 30], profile, threshold))
            if len(accepted) >= 30:
                break
        rows = accepted[:30]
    else:
        rows = attach_jobs(rows[:30], profile, 0)
    # Send only explicit search terms or public skill names, never raw resumes.
    words = (opts["keywords"] if search else []) or context["context"]
    ce = rerank(words, rows)
    for d in rows:
        base = 1 / (1 + math.exp(-max(-30, min(30, d["raw"])))) if trees else d["raw"]
        if ce:
            cross = 1 / (1 + math.exp(-max(-30, min(30, ce[d["id"]]))))
            base = 0.4 * base + 0.6 * cross
        d["preference"] = max(0, min(1, base))
    rows.sort(key=lambda d: -d["preference"])
    top = rows[:15]
    for d in top:
        j = d["detail"]
        p = d["preference"]
        coverage = j["score"]
        fit = (
            (coverage / 100) * (0.85 if j["gates"] else 1)
            if coverage is not None
            else p
        )
        joint = 2 * p * fit / max(1e-9, p + fit)
        d["utility"] = 0.7 * p + 0.3 * joint if search else 0.45 * p + 0.55 * joint
    return mmr(top, opts["limit"]), len(rows), len(top), bool(ce)


def compute(user, profile, opts, scene):
    """Compute only. No receipts, including for background and cache fills."""
    search = scene == "search"
    start = perf_counter()
    version, model = current_model()
    context = portrait(user, profile, opts["keywords"])
    profiled = perf_counter()
    channels = recall(user, opts, context, model["towers"], search)
    rows = candidates(channels, context, opts, search)
    recalled = perf_counter()
    final, coarse, fine, rr = rank(rows, profile, opts, context, model, search)
    logging.getLogger(__name__).info("scene=%s profile_ms=%.1f recall_ms=%.1f rank_ms=%.1f",
        scene, (profiled-start)*1000, (recalled-profiled)*1000, (perf_counter()-recalled)*1000)
    alternatives = {}
    if final and search:
        for r in query(
            f"""SELECT source,source_job_id,title,search_id,search_cluster
            FROM recruitment_jobs d WHERE {ACTIVE} AND search_cluster IN %s""",
            (tuple(d["cluster"] for d in final),),
        ):
            alternatives.setdefault(r.pop("search_cluster"), {})[r.pop("search_id")] = r
    for d in final:
        j = d["detail"]
        j["weight"] = d["utility"]
        j["why"] = sorted(
            set(d["tags"]) & set(context["intent"] if search else context["context"])
        )[:8]
        j["deadline"] = d["deadline"]
        j["alternatives"] = [
            r for i, r in alternatives.get(d["cluster"], {}).items() if i != d["id"]
        ]
    return dict(
        rows=[{k: d[k] for k in ("detail", "features", "tags")} for d in final],
        context=context["context"],
        has_resume=has_match_sections(profile),
        rerank=rr,
        pipeline=dict(
            channels={k: len(v) for k, v in channels.items()},
            fused=len(rows),
            coarse=coarse,
            fine=fine,
            final=len(final),
            model_id=version,
            ranker="lambdarank" if model["trees"] else "rules",
            cross_encoder=rr,
        ),
    )


def deliver(user, scene, batch):
    rows = batch["rows"]
    if user:
        from .feedback import issue
        issue(user, scene, batch["pipeline"]["model_id"], rows, batch["context"])
    return dict(jobs=[d["detail"] for d in rows], **{
        k: batch[k] for k in ("has_resume", "rerank", "pipeline")
    })


def run_pipeline(user, profile, opts, scene):
    return deliver(user, scene, compute(user, profile, opts, scene))


def recommendation_options(profile, settings):
    opts = parse("", [])
    opts.update(
        {k: settings.get(k, []) for k in ("cities", "companies", "types", "skills")}
    )
    opts.update(
        preferences=True,
        threshold=settings.get("threshold", 0),
        titles=settings.get("keywords", []),
    )
    target = profile.get("personal", {}).get("target_role", "")
    opts["keywords"] = opts["titles"] or ([target] if target else [])
    return opts


def recommend_for(user, profile, settings):
    return run_pipeline(user, profile, recommendation_options(profile, settings), "recommend")
