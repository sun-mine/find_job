"""简历页面与附件接口的路由层。"""
import re

import click
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, send_file, session, url_for
from pymysql import MySQLError
from werkzeug.exceptions import RequestEntityTooLarge

from ..career.repository import records
from ..core.database import DatabaseConfigurationError
from ..core.security import allowed_transport, csrf_valid
from ..matching.rules import has_match_sections
from ..matching.services import requested_match_job
from . import repository, services
from .parser import (
    MAX_TEXT_CHARS,
    MAX_UPLOAD_BYTES,
    PERSONAL_FIELDS,
    SECTION_FIELDS,
    ResumeParseError,
    extract_resume,
    parse_resume,
)
from .services import FILE_NAME, MAX_PERSONAL_CHARS, TOKEN

resume = Blueprint("resume", __name__, cli_group=None)


@resume.before_request
def protect_resume():
    if not allowed_transport():
        abort(403, "请通过 HTTPS 或本机 SSH 隧道访问简历。")
    if not session.get("user_id"):
        return redirect(url_for("auth.login"))
    if request.method == "POST":
        request.max_content_length = (
            MAX_UPLOAD_BYTES + 128 * 1024 if request.endpoint == "resume.parse" else 512 * 1024
        )
        if not csrf_valid():
            abort(400, "表单已失效，请返回简历页后重试。")


@resume.after_request
def prevent_caching(response):
    response.cache_control.no_store = True
    return response


def editor(fields=None, version=0, *, preview=False, error=None, pasted="", status=200, attachment="", token=None):
    if token is None:
        token = request.form.get("upload_token", "") if request.method == "POST" and status != 413 else ""
    if not TOKEN.fullmatch(token):
        token = ""
    return render_template(
        "resume.html", fields=fields or {}, version=version, preview=preview or bool(token), error=error,
        attachment=attachment, upload_token=token,
        pasted=pasted, personal_fields=PERSONAL_FIELDS, section_fields=SECTION_FIELDS,
        max_text_chars=MAX_TEXT_CHARS, max_personal_chars=MAX_PERSONAL_CHARS, match_job=requested_match_job(),
    ), status


def saved_editor(**kwargs):
    try:
        profile, version = repository.get_resume(session["user_id"])
    except (DatabaseConfigurationError, MySQLError) as error:
        return database_error(error)
    fields = dict(profile.get("personal", {}))
    fields.update({key: "\n\n".join(entries) for key, entries in profile.get("sections", {}).items()})
    return editor(fields, version, attachment=profile.get("attachment", ""), token="", **kwargs)


def submitted_version():
    raw = request.form.get("version", "")
    if not raw.isascii() or not raw.isdecimal() or len(raw) > 10 or int(raw) > 4_294_967_295:
        abort(400, "简历表单已失效，请返回简历页后重试。")
    return int(raw)


@resume.get("/resume")
def view():
    return saved_editor()


@resume.get("/resume/version/<int:item>")
def version_preview(item):
    versions = records(session["user_id"], "version", detail=True, item=item)
    if not versions:
        abort(404)
    _, version = repository.get_resume(session["user_id"])
    profile = versions[0]["payload"]
    fields = dict(profile.get("personal", {}))
    fields.update({k: "\n\n".join(v) for k, v in profile["sections"].items()})
    return editor(fields, version, preview=True)


@resume.get("/resume/attachment")
def attachment():
    profile, _ = repository.get_resume(session["user_id"])
    name = profile.get("attachment", "")
    folder = services.storage(session["user_id"])
    if not FILE_NAME.fullmatch(name) or not (folder / name).is_file():
        abort(404)
    response = send_file(folder / name, as_attachment=True, mimetype="application/octet-stream")
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@resume.post("/resume/cancel")
def cancel():
    token = request.form.get("upload_token", "")
    if TOKEN.fullmatch(token):
        repository.lock_resume(session["user_id"])
        (services.storage(session["user_id"], True) / token).unlink(missing_ok=True)
    return redirect(url_for("resume.view", **requested_match_job()), code=303)


@resume.post("/resume/clear")
def clear():
    version = submitted_version()
    if request.form.get("confirm") != "clear":
        abort(400, "请先确认清空简历。")
    if not services.persist(session["user_id"], version, {}):
        return saved_editor(error="简历已在其他页面更改。请核对最新版后再清空。", status=409)
    from ..core.bridge import enabled, invoke, ServiceError
    if enabled("recommend"):
        try:
            invoke("recommendations/clear", {"user": session["user_id"]}, timeout=1)
        except ServiceError:
            # Changed resume version already invalidates any old cache entry.
            pass
    session.pop("match_after_resume", None)
    flash("已清空简历和附件。")
    return redirect(url_for("resume.view", **requested_match_job()), code=303)


@resume.post("/resume/parse")
def parse():
    version = submitted_version()
    upload = request.files.get("resume_file")
    pasted = request.form.get("resume_text", "").strip()
    try:
        has_file = bool(upload and upload.filename)
        if has_file == bool(pasted):
            raise ResumeParseError("请选择一个简历文件，或粘贴简历文字。")
        fields = parse_resume(extract_resume(upload) if has_file else pasted)
    except ResumeParseError as error:
        return saved_editor(error=str(error), pasted=pasted[:MAX_TEXT_CHARS], status=400)
    token = services.stage_upload(session["user_id"], upload, version) if has_file else ""
    if token is None:
        return saved_editor(error="简历已更新，请重新导入。", status=409)
    return editor(fields, version, preview=True, token=token)


@resume.post("/resume/save")
def save():
    version = submitted_version()
    fields = {
        key: request.form.get(key, "").replace("\r\n", "\n").replace("\r", "\n").strip()
        for key in (*PERSONAL_FIELDS, *SECTION_FIELDS)
    }
    if request.form.get("upload_token") and not re.search(r"[^\W_]", fields["name"]):
        return editor(fields, version, error="请补填简历姓名，用于保存附件。", status=400)
    if not any(fields.values()):
        return editor(fields, version, error="请至少填写一项简历信息。", status=400)
    if any(len(fields[key]) > MAX_PERSONAL_CHARS for key in PERSONAL_FIELDS):
        return editor(fields, version, error=f"个人信息每项最多 {MAX_PERSONAL_CHARS} 个字符。", status=400)
    if sum(map(len, fields.values())) > MAX_TEXT_CHARS:
        return editor(fields, version, error="简历文字超过 30,000 字符，请精简后重试。", status=400)

    profile = services.build_profile(fields)
    match_job = requested_match_job()
    if match_job and not has_match_sections(profile):
        return editor(fields, version, error="请补充至少一项经历、技能或教育信息，再查看匹配度。", status=400)
    try:
        saved = services.persist(session["user_id"], version, profile, request.form.get("upload_token", ""))
    except (DatabaseConfigurationError, MySQLError) as error:
        return database_error(error, fields, version)
    if not saved:
        return editor(fields, version, error="简历已在其他页面更新或临时附件已失效。请复制修改内容，重新打开简历后再试。", status=409)
    if match_job:
        session["match_after_resume"] = match_job
        return redirect(url_for("index", **match_job), code=303)
    flash("简历已保存。")
    return redirect(url_for("resume.view"), code=303)


@resume.errorhandler(OSError)
def storage_error(error):
    current_app.logger.warning("附件操作失败，错误代码 %s", error.errno)
    return saved_editor(error="附件操作失败，请核对简历状态后重试或联系管理员。", status=503)


@resume.errorhandler(RequestEntityTooLarge)
def upload_too_large(_error):
    return saved_editor(error="上传内容过大。简历文件最多 5 MB，文字最多 30,000 字符。", status=413)


@resume.errorhandler(DatabaseConfigurationError)
@resume.errorhandler(MySQLError)
def database_error(error, fields=None, version=0):
    code = error.args[0] if isinstance(error, MySQLError) and error.args else None
    current_app.logger.warning("简历数据库不可用，错误代码 %s", code)
    message = "简历服务暂时不可用，请检查 MySQL 连接后重试。"
    if code == 1146:
        message = "简历数据表尚未初始化，请运行 flask --app app init-resumes。"
    return editor(fields, version, error=message, status=503)


@resume.cli.command("init-resumes")
def init_resumes():
    """在现有 MySQL 数据库中初始化简历表。"""
    try:
        repository.ensure_resume_schema()
    except (DatabaseConfigurationError, MySQLError) as error:
        raise click.ClickException("无法初始化简历表，请检查 MySQL 配置、users 表和建表权限。") from error
    click.echo("简历数据表已就绪。")
