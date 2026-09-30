# Agent 开发协作规范

> AI 协作助手的项目说明书。协作前先读本文件，理解技术栈、目录结构、数据口径、
> 开发纪律与协作红线，避免误操作。
>
> 与本文件配套的**最终交付文档**在 `docs/`（01 技术 / 02 插件架构 / 03 数据库 / 04 运维 / 05 策略需求）。
> 本文件**不再重复**这些文档的内容，遇到细节请直接 `Read` 对应文件；本文件保留的
> 是 AI 协作出错的常见场景：速查表、定位索引、协作禁令。

---

## 1. 项目概览

面向 A 股的「历史数据分析 + 重点股票监控」系统，模块化单体。

- 拉取几百只 A 股近 10 年日线数据并持久化；
- 按插件化策略对每只股票批量分析，产出「信号 + 阈值」；
- 可视化展示 K 线（日/周/月）与指标；
- 两阶段监控：离线算阈值，实时只盯「接近阈值」的子集并报警；
- 对用户关键操作留痕（审计）。
- **唯一外部中间件**：MySQL。无 Redis / 无消息队列 / 无 ORM / 无 WebSocket / 无前端路由。
- **两条扩展轴**：数据源可插拔（`DataSource`）、策略插件化（`Strategy`）。

### 端到端数据流

```
腾讯自选股 ──采集(仅采集/重同步动作)──► MySQL(stock 库) ──REST API──► React 前端
                 ▲                                                         │
                 └── APScheduler 定时增量采集 ──────────────────────────────┘
```

数据**只在采集/重同步动作时**从腾讯接口拉取写库；K 线分析页运行时**零外部接口**，
全读本地 MySQL。前端经 Vite 代理把 `/api` 转发到 8000，页面不直接连数据源。

### 关键业务概念速查

| 概念 | 含义 |
|---|---|
| 采集 / 断点续传 | 拉日线写库；`collect_progress` 记进度，中断后从断点继续 |
| 重同步 | 指定日期区间先删后写（对齐行情源最新），区间外保留 |
| 同步到最新 | 逐股以各自 `last_kline_date` 为起点增量拉到今天 |
| 后复权 HFQ | K 线存储口径（累计分红送转的复权价） |
| 代码归一化 | 统一 `sh600000` 形式，6 位数字按首位推断市场 |
| 两阶段监控 | 离线算「信号+阈值」，实时只盯接近阈值的活跃集 |
| 活跃集 | 内存集合：现价接近策略阈值的股票子集 |
| 信号 / 阈值 / 方向 | 策略输出：`buy/sell/hold` + 触发价 + `above/below` |

> 监控/报警/插件细节 → 详见 `docs/02-插件式架构与两阶段监控设计.md`。

---

## 2. 技术栈

| 层 | 选型 | 关键说明 |
|---|---|---|
| 后端 | FastAPI + Uvicorn（8000，`/docs` Swagger） | 详细方案 → `docs/01` |
| 任务调度 | APScheduler | 单例端口锁 18765 防 --reload 双进程重复触发 |
| 计算 | pandas / numpy | 策略计算、K 线重采样 |
| DB | pymysql（原生 SQL，无 ORM） | `DictCursor`，所有 SQL 必须参数化 |
| 配置 | pydantic-settings | 环境变量前缀 `STOCK_*`，见 `core/config.py` |
| 数据源 | 腾讯自选股（`urllib`，零第三方 HTTP 依赖） | 接口节点 hfqday/qfqday/day（指数走 day） |
| 前端 | React 18 + TS 5 + Vite 5（5173） | `@/` → `src/`；无 react-router |
| 图表 | KLineChart 9 | K 线 + MA + VOL/MACD/KDJ/RSI |
| 状态 | Zustand（`stores/appStore.ts` 切页） | 不用 react-router |
| 请求 | fetch 封装（`api/client.ts`） | 不用 TanStack Query |
| DB | MySQL 8.x | 本机 8.4.9，`127.0.0.1:3306` / `stock` / `root` 空密码，服务 `MySQL84` |
| Python | 本机 `D:\program\python\python.exe`（3.13.x） | **不用** WorkBuddy 管理版/venv |
| Node | 本机 `D:\program\node`（v22.22.2） | 同上 |
| 依赖管理 | 装到本机 `D:\program` 环境，不污染系统 | 见 §9.2 红线 |

> 详细的选型理由、技术选型与整体架构 → 详见 `docs/01-技术选型与整体架构设计.md`。

---

## 3. 目录结构与模块划分

> 只记「目录含义 + 该放什么文件」，核心文件单列文件名与含义。
> 各功能业务文件不逐一列举，开发时按功能到对应目录去找。

### 3.1 目录树（概览）

```
stock/
├── docs/                  # 设计文档：01 技术 / 02 插件架构 / 03 数据库 / 04 运维 / 05 策略需求
├── backend/               # Python 后端
│   ├── app/               #   应用代码（按功能分包，见 3.2）
│   ├── sql/               #   建表/变更 SQL 脚本
│   ├── tests/             #   测试脚本
│   ├── pyproject.toml
│   └── Dockerfile
├── frontend/              # React 前端
│   └── src/               #   前端源码（按功能分包，见 3.3）
├── tools/                 # 开发工具（lagun 数据库 Web 客户端）
├── logs/                  # 运行日志
├── .pids/                 # 进程 PID 文件
├── stock.ps1 / stock.bat  # 服务管理脚本
├── docker-compose.yml     # 部署用（开发不建议）
└── agent.md               # 本文件
```

### 3.2 后端目录职责（`backend/app/`）

| 目录 / 文件 | 职责 · 放什么文件 |
|---|---|
| `main.py` | FastAPI 入口：注册各 router、lifespan 启停调度器、健康检查 |
| `api/` | REST 路由，**一个功能一个文件**（如 collect / kline / watchlist） |
| `collector/` | 数据采集与基础数据服务；`datasources/` 下放数据源插件（base.py 抽象 + 各实现） |
| `strategy/` | 策略引擎；`strategies/` 下放策略插件（base.py 抽象 + 各策略实现） |
| `monitor/` | 实时监控（活跃集筛选、行情轮询） |
| `alert/` | 报警引擎（阈值判定、去重、落库） |
| `audit/` | 操作审计日志 |
| `schemas/` | Pydantic 请求/响应模型 |
| `db/` | 数据库连接与 SQL（`connection.py` 提供 `get_connection()`） |
| `core/` | 全局配置、依赖注入、进程内缓存 |
| `tasks/` | APScheduler 定时任务 |

### 3.3 前端目录职责（`frontend/src/`）

| 目录 / 文件 | 职责 · 放什么文件 |
|---|---|
| `pages/` | 页面组件，**一个功能页一个文件**（Analysis / Watchlist / Collect / Dashboard 等） |
| `components/` | 可复用组件：`layout/` 布局、`kline/` K 线相关、`ui/` 基础 UI 原语 |
| `hooks/` | 自定义 hook（usePolling 等） |
| `stores/` | Zustand 全局状态（`appStore.ts`） |
| `lib/` | 纯工具函数（`kline.ts` 重采样/格式化、`format.ts` 日期/状态） |
| `api/` | fetch 封装（`client.ts`，统一请求入口） |
| `types/` | 接口类型定义（`api.ts`） |
| `main.tsx` | 应用入口 |
| `App.tsx` | 页面分发（switch，无路由） |
| `nav.ts` | 侧边导航配置 |

### 3.4 核心文件清单

| 文件 | 含义 |
|---|---|
| `backend/app/main.py` | 应用入口，挂载 router + 启停调度器 |
| `backend/app/core/config.py` | 全局配置（`STOCK_*` 环境变量） |
| `backend/app/db/connection.py` | 数据库连接（`get_connection()`） |
| `backend/app/collector/datasources/base.py` | 数据源抽象接口 `DataSource` |
| `backend/app/collector/datasources/tencent_ws.py` | 腾讯自选股实现 + `normalize_code` 代码归一化 |
| `backend/app/collector/service.py` | 采集服务 `CollectorService`（断点续传/幂等落库/重同步） |
| `backend/app/strategy/strategies/base.py` | 策略抽象 `Strategy` + `StrategyResult` |
| `backend/app/tasks/scheduler.py` | APScheduler 定时任务 + 跨进程单例锁 |
| `backend/sql/schema.sql` | 建表脚本（11 表 + 1 视图，幂等可重跑） |
| `frontend/src/api/client.ts` | 统一 fetch 封装 |
| `frontend/src/stores/appStore.ts` | Zustand 全局状态（切页 / 当前标的 / 周期） |
| `frontend/src/lib/kline.ts` | K 线数据转换、周/月 K 重采样、格式化 |
| `frontend/src/types/api.ts` | 后端接口类型定义 |
| `stock.ps1` / `stock.bat` | 服务管理脚本（详见 `docs/04`） |

### 3.5 模块实现状态

- **已实现**：采集、K 线查询、股票池、基础信息同步、定时任务、数据源适配器；
  前端 Watchlist / Analysis / Collect / Dashboard 四个页面。
- **部分实现**：`strategy` 已提供策略配置注册表、列表/保存 API 与策略中心配置页；具体策略算法、
  专属编辑模板和策略跑批仍待按业务逐个实现。
- **占位/待实现**：`monitor`、`alert`、`audit`、`schemas` 均为空模块；前端 monitor / alerts / audit 页面走 Placeholder。

### 3.6 功能/需求 → 文件快速定位（动手前先查这张表，不必全项目搜索）

**A. 需求/改动 → 目标文件**

| 你要做什么 | 去改哪里 |
|---|---|
| 新增/修改 REST 接口 | `backend/app/api/<功能>.py` → `backend/app/main.py` 注册 router |
| 新增数据源 | `backend/app/collector/datasources/<新源>.py`（继承 DataSource）→ `core/config.py` 切 datasource |
| 新增策略 | `backend/app/strategy/strategies/<策略>.py`（继承 Strategy）+ `backend/app/strategy/registry.py` 注册配置元数据 → `sql/schema.sql` 的 `strategy` 表插记录 |
| 改采集/落库/断点续传 | `backend/app/collector/service.py` |
| 改数据源字段解析 | `backend/app/collector/datasources/tencent_ws.py` |
| 改定时任务 | `backend/app/tasks/scheduler.py` |
| 改全局配置 | `backend/app/core/config.py` |
| 改数据库表结构 | `backend/sql/schema.sql`（+ 用到该表的 service/api 内 SQL） |
| 改前端页面 | `frontend/src/pages/<页面>.tsx` |
| 改策略配置中心 | `backend/app/api/strategy.py` + `backend/app/strategy/registry.py` + `frontend/src/pages/Strategies.tsx` |
| 改 K 线图/指标 | `frontend/src/components/kline/KLineChart.tsx` + `frontend/src/lib/kline.ts` |
| 改接口类型定义 | `frontend/src/types/api.ts` |
| 改请求封装/代理 | `frontend/src/api/client.ts`（代理在 `frontend/vite.config.ts`） |
| 改全局状态 | `frontend/src/stores/appStore.ts` |
| 改侧边导航/加页面入口 | `frontend/src/nav.ts` + `frontend/src/App.tsx` |
| 改格式化/工具函数 | `frontend/src/lib/format.ts` / `frontend/src/lib/kline.ts` |
| 改服务启动/端口/日志 | `stock.ps1` / `stock.bat` |

**B. 页面 ↔ 接口 ↔ 后端文件（改前端先看它调的谁）**

| 前端页面 | 调用的接口 | 后端实现 |
|---|---|---|
| 股票池 `pages/Watchlist.tsx` | `/api/watchlist` 增删查、`/search`、`/resync`、`/sync-latest` | `api/watchlist.py` → `collector/service.py` |
| 股票分析 `pages/Analysis.tsx` | `/api/kline/list`、`/api/kline/{code}` | `api/kline.py` |
| 行情概览 `pages/Dashboard.tsx` | `/api/collect/progress`、`/api/collect/tasks` | `api/collect.py` |
| 数据采集 `pages/Collect.tsx` | `/api/collect/kline`、`/api/collect/basic` | `api/collect.py` → `collector/service.py` |

**C. 问题排查 → 先看哪（不改代码也能定位）**

| 现象 | 先看 |
|---|---|
| 接口 404 | `main.py` 是否注册该 router、路径前缀是否匹配 |
| 采集失败 / 无数据 | `collector/service.py` + `logs/backend.log` / `backend.err.log` |
| 前端页面空白 / 502 | 后端是否启动（`stock.ps1 status`）+ `vite.config.ts` 的 `/api` 代理 |
| 定时任务不跑 / 重复跑 | `tasks/scheduler.py` 单例锁（端口 18765） |
| 端口被占用 | `stock.ps1 status`（脚本会报占用进程 PID） |
| 中文日志乱码 | 启动参数 `-X utf8` / `PYTHONUTF8=1`（stock.ps1 已带） |

---

## 4. 数据库结构（速查）

> **详细表结构、字段、索引、查询模式、SQL 编写约定、维护策略 → 详见 `docs/03-数据库表结构设计.md`**。
> 本节只列**必看速查 + 改造时易踩坑的差异**。

| # | 表 | 用途 | 量级 |
|---|---|---|---|
| 1 | `stock` | 股票基础信息（PK `code`） | 千级 |
| 2 | `trade_calendar` | 交易日历 | 万级 |
| 3 | `daily_kline` | 日线行情（**核心大表**，PK `(code, trade_date)`） | 百万级 |
| 4 | `watchlist` | 关注股票池（`code` UNIQUE） | 百级 |
| 5 | `collect_progress` | 采集进度（断点续传，PK `code`） | 千级 |
| 6 | `strategy` | 策略运行时配置（PK `strategy_key`） | 十级 |
| 7 | `strategy_result` | 策略结果 + 阈值（两阶段监控枢纽） | 十万级 |
| 8 | `extreme_record` | 极值策略高低值与关键节点 | 千级至十万级 |
| 9 | `alert_record` | 报警记录（`dedup_key` UNIQUE 去重） | 万级 |
| 10 | `task_record` | 任务执行记录（前端轮询进度） | 万级 |
| 11 | `operation_log` | 操作审计日志 | 万级 |

视图：`v_latest_strategy_result`（每只股票 × 每策略的最新结果）。

**改造时常踩的差异**：`daily_kline` 表结构含 `pre_close` / `amount` / `amplitude` /
`pct_chg` / `chg_amount` / `turnover_rate` / `adj_factor` 字段，但**当前采集只落 8 列**
（`code, trade_date, open, high, low, close, volume, source`，腾讯接口不提供成交额等），
其余字段为默认值/null，**改造时勿假设它们有值**。

**关键约定**：全部用逻辑外键（不建 FOREIGN KEY），金额用 `DECIMAL`、成交量 `BIGINT`，
日线用 `INSERT ... ON DUPLICATE KEY UPDATE` 幂等 upsert（详见 `docs/03` §7）。

---

## 5. 关键数据口径与约定

- **复权口径**：K 线统一存「**后复权 HFQ**」。`tencent_ws.get_daily_kline` 默认 `fq="hfq"`；
  指数（sh000001 / sz399006 等）无复权概念走 `day`。后复权是累计价，**与实时现价不可
  直接比较**；将来「实时监控接近阈值」需用百分比偏离表达。
- **历史起点**：`2019-01-01`（`DEFAULT_START`）。
- **代码归一化**：统一小写带前缀，`sh600000` / `sz000001` / `bj430047`；
  入口 `normalize_code()`（`tencent_ws.py`）。
- **涨跌配色（A 股惯例）**：红涨 `#ef232a` / 绿跌 `#14b143`。
- **周 K / 月 K**：接口只出日 K，由前端 `lib/kline.ts` 的 `resampleBars` 重采样生成。

---

## 6. 开发纪律（总纲：Karpathy 编程四原则 + 项目专属一条）

> 源自 Karpathy 2025-01 关于 LLM 编程缺陷的论述，社区整理为 CLAUDE.md 四原则。
> 一切编码、评审、重构活动均须遵循。

### 原则一：编码前先思考（Think Before Coding）
动手前明确陈述假设；不确定就**提问**，不猜。多种解读时并列让用户挑。指出来更简单的方案，
该反驳时反驳（反驳前**先理解再反驳**）。

### 原则二：简洁优先（Simplicity First）
只做被要求的功能，不加额外特性；单次使用的逻辑**不抽象**；不为不可能发生的场景写错误处理。
本项目已从技术栈中移除 Redis / WebSocket / ORM / TanStack Query / AntD 等组件，**不得回退**。

### 原则三：外科手术式修改（Surgical Changes）
只改任务必需的文件与行，不做顺手重构；匹配现有代码风格；发现无关问题**只提不改**；
清理自己改动产生的孤儿，但不删改动前就存在的死代码（除非被要求）。
**检验标准：每处改动都能追溯到用户的具体请求。**

### 原则四：目标驱动执行（Goal-Driven Execution）
把命令式需求转成可验证目标（"修 bug"→"写复现测试再让它通过"；"加功能"→"跑通证明其
生效的检查"）。多步骤任务先列简略计划 `1. [步骤] → 验证：[检查]`。
达到目标即停，**不越界打磨**；每次改完代码必须执行 §8 代码校验闭环。

### 原则五（项目专属约定）：新需求优先，不做兼容包袱

改动若与原有设计冲突，**完全按新需求来做**，不保留旧的兼容逻辑。不考虑系统向后兼容性
（旧接口/字段/行为可直接删）；不考虑历史数据适配性（存量数据无需迁就，需要时直接重建/
重采）；保持代码最简洁形态，删掉因「兼容」而存在的冗余分支与适配层。

### 原则六（项目专属约定）：自我维护，文档随代码同步

agent 不只在被问时才行动，**主动维护协作上下文**，让文档长期贴合代码、避免腐烂。

**触发条件（满足任一即触发自我维护）**：

| 类型 | 触发场景（举例） |
|---|---|
| **重大代码变更** | 新增/重命名/删除文件级目录或模块；技术栈重大变更（换前端框架、换数据源、引入新中间件）；数据库表结构变化（增表、改字段、改主键、改视图）；REST 接口增删或路径变更；服务端口/启动脚本/PID/日志路径变化 |
| **协作禁令变更** | 新增禁止行为或放宽旧禁令（如「禁用某中间件」取消、「必须 X」改为「默认 X，可 Y」） |
| **新发现的隐性约定** | 反复踩坑的隐式约束（口径、命名、构造顺序、坑位）值得记下来避免再犯 |
| **速查表明显缺失** | agent 多次被同一类问题问住，或定位索引表里压根没这条路径 → 该补 |

**更新边界（避免重复造轮子、避免污染）**：

- `agent.md`：仅维护 **AI 协作层**（速查 / 索引 / 红线 / 业务术语 / 自维护流程），与代码机制无关的细节不写。
- `docs/01~05`（**最终交付文档**）：技术选型理由、数据库字段级细节、插件架构与监控设计、运维操作手册、具体策略需求——这些由 docs 负责，agent.md 只做引用而不重复。
- `.workbuddy/memory/MEMORY.md`：跨会话不变的强约束（数据口径、原则、项目偏好的硬性约定）。
- **不要**：记一次性 bug 修复、记 log 文本、记临时路径；不写入敏感信息。

**动作顺序（避免遗漏）**：

1. 改代码时，若涉及「重大代码变更」触发条件 → **先改文档再改代码**，保持文档先行。
2. 文档变化时，更新原章节（保持结构稳定）；新增条目按现有样式插入，不私自改小节编号。
3. 文档改完后，**自检交叉引用**：用 `grep -nE '§[0-9]+'` 扫一遍，确保 §x.x 引用未失效。
4. 跨会话不变的强约定（如「不自启服务」「SQL 必须参数化」「数据用后复权 HFQ」），同步追加到
   `.workbuddy/memory/2026-MM-DD.md`（当天 daily）和 `MEMORY.md`（长期）。

具体的「什么变更 → 改什么文档哪里」操作清单见 §11。

---

## 7. 服务启动与停止（速查）

> **完整的手册、菜单截图、故障排查、port/PID/日志说明、数据库管理 → `docs/04-启动与运维说明.md`**。
> 本节只保留 agent 必须内联的几个**协作禁令相关**条目。

```powershell
cd D:\project\stock
powershell -ExecutionPolicy Bypass -File stock.ps1 start              # 启动全部
powershell -ExecutionPolicy Bypass -File stock.ps1 stop               # 关闭全部
powershell -ExecutionPolicy Bypass -File stock.ps1 restart            # 重启全部
powershell -ExecutionPolicy Bypass -File stock.ps1 restart backend    # 只重启后端
powershell -ExecutionPolicy Bypass -File stock.ps1 status             # 查看状态
```

| 项 | 值 |
|---|---|
| 端口 | 后端 8000（Swagger `/docs`）、前端 5173、MySQL 3306 |
| PID 文件 | `.pids/backend.pid`、`.pids/frontend.pid` |
| 日志 | `logs/backend.log`、`backend.err.log`、`frontend.log`、`frontend.err.log` |
| 定时任务 | 交易日 18:00 增量采集；周六 10:00 同步基础信息 |

**协作注意**：
- 关闭/退出菜单请选「0」；菜单窗口按 `Ctrl+C` 或点 `×` 会**连坐**杀死 vite，
  导致前端被误关（运维层面，详见 `docs/04`）。
- 后端 `--reload` 会起多进程，但 `scheduler.py` 用单例端口锁保证定时任务只在一份进程触发。
- 端口被占、依赖缺失、MySQL 未启动等故障处理 → `docs/04` §5。

---

## 8. 代码校验（开发完成必做，对应「目标驱动执行」）

每次改完代码，**前后端都要跑**语法/类型校验，通过才算完成（验证闭环）：

### 8.1 后端语法校验

```bash
cd backend
D:\program\python\python.exe -m compileall app tests
```

`compileall` 对所有 `.py` 做字节码编译，能抓出语法错误（缩进、括号、拼写等）。
冒烟/E2E 测试命令见 §10。

### 8.2 前端类型 + 语法校验

```bash
cd frontend
npx tsc --noEmit          # 仅类型/语法检查，不产出（tsconfig 已 noEmit）
# 完整构建（含打包）：npm run build    # 等价 tsc -b && vite build
```

**校验不过（有报错）必须先修复，再交付。**

---

## 9. 协作红线（最高优先级）

### 9.1 服务未启动：只报错，不自动启动

当需要访问前端（5173）、后端（8000）或数据库（3306）时，**若发现对应服务未启动**，
**绝不自行启动服务**（不调 `stock.ps1 start`、不调 uvicorn、不调 `npm run dev`）。

应改为：**直接报错提示**，明确列出缺失的服务、检测依据（端口未监听/连接被拒），
并给出让用户手工启动的命令（见 §7），**等待用户处理后再继续**。

### 9.2 其他红线

- 不删 `.workbuddy/`、`.pids/`、`logs/`（运行时与项目数据）。
- 不污染系统环境：装依赖走本机 `D:\program` 环境，不碰 WorkBuddy 管理版/全局 `pip install -g`。
- SQL 一律参数化（`cursor.execute(sql, params)`），**严禁 f-string 拼接**。
- 当前项目不使用 Git，禁止执行任何 Git 命令，也不进行 Git 状态、日志、差异或提交相关操作。
- 修改当前工程目录 `D:\project\stock` 以外的任何文件，必须先获得用户明确确认。

---

## 10. 常用命令速查

```bash
# 服务状态
powershell -ExecutionPolicy Bypass -File stock.ps1 status

# 后端语法校验
cd backend && D:\program\python\python.exe -m compileall app tests

# 前端类型校验
cd frontend && npx tsc --noEmit

# 数据源冒烟测试（联网）
cd backend && D:\program\python\python.exe -m tests.test_tencent_ws

# 单只股票落库 E2E（联网 + DB）
cd backend && D:\program\python\python.exe -m tests.test_tencent_ws_e2e sh600000 2019-01-01 2026-12-31

# 重建表结构（幂等）
/d/program/mysql-8.4.9-winx64/bin/mysql.exe -h 127.0.0.1 -P 3306 -u root \
  --default-character-set=utf8mb4 < backend/sql/schema.sql
```

---

## 11. 文档自维护触发清单（对应原则六）

> 对应原则六「自我维护」。左边是**改动类型**，右边是**要主动同步更新的位置**。
> 这是反向表——遇到清单左边的事项，agent 应当**主动**改右边的文档（不要等被问）。

| 改动类型 | 主动同步更新 |
|---|---|
| 新增/删除/重命名 `backend/app/` 下的目录或核心模块 | `agent.md` §3.2（后端目录职责）+ §3.4（核心文件清单） |
| 新增/删除前端 `frontend/src/` 下的目录 | `agent.md` §3.3（前端目录职责）+ §3.4 |
| 新增 REST 接口（路径或语义变化） | `agent.md` §3.6 B 表（页面↔接口↔后端）+ `frontend/src/types/api.ts` |
| 新增/删除/重命名数据源 | `agent.md` §2 技术栈（数据源行）+ `docs/01-技术选型与整体架构设计.md` |
| 新增/删除/重命名策略 | `agent.md` §2 技术栈（策略行）+ `agent.md` §3.6 A 表（需求→文件）+ `backend/sql/schema.sql` 的 `strategy` 表 |
| 改数据库表结构（增表/改字段/改主键/改视图） | `backend/sql/schema.sql` → 同步更新 `agent.md` §4（速查）+ `docs/03-数据库表结构设计.md`（详细字段） |
| 复权口径、历史起点、代码归一化、市场归属等核心约定变化 | `agent.md` §5（数据口径）+ `docs/01`（如有架构影响） |
| 涨跌配色重定义 | `agent.md` §5（数据口径）+ `frontend/src/index.css` 中的 `text-rise`/`text-fall` |
| 端口 / PID 文件路径 / 日志路径变化 | `stock.ps1` / `stock.bat` → 同步 `agent.md` §7 + `docs/04-启动与运维说明.md` |
| 定时任务（cron/触发时刻）变化 | `agent.md` §7（最末行「定时任务」）+ `docs/04` |
| 新增协作禁令（如禁用某中间件/禁止某操作） | `agent.md` §9（红线）+ `.workbuddy/memory/MEMORY.md` |
| 新增业务术语或术语含义改变 | `agent.md` §1（业务概念速查）+ 涉及的 `docs/0x` 章节 |
| 发现反复踩坑的隐式约束（如口径、构造顺序） | `agent.md` §6（原则五「项目专属约定」区域）或单列小节 + `MEMORY.md` |
| §3.6 定位索引明显缺路径（多次找不到入口） | `agent.md` §3.6 A/B/C 表补行 |
| §10 文档章节号调整（§6→§7、合并/拆分大节） | `agent.md` 内 `grep -nE '§[0-9]+'` 自检全文引用是否失效 |

**不需要触发更新的**（噪声过滤）：

- 一次性 bug 修复（不涉及接口/库/构建变化）。
- 局部 UI 样式微调（不改 §5 配色整体定义）。
- 测试用例 log 输出。
- log、临时路径、调试打印。

**自检脚本**（改完文档后跑一遍，确认未失效）：

```bash
cd /d/project/stock
# 1) 章节引用是否还指向有效章节
grep -nE '§[0-9.]+|§[0-9]+' agent.md
# 2) docs 文件是否仍存在（防止改名/删除后引用失效）
ls docs/01-技术选型与整体架构设计.md docs/02-插件式架构与两阶段监控设计.md docs/03-数据库表结构设计.md docs/04-启动与运维说明.md
```

引用列表（章节号失效时回这里核对）：§1 项目概览 / §2 技术栈 / §3 目录结构 / §3.6 定位索引 /
§4 数据库 / §5 数据口径 / §6 开发纪律 / §7 启停 / §8 校验 / §9 红线 / §10 命令速查 / §11 本表。
