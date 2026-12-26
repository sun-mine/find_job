"""简历存储的数据库层。"""
import json

from pymysql.err import IntegrityError

from ..core.database import DatabaseConfigurationError, get_db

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


def ensure_resume_schema():
    from ..career.repository import init_tables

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
                cursor.execute("DELETE FROM career_records WHERE user_id=%s AND (kind IN ('version','practice','plan','autofill') OR kind LIKE 'jd:%%')", (user_id,))
                cursor.execute("DELETE FROM career_digest WHERE user_id=%s", (user_id,))
        connection.commit()
    except IntegrityError as error:
        connection.rollback()
        if version == 0 and error.args[0] == 1062:
            return False
        raise
    return saved
