import os
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import dotenv_values
from flask import Flask, make_response, render_template, request, session
from pymysql import MySQLError
from job_taxonomy import JOB_CATEGORIES, POPULAR_CITIES, RECRUITMENT_TYPES, mainland_locations

from .auth import allowed_transport, auth
from .db import DatabaseConfigurationError, close_db, get_companies, get_job, list_jobs


PAGE_SIZE = 12


def public_job(row):
    for field in ("published_at", "source_updated_at"):
        value = row[field]
        row[field] = value.isoformat() if isinstance(value, date) else None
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
        SECRET_KEY=settings.get("SECRET_KEY"),
        SESSION_COOKIE_NAME="find_job_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=True,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        SESSION_REFRESH_EACH_REQUEST=False,
    )
    if config:
        app.config.update(config)
    app.json.ensure_ascii = False
    app.teardown_appcontext(close_db)
    app.register_blueprint(auth)

    @app.get("/")
    def index():
        signed_in = bool(session.get("user_id")) and allowed_transport()
        response = make_response(render_template(
            "index.html", recruitment_types=RECRUITMENT_TYPES, popular_cities=POPULAR_CITIES,
            signed_in=signed_in,
        ))
        if signed_in:
            response.cache_control.no_store = True
        return response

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

        rows, total, page = list_jobs(keyword, company, mainland_locations(city) or city,
                                      page, PAGE_SIZE, recruitment_type, category)
        return {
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
        if not source.isascii() or not source_job_id.isascii() or len(source) > 24 or len(source_job_id) > 80:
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
