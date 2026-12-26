from unittest import TestCase
from app.discovery import parse, affinity, concepts
from app.catalog import deadline, links


class SearchTest(TestCase):
    def test_parse(self):
        a = parse("上海推荐系统校招，近7天，不要广告", [])
        self.assertIn("推荐系统", a["keywords"])
        self.assertEqual(
            (a["kind"], a["days"], a["cities"], a["exclude"]),
            ("campus", 7, ["上海"], ["广告"]),
        )

    def test_ai_filters(self):
        from unittest.mock import patch
        q = "请对比北京和上海的3个后训练实习岗位，给出面试建议"
        with patch("app.discovery.ask", return_value=dict(days=30,year=2027,cities=["广州"],keywords=["数据标注","后训练"])):
            a = parse(q, [], True)
        self.assertEqual((a["keywords"],a["days"],a["year"],a["limit"]),(["后训练"],0,"",3))
        self.assertEqual(set(a["cities"]),{"北京","上海"})

    def test_year(self):
        a = parse("北京或上海，2028届，腾讯后训练实习", ["腾讯"])
        self.assertEqual(a["year"], "2028")
        self.assertEqual(a["companies"], ["腾讯"])
        self.assertEqual(set(a["cities"]), {"北京", "上海"})

    def test_features(self):
        self.assertIn("agent", concepts("智能体"))
        self.assertGreater(affinity({"python"})["python"], 0.99)

    def test_deadline(self):
        self.assertEqual(deadline("报名截止：2027年4月15日"), "2027-04-15")
        self.assertEqual(deadline("申请截止：2027-04-31"), "")

    def test_canonical(self):
        self.assertEqual(
            links("https://x.cn/job/1?utm_source=ab"), links("https://x.cn/job/1")
        )
        self.assertNotEqual(
            links("https://x.cn/job?id=1"), links("https://x.cn/job?id=2")
        )


class PageTest(TestCase):
    def test_checkpoint(self):
        import progress, tempfile
        from job_sources import paginated_rows
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "feed"
            cp = progress.Checkpoint(file)
            tok = progress.current.set(cp)
            calls = []

            def fetch(page):
                calls.append(page)
                return [{"id": page}], 3

            try:
                feed = paginated_rows(fetch, "id", None)
                self.assertEqual(next(feed)["id"], 1)
                self.assertEqual(next(feed)["id"], 2)
                other = progress.Checkpoint(file)
                self.assertTrue(other.resumed)
                progress.current.set(other)
                self.assertEqual(
                    list(paginated_rows(fetch, "id", None)), [{"id": 2}, {"id": 3}]
                )
                self.assertEqual(calls, [1, 2, 2, 3])
            finally:
                progress.current.reset(tok)
