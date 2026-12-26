"""Application-wide JSON error handlers for database failures."""
from pymysql import MySQLError

from .database import DatabaseConfigurationError


def register(app):
    @app.errorhandler(DatabaseConfigurationError)
    def database_not_configured(error):
        return {"error": "请在 app/.env 中填写 MySQL 库名和账号。"}, 503

    @app.errorhandler(MySQLError)
    def database_error(error):
        code = error.args[0] if error.args else None
        app.logger.warning("MySQL 查询失败，错误代码 %s", code)
        if code == 1146:
            return {"error": "数据库里还没有岗位表。请先运行爬虫入库。"}, 503
        if code == 1054:
            return {"error": "请先运行 python crawl_jobs.py --migrate-only 升级岗位表。"}, 503
        if code in (2002, 2003, 2006, 2013):
            return {"error": "连接 MySQL 失败。请检查数据库地址和 SSH 隧道。"}, 503
        if code in (1044, 1045, 1049):
            return {"error": "请检查 app/.env 中的 MySQL 库名、账号、密码和访问权限。"}, 503
        return {"error": "暂时无法读取岗位，请检查后端的数据库配置。"}, 503
