# 腾讯云 Docker Compose 部署说明

适用于腾讯云 Linux 服务器，以 `http://服务器公网IP:8899` 访问，不需要域名，不占用宿主机 80 端口。本机继续使用 `stock.bat` / `stock.ps1` / `stock.sh` 裸启开发。本文中的命令均在服务器项目根目录（示例 `/home/project/stock`）的 Bash 中执行，SQL 代码块则在 MySQL 客户端中执行。

## 一键部署：首次安装与后续更新入口

推荐使用 `deploy/deploy.sh`。第 1–10 节保留架构、初始化 SQL 和人工排查说明；正常部署无需逐条执行其中的建库、建表和账号创建命令。

### 第一步：准备服务器与网络

以全新 Ubuntu 24.04 服务器为例，先安装 Docker Engine、Compose v2 及脚本所需工具（其他 Linux 发行版按对应发行版安装方式准备）：

```bash
sudo apt-get update
sudo apt-get install -y docker.io docker-compose-v2 curl openssl util-linux
sudo systemctl enable --now docker
sudo docker compose version
```

如果已安装可用的 Docker 和 Compose，不要重复安装。Docker 安装也可参考 [官方 Ubuntu 安装说明](https://docs.docker.com/engine/install/ubuntu/)。服务器需能下载 Docker Hub 基础镜像、PyPI 和 npm 包；下载失败会使部署终止，应先解决网络访问。

在腾讯云控制台为实例添加**入站 TCP 8899** 放行规则。轻量应用服务器配置实例防火墙，CVM 配置绑定的安全组；如系统启用了 UFW/firewalld，也需放行 TCP 8899。保留 SSH 登录端口。云端规则需在控制台配置，部署脚本不修改云账号或服务器防火墙规则。

### 第二步：上传项目并执行一条命令

按第 1 节清单上传文件到 `/home/project/stock`，包括 `deploy/deploy.sh` 和 `deploy/bootstrap.py`。然后将下方示例 IP 替换为实例的真实公网 IPv4：

```bash
cd /home/project/stock
sudo bash deploy/deploy.sh 你的服务器公网IP
```

脚本自动完成：检查 Docker 和依赖 → 生成数据库密码文件 → 校验 Compose → 构建镜像 → 启动并等待数据库及应用健康 → 核对所有业务表、视图及极值策略初始配置 → 在空账号库创建首个 operator → 验证服务器 HTTP 页面和 API → 使用新账号经 Nginx 完成登录、读取股票池和退出验证。

首次部署无需提前复制或编辑 `compose.env.example`。生成的文件均仅允许文件所有者读写：

| 文件 | 内容 | 重复运行行为 |
|---|---|---|
| `deploy/compose.env` | 随机数据库 root/app 密码，默认端口 8899，HTTP Cookie 配置 | 已存在时沿用，不覆盖；若自行准备，两个数据库密码必须填写完整 |
| `deploy/initial-admin.json` | 首个网页账号 `admin`，初始密码 `1qaz2wsX` | 仅空账号库创建成功时写入；已有账号时不重置密码或覆盖该文件 |

脚本不会把密码打印到日志。部署成功后在服务器读取首次生成的网页凭据：

```bash
sudo cat deploy/initial-admin.json
```

首次创建的平台账号为 `admin`，密码为 `1qaz2wsX`（最后是大写 X，没有尾部空格或 &），角色为 operator。使用它登录 `http://服务器公网IP:8899`。新库股票池为空，在页面添加股票并同步行情即可。初始凭据文件不是账号数据库：后续重置网页密码不会更新该文件，届时以新密码为准。

如果有已有数据库卷但缺失 `deploy/compose.env`，脚本会停止，要求恢复正确的配置，避免生成与现有数据库不匹配的密码。已有平台账号时保留全部账号；至少需存在一个启用的 operator，否则明确报错并提示使用账号维护命令处理。恢复过数据的环境直接使用原网页账号。

### 第三步：从外部确认访问

脚本只有在容器健康、服务器自身通过映射端口访问页面和 API 成功后才报告部署成功。首次新账号还会验证真实登录及业务查询。传入的公网 IP 用于输出访问地址，不会更改网卡，也不能代替腾讯云控制台的安全组配置。

从你自己的电脑浏览器访问 `http://服务器公网IP:8899` 并登录，才是公网访问验收。也可从电脑执行以下命令（替换实际公网 IP）：

```bash
curl -f http://你的服务器公网IP:8899/api/health
```

预期返回 `{"status":"ok"}`。服务器探活成功而外部无法连接时，检查实例公网 IP、安全组/轻量防火墙和系统防火墙，勿将 MySQL 端口对公网开放。

### 更新与失败重试

上传新版本源码，保留服务器上的 `deploy/compose.env`、`deploy/initial-admin.json` 和数据库卷，然后重新执行同一条部署命令。脚本沿用密码与数据，不重复创建账号，不自动执行已有库的结构迁移；涉及结构变化时先按第 5、8 节备份和处理。出现错误会输出失败阶段、排查命令并以非零状态退出，不报告部署成功，不删除数据卷。

脚本支持省略公网 IP，此时成功后输出 `http://服务器公网IP:端口` 地址提示。默认端口为 8899；若自行修改 `compose.env` 的端口或监听地址，脚本按容器实际端口映射探活。只有一份脚本可在同一目录运行，避免并发初始化。

## 1. 部署结构与准备条件

| 服务 | 运行方式 | 访问范围 |
|---|---|---|
| frontend | Node 构建静态文件，Nginx 提供页面并反代 `/api/` | 服务器 TCP 8899 → 容器 80 |
| backend | Python 3.12 + FastAPI/Uvicorn | 容器网络内 `backend:8000` |
| mysql | MySQL 8.4，数据库名 `stock` | 容器网络内 `mysql:3306` |

Compose 项目名固定为 `stock`，MySQL 数据卷固定为 `stock_mysql_data`。重启和重建容器会继续使用该卷，不会自动同步本机数据库。

服务器建议至少 2 核 4GB，需准备 Docker Engine 和支持 `up --wait` 的 Compose v2 插件。检查已安装工具：

```bash
docker --version
sudo docker compose version
```

服务器不需要另外安装 Python、Node 或宿主机 MySQL。Docker 服务需处于运行状态；若希望重启服务器后恢复服务，还需启用 Docker 开机启动。

腾讯云安全组和服务器防火墙放行入站 TCP **8899**；SSH 端口按需限制来源。不需要放行 3306、8000 或 80。8899 若已被占用，应先检查占用服务。

上传项目源文件到 `/home/project/stock`，至少包含以下内容，包含文件名以点开头的构建排除文件：

```text
/home/project/stock/
├── docker-compose.yml
├── .dockerignore
├── deploy/
│   ├── compose.env.example
│   ├── deploy.sh
│   ├── bootstrap.py
│   └── nginx.conf
├── backend/
│   ├── Dockerfile
│   ├── .dockerignore
│   ├── pyproject.toml
│   ├── app/
│   └── sql/schema.sql
└── frontend/
    ├── Dockerfile
    ├── package.json
    ├── package-lock.json
    ├── index.html
    ├── tsconfig.json / tsconfig.node.json
    ├── vite.config.ts / tailwind.config.js / postcss.config.js
    └── src/
```

不上传 `.venv`、`node_modules`、本机构建产物、`.workbuddy`、`.pids`、`logs` 或 MySQL 数据目录。镜像在服务器构建；首次构建需要能够下载基础镜像、Python 包和 npm 包。

## 2. 需要哪些账号和密码

| 账号 | 所属系统 | 创建方式 | 用途及权限 |
|---|---|---|---|
| `root` | MySQL 数据库账号 | MySQL 官方镜像初始化数据目录时配置 | 数据库管理、备份恢复、建表；不作为后端连接账号 |
| `stock_app`，Host 为 `%` | MySQL 数据库账号 | 空卷首次启动时根据 Compose 环境变量自动创建 | 后端通过容器网络连接；官方初始化授予 `stock.*` 上的 ALL 权限，不是全库管理员 |
| `admin`，角色 `operator` | 网页平台账号，保存在 `stock.app_user` | 一键脚本在空账号库自动创建；手工部署则运行 `app.manage_users create` | 登录网页，查询、维护股票池、修改策略、确认提醒等 |
| `viewer`，角色 `reader`（可选） | 网页平台账号，保存在 `stock.app_user` | 按需运行相同命令创建 | 登录网页并查询，无业务写权限 |

一键部署创建的首个平台用户名为 `admin`，初始密码为 `1qaz2wsX`；手工创建账号时可换成其他符合规则的名字。该账号没有 MySQL 管理员权限。MySQL 的 `root` / `stock_app` 不能直接作为网页账号登录。应用和建表 SQL 不内置网页账号，也没有公开注册接口；一键脚本仅在账号库为空时使用上述初始密码创建 admin。

一键脚本自动生成两套不同的数据库密码，每个为 48 位随机十六进制字符串；这两套密码不是平台密码 `1qaz2wsX`。服务器首次生成后保存在 `/home/project/stock/deploy/compose.env`，具体值每次新部署不同，不能在文档中预先给出。已有配置时沿用原值。手工部署需自行设置数据库密码。MySQL 密码不受网页密码长度规则限制；网页用户名为 3–64 位 ASCII 字母、数字、下划线、短横线或点，网页密码为 8–20 位。

查看服务器实际数据库密码：

```bash
sudo cat /home/project/stock/deploy/compose.env
```

| 数据库账号 | 密码对应配置项 | 用途 |
|---|---|---|
| `root` | `STOCK_MYSQL_ROOT_PASSWORD` | MySQL 管理员，数据库初始化、备份恢复及维护 |
| `stock_app` | `STOCK_MYSQL_PASSWORD` | 后端连接 stock 数据库，账号 Host 为 `%` |

MySQL 官方镜像还会初始化自己的系统账号；本项目只使用上述两个数据库账号，平台 admin 则是一条 `stock.app_user` 业务记录。

## 3. 配置服务器环境文件

本节为手工部署或自定义配置时使用；一键部署会自动生成该文件，已部署环境不要重新复制模板覆盖原密码。

```bash
cd /home/project/stock
cp deploy/compose.env.example deploy/compose.env
chmod 600 deploy/compose.env
nano deploy/compose.env
```

将两个空密码填写为不同的随机值，例如使用密码管理器生成随机十六进制字符串。配置文件格式如下，中文提示必须替换：

```ini
STOCK_MYSQL_ROOT_PASSWORD=替换为数据库root密码
STOCK_MYSQL_PASSWORD=替换为数据库stock_app密码
STOCK_HTTP_BIND=0.0.0.0
STOCK_HTTP_PORT=8899
STOCK_SESSION_COOKIE_SECURE=false
```

使用 IP + HTTP 访问时，保持 `STOCK_SESSION_COOKIE_SECURE=false`，否则浏览器不会发送登录 Cookie。无需更改前端 API 地址，页面与 `/api/` 统一通过 8899 访问。

`deploy/compose.env` 仅供 Compose 插值使用，后端收到的数据库主机为 `mysql`，账号为 `stock_app`；不读取或修改本机开发配置。不要把实际密码文件放入公开仓库或镜像。

检查配置，空密码会直接报错：

```bash
sudo docker compose --env-file deploy/compose.env config --quiet
```

## 4. 首次初始化数据库：推荐自动执行

### 4.1 先启动 MySQL

对于从未部署的新服务器，先单独初始化数据库，便于检查结果：

```bash
sudo docker compose --env-file deploy/compose.env up -d --wait --wait-timeout 300 mysql
sudo docker compose --env-file deploy/compose.env ps
sudo docker compose --env-file deploy/compose.env logs --tail=100 mysql
```

首次初始化按以下顺序自动进行，无需你先手动创建数据库账号或逐条执行建表语句：

1. 创建并挂载 `stock_mysql_data` 数据卷到 MySQL 的 `/var/lib/mysql`。
2. 官方镜像初始化 MySQL 系统库，并使用 `STOCK_MYSQL_ROOT_PASSWORD` 配置 root 密码。
3. 根据 `MYSQL_DATABASE=stock` 创建 `stock` 数据库。
4. 根据 `MYSQL_USER=stock_app`、`MYSQL_PASSWORD` 创建应用账号，并授予 `stock.*` 上的权限。
5. 执行挂载的 `/docker-entrypoint-initdb.d/01-schema.sql`，实际文件为项目的 [`backend/sql/schema.sql`](../backend/sql/schema.sql)。该脚本确定数据库字符集、创建业务表和视图、插入极值策略初始配置。
6. TCP 查询 `app_user` 表成功后，MySQL 容器健康检查通过。

**自动初始化仅在数据目录为空时执行一次。** 有数据后，重启、重建容器、重新上传 SQL 或修改环境文件，不会自动重建表或修改数据库账号密码。如果初始化中途失败，查看日志定位，修复原因后由管理员按第 5 节补执行；不要为重试而直接删除已有数据卷。

### 4.2 核对数据库账号与表

进入 MySQL，按提示输入 `STOCK_MYSQL_ROOT_PASSWORD` 对应的密码：

```bash
sudo docker compose --env-file deploy/compose.env exec mysql mysql -uroot -p --default-character-set=utf8mb4
```

在 MySQL 提示符执行：

```sql
SELECT User, Host, plugin FROM mysql.user WHERE User IN ('root', 'stock_app');
SHOW GRANTS FOR 'stock_app'@'%';
SHOW CREATE DATABASE stock;
USE stock;
SHOW FULL TABLES;
SELECT strategy_key, enabled FROM strategy;
SELECT COUNT(*) AS platform_user_count FROM app_user;
```

新库仅执行 MySQL 初始化时预期结果：有 `stock_app` 数据库账号；有下列 12 张业务表及 1 个视图；策略包含启用的 `extreme_value`；平台账号数量为 0。一键部署完成后平台账号应有自动创建的 admin。MySQL 自身系统库中的账号不属于网页平台账号，无需逐个维护。

| 表或视图 | 用途 |
|---|---|
| `stock` | 股票基础信息 |
| `trade_calendar` | 交易日历 |
| `daily_kline` | 后复权日线，策略计算使用 |
| `daily_kline_qfq` | 真实前复权日线，展示与提醒价格使用 |
| `watchlist` | 关注股票池 |
| `collect_progress` | 采集进度 |
| `strategy` | 策略配置，初始有极值策略 |
| `strategy_result` | 策略计算结果 |
| `extreme_record` | 极值策略事件 |
| `app_user` | 网页账号、角色及密码哈希 |
| `user_session` | 网页登录会话 |
| `operation_reminder` | 买卖操作提醒 |
| `v_latest_strategy_result`（视图） | 每股每策略的最新结果 |

输入 `exit` 返回 Bash。后端容器的健康检查还会使用应用账号验证数据库连通性。

## 5. 建库、数据库用户与建表 SQL

### 5.1 自动初始化对应的账号及授权语句

本节用于理解和人工排查；第 4 节已成功时，不需要重复创建账号。官方镜像负责 root 初始化，不需要手动执行 `CREATE USER root`。以下语句表示应用库和账号的初始化效果，其中密码必须与 `deploy/compose.env` 中的 `STOCK_MYSQL_PASSWORD` 一致：

```sql
CREATE DATABASE IF NOT EXISTS `stock`
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_0900_ai_ci;

CREATE USER 'stock_app'@'%' IDENTIFIED BY '替换为数据库stock_app密码';
GRANT ALL PRIVILEGES ON `stock`.* TO 'stock_app'@'%';
```

`%` 用于允许后端从动态容器地址连接，不代表对公网开放 3306；Compose 没有发布 MySQL 端口。当前官方镜像自动授予的是本业务库 ALL 权限，包括建表权限，不是仅 SELECT/INSERT/UPDATE/DELETE。数据库运行后如要收紧权限，需另行规划建表和迁移操作。

如果账号已经存在，`CREATE USER` 会报错，不要反复执行；先用 `SHOW GRANTS` 核对。确实要修改应用数据库密码时，由管理员执行以下 SQL，再同步修改环境文件并重建业务容器：

```sql
ALTER USER 'stock_app'@'%' IDENTIFIED BY '替换为新的数据库stock_app密码';
```

仅改 `compose.env` 不会更改已有 MySQL 用户密码。root 密码同样不能只靠改环境文件更新。网页密码通过第 6 节的命令管理，不通过这里的 `ALTER USER` 管理。

### 5.2 手动执行完整建表脚本

完整 SQL 见本文第 10 节，也可直接打开 [`backend/sql/schema.sql`](../backend/sql/schema.sql)。推荐执行该文件，避免复制时漏掉视图、策略初始配置或后面的认证与提醒表。

如果自动执行已经成功，不必再执行。若管理员确认需要手工补执行，并且 MySQL 容器正常运行，在 Bash 中执行：

```bash
sudo docker compose --env-file deploy/compose.env exec -T mysql sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysql -uroot --default-character-set=utf8mb4' < backend/sql/schema.sql
```

该命令从宿主机读取 SQL，使用容器中的 root 凭据执行，不将密码写入命令文本。SQL 自带 `CREATE DATABASE` 和 `USE stock`，不需要先切库。

脚本使用 `CREATE TABLE IF NOT EXISTS`，但**不等同于任意版本的数据库升级脚本**：它不会为已存在的表自动补字段；会重建最新结果视图、补插极值策略配置，并删除已移除模块的 `alert_record`、`task_record`、`operation_log` 表。已有库执行前先备份并检查脚本；新库初始化则直接执行完整脚本即可，不需要另跑 `auth.sql`、`qfq_prices.sql` 或 `operation_reminders.sql`。

## 6. 启动应用并创建网页账号

本节供手工部署或后续账号维护使用；一键部署已启动应用并创建首个账号时，不要再次执行同名账号创建命令。

MySQL 初始化核对成功后，构建并启动前后端：

```bash
sudo docker compose --env-file deploy/compose.env up -d --build --wait --wait-timeout 300
sudo docker compose --env-file deploy/compose.env ps
```

创建一个具备操作权限的网页账号，按提示两次输入网页密码：

```bash
sudo docker compose --env-file deploy/compose.env exec backend python -m app.manage_users create admin --role operator
```

如需只读账号，另行创建（可选）：

```bash
sudo docker compose --env-file deploy/compose.env exec backend python -m app.manage_users create viewer --role reader
```

账号命令将加盐哈希写入 `app_user`，不要通过 SQL 插入明文密码。后续管理命令：

```bash
# 交互输入并重置网页密码
sudo docker compose --env-file deploy/compose.env exec backend python -m app.manage_users password admin
# 修改角色、停用或启用账号
sudo docker compose --env-file deploy/compose.env exec backend python -m app.manage_users role viewer --role operator
sudo docker compose --env-file deploy/compose.env exec backend python -m app.manage_users disable viewer
sudo docker compose --env-file deploy/compose.env exec backend python -m app.manage_users enable viewer
```

修改密码、角色、启用状态会撤销该账号已有登录会话。已从旧数据库恢复账号时，直接使用原账号，不必重复创建同名 admin。

如果已有 admin 也要改成本文指定密码，运行上述 `password admin` 命令，按提示两次输入 `1qaz2wsX`；一键部署不会自动覆盖已有密码。

验证 HTTP 接口：

```bash
curl -f http://127.0.0.1:8899/api/health
```

预期返回 `{"status":"ok"}`，随后从浏览器访问 `http://服务器公网IP:8899`，用刚创建的网页账号登录，查看股票池。新库没有股票或行情，需通过页面添加股票并同步数据；建表脚本不会拉取行情。

HTTP 健康接口自身不检查数据库；Compose 后端健康检查同时检查 HTTP 和数据库连接。容器设置 `unless-stopped`；健康检查失败只会标记 unhealthy，不会仅因 unhealthy 自动重启。排查时使用：

```bash
sudo docker compose --env-file deploy/compose.env logs --tail=100 mysql backend frontend
```

## 7. 更新与日常管理

以下命令均在服务器执行。先进入实际项目目录：

```bash
cd /home/project/stock
```

### 7.1 查看状态、停止与重新启动

```bash
# 查看三个服务的状态
sudo docker compose --env-file deploy/compose.env ps

# 停止全部服务，保留容器、配置和数据库数据
sudo docker compose --env-file deploy/compose.env stop

# 重新启动已停止的服务；若容器不存在也会创建
sudo docker compose --env-file deploy/compose.env up -d --wait --wait-timeout 300

# 重启全部服务，完成后检查健康状态
sudo docker compose --env-file deploy/compose.env restart
sudo docker compose --env-file deploy/compose.env up -d --wait --wait-timeout 300

# 仅重启后端 / 前端 / 数据库（按需选一个）
sudo docker compose --env-file deploy/compose.env restart backend
sudo docker compose --env-file deploy/compose.env restart frontend
sudo docker compose --env-file deploy/compose.env restart mysql

# 仅停止前后端，数据库继续运行
sudo docker compose --env-file deploy/compose.env stop frontend backend
```

`restart` 只重启现有容器，不重新构建镜像，也不应用环境文件修改。代码更新使用下一节的构建发布命令；修改 `compose.env` 后使用 `up -d --wait --wait-timeout 300` 重建受影响的容器。重启 MySQL 时数据库会短暂不可用。

### 7.2 更新代码与移除容器

```bash
cd /home/project/stock
# 上传更新后的源码后，重建前后端；数据库卷保留
sudo docker compose --env-file deploy/compose.env up -d --build --wait --wait-timeout 300 frontend backend
sudo docker compose --env-file deploy/compose.env logs --tail=100 -f backend
sudo docker compose --env-file deploy/compose.env restart backend

# 停止并移除容器及网络，保留数据库卷
sudo docker compose --env-file deploy/compose.env down
```

不要执行 `down -v`、删除 `stock_mysql_data` 或清理包含该卷的数据。卷解决容器重建后的数据保留，不能替代数据库备份。更新 MySQL 大版本或数据库结构之前先备份；不要将旧版本 MySQL 数据目录直接挂给不同大版本的镜像。

## 8. 数据备份、恢复与迁移

在服务器 Linux Bash 执行（备份包含账号、行情和策略等整个 stock 库；备份文件含敏感数据，目录权限设为 700）：

```bash
mkdir -p backups
chmod 700 backups
sudo docker compose --env-file deploy/compose.env exec -T mysql sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysqldump -uroot --single-transaction --no-tablespaces --set-gtid-purged=OFF --default-character-set=utf8mb4 stock' > backups/stock.sql
# 必须确认命令成功且文件非空，再将备份复制到服务器外（如腾讯云 COS）。
```

恢复时先停止业务写入，由管理员确认目标库可以被备份覆盖，再执行下面命令。导入通常会替换备份中同名表；建议先恢复到独立环境验证。

```bash
sudo docker compose --env-file deploy/compose.env stop frontend backend
sudo docker compose --env-file deploy/compose.env exec -T mysql sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysql -uroot --default-character-set=utf8mb4 stock' < backups/stock.sql
# 仅在导入成功后重新启动业务
sudo docker compose --env-file deploy/compose.env up -d --wait --wait-timeout 300
```

若要迁移本机已有数据，先手动从本机 MySQL 导出 stock 库，再按服务器恢复步骤导入；不要复制 Windows MySQL 数据目录。迁移数据后可继续使用原有平台账号，不必重复创建 admin。发布本身不会自动访问、导出或修改本机数据库。

## 9. 后续启用 HTTPS

默认配置提供 HTTP。公网正式使用时，可由腾讯云 HTTPS 负载均衡或服务器上的 HTTPS 反向代理终止 TLS，并将网站及 `/api/` 一并转发到该 HTTP 入口。HTTPS 生效后，在 `deploy/compose.env` 设置 `STOCK_SESSION_COOKIE_SECURE=true`，重新执行 `up -d`；只使用 HTTP 时保持 false，否则浏览器无法保持登录。若使用宿主机反向代理，可设置 `STOCK_HTTP_BIND=127.0.0.1`、`STOCK_HTTP_PORT=8081`，代理到 `127.0.0.1:8081`。负载均衡场景则通过安全组限制后端 HTTP 入口来源。配置不包含证书签发或 DNS 操作。

## 10. 完整初始化 SQL

以下 SQL 与当前 `backend/sql/schema.sql` 文件逐字一致，供部署时查阅。实际执行以该文件为准；日后修改表结构时应同步更新本节。正常首次部署由容器自动执行，不要在创建网页账号后为了“初始化”再次导入旧备份。

```sql
-- =============================================================
-- 股票历史数据分析与监控系统 — MySQL 数据库建表脚本
-- 版本: v1.0     适用: MySQL 8.0+
-- 说明: 脚本可重复执行（IF NOT EXISTS / INSERT IGNORE）
-- 设计文档: docs/03-数据库表结构设计.md
-- =============================================================

SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 0;

CREATE DATABASE IF NOT EXISTS `stock`
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_0900_ai_ci;

USE `stock`;


-- =============================================================
-- 1. 股票基础信息表
-- =============================================================
CREATE TABLE IF NOT EXISTS `stock` (
  `code`            VARCHAR(16)   NOT NULL                COMMENT '股票代码（归一化，如 sh600000）',
  `name`            VARCHAR(64)   NOT NULL DEFAULT ''     COMMENT '股票名称',
  `market`          VARCHAR(16)   NOT NULL DEFAULT ''     COMMENT '市场: SH/SZ/BJ/HK/US',
  `exchange`        VARCHAR(16)   NOT NULL DEFAULT ''     COMMENT '交易所',
  `industry`        VARCHAR(64)   NOT NULL DEFAULT ''     COMMENT '所属行业',
  `listing_date`    DATE                   DEFAULT NULL   COMMENT '上市日期',
  `total_share`     DECIMAL(20,2)          DEFAULT NULL   COMMENT '总股本（万股）',
  `float_share`     DECIMAL(20,2)          DEFAULT NULL   COMMENT '流通股本（万股）',
  `status`          TINYINT       NOT NULL DEFAULT 1      COMMENT '状态: 1正常 2退市 3停牌',
  `basic_synced_at` DATETIME               DEFAULT NULL   COMMENT '基础信息最近同步时间',
  `adj_factor`      DECIMAL(16,6)          DEFAULT NULL   COMMENT '旧复权总因子（不参与展示及策略计算）',
  `created_at`      DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`      DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`code`),
  KEY `idx_industry` (`industry`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='股票基础信息表';


-- =============================================================
-- 2. 交易日历表
-- =============================================================
CREATE TABLE IF NOT EXISTS `trade_calendar` (
  `trade_date` DATE    NOT NULL           COMMENT '交易日期',
  `is_open`    TINYINT NOT NULL DEFAULT 1 COMMENT '是否交易日: 1是 0否',
  PRIMARY KEY (`trade_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='交易日历表';


-- =============================================================
-- 3. 日线行情表（核心大表）
--    主键 (code, trade_date) 聚簇，同一股票数据物理连续
-- =============================================================
CREATE TABLE IF NOT EXISTS `daily_kline` (
  `code`          VARCHAR(16)   NOT NULL               COMMENT '股票代码',
  `trade_date`    DATE          NOT NULL               COMMENT '交易日期',
  `open`          DECIMAL(12,4) NOT NULL               COMMENT '开盘价',
  `high`          DECIMAL(12,4) NOT NULL               COMMENT '最高价',
  `low`           DECIMAL(12,4) NOT NULL               COMMENT '最低价',
  `close`         DECIMAL(12,4) NOT NULL               COMMENT '收盘价',
  `pre_close`     DECIMAL(12,4)          DEFAULT NULL  COMMENT '昨收价',
  `volume`        BIGINT        NOT NULL DEFAULT 0     COMMENT '成交量（股）',
  `amount`        DECIMAL(20,4) NOT NULL DEFAULT 0     COMMENT '成交额（元）',
  `amplitude`     DECIMAL(8,4)           DEFAULT NULL  COMMENT '振幅(%)',
  `pct_chg`       DECIMAL(8,4)           DEFAULT NULL  COMMENT '涨跌幅(%)',
  `chg_amount`    DECIMAL(12,4)          DEFAULT NULL  COMMENT '涨跌额',
  `turnover_rate` DECIMAL(8,4)           DEFAULT NULL  COMMENT '换手率(%)',
  `adj_factor`    DECIMAL(16,6)          DEFAULT NULL  COMMENT '逐日复权因子（预留，未启用；展示使用独立 daily_kline_qfq 表）',
  `source`        VARCHAR(32)   NOT NULL DEFAULT ''    COMMENT '数据来源标识（可插拔数据源）',
  `created_at`    DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '写入时间',
  PRIMARY KEY (`code`, `trade_date`),
  KEY `idx_trade_date` (`trade_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='日线行情表';


-- =============================================================
-- 4. 关注股票池表
-- =============================================================
CREATE TABLE IF NOT EXISTS `watchlist` (
  `id`         BIGINT       NOT NULL AUTO_INCREMENT    COMMENT '自增ID',
  `code`       VARCHAR(16)  NOT NULL                   COMMENT '股票代码',
  `group_name` VARCHAR(64)  NOT NULL DEFAULT '默认'     COMMENT '分组名',
  `enabled`    TINYINT      NOT NULL DEFAULT 1         COMMENT '是否参与监控: 1是 0否',
  `remark`     VARCHAR(255) NOT NULL DEFAULT ''        COMMENT '备注',
  `sort_order` INT          NOT NULL DEFAULT 0         COMMENT '排序',
  `created_at` DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at` DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_code` (`code`),
  KEY `idx_enabled` (`enabled`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='关注股票池表';


-- =============================================================
-- 5. 采集进度表（断点续传）
-- =============================================================
CREATE TABLE IF NOT EXISTS `collect_progress` (
  `code`             VARCHAR(16)   NOT NULL               COMMENT '股票代码',
  `last_kline_date`  DATE                   DEFAULT NULL  COMMENT '已采集到的最新日线日期（增量起点）',
  `first_kline_date` DATE                   DEFAULT NULL  COMMENT '已采集到的最早日线日期',
  `basic_synced`     TINYINT       NOT NULL DEFAULT 0     COMMENT '基础信息是否已抓取: 1是 0否',
  `status`           VARCHAR(16)   NOT NULL DEFAULT 'pending' COMMENT 'pending/running/success/failed',
  `retry_count`      INT           NOT NULL DEFAULT 0     COMMENT '重试次数',
  `error_msg`        VARCHAR(512)  NOT NULL DEFAULT ''    COMMENT '失败原因',
  `updated_at`       DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`code`),
  KEY `idx_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='采集进度表';


-- =============================================================
-- 6. 策略配置表（策略算法在代码，本表只存启用状态与参数）
-- =============================================================
CREATE TABLE IF NOT EXISTS `strategy` (
  `strategy_key` VARCHAR(64)   NOT NULL               COMMENT '策略唯一标识（对应代码中 Strategy.name）',
  `display_name` VARCHAR(64)   NOT NULL DEFAULT ''    COMMENT '策略显示名',
  `description`  VARCHAR(255)  NOT NULL DEFAULT ''    COMMENT '策略描述',
  `enabled`      TINYINT       NOT NULL DEFAULT 1     COMMENT '是否启用: 1是 0否',
  `params`       JSON                   DEFAULT NULL  COMMENT '策略参数（JSON，由策略自行解析）',
  `sort_order`   INT           NOT NULL DEFAULT 0     COMMENT '排序',
  `created_at`   DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`   DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`strategy_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='策略配置表';


-- =============================================================
-- 7. 策略计算结果表（含触发阈值，两阶段监控的枢纽）
-- =============================================================
CREATE TABLE IF NOT EXISTS `strategy_result` (
  `id`           BIGINT        NOT NULL AUTO_INCREMENT   COMMENT '自增ID',
  `code`         VARCHAR(16)   NOT NULL                  COMMENT '股票代码',
  `strategy_key` VARCHAR(64)   NOT NULL                  COMMENT '策略标识',
  `trade_date`   DATE          NOT NULL                  COMMENT '计算基准日（基于该日及之前数据算出）',
  `signal`       VARCHAR(32)   NOT NULL DEFAULT ''       COMMENT '信号: buy/sell/hold 等',
  `threshold`    DECIMAL(12,4)          DEFAULT NULL     COMMENT '触发阈值价格',
  `direction`    VARCHAR(8)    NOT NULL DEFAULT 'above'  COMMENT '触发方向: above 现价上穿 / below 现价下穿',
  `base_price`   DECIMAL(12,4)          DEFAULT NULL     COMMENT '计算阈值时的基准价',
  `metrics`      JSON                   DEFAULT NULL     COMMENT '附加指标（最高/最低/均线等，策略自定义）',
  `computed_at`  DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '计算时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_code_strategy_date` (`code`, `strategy_key`, `trade_date`),
  KEY `idx_strategy_date` (`strategy_key`, `trade_date`),
  KEY `idx_trade_date` (`trade_date`),
  KEY `idx_code` (`code`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='策略计算结果表';


-- =============================================================
-- 8. 极值策略极值记录表（单表记录所有股票的周期边界和高低值）
-- =============================================================
CREATE TABLE IF NOT EXISTS `extreme_record` (
  `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '极值记录ID',
  `code` VARCHAR(16) NOT NULL COMMENT '股票代码',
  `trade_date` DATE NOT NULL COMMENT '极值或状态实际发生日期',
  `record_type` VARCHAR(16) NOT NULL COMMENT 'initial_low/cycle_start/cycle_reset/high/low/warning/rebuy',
  `cycle_no` INT NOT NULL COMMENT '股票内周期编号，0初始观察，正式周期从1递增',
  `is_latest_extreme` TINYINT NOT NULL DEFAULT 0 COMMENT '本周期最终高低点1，其余事件0',
  `price` DECIMAL(16,6) NOT NULL COMMENT '极值或事件触发价格',
  `close_price` DECIMAL(16,6) NOT NULL COMMENT '发生日收盘价',
  `reason` VARCHAR(512) NOT NULL COMMENT '触发原因及判断数值',
  `recorded_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '数据库记录时间',
  PRIMARY KEY (`id`),
  KEY `idx_extreme_record_code_date` (`code`, `trade_date`, `id`),
  KEY `idx_extreme_record_code_type_date` (`code`, `record_type`, `trade_date`, `id`),
  KEY `idx_extreme_record_cycle_extreme` (`code`, `cycle_no`, `is_latest_extreme`, `record_type`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='极值策略独立极值与状态触发记录';


-- =============================================================
-- 9. 报警记录表
-- =============================================================
CREATE TABLE IF NOT EXISTS `alert_record` (
  `id`            BIGINT        NOT NULL AUTO_INCREMENT   COMMENT '自增ID',
  `code`          VARCHAR(16)   NOT NULL                  COMMENT '股票代码',
  `code_name`     VARCHAR(64)   NOT NULL DEFAULT ''       COMMENT '股票名称（冗余，避免联表）',
  `strategy_key`  VARCHAR(64)   NOT NULL                  COMMENT '策略标识',
  `strategy_name` VARCHAR(64)   NOT NULL DEFAULT ''       COMMENT '策略名称（冗余）',
  `threshold`     DECIMAL(12,4)          DEFAULT NULL     COMMENT '被触发的阈值价格',
  `direction`     VARCHAR(8)    NOT NULL DEFAULT 'above'  COMMENT '触发方向: above/below',
  `trigger_price` DECIMAL(12,4)          DEFAULT NULL     COMMENT '触发时价格',
  `distance_pct`  DECIMAL(8,4)           DEFAULT NULL     COMMENT '触发时与阈值偏离百分比',
  `signal`        VARCHAR(32)   NOT NULL DEFAULT ''       COMMENT '信号',
  `message`       VARCHAR(512)  NOT NULL DEFAULT ''       COMMENT '报警文案',
  `dedup_key`     VARCHAR(128)  NOT NULL                  COMMENT '去重键: code+strategy+threshold+date',
  `read_status`   TINYINT       NOT NULL DEFAULT 0        COMMENT '已读状态: 0未读 1已读',
  `read_at`       DATETIME               DEFAULT NULL     COMMENT '已读时间',
  `triggered_at`  DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '触发时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_dedup` (`dedup_key`),
  KEY `idx_read_status` (`read_status`, `triggered_at`),
  KEY `idx_triggered_at` (`triggered_at`),
  KEY `idx_code` (`code`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='报警记录表';


-- =============================================================
-- 10. 任务执行记录表（前端轮询进度）
-- =============================================================
CREATE TABLE IF NOT EXISTS `task_record` (
  `task_id`     VARCHAR(64)   NOT NULL                  COMMENT '任务ID',
  `task_type`   VARCHAR(32)   NOT NULL                  COMMENT '任务类型: collect_kline/collect_basic/run_strategy/screen_active',
  `status`      VARCHAR(16)   NOT NULL DEFAULT 'running' COMMENT 'running/success/failed/cancelled',
  `total`       INT           NOT NULL DEFAULT 0        COMMENT '总数',
  `processed`   INT           NOT NULL DEFAULT 0        COMMENT '已处理数',
  `params`      JSON                   DEFAULT NULL     COMMENT '任务参数',
  `message`     VARCHAR(512)  NOT NULL DEFAULT ''       COMMENT '说明/错误信息',
  `trigger_by`  VARCHAR(16)   NOT NULL DEFAULT 'manual' COMMENT '触发方式: manual/schedule',
  `started_at`  DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '开始时间',
  `finished_at` DATETIME               DEFAULT NULL     COMMENT '结束时间',
  PRIMARY KEY (`task_id`),
  KEY `idx_status` (`status`),
  KEY `idx_started_at` (`started_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='任务执行记录表';


-- =============================================================
-- 11. 操作审计日志表
-- =============================================================
CREATE TABLE IF NOT EXISTS `operation_log` (
  `id`          BIGINT       NOT NULL AUTO_INCREMENT       COMMENT '自增ID',
  `operator`    VARCHAR(64)  NOT NULL DEFAULT 'system'     COMMENT '操作者',
  `action`      VARCHAR(64)  NOT NULL                      COMMENT '动作: import_kline/run_strategy/add_watch/set_strategy/export/ack_alert',
  `target_type` VARCHAR(32)  NOT NULL DEFAULT ''           COMMENT '对象类型: stock/strategy/task/system',
  `target_id`   VARCHAR(64)  NOT NULL DEFAULT ''           COMMENT '对象标识',
  `detail`      JSON                  DEFAULT NULL         COMMENT '操作详情',
  `result`      VARCHAR(16)  NOT NULL DEFAULT 'success'    COMMENT 'success/failed',
  `client_ip`   VARCHAR(64)  NOT NULL DEFAULT ''           COMMENT '来源IP',
  `created_at`  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '操作时间',
  PRIMARY KEY (`id`),
  KEY `idx_created_at` (`created_at`),
  KEY `idx_action` (`action`, `created_at`),
  KEY `idx_target` (`target_type`, `target_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='操作审计日志表';


-- =============================================================
-- 视图：每只股票 × 每个策略的最新一条结果
-- =============================================================
CREATE OR REPLACE VIEW `v_latest_strategy_result` AS
SELECT r.*
FROM `strategy_result` r
JOIN (
  SELECT `code`, `strategy_key`, MAX(`trade_date`) AS `max_date`
  FROM `strategy_result`
  GROUP BY `code`, `strategy_key`
) t
  ON  r.`code`         = t.`code`
  AND r.`strategy_key` = t.`strategy_key`
  AND r.`trade_date`   = t.`max_date`;


-- =============================================================
-- 初始化策略配置（策略算法在代码实现，此处仅注册运行时配置）
-- =============================================================
INSERT IGNORE INTO `strategy`
  (`strategy_key`, `display_name`, `description`, `enabled`, `sort_order`)
VALUES
  ('extreme_value', '极值策略', '按收盘价识别25%大区间、低点回撤及35%警戒', 1, 0);


SET FOREIGN_KEY_CHECKS = 1;

CREATE TABLE IF NOT EXISTS `app_user` (
  `id` BIGINT NOT NULL AUTO_INCREMENT,
  `username` VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `password_hash` VARCHAR(256) NOT NULL,
  `role` ENUM('reader', 'operator') NOT NULL,
  `enabled` TINYINT NOT NULL DEFAULT 1,
  `failed_attempts` INT NOT NULL DEFAULT 0,
  `locked_until` DATETIME DEFAULT NULL,
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_username` (`username`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS `user_session` (
  `token_hash` CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `user_id` BIGINT NOT NULL,
  `expires_at` DATETIME NOT NULL,
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`token_hash`),
  KEY `idx_user_id` (`user_id`),
  KEY `idx_expires_at` (`expires_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- 已移除的行情概览、实时监控、报警、任务与操作日志模块不再保留对应表。
DROP TABLE IF EXISTS `alert_record`;
DROP TABLE IF EXISTS `task_record`;
DROP TABLE IF EXISTS `operation_log`;

-- 初始化完成

-- 真实前复权展示行情；不参与策略计算。
CREATE TABLE IF NOT EXISTS daily_kline_qfq (
  code VARCHAR(16) NOT NULL,
  trade_date DATE NOT NULL,
  open DECIMAL(12,4) NOT NULL,
  high DECIMAL(12,4) NOT NULL,
  low DECIMAL(12,4) NOT NULL,
  close DECIMAL(12,4) NOT NULL,
  volume BIGINT NOT NULL DEFAULT 0,
  source VARCHAR(32) NOT NULL DEFAULT '',
  PRIMARY KEY (code, trade_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='真实前复权展示行情';

-- 买卖操作确认提醒；已有库可单独执行 operation_reminders.sql。
CREATE TABLE IF NOT EXISTS `operation_reminder` (
  `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '操作提醒ID',
  `code` VARCHAR(16) NOT NULL COMMENT '归一化股票代码',
  `strategy_key` VARCHAR(64) NOT NULL COMMENT '策略标识',
  `trade_date` DATE NOT NULL COMMENT 'B/S点交易日期',
  `reminder_type` ENUM('warning_sell', 'rebuy', 'clear_sell') NOT NULL,
  `price` DECIMAL(16,6) NOT NULL COMMENT '信号日真实前复权收盘价快照',
  `reason` VARCHAR(512) NOT NULL COMMENT '生成时策略详情的前复权说明',
  `status` ENUM('pending', 'completed', 'ignored') NOT NULL DEFAULT 'pending',
  `confirmed_by` BIGINT DEFAULT NULL COMMENT '确认人，逻辑关联app_user.id',
  `confirmed_at` DATETIME DEFAULT NULL COMMENT '确认完成或忽略的UTC时间',
  `created_at` DATETIME NOT NULL COMMENT 'UTC生成时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_reminder_signal` (`code`, `strategy_key`, `trade_date`),
  KEY `idx_reminder_status_date` (`status`, `trade_date`, `id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='策略买卖操作确认提醒';
```
