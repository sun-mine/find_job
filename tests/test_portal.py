"""Run against a disposable local MySQL database with FIND_JOB_TEST_PORT set."""
import io
import os
import re
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

import pymysql

from app import create_app
from app.resumes.repository import ensure_resume_schema
from app.matching.rules import analyze_job
from crawl_jobs import UPSERT_JOB
from job_schema import ensure_job_schema


class MatchingTest(unittest.TestCase):
    def test_coverage(self):
        report = analyze_job({"requirements": "熟悉 Java 或 Python。熟悉 Redis。沟通能力强。每周至少实习3天。"},
                             {"sections": {"projects": ["使用 Python 开发接口。没有 Redis 经验。"]}})
        self.assertEqual(report["score"], 50)
        self.assertEqual(report["missing"], ["Redis"])
        self.assertEqual(report["strengths"], ["Python"])
        self.assertEqual(len(report["gates"]), 1)
        self.assertTrue(report["criteria"][-1]["manual"])


@unittest.skipUnless(os.getenv("FIND_JOB_TEST_PORT"), "local test MySQL not configured")
class PortalTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        port = int(os.environ["FIND_JOB_TEST_PORT"])
        user = os.environ.get("FIND_JOB_TEST_USER", "root")
        password = os.environ.get("FIND_JOB_TEST_PASSWORD", "")
        db = "find_job_test_" + uuid4().hex
        cls.connection = pymysql.connect(host="127.0.0.1", port=port, user=user,
                                         password=password, charset="utf8mb4")
        cls.addClassCleanup(cls.connection.close)
        with cls.connection.cursor() as c:
            c.execute(f"CREATE DATABASE {db} CHARACTER SET utf8mb4")
            cls.addClassCleanup(lambda: cls.connection.cursor().execute(f"DROP DATABASE {db}"))
            cls.connection.select_db(db)
            c.execute("CREATE TABLE users (id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY, "
                      "username VARCHAR(50) UNIQUE, password_hs VARCHAR(255))")
        ensure_job_schema(cls.connection)
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.directory = Path(directory.name)
        cls.app = create_app(dict(TESTING=True, SECRET_KEY="tests", MYSQL_DATABASE=db, MYSQL_PORT=port,
                                  MYSQL_HOST="127.0.0.1", MYSQL_USER=user, MYSQL_PASSWORD=password,
                                  CUSTOM_API_KEY="", RESUME_DIR=directory.name, SESSION_COOKIE_SECURE=False))
        with cls.app.app_context():
            ensure_resume_schema()

    def register(self, username, expected=303, password="test-password"):
        client = self.app.test_client()
        client.get("/register")
        with client.session_transaction() as s:
            token = s["csrf_token"]
        data = dict(username=username, password=password, password_confirmation=password,
                    csrf_token=token, superadmin="1")
        self.assertEqual(client.post("/register", data=data).status_code, expected)
        with client.session_transaction() as s:
            return client, s["csrf_token"]

    def test_password_lengths(self):
        self.register("无密码", 400, password="")
        for username, password in (("短密码", "a"), ("长密码", "例" * 1024)):
            client, token = self.register(username, password=password)
            client.post("/logout", data={"csrf_token": token})
            client.get("/login")
            with client.session_transaction() as session:
                login = dict(username=username, password=password, csrf_token=session["csrf_token"])
            self.assertEqual(client.post("/login", data=login).status_code, 303)

    def test_attachment(self):
        a, csrf = self.register("甲")
        b, other = self.register("乙")
        self.register("甲", 409)
        self.assertEqual(a.get("/admin").status_code, 403)
        self.assertEqual(a.get("/").status_code, 200)
        raw = "姓名：小明\n专业技能：Python".encode()
        def upload(version):
            page = a.post("/resume/parse", data=dict(csrf_token=csrf, version=version,
                          resume_file=(io.BytesIO(raw), "example.txt")))
            self.assertEqual(page.status_code, 200)
            return re.search(r'name="upload_token" value="([^"]+)"', page.text)[1]
        data = dict(name="../小明", version=0, skills="Python", upload_token=upload(0))
        self.assertEqual(b.post("/resume/save", data=dict(data, csrf_token=other)).status_code, 409)
        self.assertEqual(a.post("/resume/save", data=dict(data, csrf_token=csrf)).status_code, 303)
        self.assertEqual(b.get("/resume/attachment").status_code, 404)
        with a.get("/resume/attachment") as response:
            self.assertEqual(response.data, raw)
        original, = self.directory.rglob("小明_*.txt")
        self.assertRegex(original.name, r"^小明_[a-f0-9]{32}\.txt$")
        self.assertEqual(a.post("/resume/save", data=dict(data, version=1, csrf_token=csrf,
                         upload_token=upload(1))).status_code, 303)
        self.assertFalse(original.exists())
        upload(2)
        clear = dict(version=2, confirm="clear", csrf_token=csrf)
        self.assertEqual(a.post("/resume/clear", data=dict(clear, csrf_token="")).status_code, 400)
        self.assertEqual(a.post("/resume/clear", data=dict(clear, version=1)).status_code, 409)
        self.assertEqual(a.post("/resume/clear", data=clear).status_code, 303)
        self.assertEqual(a.get("/resume/attachment").status_code, 404)
        self.assertNotIn("小明", a.get("/resume").text)
        self.assertFalse(list(self.directory.rglob("*.txt")))

    def test_daily(self):
        job = ("demo", "1", "示例", "开发", "北京", None, None, "", "", "Python", "intern", "技术", "北京")
        with self.connection.cursor() as c:
            c.execute(UPSERT_JOB, job)
            c.execute("UPDATE recruitment_jobs SET first_seen_at=NOW() - INTERVAL 1 DAY")
            c.execute(UPSERT_JOB, job)
            c.execute(UPSERT_JOB, ("demo", "2", *job[2:]))
        self.connection.commit()
        client = self.app.test_client()
        days = client.get("/api/jobs").json["daily"]
        for day in days[-2:]:
            self.assertEqual(day["total"], 1)
            self.assertEqual(client.get("/api/jobs?added=" + day["date"]).json["total"], 1)
        self.assertEqual(client.get("/api/jobs?added=bad").status_code, 400)
