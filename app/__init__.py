import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import dotenv_values
from flask import Flask, make_response, redirect, render_template, request, session, url_for
from pymysql import MySQLError
from job_taxonomy import JOB_CATEGORIES, POPULAR_CITIES, RECRUITMENT_TYPES, mainland_locations

from .auth import allowed_transport, auth
from .db import DatabaseConfigurationError, close_db, daily_jobs, get_companies, get_job, is_superadmin, list_jobs
from .job_match import job_match, requested_match_job, valid_job_ref
from .resume import resume
from .career import career
from . import autofill  # Register sidebar routes before the blueprint is bound.
from .match_rules import ALIASES


PAGE_SIZE = 12


def public_job(row):
    for field in ("published_at", "source_updated_at"):
        value = row[field]
        row[field] = value.isoformat() if isinstance(value, date) else None
    if row.get("added_on"):
        row["added_on"] = row["added_on"].isoformat()
    row["recruitment_label"] = RECRUITMENT_TYPES.get(row["recruitment_type"], "待确认")
    return row


def public_url(value):
    try:
        parsed = urlsplit(value or "")
    except ValueError:
        return None
    if parsed.scheme in ("http", "https") and parsed.hostname and parsed.username is None:
        return value
    return None


def create_app(config=None):
    app = Flask(__name__)
    env_file = Path(__file__).with_name(".env")
    settings = {**dotenv_values(env_file, interpolate=False, encoding="utf-8-sig"), **os.environ}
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
        RESUME_DIR=settings.get("RESUME_DIR") or str(Path(app.instance_path) / "resumes"),
        SECRET_KEY=settings.get("SECRET_KEY"),
        SESSION_COOKIE_NAME="find_job_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=True,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
        SESSION_REFRESH_EACH_REQUEST=False,
    )
    if config:
        app.config.update(config)
    app.json.ensure_ascii = False
    app.teardown_appcontext(close_db)
    app.register_blueprint(auth)
    app.register_blueprint(career)
    app.register_blueprint(resume)
    app.register_blueprint(job_match)

    @app.get("/")
    def index():
        user_id = session.get("user_id")
        if not user_id or not allowed_transport():
            response = redirect(url_for("auth.login"))
            response.cache_control.no_store = True
            return response
        match_job = requested_match_job()
        match_after_resume = session.get("match_after_resume")
        if match_after_resume is not None:
            session.pop("match_after_resume")
        response = make_response(render_template(
            "index.html", recruitment_types=RECRUITMENT_TYPES, popular_cities=POPULAR_CITIES,
            superadmin=is_superadmin(user_id), match_job=match_job,
            resume_match=bool(match_job and match_job == match_after_resume),
        ))
        response.cache_control.no_store = True
        return response

    @app.get("/assistant")
    def assistant_guide():
        return render_template("assistant.html")

    @app.get("/api/jobs")
    def jobs():
        try:
            page = int(request.args.get("page", "1"))
        except ValueError:
            return {"error": "页码必须是正整数。"}, 400
        keyword = request.args.get("q", "").strip()
        company = request.args.get("company", "").strip()
        city = request.args.get("city", "").strip()
        recruitment_type = request.args.get("type", "").strip()
        category = request.args.get("category", "").strip()
        if page < 1:
            return {"error": "页码必须是正整数。"}, 400
        if len(keyword) > 80 or len(company) > 100 or len(city) > 80:
            return {"error": "搜索条件太长。"}, 400
        if recruitment_type and recruitment_type not in RECRUITMENT_TYPES:
            return {"error": "招聘类型无效。"}, 400
        if category and category not in JOB_CATEGORIES:
            return {"error": "岗位分类无效。"}, 400

        added = request.args.get("added", "")
        today = datetime.now(timezone(timedelta(hours=8))).date()
        try:
            added = date.fromisoformat(added) if added else None
            if added and (added > today or added.year < 1970):
                raise ValueError
        except ValueError:
            return {"error": "请选择有效的新增日期。"}, 400
        skills = request.args.getlist("skill")
        if len(skills) > 12 or any(skill.casefold() not in ALIASES for skill in skills):
            return {"error": "请选择至多 12 个有效技能。"}, 400
        skills = [ALIASES[skill.casefold()] for skill in skills]
        counts = daily_jobs()
        rows, total, page = list_jobs(keyword, company, mainland_locations(city) or city,
                                      page, PAGE_SIZE, recruitment_type, category, added, skills)
        return {
            "daily": [{"date": day.isoformat(), "total": counts.get(day, 0)}
                      for day in (today - timedelta(days=i) for i in reversed(range(7)))],
            "jobs": [public_job(row) for row in rows],
            "page": page,
            "page_size": PAGE_SIZE,
            "total": total,
        }

    @app.get("/api/jobs/companies")
    def companies():
        return {"companies": get_companies()}

    @app.get("/api/jobs/<source>/<source_job_id>")
    def job_detail(source, source_job_id):
        if not valid_job_ref(source, source_job_id):
            return {"error": "岗位不存在。"}, 404
        row = get_job(source, source_job_id)
        if row is None:
            return {"error": "岗位不存在。"}, 404
        row["apply_url"] = public_url(row["apply_url"])
        return public_job(row)

    @app.errorhandler(DatabaseConfigurationError)
    def database_not_configured(error):
        return {"error": "请在 app/.env 中填写 MySQL 库名和账号。"}, 503

    @app.errorhandler(MySQLError)
    def database_error(error):
        code = error.args[0] if error.args else None
        app.logger.warning("MySQL 查询失败，错误代码 %s", code)
        if code == 1146:
            return {"error": "数据库里还没有岗位表。请先运行爬虫入库。"}, 503
        if code == 1054:
            return {"error": "请先运行 python crawl_jobs.py --migrate-only 升级岗位表。"}, 503
        if code in (2002, 2003, 2006, 2013):
            return {"error": "连接 MySQL 失败。请检查数据库地址和 SSH 隧道。"}, 503
        if code in (1044, 1045, 1049):
            return {"error": "请检查 app/.env 中的 MySQL 库名、账号、密码和访问权限。"}, 503
        return {"error": "暂时无法读取岗位，请检查后端的数据库配置。"}, 503

    return app
