"""Private, separate Gunicorn process. No browser routes, cookies or feedback writes."""
from secrets import compare_digest
from flask import Flask, request
from .core.config import configure
from .core.database import close_db
from .recommend.remote import calculate


def create_rank_app(config=None):
    app = Flask(__name__, static_folder=None)
    configure(app)
    app.config.update(config or {})
    app.config["MAX_CONTENT_LENGTH"] = 2048
    app.teardown_appcontext(close_db)

    @app.post("/internal/v1/rank")
    def rank():
        token = app.config["ZHIFAN_TOKEN"]
        if len(token) < 24 or not compare_digest(
                request.headers.get("Authorization", "").encode(), ("Bearer " + token).encode()):
            return "", 403
        data = request.get_json()
        if not isinstance(data, dict) or type(data.get("user")) is not int or data["user"] < 1:
            return "", 400
        return calculate(data["user"], data.get("version")) or ("", 409)

    return app
