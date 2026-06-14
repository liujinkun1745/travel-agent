# 🧳 智能旅游助手

AI 驱动的全栈旅游规划平台 — 个性化行程推荐 + 实时流式对话 + RAG 知识增强 + 用户系统。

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

### 🏠 首页 — 智能规划
- **目的地输入** — 支持 120+ 城市自由输入 + 下拉联想搜索
- **预算 & 天数** — 滑动选择预算范围和旅行天数
- **快捷入口** — 热门城市卡片轮换，点击一键填入
- **流式进度** — 规划过程 SSE 实时推送：检索知识库 → 查景点 → 算预算 → 生成行程

### 📋 行程详情
- **折叠日程** — 按天展开/收起，上午/下午/晚上分段
- **景点详情** — 游览时长、门票价格、交通路线、景点介绍
- **预算明细** — 住宿 / 餐饮 / 交通 / 门票 / 其他费用分项汇总
- **温馨提示** — 预约提醒、装备建议等 AI 生成贴士
- **一键咨询** — 跳转 AI 助手并自动带入行程上下文

### 💬 AI 对话
- **实时流式** — SSE 打字机效果 + Markdown 渲染
- **多轮记忆** — 会话上下文保持，支持追问
- **快捷提问** — 预设问题列表 + 分页轮换
- **RAG 增强** — ChromaDB 本地知识库检索，回答更精准
- **对话历史** — 会话列表、消息回放、历史删除
- **收藏回答** — 一键收藏 AI 回复，永久保存

### 👤 用户系统
- **JWT 认证** — 注册 / 登录，7 天有效期
- **路由守卫** — 未登录自动跳转登录页
- **个人信息** — 头像上传、昵称修改
- **数据隔离** — 对话历史 + 收藏按用户隔离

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
  Tool Calling Loop + RAG (ChromaDB) + Session Memory
       │ OpenAI API
       ▼
  DeepSeek LLM
```

| 层 | 技术栈 | 职责 |
|------|------|------|
| 前端 | Vue 3 + Vant 4 + Pinia + Axios | 移动端 UI、SSE 消费、路由守卫 |
| 网关 | Spring Boot 3.2 + JPA + H2 | REST API、JWT 认证、SSE 透传、数据持久化 |
| Agent | FastAPI + ChromaDB + sentence-transformers | AI 推理、Tool Calling、RAG 检索、会话记忆 |

### 数据存储

| 数据 | 位置 | 说明 |
|------|------|------|
| 用户 / 对话 / 收藏 | H2 `data/traveldb.mv.db` | JPA 自动建表，对话 >3 天自动清理 |
| RAG 知识库 | ChromaDB `travel-agent-py/rag/chroma_db/` | 景点 11 条，美食/交通/贴士待扩展 |
| 登录 Token | 浏览器 localStorage | JWT 7 天有效 |

---

## 🚀 快速开始

### 环境要求

| 依赖 | 版本 |
|------|------|
| Node.js | ≥ 18 |
| Java | ≥ 17 |
| Python | ≥ 3.10 |

### 启动步骤

> ⚠️ 严格按顺序启动：Python Agent → Java 后端 → Vue 前端

```bash
# 0. 设置 API Key（必需）
export DEEPSEEK_API_KEY="sk-xxxxxxxx"
export HF_HUB_OFFLINE=1              # 阻止 sentence-transformers 联网超时

# 1. Python Agent
cd travel-agent-py
pip install -r requirements.txt
python server.py                     # → :5000

# 2. Java 后端
cd travel-server-java
./mvnw clean package -DskipTests     # 首次编译
./mvnw spring-boot:run               # → :8081

# 3. Vue 前端
cd travel-h5
npm install                          # 首次安装依赖
npm run dev                          # → :5174
```

浏览器打开 **http://localhost:5174**

### 测试账号

启动后 `DataInitializer` 自动创建：**`demo` / `demo123`**

---

## 📡 API

| 方法 | 路径 | 认证 | 说明 |
|------|------|------|------|
| POST | `/api/auth/register` | — | 注册 |
| POST | `/api/auth/login` | — | 登录，返回 JWT |
| POST | `/api/travel/recommend` | JWT | 非流式旅游规划 |
| POST | `/api/travel/recommend/stream` | JWT | 流式规划（SSE 进度） |
| POST | `/api/travel/chat` | JWT | 流式对话（SSE） |
| GET | `/api/chat/sessions` | JWT | 对话历史列表 |
| GET | `/api/chat/sessions/{id}/messages` | JWT | 会话消息详情 |
| DELETE | `/api/chat/sessions/{id}` | JWT | 删除会话 |
| POST | `/api/favorites` | JWT | 添加收藏 |
| GET | `/api/favorites` | JWT | 收藏列表 |
| DELETE | `/api/favorites/{id}` | JWT | 删除收藏 |
| GET | `/health` | — | Python Agent 健康检查 |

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
│   ├── memory/                   # 多租户会话管理（LRU 淘汰）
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
  ├─ ④ calc_budget(3000, 3, "北京")   → 住宿/餐饮/交通分配
  └─ ⑤ travel_plan_done               → 强制输出结构化 JSON
  │
  ▼
校验提取 → 渲染行程卡片 + 预算明细 + 温馨提示
```

---

## 📝 待办

- [ ] Redis 缓存优化
- [ ] RAG 知识库扩展（美食 / 交通 / 贴士）
- [ ] Web 搜索接入真实 API

---

## 📄 License

MIT
