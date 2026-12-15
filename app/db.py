import json
import re

from .match_rules import ALIASES, terms

import pymysql
from flask import current_app, g
from pymysql.cursors import DictCursor
from pymysql.err import IntegrityError, ProgrammingError


class DatabaseConfigurationError(Exception):
    pass


VISIBLE_JOBS = "closed_at IS NULL AND city_cn <> '' AND job_category = '技术'"

CREATE_USER_SUPERADMINS = """
CREATE TABLE IF NOT EXISTS user_superadmins (
    user_id BIGINT UNSIGNED NOT NULL,
    PRIMARY KEY (user_id),
    CONSTRAINT fk_superadmin_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""

CREATE_USER_RESUMES = """
CREATE TABLE IF NOT EXISTS user_resumes (
    user_id BIGINT UNSIGNED NOT NULL,
    profile JSON NOT NULL,
    version INT UNSIGNED NOT NULL DEFAULT 1,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id),
    CONSTRAINT fk_user_resumes_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""


def get_db():
    if "mysql" not in g:
        config = current_app.config
        if not config["MYSQL_DATABASE"] or not config["MYSQL_USER"]:
            raise DatabaseConfigurationError()
        g.mysql = pymysql.connect(
            host=config["MYSQL_HOST"],
            port=config["MYSQL_PORT"],
            database=config["MYSQL_DATABASE"],
            user=config["MYSQL_USER"],
            password=config["MYSQL_PASSWORD"],
            init_command="SET time_zone = '+08:00'",
            charset="utf8mb4",
            cursorclass=DictCursor,
            connect_timeout=5,
            read_timeout=10,
            write_timeout=10,
        )
    return g.mysql


def close_db(_error):
    connection = g.pop("mysql", None)
    if connection is not None:
        connection.close()


def create_account(username, password_hash, *, superadmin=False):
    connection = get_db()
    with connection.cursor() as cursor:
        if superadmin:
            cursor.execute(CREATE_USER_SUPERADMINS)
        cursor.execute("INSERT INTO users (username, password_hs) VALUES (%s, %s)", (username, password_hash))
        user_id = cursor.lastrowid
        if superadmin:
            cursor.execute("INSERT INTO user_superadmins (user_id) VALUES (%s)", (user_id,))
    connection.commit()
    return user_id


def is_superadmin(user_id):
    try:
        with get_db().cursor() as cursor:
            cursor.execute("SELECT 1 FROM user_superadmins WHERE user_id = %s", (user_id,))
            return cursor.fetchone() is not None
    except ProgrammingError as error:
        if error.args[0] == 1146:
            return False
        raise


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


def ensure_resume_schema():
    from .career_data import init_tables
    init_tables()
    connection = get_db()
    with connection.cursor() as cursor:
        cursor.execute(CREATE_USER_RESUMES)
    connection.commit()


def lock_resume(user_id):
    # Also serialize uploads for accounts that have no resume row yet.
    with get_db().cursor() as cursor:
        cursor.execute("SELECT id FROM users WHERE id = %s FOR UPDATE", (user_id,))
        if not cursor.fetchone():
            raise DatabaseConfigurationError()
    return get_resume(user_id)


def get_resume(user_id):
    with get_db().cursor() as cursor:
        cursor.execute("SELECT profile, version FROM user_resumes WHERE user_id = %s", (user_id,))
        row = cursor.fetchone()
    return (json.loads(row["profile"]), row["version"]) if row else ({}, 0)


def save_resume(user_id, version, profile):
    payload = json.dumps(profile, ensure_ascii=False)
    connection = get_db()
    try:
        with connection.cursor() as cursor:
            if version == 0:
                cursor.execute("INSERT INTO user_resumes (user_id, profile) VALUES (%s, %s)", (user_id, payload))
            else:
                cursor.execute("""
                    UPDATE user_resumes SET profile = %s, version = version + 1
                    WHERE user_id = %s AND version = %s
                """, (payload, user_id, version))
            saved = cursor.rowcount == 1
            if saved and not profile:
                cursor.execute("DELETE FROM career_records WHERE user_id=%s AND kind IN ('version','practice','plan','autofill')", (user_id,))
                cursor.execute("DELETE FROM career_digest WHERE user_id=%s", (user_id,))
        connection.commit()
    except IntegrityError as error:
        connection.rollback()
        if version == 0 and error.args[0] == 1062:
            return False
        raise
    return saved
