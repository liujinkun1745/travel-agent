# 🧳 智能旅游助手

AI 驱动的旅游规划演示项目，支持行程生成、查路线、编辑保存、流式咨询和收藏。

> 当前启动与验证方式见 [运行说明](docs/RUNNING.md)，能力边界与验证结果见 [验证记录](docs/VERIFICATION.md)。Python 无状态，聊天历史统一来自 Java/H2；向量 RAG 需显式启用，默认使用本地参考资料降级，不提供实时票价或联网搜索。

![Vue](https://img.shields.io/badge/Vue-3.4-42b883?logo=vue.js)
![Spring Boot](https://img.shields.io/badge/Spring_Boot-3.2-6db33f?logo=spring)
![Python](https://img.shields.io/badge/Python-3.10+-3776ab?logo=python)
![FastAPI](https://img.shields.io/badge/FastAPI-latest-009688?logo=fastapi)
![DeepSeek](https://img.shields.io/badge/LLM-DeepSeek-536dfe)
![H2](https://img.shields.io/badge/DB-H2-0072b8)

---

## 📸 项目演示

| 首页规划 | 行程详情 | AI 对话 |
|:---:|:---:|:---:|
| ![首页](项目演示/屏幕截图%202026-06-14%20204740.png) | ![详情](项目演示/屏幕截图%202026-06-14%20204827.png) | ![对话](项目演示/屏幕截图%202026-06-14%20205021.png) |

| 我的 | 收藏 | 登录 |
|:---:|:---:|:---:|
| ![我的](项目演示/屏幕截图%202026-06-14%20204856.png) | ![收藏](项目演示/屏幕截图%202026-06-14%20204912.png) | ![登录](项目演示/屏幕截图%202026-06-14%20204801.png) |

<details>
<summary>📷 更多截图</summary>

| 对话历史 | 预算明细 | 规划进度 |
|:---:|:---:|:---:|
| ![对话](项目演示/屏幕截图%202026-06-14%20205039.png) | ![预算](项目演示/屏幕截图%202026-06-14%20204848.png) | ![进度](项目演示/屏幕截图%202026-06-14%20205054.png) |

</details>

---

## ✨ 功能

**快速演示**　登录后在首页点击“预览北京一日游示例”，试着把上午的故宫改为天坛，选步行查路线，再点“保存行程”。从首页右上角或“我的 → 我的行程”重新打开即可继续调整。示例、调整和保存都不调用模型，真实模式下“开始规划”和“咨询 AI 助手”会调用模型。

### 🏠 首页 — 智能规划
- **目的地输入** — 支持 120+ 城市自由输入 + 下拉联想搜索
- **预算与天数** — 输入全团预算上限和 1 至 30 天的旅行时长，设置人数、房间数和消费档次，可填写 500 字以内的偏好
- **快捷入口** — 热门城市卡片轮换，点击一键填入
- **流式进度** — 规划过程通过 SSE 推送检索和生成进度，生成后按实际行程核算费用

### 📋 行程详情
- **折叠日程** — 按天展开/收起，上午/下午/晚上分段
- **景点详情** — 游览时长、门票价格、交通路线、景点介绍
- **预算明细** — 展开住宿、餐饮、交通、门票、备用金查看估算依据。预算上限与已估金额分开显示，待核实项目暂不计入。超支时可查看节省建议，点“调整预算”试算不同档次
- **行程完整性** — 按天数核对每日安排，自动校正乱序和总天数。已有有效行程但缺 1 到 3 天时，最多追加一次模型请求补齐缺少的日期，合并后重新估算费用
- **出行提醒** — 过滤常见的重复声明，优先展示与行程有关的预约、闭馆、末班车等提醒。默认显示前三条，可展开其余内容。没有有效提醒时隐藏此栏
- **逐段推荐** — [配置高德](docs/RUNNING.md#高德逐段推荐)后，展开当天行程自动查询相邻景点的公交、步行和驾车方案。公交优先，短途可步行，公交不便时提示打车。点“查看路线”比较用时、换乘、步行和参考费用，再选方案。
- **比较全天顺序** — 在固定时段和往返地点约束下比较路网耗时，确认后采用建议顺序。未配置高德时仍可使用原有[按天测算与单段导航](docs/RUNNING.md#地点核对和路线比较)。
- **调整与保存** — 修改地点、每人票价、时长和备注，按账号保存和回看行程。换景点后旧票价清空，改票价或切换交通方案会自动重算费用
- **一键咨询** — 每次从行程发起咨询都开启独立会话，带入当前行程和旅行偏好

### 💬 AI 对话
- **实时流式** — SSE 打字机效果 + Markdown 渲染
- **多轮记忆** — 会话上下文保持，支持追问
- **快捷提问** — 预设问题列表 + 分页轮换
- **可选 RAG** — 使用本地模型与 ChromaDB 索引；健康检查显示可用性，未配置时明确降级
- **对话历史** — 会话列表、消息回放、历史删除
- **收藏回答** — 一键收藏 AI 回复，永久保存

### 👤 用户系统
- **JWT 认证** — 注册 / 登录，7 天有效期
- **路由守卫** — 未登录自动跳转登录页
- **个人信息** — 展示登录用户身份；头像上传、昵称修改暂未实现
- **数据隔离** — 对话历史、模型上下文和收藏按登录用户隔离；退出时清理浏览器临时状态

### 🎨 设计
- **移动端优先** — Vant UI 4.x 组件库
- **桌面居中** — `max-width: 480px` 自适应居中
- **AI 气泡** — 白底边框 vs 蓝底白字，清晰区分

---

## 🏗 架构

```
Vue 3 + Vant UI (:5174)
       │ HTTP REST + SSE + JWT (Vite proxy → :8081)
       ▼
Java Spring Boot 3.2 (:8081)   ← 认证网关 + 数据持久化
  Controller → Service → AgentGateway → OkHttp → localhost:5000
  Spring Security + JWT + JPA + H2
       │
       ▼
Python FastAPI Agent (:5000)   ← AI 大脑
  Request-local Tool Calling + optional RAG (ChromaDB)
       │ OpenAI API
       ▼
  DeepSeek LLM
```

| 层 | 技术栈 | 职责 |
|------|------|------|
| 前端 | Vue 3 + Vant 4 + Pinia + Axios | 移动端 UI、SSE 消费、路由守卫 |
| 网关 | Spring Boot 3.2 + JPA + H2 | REST API、JWT 认证、SSE 透传、数据持久化 |
| Agent | FastAPI + ChromaDB + sentence-transformers | AI 推理、Tool Calling、可选 RAG、请求级上下文 |

### 数据存储

| 数据 | 位置 | 说明 |
|------|------|------|
| 用户 / 对话 / 收藏 / 行程 | H2 `data/traveldb.mv.db` | JPA 自动建表，对话 >3 天自动清理，已保存行程独立保留 |
| RAG 知识库 | ChromaDB `travel-agent-py/rag/chroma_db/` | 需本地模型与索引显式启用；内容为参考资料，不保证实时 |
| 登录 Token | 浏览器 localStorage | JWT 7 天有效 |

---

## 🚀 快速开始

### 环境与启动

已验证环境：Node.js 24、Java 21、Python 3.12.14。使用项目内依赖和缓存，详细命令见 [运行说明](docs/RUNNING.md)。

1. 配置 `JWT_SECRET`、`AGENT_INTERNAL_TOKEN`；Java 与 Python 的内部令牌必须一致。
2. Python 安装 `requirements.txt` 并运行 `python -B server.py`，默认 `127.0.0.1:5000`。真实模型密钥在 Python 环境配置。
3. Java 在 `travel-server-java` 运行 `mvnw.cmd package`，再运行 JAR，默认端口 8081。
4. 前端在 `travel-h5` 运行 `npm ci --cache .cache/npm`、`npm run dev`，默认端口 5174。

H2 控制台默认关闭。默认不创建体验账号；只有显式启用 Java `demo` profile 时创建 `demo / demo123`。其他环境请注册账号。页面的“快捷体验”仅填入账号，不自动创建或登录。

Java 的 `AGENT_SERVICE_URL` 指向 Python；Python 的 `AGENT_BASE_URL` 指向模型服务，二者含义不同。

---

## 📡 API

| 方法 | 路径 | 认证 | 说明 |
|------|------|------|------|
| POST | `/api/auth/register` | — | 注册 |
| POST | `/api/auth/login` | — | 登录，返回 JWT |
| POST | `/api/travel/recommend` | JWT | 非流式旅游规划 |
| POST | `/api/travel/recommend/stream` | JWT | 流式规划（SSE 进度） |
| POST | `/api/travel/budget` | JWT | 用当前景点、票价和路段费用重新估算全团开销，无需模型 |
| POST | `/api/travel/chat` | JWT | 流式对话（SSE） |
| POST | `/api/plans` | JWT | 保存完整行程，请求体为 `{"plan": ...}` |
| GET | `/api/plans?page=0&size=20` | JWT | 当前用户的行程摘要，按最近修改排序 |
| GET / PUT / DELETE | `/api/plans/{id}` | JWT | 读取、整份更新或删除本人行程 |
| GET | `/api/chat/sessions?page=0&size=20` | JWT | 分页会话摘要，返回 content/number/size/totalElements/totalPages/last |
| GET | `/api/chat/sessions/{id}/messages` | JWT | 会话消息详情 |
| DELETE | `/api/chat/sessions/{id}` | JWT | 删除会话 |
| POST | `/api/favorites` | JWT | 添加收藏 |
| GET | `/api/favorites` | JWT | 收藏列表 |
| DELETE | `/api/favorites/{id}` | JWT | 删除收藏 |
| GET | Python `/health` | — | 模型配置是否存在、RAG 缓存和索引状态；不执行付费探测 |

---

## 📁 项目结构

```
├── travel-h5/                    # Vue 3 前端
│   └── src/
│       ├── views/                # Home / Detail / Chat / Profile / Login / Register / Favorites
│       ├── components/           # ChatBubble（Markdown 气泡）
│       ├── stores/               # Pinia auth + chat
│       ├── router/               # Hash 路由 + beforeEach 守卫
│       ├── styles/               # 公共样式 + 动画
│       └── utils/                # Axios 封装（JWT 注入 / 401 拦截）
│
├── travel-server-java/           # Spring Boot 网关
│   └── src/main/java/com/travel/server/
│       ├── controller/           # Travel / Auth / ChatHistory / Favorite
│       ├── service/              # 业务逻辑 + Agent 响应 VO 映射
│       ├── gateway/              # AgentGateway（OkHttp → Python Agent）
│       ├── security/             # JWT 工具 + 过滤器 + SecurityConfig
│       ├── entity/               # JPA 实体（User / ChatMessage / Favorite）
│       ├── repository/           # Spring Data JPA 接口
│       ├── config/               # CORS / 异常处理 / DataInitializer
│       └── task/                 # ChatCleanupTask（每日清理 >3 天消息）
│
├── travel-agent-py/              # Python AI Agent
│   ├── agents/                   # TravelAgent（规划）+ ChatAgent（对话）
│   ├── tools/                    # 5 工具 + 内置景点知识库
│   ├── memory/                   # 历史数据类型（无全局会话单例）
│   ├── rag/                      # ChromaDB 向量存储 + Embedder
│   └── server.py                 # FastAPI 入口
│
├── 项目演示/                     # 项目截图
└── README.md
```

---

## 🧠 Agent 工作流

```
用户输入："北京 3天 3000元"
  │
  ├─ ① RAG 检索城市知识（ChromaDB 向量匹配）
  ├─ ② search_spot("天安门", "北京")  → 景点详情、游览时长
  ├─ ③ check_ticket("故宫")            → 门票价格、预约信息
  ├─ ④ 生成并校验每天的三个时段
  └─ ⑤ estimate_budget                → 按人数、房间、天数与行程计算费用
  │
  ▼
校验提取 → 渲染行程卡片 + 预算明细 + 出行提醒
```

---

## 📝 待办

- [ ] Redis 缓存优化
- [ ] RAG 知识库扩展（美食 / 交通 / 贴士）
- [ ] Web 搜索接入真实 API

---

## 📄 License

MIT
