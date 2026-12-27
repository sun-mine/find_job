"""MySQL 8.0. Keep identity columns binary, as in recruitment_jobs."""

REF = """source VARCHAR(24) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
         source_job_id VARCHAR(80) CHARACTER SET ascii COLLATE ascii_bin NOT NULL"""
USER = """user_id BIGINT UNSIGNED NOT NULL,
          FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE"""
SCHEMAS = [
    f"""CREATE TABLE IF NOT EXISTS rec_docs (
        id INT UNSIGNED PRIMARY KEY, {REF},
        title VARCHAR(350), company VARCHAR(100), city VARCHAR(255), kind VARCHAR(12),
        pub CHAR(10), deadline CHAR(10), closed BOOLEAN, body LONGTEXT, tags TEXT,
        cluster INT UNSIGNED, fingerprint CHAR(64), skills TEXT,
        UNIQUE KEY(source,source_job_id), KEY(cluster), KEY(closed,pub)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS rec_terms (
        token VARCHAR(80) COLLATE utf8mb4_bin NOT NULL, id INT UNSIGNED NOT NULL,
        bm25 FLOAT NOT NULL, semantic TINYINT NOT NULL,
        PRIMARY KEY(token,id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    f"""CREATE TABLE IF NOT EXISTS rec_changes (
        seq BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT, {REF},
        stamp VARCHAR(32), kind VARCHAR(24), body LONGTEXT,
        KEY(source,source_job_id,seq), KEY(stamp)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    f"""CREATE TABLE IF NOT EXISTS rec_results (
        request_id CHAR(32) CHARACTER SET ascii NOT NULL, pos TINYINT UNSIGNED NOT NULL,
        {USER}, {REF}, scene VARCHAR(12), model_id BIGINT UNSIGNED,
        features JSON NOT NULL, context_tags JSON NOT NULL, item_tags JSON NOT NULL,
        sent_at DATETIME(6) DEFAULT CURRENT_TIMESTAMP(6),
        seen_at DATETIME(6), clicked_at DATETIME(6),
        PRIMARY KEY(request_id,pos), KEY(user_id,source,source_job_id,seen_at),
        KEY(user_id,clicked_at), KEY(seen_at), KEY(sent_at)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    f"""CREATE TABLE IF NOT EXISTS rec_actions (
        id BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT, {USER}, {REF},
        action VARCHAR(16) NOT NULL, request_id CHAR(32) CHARACTER SET ascii,
        created_at DATETIME(6) DEFAULT CURRENT_TIMESTAMP(6),
        KEY(user_id,created_at), KEY(request_id,user_id,source,source_job_id), KEY(created_at)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS rec_models (
        id BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP, metrics JSON NOT NULL,
        artifact JSON NOT NULL, active TINYINT DEFAULT NULL UNIQUE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
]
