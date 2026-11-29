#!/usr/bin/env bash
set -uo pipefail

PROJECT_ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
PID_DIR="$PROJECT_ROOT/.pids/wsl"
LOG_DIR="$PROJECT_ROOT/logs/wsl"
PYTHON_EXE=${STOCK_PYTHON:-$PROJECT_ROOT/.venv/bin/python}
DB_HOST=${STOCK_MYSQL_HOST:-$(ip -4 route show default 2>/dev/null | awk 'NR == 1 {print $3}')}
DB_PORT=${STOCK_MYSQL_PORT:-3306}
export STOCK_MYSQL_HOST="$DB_HOST"
export STOCK_MYSQL_PORT="$DB_PORT"

fail() {
    printf '错误：%s\n' "$*" >&2
    return 1
}

usage() {
    printf '用法：bash stock.sh [start|stop|restart|status [backend|frontend|lagun|all]]\n'
    printf '账号维护：bash stock.sh users <create|password|role|disable|enable> <用户名> [--role reader|operator]\n'
    printf '无参数打开菜单；省略目标时启停前后端，status 查看所有服务。\n'
}

port_for() {
    case "$1" in
        backend) printf 8000 ;;
        frontend) printf 5173 ;;
        lagun) printf 8080 ;;
    esac
}

port_listening() {
    [[ -n $(ss -H -ltn "sport = :$1" 2>/dev/null) ]]
}

process_token() {
    local stat_line
    [[ -r /proc/$1/stat ]] || return 1
    stat_line=$(cat "/proc/$1/stat") || return 1
    stat_line=${stat_line##*) }
    local fields=()
    read -r -a fields <<< "$stat_line"
    [[ ${fields[0]:-Z} != Z ]] || return 1
    printf '%s' "${fields[19]:-}"
}

managed_process() {
    local service=$1 recorded_token current_token group_id
    SERVICE_PID=''
    [[ -r "$PID_DIR/$service.pid" ]] || return 1
    read -r SERVICE_PID recorded_token < "$PID_DIR/$service.pid" || return 1
    [[ $SERVICE_PID =~ ^[0-9]+$ && $SERVICE_PID -gt 1 && $recorded_token =~ ^[0-9]+$ ]] || return 1
    current_token=$(process_token "$SERVICE_PID") || return 1
    group_id=$(ps -o pgid= -p "$SERVICE_PID") || return 1
    [[ $current_token == "$recorded_token" && ${group_id// /} == "$SERVICE_PID" ]]
}

linux_command() {
    local resolved
    resolved=$(command -v "$1") || { fail "找不到 $1，请先准备 WSL 环境。"; return 1; }
    case "$resolved" in
        /mnt/*|*.exe|*.cmd) fail "请使用 WSL 内的 Linux 程序：$resolved"; return 1 ;;
    esac
}

python_ready() {
    linux_command "$PYTHON_EXE" || return 1
    "$PYTHON_EXE" -c 'import sys; sys.exit(sys.platform != "linux" or sys.version_info < (3, 11))' || {
        fail "STOCK_PYTHON 必须指向 WSL Python >=3.11：$PYTHON_EXE"
        return 1
    }
}

database_ready() {
    [[ -n $DB_HOST ]] || { fail '无法识别 Windows 主机地址，请设置 STOCK_MYSQL_HOST。'; return 1; }
    if timeout 2 bash -c 'exec 3<>/dev/tcp/"$1"/"$2"' _ "$DB_HOST" "$DB_PORT" 2>/dev/null; then
        return 0
    fi
    fail "Windows MySQL $DB_HOST:$DB_PORT 连接失败。请检查 STOCK_MYSQL_HOST、Windows MySQL 服务、监听地址、账户权限及防火墙。"
}

show_service() {
    local service=$1 port state pid='-'
    port=$(port_for "$service")
    if managed_process "$service"; then
        pid=$SERVICE_PID
        state='启动中或异常'
        port_listening "$port" && state='运行中'
    elif port_listening "$port"; then
        state='端口被其他进程占用'
    else
        state='已停止'
    fi
    printf '  %-8s %s  PID=%s  http://127.0.0.1:%s\n' "$service" "$state" "$pid" "$port"
}

show_status() {
    local target=${1:-all} service
    if [[ $target == all ]]; then
        for service in backend frontend lagun; do show_service "$service"; done
        if database_ready 2>/dev/null; then
            printf '  MySQL    可连接  %s:%s\n' "$DB_HOST" "$DB_PORT"
        else
            printf '  MySQL    连接失败  %s:%s（请手动检查或启动）\n' "$DB_HOST" "$DB_PORT"
        fi
        printf '  API 文档 http://127.0.0.1:8000/docs\n'
        printf '  Python   %s（后端与 Lagun 共用）\n' "$PYTHON_EXE"
    else
        show_service "$target"
    fi
}

stop_service() {
    local service=$1 port attempt
    port=$(port_for "$service")
    if managed_process "$service"; then
        kill -TERM -- "-$SERVICE_PID" || return 1
        for ((attempt=0; attempt<10; attempt++)); do
            kill -0 -- "-$SERVICE_PID" 2>/dev/null || break
            sleep 1
        done
        if kill -0 -- "-$SERVICE_PID" 2>/dev/null; then
            kill -KILL -- "-$SERVICE_PID" || return 1
        fi
        rm -f -- "$PID_DIR/$service.pid"
    fi
    if port_listening "$port"; then
        fail "$service 的端口 $port 仍被占用，请手动检查："
        ss -ltnp "sport = :$port"
        return 1
    fi
    printf '[%s] 已停止。\n' "$service"
}

start_service() {
    local service=$1 port directory pid token attempt
    local command_args=()
    port=$(port_for "$service")
    if managed_process "$service"; then
        show_service "$service"
        return 0
    fi
    if port_listening "$port"; then
        fail "$service 端口 $port 被占用，请先检查占用进程。"
        ss -ltnp "sport = :$port"
        return 1
    fi
    case "$service" in
        backend)
            python_ready || return 1
            (cd "$PROJECT_ROOT/backend" && "$PYTHON_EXE" -c 'import uvicorn, app.main') || {
                fail "后端依赖检查失败，Python：$PYTHON_EXE"; return 1;
            }
            database_ready || return 1
            directory="$PROJECT_ROOT/backend"
            command_args=("$PYTHON_EXE" -X utf8 -m uvicorn app.main:app --reload --host 127.0.0.1 --port "$port")
            ;;
        frontend)
            linux_command node && linux_command npm || return 1
            [[ -f "$PROJECT_ROOT/frontend/node_modules/vite/bin/vite.js" ]] || {
                fail '前端依赖缺失，请先在 WSL 的 frontend 目录安装依赖。'; return 1;
            }
            directory="$PROJECT_ROOT/frontend"
            command_args=(npm run dev -- --port "$port" --strictPort)
            ;;
        lagun)
            python_ready || return 1
            "$PYTHON_EXE" -c 'from lagun.cli import serve' || {
                fail "Lagun 依赖缺失，请在后端使用的 Python 环境安装 lagun：$PYTHON_EXE"; return 1;
            }
            directory="$PROJECT_ROOT"
            command_args=("$PYTHON_EXE" -X utf8 "$PROJECT_ROOT/tools/lagun/run_lagun.py" --no-open --host 127.0.0.1 --port "$port")
            ;;
    esac
    mkdir -p "$LOG_DIR" || return 1
    (
        cd "$directory" || exit 1
        exec setsid env PYTHONUTF8=1 PYTHONUNBUFFERED=1 "${command_args[@]}"
    ) </dev/null >"$LOG_DIR/$service.log" 2>"$LOG_DIR/$service.err.log" 9>&- &
    pid=$!
    for ((attempt=0; attempt<20; attempt++)); do
        token=$(process_token "$pid") && [[ $(ps -o pgid= -p "$pid" | tr -d ' ') == "$pid" ]] && break
        sleep 0.1
    done
    if [[ -z ${token:-} ]] || [[ $(ps -o pgid= -p "$pid" | tr -d ' ') != "$pid" ]]; then
        fail "$service 启动失败，请查看 $LOG_DIR/$service.err.log"
        return 1
    fi
    printf '%s %s\n' "$pid" "$token" > "$PID_DIR/$service.pid"
    for ((attempt=0; attempt<30; attempt++)); do
        if ! managed_process "$service"; then break; fi
        if port_listening "$port"; then
            printf '[%s] 已就绪：http://127.0.0.1:%s\n' "$service" "$port"
            return 0
        fi
        sleep 1
    done
    fail "$service 启动失败或等待端口超时，请查看 $LOG_DIR/$service.err.log；使用 stop $service 清理。"
}

dispatch() {
    local action=$1 target=${2:-} service result=0
    local services=()
    case "$action" in start|stop|restart|status) ;; *) usage; return 2 ;; esac
    case "$target" in ''|all|backend|frontend|lagun) ;; *) usage; return 2 ;; esac
    if [[ $action == status ]]; then show_status "${target:-all}"; return; fi
    mkdir -p "$PID_DIR" || return 1
    exec 9>"$PID_DIR/manage.lock"
    if ! flock -n 9; then fail '另一个服务管理操作正在执行，请稍后重试。'; exec 9>&-; return 1; fi
    case "$target" in
        '') services=(backend frontend) ;;
        all) services=(backend frontend lagun) ;;
        *) services=("$target") ;;
    esac
    for service in "${services[@]}"; do
        case "$action" in
            start) start_service "$service" || result=1 ;;
            stop) stop_service "$service" || result=1 ;;
            restart) if stop_service "$service"; then start_service "$service" || result=1; else result=1; fi ;;
        esac
    done
    exec 9>&-
    return "$result"
}

menu() {
    local choice
    while true; do
        printf '\n========== 股票项目 · WSL 服务管理 ==========\n'
        show_status
        printf '\n1. 启动前后端    2. 关闭前后端    3. 重启前后端\n4. 重启后端      5. 重启前端      6. 查看状态\n8. 开启数据库管理工具    9. 关闭数据库管理工具\n0. 退出（服务继续后台运行）\n'
        read -r -p '请选择：' choice || return 0
        case "$choice" in
            1) dispatch start ;;
            2) dispatch stop ;;
            3) dispatch restart ;;
            4) dispatch restart backend ;;
            5) dispatch restart frontend ;;
            6) dispatch status ;;
            8) dispatch start lagun ;;
            9) dispatch stop lagun ;;
            0) return 0 ;;
            '') continue ;;
            *) printf '无效选择。\n' ;;
        esac
        read -r -p '操作结束，按回车返回菜单。' choice || return 0
    done
}

if [[ $(uname -s) != Linux ]]; then fail '请在 WSL/Linux 的 Bash 中运行。'; exit 1; fi
if [[ ${1:-} == --help || ${1:-} == -h ]]; then usage; exit 0; fi
if [[ ${1:-} == users ]]; then
    shift
    python_ready || exit 1
    database_ready || exit 1
    cd "$PROJECT_ROOT/backend" || exit 1
    exec "$PYTHON_EXE" -X utf8 -m app.manage_users "$@"
fi
if (( $# > 2 )); then usage; exit 2; fi
for dependency in ss ip awk setsid flock ps timeout; do
    command -v "$dependency" >/dev/null || { fail "缺少 WSL 命令：$dependency"; exit 1; }
done
if (( $# == 0 )); then menu; else dispatch "$@"; fi
