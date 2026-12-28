"""Run against an isolated demo stack with synthetic data only."""

import os
import re
import secrets
from io import BytesIO
from zipfile import ZipFile

import requests

assert os.getenv("MYSQL_DATABASE") == "zhifan_demo"
base = f"http://127.0.0.1:{int(os.getenv('DEMO_PORT', '18800'))}"
session = requests.Session()
session.trust_env = False
api = "/api/career/"


def request(path, status=200, form=None, files=None, headers=None):
    response = session.request(
        "GET" if form is None else "POST",
        base + path,
        data=form,
        files=files,
        headers=headers,
        timeout=35,
    )
    assert response.status_code == status, (
        path,
        response.status_code,
        response.text[:160],
    )
    return response


def post(path, status=200, files=None, **fields):
    return request(path, status, dict(csrf_token=csrf, **fields), files)


def field(html, name):
    return re.search(r'name="' + name + r'" value="([^"]+)"', html.text)[1]


def register():
    global csrf
    csrf = field(request("/register"), "csrf_token")
    name = "test" + secrets.token_hex(5)
    password = secrets.token_hex(12)
    home = post(
        "/register", username=name, password=password, password_confirmation=password
    )
    csrf = field(home, "csrf_token")
    assert name in home.text
    return name


request(api + "workspace", 401)
request("/internal/v1/digests/refresh", 403, {})
account = register()
request("/admin", 403)
request(api + "preferences", 400, {})
post(api + "preferences", subscribe="1", threshold="0", cities="北京")
text = "李明\n项目经历\n使用 Java 和 MySQL 实现岗位查询和缓存\n专业技能\nJava、Redis"
revision = request(api + "versions").json()["revision"]
parsed = post(
    "/resume/parse",
    version=revision,
    files={"resume_file": ("test.txt", text.encode())},
)
token = field(parsed, "upload_token")
assert token.endswith(".txt") and "Java" in parsed.text
post(
    "/resume/save",
    version=revision,
    upload_token=token,
    name="李明",
    projects=text,
    skills="Java、Redis",
)
post("/resume/save", 409, version=revision, name="李明")
assert request("/resume/attachment").content == text.encode()
revision = request(api + "versions").json()["revision"]
version = post(api + "version", label="后端", revision=revision).json()["id"]
request(f"/resume/version/{version}")
with ZipFile(BytesIO(request(f"{api}version/{version}?format=docx").content)) as z:
    assert "李明" in z.read("word/document.xml").decode()
profile = post(api + "assistant/profile", version=0).json()
post(
    api + "assistant/check",
    account=account,
    revision=revision,
    version=0,
    extra_id=profile["extra_id"],
)
post(
    api + "assistant/supplement",
    account=account,
    revision=revision,
    version=0,
    extra_id=profile["extra_id"],
    extra='{"major":"计算机"}',
)
for path in ("weekly", "market", "recommend"):
    request(api + path)
assert request(api + "recommend").json()["cache"] == "hit"
assert post(api + "assistant/profile", version=0).json()["extra"]["major"] == "计算机"
job = post(api + "discover", q="北京Java实习").json()["jobs"][0]
receipt = job["receipt"]
key = dict(source=job["source"], source_job_id=job["source_job_id"])
post(f"/api/jobs/{key['source']}/{key['source_job_id']}/match")
assert post(api + "tailor", **key).json()["revision"] == revision
question = post(api + "interview", revision=revision, point=0, **key).json()["question"]
post(
    api + "interview",
    revision=revision,
    point=0,
    question=question,
    answer="使用 Redis 缓存岗位查询。",
    **key,
)
assert request(api + "history").json()["practice"]
post(api + "feedback", 204, event="seen", receipt=receipt)
post(api + "feedback", 204, event="click", receipt=receipt)
post(api + "assist", question="对比", receipt=receipt, scope="match")
for _ in range(2):
    post(api + "save", **key, receipt=receipt)
jobs = request(api + "workspace").json()["jobs"]
assert len(jobs) == 1
track = jobs[0]
post(api + "compare", id=track["id"])
post(
    api + "track",
    id=track["id"],
    revision=track["revision"],
    stage="applied",
    applied_on="2026-12-27",
)
post(api + "track", 409, id=track["id"], revision=track["revision"], stage="saved")
request(f"{api}archive/{track['id']}")
if os.getenv("ZHIFAN_TOKEN"):
    request(
        "/internal/v1/digests/refresh",
        form={},
        headers={"Authorization": "Bearer " + os.environ["ZHIFAN_TOKEN"]},
    )
    assert request(api + "messages").json()["messages"]
    post(api + "read")
post("/logout")
request(api + "workspace", 401)
register()
request(f"{api}version/{version}", 404)
post(api + "assist", 400, question="对比", receipt=receipt, scope="match")
request("/resume/attachment", 404)
print("Java demo smoke passed")
