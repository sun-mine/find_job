"""Smoke ranking benchmark. Weak labels from job titles, never resume data."""

from contextlib import closing
from time import perf_counter
from math import log2
from .discovery import retrieve, parse
from .catalog import reader
import json


def main():
    with closing(reader()) as db:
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
                    r[0]
                    for r in db.execute(
                        "SELECT id FROM docs WHERE NOT closed AND instr(city,?)>0 AND instr(title,?)>0",
                        (city, w),
                    )
                }
                if gold:
                    cases.append((city + w, gold))
        results = {}
        for mode in ["like", "bm25", "semantic", "rrf", "fusion"]:
            stats = []
            for q, gold in cases:
                t = perf_counter()
                docs, _ = retrieve(db, parse(q, []), mode=mode)
                hits = [i for i, r in enumerate(docs[:10], 1) if r["id"] in gold]
                stats.append(
                    (
                        len(hits) / len(gold),
                        sum(1 / log2(i + 1) for i in hits)
                        / sum(
                            1 / log2(i + 1) for i in range(1, min(len(gold), 10) + 1)
                        ),
                        1 / hits[0] if hits else 0,
                        1000 * (perf_counter() - t),
                    )
                )
            results[mode] = [
                round(sum(col) / len(stats), 4) for col in list(zip(*stats))[:3]
            ] + [round(sorted(r[-1] for r in stats)[int(0.95 * len(stats))], 2)]
            print(json.dumps(dict(n=len(cases), results=results)), flush=True)


if __name__ == "__main__":
    main()
