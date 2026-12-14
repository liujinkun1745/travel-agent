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

### 本机演示与回看

在项目根目录使用已建好的项目环境和已打包的 JAR，启动前确认 15000、18081、15174 三个端口空闲。

```powershell
& .\travel-agent-py\.venv\Scripts\python.exe -B scripts/start_deepseek.py --persist
```

打开 [本机预览](http://127.0.0.1:15174/)，快捷体验填入 `demo / demo123` 后点登录。首页的“预览北京一日游示例”不调用模型，真实规划和咨询会使用已配置的 DeepSeek 额度。共享演示账号仅用于示例数据，自己的行程请注册独立账号。

- 加 `--persist` 会在 `travel-server-java/data/preview/` 创建独立的 H2 文件，保留预览账号、聊天、收藏和行程。日志和进程号保存在 `.cache/deepseek-preview/persistent/`。重启需再次使用相同参数并重新登录。不加该参数时仍使用独立内存库。两者均不触碰原有 `data/traveldb.mv.db`。
- “应用调整”会更新本页草稿，点“保存行程”或“保存修改”才写入数据库。离开页面前先保存，重新规划、打开其他行程、切换账号都可能清除或替换草稿。旧版本没有归属标记的草稿在首次打开时清除。
- 原有单段导航通过[百度地图 Web 调起接口](https://lbsyun.baidu.com/docs/webapi?title=mapadjustment%2Furi%2Fhelloworld)打开外部地图。核对成功的地点优先使用同一坐标系的起终点，单段导航和整日路线比较的结果可能不同。
- 规划时可选填 `preferences`，最多 500 字。`budget` 是全团预算上限。`budgetOptions` 可传人数 `people`、房间数 `rooms` 和档次 `tier`，默认一人一间、舒适档。
- 启动器优先使用 `travel-agent-py/.venv`，启动前检查服务依赖，忽略继承的 `PYTHONPATH` 和旧 `.test-deps`。如果项目迁移到新机器，请按下文重建虚拟环境并重新打包。

### 行程费用估算

重新打包 Java、重启 Python 并更新前端即可使用，不需要新增密钥或迁移数据库。每次改票价、人数、档次或已选路线，页面调用 `POST /api/travel/budget`。此接口只做本地计算，不请求模型或外部地图。展开新日期或换景点时仍会按需查路线。

下表为本地估算假设，单位为元。房价第一列适用于北京、上海、广州、深圳、杭州，第二列适用于其余城市。住宿按房间数乘以天数减一计算，一日游不计住宿。首页会在住宿估算已超过上限时提示调整，避免发起明显超支的模型请求。

| 档次 | 五城每间夜 | 其他城市每间夜 | 每人每天餐饮 | 每人每天备用金 |
|---|---:|---:|---:|---:|
| 经济 economy | 210 | 140 | 60 | 10 |
| 舒适 comfort | 300 | 200 | 100 | 20 |
| 品质 premium | 480 | 320 | 160 | 30 |

门票按行程中的每人参考价计算，同日同名景点计一次，明确的旺淡季或区间取上限。可在“调整”里补填每人票价。公交按人数，打车按每车最多 4 人，步行按零元。未查的路线、没有报价的路段、驾车油路费及没有明确价格的门票均标记待核实。剩余金额还要覆盖这些项目和未纳入计算的城际交通、住宿地往返等开支。

返回的 `budgetLimit` 为全团上限，`totalBudget` 是已估金额，等于 `budgetBreakdown` 五项之和，`other` 表示备用金。旧行程缺少上限时暂按原合计试算。保存会保留上限、设置、费用汇总和选定的交通方式。重新打开后按当前查询结果更新交通，尚未展开的日期可能有待核实的路段。

### 高德逐段推荐

初次接入请重新打包 Java。在项目根目录将 `amap.local.example.json` 复制为 `amap.local.json`（已存在时直接编辑，避免覆盖），填入对应的值。私有文件已被 Git 忽略，不要发给他人。

| 本地字段 | 在高德控制台选择 | 用途 |
|---|---|---|
| `webServiceKey` | [Web 服务](https://lbs.amap.com/api/webservice/create-project-and-key) 的 Key | Python 检索景点及路线 |
| `jsKey` | [Web 端 JS API](https://lbs.amap.com/api/javascript-api-v2/prerequisites) 的 Key | 浏览器按需加载交互地图 |
| `securityJsCode` | 同一个 JS API Key 的安全密钥 | 由本地前端服务器代理添加，浏览器不接收此密钥 |

只填第一项即可查询路线，地图展示需要后两项成对填写。使用 `scripts/start_deepseek.py --check` 离线检查格式，按上文启动或重启三个进程。若各项留空且未设置对应环境变量，仍使用原来的路线界面。`TRAVEL_MAP_PROVIDER=off` 会关闭自动查询。

新规划及北京示例默认采用逐段推荐。展开一天，页面会对两段分别发起查询。每段最多两次地点搜索和公交、步行、驾车各一次，打车复用驾车时间且不含候车。每个模式的备选数由[高德路径规划服务](https://lbs.amap.com/api/webservice/guide/api/newroute)返回结果决定。旧行程点“逐段推荐 · 高德”可主动切换。用“比较全天顺序”可切回下文的原有服务。

短途步行不超过 900 米且不超过 15 分钟时优先步行。通常优先公交，在最快公交方案的 10 分钟范围内优先少换乘、少步行。按驾车耗时预计节省至少 30 分钟，或公交需换乘至少两次或步行至少 1.5 公里且预计能节省至少 15 分钟时，推荐打车。公交无可用结果时显示原因和能查到的备选。选择出行方案会更新费用估算，预算上限保持不变。

博物馆有多个分馆时，可以在景点下方选择本次查路线的场馆，前后两段一起更新。要长期保留准确的分馆或入口名称，可用“调整”编辑地点并保存。临时地址需手动点查询。保存和咨询时会使用汇总交通费，不写入高德原始路线、坐标、逐段报价和步骤。外部高德导航也会按起终点和方式重新规划。

分开启动时给 Python 设置 `AMAP_WEB_SERVICE_KEY`，给前端开发服务器设置 `TRAVEL_AMAP_ENABLED=1`、`AMAP_JS_KEY` 和 `AMAP_SECURITY_JS_CODE`。生产构建仅需设置前两项前端变量，另须在站点服务器按[高德代理说明](https://lbs.amap.com/api/javascript-api-v2/guide/abc/jscode)实现同源 `/_AMapService` 代理。控制台建议限制服务器出口 IP 和浏览器域名。演示以少量测试为限，正式使用前核对[高德服务协议](https://lbs.amap.com/pages/terms)和账号授权、配额。

### 地点核对和路线比较

升级时需重新打包 Java、重启 Python 并更新前端。旧行程可以在详情页直接测算，无需再次请求模型。

1. 未启用高德时，首页“生成时核对交通”默认稍后按天查，选择步行或驾车后，生成过程中会逐日复核。也可以打开北京示例，点当天的“测算路线”，这一步只调用地图。
2. “往返地点与固定时段”可选填酒店或公共地标全名。填入时比较从该处出发、游览三站后返回的总耗时。留空时只比较两段站间交通。请勿在共享演示账号保存私人住址。
3. 每天枚举至多 6 种顺序，分别计算去程和回程。晚上默认固定，夜市、预约等关键词对应的时段受保护。时间相同或改善不足 3 分钟时保留原安排。原路线不通而其他顺序可达时，仅提示可达方案。点“采用建议顺序”再保存，才会更改已保存的行程。
4. 检索不到、同名不唯一、重复地点或地图超时时，会标明原因，不把未知路段计算为零。可用“调整”填入同城地点全名后重试。单日核对最多等待约 24 秒，生成阶段整次地图复核预留约 28 秒，超时的日期可按天补查。

**免密钥模式**只适用于低频、本地、非商业演示。使用 [Photon](https://github.com/komoot/photon) 查询同城地点，用 [OSRM](https://routing.openstreetmap.de/about.html) 获取步行和驾车路网耗时，数据来自 [OpenStreetMap 贡献者](https://www.openstreetmap.org/copyright)。[反馈地图问题](https://www.openstreetmap.org/fixthemap)。公共服务可能记录地点查询与坐标，使用限制见 [OSRM 演示服务说明](https://github.com/Project-OSRM/osrm-backend/wiki/Demo-server)。服务端单进程按来源间隔至少 1.05 秒，最多缓存 128 项，15 分钟过期。无实时路况、公交班次或营业时间校验。坐标可能落在景区中心，路网起终点可能是临近道路，出发前请核对出入口。

**百度服务端模式**可选。在 Python 服务环境中配置 `BAIDU_MAP_AK`，或在本机私有的 `deepseek.local.json` 中加入 `baiduMapAk` 再用预览脚本启动。只把密钥交给 Python，不放入 Vue，不提交到 Git。选择服务端应用并按部署出口设置 IP 校验。需要开通[地点检索](https://lbsyun.baidu.com/docs/webapi?title=placev3%2Fguide%2Fwebservice-placeapiV3%2FinterfaceDocumentV3)、[批量算路](https://lbsyun.baidu.com/docs/webapi?title=routematrix%2Froutchtout)及按需开通[同城公交](https://lbsyun.baidu.com/docs/webapi?title=directionlite%2Fguide%2Fwebservice-lwrouteplanapi%2Ftransit)。注意配额按路线数扣减，三点矩阵最多 9 条，加往返地点最多 16 条。公交按方向分别查询，最多 6 或 12 次。请核对账号的权限、并发、费用和使用条款。

未显式设置 `TRAVEL_MAP_PROVIDER` 时有 AK 选百度，否则选免密钥模式。也可指定 `baidu`、`osm` 或 `off`。百度调用失败不会改发给其他服务。正式环境请配置获授权的地图服务、设为 `off`，或通过 `PHOTON_URL`、`OSRM_CAR_URL`、`OSRM_FOOT_URL` 指定自建服务根地址。

生成行程时，选择的交通方式会随规划需求一起交给模型。详情页按天测算不调用模型，会向地图服务传递地点及坐标。测算结果与选填的往返地点会随行程保存。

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
