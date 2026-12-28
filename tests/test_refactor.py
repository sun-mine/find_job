import unittest
from unittest.mock import patch

from app.discovery import parse
from app.matching.rules import analyze_job
from app.career.agent import selection
from app.rank_service import create_rank_app
from app.recommend.pipeline import rank


class RefactorTest(unittest.TestCase):
    def test_query_and_internship_gates(self):
        filters = parse("帮我对比北京的3个Java后端实习，找出技能差距，给出面试建议", [])
        self.assertNotIn("差距", filters["keywords"])
        self.assertEqual(filters["limit"], 3)
        job = {"requirements": "在校学生，计算机相关专业优先。每周至少实习4天，连续实习不少于6个月。"}
        self.assertEqual(len(analyze_job(job, {})["gates"]), 2)
        for optional in ("在校生优先", "不限是否在校"):
            self.assertFalse(analyze_job({"requirements": optional}, {})["gates"])

    def test_receipt_scope_and_order(self):
        a = "a"*32
        b = "b"*32
        with patch("app.career.agent.query") as query:
            for bad in ([], ["unknown"], [a+".1"]*2, [a+".1", b+".2"]):
                self.assertIsNone(selection(1, bad))
            query.assert_not_called()
            query.return_value = [{"source":"demo", "source_job_id":str(i), "pos":i,
                                   "scene":"search"} for i in [1,2]]
            self.assertEqual(selection(1, [a+".2",a+".1"]), [("demo","2"),("demo","1")])
            self.assertEqual(query.call_args.args[1][0], 1)
            query.return_value = []
            self.assertIsNone(selection(2,[a+".1"]))

    def test_private_rank_service(self):
        token = "t"*32
        client = create_rank_app({"ZHIFAN_TOKEN": token, "TESTING": True}).test_client()
        path = "/internal/v1/rank"
        self.assertEqual(client.post(path,json={}).status_code,403)
        with patch("app.rank_service.calculate",return_value=None):
            r=client.post(path,json={"user":1,"version":"old"},headers={"Authorization":"Bearer "+token})
            self.assertEqual(r.status_code,409)

    def test_positive_threshold_stops_after_first_30_qualified(self):
        def attach(batch, profile, threshold):
            return [dict(d, detail=dict(score=90,gates=[])) for d in batch if d["id"]%2]
        rows = [dict(id=i,features=[0]*12,tags=[],company="x",title="y") for i in range(200)]
        with patch("app.recommend.pipeline.attach_jobs", side_effect=attach) as calls, \
             patch("app.recommend.pipeline.rerank",return_value=None):
            final, coarse, _, _ = rank(rows,{},dict(threshold=70,limit=10),
                                       dict(context=[]),dict(trees=[]),False)
            self.assertEqual(calls.call_count,2)
            self.assertEqual(coarse,30)
            self.assertEqual([r["id"] for r in final], list(range(1,20,2)))
