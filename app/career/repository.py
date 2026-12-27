"""求职工作台数据的数据库层。"""
import json

from ..core.database import get_db
from ..portal.repository import JOB_FIELDS

SCHEMAS = [
    """CREATE TABLE IF NOT EXISTS job_tracks (
        id BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
        user_id BIGINT UNSIGNED NOT NULL, source VARCHAR(24) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
        source_job_id VARCHAR(80) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
        stage VARCHAR(16) NOT NULL DEFAULT 'saved', applied_on DATE, next_at DATETIME,
        notes TEXT NOT NULL, resume_label VARCHAR(100) NOT NULL DEFAULT '',
        revision INT UNSIGNED NOT NULL DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        UNIQUE KEY uq_job_track(user_id,source,source_job_id),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS career_preferences (
        user_id BIGINT UNSIGNED PRIMARY KEY, settings JSON NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS career_records (
        id BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
        user_id BIGINT UNSIGNED NOT NULL, kind VARCHAR(24) NOT NULL,
        label VARCHAR(160) NOT NULL, payload JSON NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        KEY ix_records(user_id,kind,id),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS career_digest (
        user_id BIGINT UNSIGNED NOT NULL, day DATE NOT NULL, jobs JSON NOT NULL,
        is_read BOOLEAN DEFAULT FALSE,
        PRIMARY KEY (user_id,day), FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
]


def run(sql, args=(), *, write=False):
    db = get_db()
    with db.cursor() as c:
        c.execute(sql, args)
        if not write:
            return c.fetchall()
        result = c.rowcount, c.lastrowid
    db.commit()
    return result


def init_tables():
    from ..recommend.schema import SCHEMAS as recommendation_tables
    for sql in SCHEMAS + recommendation_tables:
        run(sql, write=True)


def prefs(uid):
    rows = run("SELECT settings FROM career_preferences WHERE user_id=%s", (uid,))
    if not rows:
        return {}
    return json.loads(rows[0]["settings"])


def record(uid, kind, label, data):
    return run("INSERT INTO career_records (user_id,kind,label,payload) VALUES (%s,%s,%s,%s)",
               (uid, kind, label[:160], json.dumps(data, ensure_ascii=False)), write=True)[1]


def records(uid, kind, *, detail=False, item=None):
    cols = "id,label,DATE_FORMAT(created_at,'%%Y-%%m-%%d %%H:%%i') AS created"
    if detail:
        cols += ",payload"
    rows = run(f"SELECT {cols} FROM career_records WHERE user_id=%s AND kind=%s"
               + (" AND id=%s" if item is not None else "") + " ORDER BY id DESC",
               (uid, kind, item) if item is not None else (uid, kind))
    if detail:
        for row in rows:
            row["payload"] = json.loads(row["payload"])
    return rows


def tracks(uid, ids=None):
    args = [uid]
    extra = ""
    if ids:
        args += ids
        extra = " AND t.id IN (" + ",".join(["%s"] * len(ids)) + ")"
    query = f"""SELECT {JOB_FIELDS},t.id,t.stage,t.applied_on,t.next_at,t.resume_label,t.notes,t.revision,t.created_at
        {',requirements,responsibilities' if ids else ''}
        FROM job_tracks t JOIN recruitment_jobs j USING(source,source_job_id)
        WHERE t.user_id=%s {extra} ORDER BY t.updated_at DESC,t.id DESC"""
    return run(query, args)
