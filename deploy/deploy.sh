#!/usr/bin/env bash
# Run explicitly on the deployment server; never called by local dev scripts.
set -Eeuo pipefail
umask 077

DEPLOY_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
PROJECT_DIR=$(cd -- "$DEPLOY_DIR/.." && pwd -P)
ENV_FILE="$DEPLOY_DIR/compose.env"
CREDENTIAL_FILE="$DEPLOY_DIR/initial-admin.json"
PUBLIC_IP=${1:-服务器公网IP}
RESET_DATABASE=false
PHASE=环境检查
TEMP_FILE=''

fail() { printf '错误（阶段：%s）：%s\n' "$PHASE" "$*" >&2; exit 1; }
on_error() {
    local code=$?
    printf '\n部署失败，阶段：%s（退出码 %s）。\n' "$PHASE" "$code" >&2
    if [[ $RESET_DATABASE == true ]]; then
        printf '本次选择了清空数据库重部署，请检查上述阶段及数据库状态。\n' >&2
    else
        printf '未删除数据库卷。\n' >&2
    fi
    printf '排查：cd %q && docker compose --env-file deploy/compose.env logs --tail=100 mysql backend frontend\n' "$PROJECT_DIR" >&2
    exit "$code"
}
cleanup() { [[ -z $TEMP_FILE ]] || rm -f -- "$TEMP_FILE"; }
trap on_error ERR
trap cleanup EXIT

[[ $(uname -s) == Linux ]] || fail '请在部署服务器的 Linux Bash 中执行。'
(( $# <= 2 )) || fail '用法：bash deploy/deploy.sh [服务器公网IPv4] [--reset-database]'
if (( $# == 2 )); then
    [[ $2 == --reset-database ]] || fail '第二个参数只支持 --reset-database（清空数据库重部署）。'
    RESET_DATABASE=true
fi
if (( $# >= 1 )); then
    [[ $PUBLIC_IP =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]] || fail '参数须为服务器公网 IPv4 地址。'
    IFS=. read -r -a octets <<< "$PUBLIC_IP"
    for octet in "${octets[@]}"; do
        (( 10#$octet <= 255 )) || fail 'IPv4 地址各段须在 0–255 之间。'
    done
fi
for dependency in docker curl openssl flock mktemp; do
    command -v "$dependency" >/dev/null || fail "缺少 $dependency，请按部署文档准备服务器。"
done
docker info >/dev/null 2>&1 || fail 'Docker 未运行或当前用户无权限，请按部署文档手工处理。'
docker compose version >/dev/null
[[ $(docker compose up --help) == *--wait-timeout* ]] || fail '请升级 Compose v2，需支持 up --wait-timeout。'
for file in docker-compose.yml backend/sql/schema.sql deploy/bootstrap.py; do
    [[ -f "$PROJECT_DIR/$file" ]] || fail "上传文件不完整：$file"
done

exec 9>"$DEPLOY_DIR/.deploy.lock"
flock -n 9 || fail '同一目录已有部署脚本运行，请等待其结束。'

# The server config file is authoritative, not inherited development variables.
unset STOCK_MYSQL_ROOT_PASSWORD STOCK_MYSQL_PASSWORD STOCK_HTTP_BIND STOCK_HTTP_PORT STOCK_SESSION_COOKIE_SECURE
compose() {
    docker compose --project-name stock --file "$PROJECT_DIR/docker-compose.yml" --env-file "$ENV_FILE" "$@"
}

PHASE=生成或沿用服务器配置
if [[ ! -f $ENV_FILE ]]; then
    if [[ $RESET_DATABASE != true ]] && docker volume inspect stock_mysql_data >/dev/null 2>&1; then
        fail '已有 stock_mysql_data 卷但缺失 deploy/compose.env。请恢复原数据库密码配置后重试。'
    fi
    TEMP_FILE=$(mktemp "$DEPLOY_DIR/.compose.env.XXXXXX")
    root_password=$(openssl rand -hex 24)
    app_password=$(openssl rand -hex 24)
    {
        printf 'STOCK_MYSQL_ROOT_PASSWORD=%s\n' "$root_password"
        printf 'STOCK_MYSQL_PASSWORD=%s\n' "$app_password"
        printf 'STOCK_HTTP_BIND=0.0.0.0\nSTOCK_HTTP_PORT=8899\nSTOCK_SESSION_COOKIE_SECURE=false\n'
    } > "$TEMP_FILE"
    mv -- "$TEMP_FILE" "$ENV_FILE"
    TEMP_FILE=''
    printf '已生成独立的数据库密码配置：%s\n' "$ENV_FILE"
fi
chmod 600 "$ENV_FILE"
compose config --quiet

PHASE=构建镜像
compose build --pull backend frontend
if [[ $RESET_DATABASE == true ]]; then
    PHASE=清空旧数据库
    printf '已选择 --reset-database：清空 stock_mysql_data，股票、行情、策略结果、提醒及平台账号将全部重新初始化。\n'
    compose down
    if docker volume inspect stock_mysql_data >/dev/null 2>&1; then
        docker volume rm stock_mysql_data
    fi
    rm -f -- "$CREDENTIAL_FILE"
fi
PHASE=启动并等待容器健康
compose up -d --wait --wait-timeout 300

PHASE=数据库结构核对及首个账号初始化
TEMP_FILE=$(mktemp "$DEPLOY_DIR/.initial-admin.XXXXXX")
compose exec -T backend python -c "$(cat "$DEPLOY_DIR/bootstrap.py")" init > "$TEMP_FILE"
if [[ $(cat "$TEMP_FILE") == *'"created": true'* ]]; then
    mv -- "$TEMP_FILE" "$CREDENTIAL_FILE"
    TEMP_FILE=''
    chmod 600 "$CREDENTIAL_FILE"
    printf '已创建首个平台 operator 账号，凭据保存在：%s\n' "$CREDENTIAL_FILE"
    PHASE=登录及业务查询验证
    compose exec -T backend python -c "$(cat "$DEPLOY_DIR/bootstrap.py")" verify < "$CREDENTIAL_FILE"
else
    printf '数据库结构核对通过，已保留现有平台账号和密码。\n'
    rm -f -- "$TEMP_FILE"
    TEMP_FILE=''
fi

PHASE=服务器HTTP入口检查
published=$(compose port frontend 80)
published=${published%%$'\n'*}
port=${published##*:}
host=${published%:*}
case "$host" in
    0.0.0.0) host=127.0.0.1 ;;
    '[::]') host='[::1]' ;;
esac
[[ -n $host && $port =~ ^[0-9]+$ ]] || fail '未找到 frontend 的 HTTP 端口映射。'
url="http://$host:$port"
curl --noproxy '*' --fail --silent --show-error --connect-timeout 5 --max-time 15 "$url/" -o /dev/null
health=$(curl --noproxy '*' --fail --silent --show-error --connect-timeout 5 --max-time 15 "$url/api/health")
[[ $health == '{"status":"ok"}' ]] || fail 'HTTP API 健康响应异常。'
compose ps
printf '\n部署成功：容器健康，服务器页面与 API 入口检查通过。\n'
printf '公网地址：http://%s:%s\n' "$PUBLIC_IP" "$port"
printf '请从外部浏览器验证访问，腾讯云及系统防火墙需放行 TCP %s。\n' "$port"
if [[ -f $CREDENTIAL_FILE ]]; then
    printf '首次账号凭据：%s（自行重置密码后，以新密码为准）。\n' "$CREDENTIAL_FILE"
fi
