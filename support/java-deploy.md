# 职帆运行与验收

## 服务分工

- Spring Boot 直接处理网页登录、注册、用户会话、权限、岗位查询、简历文件及版本、收藏投递、推荐与反馈入库、Redis 缓存、模型调用、Agent 工具、报表、订阅和岗位采集。静态文件从 app/static 打入 JAR，页面在 templates 下用 FreeMarker 渲染。
- Python 的 HTTP 进程提供分词、召回、排序、简历解析、岗位匹配、标签与文本校验计算。它只接收带内部令牌的 POST 请求，数据库连接设置为只读事务。离线索引和模型训练可以写搜索索引与模型数据。线上 HTTP 进程与离线任务仍共用数据库账号，建议有独立账号时把在线权限进一步限定为 SELECT。
- 算法包使用 support/algorithm_bundle.sh 的文件清单。旧版 Python 网站、旧采集脚本仅供历史回归测试和旧部署回退，不进入算法包。app.demo 在本机一次性生成模拟数据。

## 本地

JDK 21 及以上版本在 zhifan-server 下执行 `mvn clean package`，回到根目录执行 `python3 support/demo.py --up`。通过 http://localhost:18800 访问 Java。首次演示会创建独立密码文件和数据库。Python 算法与 Redis 不对宿主机发布端口。

本地安装 requests 后运行 `MYSQL_DATABASE=zhifan_demo python3 support/java_smoke.py`。此脚本会注册模拟用户，只能用于隔离的演示环境。若向测试进程提供演示令牌 ZHIFAN_TOKEN，还会验证订阅任务。FeedDatabaseTest 需本机模拟库端口 ZHIFAN_TEST_FEED_PORT、MYSQL_DATABASE=zhifan_demo、MYSQL_USER、MYSQL_PASSWORD、ZHIFAN_TOKEN 及回环地址 RANK_URL。该测试在回滚事务中重复写入模拟岗位。

## Linux 主机

app/compose.yaml 是完整服务配置。要求现有 MySQL 表、由 UID 10001 可访问的附件目录、私密环境配置及本机 TLS 代理。Java 监听 127.0.0.1:18091，算法监听 127.0.0.1:18092。反向代理仅转发到 Java，屏蔽 /internal/ 和 /actuator/。Redis 监听 127.0.0.1:16379。

在仓库根目录运行 `sh support/package_java.sh /tmp/zhifan-release` 可生成一份新发布目录。服务器上进入发布目录，执行 `sha256sum -c sha256.txt` 核对制品。启动后可执行 `docker exec -i zhifan-main-rank-1 python - < check_release.py` 验证岗位统计、只读连接及推荐缓存。

已有主机采用独立的 releases/<版本> 目录，根目录保留 app/.env、.zhifan.env 和 data/resumes。发布目录包含 app.jar、algorithm/、app/compose.yaml、app/compose.java.yaml、production.sh 和 daily.sh。叠加配置挂载已经构建的 JAR 和算法包，复用主机现有运行时镜像及 Redis。部署前应备份数据库、附件、Caddy 和定时任务配置，校验制品摘要和文件权限。不要在运行中覆盖挂载的文件。

- 用 `sh production.sh check` 校验配置，`sh production.sh start` 启动，`sh production.sh status` 核对健康状态。独立发布组为 zhifan-main。
- find-job-feed@.service 调用 `sh production.sh feed <来源>`，daily.sh 串行启动各来源并重试失败来源。每批岗位由 Java 写入，缺失标记只对完整扫描生效。中断后下次从第一页开始，按岗位键重复写入。字节跳动只覆盖公开关联的北京研发岗位。
- find-job-career.service 调用 `sh production.sh refresh`，先补齐技能标签，再运行离线索引和 Java 订阅刷新。新岗位写入后可在列表查询，全文检索及推荐的索引由定时任务更新。
- 切换前验证登录页、静态资源、公开岗位、服务健康、算法鉴权和合成输入。切换后通过公网 HTTPS 复查。检查 systemd 定时器和服务结果。
- 本次服务器发布目录中有 rollback.sh。回退时恢复旧容器、反代和定时任务，保留共享数据库及简历附件的新写入。手动恢复数据前必须核实备份后的差异。切换版本或重启单实例 Java 后需要重新登录。
