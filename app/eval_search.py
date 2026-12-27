"""Smoke ranking benchmark. Weak labels from job titles, never resume data."""

from time import perf_counter
from math import log2
from .discovery import retrieve, parse
from .portal.repository import query
from .catalog import ACTIVE
from .recommend.pipeline import run_pipeline
import json


def main():
    cases = []
    for w in "后训练 大模型 智能体 数据分析 数据开发 算法 推荐系统 搜索 语音 广告 前端 后端 测试开发 服务端 客户端 运维 机器学习 深度学习 自然语言处理 自动驾驶 计算机视觉 游戏 安全 风控 机器人 多模态".split():
        for city in [
            "",
            "上海",
            "北京",
            "深圳",
            "杭州",
            "广州",
            "成都",
            "南京",
            "武汉",
            "西安",
            "苏州",
            "重庆",
            "合肥",
        ]:
            gold = {
                (r["source"], r["source_job_id"])
                for r in query(
                    f"SELECT source,source_job_id FROM recruitment_jobs d WHERE {ACTIVE} AND instr(city_cn,%s)>0 AND instr(title,%s)>0",
                    (city, w),
                )
            }
            if gold:
                cases.append((city + w, gold))
    if not cases:
        print("没有可评测的在招岗位。")
        return
    results = {}
    for mode in ["like", "fulltext", "bm25", "semantic", "rrf", "fusion", "pipeline"]:
        stats = []
        for q, gold in cases:
            t = perf_counter()
            if mode == "pipeline":
                jobs = run_pipeline(None, {}, parse(q, []), "search")["jobs"]
                hits = [
                    i
                    for i, r in enumerate(jobs, 1)
                    if (r["source"], r["source_job_id"]) in gold
                ]
            else:
                docs, _ = retrieve(parse(q, []), mode=mode)
                hits = [
                    i
                    for i, r in enumerate(docs[:10], 1)
                    if (r["source"], r["job"]) in gold
                ]
            stats.append(
                (
                    len(hits) / len(gold),
                    sum(1 / log2(i + 1) for i in hits)
                    / sum(1 / log2(i + 1) for i in range(1, min(len(gold), 10) + 1)),
                    1 / hits[0] if hits else 0,
                    1000 * (perf_counter() - t),
                )
            )
        results[mode] = [
            round(sum(col) / len(stats), 4) for col in list(zip(*stats))[:3]
        ] + [round(sorted(r[-1] for r in stats)[int(0.95 * len(stats))], 2)]
        print(json.dumps(dict(n=len(cases), results=results)), flush=True)


if __name__ == "__main__":
    from app import create_app

    with create_app().app_context():
        main()
