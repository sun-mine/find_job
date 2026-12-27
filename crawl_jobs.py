import progress
import argparse
import getpass
import os
import sys
from dataclasses import astuple, replace
from pathlib import Path

from job_schema import ensure_job_schema
from job_sources import SOURCES, STUDENT_SOURCES, SourceError
from job_taxonomy import JOB_CATEGORIES, RECRUITMENT_TYPES, classify_category, classify_recruitment, mainland_locations


BATCH_SIZE = 50

UPSERT_JOB = """
INSERT INTO recruitment_jobs (
    source, source_job_id, company, title, city, published_at,
    source_updated_at, apply_url, responsibilities, requirements, recruitment_type, job_category, city_cn
)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON DUPLICATE KEY UPDATE
    skill_tags = IF(title <> VALUES(title) OR requirements <> VALUES(requirements)
                    OR responsibilities <> VALUES(responsibilities), NULL, skill_tags),
    missing_since = NULL, closed_at = NULL,
    company = VALUES(company),
    title = VALUES(title),
    city = VALUES(city),
    published_at = COALESCE(VALUES(published_at), published_at),
    source_updated_at = COALESCE(VALUES(source_updated_at), source_updated_at),
    apply_url = VALUES(apply_url),
    responsibilities = COALESCE(NULLIF(VALUES(responsibilities), ''), responsibilities),
    requirements = COALESCE(NULLIF(VALUES(requirements), ''), requirements),
    recruitment_type = VALUES(recruitment_type),
    job_category = VALUES(job_category),
    city_cn = VALUES(city_cn),
    last_seen_at = CURRENT_TIMESTAMP
"""


def save_jobs(connection, jobs):
    if connection is not None and jobs:
        with connection.cursor() as cursor:
            cursor.executemany(UPSERT_JOB, [astuple(job) for job in jobs])
        from pymysql.cursors import DictCursor
        with connection.cursor(DictCursor) as cursor:
            cursor.execute("SHOW COLUMNS FROM recruitment_jobs LIKE 'search_hash'")
            if cursor.fetchone():
                # A standalone crawler may only have the minimal crawler dependencies.
                try:
                    from app.catalog import refresh_terms
                except ModuleNotFoundError as error:
                    if error.name not in {"app", "flask", "pypdf", "defusedxml"}:
                        raise
                    print("未安装 Web 依赖，分词将在定时索引任务中补齐。", file=sys.stderr)
                else:
                    refresh_terms(cursor, [(job.source, job.source_job_id) for job in jobs])
        connection.commit()


def run_feed(connection, feed, name, limit, selected_type, selected_category):
    action = "验证" if connection is None else "写入或更新"
    failed = False
    batch = []
    saved = complete = technical = skipped = 0
    def flush_page():
        nonlocal saved
        if batch:
            save_jobs(connection,batch)
            saved+=len(batch)
            batch.clear()
    if progress.current.get():
        progress.current.get().flush=flush_page
    print(f"开始抓取{name}。", flush=True)
    try:
        for job in feed:
            domestic = mainland_locations(job.city)
            if job.source == "bytedance":
                kind, category = job.recruitment_type, job.job_category
            else:
                kind = classify_recruitment(job.title, job.recruitment_type)
                category = classify_category(job.title, job.job_category)
            if (not domestic or not job.title or not (job.responsibilities or job.requirements)
                    or (selected_type != "all" and selected_type != kind)
                    or (selected_category and selected_category != category)):
                skipped += 1
                continue
            batch.append(replace(job, recruitment_type=kind, job_category=category, city_cn=domestic))
            complete += bool(job.responsibilities and job.requirements)
            technical += category == "技术"
            if len(batch) == BATCH_SIZE:
                save_jobs(connection, batch)
                saved += len(batch)
                batch.clear()
                print(f"{name}累计{action} {saved} 条。", flush=True)
            if limit is not None and saved + len(batch) >= limit:
                break
    except (SourceError, OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(f"{name}抓取中断：{error}", file=sys.stderr, flush=True)
        failed = True

    save_jobs(connection, batch)
    saved += len(batch)
    print(f"{name}：{action} {saved} 条，其中技术岗 {technical} 条，完整双段 JD {complete} 条。"
          f"跳过 {skipped} 条不符合条件的记录。", flush=True)
    return saved, failed


def check_missing(connection, started, completed):
    # Only compare complete company scans. A partial failure or a sharp count drop
    # leaves the previous state untouched. Reappearing jobs reopen on upsert.
    with connection.cursor() as cursor:
        for key in completed:
            company = SOURCES[key][0] if key != "bytedance" else "字节跳动"
            cursor.execute("""
                SELECT COUNT(*), SUM(last_seen_at >= %s) FROM recruitment_jobs
                WHERE company=%s AND job_category='技术' AND closed_at IS NULL
            """, (started, company))
            total, seen = cursor.fetchone()
            if not seen or seen < total * 0.6:
                continue
            cursor.execute("""
                UPDATE recruitment_jobs SET
                    closed_at = IF(missing_since < CURRENT_DATE, CURRENT_TIMESTAMP, NULL),
                    missing_since = COALESCE(missing_since, CURRENT_DATE)
                WHERE company=%s AND job_category='技术' AND last_seen_at < %s AND closed_at IS NULL
            """, (company, started))
    connection.commit()


def run_sources(connection, source, limit, recruitment_type, category):
    complete = set()
    if connection and limit is None and recruitment_type == "all" and category == "技术":
        with connection.cursor() as cursor:
            cursor.execute("SELECT CURRENT_TIMESTAMP")
            started = cursor.fetchone()[0]
        complete = set(SOURCES) if source == "all" else {source}
    failed = False
    total_jobs = 0
    action = "验证" if connection is None else "写入或更新"
    channels = RECRUITMENT_TYPES if recruitment_type == "all" else (recruitment_type,)
    for channel in channels:
        for key, (name, crawl) in SOURCES.items():
            if source not in ("all", key):
                continue
            if channel == "social" and key == "kuaishou":
                continue  # The public campus feed covers internships and graduate roles only.
            if channel == "social":
                feed = crawl(None)
            elif key in STUDENT_SOURCES:
                feed = STUDENT_SOURCES[key](None, channel)
            else:
                continue
            selected_type = "all" if recruitment_type == "all" and channel == "social" else channel
            root=os.getenv('CRAWL_STATE_DIR')
            cp=None
            if root and connection and limit is None and category=='技术' and key!='bytedance':
                cp=progress.Checkpoint(Path(root)/f'{key}-{channel}-{selected_type}.json')
                if cp.resumed:
                    complete.discard(key)
                    print(f'{name} 断点恢复，第 {cp.page} 页；跳过本轮下线判断。',flush=True)
            token=progress.current.set(cp)
            try:
                saved, had_error = run_feed(connection, feed, f"{name} {RECRUITMENT_TYPES[channel]}",
                                            limit, selected_type, category)
                if cp and not had_error:cp.finish()
            finally:
                progress.current.reset(token)
            total_jobs += saved
            failed |= had_error
            if had_error or not saved:
                complete.discard(key)
    complete.discard("bytedance")  # Related positions only, never a complete source scan.
    if complete:
        check_missing(connection, started, complete)
    print(f"合计{action} {total_jobs} 条岗位。", flush=True)
    return int(failed)


def main():
    parser = argparse.ArgumentParser(description="抓取中国大陆岗位和 JD，支持社招、实习、校招。")
    parser.add_argument("--source", choices=("all", *SOURCES), default="all", help="默认抓取所有已接入公司。")
    parser.add_argument("--type", choices=("all", *RECRUITMENT_TYPES), default="all", help="默认先抓实习，再抓校招和社招。")
    parser.add_argument("--category", choices=JOB_CATEGORIES, default="技术", help="默认仅写入技术岗。")
    parser.add_argument("--limit", type=int, help="每个来源和招聘类型最多保留的岗位数。")
    parser.add_argument("--dry-run", action="store_true", help="抓取并验证 JD，不连接 MySQL。")
    parser.add_argument("--migrate-only", action="store_true", help="升级岗位表并补齐既有数据的分类。")
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    parser.add_argument("--database")
    parser.add_argument("--user")
    args = parser.parse_args()
    if args.source == "kuaishou" and args.type == "social":
        parser.error("快手当前收录校招和实习。")
    if args.limit is not None and args.limit < 1:
        parser.error("--limit 必须大于 0。")
    if args.type in ("intern", "campus") and args.source not in ("all", *STUDENT_SOURCES):
        parser.error("该来源尚未接入实习或校招渠道。")
    if args.dry_run:
        if args.migrate_only:
            parser.error("--migrate-only 和 --dry-run 不能一起使用。")
        return run_sources(None, args.source, args.limit, args.type, args.category)
    try:
        import pymysql
        from dotenv import dotenv_values
    except ImportError:
        parser.error("请先运行 python -m pip install -r requirements.txt。")

    config_file = Path(__file__).with_name("app") / ".env"
    settings = {**dotenv_values(config_file, interpolate=False, encoding="utf-8-sig"), **os.environ}
    args.host = args.host or settings.get("MYSQL_HOST") or "127.0.0.1"
    try:
        args.port = args.port if args.port is not None else int(settings.get("MYSQL_PORT") or "13306")
    except ValueError:
        parser.error("MYSQL_PORT 必须是有效的端口号。")
    if not 1 <= args.port <= 65535:
        parser.error("--port 必须介于 1 和 65535 之间。")
    args.database = args.database or settings.get("MYSQL_DATABASE")
    args.user = args.user or settings.get("MYSQL_USER")

    interactive = sys.stdin.isatty()
    if interactive:
        args.database = args.database or input("MySQL 目标数据库名：").strip()
        args.user = args.user or input("MySQL 用户名：").strip()
    if not args.database or not args.user:
        parser.error("请提供 --database 和 --user，或设置 MYSQL_DATABASE 和 MYSQL_USER。")

    password = settings.get("MYSQL_PASSWORD")
    if password is None:
        if not interactive:
            parser.error("请在交互终端输入密码，或配置 MYSQL_PASSWORD。")
        password = getpass.getpass("MySQL 密码：")

    try:
        with pymysql.connect(
            host=args.host, port=args.port, database=args.database, user=args.user,
            password=password, charset="utf8mb4", connect_timeout=8,
            read_timeout=15, write_timeout=15,
        ) as connection:
            updated = ensure_job_schema(connection)
            print(f"已连接 {args.host}:{args.port} 的 {args.database}.recruitment_jobs。", flush=True)
            if updated or args.migrate_only:
                print(f"已补齐 {updated} 条既有岗位的招聘类型、分类和地点。", flush=True)
            if args.migrate_only:
                return 0
            return run_sources(connection, args.source, args.limit, args.type, args.category)
    except (pymysql.MySQLError, RuntimeError) as error:
        print(f"MySQL 错误：{error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
