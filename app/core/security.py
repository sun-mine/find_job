"""Request transport checks, CSRF validation and login rate limiting."""
from ipaddress import ip_address
from secrets import compare_digest
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit

from flask import current_app, request, session


LOCAL_ADDRESSES = {"127.0.0.1", "::1"}
LOCAL_HOSTS = LOCAL_ADDRESSES | {"localhost"}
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
    # Both local Docker configurations publish only on loopback. NAT changes remote_addr.
    local_docker = current_app.config.get("ZHIFAN_DEMO") or current_app.config.get("ZHIFAN_TUNNEL")
    return host in LOCAL_HOSTS and (request.remote_addr in LOCAL_ADDRESSES or local_docker)


def login_client_address():
    address = request.remote_addr or ""
    if request.is_secure and address in LOCAL_ADDRESSES and request.access_route:
        try:
            return str(ip_address(request.access_route[-1]))
        except ValueError:
            pass
    return address


def allow_attempt(operation="auth"):
    global attempts_window

    address = (operation, login_client_address())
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
