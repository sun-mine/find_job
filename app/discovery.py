"""Bounded read-only job search, ranking and interview preparation."""

import math, re, os, json, logging, time
from collections import Counter
from datetime import datetime, timedelta
from functools import lru_cache
from urllib.request import urlopen, Request
from job_taxonomy import MAINLAND_PLACES, RECRUITMENT_TYPES
from .catalog import ACTIVE, ELIGIBLE, FIELDS, concepts, vectors, term, CN, tokens, norm
from .career.repository import run
from .career.services import ranked
from .portal.repository import jobs_by_keys, query
from .matching.rules import resume_evidence
from .matching.llm import redact
from .coaching.services import ask


@lru_cache(maxsize=256)
def neighbors(word):
    v = vectors()[word]
    return {w: sum(map(float.__mul__, v, emb)) for w, emb in vectors().items()}


def affinity(words):
    sim = {}
    for w in sorted(words)[:28]:
        for v, n in neighbors(w).items():
            if n >= 0.57:
                sim[v] = max(sim.get(v, 0), (n - 0.56) / 0.44)
    return sim


def interests(user, profile):
    hist = run(
        """SELECT t.stage,j.skill_tags,j.title FROM job_tracks t JOIN recruitment_jobs j
 USING(source,source_job_id) WHERE user_id=%s ORDER BY t.updated_at DESC LIMIT 100""",
        (user,),
    )
    weights = Counter()
    for h in hist:
        value = {"withdrawn": -1, "saved": 1, "ready": 1}.get(h["stage"], 2)
        for w in concepts(h["title"] + " " + (h["skill_tags"] or "")):
            weights[w] += value
    skillset = concepts(" ".join(r[1] for r in resume_evidence(profile)))
    sims = affinity(skillset)
    return {
        k: sims.get(k, 0) + 0.65 * math.tanh(weights[k] / 3)
        for k in sims.keys() | weights.keys()
    }


def parse(q, companies, ai=False):
    prompt = """解析求职条件，只返回 JSON。tools 是所需操作列表，从 match、gaps、interview、compare 选择，搜索始终执行。limit 为希望的岗位数量，默认20。cities、companies、keywords、exclude 是字符串列表，keywords 仅保留岗位方向和技能，不含城市、企业、学历、时间或投递动作。type 为 intern/campus/social 或空串，days 是最近天数，year 是毕业年份，未指定数字用 0。exclude 仅包含明确排除的关键词。仅从需求原文逐字摘取关键词，禁止扩写。不要添加隐含限制。"""
    obj = ask(prompt, {"需求": redact(q)}) if ai else {}
    if not isinstance(obj, dict):
        obj = {}

    def items(k):
        v = obj.get(k)
        return (
            [norm(x) for x in v if isinstance(x, str) and 0 < len(x.strip()) <= 24][:10]
            if isinstance(v, list)
            else []
        )

    cities = sorted(x for x in MAINLAND_PLACES if x in q)
    cities = [x for x in cities if not any(x != y and x in y for y in cities)]
    firms = sorted(x for x in companies if norm(x) in norm(q))
    kind = next((k for k, v in RECRUITMENT_TYPES.items() if v in q), "")

    year = re.search(r"(20\d\d)\s*届", q)
    days = re.search(r"(?:近|过去|最近)\s*(\d+|七|三|一)\s*天", q)
    n = (
        days[1]
        if days
        else ("7" if "一周" in q else ("30" if "近一个月" in q else "0"))
    )
    n = {"七": "7", "三": "3", "一": "1"}.get(n, n)
    y = year[1] if year else "0"
    neg = [
        v
        for v in items("exclude")
        if v in norm(q) and re.search("不要|排除|不考虑|不想做|去掉|拒绝", q)
    ] or re.findall(r"(?:不要|排除|不考虑|不想做)\s*([^，,。\s]{1,18})", q)
    text = norm(q)
    for x in cities + firms + neg + list(RECRUITMENT_TYPES.values()):
        text = text.replace(norm(x), " ")
    text = re.sub(
        r"请|对比|比较|给出|建议|近一个月|帮我|给我|推荐(?!系统|算法|模型|引擎|平台|策略|工程)|找一下|寻找|想找|找|岗位|职位|工作|可以投|投递|最近|过去|近|一周|[0-9一三七]+[届天个]|适合|要求|优先|兼职|不考虑|不要|排除|面试|计划|(?<!数据)分析|准备|简历|技能|本科|硕士|博士|毕业生|匹配|最新|发布|方向|相关|偏向|的",
        " ",
        text,
    )
    kw = [v for v in items("keywords") if v in text] or [
        x for x in re.split(r"[，、。\s,]+", text) if x and (len(x) > 1 or x.isascii())
    ][:10]
    limit = re.search(
        r"(?:前|最适合的|推荐|找)\s*([0-9]{1,2})(?![0-9届])(?:个|家|名|条)?", q
    )
    limit = limit or re.search(r"(?<![0-9])([0-9]{1,2})\s*(?:个|家|名|条)", q)
    cap = limit[1] if limit else "20"
    steps = [
        x for x in items("tools") if x in ("match", "gaps", "interview", "compare")
    ]
    if not steps:
        steps = ["match", "gaps", "interview"]
    if "对比" in q or "比较" in q:
        steps.append("compare")
    if "面试" in q or "准备" in q:
        steps.append("interview")
    return dict(
        limit=max(1, min(int(cap), 20)) if cap.isdecimal() and len(cap) <= 2 else 20,
        tools=sorted(set(steps)),
        cities=cities,
        companies=firms,
        kind=kind,
        keywords=kw,
        exclude=neg,
        days=min(730, int(n)) if n.isdecimal() else 0,
        year=y if re.fullmatch("20[0-9]{2}", y) else "",
        ai=bool(obj),
    )


def rerank(words, docs):
    url = os.getenv("JOB_RERANK_URL", "")
    if not url.startswith(("https://", "http://127.0.0.1:")) or not docs or not words:
        return None
    payload = {
        "model": "BAAI/bge-reranker-base",
        "time": time.time(),
        "query": " ".join(words),
        "documents": [(d["title"] + " " + d["body"])[:450] for d in docs],
    }
    headers = {"Content-Type": "application/json"}
    if os.getenv("JOB_RERANK_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["JOB_RERANK_KEY"]
    try:
        with urlopen(
            Request(url, json.dumps(payload, ensure_ascii=False).encode(), headers),
            timeout=3,
        ) as resp:
            items = json.loads(resp.read(65536))["results"]
        scores = {docs[x["index"]]["id"]: float(x["relevance_score"]) for x in items}
        if len(scores) == len(docs) and all(map(math.isfinite, scores.values())):
            return scores
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        logging.warning("Reranking unavailable")
    return None


def retrieve(opts, personal=None, mode="fusion"):
    where = [ACTIVE]
    args = []
    for col, key in [("city_cn", "cities"), ("company", "companies")]:
        if opts[key]:
            where.append(
                "(" + " OR ".join("instr(" + col + ",%s)>0" for x in opts[key]) + ")"
            )
            args += opts[key]
    if opts["kind"]:
        where.append("recruitment_type=%s")
        args.append(opts["kind"])
    if opts["days"]:
        where.append("COALESCE(published_at,DATE(first_seen_at))>=%s")
        args.append(
            (datetime.now(CN).date() - timedelta(days=opts["days"] - 1)).isoformat()
        )
    for x in opts["exclude"]:
        where.append(
            "instr(lower(CONCAT(d.title,d.responsibilities,CHAR(10),d.requirements)),%s)=0"
        )
        args.append(norm(x))
    if opts["year"]:
        where.append(
            "(NOT (CONCAT(d.title,d.responsibilities,CHAR(10),d.requirements) REGEXP '20[0-9][0-9]届') OR instr(CONCAT(d.title,d.responsibilities,CHAR(10),d.requirements),%s)>0)"
        )
        args.append(opts["year"])
    filt = " AND ".join(where)
    kw = opts["keywords"]
    text = " ".join(kw)
    ws = sorted(set(tokens(text)))[:30]
    sim = affinity(concepts(text))
    lex = []
    sem = []
    if mode == "like":
        lex = [
            r["id"]
            for r in query(
                "SELECT search_id AS id FROM recruitment_jobs d WHERE "
                + filt
                + " AND instr(lower(CONCAT(title,responsibilities,CHAR(10),requirements)),%s)>0 ORDER BY COALESCE(published_at,DATE(first_seen_at)) DESC,id LIMIT 180",
                args + [norm(text)],
            )
        ]
    elif ws and mode != "semantic":
        expr = " ".join(map(term, ws))
        channels = []
        for column, weight in (("heading", 7), ("skills", 3), ("content", 1)):
            match = f"MATCH(ft_{column}) AGAINST(%s IN BOOLEAN MODE)"
            channels.append(
                f"SELECT search_id AS id,{weight} * {match} AS score FROM recruitment_jobs WHERE {match}"
            )
        lex = [
            r["id"]
            for r in query(
                "SELECT w.id FROM ("
                + " UNION ALL ".join(channels)
                + ") w JOIN recruitment_jobs d ON w.id=d.search_id WHERE "
                + filt
                + " GROUP BY w.id ORDER BY SUM(w.score) DESC,w.id LIMIT 180",
                [expr] * 6 + args,
            )
        ]
    if sim and mode not in ("fulltext", "like"):
        matches = sorted(sim, key=sim.get, reverse=True)[:40]
        sem = [
            r["id"]
            for r in query(
                "WITH affinity(token,w) AS ("
                + " UNION ALL ".join(["SELECT %s,%s"] * len(matches))
                + ") SELECT p.id FROM affinity a JOIN search_postings p ON a.token=p.token JOIN recruitment_jobs d ON d.search_id=p.id WHERE "
                + filt
                + " GROUP BY p.id ORDER BY SUM(a.w*p.weight) DESC,p.id LIMIT 180",
                [v for w in matches for v in (w, sim[w])] + args,
            )
        ]
    if not ws and not sim:
        lex = [
            r["id"]
            for r in query(
                "SELECT search_id AS id FROM recruitment_jobs d WHERE "
                + filt
                + " ORDER BY COALESCE(published_at,DATE(first_seen_at)) DESC,id LIMIT 180",
                args,
            )
        ]
    scores = Counter()
    for channel in [lex, sem]:
        for n, i in enumerate(channel, 1):
            scores[i] += 1 / (60 + n)
    ids = [i for i, v in scores.most_common(90)]
    if not ids:
        return [], False
    docs = [
        dict(r)
        for r in query(
            f"SELECT {FIELDS} FROM recruitment_jobs d WHERE d.search_id IN ("
            + ",".join(["%s"] * len(ids))
            + ")",
            ids,
        )
    ]
    for d in docs:
        tags = d["tags"].split(",")
        d["affinity"] = (
            sum((personal or {}).get(k, 0) for k in tags) / max(1, len(tags)) ** 0.5
        )
        d["rank"] = scores[d["id"]]
        if mode == "fusion":
            d["rank"] += 0.002 * d["affinity"] + 0.006 * sum(
                w in norm(d["title"]) for w in kw
            )
    docs.sort(key=lambda d: -d["rank"])
    scores2 = rerank(kw, docs[:8]) if mode == "fusion" else None
    if scores2:
        for d in docs[:8]:
            logit = max(-30, min(30, scores2[d["id"]]))
            d["rank"] += 0.009 / (1 + math.exp(-logit))
        docs.sort(key=lambda d: -d["rank"])
    groups = {}
    for d in docs:
        groups.setdefault(d["cluster"], d)
    return list(groups.values())[:30], bool(scores2)


def plan(job):
    missing = job.get("missing", [])[:4]
    skills = missing or job.get("skills", [])[:4] or [job["title"]]
    return [
        "面试提纲 · " + job["title"] + "：" + "、".join(skills),
        "第 1 天：核对岗位原文，找出 "
        + skills[0]
        + " 的项目证据，未实践的技能单独列出。",
        "第 2 天：准备技术选型、失败案例、指标和复现步骤。",
        "第 3 天：模拟追问。如果 "
        + skills[-1]
        + " 相关指标下降，如何通过对照实验定位原因？",
    ]


def search(user, profile, q, ai):
    opts = parse(
        q,
        [
            r["company"]
            for r in query(
                f"SELECT DISTINCT company FROM recruitment_jobs d WHERE {ELIGIBLE}"
            )
        ],
        ai,
    )
    docs, rr = retrieve(opts, interests(user, profile))
    keys = [(r["source"], r["job"]) for r in docs]
    jobs = ranked(jobs_by_keys(keys), profile)["jobs"]
    bykey = {(r["source"], r["source_job_id"]): r for r in jobs}
    results = []
    for doc, k in zip(docs, keys):
        if k not in bykey:
            continue
        j = bykey[k]
        j["plan"] = plan(j) if "interview" in opts["tools"] else []
        j["why"] = sorted(
            concepts(" ".join(opts["keywords"])) & set(doc["tags"].split(","))
        )[:8]
        j["deadline"] = doc["deadline"]
        j["alternatives"] = [
            dict(r)
            for r in query(
                f"SELECT source,source_job_id,title FROM recruitment_jobs d WHERE search_cluster=%s AND search_id<>%s AND {ACTIVE}",
                (doc["cluster"], doc["id"]),
            )
        ]
        j["weight"] = (
            doc["rank"] + 0.00008 * (j["score"] or 0) - 0.001 * bool(j["gates"])
        )
        results.append(j)
    results.sort(key=lambda j: -j["weight"])
    results = results[: opts["limit"]]
    summary = Counter(k for j in results for k in set(j["missing"]))
    return dict(
        jobs=results,
        filters=opts,
        rerank=rr,
        gaps=summary.most_common(6) if "gaps" in opts["tools"] else [],
        compare="compare" in opts["tools"],
    )
