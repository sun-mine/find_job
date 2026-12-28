"""Authenticated, bounded calls to the private Spring service."""
import json
from urllib.error import HTTPError
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
from flask import current_app


class RejectRedirects(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class ServiceError(Exception):
    def __init__(self, status=503):
        self.status = status


def enabled(name):
    return name in current_app.config["ZHIFAN_MODULES"]


def invoke(path, body, timeout=5):
    config = current_app.config
    url, token = config["ZHIFAN_URL"], config["ZHIFAN_TOKEN"]
    if not url or len(token) < 24:
        raise ServiceError()
    req = Request(url + "/internal/v1/" + path, json.dumps(body, ensure_ascii=False).encode(),
                  {"Content-Type": "application/json", "Authorization": "Bearer " + token})
    try:
        with build_opener(ProxyHandler({}), RejectRedirects()).open(req, timeout=timeout) as response:
            return json.loads(response.read(2_000_000))
    except HTTPError as e:
        raise ServiceError(e.code if e.code in (400, 403, 404, 409, 429) else 503) from e
    except (ValueError, OSError) as e:
        raise ServiceError() from e
