"""Run inside the host-network algorithm container. No user writes or model calls."""

import json
import os
from http.client import HTTPConnection
from secrets import randbelow, token_hex

from app.algorithm import create_app
from app.core.database import get_db


def invoke(path, data=None):
    conn = HTTPConnection(
        "127.0.0.1", int(os.getenv("ZHIFAN_PORT", "18091")), timeout=15
    )
    try:
        conn.request(
            "GET" if data is None else "POST",
            "/internal/v1/" + path,
            None if data is None else json.dumps(data),
            {
                "Authorization": "Bearer " + os.environ["ZHIFAN_TOKEN"],
                "Content-Type": "application/json",
            },
        )
        response = conn.getresponse()
        assert response.status == 200, (path, response.status)
        return json.load(response)
    finally:
        conn.close()


def check():
    app = create_app()
    assert app.config["ALGORITHM_READ_ONLY"]
    assert app.test_client().get("/login").status_code == 404
    with app.app_context():
        user = 2_000_000_000 + randbelow(100_000_000)
        with get_db().cursor() as cursor:
            cursor.execute("SELECT @@session.transaction_read_only AS ro")
            assert cursor.fetchone()["ro"] == 1
            cursor.execute("SELECT 1 FROM users WHERE id=%s", (user,))
            assert not cursor.fetchone(), "Check requires an unused ID"
            cursor.execute("""SELECT COUNT(*) AS total,
                SUM(closed_at IS NULL AND city_cn <> '' AND job_category='技术') AS activeTechnical
                FROM recruitment_jobs""")
            counts = cursor.fetchone()
    summary = invoke("jobs/summary")
    assert summary == counts and summary["activeTechnical"] > 0, (summary, counts)
    print("Job counts verified", summary)
    payload = {"user": user, "version": token_hex(32)}
    try:
        first = invoke("recommendations", payload)
        second = invoke("recommendations", payload)
        assert first["cache"] == "miss" and second["cache"] == "hit"
        assert first["user"] == second["user"] == user
        assert first["version"] == second["version"] == payload["version"]
        assert first["batch"] == second["batch"] and first["batch"]["rows"]
        print("Ranking and cache verified", len(first["batch"]["rows"]), "jobs")
    finally:
        invoke("recommendations/clear", {"user": user})


if __name__ == "__main__":
    check()
