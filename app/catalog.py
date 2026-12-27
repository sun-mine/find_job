"""Atomic MySQL search catalogue. All text in this index is public JD data."""

import re, json, math, hashlib, unicodedata
from pathlib import Path
from datetime import date, timedelta, timezone
from collections import defaultdict
from functools import lru_cache
from urllib.parse import urlsplit, parse_qsl, urlencode
from .matching.rules import ALIASES
from .portal.repository import query
from .core.database import get_db

CN = timezone(timedelta(hours=8))


@lru_cache(maxsize=1)
def vectors():
    return json.loads(
        Path(__file__).with_name("skill_vectors.json").read_text(encoding="utf8")
    )


def norm(t):
    return unicodedata.normalize("NFKC", t or "").lower().strip()


def tokens(t):
    for x in re.findall(r"[a-z][a-z0-9+#]*(?:\.[a-z]+)?|[0-9]+|[一-鿿]+", norm(t)):
        if "一" <= x[0] <= "鿿":
            for i in range(len(x) - 1):
                yield x[i : i + 2]
        else:
            yield ALIASES.get(x, x).lower().replace(" ", "")


@lru_cache(maxsize=1)
def patt():
    return re.compile(
        "(?<![a-z0-9])(?:"
        + "|".join(
            map(
                re.escape,
                sorted(set(vectors()) | set(ALIASES), key=lambda x: (-len(x), x)),
            )
        )
        + ")(?![a-z0-9])"
    )


def concepts(t):
    return {
        ALIASES.get(x, x).lower()
        for x in patt().findall(norm(t))
        if ALIASES.get(x, x).lower() in vectors()
    }


def links(url):
    u = urlsplit(url)
    params = sorted(
        (k, v)
        for k, v in parse_qsl(u.query)
        if not k.startswith("utm_") and k not in ["ref", "from", "spm"]
    )
    return (
        (
            u.netloc.lower()
            + u.path.rstrip("/")
            + "?"
            + urlencode(params)
            + "#"
            + u.fragment
        )
        if u.netloc and (u.path.strip("/") or params or u.fragment)
        else ""
    )


def deadline(t):
    m = re.search(
        r"(?:投递截止|报名截止|截止时间|截止日期|申请截止)[日时间期为至 :：]*?(20\d{2})[年./-](\d{1,2})[月./-](\d{1,2})",
        t,
    )
    if m:
        try:
            return date(*map(int, m.groups())).isoformat()
        except ValueError:
            pass
    return ""


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def similar_features(a, b):
    if not a or not b:
        return False
    # Mean pooling of skill vectors, computed only for plausible duplicate pairs.
    from .discovery import neighbors

    def dot(x, y):
        return sum(neighbors(i)[j] for i in x for j in y)

    return dot(a, b) / max(1e-8, math.sqrt(dot(a, a) * dot(b, b))) >= 0.94


def term(word):
    # Keep short tokens (Go, AI, Chinese bigrams) and punctuation (C++, C#)
    # intact under InnoDB's default word parser, length limits and stoplist.
    encoded = word.encode().hex()
    return "fj" + (encoded if len(encoded) <= 76 else "x" + digest(word))


# Project existing job fields under the names consumed by ranking and alerts.
FIELDS = """d.search_id AS id,d.source,d.source_job_id AS job,d.title,d.company,
    d.city_cn AS city,d.recruitment_type AS kind,
    d.search_deadline AS deadline,d.closed_at IS NOT NULL AS closed,
    CONCAT_WS(CHAR(10),d.responsibilities,d.requirements) AS body,
    COALESCE(d.search_tags,'') AS tags,COALESCE(d.search_cluster,d.search_id) AS cluster"""
ELIGIBLE = "d.job_category='技术' AND d.city_cn<>''"
ACTIVE = ELIGIBLE + " AND d.closed_at IS NULL"
COLUMNS = {
    "search_id": "INT UNSIGNED NOT NULL AUTO_INCREMENT UNIQUE",
    "search_cluster": "INT UNSIGNED NULL",
    "search_deadline": "VARCHAR(10) NOT NULL DEFAULT ''",
    "search_tags": "TEXT",
    "search_active": "BOOLEAN NOT NULL DEFAULT 0",
    "search_hash": "CHAR(64) CHARACTER SET ascii",
    "ft_heading": "TEXT",
    "ft_skills": "MEDIUMTEXT",
    "ft_content": "MEDIUMTEXT",
}
SCHEMA = {
    "postings": """token VARCHAR(128), id INT, weight TINYINT, PRIMARY KEY(token,id)""",
    "events": """seq BIGINT AUTO_INCREMENT PRIMARY KEY, source VARCHAR(24), job VARCHAR(80),
        stamp VARCHAR(40), kind VARCHAR(32), body MEDIUMTEXT, INDEX(source,job,seq)""",
}


def ensure_schema(db):
    columns = {r["Field"] for r in query("SHOW COLUMNS FROM recruitment_jobs")}
    changes = [
        f"ADD COLUMN {name} {kind}"
        for name, kind in COLUMNS.items()
        if name not in columns
    ]
    if changes:
        db.execute("ALTER TABLE recruitment_jobs " + ", ".join(changes))
    indexes = {r["Key_name"] for r in query("SHOW INDEX FROM recruitment_jobs")}
    for col in ("ft_heading", "ft_skills", "ft_content", "search_cluster"):
        if col not in indexes:
            kind = "FULLTEXT" if col.startswith("ft_") else "INDEX"
            db.execute(f"ALTER TABLE recruitment_jobs ADD {kind} {col} ({col})")
    for name, columns in SCHEMA.items():
        db.execute(
            f"CREATE TABLE IF NOT EXISTS search_{name} ({columns}) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin"
        )
    # Capture OLD in the same transaction as the crawler, including rapid reopenings.
    if not query("""SELECT 1 FROM information_schema.triggers
        WHERE trigger_schema=DATABASE() AND trigger_name='job_search_history'"""):
        db.execute("""CREATE TRIGGER job_search_history AFTER UPDATE ON recruitment_jobs
        FOR EACH ROW BEGIN
          IF OLD.job_category='技术' AND OLD.city_cn<>'' AND (
              (OLD.closed_at IS NULL) <> (NEW.closed_at IS NULL)
              OR BINARY OLD.title <> BINARY NEW.title
              OR NOT (BINARY OLD.city_cn <=> BINARY NEW.city_cn)
              OR OLD.recruitment_type <> NEW.recruitment_type
              OR BINARY OLD.responsibilities <> BINARY NEW.responsibilities
              OR BINARY OLD.requirements <> BINARY NEW.requirements
          ) THEN
            INSERT INTO search_events(source,job,stamp,kind,body)
            VALUES(OLD.source,OLD.source_job_id,
              DATE_FORMAT(UTC_TIMESTAMP(6)+INTERVAL 8 HOUR,'%Y-%m-%dT%H:%i:%s.%f+08:00'),
              CASE WHEN OLD.closed_at IS NULL AND NEW.closed_at IS NOT NULL THEN '下线'
                   WHEN OLD.closed_at IS NOT NULL AND NEW.closed_at IS NULL THEN '重开'
                   ELSE '职责变更' END,
              CONCAT_WS(CHAR(10),OLD.responsibilities,OLD.requirements));
          END IF;
        END""")


def encoded(text):
    return " ".join(map(term, tokens(text)))


def indexed_values(r):
    body = r["responsibilities"] + "\n" + r["requirements"]
    title = r["title"]
    skills = r["skill_tags"] or ""
    active = not r["closed_at"]
    signature = digest(
        json.dumps([title, r["company"], skills, body, active], ensure_ascii=False)
    )
    if r["search_hash"] == signature:
        return None
    return (
        encoded(title + " " + r["company"]) if active else None,
        encoded(skills) if active else None,
        encoded(body[:4500]) if active else None,
        deadline(body),
        ",".join(sorted(concepts(title) | concepts(body[:4000]))),
        signature,
        r["search_id"],
        r["search_hash"],
    )


WRITE_TERMS = """UPDATE recruitment_jobs SET ft_heading=%s,ft_skills=%s,ft_content=%s,
    search_deadline=%s,search_tags=%s,search_hash=%s WHERE search_id=%s AND search_hash <=> %s"""


def refresh_terms(cursor, pairs):
    """Update changed terms in the same transaction as a batch of job writes."""
    if not pairs:
        return
    marks = ",".join(["(%s,%s)"] * len(pairs))
    cursor.execute(
        f"""SELECT search_id,search_hash,title,company,skill_tags,
        responsibilities,requirements,closed_at FROM recruitment_jobs d
        WHERE {ELIGIBLE} AND (source,source_job_id) IN ({marks})""",
        [v for pair in pairs for v in pair],
    )
    cursor.executemany(
        WRITE_TERMS,
        [values for r in cursor.fetchall() if (values := indexed_values(r))],
    )


def build(rows, db):
    previous = {
        r["source"]: r["n"]
        for r in query(
            "SELECT source,COUNT(*) n FROM recruitment_jobs WHERE search_active=1 GROUP BY source"
        )
    }
    counts = defaultdict(int)
    postings = []
    groups = []
    updates = []
    buckets = defaultdict(list)
    urls = {}
    for r in rows:
        i = r["search_id"]
        s, t, c, city, k = [
            r[x] or ""
            for x in (
                "source",
                "title",
                "company",
                "city_cn",
                "recruitment_type",
            )
        ]
        body = r["responsibilities"] + "\n" + r["requirements"]
        closed = bool(r["closed_at"])
        values = indexed_values(r)
        if values:
            updates.append(values)
        url = links(r["apply_url"])
        ts = concepts(t)
        bs = concepts(body[:4000])
        key = (c, city, k)
        group = urls.get((key, url), i) if url else i
        if not closed:
            clean = re.sub(r"[\W_]+", "", norm(t))
            sh = set(tokens(body[:2500]))
            bucket = buckets[(key, clean[:4])]
            for src, g, title, other, co in bucket:
                if s == src or len(sh) < 10:
                    continue
                overlap = len(sh & other) / max(1, len(sh | other))
                if (clean == title and overlap >= 0.87) or (
                    overlap >= 0.8
                    and similar_features(bs, co)
                    and (clean in title or title in clean)
                ):
                    group = g
                    break
            bucket.append((s, group, clean, sh, bs))
            if url:
                urls[key, url] = group
            counts[s] += 1
            postings.extend((w, i, 2 if w in ts else 1) for w in ts | bs)
        if group != r["search_cluster"] or (not closed) != bool(r["search_active"]):
            groups.append((group, not closed, i))
    if previous and not counts:
        raise RuntimeError("Empty index rejected, keeping previous index")
    for source, n in previous.items():
        if n >= 20 and counts[source] < n * 0.7:
            print("WARNING active jobs dropped", source, n, counts[source])
    db.executemany(WRITE_TERMS, updates)
    db.executemany(
        "UPDATE recruitment_jobs SET search_cluster=%s,search_active=%s WHERE search_id=%s",
        groups,
    )
    db.execute("""UPDATE recruitment_jobs SET search_active=0,search_cluster=NULL
        WHERE search_cluster IS NOT NULL AND (job_category<>'技术' OR COALESCE(city_cn,'')='')""")
    db.execute("DELETE FROM search_postings")
    db.executemany(
        "INSERT INTO search_postings(token,id,weight) VALUES (%s,%s,%s)", postings
    )
    get_db().commit()
    db.execute("ANALYZE TABLE recruitment_jobs,search_postings")
    for row in query("""SELECT source,count(*) AS n,
           SUM(TRIM(responsibilities)='' AND TRIM(requirements)='') AS blank,
           SUM(apply_url='') AS missing_url FROM recruitment_jobs WHERE search_active=1 GROUP BY source"""):
        print("quality", row)


def import_history(path, cursor):
    """One-time read-only import of pre-MySQL history, before the crawler starts."""
    from contextlib import closing
    import sqlite3

    if query("SELECT 1 FROM search_events LIMIT 1"):
        raise ValueError("Only import history into an empty history table")
    with closing(
        sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    ) as old:
        events = old.execute(
            "SELECT seq,source,job,stamp,kind,body FROM events ORDER BY seq"
        )
        while batch := events.fetchmany(100):
            cursor.executemany(
                """INSERT INTO search_events(seq,source,job,stamp,kind,body)
                VALUES (%s,%s,%s,%s,%s,%s)""",
                batch,
            )


def rebuild(legacy=None):
    def batches():
        offset = 0
        while True:
            rows = query(
                """SELECT search_id,search_cluster,search_active,search_hash,source,source_job_id,company,title,city_cn,recruitment_type,closed_at,
     requirements,responsibilities,apply_url,skill_tags FROM recruitment_jobs WHERE job_category='技术' AND city_cn<>''
     ORDER BY source,source_job_id LIMIT 400 OFFSET %s""",
                (offset,),
            )
            if not rows:
                return
            yield from rows
            offset += len(rows)

    connection = get_db()
    with connection.cursor() as db:
        db.execute("SELECT GET_LOCK(CONCAT('fj:',LEFT(DATABASE(),60)),0) AS acquired")
        if not db.fetchone()["acquired"]:
            raise RuntimeError("Search rebuild already running")
        try:
            ensure_schema(db)
            if legacy:
                import_history(legacy, db)
            build(batches(), db)
        finally:
            if not connection.open:
                raise RuntimeError("Lost database connection while updating search")
            connection.rollback()
            db.execute("SELECT RELEASE_LOCK(CONCAT('fj:',LEFT(DATABASE(),60)))")


if __name__ == "__main__":
    from app import create_app

    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--import-history")
    args = parser.parse_args()
    with create_app({"MYSQL_READ_TIMEOUT": 300}).app_context():
        rebuild(args.import_history)
