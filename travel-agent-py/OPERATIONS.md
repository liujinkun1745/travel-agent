# Python Agent 内部服务

Java 保存会话及历史；Python 每次只使用请求携带的 `history`（最多 20 条，只允许 `user` / `assistant` 和非空 `content`）及单独的当前 `message`。`session_id` 仅用于兼容关联，不会读取或创建 Python 会话。旧 `/agent/history/{id}` 返回 410，提示改用 Java 历史接口。

## 配置与启动

- 必须设置 `AGENT_INTERNAL_TOKEN`，Java 使用相同值放入 `X-Agent-Token`。所有 `/agent/*` 都校验；缺少配置返回 503，错误令牌返回 401。`/health` 不需要令牌。
- 配置 `DEEPSEEK_API_KEY`，或者 `SILICONFLOW_API_KEY`。两者同时配置时优先 DeepSeek。默认模型保持 `deepseek-chat`，可通过 `AGENT_MODEL` 覆盖，兼容服务地址通过 `AGENT_BASE_URL` 覆盖。
- 默认只监听 `127.0.0.1:5000`；必要时配置 `AGENT_BIND_HOST` / `AGENT_PORT`。运行 `python -B server.py`。不要将内部令牌发送给浏览器。
- 默认只安装 `requirements.txt`。依赖、临时文件和缓存应置于项目内，例如 `.venv`、`.cache`；配置 `TEMP`、`TMP`、`PIP_CACHE_DIR` 指向这些目录。本机如继承了指向 C 盘的 `SSLKEYLOGFILE`，运行前清空它，避免 HTTP 库自动向该路径写 TLS 调试日志。

## 流协议与故障语义

聊天 `POST /agent/chat` 输出 `data: {"type":"chunk","content":"..."}`，正常结束仅输出一个 `{"type":"done"}`。中途失败输出 `{"type":"error","error":"...","code":"..."}`，此后不会输出 `done`。收到部分文字并不代表请求成功；Java 仅在完整终止成功后保存助手回复。

规划保留 `POST /agent/plan` 和 `POST /agent/plan/stream`。先使用预算工具的同一套住宿估算检查可行性，不足时在任何 RAG 或模型调用前返回 `budget_insufficient`。流式输出初始及每次工具执行前的 `progress/message`，最后只输出一个 `result/data` 或 `error/error/code`；不会附加 `done`。每次规划使用新的 UUID `request_id`，兼容的 `session_id` 返回同一 UUID。SSE 响应还提供 `X-Request-ID`。

模型空响应、缺少正常结束标志、截断、非法工具、工具参数错误及调用失败都作为错误处理。模型 SDK 禁用自动重试；简单聊天直接转发第一次模型流，不重新生成文字。工具 ID、名称和 JSON 参数按流中的索引拼接，完整流结束并校验后才执行工具。

请求总工作时限为 170 秒，覆盖 RAG、所有模型轮次和工具。取消会关闭上游 HTTP 流，RAG 子进程会被终止并回收；资源关闭在取消屏蔽区最多等待 2 秒。没有后台规划线程。行程使用 Pydantic 校验城市、天数、连续日序、每天三个非空时段，以及非负、最多两位小数且总和一致、不超过请求上限的 Decimal 预算。校验失败直接返回错误，不重试生成。JSON 金额为数字，保留小数。

## 可选向量 RAG

默认不加载 embedding 模型、不创建索引，也不安装 torch。`/health` 如实报告降级状态、模型缓存及索引是否存在；密钥存在仅显示模型 `unverified`，不等于已经验证付费服务连通。

需要向量检索时另装 `requirements-rag.txt`，设置 `AGENT_RAG_ENABLED=true`、`AGENT_RAG_MODEL_PATH` 为已有的本地 SentenceTransformer 模型目录（需含 `modules.json`），并准备 `rag/chroma_db/chroma.sqlite3`。默认模型目录为项目 `.cache/embedding-model`。不自动联网下载模型。旧索引与新模型的向量维度必须一致；现有索引不会自动迁移或删除。

每次启用的 RAG 检索使用一个受请求时限控制的短生命周期进程，本地加载模型会增加延迟和内存；失败时使用本地工具参考资料。工具中的景点、票价和“search_web”均标记为本地参考，不能作为实时天气、实时价格或实时预约状态。未执行真实向量模型和付费 API 验收。

## 离线验证

在此目录安装核心依赖后运行 `python -B -m unittest discover -s tests -v`。测试使用模拟模型 SDK 响应和真实 SDK 的 HTTP MockTransport，不调用付费 API；可选 RAG 生命周期测试只运行可被取消的本地测试子进程，不加载模型。
