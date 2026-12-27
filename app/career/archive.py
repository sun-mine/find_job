"""Freeze the JD and application resume together in the track transaction."""

import json
from .repository import run, records
from ..recommend.feedback import action
from ..core.database import get_db
from ..resumes.repository import get_resume


def freeze(user, track, version=None):
    rows = run(
        """SELECT t.id,t.resume_label,j.source,j.source_job_id,j.company,j.title,j.city_cn AS city,
 j.requirements,j.responsibilities,j.apply_url,j.closed_at FROM job_tracks t JOIN recruitment_jobs j
 USING(source,source_job_id) WHERE t.user_id=%s AND t.id=%s FOR UPDATE""",
        (user, track),
    )
    if not rows:
        return
    job = rows[0]
    kind = "jd:" + str(track)
    if records(user, kind):
        return
    label = job.pop("resume_label")
    profile, revision = get_resume(user)
    if version is None and label and label != "当前简历":
        matches = [v for v in records(user, "version") if v["label"] == label]
        version = matches[0]["id"] if len(matches) == 1 else -1
    if version:
        v = records(user, "version", detail=True, item=version)
        profile = v[0]["payload"] if v else {}
        revision = None
    profile.pop("attachment", None)
    payload = {
        "job": job,
        "resume": profile,
        "version_id": version or 0,
        "revision": revision,
    }
    with get_db().cursor() as c:
        c.execute(
            "INSERT INTO career_records(user_id,kind,label,payload) VALUES(%s,%s,%s,%s)",
            (
                user,
                kind,
                label or "当前简历",
                json.dumps(payload, default=str, ensure_ascii=False),
            ),
        )


def update(
    user, track, sql, args, *, remove=False, applied=False, ref=None, version=None
):
    db = get_db()
    try:
        with db.cursor() as c:
            lookup = "SELECT source,source_job_id,stage,applied_on FROM job_tracks WHERE user_id=%s AND id=%s FOR UPDATE"
            if ref:
                c.execute(
                    "SELECT id FROM job_tracks WHERE user_id=%s AND source=%s AND source_job_id=%s FOR UPDATE",
                    ref,
                )
                found = c.fetchone()
                if found:
                    track = found["id"]
            c.execute(lookup, (user, track))
            before = c.fetchone()
            count = c.execute(sql, args)
            if count and before:
                changes = []
                if remove:
                    changes.append("removed")
                else:
                    c.execute(lookup, (user, track))
                    after = c.fetchone()
                    if (
                        applied
                        and not before["applied_on"]
                        and before["stage"] in {"saved", "ready", "withdrawn"}
                    ):
                        changes.append("applied")
                    if before["stage"] != after["stage"] and after["stage"] in {
                        "interview",
                        "withdrawn",
                        "offer",
                    }:
                        changes.append(after["stage"])
                for name in changes:
                    action(c, user, before["source"], before["source_job_id"], name)
            if count and remove:
                c.execute(
                    "DELETE FROM career_records WHERE user_id=%s AND kind=%s",
                    (user, "jd:" + str(track)),
                )
            if count and applied:
                freeze(user, track, version)
        db.commit()
        return count
    except Exception:
        db.rollback()
        raise
