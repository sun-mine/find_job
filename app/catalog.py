"""Atomic local search catalogue. All text in this index is public JD data."""

import re, json, math, os, sqlite3, hashlib, unicodedata
from pathlib import Path
from datetime import date, datetime, timedelta, timezone
from collections import defaultdict
from functools import lru_cache
from urllib.parse import urlsplit, parse_qsl, urlencode
from .matching.rules import ALIASES
from .portal.repository import query

ROOT = Path(os.getenv("JOB_INDEX_DIR", "/srv/index"))
INDEX = ROOT / "jobs.sqlite"
CN = timezone(timedelta(hours=8))


@lru_cache(maxsize=1)
def vectors():
    return json.loads(Path(__file__).with_name("skill_vectors.json").read_text())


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


def build(rows, file):
    db = sqlite3.connect(file)
    db.executescript("""
 PRAGMA journal_mode=OFF;
 PRAGMA temp_store=FILE;
 CREATE TABLE docs(id INTEGER PRIMARY KEY,source,job,title,company,city,kind,pub,deadline,closed,body,tags,cluster,link,fingerprint, UNIQUE(source,job));
 CREATE VIRTUAL TABLE words USING fts5(title,skills,body, tokenize='unicode61');
 CREATE TABLE postings(token TEXT,id INTEGER,weight REAL);
 CREATE TABLE events(seq INTEGER PRIMARY KEY,source,job,stamp,kind,body);
 CREATE INDEX history ON events(source,job,seq);
 """)
    old = {}
    if INDEX.is_file() and Path(file).parent == ROOT:
        db.execute("ATTACH DATABASE ? AS prev", (str(INDEX),))
        db.execute("INSERT INTO events SELECT * FROM prev.events")
        old = {
            (s, j): (h, c, b)
            for s, j, h, c, b in db.execute(
                "SELECT source,job,fingerprint,closed,body FROM prev.docs"
            )
        }
    stamp = datetime.now(CN).isoformat(timespec="seconds")
    buckets = defaultdict(list)
    urls = {}
    for i, r in enumerate(rows, 1):
        s, j, t, c, city, k = [
            r[x] or ""
            for x in (
                "source",
                "source_job_id",
                "title",
                "company",
                "city_cn",
                "recruitment_type",
            )
        ]
        body = r["responsibilities"] + "\n" + r["requirements"]
        h = digest(t + city + k + body)
        closed = int(bool(r.get("closed_at")))
        prev = old.get((s, j))
        if prev and (h, closed) != prev[:2]:
            kind = ("下线" if closed else "重开") if closed != prev[1] else "职责变更"
            db.execute(
                "INSERT INTO events(source,job,stamp,kind,body) VALUES(?,?,?,?,?)",
                (s, j, stamp, kind, prev[2]),
            )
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
            db.execute(
                "INSERT INTO words(rowid,title,skills,body) VALUES(?,?,?,?)",
                (
                    i,
                    " ".join(tokens(t + " " + c)),
                    " ".join(tokens(r.get("skill_tags") or "")),
                    " ".join(tokens(body[:4500])),
                ),
            )
            db.executemany(
                "INSERT INTO postings VALUES(?,?,?)",
                [(w, i, 2 if w in ts else 1) for w in ts | bs],
            )
        pub = str(r.get("published_at") or r.get("first_seen_at") or "")[:10]
        db.execute(
            "INSERT INTO docs VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                i,
                s,
                j,
                t,
                c,
                city,
                k,
                pub,
                deadline(body),
                closed,
                body,
                ",".join(sorted(ts | bs)),
                group,
                r["apply_url"],
                h,
            ),
        )
    db.executescript(
        "CREATE INDEX ats ON postings(token,id);CREATE INDEX grp ON docs(cluster);"
    )
    db.commit()
    print(
        "indexed",
        db.execute(
            "select count(*),count(distinct cluster) from docs where closed=0"
        ).fetchone(),
    )
    counts = {}
    for source, total, blank, links_missing in db.execute(
        "SELECT source,count(*),sum(trim(body,char(10)||' ')=''),sum(coalesce(link,'')='') "
        "FROM docs WHERE closed=0 GROUP BY source"
    ):
        counts[source] = total
        print("quality", source, "active", total, "blank", blank, "missing_url", links_missing)
    if old:
        previous = dict(db.execute("SELECT source,count(*) FROM prev.docs WHERE closed=0 GROUP BY source"))
        for source, n in previous.items():
            if n >= 20 and counts.get(source, 0) < n * 0.7:
                print("WARNING active jobs dropped", source, n, counts.get(source, 0))
        if previous and not counts:
            db.close()
            raise RuntimeError("Empty index rejected, keeping previous index")
    db.close()


def rebuild():
    ROOT.mkdir(exist_ok=True)

    def batches():
        offset = 0
        while True:
            rows = query(
                """SELECT source,source_job_id,company,title,city_cn,recruitment_type,published_at,first_seen_at,closed_at,
     requirements,responsibilities,apply_url,skill_tags FROM recruitment_jobs WHERE job_category='技术' AND city_cn<>''
     ORDER BY source,source_job_id LIMIT 400 OFFSET %s""",
                (offset,),
            )
            if not rows:
                return
            yield from rows
            offset += len(rows)

    tmp = ROOT / ("next-%s.db" % os.getpid())
    try:
        build(batches(), tmp)
        os.replace(tmp, INDEX)
    finally:
        tmp.unlink(missing_ok=True)


def reader():
    db = sqlite3.connect(INDEX.as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


if __name__ == "__main__":
    from app import create_app

    with create_app().app_context():
        rebuild()
