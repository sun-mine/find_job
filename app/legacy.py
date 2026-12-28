"""Application factory: configuration, blueprints and shared error handlers."""
from flask import Flask

def create_app(config=None):
    from .accounts.routes import auth
    from .assistant.routes import register_assistant
    from .career.routes import career
    from .core import errors
    from .core.config import configure
    from .core.database import close_db
    from .matching.routes import job_match
    from .portal.routes import register_portal
    from .resumes.routes import resume
    app = Flask(__name__)
    configure(app)
    if config:
        app.config.update(config)
    app.json.ensure_ascii = False
    app.teardown_appcontext(close_db)
    app.register_blueprint(auth)
    app.register_blueprint(career)
    app.register_blueprint(resume)
    app.register_blueprint(job_match)
    register_portal(app)
    register_assistant(app)
    errors.register(app)
    return app
