# 验证记录（2026-10-30）

当前目录原地实施，保留已有未提交内容。原文件数据库没有用于测试；没有执行数据库迁移或覆盖旧 `deploy` 副本。

## 自动化结果

| 范围 | 结果 | 主要覆盖 |
|---|---|---|
| Python unittest | 28/28 | 无状态历史、单次生成、工具参数分片、禁止重试、预算不足预检、Decimal、严格行程校验、认证、UUID、终止事件、取消和总时限、RAG 降级和子进程回收 |
| 前端 node:test | 17/17 | HTML 净化、坏存储数据、账号切换、迟到响应、401/403、SSE 分片/中文/多行、缺终止、取消/超时、完整且有界的中文咨询上下文 |
| Java JUnit / 真实 HTTP | 19/19 | 上游错误/空回答/断流、小数金额、用户历史隔离、事务回滚、删除取消、分页查询数量、认证、完整业务流程、队列满载、非流式接口共享容量、超时、提交竞争、慢客户端不阻塞取消 |
| 前端生产构建 | 通过 | `npm run build`，输出 `travel-h5/dist` |
| Java 打包 | 通过 | Windows `mvnw.cmd -o package`，使用已有 Maven / Java 21；测试后生成可执行 JAR |
| 差异检查 | 通过 | `git diff --check`（允许原有 CRLF）；Bash Wrapper `bash -n` |

加上真实模式启动脚本的 3 项配置测试，共 67 项自动化测试。验证环境：Node 24.16.0、Java 21.0.2、Python 3.12.14。Maven/npm/pip 缓存和临时目录均指定到项目目录；Python 验证清空了宿主遗留的 C 盘 TLS 调试日志变量。

完整测试日志保存在项目 `.cache`：`python-final.log`、`frontend-final.log`、`frontend-build.log`、`java-final.log`。这些日志不提交到 Git。

## 浏览器演示

使用 Vue 15174、Java 18081、Python 15000 和本地模拟模型 15001。三个业务服务均为真实应用；模型返回固定测试内容，Java 使用独立内存 H2。模型请求地址指向本机，没有付费模型调用。

已检查注册、登录、北京一日行程、1000.25 元小数预算、按日展示、咨询回复、历史面板/回放、收藏列表和退出登录。咨询请求改为中文可读行程，包含日期、时段和费用，不向用户展示内部 JSON 字段。

![模拟模型生成的行程详情](verification-itinerary.png)

![中文行程咨询与模拟回复](verification-consult.png)

测试用服务结束后关闭，内存测试数据随之释放。正常启动方式见 [运行说明](RUNNING.md)。

## 审查及限制

独立代码审查提出三个重要并发问题，已修复并补回归：提交前仲裁成功/超时、兼容规划接口共享容量、取消调度不执行阻塞网络写。

未验收真实付费模型输出质量、真实 embedding 模型/索引、生产部署或容量。严格校验只验证结构与预算约束，不能证明景点、交通及价格事实正确。可选 RAG 采用短生命周期进程，有额外加载成本，默认降级；首次 Maven 网络下载分支和 Bash 启动未做跨平台运行验收。

可执行 JAR：`travel-server-java/target/travel-server-java-1.0.0.jar`

SHA-256：`2145E70271063E0EB53373A882BBFD023A3C850D55504D1F8DB0B568B1F1C727`

## 预览启动配置回归修复

用户以“合肥、2222 元、3 天”复现 HTTP 404。原因是共享启动环境中的 Python `AGENT_BASE_URL` 被 Spring 自动绑定为旧的 Java `agent.base-url`，覆盖了 Agent 服务地址。Java 配置改为 `agent.service-url`，与 Python 的模型地址隔离。

新增配置回归测试先失败（Java 实际取到模型地址），修复后 Java 19/19 和 package 通过。实际运行的三层服务已通过同一组规划输入，并验证聊天 chunk/done；Edge 浏览器再次成功展示合肥三天行程。预览仍使用本地模拟模型和内存 H2，未调用付费模型。日志：`.cache/live-preview/java-fix-verification.log`；结果：`.cache/live-preview/fix-result.json`。

## DeepSeek 真实接入验证（2026-10-30）

本机私有配置就绪后，已停止旧模拟服务，使用官方 DeepSeek API 启动真实模式。已通过带认证的模型列表检查，并通过前端代理 → Java → Python → DeepSeek 完成一次简短中文问答，收到 25 个 SSE 文本片段及 done；模拟模型端口 15001 已关闭。验证日志位于 `.cache/deepseek-preview/real-chat-check.json`，未记录密钥。此结果仅证明真实接入和简单流式问答，不是对路线事实、复杂工具调用、输出质量或生产容量的验收。
