"""匹配所需的岗位与简历读取。"""
from ..portal.repository import get_job
from ..resumes.repository import get_resume


def load_job(source, source_job_id):
    return get_job(source, source_job_id)


def load_resume(user_id):
    return get_resume(user_id)
