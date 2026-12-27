# 基于大模型的智能招聘搜索推荐平台

[打开平台](https://120.46.160.58/) · [搜索、推荐与简历匹配实测](support/职帆搜索、推荐与简历匹配实测.md) · [检索评测](#检索评测) · [本地运行](#本地运行) · [Docker 发布](#docker-发布) · [运维说明](support/README.md)

聚合腾讯、字节跳动、美团等 10 家企业的招聘信息。求职者可以用自然语言筛选岗位，结合简历比较岗位要求，跳转企业官网投递，再回到工作台记录进度。最近一次部署验收时，智能搜索索引覆盖 **5,831 个在招技术岗位**，数量随采集刷新变化。

登录后打开 **智能求职助手**，可以试试这条查询。

> 请对比北京和上海的 3 个后训练实习岗位，给出面试建议。

助手会提取城市、岗位方向、招聘类型和数量，返回候选岗位、简历技能覆盖情况及面试准备建议。未填写简历时仍可搜索。简历覆盖率用于核对岗位要求，不能据此推算录用概率。助手不会自动提交申请。

## 主要功能

| 模块 | 实现 | 代码入口 |
| --- | --- | --- |
| 岗位采集 | 按企业调度，失败后重试。支持断点的分页来源在批次提交后保存进度，日常扫描按岗位编号更新记录 | [采集流程](crawl_jobs.py) · [来源适配器](job_sources.py) · [断点](progress.py) |
| 索引与去重 | 对有城市信息的技术岗位建索引，结合规范化链接、文本相似度和技能特征合并重复岗位，保留来源与变更记录 | [索引构建](app/catalog.py) |
| 智能搜索 | 本地解析或按需调用 Qwen，校验筛选条件，按需求组合搜索、对比、技能差距分析及面试准备 | [查询与排序](app/discovery.py) |
| 个性化推荐 | 根据简历、长期兴趣和短期兴趣召回岗位，融合偏好和胜任度并控制重复度。没有简历时可浏览热门新岗 | [排序流程](app/recommend/pipeline.py) · [模型训练及验收](support/职帆推荐系统部署与验收.md) |
| 投递工作台 | 管理简历版本和投递阶段。标记投递时保存岗位描述和简历内容快照，支持查看投递时的要求 | [快照](app/career/archive.py) · [工作台](app/static/career.js) |
| 订阅提醒 | 汇总岗位更新、下线、重开及截止提醒。同一岗位当天的消息合并展示，重复刷新不重复推送相同内容 | [提醒规则](app/career/alerts.py) · [消息汇总](app/career/routes.py) |

历史快照从功能启用后的投递操作开始记录。截止提醒依赖岗位正文中可识别的明确日期，在截止前 3 天和截止当天触发。

## 搜索如何排序

1. **解析与过滤**　提取城市、企业、招聘类型、届别、发布时间和排除词。启用 AI 时，服务端会核对模型返回的关键词和筛选条件。模型不可用时回退到本地规则。
2. **五路召回**　MySQL 全文索引初筛后计算 BM25，配合 BGE-M3 技能词语义扩展、ItemCF、双塔和热门新岗。个性化推荐复用这些通道，无行为时仍能返回在招岗位。
3. **融合与排序**　加权 RRF 融合并按重复岗位分组去重，最多保留 200 条。LightGBM LambdaRank 粗排至 30 条，BGE-Reranker 交叉编码器精排至 15 条。没有可用训练模型时使用规则粗排，精排服务不可用时沿用粗排结果。
4. **展示与反馈**　综合偏好、简历覆盖率和硬性要求，经 MMR 重排展示最多 10 条。记录曝光、点击及后续投递阶段，用于离线训练和评测。升级现有库请先运行 `python -m flask --app app init-career` 和 `python -m app.catalog`，详见[部署与验收](support/职帆推荐系统部署与验收.md)。

检索依赖 [技能向量文件](app/skill_vectors.json)，无需在线运行 BGE-M3。向量生成和精排服务分别见 [encode.py](support/encode.py) 与 [rank.py](support/rank.py)。

## 检索评测

[实测报告](support/职帆搜索、推荐与简历匹配实测.md)记录了 5,831 条真实岗位上的检索对照、接口延迟、推荐方向命中及模拟简历排序结果。复现方法见[评测脚本](support/benchmark_matching.py)。

[评测脚本](app/eval_search.py) 按关键词和城市组合生成查询，以在招、城市匹配且标题包含关键词的岗位为相关集合。该规则偏向标题命中，评测不含个人画像和完整接口延迟。

构建索引后，在同一终端运行以下命令可按当前岗位数据重新评测。数据变化会影响样本数量和结果。

```sh
JOB_RERANK_URL='' python -m app.eval_search
```

## 本地运行

以下命令在仓库根目录执行。建议使用 Python 3.12、独立的 MySQL 8.0 开发库。

### 1. 安装依赖

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r app/requirements.txt
```

### 2. 配置数据库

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

首次运行 `python -m app.catalog` 需要修改岗位表、创建索引、建表和创建触发器的权限。采集和技能刷新会在写入岗位的同一事务中更新分词字段。定时任务校验在招数、刷新去重分组和技能倒排表 `search_postings`，并补齐分词。岗位更新触发器自动将历史正文和变更类型写入 `search_events`。

```sh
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

打开 [本地首页](http://127.0.0.1:5000/) 登录。采集数据变化后重新执行技能刷新和索引构建。`career-refresh --index-only` 仅更新技能标签，MySQL 搜索索引由 `python -m app.catalog` 单独生成。

## 测试

```sh
python -B -m unittest discover -v
```

未配置测试数据库时，依赖 MySQL 的测试会跳过。完整测试需要可丢弃的本机 MySQL 实例，测试程序通过 `127.0.0.1` 使用无密码的 root 账号创建和删除随机测试库。请勿指向生产数据库，或为测试更改现有数据库的认证配置。

浏览器测试需要安装 Playwright 和 Google Chrome。以下示例假设隔离的测试实例已在本机 13307 端口运行。

```sh
python -m pip install playwright
FIND_JOB_TEST_PORT=13307 FIND_JOB_BROWSER=1 \
  python -B -m unittest discover -v
```

## Docker 发布

以下命令面向已配置的线上服务器，会更新正在运行的 Web 服务。部署到其他环境前，先检查 [打包脚本](app/package_image.py) 中的服务器、远端目录和目标架构。

```sh
python3 app/package_image.py && ssh root@120.46.160.58 'cd /caoshutong/project1 && bash app/deploy_image.sh'
```

- 本地通过 [Dockerfile](app/Dockerfile) 构建 Linux AMD64 镜像，导出到 `app/dist/`，上传至服务器的 `/caoshutong/project1/releases/` 并校验文件摘要。
- [部署脚本](app/deploy_image.sh) 核对镜像 ID 和架构，用 Docker Compose 切换服务并验证容器健康与岗位接口。检查失败时，若有旧镜像则尝试恢复。
- Web、采集与索引任务共用 `find-job-web:latest`。服务器单独管理 [Compose 配置](app/compose.yaml)、环境文件、MySQL、简历附件、定时任务与精排模型。镜像上传不会同步这些配置。

定时刷新、质量日志、模型依赖见 [运维文档](support/README.md)。
