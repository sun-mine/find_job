"""岗位数据的数据库层。"""
import re

from ..core.database import get_db
from ..matching.rules import ALIASES, terms

VISIBLE_JOBS = "closed_at IS NULL AND city_cn <> '' AND job_category = '技术'"

JOB_FIELDS = """source,source_job_id,title,company,city_cn AS city,recruitment_type,
                DATE(first_seen_at) AS added_on,closed_at,skill_tags,requirement_tags"""


def query(sql, args=()):
    with get_db().cursor() as cursor:
        cursor.execute(sql, args)
        return cursor.fetchall()


def contains(value):
    escaped = value.replace("!", "!!").replace("%", "!%").replace("_", "!_")
    return f"%{escaped}%"


def list_jobs(keyword, company, city, page, page_size, recruitment_type="", category="", added=None, skills=()):
    conditions = [VISIBLE_JOBS]
    params = []
    if added:
        conditions.append("first_seen_at >= %s AND first_seen_at < DATE_ADD(%s, INTERVAL 1 DAY)")
        params.extend((added, added))
    skills = set(skills)
    if keyword:
        tokens = [keyword] if keyword.casefold() in ALIASES else re.split(r"[，,\s]+", keyword)
        for token in tokens:
            if token.casefold() in ALIASES:
                skills.add(ALIASES[token.casefold()])
            elif token:
                conditions.append("(" + " OR ".join(f"{field} LIKE %s ESCAPE '!'" for field in
                                  ("title", "company", "requirements", "responsibilities")) + ")")
                params.extend([contains(token)] * 4)
    for skill in sorted(skills):
        aliases = "|".join(re.escape(k).replace("\\ ", " ") for k, v in ALIASES.items() if v == skill)
        conditions.append("""(FIND_IN_SET(%s, skill_tags) OR (skill_tags IS NULL AND
                            LOWER(CONCAT_WS(' ',title,requirements,responsibilities)) REGEXP %s))""")
        params.extend((skill, f"(^|[^a-z0-9])({aliases})([^a-z0-9]|$)"))
    if company:
        conditions.append("company = %s")
        params.append(company)
    if city:
        conditions.append("city_cn LIKE %s ESCAPE '!'")
        params.append(contains(city))
    if recruitment_type:
        conditions.append("recruitment_type = %s")
        params.append(recruitment_type)
    if category:
        conditions.append("job_category = %s")
        params.append(category)
    where = " WHERE " + " AND ".join(conditions)

    with get_db().cursor() as cursor:
        cursor.execute(f"SELECT COUNT(*) AS count FROM recruitment_jobs{where}", params)
        total = cursor.fetchone()["count"]
        page = min(page, max(1, (total + page_size - 1) // page_size))
        cursor.execute(f"""
            SELECT source, source_job_id, company, title, city_cn AS city, published_at, source_updated_at,
                   recruitment_type, job_category, DATE(first_seen_at) AS added_on, skill_tags,
                   IF(skill_tags IS NULL, CONCAT_WS(' ',title,requirements,responsibilities), NULL) AS unindexed
            FROM recruitment_jobs{where}
            ORDER BY (first_seen_at >= CURRENT_DATE) IS TRUE DESC, (recruitment_type = 'intern') DESC,
                     COALESCE(published_at, source_updated_at) DESC,
                     last_seen_at DESC, source ASC, source_job_id ASC
            LIMIT %s OFFSET %s
        """, [*params, page_size, (page - 1) * page_size])
        rows = cursor.fetchall()
        for row in rows:
            tags = row.pop("skill_tags")
            raw = row.pop("unindexed")
            found = terms(raw) if tags is None else set(filter(None, tags.split(",")))
            row["skills"] = sorted(found, key=lambda tag: (tag not in skills, tag))
        return rows, total, page


def daily_jobs():
    with get_db().cursor() as cursor:
        cursor.execute(f"""
            SELECT DATE(first_seen_at) AS day, COUNT(*) AS total
            FROM recruitment_jobs WHERE {VISIBLE_JOBS}
            AND first_seen_at >= CURRENT_DATE - INTERVAL 6 DAY
            GROUP BY DATE(first_seen_at)
        """)
        return {row["day"]: row["total"] for row in cursor.fetchall()}


def get_companies():
    with get_db().cursor() as cursor:
        cursor.execute(f"SELECT DISTINCT company FROM recruitment_jobs WHERE {VISIBLE_JOBS} AND company <> '' ORDER BY company")
        return [row["company"] for row in cursor.fetchall()]


def get_job(source, source_job_id):
    with get_db().cursor() as cursor:
        cursor.execute(f"""
            SELECT source, source_job_id, company, title, city_cn AS city, published_at, source_updated_at,
                   responsibilities, requirements, apply_url, recruitment_type, job_category
            FROM recruitment_jobs
            WHERE source = %s AND source_job_id = %s AND {VISIBLE_JOBS}
        """, (source, source_job_id))
        return cursor.fetchone()


def job_rows(day=None):
    sql = f"SELECT {JOB_FIELDS} FROM recruitment_jobs WHERE {VISIBLE_JOBS}"
    args = []
    if day:
        sql += " AND first_seen_at >= %s AND first_seen_at < DATE_ADD(%s, INTERVAL 1 DAY)"
        args = [day, day]
    sql += " ORDER BY first_seen_at DESC, COALESCE(published_at,source_updated_at) DESC, source,source_job_id"
    return query(sql, args)


def jobs_by_keys(pairs):
    if not pairs:
        return []
    keys = [key for pair in pairs for key in pair]
    marks = ",".join(["(%s,%s)"] * len(pairs))
    return query(f"""SELECT {JOB_FIELDS},requirements,responsibilities FROM recruitment_jobs
                     WHERE {VISIBLE_JOBS} AND (source,source_job_id) IN ({marks})""", keys)


def market_rows():
    return query("""SELECT company,title,city_cn,recruitment_type,requirement_tags,
                    LEFT(requirements,800) AS requirements,DATE(first_seen_at) AS added,
                    DATE(closed_at) AS closed FROM recruitment_jobs WHERE city_cn<>'' AND job_category='技术'""")


def refresh_skills():
    count = 0
    while True:
        rows = query(f"""SELECT source,source_job_id,title,requirements,responsibilities,last_seen_at
                         FROM recruitment_jobs WHERE {VISIBLE_JOBS} AND skill_tags IS NULL LIMIT 250""")
        if not rows:
            return count
        updates = []
        for row in rows:
            required = terms(row["requirements"])
            skills = required | terms(row["title"]) | terms(row["responsibilities"])
            updates.append((",".join(sorted(skills)), ",".join(sorted(required)),
                            row["source"], row["source_job_id"], row["last_seen_at"]))
        with get_db().cursor() as cursor:
            cursor.executemany("""UPDATE recruitment_jobs SET skill_tags=%s,requirement_tags=%s
                WHERE source=%s AND source_job_id=%s AND last_seen_at=%s AND skill_tags IS NULL""", updates)
            cursor.execute("SHOW COLUMNS FROM recruitment_jobs LIKE 'search_hash'")
            if cursor.fetchone():
                from ..catalog import refresh_terms
                refresh_terms(cursor, [(r["source"],r["source_job_id"]) for r in rows])
        get_db().commit()
        count += len(rows)
