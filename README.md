# 智能旅游助手

输入目的地、天数和全团预算，生成每天上午、下午、晚上的游览安排。打开任意一天，比较相邻景点之间的交通方案，换景点或改票价后就能看到预算变化。

[项目演示](#项目演示) · [快速开始](#快速开始) · [高德地图配置](docs/RUNNING.md#高德逐段推荐) · [验证记录](docs/VERIFICATION.md)

## 项目演示

**北京一日游 · 故宫博物院 → 景山公园 → 什刹海**

| 01　设置旅行偏好 | 02　查看每日路线 | 03　核对全团费用 |
| :---: | :---: | :---: |
| ![北京一日游规划表单](项目演示/01-plan.jpg) | ![上午游览故宫并查看前往景山的推荐交通](项目演示/02-day.jpg) | ![总预算 260 元，已估 196 元，一项待核实](项目演示/05-budget.jpg) |

**260 元是预算上限。** 图中餐饮 100 元、交通 6 元、门票 70 元、备用金 20 元，一日游无需住宿，合计 196 元。还有一项门票待核实，所以暂估剩余的 64 元仍可能变化。

登录后点击「预览北京一日游示例」即可体验这份行程。截图中的交通数据为模拟数据，仅用于展示方案对比。

<details>
<summary>展开查看路线对比、景点调整和保存回看</summary>

两条模拟公交方案都直达，票价均为 3 元。方案一用时 20 分钟，步行 400 米。方案二多花 2 分钟，步行距离缩短至 330 米。点选方案可以查看分段步骤，再点「采用此方案」。

| 比较交通方案 | 调整上午的景点 | 重新打开已保存行程 |
| :---: | :---: | :---: |
| ![公交用时和步行距离对比](项目演示/03-routes.jpg) | ![修改地点、时长、门票和备注](项目演示/04-edit.jpg) | ![查看保存状态与更新后的路线](项目演示/06-saved.jpg) |

点时段右上角的「调整」可以更换景点。换地点后，原票价会清空，相邻路段需要重新查询。点击「保存行程」，再从「我的行程」打开，便能继续编辑。

</details>

## 行程如何生成

| 环节 | 处理方式 |
| --- | --- |
| 安排景点 | DeepSeek 根据目的地、1 至 30 天的行程长度、人数、房间数、消费档次和偏好生成草案。可查询本地景点资料，向量检索默认关闭。 |
| 校验行程 | Python 核对目的地、日期和每天三个时段，纠正乱序和总天数。已有有效行程但缺 1 至 3 天时，最多追加一次模型请求补齐，再核算费用。 |
| 比较交通 | 配置高德后，展开当天才查询相邻景点的路线。优先公交，短途可步行，公交不便时会考虑打车。也可以固定预约时段，比较全天游览顺序后自行决定是否采用。 |
| 估算费用 | 按人数计算餐饮、门票和备用金，按房间数和晚数计算住宿。交通只计已知的景点间费用，往返目的地和酒店的费用另算。未知价格标记为待核实。 |
| 调整与回看 | 修改景点、时长、票价或备注，按账号保存。从「我的行程」重新打开时更新路线。出行提醒优先展示与日期和景点相关的内容。 |
| 继续咨询 | 从行程打开独立对话，带入当前安排和费用。支持流式回复、追问、历史回放和收藏。 |

**使用边界**　同名地点需要确认具体场馆或入口。生成时的交通描述属于估算，地图结果取决于查询时的服务响应。出发前请核实票价、开放时间和预约要求。

## 快速开始

已验证 Windows、Node.js 24、JDK 21、Python 3.12。以下命令在项目根目录的 PowerShell 中运行。首次构建需要联网下载依赖。

### 1. 安装依赖并打包

```powershell
npm.cmd --prefix travel-h5 ci --cache .cache/npm
python -m venv travel-agent-py/.venv
$python = ".\travel-agent-py\.venv\Scripts\python.exe"
& $python -m pip install --cache-dir .cache/pip -r travel-agent-py/requirements.txt
.\travel-server-java\mvnw.cmd package
```

### 2. 配置服务

- **DeepSeek**　将 [deepseek.local.example.json](deepseek.local.example.json) 复制为 `deepseek.local.json`，填写 `apiKey`。下方一键启动脚本要求配置密钥。打开内置北京示例、编辑和保存不会调用模型。
- **高德地图（可选）**　将 [amap.local.example.json](amap.local.example.json) 复制为 `amap.local.json`。填写 `webServiceKey` 可查路线，显示交互地图还需配对的 `jsKey` 和 `securityJsCode`。详见[配置说明](docs/RUNNING.md#高德逐段推荐)。
- 已有本地配置时直接编辑，避免覆盖。两份私有文件均应留在本机。真实规划、咨询和地图查询可能消耗对应服务的额度。

### 3. 启动本地预览

```powershell
& $python -B scripts/start_deepseek.py --check
& $python -B scripts/start_deepseek.py --persist
```

打开 [本机预览](http://127.0.0.1:15174/)，点击「测试用户」填入 `demo / demo123` 后登录，选择「预览北京一日游示例」。`--check` 仅检查配置格式，`--persist` 使用独立的 H2 文件保留演示记录。演示账号只适合公开样例。

无需模型密钥时，可下载[独立手机路线原型](travel-h5/demos/route-mobile.html)并用浏览器打开，体验静态路线切换。完整应用也支持[分别启动三个服务](docs/RUNNING.md#从当前演示切换真实-deepseek)。

## 技术架构

```text
Vue 3 + Vant 4 + Pinia
    │ REST / SSE
Spring Boot + Spring Security + JPA ── H2
    │ 内部令牌
FastAPI ── DeepSeek / 地图服务 / 可选 ChromaDB
```

| 模块 | 预览端口 | 单独启动 | 主要职责 |
| --- | ---: | ---: | --- |
| [travel-h5](travel-h5/src) | 15174 | 5174 | 移动端表单、行程编辑、路线选择和费用明细 |
| [travel-server-java](travel-server-java/src/main/java/com/travel/server) | 18081 | 8081 | JWT 认证、账号隔离、持久化和流式转发 |
| [travel-agent-py](travel-agent-py) | 15000 | 5000 | 模型工具调用、行程校验、路线比较和预算计算 |

Java 管理用户、行程、聊天历史与收藏。Python 按请求接收上下文，默认使用本地参考资料。高德 Web 服务密钥由后端使用，浏览器按需加载地图。

<details>
<summary>主要 API</summary>

| 方法 | 路径 | 认证 | 说明 |
|------|------|------|------|
| POST | `/api/auth/register` | — | 注册 |
| POST | `/api/auth/login` | — | 登录，返回 JWT |
| POST | `/api/travel/recommend` | JWT | 非流式旅游规划 |
| POST | `/api/travel/recommend/stream` | JWT | 流式规划（SSE 进度） |
| POST | `/api/travel/routes` | JWT | 比较相邻景点的交通方案或全天路线 |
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

</details>

## 测试与验证

2026-12-14 的本地回归共通过 202 项测试，其中前端 64 项、Java 28 项、Python 102 项、启动脚本 8 项。Vite 生产构建与 Java 打包均通过。自动化测试使用模拟服务，真实模型与地图的联调结果单独记录。

[测试命令](docs/RUNNING.md#测试与行为边界) · [实测结果和限制](docs/VERIFICATION.md)

## License

MIT
