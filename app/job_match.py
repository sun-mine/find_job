from flask import Blueprint, current_app, request, session
from pymysql import MySQLError
from werkzeug.exceptions import RequestEntityTooLarge

from .auth import allow_attempt, allowed_transport, csrf_valid
from .db import DatabaseConfigurationError, close_db, get_job, get_resume
from .match_llm import refine_suggestions
from .match_rules import analyze_job, has_match_sections


job_match = Blueprint("job_match", __name__)


def valid_job_ref(source, source_job_id):
    return (0 < len(source) <= 24 and 0 < len(source_job_id) <= 80
            and source.isascii() and source_job_id.isascii())


def requested_match_job():
    source = request.args.get("match_source", "")
    job_id = request.args.get("match_job_id", "")
    if not valid_job_ref(source, job_id):
        return {}
    if any(not part.isprintable() or part in {".", ".."} or "/" in part or "\\" in part
           for part in (source, job_id)):
        return {}
    return {"match_source": source, "match_job_id": job_id}


@job_match.after_request
def prevent_caching(response):
    response.cache_control.no_store = True
    return response


@job_match.post("/api/jobs/<source>/<source_job_id>/match")
def match(source, source_job_id):
    if not allowed_transport():
        return {"error": "请通过 HTTPS 或本机 SSH 隧道分析简历。"}, 403
    user_id = session.get("user_id")
    if not user_id:
        return {"error": "登录后才能分析简历，请重新登录。"}, 401
    request.max_content_length = 8192
    if not csrf_valid():
        return {"error": "表单已失效，请刷新页面后重试。"}, 400
    if not valid_job_ref(source, source_job_id):
        return {"error": "岗位不存在。"}, 404
    job = get_job(source, source_job_id)
    if job is None:
        return {"error": "岗位不存在。"}, 404
    profile, _version = get_resume(user_id)
    close_db(None)
    if not has_match_sections(profile):
        return {"error": "请上传简历，或填写并保存经历、技能或教育信息后继续。", "code": "resume_required"}, 422
    result = analyze_job(job, profile)
    if not result["criteria"] and not result["gates"]:
        return {"error": "岗位描述里没有足够的要求可供分析。"}, 422
    result["suggestion_source"] = "rules"
    if request.form.get("rules_only") != "1":
        if not allow_attempt("suggestions"):
            return {"error": "生成建议过于频繁，请稍后再试。"}, 429
        result["suggestion_source"] = refine_suggestions(result["suggestions"], profile.get("personal", {}))
    return result


@job_match.errorhandler(RequestEntityTooLarge)
def request_too_large(_error):
    return {"error": "分析请求内容过大。"}, 413


@job_match.errorhandler(DatabaseConfigurationError)
@job_match.errorhandler(MySQLError)
def database_error(error):
    code = error.args[0] if isinstance(error, MySQLError) and error.args else None
    current_app.logger.warning("岗位匹配读取数据库失败，错误代码 %s", code)
    return {"error": "暂时无法读取岗位或简历，请检查 MySQL 连接后重试。"}, 503
