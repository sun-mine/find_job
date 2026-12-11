from ipaddress import ip_address
from secrets import compare_digest, token_urlsafe
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit

import click
from flask import Blueprint, current_app, redirect, render_template, request, session, url_for
from pymysql import MySQLError
from pymysql.err import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from .db import DatabaseConfigurationError, get_db


auth = Blueprint("auth", __name__)
LOCAL_ADDRESSES = {"127.0.0.1", "::1"}
LOCAL_HOSTS = LOCAL_ADDRESSES | {"localhost"}
USERNAME_LIMIT = 50
PASSWORD_LIMIT = 128
DUMMY_HASH = generate_password_hash(token_urlsafe())
ATTEMPT_LIMIT = 12
attempts_lock = Lock()
attempts = {}
attempts_window = -1


def allowed_transport():
    if request.is_secure:
        return True
    try:
        host = urlsplit(f"//{request.host}").hostname
    except ValueError:
        return False
    return host in LOCAL_HOSTS and request.remote_addr in LOCAL_ADDRESSES


def login_client_address():
    address = request.remote_addr or ""
    if request.is_secure and address in LOCAL_ADDRESSES and request.access_route:
        try:
            return str(ip_address(request.access_route[-1]))
        except ValueError:
            pass
    return address


def allow_login_attempt():
    global attempts_window

    address = login_client_address()
    with attempts_lock:
        window = int(monotonic() // 60)
        if window != attempts_window:
            attempts.clear()
            attempts_window = window
        if address not in attempts and len(attempts) >= 4096:
            return False
        count = attempts.get(address, 0)
        if count >= ATTEMPT_LIMIT:
            return False
        attempts[address] = count + 1
        return True


def csrf_valid():
    expected = session.get("csrf_token")
    submitted = request.form.get("csrf_token", "")
    return bool(expected) and compare_digest(expected.encode(), submitted.encode())


def login_page(error=None, status=200, username="", available=True):
    token = None
    if available:
        token = session.get("csrf_token")
        if not token:
            token = session["csrf_token"] = token_urlsafe(32)
    return render_template("login.html", error=error, username=username, csrf_token=token), status


@auth.before_request
def check_auth_request():
    if not allowed_transport():
        return login_page("请通过 HTTPS 或本机 SSH 隧道登录。", 403, available=False)
    if not current_app.secret_key:
        return login_page("登录服务尚未配置，请联系管理员。", 503, available=False)
    request.max_content_length = 8192


@auth.after_request
def prevent_caching(response):
    response.cache_control.no_store = True
    return response


@auth.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        if session.get("user_id"):
            return redirect(url_for("index"))
        return login_page()

    if not csrf_valid():
        return login_page("表单已失效，请重新提交。", 400)
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    if not allow_login_attempt():
        return login_page("尝试次数过多，请稍后再试。", 429, username[:USERNAME_LIMIT])
    if not (0 < len(username) <= USERNAME_LIMIT and 0 < len(password) <= PASSWORD_LIMIT):
        return login_page("请输入有效的用户名和密码。", 400, username[:USERNAME_LIMIT])

    with get_db().cursor() as cursor:
        cursor.execute("SELECT id, username, password_hs FROM users WHERE username = %s", (username,))
        user = cursor.fetchone()
    password_hash = user["password_hs"] if user else DUMMY_HASH
    try:
        password_matches = check_password_hash(password_hash, password)
    except ValueError:
        password_matches = False
    if not user or not password_matches:
        return login_page("用户名或密码不正确。", 401, username)

    session.clear()
    session.permanent = True
    session.update(user_id=user["id"], username=user["username"], csrf_token=token_urlsafe(32))
    return redirect(url_for("index"), code=303)


@auth.post("/logout")
def logout():
    if not csrf_valid():
        return login_page("表单已失效，请返回岗位页重试。", 400, available=False)
    session.clear()
    return redirect(url_for("index"), code=303)


@auth.errorhandler(DatabaseConfigurationError)
@auth.errorhandler(MySQLError)
def auth_database_error(error):
    current_app.logger.warning("登录数据库不可用，错误类型 %s", type(error).__name__)
    return login_page("登录服务暂时不可用，请稍后重试。", 503, available=False)


@auth.cli.command("create-user")
@click.argument("username")
def create_user(username):
    """为现有 users 表创建登录账号。"""
    username = username.strip()
    if not 0 < len(username) <= USERNAME_LIMIT:
        raise click.ClickException(f"用户名长度须为 1 至 {USERNAME_LIMIT} 个字符。")
    password = click.prompt("密码", hide_input=True, confirmation_prompt="确认密码")
    if not 12 <= len(password) <= PASSWORD_LIMIT:
        raise click.ClickException(f"密码长度须为 12 至 {PASSWORD_LIMIT} 个字符。")

    try:
        connection = get_db()
        with connection.cursor() as cursor:
            cursor.execute("INSERT INTO users (username, password_hs) VALUES (%s, %s)",
                           (username, generate_password_hash(password)))
        connection.commit()
    except IntegrityError as error:
        if error.args[0] == 1062:
            raise click.ClickException("该用户名已存在。") from error
        raise click.ClickException("写入账号失败，请检查 users 表结构。") from error
    except (MySQLError, DatabaseConfigurationError) as error:
        raise click.ClickException("无法写入账号，请检查 MySQL 配置和 users 表。") from error
    click.echo(f"登录账号已创建：{username}")
