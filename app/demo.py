"""Initialize a separate local Compose demo using synthetic jobs only."""
import os
from werkzeug.security import generate_password_hash
from job_schema import CREATE_TABLE
from crawl_jobs import UPSERT_JOB
from .legacy import create_app
from .accounts.repository import create_account, find_user
from .catalog import rebuild
from .core.database import get_db
from .portal.repository import refresh_skills
from .resumes.repository import ensure_resume_schema, save_resume


def initialize():
    db = get_db()
    with db.cursor() as cursor:
        cursor.execute("""CREATE TABLE IF NOT EXISTS users (
            id BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT, username VARCHAR(50) UNIQUE NOT NULL,
            password_hs VARCHAR(255) NOT NULL) CHARACTER SET utf8mb4""")
        cursor.execute(CREATE_TABLE)
    ensure_resume_schema()
    if not find_user("demo"):
        uid = create_account("demo", generate_password_hash(os.environ["DEMO_PASSWORD"]), superadmin=True)
        save_resume(uid, 0, {"personal": {"target_role": "Java 后端"},
                            "sections": {"projects": ["使用 Java 与 MySQL 开发招聘推荐平台"]}})
    with db.cursor() as cursor:
        cursor.execute("SELECT 1 FROM recruitment_jobs LIMIT 1")
        if not cursor.fetchone():
            for i in range(120):
                skill = ("Java Spring Boot", "Java Redis", "Python Agent", "Java MySQL", "Java Docker")[i % 5]
                city = ("北京", "上海", "深圳")[i % 3]
                title = ("岗位匹配", "搜索推荐", "数据研发", "智能助手", "后端研发", "数据服务", "人才平台")[i % 7]
                cursor.execute(UPSERT_JOB, ("demo", str(i+1), f"模拟公司 {i%11+1}",
                    f"{skill.split()[0]} {title}实习生 {i+1}", city, None, None, "",
                    f"参与{title}模块开发与接口联调，编写单元测试。",
                    f"在校学生，计算机相关专业优先。熟悉 {skill}。每周至少实习4天，连续实习不少于6个月。",
                    "intern", "技术", city))
    db.commit()
    refresh_skills()
    rebuild()


if __name__ == "__main__":
    if os.getenv("MYSQL_DATABASE") != "zhifan_demo" or os.getenv("MYSQL_HOST") != "db":
        raise SystemExit("Only run inside the isolated demo stack")
    with create_app().app_context():
        initialize()
