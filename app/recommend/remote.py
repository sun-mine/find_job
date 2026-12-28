"""Versioned rank batches. A reply never contains an impression receipt."""
from hashlib import sha256
import json
from flask import current_app
from ..career.repository import prefs
from ..core.bridge import ServiceError, invoke
from ..core.database import close_db, get_db
from ..portal.repository import query, VISIBLE_JOBS
from ..resumes.repository import get_resume
from .pipeline import compute, deliver, recommendation_options, recommend_for


def versions(user):
    row = query("""SELECT
        COALESCE((SELECT version FROM user_resumes WHERE user_id=%s),0) AS resume,
        (SELECT settings FROM career_preferences WHERE user_id=%s) AS settings,
        (SELECT MAX(id) FROM rec_actions WHERE user_id=%s) AS behavior,
        (SELECT COALESCE(SUM(revision),0) FROM job_tracks WHERE user_id=%s) AS tracks,
        (SELECT MAX(seq) FROM search_events) AS catalog,
        (SELECT id FROM rec_models WHERE active=1) AS model""", (user, user, user, user))[0]
    # MySQL may promote COALESCE(unsigned BIGINT,0) to DECIMAL.
    version = sha256(json.dumps(row, sort_keys=True, default=int).encode()).hexdigest()
    return version, row["model"]


def calculate(user, version):
    current, model = versions(user)
    if current != version:
        return None
    profile, _ = get_resume(user)
    profile.pop("attachment", None)
    opts = recommendation_options(profile, prefs(user))
    batch = compute(user, profile, opts, "recommend")
    return dict(user=user, version=version, batch=batch,
                cacheable=batch["pipeline"]["model_id"] == model)


def warm(user):
    """Schedule a bounded cache fill, never a feedback event."""
    from pymysql import MySQLError
    try:
        version, _ = versions(user)
        close_db(None)
        invoke("recommendations/warm", dict(user=user, version=version), timeout=0.35)
    except (ServiceError, MySQLError):
        current_app.logger.info("Warmup skipped")


def still_visible(keys):
    if not keys:
        return True
    marks = ",".join(["(%s,%s)"] * len(keys))
    count, = query(f"""SELECT COUNT(*) AS n FROM recruitment_jobs WHERE {VISIBLE_JOBS}
        AND (source,source_job_id) IN ({marks})""", [part for pair in keys for part in pair])
    return count["n"] == len(keys)


def recommended(user):
    try:
        version, _ = versions(user)
        # End the read snapshot before the HTTP hop. Reuse this request's connection
        # for the second version check instead of paying for a second MySQL login.
        get_db().rollback()
        response = invoke("recommendations", dict(user=user, version=version), timeout=8)
        if (response["user"] != user or response["version"] != version
                or versions(user)[0] != version):
            raise ServiceError(409)
        batch = response["batch"]
        rows = batch["rows"]
        keys = [(r["detail"]["source"], r["detail"]["source_job_id"]) for r in rows]
        if len(rows) > 10 or not still_visible(keys):
            raise ServiceError(409)
        cache = response["cache"]
    except (ServiceError, KeyError, TypeError, ValueError) as e:
        current_app.logger.warning("Recommendation fallback (%s, status=%s)", type(e).__name__, getattr(e,"status","-"))
        close_db(None)
        profile, _ = get_resume(user)
        profile.pop("attachment", None)
        result = recommend_for(user, profile, prefs(user))
        result["cache"] = "fallback"
        return result
    # Never retry after issue() has begun.
    return dict(deliver(user, "recommend", batch), cache=cache)
