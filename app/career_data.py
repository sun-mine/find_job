"""Derived job data and account-scoped career records."""
import json
import re
from collections import Counter
from datetime import datetime, timedelta, timezone

from job_taxonomy import RECRUITMENT_TYPES
from .db import VISIBLE_JOBS, get_db
from .match_rules import DEGREE, analyze_job, has_match_sections, resume_evidence, terms

STAGES = {"saved": "已收藏", "ready": "待投递", "applied": "已投递", "exam": "笔试",
          "interview": "面试中", "offer": "已录用", "rejected": "未通过", "withdrawn": "已放弃"}
CN = timezone(timedelta(hours=8))
SCHEMAS = [
    """CREATE TABLE IF NOT EXISTS job_tracks (
        id BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
        user_id BIGINT UNSIGNED NOT NULL, source VARCHAR(24) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
        source_job_id VARCHAR(80) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
        stage VARCHAR(16) NOT NULL DEFAULT 'saved', applied_on DATE, next_at DATETIME,
        notes TEXT NOT NULL, resume_label VARCHAR(100) NOT NULL DEFAULT '',
        revision INT UNSIGNED NOT NULL DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        UNIQUE KEY uq_job_track(user_id,source,source_job_id),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS career_preferences (
        user_id BIGINT UNSIGNED PRIMARY KEY, settings JSON NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS career_records (
        id BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
        user_id BIGINT UNSIGNED NOT NULL, kind VARCHAR(24) NOT NULL,
        label VARCHAR(160) NOT NULL, payload JSON NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        KEY ix_records(user_id,kind,id),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS career_digest (
        user_id BIGINT UNSIGNED NOT NULL, day DATE NOT NULL, jobs JSON NOT NULL,
        is_read BOOLEAN DEFAULT FALSE,
        PRIMARY KEY (user_id,day), FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
]


def run(sql, args=(), *, write=False):
    db = get_db()
    with db.cursor() as c:
        c.execute(sql, args)
        if not write:
            return c.fetchall()
        result = c.rowcount, c.lastrowid
    db.commit()
    return result


def init_tables():
    for sql in SCHEMAS:
        run(sql, write=True)


def refresh_skills():
    count = 0
    while True:
        rows = run(f"""SELECT source,source_job_id,title,requirements,responsibilities,last_seen_at
                       FROM recruitment_jobs WHERE {VISIBLE_JOBS} AND skill_tags IS NULL LIMIT 250""")
        if not rows:
            return count
        updates = []
        for row in rows:
            required = terms(row["requirements"])
            skills = required | terms(row["title"]) | terms(row["responsibilities"])
            updates.append((",".join(sorted(skills)), ",".join(sorted(required)),
                            row["source"], row["source_job_id"], row["last_seen_at"]))
        with get_db().cursor() as c:
            c.executemany("""UPDATE recruitment_jobs SET skill_tags=%s,requirement_tags=%s
                WHERE source=%s AND source_job_id=%s AND last_seen_at=%s AND skill_tags IS NULL""", updates)
        get_db().commit()
        count += len(rows)


def prefs(uid):
    rows = run("SELECT settings FROM career_preferences WHERE user_id=%s", (uid,))
    if not rows:
        return {}
    settings = json.loads(rows[0]["settings"])
    return settings


def record(uid, kind, label, data):
    return run("INSERT INTO career_records (user_id,kind,label,payload) VALUES (%s,%s,%s,%s)",
               (uid, kind, label[:160], json.dumps(data, ensure_ascii=False)), write=True)[1]


def records(uid, kind, *, detail=False, item=None):
    cols = "id,label,DATE_FORMAT(created_at,'%%Y-%%m-%%d %%H:%%i') AS created"
    if detail:
        cols += ",payload"
    rows = run(f"SELECT {cols} FROM career_records WHERE user_id=%s AND kind=%s"
               + (" AND id=%s" if item is not None else "") + " ORDER BY id DESC",
               (uid,kind,item) if item is not None else (uid,kind))
    if detail:
        for row in rows:
            row["payload"] = json.loads(row["payload"])
    return rows


JOB_FIELDS = """source,source_job_id,title,company,city_cn AS city,recruitment_type,
                DATE(first_seen_at) AS added_on,closed_at,skill_tags,requirement_tags"""


def present(row):
    row["recruitment_label"] = RECRUITMENT_TYPES.get(row["recruitment_type"], "待确认")
    row["closed"] = bool(row.pop("closed_at"))
    row["skills"] = list(filter(None, (row.pop("skill_tags") or "").split(",")))
    row.pop("requirement_tags", None)
    for field in ("added_on", "applied_on", "next_at", "created_at"):
        if row.get(field):
            row[field] = row[field].isoformat()[:16]
    return row


def tracks(uid, ids=None):
    args = [uid]
    extra = ""
    if ids:
        args += ids
        extra = " AND t.id IN (" + ",".join(["%s"] * len(ids)) + ")"
    query = f"""SELECT {JOB_FIELDS},t.id,t.stage,t.applied_on,t.next_at,t.resume_label,t.notes,t.revision,t.created_at
        {',requirements,responsibilities' if ids else ''}
        FROM job_tracks t JOIN recruitment_jobs j USING(source,source_job_id)
        WHERE t.user_id=%s {extra} ORDER BY t.updated_at DESC,t.id DESC"""
    return run(query, args)


def ranked(rows, profile):
    evidence = resume_evidence(profile) if has_match_sections(profile) else None
    known = set().union(*(line[2] for line in evidence or []))
    counts = Counter()
    for row in rows:
        required = terms(row["requirements"])
        counts.update(sorted(required))
        report = analyze_job(row, profile, evidence or [])
        row["score"] = report["score"] if evidence is not None else None
        row["strengths"] = report["strengths"]
        row["missing"] = report["missing"] if evidence is not None else []
        row["gates"] = [g["requirement"] for g in report["gates"] if not g["evidence"]]
        row["brief"] = row["requirements"][:320]
        row.pop("requirements")
        row.pop("responsibilities")
        present(row)
        row["skills"] = sorted(required)
    rows.sort(key=lambda r: (r["closed"], r["score"] is None, -(r["score"] or 0)))
    return {"jobs": rows, "has_resume": evidence is not None,
            "targets": [{"name": k, "count": n, "known": k in known} for k,n in counts.most_common()]}


def recommendations(settings, profile, day=None):
    known = set().union(*(entry[2] for entry in resume_evidence(profile)))
    target = profile.get("personal", {}).get("target_role", "")
    today = datetime.now(CN).date()
    query = f"SELECT {JOB_FIELDS} FROM recruitment_jobs WHERE {VISIBLE_JOBS}"
    args = []
    if day:
        query += " AND first_seen_at >= %s AND first_seen_at < DATE_ADD(%s, INTERVAL 1 DAY)"
        args = [day,day]
    query += " ORDER BY first_seen_at DESC, COALESCE(published_at,source_updated_at) DESC, source,source_job_id"
    candidates = []
    for job in run(query, args):
        tags = set(filter(None, (job["skill_tags"] or "").split(",")))
        if any(settings.get(k) and not any(v.casefold() in job[field].casefold() for v in settings[k])
               for k,field in (("cities","city"),("keywords","title"))):
            continue
        if settings.get("companies") and job["company"] not in settings["companies"]:
            continue
        if settings.get("types") and job["recruitment_type"] not in settings["types"]:
            continue
        if settings.get("skills") and not set(settings["skills"]) <= tags:
            continue
        overlap = len(known & tags)
        priority = overlap / max(1, len(tags)) ** 0.5 + 2 * bool(target and target in job["title"])
        priority += 0.2 * (job["added_on"] == today)
        candidates.append((priority, job))
    candidates.sort(key=lambda pair: pair[0], reverse=True)
    shortlist = [j for _,j in candidates[:40 if not day else len(candidates)]]
    results = []
    for start in range(0,len(shortlist),40):
        group = shortlist[start:start+40]
        keys = [key for j in group for key in (j["source"],j["source_job_id"])]
        marks = ",".join(["(%s,%s)"] * len(group))
        rows = run(f"""SELECT {JOB_FIELDS},requirements,responsibilities FROM recruitment_jobs
                   WHERE {VISIBLE_JOBS} AND (source,source_job_id) IN ({marks})""", keys)
        results.extend(ranked(rows, profile)["jobs"])
    threshold = settings.get("threshold",0)
    filtered = [r for r in results if (r["score"] or 0) >= threshold]
    filtered.sort(key=lambda r: (r["score"] is None, -(r["score"] or 0), r["source"], r["source_job_id"]))
    return filtered if day else filtered[:20]


def market(days):
    today = datetime.now(CN).date()
    trend = {(today-timedelta(days=i)).isoformat(): [0,0] for i in reversed(range(days))}
    counts = {k: Counter() for k in ("companies","cities","skills","types","roles","degrees","experience")}
    roles = [("大模型 / AI","大模型|LLM|AIGC|Agent|生成式"),("算法","算法|机器学习|深度学习|推荐系统"),
             ("后端","后端|服务端|后台开发|Java"),("前端","前端|前台开发"),("客户端","客户端|iOS|Android"),
             ("数据","数据|数仓"),("测试","测试|质量保障"),("运维 / 安全","运维|SRE|安全")]
    total = 0
    for job in run(f"""SELECT company,title,city_cn,recruitment_type,requirement_tags,
                  LEFT(requirements,800) AS requirements,DATE(first_seen_at) AS added,
                  DATE(closed_at) AS closed FROM recruitment_jobs WHERE city_cn<>'' AND job_category='技术'"""):
        for index,key in enumerate(("added","closed")):
            if str(job[key]) in trend:
                trend[str(job[key])][index] += 1
        if job["closed"]:
            continue
        total += 1
        counts["companies"][job["company"]] += 1
        counts["cities"].update(set(job["city_cn"].split("、")))
        counts["skills"].update(filter(None,(job["requirement_tags"] or "").split(",")))
        counts["types"][RECRUITMENT_TYPES.get(job["recruitment_type"],"其他")] += 1
        role = next((name for name,pattern in roles if re.search(pattern,job["title"],re.I)), "其他技术")
        counts["roles"][role] += 1
        degree = DEGREE.search(job["requirements"])
        exp = re.search(r"([1-9]\d?)\s*年(?:及?以上)?(?:相关|开发|工作|行业|项目)?经验",job["requirements"])
        counts["degrees"][degree.group() if degree else "未识别"] += 1
        counts["experience"][exp.group(1)+" 年" if exp else "未识别"] += 1
    return dict(total=total,company_count=len(counts["companies"]),trend=trend,**{k:v.most_common(15) for k,v in counts.items()})

