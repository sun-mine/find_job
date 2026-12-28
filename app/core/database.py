"""Database layer shared by every feature package."""
import pymysql
from flask import current_app, g
from pymysql.cursors import DictCursor


class DatabaseConfigurationError(Exception):
    pass


def get_db():
    if "mysql" not in g:
        config = current_app.config
        if not config["MYSQL_DATABASE"] or not config["MYSQL_USER"]:
            raise DatabaseConfigurationError()
        g.mysql = pymysql.connect(
            host=config["MYSQL_HOST"],
            port=config["MYSQL_PORT"],
            database=config["MYSQL_DATABASE"],
            user=config["MYSQL_USER"],
            password=config["MYSQL_PASSWORD"],
            init_command="SET time_zone = '+08:00'",
            charset="utf8mb4",
            cursorclass=DictCursor,
            connect_timeout=5,
            read_timeout=config.get("MYSQL_READ_TIMEOUT", 10),
            write_timeout=10,
        )
        if config.get("ALGORITHM_READ_ONLY"):
            with g.mysql.cursor() as cursor:
                cursor.execute("SET SESSION TRANSACTION READ ONLY")
    return g.mysql


def close_db(_error):
    connection = g.pop("mysql", None)
    if connection is not None:
        connection.close()
