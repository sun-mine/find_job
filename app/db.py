import pymysql
from flask import current_app, g
from pymysql.cursors import DictCursor


class DatabaseConfigurationError(Exception):
    pass


VISIBLE_JOBS = "city_cn <> '' AND job_category = '技术'"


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


def contains(value):
    escaped = value.replace("!", "!!").replace("%", "!%").replace("_", "!_")
    return f"%{escaped}%"


def list_jobs(keyword, company, city, page, page_size, recruitment_type="", category=""):
    conditions = [VISIBLE_JOBS]
    params = []
    if keyword:
        pattern = contains(keyword)
        conditions.append("(title LIKE %s ESCAPE '!' OR company LIKE %s ESCAPE '!')")
        params.extend((pattern, pattern))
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
                   recruitment_type, job_category
            FROM recruitment_jobs{where}
            ORDER BY (recruitment_type = 'intern') DESC,
                     COALESCE(published_at, source_updated_at) DESC,
                     last_seen_at DESC, source ASC, source_job_id ASC
            LIMIT %s OFFSET %s
        """, [*params, page_size, (page - 1) * page_size])
        return cursor.fetchall(), total, page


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
