"""Start the local application against the existing SSH tunnel, without migrations."""
import os
from pathlib import Path
from secrets import token_urlsafe
import subprocess

from dotenv import dotenv_values
import pymysql

root = Path(__file__).resolve().parents[1]
settings = dotenv_values(root / "app" / ".env", interpolate=False, encoding="utf-8-sig")
if settings.get("MYSQL_HOST") not in {"127.0.0.1", "localhost"}:
    raise SystemExit("Set MYSQL_HOST=127.0.0.1 in app/.env for a local tunnel")
required = {"users", "recruitment_jobs", "user_resumes", "job_tracks", "career_records", "career_digest",
            "career_preferences", "search_events", "search_postings", "rec_models", "rec_results", "rec_actions"}
with pymysql.connect(host="127.0.0.1", port=int(settings["MYSQL_PORT"]), database=settings["MYSQL_DATABASE"],
                     user=settings["MYSQL_USER"], password=settings["MYSQL_PASSWORD"],
                     connect_timeout=5, read_timeout=8) as db:
    with db.cursor() as cursor:
        cursor.execute("START TRANSACTION READ ONLY")
        cursor.execute("SHOW TABLES")
        missing = required - {row[0] for row in cursor.fetchall()}
        if missing:
            raise SystemExit("Missing required tables: " + ", ".join(sorted(missing)))
        db.rollback()
secrets = root / ".tunnel.env"
if not secrets.exists():
    with secrets.open("x", encoding="utf-8") as file:
        for name in ("TUNNEL_SECRET", "ZHIFAN_TOKEN"):
            file.write(f"{name}={token_urlsafe(32)}\n")
    secrets.chmod(0o600)
env = os.environ.copy()
for name in ("MYSQL_PORT", "MYSQL_USER", "MYSQL_DATABASE", "MYSQL_PASSWORD", "CUSTOM_BASE_URL",
             "CUSTOM_API_KEY", "CUSTOM_MODEL", "CUSTOM_MODELS", "CUSTOM_AUTH_MODE"):
    env[name] = settings.get(name) or ""
(root / "data" / "resumes").mkdir(parents=True, exist_ok=True)
subprocess.run(["docker", "compose", "--env-file", ".tunnel.env", "-f", "compose.tunnel.yaml",
                "up", "--build", "-d"], cwd=root, env=env, check=True)
