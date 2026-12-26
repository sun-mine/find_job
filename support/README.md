# 智能招聘搜索推荐平台

应用和采集源码均在 find_job 仓库中维护。数据库、简历附件、精排模型及环境文件保留在服务器。入口为登录后首页的「智能求职助手」。

## 搜索和评估

- app/discovery.py 解析查询，可按需调用 Qwen。岗位筛选由本地执行。收藏、投递、撤回与简历技能用于调整权重。搜索接口不会提交申请。
- app/catalog.py 将有城市的技术岗写入 SQLite FTS5。语义召回使用 support/encode.py 离线生成的 BGE-M3 技能向量，未计算整篇 JD 的向量。RRF 融合两路结果，叠加标题、兴趣和简历匹配。前八条可使用本机 BGE-reranker-base INT8 精排，输入至多 48 tokens。超时 3 秒回退。
- 在挂载索引的容器中运行 python -m app.eval_search。support/benchmark.jsonl 为未启用精排时的初始基线，字段依次为 Recall@10、NDCG@10、MRR@10、P95 毫秒。184 条查询按标题包含关键词与城市自动构造相关集合，无法代表真实用户满意度。评测不包含 Qwen 和接口整体耗时。
- tests 需独立的临时 MySQL，FIND_JOB_TEST_PORT、JOB_INDEX_DIR 指向测试环境。FIND_JOB_BROWSER=1 启用浏览器测试。执行 python -B -m unittest discover -v。不要连接生产数据库运行测试。

## 线上维护

- 部署根目录 /caoshutong/project1，应用配置 app/compose.yaml。Web、索引和采集任务共用 find-job-web:latest，分别执行 Gunicorn、python -m app.catalog 和 python -u crawl_jobs.py。
- find-job-rank.service 仅监听本机 18761。rerank 目录放置 Xenova/bge-reranker-base 的 onnx/model_int8.onnx（重命名为 model.onnx）、tokenizer.json、rank.py 与 Python 3.12 依赖 onnxruntime 1.22.1、tokenizers 0.21.4、numpy 2.2.6。
- find-job-crawler.timer 逐源调度，失败源重试。标准分页源保存断点，日常仍会全量扫描并更新。find-job-career.timer 先运行 releases/search-261226/index.sh，再刷新站内消息。用 journalctl -u find-job-career.service 查看质量日志。单来源原有至少 20 岗且在招数下降超过 30% 时记录警告。已有在招岗位时拒绝用空索引覆盖。
- JD 和简历快照从启用后标记投递时开始保存，历史投递无法还原当时版本。提醒依赖站内订阅，截止日期须能从岗位正文识别。
- 如需恢复本次改动前的服务，执行 sh /caoshutong/project1/releases/search-261226/rollback.sh。该操作重建 Web 容器、恢复原调度、关闭精排服务，保留数据库记录和磁盘索引。
