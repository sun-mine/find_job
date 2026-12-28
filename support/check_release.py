"""Run inside the production Web container. No database writes or model requests."""
import json
from secrets import randbelow
from urllib.request import Request, urlopen

from app import create_app
from app.core.bridge import invoke
from app.core.database import get_db
from app.recommend.remote import versions


def check():
    app = create_app()
    config = app.config
    assert not config["ZHIFAN_DEMO"] and config["SECRET_KEY"]
    assert {"preferences", "recommend", "agent", "applications", "coach", "warm"} <= config["ZHIFAN_MODULES"]
    with app.app_context():
        db = get_db()
        user = 2_000_000_000 + randbelow(100_000_000)
        with db.cursor() as cursor:
            cursor.execute("START TRANSACTION READ ONLY")
            cursor.execute("SELECT 1 FROM users WHERE id=%s", (user,))
            assert not cursor.fetchone(), "Check requires an unused ID"
            cursor.execute("""SELECT COUNT(*) AS total,
                SUM(closed_at IS NULL AND city_cn <> '' AND job_category='技术') AS activeTechnical
                FROM recruitment_jobs""")
            counts = cursor.fetchone()
        version, _ = versions(user)
        db.rollback()
        request = Request(config["ZHIFAN_URL"] + "/internal/v1/jobs/summary",
                          headers={"Authorization": "Bearer " + config["ZHIFAN_TOKEN"]})
        with urlopen(request, timeout=10) as response:
            summary = json.load(response)
        assert summary == counts and summary["activeTechnical"] > 0, (summary, counts)
        print("Job counts verified", summary, flush=True)
        # Only compute a candidate batch. Do not issue impressions or use an account.
        payload = {"user": user, "version": version}
        try:
            first = invoke("recommendations", payload, timeout=10)
            second = invoke("recommendations", payload, timeout=10)
            assert first["cache"] == "miss" and second["cache"] == "hit"
            assert first["user"] == second["user"] == user
            assert first["version"] == second["version"] == version
            assert first["batch"] == second["batch"] and first["batch"]["rows"]
            print("Ranking and cache verified", len(first["batch"]["rows"]), "jobs")
        finally:
            invoke("recommendations/clear", {"user": user})


if __name__ == "__main__":
    check()
