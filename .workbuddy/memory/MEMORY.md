# 项目长期约定（stock 股票历史数据分析与监控）

## 数据口径
- 数据源请求终止日加1天仅作边界补偿，前后复权均按原区间校验、入库和推进进度，不要求额外一天；扩大区间重试仍截回原业务日期区间。
- 更新/重同步以北京时间 UTC+8 的15:30为当天完整性校验分界：此前跳过当天（含前复权核对），历史仍校验；此后缺当天日线时按数据源行情日期与成交量确认有当日成交才要求补齐，休市/停牌不报缺失，未知行情日期明确报错。必要时扩大区间额外重试最多3次。
- 极值策略low统一受回撤门槛约束：从阶段高点或确认后的反弹高点回撤达到interval_percent后识别，反弹达到该阈值确认阶段低点；区域最低值须相对阶段高点回撤达标，不要求反弹。首个阶段高点前不单独生成low，高点当天不补造low，无合格低点时low为空；initial_low保留用于开启首个周期。详见docs/05。
- 操作提醒单独存表，不记录策略参数；价格保存信号日真实前复权收盘价，原因与策略详情共用前复权文案。每股每次只新增晚于全部已有提醒最大信号日期的最新B/S一条（跨周期同样仅一条）；无B/S不写空记录或扫描进度。70%周期重置对应清仓S。完成/忽略记录确认人和时间，重算新增提醒时，先同事务自动忽略同股所有旧待确认提醒（不填写人工确认人和时间），再新增最新待确认；无新提醒不改状态，已处理/忽略记录不变。
- **K 线统一存储「后复权(HFQ)」**（2026-09-05 起，此前曾为前复权 qfq；已全量重写对齐）。
  - 采集端 `tencent_ws.get_daily_kline` 默认 `fq='hfq'`；接口节点 hfqday/qfqday/day（指数无复权概念走 day）。
  - 理由：长期收益评估与量化研究，价格持续累计分红送转、口径不随除权漂移。
  - **注意**：hfq 为复权累计价，与实时行情原始现价不可直接比较；将来「实时监控接近阈值」需换算（建议阈值用百分比偏离表达）。
- 数据全部本地 MySQL（stock_daily_kline/stock_info 等），K 线/分析页运行时零外部接口；腾讯接口仅用于「采集/重同步」动作时拉数写库。

- 重同步若缺少原区间已有交易日期，向两端依次扩大7、15、30天，额外重试最多3次，完整才写库；只写原区间，3次后仍缺失则提示并保留数据。

## 数据表结构速览
- stock_daily_kline(code, trade_date) 同行保存 hfq OHLC 和真实 qfq_*，成交量及来源共用；amount/pre_close 等预留列仍不采集。stock_info.adj_factor 和 trade_calendar 已移除；旧双表库使用 backend/sql/merge_stock_and_kline.sql。
- stock_info(code) 合并关注属性和采集进度（first/last_kline_date、basic_synced、collect_status、collect_updated_at），所有添加股票均为关注股票；无独立关注开关。
- 历史起点 2019-01-01（DEFAULT_START）。

## 架构约定（用户偏好，简要）
- 服务器需清空重部署时使用 deploy/deploy.sh IP --reset-database，先构建成功后删除专用 stock_mysql_data 卷，再按最新 schema.sql 初始化，不做历史迁移。普通部署保留数据，本机裸启数据库不由服务器脚本清理。
- 数据表采用“分类前缀 + 用途”的小写 snake_case 单数命名：stock_info/stock_daily_kline、strategy_config/strategy_extreme_record、user_account/user_session、reminder_operation。数据库名仍为 stock；已有合表七表库执行 backend/sql/rename_category_tables.sql。后续策略详情表使用 strategy_ 前缀。
- 各策略结果使用独立详情表，字段按算法定制；strategy_extreme_record 仅保存极值策略，不混写其他策略。取消通用 strategy_result 及 v_latest_strategy_result；已有库使用 backend/sql/drop_strategy_result.sql 移除。
- 平台需登录；仅两种角色：`reader`（只读）、`operator`（可操作）。业务写接口由后端验证角色及 CSRF，会话落 MySQL。账号由命令行维护，无公开注册；用户暂时选择 HTTP，Cookie Secure 默认关闭，HTTPS 部署再开启。
- 各策略独立参数、算法、结果表及展示，实际出现共性后再抽象。模板仅含策略信息及 params(value/default/min/max/description)，不含产品展示配置；下跌幅度直接维护70、35。极值每次变化新增独立记录，无周期编号，后端按规则分组，单一 recorded_at 时间。
- 极简：无 Redis/ORM/WebSocket/router 等；状态在进程内存重启自愈。
- 后端 FastAPI(8000, uvicorn --reload) + 原生 pymysql SQL；前端 Vite+React(5173) + klinecharts + zustand 切页（无 react-router）。
- 服务由 stock.ps1/stock.bat 管理（.pids 下 pid 文件，日志在 logs/）。
- K 线页布局参照腾讯自选股：顶部下拉切标的+周期(日/周/月K，周月由前端对日K重采样)+指标；行情摘要条红涨绿跌（#ef232a/#14b143）。
- 开发纪律：以 Karpathy 编程四原则为纲（编码前思考/简洁优先/外科手术式修改/目标驱动执行），详见项目根目录 `agent.md`。
- **需求变更优先（用户硬性约定）**：改动若与旧设计冲突，完全按新需求重写，不做向后兼容、不做历史数据适配，保持最简洁形态（agent.md 原则五）。
- **自我维护 / 文档随代码同步（用户硬性约定）**：重大变更（目录结构/技术栈/数据库表/接口/启停/红线变化）必须**主动**同步更新 agent.md 或对应 docs。边界：agent.md 只维护 AI 协作层（速查/索引/红线/术语）；详细字段/选型理由在 docs/01~04；强约束（不自启服务/SQL 参数化/HFQ 口径）写入本文件。详见 `agent.md` §6 原则六 + §11 触发清单。
- **版本管理约定**：当前项目不使用 Git，禁止执行任何 Git 命令，也不进行 Git 状态、日志、差异或提交相关操作。
- **文件修改范围约定**：修改当前工程目录 `D:\project\stock` 以外的任何文件，必须先获得用户明确确认。

## 运维备忘
- WSL 后端使用项目根目录 `.venv`；`stock.sh` 默认选择 `.venv/bin/python`，可用 `STOCK_PYTHON` 覆盖。数据库位于 Windows 主机，默认使用 WSL 网关地址，并将 `STOCK_MYSQL_HOST` / `STOCK_MYSQL_PORT` 传给后端；不自动启动任何服务。
- uvicorn --reload 卡死（子进程 spawn KeyboardInterrupt，stale stdin）时，touch 无效，直接按 stock.ps1 参数重启并更新 .pids/backend.pid。
- 前端菜单窗口 Ctrl+C/点 × 会连坐杀死 vite（NoNewWindow 共享控制台），约定退出菜单选 0。
