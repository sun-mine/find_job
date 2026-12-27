"""Candidate retrieval. Each channel observes the same eligibility predicates."""

import math
from collections import Counter
from ..catalog import concepts, term
from ..discovery import affinity, filters, text_channels
from ..matching.rules import resume_evidence
from ..portal.repository import query
from .models import tower_weights

CHANNELS = ("bm25", "bge_m3", "itemcf", "two_tower", "popular")


def bm25(ids, words):
    """Weighted BM25 within the filtered MySQL FULLTEXT candidate pool."""
    if not ids or not words:
        return ids
    vocab = {term(w) for w in words}
    rows = query(
        """SELECT search_id,ft_heading,ft_skills,ft_content
                   FROM recruitment_jobs WHERE search_id IN %s""",
        (tuple(ids),),
    )
    docs = []
    df = Counter()
    for r in rows:
        tf = Counter()
        length = 0
        for field, weight in (("ft_heading", 7), ("ft_skills", 3), ("ft_content", 1)):
            values = (r[field] or "").split()
            length += len(values)
            for w in values:
                if w in vocab:
                    tf[w] += weight
        df.update(tf.keys())
        docs.append((r["search_id"], tf, length))
    avg = max(1, sum(d[2] for d in docs) / max(1, len(docs)))
    scores = {}
    for i, tf, length in docs:
        k = 1.2 * (0.25 + 0.75 * length / avg)
        scores[i] = sum(
            math.log1p((len(docs) - df[w] + 0.5) / (df[w] + 0.5)) * v * 2.2 / (v + k)
            for w, v in tf.items()
        )
    return sorted(scores, key=lambda i: (-scores[i], i))[:200]


def portrait(user, profile, keywords):
    resume = concepts(" ".join(r[1] for r in resume_evidence(profile)))
    long, short = Counter(), Counter()
    if user:
        rows = query(
            """SELECT j.title,j.skill_tags,h.stage,
               GREATEST(0,TIMESTAMPDIFF(HOUR,h.ts,NOW()))/24 AS age
            FROM (
              (SELECT t.source,t.source_job_id,t.stage,
                       COALESCE((SELECT MAX(a.created_at) FROM rec_actions a
                       WHERE a.user_id=t.user_id AND a.source=t.source AND a.source_job_id=t.source_job_id
                       AND a.created_at>=t.created_at),t.updated_at) AS ts FROM job_tracks t
               WHERE t.user_id=%s ORDER BY ts DESC LIMIT 100)
              UNION ALL
              (SELECT source,source_job_id,'click',MAX(clicked_at) AS ts FROM rec_results
               WHERE user_id=%s AND clicked_at>=NOW()-INTERVAL 30 DAY
               GROUP BY source,source_job_id ORDER BY ts DESC LIMIT 100)
            ) h JOIN recruitment_jobs j USING(source,source_job_id)""",
            (user, user),
        )
        for r in rows:
            strength = {
                "withdrawn": -2,
                "click": 0.4,
                "saved": 1,
                "ready": 1,
                "interview": 3,
                "offer": 4,
            }.get(r["stage"], 2)
            age = float(r["age"])
            for w in concepts(r["title"] + " " + (r["skill_tags"] or "")):
                long[w] += strength * 2 ** (-age / 60)
                short[w] += strength * 2 ** (-age / 3)
    target = concepts(profile.get("personal", {}).get("target_role", ""))
    intent = concepts(" ".join(keywords))
    personal = Counter(affinity(resume))
    for w in sorted(long):
        long[w] = math.tanh(long[w] / 4)
        short[w] = math.tanh(short[w] / 2)
        personal[w] += 0.45 * long[w] + 0.55 * short[w]
    personal.update(sorted(target))
    context = sorted(
        intent | target | resume | {w for w, v in personal.most_common(12) if v > 0.1}
    )
    return dict(
        resume=resume,
        long=long,
        short=short,
        personal=personal,
        context=context,
        intent=intent,
    )


def collaborative(user, where, args):
    if not user:
        return []
    # Cosine over binary user-item interactions, with shrinkage for rare pairs.
    rows = query(
        f"""WITH positive AS (
         SELECT t.user_id,j.search_id AS item FROM job_tracks t
         JOIN recruitment_jobs j USING(source,source_job_id)
         WHERE t.stage<>'withdrawn' AND t.updated_at>=NOW()-INTERVAL 180 DAY
       ), seeds AS (SELECT item FROM positive WHERE user_id=%s),
       freq AS (SELECT item,COUNT(*) n FROM positive GROUP BY item),
       pairs AS (
         SELECT a.item AS seed,b.item AS other,COUNT(*) AS common_users
         FROM seeds s JOIN positive a ON a.item=s.item
         JOIN positive b ON a.user_id=b.user_id AND b.item<>a.item
         WHERE a.user_id<>%s GROUP BY a.item,b.item
       )
       SELECT p.other AS id, SUM(p.common_users / (SQRT(x.n*y.n)+2)) AS score
       FROM pairs p JOIN freq x ON x.item=p.seed JOIN freq y ON y.item=p.other
       JOIN recruitment_jobs d ON d.search_id=p.other
       WHERE {where} AND NOT EXISTS(SELECT 1 FROM seeds s WHERE s.item=p.other)
       GROUP BY p.other ORDER BY score DESC,id LIMIT 200""",
        [user, user, *args],
    )
    return [r["id"] for r in rows]


def tower(towers, context, where, args):
    weights = tower_weights(towers, context)
    if not weights:
        return []
    # Distribute dot product over the pooled item embeddings, no Python scan over JDs.
    cte = " UNION ALL ".join(["SELECT %s,%s"] * len(weights))
    rows = query(
        f"""WITH projections(token,w) AS ({cte})
        SELECT p.id,SUM(a.w)/SQRT(COUNT(*)) AS score
        FROM search_postings p JOIN projections a ON p.token=a.token
        JOIN recruitment_jobs d ON d.search_id=p.id WHERE {where}
        GROUP BY p.id ORDER BY score DESC,p.id LIMIT 200""",
        [v for pair in weights.items() for v in pair] + args,
    )
    return [r["id"] for r in rows]


def popular(where, args):
    rows = query(
        f"""WITH hot AS (
         SELECT source,source_job_id,COUNT(DISTINCT user_id) AS n FROM job_tracks
         WHERE updated_at>=NOW()-INTERVAL 14 DAY AND stage<>'withdrawn'
         GROUP BY source,source_job_id)
         SELECT d.search_id AS id, COALESCE(d.published_at,DATE(d.first_seen_at)) AS pub,
             LOG(1+COALESCE(h.n,0))+2*EXP(-GREATEST(0,DATEDIFF(CURRENT_DATE,
                COALESCE(d.published_at,DATE(d.first_seen_at),CURRENT_DATE)))/7) AS score
         FROM recruitment_jobs d LEFT JOIN hot h USING(source,source_job_id)
         WHERE {where} ORDER BY score DESC,pub DESC,id LIMIT 200""",
        args,
    )
    return [r["id"] for r in rows]


def recall(user, opts, profile, towers, search):
    words = opts["keywords"]
    if not search or not words:
        words = list(
            dict.fromkeys(
                words + [w for w, v in profile["personal"].most_common(15) if v > 0.1]
            )
        )
    lex, sem = text_channels(dict(opts, keywords=words), "pipeline")
    where, args = filters(opts)
    if search and opts["keywords"]:
        # Exploration and personal channels must respect explicit query intent.
        allowed = sorted(set(lex) | set(sem))
        guard = ["INSTR(d.title,%s)>0" for _ in words]
        args.extend(words)
        if allowed:
            guard.append("d.search_id IN %s")
            args.append(tuple(allowed))
        where += " AND (" + " OR ".join(guard) + ")"
    return dict(
        bm25=lex,
        bge_m3=sem,
        itemcf=collaborative(user, where, args),
        two_tower=tower(towers, profile["context"], where, args),
        popular=popular(where, args),
    )
