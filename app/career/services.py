"""求职工作台的数据加工服务。"""
import re
from collections import Counter
from datetime import datetime, timedelta, timezone

from job_taxonomy import RECRUITMENT_TYPES

from ..matching.rules import DEGREE, analyze_job, has_match_sections, resume_evidence, terms
from ..portal import repository as jobs

STAGES = {"saved": "已收藏", "ready": "待投递", "applied": "已投递", "exam": "笔试",
          "interview": "面试中", "offer": "已录用", "rejected": "未通过", "withdrawn": "已放弃"}
CN = timezone(timedelta(hours=8))


def present(row):
    row["recruitment_label"] = RECRUITMENT_TYPES.get(row["recruitment_type"], "待确认")
    row["closed"] = bool(row.pop("closed_at"))
    row["skills"] = list(filter(None, (row.pop("skill_tags") or "").split(",")))
    row.pop("requirement_tags", None)
    for field in ("added_on", "applied_on", "next_at", "created_at"):
        if row.get(field):
            row[field] = row[field].isoformat()[:16]
    return row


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
            "targets": [{"name": k, "count": n, "known": k in known} for k, n in counts.most_common()]}


def recommendations(settings, profile, day=None,user=None):
    from ..discovery import interests
    bias=interests(user,profile) if user else {}
    weights={}
    known = set().union(*(entry[2] for entry in resume_evidence(profile)))
    target = profile.get("personal", {}).get("target_role", "")
    today = datetime.now(CN).date()
    candidates = []
    for job in jobs.job_rows(day):
        tags = set(filter(None, (job["skill_tags"] or "").split(",")))
        if any(settings.get(k) and not any(v.casefold() in job[field].casefold() for v in settings[k])
               for k, field in (("cities", "city"), ("keywords", "title"))):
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
        affinity=sum(bias.get(w.lower(),0) for w in tags)/max(1,len(tags))**.5
        weights[job["source"],job["source_job_id"]]=affinity
        candidates.append((priority+affinity, job))
    candidates.sort(key=lambda pair: pair[0], reverse=True)
    shortlist = [j for _, j in candidates[:40 if not day else len(candidates)]]
    results = []
    for start in range(0, len(shortlist), 40):
        group = shortlist[start:start + 40]
        results.extend(ranked(jobs.jobs_by_keys(
            [(j["source"], j["source_job_id"]) for j in group]), profile)["jobs"])
    threshold = settings.get("threshold", 0)
    filtered = [r for r in results if (r["score"] or 0) >= threshold]
    filtered.sort(key=lambda r: (r["score"] is None, -((r["score"] or 0)+4*weights.get((r["source"],r["source_job_id"]),0)-3*bool(r["gates"])), r["source"], r["source_job_id"]))
    return filtered if day else filtered[:20]


def market(days):
    today = datetime.now(CN).date()
    trend = {(today - timedelta(days=i)).isoformat(): [0, 0] for i in reversed(range(days))}
    counts = {k: Counter() for k in ("companies", "cities", "skills", "types", "roles", "degrees", "experience")}
    roles = [("大模型 / AI", "大模型|LLM|AIGC|Agent|生成式"), ("算法", "算法|机器学习|深度学习|推荐系统"),
             ("后端", "后端|服务端|后台开发|Java"), ("前端", "前端|前台开发"), ("客户端", "客户端|iOS|Android"),
             ("数据", "数据|数仓"), ("测试", "测试|质量保障"), ("运维 / 安全", "运维|SRE|安全")]
    total = 0
    for job in jobs.market_rows():
        for index, key in enumerate(("added", "closed")):
            if str(job[key]) in trend:
                trend[str(job[key])][index] += 1
        if job["closed"]:
            continue
        total += 1
        counts["companies"][job["company"]] += 1
        counts["cities"].update(set(job["city_cn"].split("、")))
        counts["skills"].update(filter(None, (job["requirement_tags"] or "").split(",")))
        counts["types"][RECRUITMENT_TYPES.get(job["recruitment_type"], "其他")] += 1
        role = next((name for name, pattern in roles if re.search(pattern, job["title"], re.I)), "其他技术")
        counts["roles"][role] += 1
        degree = DEGREE.search(job["requirements"])
        exp = re.search(r"([1-9]\d?)\s*年(?:及?以上)?(?:相关|开发|工作|行业|项目)?经验", job["requirements"])
        counts["degrees"][degree.group() if degree else "未识别"] += 1
        counts["experience"][exp.group(1) + " 年" if exp else "未识别"] += 1
    return dict(total=total, company_count=len(counts["companies"]), trend=trend,
                **{k: v.most_common(15) for k, v in counts.items()})
