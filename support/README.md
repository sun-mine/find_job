# 智能招聘搜索推荐平台

应用和采集源码均在 find_job 仓库中维护。数据库、简历附件、精排模型及环境文件保留在服务器。入口为登录后首页的「智能求职助手」。

当前网站由 Spring Boot 提供，Linux 部署和定时任务请参阅[Java 运行说明](java-deploy.md)。

<details>
<summary>历史运维记录，旧 Python Web 部署命令已停用</summary>

## 搜索和评估

- app/discovery.py 解析查询，可按需调用 Qwen。岗位筛选由本地执行。收藏、投递、撤回与简历技能用于调整权重。搜索接口不会提交申请。
- app/catalog.py 在 recruitment_jobs 的 ft_heading、ft_skills、ft_content 上建立三个全文索引。search_id 唯一且稳定，关联 search_postings.id。job_search_history 触发器将变更前的正文写入 search_events。采集容器与 Web 共用 app/requirements.txt 依赖。中文按双字切分，词项以 fj 前缀加十六进制编码写入 FULLTEXT 索引，以保留短词与 C++ 等技能名。语义召回使用 support/encode.py 离线生成的 BGE-M3 技能向量，未计算整篇 JD 的向量。召回、排序、埋点和模型版本管理见[职帆推荐系统部署与验收](职帆推荐系统部署与验收.md)。本机 BGE-reranker-base INT8 每批最多 10 条，输入至多 48 tokens，整个精排阶段共用 3 秒超时预算。
- 在配置好 MySQL 的容器中运行 python -m app.eval_search。将 JOB_RERANK_URL 设为空字符串可关闭精排。各模式的输出依次为 Recall@10、NDCG@10、MRR@10、P95 毫秒。查询按标题包含关键词与城市自动构造相关集合，无法代表真实用户满意度。评测不包含 Qwen 和接口整体耗时。
- tests 需独立的临时 MySQL，FIND_JOB_TEST_PORT 指向测试环境。FIND_JOB_BROWSER=1 启用浏览器测试。执行 python -B -m unittest discover -v。不要连接生产数据库运行测试。

## 线上维护

- 部署根目录 /caoshutong/project1，应用配置 app/compose.yaml。Web、索引和采集任务共用 find-job-web:latest，分别执行 Gunicorn、python -m app.catalog 和 python -u crawl_jobs.py。
- find-job-rank.service 仅监听本机 18761。rerank 目录放置 Xenova/bge-reranker-base 的 onnx/model_int8.onnx（重命名为 model.onnx）、tokenizer.json、rank.py 与 Python 3.12 依赖 onnxruntime 1.22.1、tokenizers 0.21.4、numpy 2.2.6。
- find-job-crawler.timer 逐源调度，失败源重试。标准分页源保存断点，日常仍会全量扫描并更新。find-job-career.timer 先运行 releases/search-261226/index.sh，再刷新站内消息。用 journalctl -u find-job-career.service 查看质量日志。单来源原有至少 20 岗且在招数下降超过 30% 时记录警告。已有在招岗位时拒绝用空索引覆盖。
- JD 和简历快照从启用后标记投递时开始保存，历史投递无法还原当时版本。提醒依赖站内订阅，截止日期须能从岗位正文识别。

</details>
