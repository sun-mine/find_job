"""Read-only algorithm feature access."""

from .database import get_db

VISIBLE_JOBS = "closed_at IS NULL AND city_cn <> '' AND job_category = '技术'"

JOB_FIELDS = """source,source_job_id,title,company,city_cn AS city,recruitment_type,
                DATE(first_seen_at) AS added_on,closed_at,skill_tags,requirement_tags"""


def query(sql, args=()):
    with get_db().cursor() as cursor:
        cursor.execute(sql, args)
        return cursor.fetchall()


def jobs_by_keys(pairs):
    if not pairs:
        return []
    keys = [key for pair in pairs for key in pair]
    marks = ",".join(["(%s,%s)"] * len(pairs))
    return query(
        f"""SELECT {JOB_FIELDS},requirements,responsibilities FROM recruitment_jobs
                     WHERE {VISIBLE_JOBS} AND (source,source_job_id) IN ({marks})""",
        keys,
    )
