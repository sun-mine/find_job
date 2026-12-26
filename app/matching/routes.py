"""岗位匹配接口的路由层。"""
from flask import Blueprint, current_app, request, session
from pymysql import MySQLError
from werkzeug.exceptions import RequestEntityTooLarge

from ..core.database import DatabaseConfigurationError, close_db
from ..core.security import allow_attempt, allowed_transport, csrf_valid
from . import repository, services
from .rules import has_match_sections


job_match = Blueprint("job_match", __name__)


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
    if not services.valid_job_ref(source, source_job_id):
        return {"error": "岗位不存在。"}, 404
    job = repository.load_job(source, source_job_id)
    if job is None:
        return {"error": "岗位不存在。"}, 404
    profile, _version = repository.load_resume(user_id)
    close_db(None)
    if not has_match_sections(profile):
        return {"error": "请上传简历，或填写并保存经历、技能或教育信息后继续。", "code": "resume_required"}, 422
    result = services.analyze(job, profile)
    if not result["criteria"] and not result["gates"]:
        return {"error": "岗位描述里没有足够的要求可供分析。"}, 422
    if request.form.get("rules_only") != "1":
        if not allow_attempt("suggestions"):
            return {"error": "生成建议过于频繁，请稍后再试。"}, 429
        result = services.enhance(result, profile)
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
