"""Load settings from app/.env and the process environment."""
import os
from datetime import timedelta
from pathlib import Path

from dotenv import dotenv_values


def configure(app):
    env_file = Path(app.root_path) / ".env"
    settings = {**dotenv_values(env_file, interpolate=False, encoding="utf-8-sig"), **os.environ}
    tunnel = settings.get("ZHIFAN_TUNNEL") == "1" and settings.get("MYSQL_HOST") == "host.docker.internal"
    app.config.from_mapping(
        MYSQL_HOST=settings.get("MYSQL_HOST") or "127.0.0.1",
        MYSQL_PORT=int(settings.get("MYSQL_PORT") or "13306"),
        MYSQL_DATABASE=settings.get("MYSQL_DATABASE"),
        MYSQL_USER=settings.get("MYSQL_USER"),
        MYSQL_PASSWORD=settings.get("MYSQL_PASSWORD") or "",
        CUSTOM_BASE_URL=settings.get("CUSTOM_BASE_URL", ""),
        CUSTOM_API_KEY=settings.get("CUSTOM_API_KEY", ""),
        CUSTOM_MODEL=settings.get("CUSTOM_MODEL", ""),
        CUSTOM_AUTH_MODE=settings.get("CUSTOM_AUTH_MODE", "bearer"),
        CUSTOM_MODELS=settings.get("CUSTOM_MODELS", ""),
        ZHIFAN_URL=settings.get("ZHIFAN_URL", "").rstrip("/"),
        ZHIFAN_DEMO=settings.get("ZHIFAN_DEMO") == "1" and settings.get("MYSQL_DATABASE") == "zhifan_demo",
        ZHIFAN_TUNNEL=tunnel,
        ZHIFAN_TOKEN=settings.get("ZHIFAN_TOKEN", ""),
        ZHIFAN_MODULES=set(settings.get("ZHIFAN_MODULES", "").split(",")),
        RESUME_DIR=settings.get("RESUME_DIR") or str(Path(app.instance_path) / "resumes"),
        SECRET_KEY=settings.get("SECRET_KEY"),
        SESSION_COOKIE_NAME="zhifan_tunnel_session" if tunnel else "find_job_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=True,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
        SESSION_REFRESH_EACH_REQUEST=False,
    )
