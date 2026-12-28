import unittest
from secrets import token_hex

from app.algorithm import create_app


class WorkerTest(unittest.TestCase):
    def setUp(self):
        token = token_hex(32)
        app = create_app({"TESTING": True, "ZHIFAN_TOKEN": token})
        self.assertTrue(app.config["ALGORITHM_READ_ONLY"])
        self.assertIsNone(app.secret_key)
        self.client = app.test_client()
        self.headers = {"Authorization": "Bearer " + token}

    def test_private_routes_only(self):
        for path in ("/", "/login", "/api/jobs", "/resume", "/static/jobs.js"):
            self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(
            self.client.post("/internal/v1/parse", json={}).status_code, 403
        )
        self.assertEqual(
            self.client.post(
                "/internal/v1/feedback", json={}, headers=self.headers
            ).status_code,
            400,
        )

    def test_computes_tags_without_a_user(self):
        data = {
            "jobs": [
                {
                    "city": "北京",
                    "title": "Java 后端实习生",
                    "requirements": "Java 和 Redis",
                    "responsibilities": "接口开发",
                }
            ]
        }
        result = self.client.post("/internal/v1/tags", json=data, headers=self.headers)
        self.assertEqual(result.status_code, 200)
        tags = result.json["rows"][0]
        self.assertEqual(tags["kind"], "intern")
        self.assertEqual(tags["category"], "技术")
        self.assertIn("Redis", tags["required"])
        self.assertNotIn("Set-Cookie", result.headers)
