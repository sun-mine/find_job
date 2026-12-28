"""Only the authenticated user's selected results may become tool inputs."""
from uuid import uuid4

from ..core.bridge import ServiceError, enabled, invoke
from ..core.database import close_db
from ..discovery import plan
from ..matching.llm import redact
from ..matching.rules import has_match_sections
from ..portal.repository import jobs_by_keys, query
from ..recommend.feedback import RECEIPT
from ..resumes.repository import get_resume
from .services import ranked


def selection(user, receipts):
    if not 1 <= len(receipts) <= 5 or len(set(receipts)) != len(receipts):
        return None
    if not all(RECEIPT.fullmatch(r) for r in receipts):
        return None
    batches = {r.split(".")[0] for r in receipts}
    if len(batches) != 1:
        return None
    positions = [int(r.split(".")[1]) for r in receipts]
    rows = query("""SELECT source,source_job_id,pos,scene FROM rec_results
        WHERE user_id=%s AND request_id=%s AND pos IN %s
          AND scene IN ('recommend','search') AND sent_at>=NOW()-INTERVAL 24 HOUR""",
                 (user, batches.pop(), tuple(positions)))
    if len(rows) != len(positions) or len({r["scene"] for r in rows}) != 1:
        return None
    by_pos = {r["pos"]: (r["source"], r["source_job_id"]) for r in rows}
    return [by_pos[pos] for pos in positions]


def assist(user, form):
    question = form.get("question", "").strip()
    scope = form.get("scope", "public")
    if not 1 <= len(question) <= 240 or scope not in {"match", "public"}:
        return {"error": "请填写 1 至 240 字的问题并核对授权范围。"}, 400
    keys = selection(user, form.getlist("receipt"))
    if not keys:
        return {"error": "请选择同一批次的 1 至 5 个有效岗位，过期请刷新。"}, 400
    rows = jobs_by_keys(keys)
    if len(rows) != len(keys):
        return {"error": "部分岗位已下线，请刷新。"}, 409
    profile, revision = get_resume(user) if scope == "match" else ({}, 0)
    match = has_match_sections(profile)
    jobs = {(j["source"], j["source_job_id"]): j for j in ranked(rows, profile)["jobs"]}
    facts, public, fallback = [], [], []
    for i, key in enumerate(keys, 1):
        j = jobs[key]
        ref = "J" + str(i)
        fact = dict(ref=ref, title=redact(j["title"])[:160], skills=j["skills"][:30],
                    gates=[redact(x) for x in j["gates"]])
        if match:
            fact.update(strengths=j["strengths"][:30], missing=j["missing"][:30])
        public.append(fact)
        facts.append(dict(fact, score=j["score"]))
        fallback.append(dict(ref=ref, steps=plan(j)[1:]))
    close_db(None)
    result = {"mode": "rules", "tasks": [], "tools": [], "tokens": 0}
    if enabled("agent"):
        try:
            result = invoke("assist", dict(question=redact(question, profile.get("personal")),
                                           match=match, jobs=public), timeout=14)
        except ServiceError:
            pass
    if match and get_resume(user)[1] != revision:
        return {"error": "简历已更新，请重新分析。"}, 409
    return dict(result, facts=facts, match=match, traceId=uuid4().hex,
                fallback=[] if result["mode"] == "agent" else fallback)
