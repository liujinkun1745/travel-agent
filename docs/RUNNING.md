# 本地运行与验证

保留 Vue、Java、Python、H2 架构。已有数据位于 `travel-server-java/data`，本次没有启动或迁移该数据库；测试使用内存 H2。相对路径取决于 Java 工作目录，正常启动时请先进入 `travel-server-java`。

## 环境与文件位置

本机已验证 Node 24、Java 21、Python 3.12.14；Java 源码目标版本仍为 17。项目依赖和构建输出保存在各模块；Maven 分发包、依赖库和临时文件默认保存在根目录 `.cache`。可通过 `MAVEN_HOME` 复用已有 Maven，仍使用项目本地依赖库。Wrapper 首次下载会核对 Apache 官方 SHA-512。

首次设置项目临时目录（PowerShell，在项目根目录）：

```powershell
$projectRoot = (Get-Location).Path
New-Item -ItemType Directory -Force .cache/tmp,.cache/pip | Out-Null
$env:TEMP = Join-Path $projectRoot '.cache/tmp'
$env:TMP = $env:TEMP
$env:PIP_CACHE_DIR = Join-Path $projectRoot '.cache/pip'
$env:SSLKEYLOGFILE = ''
```

本机继承过指向 `C:\sslkey\sslkey.log` 的 TLS 调试变量，测试期间已清空；否则 HTTP 库可能尝试自动写该路径。不要将密钥提交到 Git。

## 服务配置

| 变量 | 说明 |
|---|---|
| `JWT_SECRET` | Java 必填，至少 32 字节的随机秘密值；替换密钥会使旧 Token 失效 |
| `AGENT_INTERNAL_TOKEN` | Java、Python 必须配置同一随机秘密值，浏览器不得持有 |
| `DEEPSEEK_API_KEY` / `SILICONFLOW_API_KEY` | Python 模型密钥，优先 DeepSeek；缺少时聊天返回明确错误，健康检查不冒充连通 |
| `AGENT_SERVICE_URL` | Java 访问 Python，默认 `http://127.0.0.1:5000` |
| `AGENT_BASE_URL` / `AGENT_MODEL` | Python 的模型兼容地址与模型名；默认保留原配置，实际可用模型需按所用服务确认 |
| `CORS_ORIGINS` | Java 允许的前端来源，逗号分隔；默认 localhost 和 127.0.0.1 的 5174 端口 |
| `DB_URL` / `DB_USERNAME` / `DB_PASSWORD` | 可覆盖 H2 连接；不设置时沿用模块内文件数据库 |

启动前为 Java 配置 `JWT_SECRET`，为 Java/Python 配置相同的 `AGENT_INTERNAL_TOKEN`。可用 PowerShell `[Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(32))` 在本机生成随机值。环境变量仅作用于当前终端及其子进程；使用多个终端时要分别配置，不能在两个终端独立生成不同内部令牌。

Java 对应配置键为 `agent.service-url`（命令行覆盖用 `--agent.service-url=...`）。不要再使用旧的 `agent.base-url`：Spring 会把共享环境中的 Python `AGENT_BASE_URL` 绑定到这个旧键，导致 Java 错连模型服务并返回 404。配置回归测试覆盖了两个变量同时存在的启动场景。

## 启动

### 从当前演示切换真实 DeepSeek

根目录 `deepseek.local.json` 为本机私有配置，已加入 Git 忽略；`deepseek.local.example.json` 是空密钥模板。只在本机编辑 `apiKey`，不要发到聊天或提交到 Git。`model` 默认 `deepseek-flash`，地址固定为 DeepSeek 官方兼容 API。模型名称依据 [官方接入文档](https://api-docs.deepseek.com/) 核对；新模型显式禁用 thinking，沿用现有 user/assistant/tool 上下文结构。

填好后可让 Codex 停止旧模拟预览并运行 `python -B scripts/start_deepseek.py`。脚本启动真实 Python/Java 和纯前端，不启动模拟模型；使用原预览端口与独立内存 H2。若端口占用会拒绝启动，不会终止未知进程。未配置密钥时明确报错，不回退到固定回答。`python -B scripts/start_deepseek.py --check` 只检查配置格式，不联网验证密钥。

本机已有 Python 位于 `D:\Codex\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe`；启动脚本也可由已安装核心依赖的项目解释器运行。日志和 PID 记录在 `.cache/deepseek-preview`，不会记录密钥。启动检查不调用付费模型；用户发起真实聊天或规划后使用 DeepSeek API 额度。

Python（使用已有解释器创建项目内环境，不需要全局安装）：

```powershell
cd travel-agent-py
python -m venv .venv
.venv/Scripts/python.exe -m pip install --cache-dir ../.cache/pip -r requirements.txt
.venv/Scripts/python.exe -B server.py
```

默认仅监听 `127.0.0.1:5000`。不安装 torch，也不自动下载模型。需要向量 RAG 时参见 [Python 操作说明](../travel-agent-py/OPERATIONS.md)，另装 `requirements-rag.txt` 并指定已有本地模型和索引。当前可选 RAG 每次检索在独立进程加载本地模型，延迟与内存成本较高，不是性能优化成果。

Java（另一个终端，设置好环境变量与 Java 17/21）：

```powershell
cd travel-server-java
./mvnw.cmd package
java -jar target/travel-server-java-1.0.0.jar
```

默认不创建 demo 账号，请注册。只在明确需要演示账号时追加 `--spring.profiles.active=demo`；账号仍为 `demo / demo123`。H2 控制台默认关闭。

前端：

```powershell
cd travel-h5
npm ci --cache .cache/npm
npm run dev
```

打开 `http://localhost:5174`。构建为 `npm run build`；生产静态托管需将 `/api` 反向代理到 Java，并关闭 SSE 缓冲。当前 `deploy` 是之前已存在的部署副本，本次未覆盖，不能视为最新发布包。

## 测试与行为边界

- 前端：`npm test`、`npm run build`。
- Java：`mvnw.cmd test` 或 `mvnw.cmd package`；自动化测试使用独立内存 H2。
- Python：安装核心依赖后，`python -B -m unittest discover -s tests -v`。
- 测试模拟模型，不需真实密钥，不会调用付费服务。真实模型质量和向量检索需另外验收。
- Java 保留公开接口；非流式规划也使用共享的 10 工作线程、20 等待容量和内部流式接口。容量不足返回繁忙；这不是吞吐量承诺。
- SSE 必须收到终止事件；部分文字、异常断流和错误均不能视为成功。浏览器取消先清理状态，Java 检测到断连或截止后取消上游；断连检测受网络和 10 秒心跳影响，并非即时远程事务回滚。
- 模型成功后，Java 先原子取得完成权，再成对提交历史。截止/取消先取得终止权则不提交；进入完成阶段后到达的取消不撤销已提交完整问答。数据库提交与客户端接收无法实现跨网络原子一致。
- 会话摘要 `GET /api/chat/sessions?page=0&size=20` 返回分页对象；历史保留原有每日清理三天以前消息的策略。为防旧数据异常膨胀，模型上下文最多扫描最新 40 条记录，筛选最多 10 组完整问答；旧库如有大量孤立消息可能少于 10 组。
- Python `GET /agent/history/{id}` 返回 410；历史请通过 Java 读取。内部错误保留稳定字符串 `code`，Java SSE 原样传递。
- 行程预算、门票、交通都是参考估算；预算不足、无效输出直接报错，不自动反复生成。严格结构校验不代表事实真实性保证。
