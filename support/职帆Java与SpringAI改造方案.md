# 职帆 Java 后端分层与 Spring AI 实现

本次围绕求职者的三条操作路径展开，分别是查看个人推荐、收藏与跟踪投递、比较岗位和准备面试。数据库沿用现有求职平台的表结构。代码入口为 [ZhifanApplication](../zhifan-server/src/main/java/com/zhifan/ZhifanApplication.java)。

## 一次请求如何经过各层

以岗位统计为例，内部接口 `GET /internal/v1/jobs/summary` 返回岗位总量和有城市信息的在招技术岗数量。这条读路径可以独立验证 Java 和 MySQL 的连接。

1. [JobController](../zhifan-server/src/main/java/com/zhifan/controller/JobController.java) 使用 Spring MVC 映射请求，调用 [JobService](../zhifan-server/src/main/java/com/zhifan/service/JobService.java)。
2. [JobServiceImpl](../zhifan-server/src/main/java/com/zhifan/service/impl/JobServiceImpl.java) 通过 `@Transactional(readOnly = true)` 划定只读事务。
3. [JobMapper](../zhifan-server/src/main/java/com/zhifan/mapper/JobMapper.java) 使用 MyBatis 在 `recruitment_jobs` 上执行一次聚合。
4. [JobSummary](../zhifan-server/src/main/java/com/zhifan/vo/JobSummary.java) 封装 `total` 与 `activeTechnical`。Spring MVC 把返回值序列化成 JSON。

## 源码导航

| 目录 | 分工 | 代表类 |
| --- | --- | --- |
| [controller](../zhifan-server/src/main/java/com/zhifan/controller/) | HTTP 路由、参数绑定、校验 | ApplicationController、AssistantController |
| [service](../zhifan-server/src/main/java/com/zhifan/service/) 和 [impl](../zhifan-server/src/main/java/com/zhifan/service/impl/) | 业务接口、事务边界、并发控制和异常处理 | ApplicationServiceImpl、RecommendationServiceImpl |
| [mapper](../zhifan-server/src/main/java/com/zhifan/mapper/) | MyBatis 查询和偏好写入、JdbcTemplate 投递 SQL、Redis 读写 | JobMapper、PreferenceMapper、ApplicationMapper、RecommendationCache |
| [entity](../zhifan-server/src/main/java/com/zhifan/entity/) | 持久化数据映射 | Track |
| [dto](../zhifan-server/src/main/java/com/zhifan/dto/) 和 [vo](../zhifan-server/src/main/java/com/zhifan/vo/) | 请求参数与响应结构 | ApplicationRequest、AssistRequest、Advice、JobSummary |
| [agent](../zhifan-server/src/main/java/com/zhifan/agent/) 和 [tools](../zhifan-server/src/main/java/com/zhifan/agent/tools/) | 编排模型调用、约束工具权限和校验输出 | JobAgent、JobTools |
| [client](../zhifan-server/src/main/java/com/zhifan/client/) | 访问 Python 排序服务和模型网关 | RankClient、MessagesGateway |
| [config](../zhifan-server/src/main/java/com/zhifan/config/) 和 [exception](../zhifan-server/src/main/java/com/zhifan/exception/) | 内部认证、HTTP 客户端和统一错误响应 | ServiceConfiguration、GlobalExceptionHandler |

## Java 与 Python 的接口

浏览器仍访问 Flask。登录会话、CSRF 校验、简历解析、采集与算法训练沿用原项目。[内部调用代码](../app/core/bridge.py) 将服务令牌放在请求头里，用户身份取自登录会话。Docker 仅向宿主机发布 Web 入口。下表的路径统一以 `/internal/v1` 开头。

| 请求 | 处理过程 |
| --- | --- |
| POST `/preferences` | 校验城市、技能、招聘类型和阈值，去重后写入 `career_preferences` |
| POST `/recommendations`、`/recommendations/warm`、`/recommendations/clear` | Java 查询、预热或删除 Redis 缓存。未命中时向独立的 [Python 排序服务](../app/rank_service.py) 请求候选列表 |
| POST `/applications/save`、`/applications/track`、`/applications/confirm` | 收藏、更新进度、确认网申。锁定用户记录，核对记录归属和版本，写入投递、快照和行为数据 |
| POST `/assist` | 比较已选岗位、确认门槛、生成三天面试练习 |
| POST `/coach` | 为模拟面试和简历建议提供模型调用，结果验证和记录保存沿用 Python |
| GET `/jobs/summary` | 统计岗位，便于独立核对数据库 |

## 推荐缓存与一致性

[版本计算](../app/recommend/remote.py) 使用现有简历版本、偏好内容、行为最大 ID、投递 revision 总和、岗位变更序号和当前模型 ID。每库每用户一个缓存键，有效期随机分布在 180 至 210 秒。同一 Java 实例合并同用户、同版本的并发计算，最多同时进行两次后台预热。

缓存只复用排序批次。Flask 在下发前再次核对版本和岗位可见性，每次实际展示都签发新的推荐回执。预热不创建回执。Redis 不可用时 Java 请求排序进程，Java 或排序请求失败时 Flask 可以在本地重新计算。写操作遇到服务错误会返回失败，避免跨服务重复写入。

这些版本字段是变化信号。对未触发索引更新的岗位修改，以及投递记录删除后版本合计碰巧相同等情形，候选排序可能延迟至缓存过期才更新。命中仍需 MySQL 校验和回执写入，跨网络访问的延迟要单独测量。

## Spring AI 工具与授权

[选岗入口](../app/career/agent.py) 只接收同一批次、同一用户在 24 小时内拿到的 1 至 5 条有效回执，重新查库获取岗位。模型只能看到本次选择的岗位编号和相关资料。

- `compareJobs` 对比岗位和技能，`checkRequirements` 核对学历、实习等门槛。
- 用户勾选共享且简历有匹配内容时，才注册 `summarizeGaps`，提供已有技能与待补技能。
- Spring AI 的 `@Tool`、`ToolCallbacks` 和 `ToolContext` 负责工具定义与调用。Java 使用现有 Messages 协议与模型交互，限制调用轮次，验证任务引用的岗位、技能和天数。
- 模型不可用或结果无效时，页面显示本地规则提纲。分析工具没有投递写权限，最终投递由用户自行确认。

启动与验收见[交付报告](职帆重构交付报告.md)。
