# 基于大模型的智能招聘搜索推荐平台

[打开平台](https://120.46.160.58/) · [检索评测](#检索评测) · [本地运行](#本地运行) · [Docker 发布](#docker-发布) · [运维说明](support/README.md)

聚合腾讯、字节跳动、美团等 10 家企业的招聘信息。求职者可以用自然语言筛选岗位，结合简历比较岗位要求，跳转企业官网投递，再回到工作台记录进度。最近一次部署验收时，智能搜索索引覆盖 **5,890 个在招技术岗位**，数量随采集刷新变化。

登录后打开 **智能求职助手**，可以试试这条查询。

> 请对比北京和上海的 3 个后训练实习岗位，给出面试建议。

助手会提取城市、岗位方向、招聘类型和数量，返回候选岗位、简历技能覆盖情况及面试准备建议。未填写简历时仍可搜索。简历覆盖率用于核对岗位要求，不能据此推算录用概率。助手不会自动提交申请。

## 主要功能

| 模块 | 实现 | 代码入口 |
| --- | --- | --- |
| 岗位采集 | 按企业调度，失败后重试。支持断点的分页来源在批次提交后保存进度，日常扫描按岗位编号更新记录 | [采集流程](crawl_jobs.py) · [来源适配器](job_sources.py) · [断点](progress.py) |
| 索引与去重 | 对有城市信息的技术岗位建索引，结合规范化链接、文本相似度和技能特征合并重复岗位，保留来源与变更记录 | [索引构建](app/catalog.py) |
| 智能搜索 | 本地解析或按需调用 Qwen，校验筛选条件，按需求组合搜索、对比、技能差距分析及面试准备 | [查询与排序](app/discovery.py) |
| 个性化推荐 | 从简历提取技能，结合最近 100 条岗位跟踪记录调整排序。收藏和投递产生正向权重，撤回降低权重 | [推荐逻辑](app/discovery.py) · [简历匹配](app/matching/) |
| 投递工作台 | 管理简历版本和投递阶段。标记投递时保存岗位描述和简历内容快照，支持查看投递时的要求 | [快照](app/career/archive.py) · [工作台](app/static/career.js) |
| 订阅提醒 | 汇总岗位更新、下线、重开及截止提醒。同一岗位当天的消息合并展示，重复刷新不重复推送相同内容 | [提醒规则](app/career/alerts.py) · [消息汇总](app/career/routes.py) |

历史快照从功能启用后的投递操作开始记录。截止提醒依赖岗位正文中可识别的明确日期，在截止前 3 天和截止当天触发。

## 搜索如何排序

1. **解析与过滤**　提取城市、企业、招聘类型、届别、发布时间和排除词。启用 AI 时，服务端会核对模型返回的关键词和筛选条件。模型不可用时回退到本地规则。
2. **两路召回**　SQLite FTS5 使用 BM25 检索标题、技能和正文，字段权重分别为 7、3、1。语义通道基于 BGE-M3 离线编码的 208 个技能和领域词做相似词扩展，再查倒排索引。当前向量粒度为技能词，未对完整岗位描述编码。
3. **融合与精排**　每路最多召回 180 条，用 RRF 按名次融合，取前 90 条加入标题和个人兴趣权重。启用本地精排服务时，对前 8 条调用 BGE-Reranker-Base INT8，将模型得分融入排序。精排超时 3 秒后沿用已有排序。
4. **结果展示**　合并重复岗位，结合简历覆盖率和硬性要求调整顺序，展示匹配依据、待核对技能和来源链接。单次最多返回 20 条。

检索依赖 [技能向量文件](app/skill_vectors.json)，无需在线运行 BGE-M3。向量生成和精排服务分别见 [encode.py](support/encode.py) 与 [rank.py](support/rank.py)。

## 检索评测

[评测脚本](app/eval_search.py) 按岗位关键词和城市组合构造查询，保留有相关结果的 184 条。相关集合由在招状态、城市匹配和标题包含关键词自动生成。下表取自 [原始结果](support/benchmark.jsonl) 的最后一行。

| 检索方案 | Recall@10 | NDCG@10 | MRR@10 | 检索 P95 |
| --- | ---: | ---: | ---: | ---: |
| 关键词包含匹配，按时间排序 | 30.87% | 0.3277 | 0.3972 | 329.21 ms |
| BM25 | 61.02% | 0.9527 | 0.9560 | **78.79 ms** |
| 技能语义召回 | 52.51% | 0.8149 | 0.8569 | 243.22 ms |
| RRF 融合 | 60.00% | 0.9272 | 0.9363 | 287.46 ms |
| RRF 融合与标题加权 | **61.80%** | **0.9612** | **0.9615** | 280.15 ms |

相比关键词包含匹配，融合加权的 Recall@10 提高 **30.93 个百分点**。相比单独使用 BM25，融合加权的 Recall@10 提高 **0.78 个百分点**，P95 增加 **201.36 ms**。单独使用 BM25 在这组测试中响应最快。

**评测边界**　标题匹配参与了自动标注，也参与了融合加权，因此结果可能偏向标题命中的方案。基线未启用 Qwen、个人画像或交叉编码器精排。P95 只覆盖本地查询解析和检索，无法代表线上完整请求耗时或用户满意度。

构建索引后，在同一终端运行以下命令可按当前岗位数据重新评测。数据变化会影响样本数量和结果。

```sh
JOB_RERANK_URL='' python -m app.eval_search
```

## 本地运行

以下命令在仓库根目录执行。建议使用 Python 3.12、支持 FTS5 的 SQLite 和独立的 MySQL 开发库。

### 1. 安装依赖

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r app/requirements.txt
python -c "import sqlite3; sqlite3.connect(':memory:').execute('CREATE VIRTUAL TABLE f USING fts5(body)')"
```

### 2. 配置数据库与索引目录

创建 MySQL 开发库，按 [建表说明](建表语句.md) 中的首段 SQL 创建用户表和岗位表。新建本地文件 `app/.env`，将占位值替换为实际配置。环境变量优先于文件配置，请勿提交密钥。

```dotenv
MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
MYSQL_DATABASE=find_job_dev
MYSQL_USER=find_job_dev
MYSQL_PASSWORD=替换为开发库密码
SECRET_KEY=替换为随机密钥
```

可用 `python -c 'import secrets; print(secrets.token_hex(32))'` 生成密钥。启用大模型时另行配置 `CUSTOM_BASE_URL`、`CUSTOM_API_KEY` 和 `CUSTOM_MODEL`。

以下变量由程序直接读取进程环境。新开终端时需重新激活虚拟环境并设置同一索引目录。

```sh
export JOB_INDEX_DIR="$PWD/instance/search-index"
mkdir -p "$JOB_INDEX_DIR"
python crawl_jobs.py --migrate-only
python -m flask --app app init-career
python -m flask --app app auth create-user demo
```

创建账号时按提示设置密码。仅在已启动精排服务时设置 `JOB_RERANK_URL=http://127.0.0.1:18761/rerank`。

### 3. 采集样例并启动

```sh
# 先验证来源，不写数据库
python crawl_jobs.py --source meituan --type intern --dry-run --limit 2

# 写入开发库，刷新技能标签并生成智能搜索索引
python crawl_jobs.py --source meituan --type intern --limit 20
python -m flask --app app career-refresh --index-only
python -m app.catalog
python -m app
```

打开 [本地首页](http://127.0.0.1:5000/) 登录。采集数据变化后重新执行技能刷新和索引构建。`career-refresh --index-only` 仅更新技能标签，SQLite 搜索索引由 `python -m app.catalog` 单独生成。

## 测试

```sh
python -B -m unittest discover -v
```

未配置测试数据库时，依赖 MySQL 的测试会跳过。完整测试需要可丢弃的本机 MySQL 实例，测试程序通过 `127.0.0.1` 使用无密码的 root 账号创建和删除随机测试库。请勿指向生产数据库，或为测试更改现有数据库的认证配置。

浏览器测试需要安装 Playwright 和 Google Chrome。以下示例假设隔离的测试实例已在本机 13307 端口运行，索引写入临时目录。

```sh
python -m pip install playwright
FIND_JOB_TEST_PORT=13307 FIND_JOB_BROWSER=1 JOB_INDEX_DIR="$(mktemp -d)" \
  python -B -m unittest discover -v
```

## Docker 发布

以下命令面向已配置的线上服务器，会更新正在运行的 Web 服务。部署到其他环境前，先检查 [打包脚本](app/package_image.py) 中的服务器、远端目录和目标架构。

```sh
python3 app/package_image.py && ssh root@120.46.160.58 'cd /caoshutong/project1 && bash app/deploy_image.sh'
```

- 本地通过 [Dockerfile](app/Dockerfile) 构建 Linux AMD64 镜像，导出到 `app/dist/`，上传至服务器的 `/caoshutong/project1/releases/` 并校验文件摘要。
- [部署脚本](app/deploy_image.sh) 核对镜像 ID 和架构，用 Docker Compose 切换服务并验证容器健康与岗位接口。检查失败时，若有旧镜像则尝试恢复。
- Web、采集与索引任务共用 `find-job-web:latest`。服务器单独管理 [Compose 配置](app/compose.yaml)、环境文件、MySQL、简历附件、索引目录、定时任务与精排模型。镜像上传不会同步这些配置。

定时刷新、质量日志、模型依赖及历史版本回退说明见 [运维文档](support/README.md)。
