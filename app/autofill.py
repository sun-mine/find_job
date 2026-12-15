"""Authenticated sidebar operations. All routes inherit the career CSRF and session checks."""
import json

from flask import request, session

from .career import STALE, career, integer, target, uid
from .career_data import STAGES, records, run
from .coaching import ask
from .db import close_db, get_db, get_resume, lock_resume
from .match_llm import redact

# Only explicitly reviewed fields are eligible for persistence. No page HTML or login data.
EXTRAS = {
    "gender", "birthday", "school", "major", "degree", "enroll", "graduate",
    "gpa", "language", "awards", "internCompany", "internRole", "internStart",
    "internEnd", "company", "role", "workStart", "workEnd", "project",
    "projectRole", "projectStart", "projectEnd",
}


def supplement():
    rows = records(uid(), "autofill", detail=True)
    return (rows[0]["payload"], rows[0]["id"]) if rows else ({}, 0)


def version_for(profile, version):
    if version == 0:
        return profile, "当前简历"
    rows = records(uid(), "version", item=version, detail=True)
    return (rows[0]["payload"], rows[0]["label"]) if rows else (None, None)


@career.post("/assistant/<action>")
def assistant(action):
    if action not in {"profile", "check", "supplement", "applied", "draft"}:
        return {"error": "不支持的操作。"}, 404
    if action != "profile" and request.form.get("account") != session["username"]:
        return {"error": "登录账号已变更，请断开后重新读取。"}, 409
    writing = action in {"supplement", "applied"}
    current, revision = (lock_resume if writing else get_resume)(uid())
    extra, extra_id = supplement()
    if action != "profile" and (integer("revision", -1) != revision or
                                integer("extra_id", -1) != extra_id):
        return {"error": STALE}, 409
    version = integer("version", -1)
    profile, label = version_for(current, version)
    if profile is None:
        return {"error": "该简历版本已删除，请重新读取。"}, 409
    if action == "check":
        return {"ok": True}
    if action == "supplement":
        try:
            data = json.loads(request.form.get("extra", ""))
        except ValueError:
            data = None
        if (not isinstance(data, dict) or not set(data) <= EXTRAS or
                any(not isinstance(v, str) or len(v) > 350 for v in data.values())):
            return {"error": "请核对补充资料，每项最多 350 字。"}, 400
        with get_db().cursor() as c:
            c.execute("DELETE FROM career_records WHERE user_id=%s AND kind='autofill'", (uid(),))
            if data:
                c.execute("""INSERT INTO career_records (user_id,kind,label,payload)
                             VALUES (%s,'autofill','网申补充资料',%s)""", (uid(), json.dumps(data)))
        get_db().commit()
        return {"ok": True}

    job = target()
    if (request.form.get("source") or action != "profile") and not job:
        return {"error": "请从在招岗位详情重新前往官网。"}, 404
    if job and job["company"] != request.form.get("company"):
        return {"error": "官网公司与选择的岗位不一致。"}, 400
    keys = (uid(), job["source"], job["source_job_id"]) if job else ()
    if action == "profile":
        info = None
        if job:
            rows = run("""SELECT stage,applied_on FROM job_tracks
                          WHERE user_id=%s AND source=%s AND source_job_id=%s""", keys)
            row = rows[0] if rows else {}
            info = dict(title=job["title"], stage=STAGES.get(row.get("stage")),
                        applied=bool(row.get("applied_on") or row.get("stage") not in (None,"saved","ready")))
        attachment = current.get("attachment") if not version else None
        return dict(username=session["username"], personal=profile.get("personal", {}),
                    sections=profile.get("sections", {}), attachment=attachment, version=version,
                    versions=records(uid(), "version"), revision=revision,
                    extra=extra, extra_id=extra_id, job=info)
    if action == "applied":
        if request.form.get("confirmed") != "yes":
            return {"error": "请先确认已在官网提交。"}, 400
        # Never downgrade an interview/offer, or erase an existing submission date or notes.
        with get_db().cursor() as cursor:
            cursor.execute("""INSERT INTO job_tracks (user_id,source,source_job_id,notes)
               VALUES (%s,%s,%s,'') ON DUPLICATE KEY UPDATE id=id""", keys)
        count, _ = run("""UPDATE job_tracks SET stage='applied',applied_on=CURRENT_DATE,
                          resume_label=%s,revision=revision+1 WHERE user_id=%s AND source=%s
                          AND source_job_id=%s AND stage IN ('saved','ready') AND applied_on IS NULL""",
                       (label[:100], *keys), write=True)
        return {"changed": bool(count)}

    question = request.form.get("question", "").strip()
    if not 1 <= len(question) <= 250 or not profile.get("sections"):
        return {"error": "请先保存简历经历，问题最多 250 字。"}, 400
    close_db(None)
    personal = profile.get("personal", {})
    evidence = {k: redact("\n".join(v)[:700], personal)
                for k, v in profile["sections"].items() if k in {"work","projects","internships","skills","strengths"}}
    result = ask('针对岗位回答网申问题。只用简历中的事实，不编造经历、数字或承诺。信息不足时留空。'
                 '中文，最多 250 字，返回 {"draft":"..."}。',
                 {"问题": redact(question, personal), "岗位": job["title"],
                  "要求": redact(job["requirements"][:650], personal), "经历": evidence})
    draft = result.get("draft")
    if not isinstance(draft, str) or not draft.strip():
        return {"error": "暂时无法生成可靠草稿，请手动填写。"}, 503
    return {"draft": draft.strip()[:600]}

