"""Run inside the demo web container. Exercises Spring, Redis, rank and MySQL."""
import json
from math import ceil
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from statistics import median
from time import perf_counter
from time import sleep
from uuid import uuid4
from app import create_app
from app.core.bridge import invoke
from app.core.database import get_db
from app.resumes.repository import save_resume

app = create_app()
if not app.config["ZHIFAN_DEMO"] or app.config["MYSQL_HOST"] != "db":
    raise SystemExit("Only run against the isolated demo database")
app.config["TESTING"] = True
prefix = "/api/career/"
users = []


def user():
    username = "case" + uuid4().hex[:10]
    with app.app_context():
        db = get_db()
        with db.cursor() as cursor:
            cursor.execute("INSERT INTO users(username,password_hs) VALUES(%s,'disabled')", (username,))
            uid = cursor.lastrowid
        db.commit()
        users.append(uid)
        save_resume(uid, 0, {"personal":{"target_role":"Java"},
                            "sections":{"projects":["使用 Java 和 MySQL 开发招聘平台"]}})
    c = app.test_client()
    with c.session_transaction(base_url="https://localhost") as s:
        s.update(user_id=uid, username=username, csrf_token="test")
    return c, uid, username


def post(c, path, code=200, **data):
    response = c.post(prefix+path, base_url="https://localhost",data=dict(csrf_token="test",**data))
    assert response.status_code == code,(path,response.status_code,response.get_json(silent=True))
    return response.get_json(silent=True)


def get(c, path):
    r=c.get(prefix+path,base_url="https://localhost")
    assert r.status_code == 200, (path,r.status_code)
    return r.json


def check_summary():
    url = app.config["ZHIFAN_URL"] + "/internal/v1/jobs/summary"
    try:
        with urlopen(url, timeout=5):
            raise AssertionError("Internal summary allowed anonymous access")
    except HTTPError as error:
        assert error.code == 403
    request = Request(url, headers={"Authorization": "Bearer " + app.config["ZHIFAN_TOKEN"]})
    with urlopen(request, timeout=5) as response:
        summary = json.load(response)
    with app.app_context(), get_db().cursor() as cursor:
        cursor.execute("""SELECT COUNT(*) AS total,
            SUM(closed_at IS NULL AND city_cn <> '' AND job_category='技术') AS activeTechnical
            FROM recruitment_jobs""")
        counts = cursor.fetchone()
        assert counts["total"] > 0 and summary == counts, (summary, counts)
    print("PASS authenticated Java job summary matches MySQL")


def check():
    a, uid, name = user()
    b, _, _ = user()
    post(a,"preferences",types="bad",threshold=0,code=400)
    post(a,"preferences",cities="北京，上海、北京",types="intern",threshold=0)
    assert get(a,"workspace")["preferences"]["cities"]==["北京","上海"]
    cold = get(a,"recommend")
    hot = get(a,"recommend")
    assert cold["cache"]=="miss" and hot["cache"]=="hit", (cold["cache"],hot["cache"])
    assert len(cold["jobs"])==10
    first=cold["jobs"][0]
    second=hot["jobs"][0]
    assert first["receipt"]!=second["receipt"]
    assert [x["source_job_id"] for x in cold["jobs"]]==[x["source_job_id"] for x in hot["jobs"]]
    assert get(b,"recommend")["cache"]=="miss"
    post(b,"assist",receipt=first["receipt"],scope="match",question="面试",code=400)
    for scope in ("match","public"):
        r=post(a,"assist",receipt=second["receipt"],scope=scope,question="面试")
        assert r["match"] == (scope=="match") and ("missing" in r["facts"][0])==r["match"]
    post(a,"preferences",cities="深圳",types="intern",threshold=0)
    changed=get(a,"recommend")
    assert changed["cache"]=="miss" and all(j["city"]=="深圳" for j in changed["jobs"])
    ref={k:first[k] for k in ("source","source_job_id")}
    for _ in range(2):
        post(a,"save",receipt=first["receipt"],**ref)
    assert get(a,"recommend")["cache"]=="miss"
    jobs=get(a,"workspace")["jobs"]
    assert len(jobs)==1
    item=jobs[0]["id"]
    fields=dict(id=item,revision=1,stage="applied",applied_on="2026-12-20")
    post(b,"track",**fields,code=409)
    post(a,"track",**fields)
    post(a,"track",**fields,code=409)
    archive=get(a,"archive/"+str(item))
    assert archive["revision"]==1 and archive["has_resume"]
    post(a,"track",id=item,revision=2,stage="interview",notes="复盘")
    confirm=dict(account=name,version=0,revision=1,extra_id=0,confirmed="yes",company=first["company"],**ref)
    assert not post(a,"assistant/applied",**confirm)["changed"]
    assert get(a,"workspace")["jobs"][0]["stage"]=="interview"
    post(a,"track",id=item,revision=3,action="remove")
    assert post(a,"assistant/applied",**confirm)["changed"]
    assert not post(a,"assistant/applied",**confirm)["changed"]
    post(a,"assistant/applied",**dict(confirm,revision=0),code=409)
    with app.app_context():
        assert save_resume(uid,1,{"sections":{"skills":["Java Spring Boot Redis"]}})
    assert get(a,"recommend")["cache"]=="miss"
    print("PASS cache isolation, reissue, consent, preference/behavior/resume versions, track/extension, archive and conflicts")


def warmup():
    from app.recommend.remote import warm
    c,uid,_=user()
    with app.app_context():
        warm(uid)
    sleep(1)
    with app.app_context():
        with get_db().cursor() as cursor:
            cursor.execute("SELECT COUNT(*) n FROM rec_results WHERE user_id=%s",(uid,))
            assert cursor.fetchone()["n"]==0
    assert get(c,"recommend")["cache"]=="hit"
    print("PASS warmup without impressions")


def bench(n=30):
    c,uid,_=user()
    modules=app.config["ZHIFAN_MODULES"]
    for mode in ["local","miss","hit"]:
        app.config["ZHIFAN_MODULES"]=modules-{"recommend"} if mode=="local" else modules
        times=[]
        for _ in range(n+2):
            if mode=="miss":
                with app.app_context():
                    invoke("recommendations/clear",{"user":uid})
            start=perf_counter()
            data=get(c,"recommend")
            times.append((perf_counter()-start)*1000)
            assert data.get("cache","local")==mode and len(data["jobs"])==10,data.get("cache")
        times=sorted(times[2:])
        print(f"{mode} n={n} median={median(times):.2f}ms p95={times[ceil(n*.95)-1]:.2f}ms")
    app.config["ZHIFAN_MODULES"]=modules


try:
    check_summary()
    check()
    warmup()
    bench()
finally:
    with app.app_context():
        db=get_db()
        for uid in users:
            invoke("recommendations/clear",{"user":uid})
            with db.cursor() as cursor:
                cursor.execute("DELETE FROM users WHERE id=%s AND username LIKE 'case%%'",(uid,))
        db.commit()
