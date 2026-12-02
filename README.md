# 股票历史数据分析与监控系统

面向 A 股的「历史数据分析 + 重点股票监控」软件。技术方案见 [docs/01-技术选型与整体架构设计.md](docs/01-技术选型与整体架构设计.md)，插件式架构与两阶段监控见 [docs/02-插件式架构与两阶段监控设计.md](docs/02-插件式架构与两阶段监控设计.md)，极值策略需求见 [docs/05-极值策略需求说明.md](docs/05-极值策略需求说明.md)。

## 技术栈

- **后端**：FastAPI + Uvicorn + APScheduler + pandas + pymysql（原生 SQL）
- **数据库**：MySQL 8.0（唯一中间件）
- **前端**：React 18 + TypeScript + Vite + KLineChart + shadcn/ui + Zustand
- **数据源**：腾讯自选股（可插拔）

## 目录结构

```
stock/
├── docs/                  # 设计文档
├── backend/               # Python 后端
│   ├── app/
│   │   ├── main.py        # FastAPI 入口
│   │   ├── api/           # REST 路由
│   │   ├── collector/     # 数据采集 + 基础数据服务
│   │   │   └── datasources/   # 数据源插件
│   │   ├── strategy/      # 策略引擎（插件式）
│   │   │   └── strategies/    # 策略插件
│   │   ├── monitor/       # 监控服务
│   │   ├── alert/         # 报警引擎
│   │   ├── audit/         # 操作审计
│   │   ├── db/            # 数据库连接 + SQL
│   │   ├── schemas/       # Pydantic 模型
│   │   ├── core/          # 配置、依赖、内存缓存
│   │   └── tasks/         # APScheduler 定时任务
│   ├── sql/schema.sql     # 建表脚本
│   └── pyproject.toml
├── frontend/              # React 前端
│   └── src/
│       ├── pages/         # 页面
│       ├── components/    # 业务组件 + ui/（shadcn）
│       ├── hooks/         # usePolling 等
│       ├── stores/        # Zustand
│       ├── lib/           # 工具函数
│       └── api/           # fetch 封装
└── docker-compose.yml
```

## 快速开始

> 详细运维手册见 [docs/04-启动与运维说明.md](docs/04-启动与运维说明.md)

### 一键启动（推荐）

**双击 `stock.bat`** —— 打开交互菜单（**不会自动启动服务**），选择「1. 启动全部」后自动拉起 MySQL、后端、前端。服务在**后台静默运行**（不弹窗口），日志写入 `logs/`（`backend.log` / `frontend.log`）：

```
1. 启动全部     2. 关闭全部     3. 重启全部
4. 重启后端     5. 重启前端     6. 查看状态
7. 安装依赖     0. 退出
```

命令行等价方式：

```powershell
powershell -ExecutionPolicy Bypass -File stock.ps1 start      # 或 stop / restart / restart backend
```

### 访问地址

| 服务 | 地址 |
|---|---|
| 前端 | http://127.0.0.1:5173 |
| 后端 API 文档 | http://127.0.0.1:8000/docs |
| 服务管理与数据库 Web 客户端 | 双击 `stock.bat` 打开独立 PowerShell 窗口中的中文菜单，菜单由 `stock.ps1` 显示；开启数据库管理工具后访问 http://127.0.0.1:8080 |

### 手动方式（调试用）

**注意**：Python 依赖装在隔离 venv `~\.workbuddy\binaries\python\envs\default`，请用该环境的解释器，避免污染系统 Python。

```bash
# 后端（不要加 --reload，会导致 APScheduler 起双实例）
cd backend
~\.workbuddy\binaries\python\envs\default\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 前端
cd frontend
npm install
npm run dev
```

### Docker（部署用，开发不建议）

本机继续使用上述裸启方式；服务器使用 Compose 运行 Nginx 前端、Python 后端和 MySQL。首次初始化、日常启停与更新、部署目录和数据库数据位置见 [腾讯云 Compose 部署说明](docs/06-腾讯云Compose部署说明.md)。

```bash
# 以下仅在服务器的项目根目录执行
cd /home/project/stock
sudo bash deploy/deploy.sh 你的服务器公网IP
# 首次部署后读取自动生成的平台登录凭据
sudo cat deploy/initial-admin.json
```

默认访问 `http://服务器IP:8899`，无需域名；腾讯云安全组和服务器防火墙需放行 TCP 8899，不占用宿主机 80 端口。MySQL 使用固定命名卷 `stock_mysql_data`，日常更新保留数据。需要按最新七表结构清空重部署时，明确执行 `sudo bash deploy/deploy.sh 服务器公网IPv4 --reset-database`：删除该专用卷中的全部旧数据和账号，再自动初始化；不处理历史迁移，也不会自动同步或删除本机裸启数据库。详细步骤见 docs/06。
