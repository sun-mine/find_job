"""岗位门户页面与查询接口的路由层。"""
from datetime import date, datetime, timedelta, timezone

from flask import make_response, redirect, render_template, request, session, url_for
from job_taxonomy import JOB_CATEGORIES, POPULAR_CITIES, RECRUITMENT_TYPES, mainland_locations

from ..accounts.repository import is_superadmin
from ..core.security import allowed_transport
from ..matching.rules import ALIASES
from ..matching.services import requested_match_job, valid_job_ref
from . import repository, services

PAGE_SIZE = 12


def register_portal(app):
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
        counts = repository.daily_jobs()
        rows, total, page = repository.list_jobs(
            keyword, company, mainland_locations(city) or city,
            page, PAGE_SIZE, recruitment_type, category, added, skills)
        return {
            "daily": [{"date": day.isoformat(), "total": counts.get(day, 0)}
                      for day in (today - timedelta(days=i) for i in reversed(range(7)))],
            "jobs": [services.public_job(row) for row in rows],
            "page": page,
            "page_size": PAGE_SIZE,
            "total": total,
        }

    @app.get("/api/jobs/companies")
    def companies():
        return {"companies": repository.get_companies()}

    @app.get("/api/jobs/<source>/<source_job_id>")
    def job_detail(source, source_job_id):
        if not valid_job_ref(source, source_job_id):
            return {"error": "岗位不存在。"}, 404
        row = repository.get_job(source, source_job_id)
        if row is None:
            return {"error": "岗位不存在。"}, 404
        row["apply_url"] = services.public_url(row["apply_url"])
        return services.public_job(row)
