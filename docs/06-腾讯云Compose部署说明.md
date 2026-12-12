# 腾讯云 Compose 部署说明

项目目录：`/home/project/stock`。访问地址：`http://服务器公网IP:8899`。

全新部署按最新七表结构初始化。保留已有数据库升级时，先执行 [极值事件成交字段迁移](../backend/sql/extreme_record_executions.sql)，再发布新代码并重新计算极值结果。已有服务器需要清空重部署时，使用第 1.2 节的 `--reset-database` 命令；无需执行合表、改名等历史 SQL。数据库结构见 [数据库表结构设计](03-数据库表结构设计.md)。

## 1. 首次初始化与启动

schema.sql 直接创建 stock_info、stock_daily_kline、strategy_config、strategy_extreme_record、user_account、user_session、reminder_operation 共七张表，并预置极值策略配置。首个网页管理员由 bootstrap.py 创建。

### 1.1 准备环境

服务器需要 Docker Engine、Compose v2、curl、openssl 和 flock；不需要单独安装 Python、Node 或 MySQL。

已安装 Docker 时先检查：

```bash
sudo docker info
sudo docker compose version
```

未安装时，**Ubuntu 24.04** 可执行以下命令。其他系统使用对应发行版的安装方式，参考 [Docker 安装文档](https://docs.docker.com/engine/install/)。

```bash
sudo apt-get update
sudo apt-get install -y docker.io docker-compose-v2 curl openssl util-linux
sudo systemctl enable --now docker
```

腾讯云安全组或轻量服务器防火墙放行入站 **TCP 8899**。系统防火墙若已启用，也需放行该端口；不需要开放 80、8000、3306。服务器需能下载 Docker 镜像、Python 和 npm 依赖。

### 1.2 执行一键部署

将项目上传到 `/home/project/stock`，包含根目录 `.dockerignore`、`docker-compose.yml`、`deploy/`、`backend/` 和 `frontend/`。无需上传本机 `.venv`、`node_modules`、`dist` 或数据库文件。

将下面的 IP 替换为真实公网 IPv4：

```bash
cd /home/project/stock
sudo bash deploy/deploy.sh 81.70.241.68
```

脚本会生成数据库配置、构建镜像、启动三个容器、初始化空数据库、创建首个平台账号，并检查页面、API 和首次账号登录。无需手动建库、建表或创建 MySQL 用户。建表脚本为 [backend/sql/schema.sql](../backend/sql/schema.sql)，仅在数据库数据目录为空时自动执行。

**现有服务器清空旧库后重新部署：** 上传最新代码，在服务器项目目录执行以下命令，将示例 IP 换成实际公网 IPv4：

```bash
sudo bash deploy/deploy.sh 81.70.241.68 --reset-database
```

此选项明确删除本项目专用 MySQL 数据卷 `stock_mysql_data`，其中股票、行情、策略结果、参数修改、提醒、平台账号和会话全部清空，不导入历史数据。脚本先构建镜像，成功后停止本项目容器、删除该卷及旧 initial-admin.json，再创建空卷并运行最新 schema.sql，最后创建新 admin 并验证登录。保留已有 deploy/compose.env，数据库连接密码和 HTTP 配置沿用；原配置丢失时，此重建选项允许生成新配置。普通部署不带此选项，继续保留数据库。

脚本不删除项目源文件，也不操作本机裸启 MySQL。本次仅准备服务器重部署流程，需在目标服务器执行上述命令才会清空服务器数据。

首次账号如下：

| 类型 | 账号 | 密码 |
|---|---|---|
| 网页平台操作员 | `admin` | `1qaz2wsX`，以大写 X 结尾，无空格 |
| MySQL 管理员 | `root` | `deploy/compose.env` 中的 `STOCK_MYSQL_ROOT_PASSWORD` |
| MySQL 应用账号 | `stock_app` | `deploy/compose.env` 中的 `STOCK_MYSQL_PASSWORD` |

两个数据库密码分别随机生成，后端与 MySQL 共用同一个应用密码配置。查看服务器上的实际值：

```bash
sudo cat /home/project/stock/deploy/compose.env
```

首次部署不要提前复制空密码模板。已有配置时沿用原文件；普通重复部署不会重置数据库或平台密码，显式 --reset-database 会重建空库并重新创建管理员。

### 1.3 验证访问

```bash
cd /home/project/stock
sudo docker compose --env-file deploy/compose.env ps
curl -f http://127.0.0.1:8899/api/health
```

三个服务应为运行且健康状态，接口返回 `{"status":"ok"}`。在自己电脑浏览器打开 `http://服务器公网IP:8899`，使用平台账号登录。新库股票池为空，需在页面添加股票并同步行情。

如果服务器探活成功而外部无法访问，检查公网 IP 和云端、系统防火墙的 8899 规则。部署失败时查看第 2 节日志，不要删除数据卷重试。

## 2. 日常运维

以下命令均在服务器项目目录执行：

```bash
cd /home/project/stock
```

### 启动、停止、重启

```bash
# 启动全部服务，等待健康检查通过
sudo docker compose --env-file deploy/compose.env up -d --wait --wait-timeout 300

# 停止全部服务，保留容器和数据
sudo docker compose --env-file deploy/compose.env stop

# 重启全部服务
sudo docker compose --env-file deploy/compose.env restart

# 仅重启后端；前端或数据库可将 backend 换成 frontend 或 mysql
sudo docker compose --env-file deploy/compose.env restart backend

# 查看状态
sudo docker compose --env-file deploy/compose.env ps

# 查看最近日志并持续跟踪；Ctrl+C 仅退出日志查看
sudo docker compose --env-file deploy/compose.env logs --tail=100 -f
```

容器配置了 `unless-stopped`：Docker 服务开机启动时，未被手工停止的容器会自动恢复。手工 `stop` 后使用上面的启动命令恢复。重启 MySQL 期间数据库会短暂不可用。

### 更新代码或配置

后端镜像先读取 `backend/pyproject.toml` 安装运行依赖（含 MySQL RSA 认证支持），再复制 `backend/app` 业务代码。pip 使用阿里云源 `https://mirrors.aliyun.com/pypi/simple/`。仅修改业务代码时复用依赖层；修改依赖配置、基础镜像更新或构建缓存被清理后会重新安装依赖。首次应用此分层调整也需要安装一次。依赖安装在容器镜像内，不安装到服务器系统 Python。

上传新代码，保留服务器密码文件和数据库卷，再执行：

```bash
sudo bash deploy/deploy.sh 你的服务器公网IP
```

修改 `deploy/compose.env` 后执行启动命令以重建受影响的容器；`restart` 不会应用新配置，也不会重新构建代码。**仅修改配置文件不会修改数据库中已有用户的密码。** 主动清空重部署仍按第 1.2 节操作，由最新 schema.sql 初始化。

### 重置平台密码

```bash
sudo docker compose --env-file deploy/compose.env exec backend python -m app.manage_users password admin
```

按提示两次输入新密码。该命令修改网页密码，不修改数据库连接密码；`deploy/initial-admin.json` 不会随之更新。

### 备份数据库

在项目目录执行，命令成功后确认备份非空，并复制到服务器之外保存：

```bash
mkdir -p backups
chmod 700 backups
sudo docker compose --env-file deploy/compose.env exec -T mysql sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysqldump -uroot --single-transaction --no-tablespaces --set-gtid-purged=OFF --default-character-set=utf8mb4 stock' > "backups/stock-$(date +%Y%m%d-%H%M%S).sql"
```

备份包含平台账号、股票、行情和策略数据。MySQL 系统用户不在该业务库备份中，`deploy/compose.env` 也需单独保管。

## 3. 部署目录与数据注意事项

```text
/home/project/stock/
├── docker-compose.yml          # 三个容器及数据卷的配置
├── .dockerignore               # 镜像构建排除规则
├── deploy/
│   ├── deploy.sh               # 一键部署、更新入口
│   ├── bootstrap.py            # 数据库核对、首账号创建和登录检查
│   ├── nginx.conf              # 页面与 /api/ 代理配置，构建时进入镜像
│   ├── compose.env.example     # 手工配置模板，不包含实际密码
│   ├── compose.env             # 首次生成：实际数据库密码及端口，务必保留
│   ├── initial-admin.json      # 首次生成：初始平台账号记录
│   └── .deploy.lock            # 部署脚本并发锁文件
├── backend/                    # 后端源代码、Dockerfile 和 SQL 脚本
├── frontend/                   # 前端源代码及 Dockerfile
└── backups/                    # 执行备份命令后生成的 SQL 文件
```

**数据库文件不在项目目录中。** MySQL 容器内目录为 `/var/lib/mysql`，挂载到宿主机的 Docker 命名卷 **`stock_mysql_data`**。查看实际宿主机位置：

```bash
sudo docker volume inspect stock_mysql_data --format '{{ .Mountpoint }}'
```

通常位于 `/var/lib/docker/volumes/stock_mysql_data/_data`，以命令输出为准。不要直接修改该目录，也不要把 Windows MySQL 数据目录复制进去。

注意事项：

- 日常停止、重启或更新容器会保留数据库卷，不手工执行 down -v。仅明确需要清空数据库时，使用第 1.2 节 --reset-database，由脚本删除指定的 stock_mysql_data 卷。
- 更新项目时保留 `deploy/compose.env`，不要用模板或本机文件覆盖；普通部署发现已有数据卷但缺失原配置时会停止，显式清空重部署可生成新配置。
- 数据卷只解决容器重建的数据保留，不能替代备份。更换服务器或升级 MySQL 大版本前先备份。
- 运行代码和前端静态资源保存在镜像中，上传代码后必须重新构建发布才会生效。
- 容器日志通过 `docker compose logs` 查看，不写入本机开发用的 `logs/`；每个容器按 10MB × 3 个文件轮转。
- 当前使用 HTTP，保持 `STOCK_SESSION_COOKIE_SECURE=false`。将来启用 HTTPS 后再调整。
