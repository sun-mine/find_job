# 职帆 · 智能求职与岗位推荐平台

[交付报告与实测](support/职帆重构交付报告.md) · [Java 分层与 Spring AI](support/职帆Java与SpringAI改造方案.md) · [Java 源码](zhifan-server/src/main/java/com/zhifan/) · [本机演示](http://localhost:18800/#recommend)

## 连接现有求职数据库

浏览器直接访问 Spring Boot。Java 负责网站、账号、简历、岗位采集与查询、投递、推荐缓存、用户反馈、Agent 和订阅。Python 负责简历解析、检索与排序、匹配和索引计算。详见[当前服务分工与部署](support/java-deploy.md)。

Windows 本机使用 Docker Desktop、JDK 21 和 Python。先确认 SSH 已把远端 MySQL 转发到 `127.0.0.1:13306`，并在本地 `app/.env` 配好 `MYSQL_HOST=127.0.0.1`、`MYSQL_PORT=13306`、库名、用户名和密码。然后在仓库根目录执行以下命令。

```powershell
$env:JAVA_HOME = "$env:USERPROFILE\.jdks\openjdk-21.0.1"
Push-Location zhifan-server
.\mvnw.cmd -B clean package
Pop-Location
python -m pip install pymysql python-dotenv
python support/tunnel.py
```

用已有网站账号打开 [本机真实库入口](http://localhost:18801/login)。[启动脚本](support/tunnel.py) 只读检查表结构，然后启动[独立容器组](compose.tunnel.yaml)。**登录后的推荐回执、偏好保存、投递等操作会写入真实库**。附件目录 `data/resumes` 在本机，未同步远程附件时，请在原网站处理附件。启用模型后，选岗分析会将问题、岗位要点和经授权的技能摘要交给配置的模型服务。

停止本机真实库入口可执行 `docker compose --env-file app/.env --env-file .tunnel.env -f compose.tunnel.yaml down`。SSH 隧道由宿主机单独管理。需要试写或做性能测试时，请使用下面的隔离演示环境。

## 本地启动完整演示

根目录的 Compose 独立启动 Spring Boot、Python 算法进程、MySQL 与 Redis。仅将网页暴露在本机 18800 端口。演示库使用 120 条合成岗位，与下文原平台的历史数据和生产配置隔离。

在仓库根目录用 JDK 21、Python 3 和 Docker Compose 运行以下命令。Windows 示例中的 JDK 路径按实际安装调整。

```powershell
$env:JAVA_HOME = "$env:USERPROFILE\.jdks\openjdk-21.0.1"
Push-Location zhifan-server
.\mvnw.cmd -B package
Pop-Location
python support/demo.py --up
```

打开 [本地演示](http://localhost:18800/)，账号为 `demo`，密码见首次启动生成的本地 `.demo.env` 中的 `DEMO_PASSWORD`。默认使用规则提纲。需要接通项目已有的 Messages 模型时，安装 `python-dotenv` 后执行 `python support/demo.py --up --model`。这只从 `app/.env` 获取模型设置，模拟岗位和用户主动授权的摘要可能发送给对应供应商。

1. 在“为我推荐”里打开“调整推荐偏好”，修改城市后返回。页面复用候选计算，每批展示使用新的回执。
2. 在“为我推荐”或“智能求职助手”选择 1 至 5 个岗位，点击“分析所选岗位”。匹配摘要需要单独勾选。
3. 收藏一个岗位，在投递工作台修改进度，确认首次投递时保存的岗位和简历快照。

停止演示用 `docker compose --env-file .demo.env down`，保留数据库卷和对应的密码文件。当前 Linux 部署、测试和回退见[运行说明](support/java-deploy.md)。

<details>
<summary>历史架构与实测记录（以下旧版启动和发布命令已停用）</summary>


## 原平台功能与历史评测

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

线上混合部署使用 [Web 配置](app/compose.yaml) 和 [Java、排序、Redis 叠加配置](app/compose.java.yaml)。服务器保留独立的 `.zhifan.env`，记录内部令牌和三个服务使用的镜像标签。进入服务器 `/caoshutong/project1` 后可以核对状态。

```sh
docker compose --env-file app/.env --env-file .zhifan.env -f app/compose.yaml -f app/compose.java.yaml ps
```

混合版本的镜像、健康检查与回退步骤见[交付报告](support/职帆重构交付报告.md)。升级时请一起更新排序和 Web 镜像，保持 Python 接口兼容。

### 历史单服务发布

以下命令仅适用于独立 Flask 部署，会按单服务配置重建 Web 容器并移除 Java 模块开关。当前混合部署请勿直接使用。部署到其他环境前，先检查 [打包脚本](app/package_image.py) 中的服务器、远端目录和目标架构。

```sh
python3 app/package_image.py && ssh root@120.46.160.58 'cd /caoshutong/project1 && bash app/deploy_image.sh'
```

- 本地通过 [Dockerfile](app/Dockerfile) 构建 Linux AMD64 镜像，导出到 `app/dist/`，上传至服务器的 `/caoshutong/project1/releases/` 并校验文件摘要。
- [部署脚本](app/deploy_image.sh) 核对镜像 ID 和架构，用 Docker Compose 切换服务并验证容器健康与岗位接口。检查失败时，若有旧镜像则尝试恢复。
- Web、采集与索引任务共用 `find-job-web:latest`。服务器单独管理 [Compose 配置](app/compose.yaml)、环境文件、MySQL、简历附件、定时任务与精排模型。镜像上传不会同步这些配置。

定时刷新、质量日志、模型依赖见 [运维文档](support/README.md)。

</details>
