import json
import os
import unittest
from importlib.util import find_spec
from unittest.mock import patch

from app.catalog import rebuild
from app.core.database import get_db
from app.core.security import attempts
from app.portal.repository import query, refresh_skills
from app.recommend import train
from app.recommend.recall import portrait
from app.recommend.pipeline import mmr, run_pipeline
from app.discovery import parse
from crawl_jobs import UPSERT_JOB
from tests import test_portal as portal


class RankingTest(unittest.TestCase):
    def test_diversity(self):
        a = dict(tags=["python"], company="甲", title="后端", utility=0.9)
        b = dict(a, utility=0.89)
        c = dict(tags=["redis"], company="乙", title="数据库", utility=0.8)
        self.assertEqual(mmr([a, b, c], 2), [a, c])

    def test_profile_decay_and_withdrawal(self):
        data = [
            dict(title="Python", skill_tags="", stage="saved", age=30),
            dict(title="SQL", skill_tags="", stage="saved", age=0),
            dict(title="Java", skill_tags="", stage="withdrawn", age=0),
        ]
        with patch("app.recommend.recall.query", return_value=data):
            p = portrait(7, {"sections": {"projects": ["使用 Redis 做缓存"]}}, [])
        self.assertIn("redis", p["resume"])
        self.assertGreater(p["short"]["sql"], p["short"]["python"])
        self.assertGreater(p["long"]["python"], p["short"]["python"])
        self.assertLess(p["personal"]["java"], 0)

    def test_not_enough_feedback(self):
        with self.assertRaises(ValueError):
            train.split([])

    def test_cross_encoder_batches_and_fallback(self):
        from app.discovery import rerank

        docs = [dict(id=i, title="后端", body="Python") for i in range(30)]
        with (
            patch.dict(os.environ, JOB_RERANK_URL="http://127.0.0.1:18888/rerank"),
            patch("app.discovery.urlopen") as request,
        ):
            request.return_value.__enter__.return_value.read.return_value = json.dumps(
                {"results": [{"index": i, "relevance_score": i} for i in range(10)]}
            )
            self.assertEqual(len(rerank(["后端"], docs)), 30)
            self.assertEqual(request.call_count, 3)
            request.side_effect = TimeoutError
            self.assertIsNone(rerank(["后端"], docs))


@unittest.skipUnless(os.getenv("FIND_JOB_TEST_PORT"), "disposable MySQL only")
class RecommendationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        portal.PortalTest.setUpClass()
        cls.addClassCleanup(portal.PortalTest.doClassCleanups)
        cls.app = portal.PortalTest.app
        cls.db = portal.PortalTest.connection
        cls.login = portal.PortalTest().register
        with cls.db.cursor() as c:
            for i in range(220):
                word = "Python" if i < 213 else "Java"
                city = "北京" if i != 219 else "上海"
                c.execute(
                    UPSERT_JOB,
                    (
                        "meituan",
                        str(i),
                        "公司" + str(i % 6),
                        word + " 研发" + str(i) if i != 217 else "机器学习",
                        city,
                        None,
                        None,
                        "https://example.test/job/" + str(i),
                        "接口开发",
                        word + (" SQL" if i % 2 else " Redis"),
                        "intern",
                        "技术",
                        city,
                    ),
                )
        cls.db.commit()
        with cls.app.app_context():
            refresh_skills()
            rebuild()

    def setUp(self):
        attempts.clear()
        self.addCleanup(attempts.clear)

    def test_legacy_import_once(self):
        import sqlite3
        from contextlib import closing
        from pathlib import Path
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as tmp, self.app.app_context():
            path = Path(tmp) / "old.sqlite"
            with closing(sqlite3.connect(path)) as old:
                old.execute("CREATE TABLE events(seq,source,job,stamp,kind,body)")
                old.execute(
                    "INSERT INTO events VALUES(1,'legacy','1','2026-01-01','下线','历史正文')"
                )
                old.commit()
            rebuild(path)
            with self.assertRaisesRegex(ValueError, "empty history"):
                rebuild(path)
            self.assertEqual(
                query("SELECT body FROM search_events WHERE source='legacy'")[0][
                    "body"
                ],
                "历史正文",
            )

    def test_funnel(self):
        client, token = self.login("多路召回")
        with patch("app.recommend.pipeline.rerank", return_value=None):
            resp = client.post(
                "/api/career/discover",
                data=dict(q="北京 Python 实习", csrf_token=token),
            ).json
        p = resp["pipeline"]
        self.assertEqual(
            [p[k] for k in ("fused", "coarse", "fine", "final")], [200, 30, 15, 10]
        )
        self.assertGreater(p["channels"]["bm25"], 0)
        self.assertGreater(p["channels"]["bge_m3"], 0)
        self.assertEqual(p["ranker"], "rules")
        self.assertTrue(all(j["city"] == "北京" for j in resp["jobs"]))
        self.assertEqual(len({j["source_job_id"] for j in resp["jobs"]}), 10)
        other = client.post(
            "/api/career/discover",
            data=dict(q="上海 CompletelyUnknown", csrf_token=token),
        )
        self.assertEqual(other.json["jobs"], [])
        cold = client.get("/api/career/recommend").json
        self.assertFalse(cold["has_resume"])
        self.assertEqual(len(cold["jobs"]), 10)
        self.assertEqual(cold["pipeline"]["channels"]["popular"], 200)
        client.post(
            "/api/career/preferences",
            data=dict(cities="上海", threshold=0, csrf_token=token),
        )
        self.assertEqual(len(client.get("/api/career/recommend").json["jobs"]), 1)

    def test_search_evaluation_is_read_only(self):
        from app.eval_search import main

        with (
            self.app.app_context(),
            patch.dict(os.environ, JOB_RERANK_URL=""),
            patch("builtins.print") as output,
        ):
            before = query("SELECT COUNT(*) AS n FROM rec_results")
            main()
            report = json.loads(output.call_args.args[0])
            self.assertIn("pipeline", report["results"])
            self.assertEqual(len(report["results"]), 7)
            self.assertEqual(query("SELECT COUNT(*) AS n FROM rec_results"), before)

    def test_events(self):
        a, csrf = self.login("行为采集")
        b, other = self.login("行为隔离")
        prefix = "/api/career/"
        job = a.get(prefix + "recommend").json["jobs"][0]
        receipt = job["receipt"]
        rid = receipt.split(".")[0]

        def feedback(client, key, event):
            return client.post(
                prefix + "feedback",
                data=dict(receipt=receipt, event=event, csrf_token=key),
            )

        self.assertEqual(feedback(a, csrf, "applied").status_code, 400)
        self.assertEqual(feedback(b, other, "click").status_code, 204)

        def seen():
            with self.app.app_context():
                return query(
                    "SELECT seen_at,clicked_at FROM rec_results WHERE request_id=%s AND pos=1",
                    (rid,),
                )[0]

        self.assertIsNone(seen()["seen_at"])
        feedback(a, csrf, "click")
        first = seen()
        self.assertTrue(first["clicked_at"])
        feedback(a, csrf, "seen")
        feedback(a, csrf, "click")
        self.assertEqual(first, seen())
        for _ in range(2):
            a.post(
                prefix + "save",
                data=dict(
                    source=job["source"],
                    source_job_id=job["source_job_id"],
                    csrf_token=csrf,
                ),
            )
        t = a.get(prefix + "workspace").json["jobs"][0]
        for rev, stage in enumerate(["applied", "interview", "interview"], 1):
            result = a.post(
                prefix + "track",
                data=dict(stage=stage, id=t["id"], revision=rev, csrf_token=csrf),
            )
            self.assertEqual(result.status_code, 200)
        with self.app.app_context():
            actions = query(
                "SELECT action FROM rec_actions WHERE request_id=%s ORDER BY id", (rid,)
            )
            self.assertEqual(
                [r["action"] for r in actions], ["saved", "applied", "interview"]
            )
            self.assertFalse(train.samples())

    def test_save_before_visibility_callback(self):
        client, csrf = self.login("快速收藏")
        job = client.get("/api/career/recommend").json["jobs"][0]
        response = client.post(
            "/api/career/save",
            data=dict(
                source=job["source"],
                source_job_id=job["source_job_id"],
                receipt=job["receipt"],
                csrf_token=csrf,
            ),
        )
        self.assertEqual(response.status_code, 200)
        with self.app.app_context():
            rows = query(
                "SELECT action FROM rec_actions WHERE request_id=%s",
                (job["receipt"].split(".")[0],),
            )
            self.assertEqual([r["action"] for r in rows], ["saved"])

    def test_itemcf(self):
        a, csrf = self.login("协同甲")
        b, other = self.login("协同乙")
        for client, token, item in [(a, csrf, 0), (b, other, 0), (b, other, 1)]:
            client.post(
                "/api/career/save",
                data=dict(csrf_token=token, source="meituan", source_job_id=item),
            )
        result = a.get("/api/career/recommend").json
        self.assertGreater(result["pipeline"]["channels"]["itemcf"], 0)

    @unittest.skipUnless(
        find_spec("lightgbm"), "optional offline training dependencies"
    )
    def test_training_activation_and_rollback(self):
        client, _ = self.login("离线模型")
        with client.session_transaction() as session:
            user = session["user_id"]
        with self.app.app_context():
            db = get_db()
            with db.cursor() as c:
                for i in range(16):
                    for pos in (1, 2):
                        x = [float(pos == 1)] + [0.0] * (len(train.FEATURES) - 1)
                        days = 60 - i * 3
                        c.execute(
                            """INSERT INTO rec_results(request_id,pos,user_id,source,source_job_id,
                            features,context_tags,item_tags,sent_at,seen_at,clicked_at)
                            VALUES (%s,%s,%s,'meituan',%s,%s,'["python"]',%s,NOW()-INTERVAL %s DAY,
                            NOW()-INTERVAL %s DAY,IF(%s,NOW()-INTERVAL %s DAY,NULL))""",
                            (
                                f"{i:032x}",
                                pos,
                                user,
                                str(pos),
                                json.dumps(x),
                                json.dumps(["python" if pos == 1 else "java"]),
                                days,
                                days,
                                pos == 1,
                                days,
                            ),
                        )
            db.commit()
            groups = train.samples()
            self.assertEqual(len(groups), 16)
            self.assertEqual(train.report()["ctr"], 0.5)
            training, test = train.split(groups)
            self.assertLess(training[-1][0]["time"], test[0][0]["time"])
            model = train.train()
            self.assertIn("two_tower", model["metrics"])
            try:
                train.activate(model["version"])
                with patch("app.recommend.pipeline.rerank", return_value=None):
                    result = run_pipeline(user, {}, parse("Python", []), "search")
                self.assertEqual(result["pipeline"]["ranker"], "lambdarank")
                self.assertGreater(result["pipeline"]["channels"]["two_tower"], 0)
                with self.assertRaises(ValueError):
                    train.activate(999999)
            finally:
                train.activate(None)
            self.assertFalse(query("SELECT id FROM rec_models WHERE active=1"))
