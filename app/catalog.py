"""Transactional MySQL search catalogue. All text in this index is public JD data."""

import re, json, math, hashlib, unicodedata
from pathlib import Path
from datetime import date, datetime, timedelta, timezone
from collections import defaultdict, Counter
from functools import lru_cache
from urllib.parse import urlsplit, parse_qsl, urlencode
from .matching.rules import ALIASES
from .portal.repository import query

from .core.database import get_db
CN = timezone(timedelta(hours=8))


@lru_cache(maxsize=1)
def vectors():
    return json.loads(Path(__file__).with_name("skill_vectors.json").read_text(encoding="utf8"))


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


def fields(t, company, skills, body):
    return [Counter(w for w in tokens(text) if len(w)<=80)
            for text in (t+" "+company, skills or "", body[:4500])]


def build(rows, cursor):
    old = {(r["source"], r["source_job_id"]): (r["fingerprint"],r["closed"],r["body"])
           for r in query("SELECT source,source_job_id,fingerprint,closed,body FROM rec_docs")}
    previous = Counter(s for (s,_),(_,closed,_) in old.items() if not closed)
    cursor.execute("DELETE FROM rec_terms")
    cursor.execute("DELETE FROM rec_docs")
    counts, df = Counter(), Counter()
    length = 0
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
            cursor.execute(
                "INSERT INTO rec_changes(source,source_job_id,stamp,kind,body) VALUES(%s,%s,%s,%s,%s)",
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
            counts[s]+=1
            parts=fields(t,c,r.get("skill_tags"),body)
            df.update(set().union(*parts))
            length+=sum(part.total() for part in parts)
        pub = str(r.get("published_at") or r.get("first_seen_at") or "")[:10]
        cursor.execute("""INSERT INTO rec_docs
            (id,source,source_job_id,title,company,city,kind,pub,deadline,closed,body,tags,cluster,fingerprint,skills)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (i,s,j,t,c,city,k,pub,deadline(body),closed,body,",".join(sorted(ts|bs)),group,h,r.get("skill_tags") or ""))
    if previous and not counts:
        raise RuntimeError("Empty index rejected, keeping previous index")
    for source,n in previous.items():
        if n>=20 and counts[source]<n*.7:
            print("WARNING active jobs dropped",source,n,counts[source])
    # Precompute BM25 contributions once per rebuild. Semantic terms can have zero lexical TF.
    n = counts.total()
    avg=max(1,length/max(1,n))
    last=0
    while True:
        docs=query("SELECT * FROM rec_docs WHERE closed=0 AND id>%s ORDER BY id LIMIT 100",(last,))
        if not docs: break
        batch=[]
        for d in docs:
            last=d["id"]
            a,b,c=fields(d["title"],d["company"],d["skills"],d["body"])
            tags=set(filter(None,d["tags"].split(",")))
            title=concepts(d["title"])
            k=1.2*(.25+.75*(a.total()+b.total()+c.total())/avg)
            for w in set(a)|set(b)|set(c)|tags:
                tf=7*a[w]+3*b[w]+c[w]
                idf=math.log1p((n-df[w]+.5)/(df[w]+.5))
                batch.append((w,last,idf*2.2*tf/(tf+k),2 if w in title else int(w in tags)))
        cursor.executemany("INSERT INTO rec_terms(token,id,bm25,semantic) VALUES (%s,%s,%s,%s)",sorted(batch))
    for r in query("""SELECT source,COUNT(*) AS total,SUM(TRIM(REPLACE(body,CHAR(10),''))='') AS blank,
          SUM(apply_url='') AS missing_url FROM rec_docs JOIN recruitment_jobs USING(source,source_job_id)
          WHERE closed=0 GROUP BY source"""):
        print("quality",r)
    return n


def rebuild(legacy=None):
    from .recommend.schema import SCHEMAS
    db=get_db()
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

    with db.cursor() as c:
        for sql in SCHEMAS:
            c.execute(sql)
        c.execute("SELECT GET_LOCK(CONCAT('rec:',LEFT(DATABASE(),58)),10) AS acquired")
        if c.fetchone()["acquired"]!=1:
            raise RuntimeError("Another indexer is running")
        try:
            if legacy:
                import_legacy(legacy,c)
            count=build(batches(), c)
            db.commit()
            print("indexed",count)
        except Exception:
            db.rollback()
            raise
        finally:
            c.execute("SELECT RELEASE_LOCK(CONCAT('rec:',LEFT(DATABASE(),58)))")


def import_legacy(path,c):
    """One-time, read-only import before first MySQL build."""
    import sqlite3
    from contextlib import closing
    if query("SELECT 1 FROM rec_docs LIMIT 1") or query("SELECT 1 FROM rec_changes LIMIT 1"):
        raise ValueError("Only import history into an empty catalogue")
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro",uri=True)) as old:
        c.executemany("INSERT INTO rec_changes(seq,source,source_job_id,stamp,kind,body) VALUES (%s,%s,%s,%s,%s,%s)",
                      list(old.execute("SELECT seq,source,job,stamp,kind,body FROM events")))
        c.executemany("INSERT INTO rec_docs(id,source,source_job_id,fingerprint,closed,body) VALUES (%s,%s,%s,%s,%s,%s)",
                      list(old.execute("SELECT id,source,job,fingerprint,closed,body FROM docs")))


if __name__ == "__main__":
    import argparse
    from app import create_app
    parser=argparse.ArgumentParser()
    parser.add_argument("--import-history")
    args=parser.parse_args()
    with create_app().app_context():
        rebuild(args.import_history)
