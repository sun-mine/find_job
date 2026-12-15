"""账号与权限的数据库层。"""
from pymysql.err import ProgrammingError

from ..core.database import get_db

CREATE_USER_SUPERADMINS = """
CREATE TABLE IF NOT EXISTS user_superadmins (
    user_id BIGINT UNSIGNED NOT NULL,
    PRIMARY KEY (user_id),
    CONSTRAINT fk_superadmin_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""


def find_user(username):
    with get_db().cursor() as cursor:
        cursor.execute("SELECT id, username, password_hs FROM users WHERE username = %s", (username,))
        return cursor.fetchone()


def create_account(username, password_hash, *, superadmin=False):
    connection = get_db()
    with connection.cursor() as cursor:
        if superadmin:
            cursor.execute(CREATE_USER_SUPERADMINS)
        cursor.execute("INSERT INTO users (username, password_hs) VALUES (%s, %s)", (username, password_hash))
        user_id = cursor.lastrowid
        if superadmin:
            cursor.execute("INSERT INTO user_superadmins (user_id) VALUES (%s)", (user_id,))
    connection.commit()
    return user_id


def is_superadmin(user_id):
    try:
        with get_db().cursor() as cursor:
            cursor.execute("SELECT 1 FROM user_superadmins WHERE user_id = %s", (user_id,))
            return cursor.fetchone() is not None
    except ProgrammingError as error:
        if error.args[0] == 1146:
            return False
        raise
