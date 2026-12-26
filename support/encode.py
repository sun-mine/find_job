"""Generate a portable skill vector dictionary from local Ollama. No user data."""

import re, json, urllib.request, sys

sys.path.insert(0, ".")
from app.matching.rules import KEYWORDS

words = sorted(
    {k[0].lower() for k in KEYWORDS}
    | set(
        """后训练 强化学习 dpo grpo lora qlora 大语言模型 检索增强生成 rag 智能体 大模型应用 推理加速 预训练 模型推理 人工智能 ai 前端 后端 服务端 开发 工程师 研发 全栈 测试 测试开发 客户端 移动端 算法 语音 视频 图像 视觉 计算机视觉 图形学 数据科学 智能驾驶 生成式 智能客服 游戏 云计算 运维 平台 基础架构 风控 安全 广告 搜索 推荐 排序 召回 分布式 数据库 编译器 cuda gpu 芯片 数据 挖掘 多媒体 云原生 golang java 数据分析 数据开发 产品 运营 音视频 机器人 自然语言处理 对齐 微调 提示词 对话系统 人机交互 端侧 并行计算 高性能计算 嵌入式 硬件 网络 质量保障 应用开发 数据工程 大模型训练 评测 数据标注 量化 深度学习 自动化 训练框架 机器学习 多智能体 路由 规划 控制 物联网 区块链 语音识别 语音合成 数字人 文生图 文生视频 图像生成 系统架构 大模型推理 智能搜索""".split()
    )
)
vectors = {}
for i in range(0, len(words), 12):
    batch = words[i : i + 12]
    req = urllib.request.Request(
        "http://127.0.0.1:18546/api/embed",
        data=json.dumps(dict(model="bge-m3", input=batch)).encode(),
        headers={"Content-Type": "application/json"},
    )
    for word, vec in zip(
        batch,
        json.load(urllib.request.urlopen(req, timeout=120))["embeddings"],
        strict=True,
    ):
        vectors[word] = [round(x, 6) for x in vec]
print(len(vectors))
open("app/skill_vectors.json", "w").write(
    json.dumps(vectors, ensure_ascii=False, separators=(",", ":"))
)
