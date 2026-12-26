"""账号规则校验。"""

USERNAME_LIMIT = 50


def new_account_error(username, password):
    if not 0 < len(username) <= USERNAME_LIMIT:
        return f"用户名长度须为 1 至 {USERNAME_LIMIT} 个字符。"
    if not password:
        return "请输入密码。"
    return None
