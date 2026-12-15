from collections import defaultdict

from job_taxonomy import classify_category, classify_recruitment, mainland_locations


CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS recruitment_jobs (
    source VARCHAR(24) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    source_job_id VARCHAR(80) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    company VARCHAR(100) NOT NULL,
    title VARCHAR(350) NOT NULL,
    city VARCHAR(255) NOT NULL,
    published_at DATE NULL,
    source_updated_at DATE NULL,
    apply_url VARCHAR(1024) NOT NULL,
    responsibilities MEDIUMTEXT NOT NULL,
    requirements MEDIUMTEXT NOT NULL,
    first_seen_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP,
    missing_since DATE NULL,
    closed_at TIMESTAMP NULL DEFAULT NULL,
    skill_tags TEXT NULL,
    requirement_tags TEXT NULL,
    last_seen_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    recruitment_type VARCHAR(12) NOT NULL DEFAULT 'unknown',
    job_category VARCHAR(24) NOT NULL DEFAULT '其他',
    city_cn VARCHAR(255) NULL DEFAULT NULL,
    PRIMARY KEY (source, source_job_id),
    KEY ix_first_seen (first_seen_at),
    KEY ix_recruitment_job_filters (recruitment_type, job_category, city_cn(32))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""

METADATA_COLUMNS = {
    "missing_since": "DATE NULL",
    "closed_at": "TIMESTAMP NULL DEFAULT NULL",
    "skill_tags": "TEXT NULL",
    "requirement_tags": "TEXT NULL",
    "recruitment_type": "VARCHAR(12) NOT NULL DEFAULT 'unknown'",
    "job_category": "VARCHAR(24) NOT NULL DEFAULT '其他'",
    "city_cn": "VARCHAR(255) NULL DEFAULT NULL",
}


def ensure_job_schema(connection):
    lock_name = "CONCAT('find-job:', LEFT(SHA2(DATABASE(), 256), 48))"
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT GET_LOCK({lock_name}, 15)")
        if cursor.fetchone()[0] != 1:
            raise RuntimeError("无法获取岗位表迁移锁，请稍后重试。")
        try:
            cursor.execute("""
                SELECT COLUMN_NAME FROM information_schema.COLUMNS
                WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'recruitment_jobs'
            """)
            columns = {row[0] for row in cursor.fetchall()}
            if not columns:
                cursor.execute(CREATE_TABLE)
                return 0

            # Historical rows have no reliable first observation time. Leave them NULL.
            if "first_seen_at" not in columns:
                cursor.execute("""
                    ALTER TABLE recruitment_jobs ADD COLUMN first_seen_at TIMESTAMP NULL DEFAULT NULL,
                    ADD INDEX ix_first_seen (first_seen_at)
                """)
            cursor.execute("SHOW COLUMNS FROM recruitment_jobs LIKE 'first_seen_at'")
            if cursor.fetchone()[4] is None:
                cursor.execute("ALTER TABLE recruitment_jobs MODIFY COLUMN first_seen_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP")

            changes = [f"ADD COLUMN {name} {definition}"
                       for name, definition in METADATA_COLUMNS.items() if name not in columns]
            if changes:
                cursor.execute("ALTER TABLE recruitment_jobs " + ", ".join(changes))
            cursor.execute("SHOW INDEX FROM recruitment_jobs WHERE Key_name = 'ix_recruitment_job_filters'")
            if cursor.fetchone() is None:
                cursor.execute("""
                    ALTER TABLE recruitment_jobs ADD INDEX ix_recruitment_job_filters
                    (recruitment_type, job_category, city_cn(32))
                """)
            return backfill_jobs(connection, cursor)
        finally:
            cursor.execute(f"SELECT RELEASE_LOCK({lock_name})")


def backfill_jobs(connection, cursor):
    updated = 0
    while True:
        cursor.execute("""
            SELECT source, source_job_id, title, city FROM recruitment_jobs
            WHERE city_cn IS NULL ORDER BY source, source_job_id LIMIT 750
        """)
        rows = cursor.fetchall()
        if not rows:
            return updated

        groups = defaultdict(list)
        for source, source_job_id, title, city in rows:
            channel = "unknown" if source == "bytedance" else "social"
            key = (classify_recruitment(title, channel), classify_category(title), mainland_locations(city))
            groups[key].append((source, source_job_id))

        for key, jobs in groups.items():
            placeholders = ", ".join(["(%s, %s)"] * len(jobs))
            identifiers = [identifier for job in jobs for identifier in job]
            cursor.execute(f"""
                UPDATE recruitment_jobs SET recruitment_type = %s, job_category = %s, city_cn = %s
                WHERE city_cn IS NULL AND (source, source_job_id) IN ({placeholders})
            """, (*key, *identifiers))
            updated += cursor.rowcount
        connection.commit()
