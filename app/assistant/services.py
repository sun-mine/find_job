"""网申助手的数据校验与读取服务。"""
from ..career.repository import records

# Only explicitly reviewed fields are eligible for persistence. No page HTML or login data.
EXTRAS = {
    "gender", "birthday", "school", "major", "degree", "enroll", "graduate",
    "gpa", "language", "awards", "internCompany", "internRole", "internStart",
    "internEnd", "company", "role", "workStart", "workEnd", "project",
    "projectRole", "projectStart", "projectEnd",
}


def supplement(user_id):
    rows = records(user_id, "autofill", detail=True)
    return (rows[0]["payload"], rows[0]["id"]) if rows else ({}, 0)


def version_for(user_id, profile, version):
    if version == 0:
        return profile, "当前简历"
    rows = records(user_id, "version", item=version, detail=True)
    return (rows[0]["payload"], rows[0]["label"]) if rows else (None, None)


def valid_extra(data):
    return (isinstance(data, dict) and set(data) <= EXTRAS and
            all(isinstance(value, str) and len(value) <= 350 for value in data.values()))
