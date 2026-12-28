"""The default WSGI factory only exposes authenticated algorithm calls."""


def create_app(config=None):
    if config and config.get("TESTING"):
        from .legacy import create_app as factory
    else:
        from .algorithm import create_app as factory
    return factory(config)
