import io
import os
import unittest
from unittest.mock import patch
from zipfile import ZipFile
from datetime import datetime, timedelta

from tests import test_portal as portal
from app.portal.repository import refresh_skills
from app.resumes.repository import save_resume
from crawl_jobs import check_missing, UPSERT_JOB


@unittest.skipUnless(os.getenv("FIND_JOB_TEST_PORT"),"local MySQL only")
class CareerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        portal.PortalTest.setUpClass()
        cls.addClassCleanup(portal.PortalTest.doClassCleanups)
        cls.app = portal.PortalTest.app
        cls.db = portal.PortalTest.connection
        with cls.db.cursor() as c:
            for i,req in enumerate(["熟悉 Java 或 Python，了解 Redis。","JavaScript 和 CSS。","熟悉 Python。","C++、SQL。"]):
                c.execute(UPSERT_JOB, ("meituan",str(i),"美团","后端开发"+str(i),"北京",None,None,
                    "https://example.test","接口开发",req,"intern","技术","北京"))
        cls.db.commit()
        from app.catalog import ensure_schema
        from app.core.database import get_db
        with cls.app.app_context(), get_db().cursor() as cursor:
            ensure_schema(cursor)
        cls.login=portal.PortalTest().register

    def test_flow(self):
        client,token = self.login("测试投递")
        other,two = self.login("无关账号")
        def post(path,**data):
            return client.post("/api/career/"+path,data=dict(data,csrf_token=token))
        def get(path):
            return client.get("/api/career/"+path).json
        ref = dict(source="meituan",source_job_id="0")
        self.assertEqual(self.app.test_client().get("/api/career/workspace").status_code,401)
        self.assertEqual(client.post("/api/career/save",data=ref).status_code,400)
        for indexed in (False,True):
            if indexed:
                with self.app.app_context():
                    refresh_skills()
            for word,n in [("Java",1),("JS",1),("C++",1),("Python Redis",1),("Python",2)]:
                self.assertEqual(client.get("/api/jobs",query_string={"q":word}).json["total"],n,word)
            self.assertEqual(client.get("/api/jobs?skill=Java&skill=Redis").json["total"],1)
        self.assertEqual(post("save",**ref).status_code,200)
        post("save",**ref)
        post("save",source="meituan",source_job_id="1")
        jobs=get("workspace")["jobs"]
        self.assertEqual(len(jobs),2)
        ids=[j["id"] for j in jobs]
        self.assertFalse(post("compare",id=ids).json["has_resume"])
        self.assertEqual(other.post("/api/career/compare",data=dict(csrf_token=two,id=ids)).status_code,404)
        fields=dict(id=ids[0],revision=1,stage="interview",notes="面试",applied_on="2026-12-10",next_at="2026-12-18T11:30")
        self.assertEqual(post("track",**fields).status_code,200)
        self.assertEqual(post("track",**fields).status_code,409)
        self.assertEqual(other.post("/api/career/track",data=dict(fields,csrf_token=two,action="remove")).status_code,409)
        with client.session_transaction() as s:
            uid=s["user_id"]
        with self.app.app_context():
            save_resume(uid,0,{"personal":{"name":"测试"},"sections":{"projects":["使用 Python 和 Redis 完成接口开发"]}})
        report=post("compare",id=ids).json
        self.assertGreater(report["jobs"][0]["score"],report["jobs"][1]["score"])
        self.assertTrue(report["targets"])
        self.assertEqual(get("market")["total"],4)
        self.assertEqual(get("weekly")["personal"]["interviews"],1)
        post("preferences",cities="北京",types="intern",skills="Redis",threshold=0,subscribe=1)
        self.assertEqual(len(get("recommend")["jobs"]),1)
        self.assertEqual(post("tailor",**ref).status_code,200)
        item=post("version",label="定制版",revision=1,projects="Python\r\n\r\nRedis",**ref).json["id"]
        self.assertEqual(get(f"version/{item}")["sections"]["projects"],["Python","Redis"])
        self.assertEqual(other.get(f"/api/career/version/{item}").status_code,404)
        self.assertEqual(client.get(f"/resume/version/{item}").status_code,200)
        with ZipFile(io.BytesIO(client.get(f"/api/career/version/{item}?format=docx").data)) as doc:
            self.assertIn(b"Python",doc.read("word/document.xml"))
        question=post("interview",revision=1,point=0,**ref).json["question"]
        with patch("app.coaching.services.ask",return_value=dict(scores=[90,85,82,78],feedback="好",example="验证",followup="追问")):
            self.assertTrue(post("interview",revision=1,point=0,question=question,answer="验证结果",**ref).json["ai"])
        self.assertEqual(len(get("history")["practice"]),1)
        for _ in range(2):
            result=self.app.test_cli_runner().invoke(args=["career-refresh"])
            self.assertEqual(result.exit_code,0,str(result.exception))
        self.assertEqual(len(get("messages")["messages"]),1)
        post("read")
        result=self.app.test_cli_runner().invoke(args=["career-refresh"])
        self.assertEqual(result.exit_code,0,str(result.exception))
        self.assertEqual(get("workspace")["unread"],0)
        with self.app.app_context():
            save_resume(uid,1,{})
        self.assertEqual(get("history")["practice"],[])
        self.assertEqual(get("versions")["history"],[])

    def test_assistant(self):
        client, token = self.login("网申测试")
        second, other = self.login("网申隔离")
        prefix = "/api/career/assistant/"
        def call(action, **options):
            params = {"source":"meituan", "source_job_id":"0", "company":"美团",
                      "version":0, "revision":1, "extra_id":0, "account":"网申测试", "csrf_token":token}
            params.update(options)
            return client.post(prefix + action, data=params)
        self.assertEqual(client.get("/assistant").status_code,200)
        self.assertEqual(self.app.test_client().post(prefix+"profile").status_code,401)
        self.assertEqual(call("profile",csrf_token="").status_code,400)
        self.assertEqual(call("profile",company="快手").status_code,400)
        self.assertEqual(call("check",account="其他账号").status_code,409)
        self.assertEqual(client.post("/resume/save",data=dict(csrf_token=token,version=0,
                             name="测试",projects="完成 Python 项目")).status_code,303)
        profile = call("profile").json
        self.assertEqual(profile["personal"]["name"],"测试")
        self.assertEqual(profile["revision"],1)
        item=client.post("/api/career/version",data=dict(csrf_token=token,label="岗位版本",revision=1)).json["id"]
        self.assertEqual(second.post(prefix+"profile",data=dict(csrf_token=other,version=item)).status_code,409)
        self.assertEqual(call("supplement",extra='{"password":"x"}').status_code,400)
        self.assertEqual(call("supplement",extra='{"school":"测试大学"}').status_code,200)
        self.assertEqual(call("check").status_code,409)
        payload=call("profile").json
        self.assertEqual(payload["extra"]["school"],"测试大学")
        self.assertEqual(second.post(prefix+"profile",data=dict(csrf_token=other,version=0)).json["extra"],{})
        n=payload["extra_id"]
        self.assertEqual(call("applied",extra_id=n).status_code,400)
        with patch("app.assistant.routes.ask",return_value={"draft":"草稿"}):
            self.assertEqual(call("draft",extra_id=n,question="项目？").json["draft"],"草稿")
        self.assertTrue(call("applied",extra_id=n,version=item,confirmed="yes").json["changed"])
        self.assertFalse(call("applied",extra_id=n,confirmed="yes").json["changed"])
        track=client.get("/api/career/workspace").json["jobs"][0]
        self.assertEqual(track["resume_label"],"岗位版本")
        self.assertEqual(track["stage"],"applied")
        self.assertEqual(client.post("/resume/clear",data=dict(csrf_token=token,confirm="clear",version=1)).status_code,303)
        self.assertEqual(call("profile").json["extra"],{})
        self.assertEqual(call("check",extra_id=n).status_code,409)

    def test_mysql_fulltext(self):
        from app.catalog import rebuild
        from app.discovery import parse, retrieve
        from app.portal.repository import query

        with self.app.app_context():
            rebuild()
            for word in ("后端", "Python", "C++", "SQL"):
                opts = parse("北京实习", [])
                opts["keywords"] = [word]
                docs, _ = retrieve(opts, mode="fulltext")
                self.assertTrue(docs, word)
                self.assertIn(word, docs[0]["title"] + docs[0]["body"])

            def empty_source(sql, args=()):
                return [] if "FROM recruitment_jobs WHERE job_category" in sql else query(sql, args)

            with patch("app.catalog.query", side_effect=empty_source):
                with self.assertRaisesRegex(RuntimeError, "Empty index"):
                    rebuild()
            self.assertTrue(retrieve(opts, mode="fulltext")[0])

    def test_write_through_fulltext(self):
        from dataclasses import replace
        from app.discovery import parse, retrieve
        from app.portal.repository import query
        from crawl_jobs import save_jobs
        from job_sources import Job

        job = Job("meituan","write-through","美团","Zig 开发","广州",None,None,
                  "https://example.test/zig","开发","2027届 Go","intern","技术","广州")
        def search(word):
            with self.app.app_context():
                opts = parse("广州2027届实习", [])
                opts["keywords"] = [word]
                return retrieve(opts, mode="fulltext")[0]
        try:
            save_jobs(self.db, [job])
            first = search("Zig")[0]
            save_jobs(self.db, [replace(job, title="Rust 开发", requirements="2027届 C#")])
            self.assertFalse(search("Zig"))
            self.assertEqual(first["id"], search("C#")[0]["id"])
            with self.app.app_context():
                events = query("SELECT kind,body FROM search_events WHERE job='write-through'")
                self.assertEqual(len(events), 1)
                self.assertIn("2027届 Go", events[0]["body"])
                self.assertEqual(events[0]["kind"], "职责变更")
        finally:
            with self.db.cursor() as c:
                c.execute("DELETE FROM recruitment_jobs WHERE source_job_id='write-through'")
                c.execute("DELETE FROM search_events WHERE job='write-through'")
            self.db.commit()

    def test_missing(self):
        with self.db.cursor() as c:
            c.execute("SELECT NOW()")
            now=c.fetchone()[0]
            c.execute("UPDATE recruitment_jobs SET last_seen_at=%s WHERE source_job_id='2'",(now-timedelta(days=2),))
        check_missing(self.db,now-timedelta(hours=1),{"meituan"})
        with self.db.cursor() as c:
            c.execute("SELECT missing_since,closed_at FROM recruitment_jobs WHERE source_job_id='2'")
            missing,closed=c.fetchone()
            self.assertTrue(missing)
            self.assertFalse(closed)
            c.execute("UPDATE recruitment_jobs SET missing_since=CURRENT_DATE-INTERVAL 1 DAY WHERE source_job_id='2'")
        check_missing(self.db,now-timedelta(hours=1),{"meituan"})
        with self.db.cursor() as c:
            c.execute("SELECT closed_at FROM recruitment_jobs WHERE source_job_id='2'")
            self.assertTrue(c.fetchone()[0])

    def test_new_search_archive(self):
        from app.core.security import attempts
        attempts.clear()
        self.addCleanup(attempts.clear)
        from app.catalog import rebuild
        from app.discovery import parse
        self.assertIn('数据分析',parse("推荐2028届数据分析实习",[],False)['keywords'])
        client,token=self.login("测试归档")
        path='/api/career/'
        other,_=self.login("无权限读取")
        def post(name,**kw):return client.post(path+name,data=dict(csrf_token=token,**kw))
        with self.app.app_context():
            rebuild()
        self.assertEqual(client.get('/').status_code,200)
        r=post('discover',q='北京 Python 实习')
        self.assertEqual(r.status_code,200,r.data)
        self.assertEqual(r.json['jobs'][0]['city'],'北京')
        self.assertGreaterEqual(len(r.json['jobs']),2)
        k=dict(source='meituan',source_job_id='1')
        post('save',**k)
        j=client.get(path+'workspace').json['jobs'][0]
        self.assertEqual(post('track',id=j['id'],revision=j['revision'],stage='applied').status_code,200)
        link=path+'archive/'+str(j['id'])
        with self.db.cursor() as c:
            c.execute("UPDATE recruitment_jobs SET requirements='NEW',closed_at=NOW() WHERE source_job_id='1'")
        self.db.commit()
        with self.app.app_context():rebuild()
        post("preferences",cities="北京",types="intern",threshold=0,subscribe=1)
        for _ in range(2):
            result=self.app.test_cli_runner().invoke(args=["career-refresh"])
            self.assertEqual(result.exit_code,0,str(result.exception))
        notices=client.get(path+"messages").json["messages"]
        self.assertEqual([x.get("reason") for d in notices for x in d["jobs"] if x["source_job_id"]=="1"],["下线"])
        self.assertIn('JavaScript',client.get(link).json['job']['requirements'])
        self.assertEqual(other.get(link).status_code,404)
        self.assertEqual(client.get(path+'changes',query_string=k).json['entries'][0]['kind'],'下线')
        with self.db.cursor() as c:
            c.execute("UPDATE recruitment_jobs SET requirements='JavaScript 和 CSS。',closed_at=NULL WHERE source_job_id='1'")
        self.db.commit()

    @unittest.skipUnless(os.getenv('FIND_JOB_BROWSER'),'optional UI test')
    def test_ui(self):
        from playwright.sync_api import sync_playwright
        from werkzeug.serving import make_server
        from threading import Thread
        from app.catalog import rebuild
        from app.core.security import attempts
        attempts.clear()
        self.addCleanup(attempts.clear)
        with self.app.app_context(): rebuild()
        self.login('测试页面')
        server=make_server('127.0.0.1',0,self.app,threaded=True)
        Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True)
            page=browser.new_page()
            page.set_default_timeout(4500)
            errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto('http://127.0.0.1:%s/login'%server.server_port)
            page.fill('[name=username]','测试页面')
            page.fill('[name=password]','test-password')
            page.click('.login-form button[type=submit]')
            page.click('.smart-link a')
            page.fill('textarea[name=q]','北京 Python 实习')
            page.click('[data-form=smart] button')
            page.wait_for_selector('#smart-result .track')
            page.locator('#smart-result .save-job').first.click()
            page.wait_for_selector('#smart-result .is-saved')
            page.click('.navigation a[href="#board"]')
            page.locator('button[data-act^=edit-]').first.click()
            page.select_option('#edit-form [name=stage]','applied')
            page.click('#edit-form .button-primary')
            page.click('button[data-act^=archive-]')
            page.get_by_text('投递快照',exact=True).wait_for()
            self.assertFalse(errors,errors)
            browser.close()
