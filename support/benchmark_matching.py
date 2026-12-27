"""Offline benchmark. Only copy public jobs to a fresh local test schema."""

import argparse
from contextlib import ExitStack
from uuid import uuid4
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import random
import re
import statistics
from time import perf_counter
import pymysql
from app import create_app
from app.catalog import rebuild, ensure_schema, ACTIVE
from app.core.database import get_db
from app.portal.repository import query
from app.resumes.repository import ensure_resume_schema, save_resume
from app.discovery import retrieve, parse
from job_schema import ensure_job_schema


def config():
    name = os.environ["MYSQL_BENCH"]
    if not re.fullmatch("find_job_test_[0-9a-f]{32}", name):
        raise ValueError("Use a fresh find_job_test_<uuid hex> database")
    return dict(
        host="127.0.0.1",
        port=int(os.environ["FIND_JOB_TEST_PORT"]),
        user=os.getenv("FIND_JOB_TEST_USER", "root"),
        password=os.getenv("FIND_JOB_TEST_PASSWORD", ""),
        database=name,
        charset="utf8mb4",
    )


def local():
    c = config()
    return create_app(
        dict(
            TESTING=True,
            MYSQL_HOST=c["host"],
            MYSQL_PORT=c["port"],
            MYSQL_DATABASE=c["database"],
            MYSQL_USER=c["user"],
            MYSQL_PASSWORD=c["password"],
            MYSQL_READ_TIMEOUT=300,
            CUSTOM_API_KEY="",
            SECRET_KEY=os.urandom(32),
            SESSION_COOKIE_SECURE=False,
        )
    )


def cleanup(cfg, name):
    # Only called for the random schema successfully created by this process.
    if (
        not re.fullmatch("find_job_test_[0-9a-f]{32}", name)
        or cfg["host"] != "127.0.0.1"
    ):
        raise ValueError("Unexpected test schema")
    with pymysql.connect(**cfg) as db, db.cursor() as c:
        c.execute(f"DROP DATABASE {name}")


def setup(stack):
    cfg = config()
    name = cfg.pop("database")
    columns = """source,source_job_id,company,title,city,published_at,source_updated_at,
        apply_url,responsibilities,requirements,first_seen_at,skill_tags,requirement_tags,
        recruitment_type,job_category,city_cn,search_id"""
    with create_app({"MYSQL_READ_TIMEOUT": 90}).app_context():
        if cfg["port"] == get_db().port:
            raise ValueError("Use a separate test MySQL port")
        with get_db().cursor(pymysql.cursors.Cursor) as cur:
            cur.execute("START TRANSACTION READ ONLY")
            cur.execute(
                f"SELECT {columns} FROM recruitment_jobs d WHERE {ACTIVE} ORDER BY search_id"
            )
            jobs = cur.fetchall()
    print("snapshot", len(jobs), Counter(row[0] for row in jobs))
    if not jobs:
        raise ValueError("No jobs")
    with pymysql.connect(**cfg) as db:
        with db.cursor() as c:
            c.execute(f"CREATE DATABASE {name} CHARACTER SET utf8mb4")
            stack.callback(cleanup, cfg.copy(), name)
            db.select_db(name)
            c.execute(
                "CREATE TABLE users (id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,username VARCHAR(50) UNIQUE,password_hs VARCHAR(255))"
            )
        ensure_job_schema(db)
    with local().app_context():
        ensure_resume_schema()
        with get_db().cursor() as c:
            ensure_schema(c)
            c.executemany(
                f"INSERT INTO recruitment_jobs({columns}) VALUES ("
                + ",".join(["%s"] * len(jobs[0]))
                + ")",
                jobs,
            )
        get_db().commit()
        rebuild()
        print("ready")


def latency(times):
    values = sorted(times)
    return dict(
        n=len(values),
        mean=round(statistics.mean(values), 2),
        p50=round(statistics.median(values), 2),
        p95=round(values[math.ceil(0.95 * len(values)) - 1], 2),
        maximum=round(max(values), 2),
    )


def metrics(items, gold):
    hits = [i for i, key in enumerate(items[:10], 1) if key in gold]

    def dcg(positions):
        return sum(1 / math.log2(i + 1) for i in positions)

    return dict(
        top1=int(1 in hits),
        hit10=int(bool(hits)),
        precision=len(hits) / 10,
        recall=len(hits) / len(gold),
        ndcg=dcg(hits) / dcg(range(1, min(len(gold), 10) + 1)),
        mrr=1 / hits[0] if hits else 0,
        hits=len(hits),
        returned=len(items[:10]),
    )


def summary(rows):
    if not rows:
        return {"n": 0}
    return {
        **latency([row["ms"] for row in rows]),
        **{
            k: round(statistics.mean(r[k] for r in rows), 6)
            for k in ("top1", "hit10", "precision", "recall", "ndcg", "mrr")
        },
        "hits": sum(r["hits"] for r in rows),
        "returned": sum(r["returned"] for r in rows),
    }


def inventory():
    return query(f"""SELECT source,source_job_id,title,company,city_cn,search_hash
          FROM recruitment_jobs d WHERE {ACTIVE} ORDER BY search_id""")


def key(r):
    return r["source"], r.get("source_job_id", r.get("job"))


def cases(rows):
    words = "后训练 大模型 智能体 数据分析 数据开发 算法 推荐系统 搜索 语音 广告 前端 后端 测试开发 服务端 客户端 运维 机器学习 深度学习 自然语言处理 自动驾驶 计算机视觉 游戏 安全 风控 机器人 多模态".split()
    for word in words:
        for city in [
            ""
        ] + "上海 北京 深圳 杭州 广州 成都 南京 武汉 西安 苏州 重庆 合肥".split():
            gold = {key(r) for r in rows if word in r["title"] and city in r["city_cn"]}
            if gold:
                yield city + word, gold, city


def search_bench():
    from app.recommend.pipeline import run_pipeline

    rows = inventory()
    fingerprint = hashlib.sha256(
        json.dumps(rows, ensure_ascii=False).encode()
    ).hexdigest()
    tasks = list(cases(rows))
    random.Random(42).shuffle(tasks)
    modes = ["like", "fulltext", "bm25", "semantic", "rrf", "fusion", "pipeline"]
    logs = {m: [] for m in modes}

    def call(mode, q):
        opts = parse(q, [])
        if mode == "pipeline":
            return run_pipeline(None, {}, opts, "search")["jobs"]
        return retrieve(opts, mode=mode)[0]

    if not tasks:
        raise ValueError("No labelled search queries")
    print("cases", len(tasks), "jobs", len(rows), flush=True)
    for mode in modes:
        for q in ("北京后端", "机器学习", "上海大模型"):
            call(mode, q)
    for i, (q, gold, city) in enumerate(tasks):
        # Rotate the first method to distribute warm-cache effects.
        for m in modes[i % len(modes) :] + modes[: i % len(modes)]:
            start = perf_counter()
            jobs = call(m, q)
            duration = (perf_counter() - start) * 1000
            logs[m].append(
                dict(
                    q=q,
                    gold=len(gold),
                    ms=round(duration, 4),
                    **metrics([key(r) for r in jobs], gold),
                    wrong_city=sum(city not in r["city"] for r in jobs[:10]),
                    first=jobs[0]["title"] if jobs else None,
                )
            )
        if (i + 1) % 25 == 0:
            print("finished", i + 1, flush=True)
    results = {m: summary(logs[m]) for m in modes}
    print(json.dumps(results))
    return dict(
        snapshot=fingerprint,
        n_jobs=len(rows),
        companies=dict(Counter(r["company"] for r in rows)),
        results=results,
        queries=logs,
    )


# (intended role, profile evidence, predeclared title family). No title filters in the requests.
PERSONAS = [
    (
        "后端开发",
        "熟悉 Java、Spring Boot、MySQL、Redis、Kafka。做过分布式微服务接口开发。",
        "后端|后台开发|后台研发|服务端|服务开发|java开发|golang开发",
    ),
    (
        "前端开发",
        "熟悉 JavaScript、TypeScript、React、Vue、CSS、HTML、Webpack。独立实现组件库。",
        "前端|web开发|web研发",
    ),
    (
        "Android开发",
        "使用 Kotlin、Java、Android SDK、Jetpack、Gradle 开发移动应用。",
        "android|安卓",
    ),
    ("iOS开发", "使用 Swift、Objective-C、UIKit 开发 iOS 手机应用。", "ios|苹果客户端"),
    (
        "数据分析",
        "使用 SQL、Python、Tableau 和统计学完成用户增长和 A/B 测试分析。",
        "数据分析|商业分析|数据科学|经营分析|策略分析",
    ),
    (
        "数据开发",
        "使用 Hive、Spark、Flink、Hadoop、SQL 和 Kafka 构建数据仓库和离线 ETL。",
        "数据开发|数据研发|数据仓库|数仓|大数据|数据工程|数据平台",
    ),
    (
        "测试开发",
        "熟悉 Python、Java、Selenium、Pytest、自动化测试和接口测试。",
        "测试开发|测开|测试工程师|测试研发|质量工程师|质量保障",
    ),
    (
        "运维",
        "使用 Linux、Kubernetes、Docker、Prometheus 完成集群部署和故障排查。",
        "运维|sre|可靠性工程师|devops",
    ),
    (
        "信息安全",
        "熟悉网络安全、应用安全、安全审计、风险评估和 Linux 系统管理。",
        "信息安全|网络安全|应用安全|数据安全|安全工程师|安全研发|系统安全|安全运营|云安全",
    ),
    (
        "推荐算法",
        "熟悉 Python、PyTorch、机器学习、协同过滤、召回、排序和 CTR 预估。",
        "推荐|个性化|粗排|精排",
    ),
    (
        "大模型",
        "熟悉 Python、PyTorch、Transformer、LLM、RAG、Agent、SFT 和模型微调。",
        "大模型|大语言模型|llm|后训练|预训练|智能体|agent",
    ),
    (
        "计算机视觉",
        "熟悉 Python、C++、PyTorch、OpenCV、图像处理、目标检测和图像分割。",
        "计算机视觉|视觉算法|图像算法|图像处理|目标检测|视觉理解|图像识别|图像分割|视觉感知",
    ),
]


def simulated(app, role, skills):
    with app.app_context():
        db = get_db()
        with db.cursor() as c:
            c.execute("INSERT INTO users(username) VALUES (REPLACE(UUID(),'-',''))")
            user = c.lastrowid
        db.commit()
        if skills:
            if not save_resume(
                user,
                0,
                dict(personal=dict(target_role=role), sections=dict(projects=[skills])),
            ):
                raise RuntimeError("Could not save synthetic resume")
    client = app.test_client()
    with client.session_transaction() as session:
        session.update(user_id=user, csrf_token="bench")
    return client


def api_call(client, q=None):
    start = perf_counter()
    if q:
        response = client.post(
            "/api/career/discover", data={"q": q, "csrf_token": "bench"}
        )
    else:
        response = client.get("/api/career/recommend")
    ms = (perf_counter() - start) * 1000
    assert response.status_code == 200, response.status_code
    data = response.get_json()
    assert data["pipeline"]["ranker"] == "rules" and not data["rerank"]
    return data["jobs"], ms


def api_bench(rounds):
    from app.core.security import attempts

    app = local()
    with app.app_context():
        rows = inventory()
        requests = list(cases(rows))
        assert not query("SELECT id FROM rec_models WHERE active=1")
        assert not query("SELECT id FROM job_tracks LIMIT 1")
    random.Random(42).shuffle(requests)
    requests = requests[:60]
    cold = simulated(app, "", "")
    clients = {kind: [] for kind in ("cold", "skills", "target")}
    for role, skills, _ in PERSONAS:
        clients["cold"].append(cold)
        clients["skills"].append(simulated(app, "", skills))
        clients["target"].append(simulated(app, role, skills))
    # Warm application caches. No writes to real accounts.
    for q in ("北京后端", "机器学习", "上海大模型", None):
        api_call(cold, q)
    for kind in ("skills", "target"):
        api_call(clients[kind][0])
    results = {}
    for name in ["search", "search_profile"]:
        traces = []
        for i, (q, gold, city) in enumerate(requests):
            # Reset the in-process test client's rate counter, never send external traffic.
            attempts.clear()
            client = cold if name == "search" else clients["target"][i % len(PERSONAS)]
            jobs, ms = api_call(client, q)
            traces.append(
                dict(
                    q=q,
                    ms=round(ms, 4),
                    **metrics([key(j) for j in jobs], gold),
                    wrong_city=sum(city not in j["city"] for j in jobs),
                )
            )
            if (i + 1) % 50 == 0:
                print(name, i + 1, flush=True)
        results[name] = dict(stats=summary(traces), cases=traces)
        print(name, results[name]["stats"], flush=True)
    calls = [(kind, i) for kind in clients for i in range(len(PERSONAS))] * rounds
    random.Random(43).shuffle(calls)
    for kind, i in calls:
        jobs, ms = api_call(clients[kind][i])
        role, _, pattern = PERSONAS[i]
        labels = [bool(re.search(pattern, j["title"], re.I)) for j in jobs]
        record = results.setdefault(kind, dict(samples=[], profiles={}))
        record["samples"].append(round(ms, 4))
        current = dict(
            hits=sum(labels),
            top1=int(bool(labels) and labels[0]),
            titles=[j["title"] for j in jobs],
        )
        if role in record["profiles"]:
            assert record["profiles"][role] == current, "non-deterministic result"
        record["profiles"][role] = current
    for kind in clients:
        record = results[kind]
        profiles = list(record["profiles"].values())
        record["stats"] = dict(
            **latency(record["samples"]),
            top1=sum(r["top1"] for r in profiles),
            hits=sum(r["hits"] for r in profiles),
            nonempty=sum(bool(r["hits"]) for r in profiles),
            returned=sum(len(r["titles"]) for r in profiles),
        )
        print(kind, record["stats"], flush=True)
    return results


def match_bench():
    """Rank twelve different resumes against a JD, without showing the matcher the target title."""
    from app.matching.rules import analyze_job

    rows = inventory()
    pool = {role: [] for role, _, _ in PERSONAS}
    for r in rows:
        labels = [
            role
            for role, _, pattern in PERSONAS
            if re.search(pattern, r["title"], re.I)
        ]
        if len(labels) == 1:
            pool[labels[0]].append(r)
    rng = random.Random(42)
    profiles = {
        role: dict(sections=dict(projects=[skills])) for role, skills, _ in PERSONAS
    }
    samples = []
    timings = []
    for role, rows in pool.items():
        for row in rng.sample(rows, min(20, len(rows))):
            jd = query(
                "SELECT requirements,responsibilities FROM recruitment_jobs WHERE source=%s AND source_job_id=%s",
                key(row),
            )[0]
            scores = {}
            for name, profile in profiles.items():
                start = perf_counter()
                scores[name] = analyze_job(jd, profile)["score"]
                timings.append((perf_counter() - start) * 1000)
            truth = scores[role]
            others = [v for k, v in scores.items() if k != role]
            valid = all(v is not None for v in scores.values())
            samples.append(
                dict(
                    role=role,
                    title=row["title"],
                    truth=truth,
                    scores=scores,
                    valid=valid,
                    strict=valid and truth > max(others),
                    tied=valid and truth == max(others),
                    lower=valid and truth < max(others),
                    wins=sum(truth > v for v in others) if valid else 0,
                    ties=sum(truth == v for v in others) if valid else 0,
                )
            )
    totals = {
        k: sum(r[k] for r in samples)
        for k in ("valid", "strict", "tied", "lower", "wins", "ties")
    }
    print("resume", totals, flush=True)
    return dict(stats=totals, latency=latency(timings), cases=samples)


# Query, title family, allowed cities, recruitment type, company, required JD term, exclusion.
COMPOUND = [
    (
        "北京的后端岗位，需要 Java",
        "后端|服务端|后台研发|后台开发|Java开发",
        "北京",
        "",
        "",
        r"\bJava\b",
        "",
    ),
    ("找一下上海前端实习", "前端", "上海", "intern", "", "", ""),
    ("深圳腾讯客户端开发", "客户端|Android|iOS", "深圳", "", "腾讯", "", ""),
    (
        "北京或上海大模型实习，不要广告",
        "大模型|LLM|大语言模型",
        "北京|上海",
        "intern",
        "",
        "",
        "广告",
    ),
    ("杭州数据分析岗位，要求 SQL", "数据分析|商业分析", "杭州", "", "", "SQL", ""),
    ("找北京推荐算法，不考虑广告", "推荐|个性化", "北京", "", "", "", "广告"),
    (
        "上海的游戏开发岗位，要求 C++",
        "游戏|引擎|客户端|服务端",
        "上海",
        "",
        "",
        r"C\+\+",
        "",
    ),
    ("北京的 AI Agent 研发", "Agent|智能体", "北京", "", "", "", ""),
    (
        "字节跳动北京机器学习实习",
        "机器学习|算法|模型",
        "北京",
        "intern",
        "字节跳动",
        "",
        "",
    ),
    ("深圳或者广州，做自动化测试", "测试|质量保障", "深圳|广州", "", "", "自动化", ""),
    (
        "帮我找 Android 客户端，要求 Kotlin",
        "Android|安卓|客户端",
        "",
        "",
        "",
        "Kotlin",
        "",
    ),
    (
        "北京的数据开发，要求 Spark",
        "数据开发|数据研发|数据仓库|数仓|大数据|数据工程",
        "北京",
        "",
        "",
        "Spark",
        "",
    ),
    ("上海的 iOS 工程师", "iOS|苹果客户端", "上海", "", "", "", ""),
    ("北京百度搜索算法实习", "搜索|检索", "北京", "intern", "百度", "", ""),
    ("大模型推理优化，要求 CUDA", "推理|加速|高性能|大模型", "", "", "", "CUDA", ""),
    (
        "上海或深圳的运维岗位，排除游戏",
        "运维|SRE|DevOps",
        "上海|深圳",
        "",
        "",
        "",
        "游戏",
    ),
]


def compound_bench():
    from app.discovery import search

    rows = query(f"""SELECT source,source_job_id,city_cn,company,recruitment_type,title,
                     CONCAT_WS(' ', title, responsibilities, requirements) AS body
                     FROM recruitment_jobs d WHERE {ACTIVE}""")
    data = []
    for text, family, cities, kind, company, skill, exclude in COMPOUND:

        def allowed(r):
            return bool(
                (not kind or r["recruitment_type"] == kind)
                and (not company or r["company"] == company)
                and (not cities or re.search(cities, r["city_cn"]))
                and (not exclude or exclude not in r["body"])
            )

        eligible = {key(r) for r in rows if allowed(r)}
        gold = {
            key(r)
            for r in rows
            if key(r) in eligible
            and re.search(family, r["title"], re.I)
            and (not skill or re.search(skill, r["body"], re.I))
        }
        start = perf_counter()
        jobs = search(None, {}, text, False)["jobs"]
        ms = 1000 * (perf_counter() - start)
        result = dict(
            q=text,
            gold=len(gold),
            ms=round(ms, 3),
            returned=len(jobs),
            hard_violations=sum(key(r) not in eligible for r in jobs),
            first=jobs[0]["title"] if jobs else "",
        )
        if gold:
            result.update(metrics([key(r) for r in jobs], gold))
        data.append(result)
    return dict(stats=summary([r for r in data if r["gold"]]), cases=data)


def sql_probe():
    """Compare just the semantic lookup, not an end-to-end speedup."""
    from unittest.mock import patch
    from app.discovery import text_channels
    from app.recommend.recall import portrait

    statements = []

    def capture(sql, params):
        if sql.startswith("WITH affinity"):
            statements.append((sql, params))
        return []

    for role, skills, _ in PERSONAS:
        profile = portrait(
            None,
            {"personal": {"target_role": role}, "sections": {"projects": [skills]}},
            [role],
        )
        words = [role] + [w for w, v in profile["personal"].most_common(15) if v > 0.1]
        with patch("app.discovery.query", capture):
            text_channels(
                dict(parse("", []), keywords=list(dict.fromkeys(words))), "pipeline"
            )
    samples = {"default": [], "ordered": []}
    same = 0
    for i, (sql, args) in enumerate(statements):
        variant = sql.replace(
            "SELECT p.id FROM affinity", "SELECT STRAIGHT_JOIN p.id FROM affinity"
        )
        if variant == sql:
            raise ValueError("Semantic query changed")
        variants = [("default", sql), ("ordered", variant)]
        results = []
        for name, text in variants[:: 1 if i % 2 == 0 else -1]:
            start = perf_counter()
            ids = [r["id"] for r in query(text, args)]
            samples[name].append(round((perf_counter() - start) * 1000, 4))
            results.append(ids)
        same += results[0] == results[1]
    return dict(
        identical=same,
        queries=len(statements),
        samples=samples,
        stats={k: latency(v) for k, v in samples.items() if v},
    )


def main():
    parser = argparse.ArgumentParser(
        description="只读提取岗位，在独立的本机 MySQL 临时库评测检索、推荐和简历匹配。"
    )
    parser.add_argument(
        "--output",
        required=True,
        type=Path,
        help="新的本地结果文件夹，含岗位标题，请勿提交",
    )
    args = parser.parse_args()
    os.environ["MYSQL_BENCH"] = "find_job_test_" + uuid4().hex
    os.environ["JOB_RERANK_URL"] = ""
    if not os.getenv("FIND_JOB_TEST_PORT"):
        parser.error("请配置独立测试实例的 FIND_JOB_TEST_PORT")
    args.output.mkdir(parents=True, exist_ok=False)

    def save(name, result):
        (args.output / name).write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8"
        )

    with ExitStack() as stack:
        setup(stack)
        with local().app_context():
            save("search.json", search_bench())
        with local().app_context():
            save("match.json", match_bench())
        save("api.json", api_bench(5))
        with local().app_context():
            save("compound.json", compound_bench())
            save("probe.json", sql_probe())


if __name__ == "__main__":
    main()
