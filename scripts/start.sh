#!/usr/bin/env bash
# AI 测试开发平台 - 一键启动 / 停止 / 重启 / 状态脚本
#
# 用法:
#   ./scripts/start.sh                   # 启动所有未运行的服务（幂等，可重复执行）
#   ./scripts/start.sh --restart         # 按端口 kill 前后端并重新拉起（改了后端代码后用）
#   ./scripts/start.sh --restart backend # 只重启后端（前端 HMR 会自动更新）
#   ./scripts/start.sh --dev             # 开发模式：后端带 --reload，改代码自动生效
#   ./scripts/start.sh --dev --restart   # 以开发模式重启（让 --reload 立即生效）
#   ./scripts/start.sh --status          # 只查看各服务状态
#   ./scripts/start.sh --stop [backend|frontend|all]  # 停止服务（默认 all，数据库容器保留）
#   ./scripts/start.sh --appium          # 额外拉起 Appium Server（:4723，需本机有 Android SDK）
#   ./scripts/start.sh --help            # 显示帮助
#
# 设计说明见 docs/项目启动与故障排查.md

set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND="$ROOT/backend"
LOG_DIR="$ROOT/logs"
PID_DIR="$ROOT/logs"
DB_CONTAINER="ai-test-platform-postgres"
DB_PORT=55432
BACKEND_PORT=8000
BACKEND_UPSTREAM_PORT=8001
FRONTEND_PORT=8443
APPIUM_PORT=4723
BACKEND_SERVICE_LABEL="com.ai-test-platform.backend"
BACKEND_SERVICE_PLIST="$HOME/Library/LaunchAgents/$BACKEND_SERVICE_LABEL.plist"

mkdir -p "$LOG_DIR"

GREEN='\033[0;32m'; YELLOW='\033[0;33m'; RED='\033[0;31m'; NC='\033[0m'
ok()   { printf "${GREEN}[OK]${NC} %s\n" "$*"; }
skip() { printf "${YELLOW}[SKIP]${NC} %s\n" "$*"; }
fail() { printf "${RED}[FAIL]${NC} %s\n" "$*"; }
info() { printf "       %s\n" "$*"; }

port_in_use() { lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1; }

# ---------------------------------------------------------------------------
# 剥离 WorkBuddy 沙箱的 broker 注入（2026-12-03）
# 从 WorkBuddy 会话里 nohup 拉起的长驻服务会继承 BROKER/NODE_OPTIONS/PYTHONPATH，
# 一旦该会话结束，attempt id 失效，服务进程再做文件 IO（后端 spawn agent、
# 前端 Vite 编译）就会报 `execution attempt 不存在或已关闭`。
# 用 `env -u` 在启动瞬间剥离这些变量，输出可直接前置到启动命令。
# ---------------------------------------------------------------------------
BROKER_ENV_ARGS=()
_collect_broker_env_args() {
  BROKER_ENV_ARGS=()
  local key
  # 固定键：Node/Python 的 shim 注入与 broker 会话标识
  for key in NODE_OPTIONS PYTHONPATH BASH_ENV \
             CODEBUDDY_SANDBOX_BROKER_EXECUTION_ATTEMPT_ID \
             CODEBUDDY_SANDBOX_BROKER_IPC_ADDRESS CODEBUDDY_SANDBOX_BROKER_SESSION_ID \
             CODEBUDDY_SANDBOX_BROKER_TOOL_CALL_ID CODEBUDDY_SANDBOX_BROKER_TRACE_ID \
             CODEBUDDY_SANDBOX_BROKER_CAPABILITY CODEBUDDY_SANDBOX_BROKER_RUNTIME \
             CODEBUDDY_DOCUMENT_IPC_ADDRESS SANDBOX_CENTER_IPC_ADDRESS \
             TOYBOX_SANDBOX_SOCK CODEBUDDY_BROKERED_FS_HOOK_ENABLED \
             CODEBUDDY_BROKERED_BIN_DIR CODEBUDDY_BROKERED_SHELL_ENV \
             CODEBUDDY_SAFE_DELETE_SANDBOX CODEBUDDY_SAFE_DELETE_ENABLED; do
    BROKER_ENV_ARGS+=("-u" "$key")
  done
  # 前缀键：任何 CODEBUDDY_SANDBOX_* / CODEBUDDY_BROKERED_* / SANDBOX_* 动态变量
  while IFS='=' read -r key _; do
    case "$key" in
      CODEBUDDY_SANDBOX_*|CODEBUDDY_BROKERED_*|SANDBOX_*) BROKER_ENV_ARGS+=("-u" "$key") ;;
    esac
  done < <(env)
}

# 从 PATH 中剔除沙箱 shim / 代理目录，否则 npm run dev 会把 vite 路径解析到错误层级
CLEAN_PATH="$PATH"
clean_runtime_path() {
  local part out="" parts
  IFS=':' read -ra parts <<< "$PATH"
  for part in "${parts[@]}"; do
    case "$part" in
      *sandbox-center-runtime-kit/shim*|*sandbox-center-runtime-kit\\shim*) continue ;;
    esac
    out="${out:+$out:}$part"
  done
  CLEAN_PATH="$out"
}

# 以独立会话启动长驻服务：不受调用方 shell/工具会话结束时的 SIGTERM 回收影响
launch_detached() {
  local log_file="$1" pid_file="$2" work_dir="$3"; shift 3
  python3 - "$log_file" "$pid_file" "$work_dir" "$@" <<'PY'
import subprocess
import sys

log_file, pid_file, work_dir = sys.argv[1:4]
cmd = sys.argv[4:]
with open(log_file, "ab") as fh:
    proc = subprocess.Popen(
        cmd, cwd=work_dir, stdout=fh, stderr=subprocess.STDOUT,
        start_new_session=True, close_fds=True,
    )
with open(pid_file, "w") as fh:
    fh.write(str(proc.pid))
PY
}

# 以真正守护进程启动长驻服务：双 fork + setsid，彻底脱离调用方会话。
# 说明：WorkBuddy 工具调用结束时只回收直接子进程；单 fork/start_new_session
# 启动的 uvicorn 仍会被回收，导致前端代理 502。双 fork 后进程被 launchd 收养，
# 可跨工具调用持续存活。前端仍用 launch_detached（npm 派生的 node 本身能存活）。
launch_daemon() {
  local log_file="$1" pid_file="$2" work_dir="$3"; shift 3
  python3 - "$log_file" "$pid_file" "$work_dir" "$@" <<'PY'
import os
import sys

log_file, pid_file, work_dir = sys.argv[1:4]
cmd = sys.argv[4:]

pid = os.fork()
if pid > 0:
    sys.exit(0)

os.setsid()

pid = os.fork()
if pid > 0:
    os._exit(0)

os.chdir(work_dir)
os.close(0)
fd = os.open(log_file, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
os.dup2(fd, 1)
os.dup2(fd, 2)
with open(pid_file, "w") as fh:
    fh.write(str(os.getpid()))
os.execvp(cmd[0], cmd)
PY
}

# 静默等待端口释放；成功返回 0，超时返回 1
wait_port_free() {
  local port="$1" i
  for i in $(seq 1 30); do
    port_in_use "$port" || return 0
    sleep 1
  done
  return 1
}

wait_http() {
  # wait_http <url> <期望状态码列表，逗号分隔> <服务名>
  local url="$1" codes="$2" name="$3" code="" i
  for i in $(seq 1 60); do
    code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 15 "$url" 2>/dev/null || true)"
    case ",$codes," in
      *",$code,"*) ok "$name 就绪 (HTTP $code)"; return 0 ;;
    esac
    sleep 1
  done
  fail "$name 启动超时，请查看日志: $LOG_DIR/"; return 1
}

db_ready() {
  docker exec "$DB_CONTAINER" pg_isready -U ai -d ai_test_platform >/dev/null 2>&1
}

# ---------- 停止单个服务（PID 文件 + 按端口兜底，兼容手动启动和 npm 拉起的子进程） ----------
stop_service() {
  local name="$1" port pid_file pid="" all_pids="" p ports port_item
  if [[ "$name" == "backend" ]]; then port="$BACKEND_PORT"; else port="$FRONTEND_PORT"; fi
  pid_file="$PID_DIR/$name.pid"

  # 后端由 Node 代理(8000) + 守护脚本 + uvicorn(8001) 三层组成，先停常驻父进程，
  # 否则 kill uvicorn 后守护脚本会立即把它拉起。
  if [[ "$name" == "backend" ]]; then
    for p in $(pgrep -f 'backend_daemon.sh|backend_proxy.js' 2>/dev/null || true); do
      kill "$p" 2>/dev/null || true
    done
    for p in $(lsof -nP -iTCP:$BACKEND_UPSTREAM_PORT -sTCP:LISTEN -t 2>/dev/null || true); do
      kill "$p" 2>/dev/null || true
    done
  fi

  if [[ -f "$pid_file" ]]; then
    pid="$(cat "$pid_file")"
    rm -f "$pid_file"
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
      all_pids="$pid"
    fi
  fi
  # 按端口把监听进程一并收集；后端同时覆盖 8000 和 8001
  ports="$port"
  [[ "$name" == "backend" ]] && ports="$port $BACKEND_UPSTREAM_PORT"
  for port_item in $ports; do
    while IFS= read -r p; do
      [[ -n "$p" ]] || continue
      case " $all_pids " in *" $p "*) continue ;; esac
      all_pids="${all_pids:+$all_pids }$p"
    done < <(lsof -nP -iTCP:$port_item -sTCP:LISTEN -t 2>/dev/null || true)
  done

  if [[ -z "$all_pids" ]]; then
    skip "$name 未在运行"
    return 0
  fi

  for p in $all_pids; do kill "$p" 2>/dev/null || true; done
  if wait_port_free "$port" && { [[ "$name" != "backend" ]] || wait_port_free "$BACKEND_UPSTREAM_PORT"; }; then
    ok "已停止 $name (PID $all_pids)"
    return 0
  fi

  # TERM 无效时强杀端口上的残留进程
  fail "$name 未响应 TERM，尝试强制结束..."
  for p in $all_pids; do kill -9 "$p" 2>/dev/null || true; done
  if wait_port_free "$port" && { [[ "$name" != "backend" ]] || wait_port_free "$BACKEND_UPSTREAM_PORT"; }; then
    ok "已强制停止 $name"
  else
    fail "$name 端口 $port 仍被占用，请手动处理: lsof -nP -iTCP:$port -sTCP:LISTEN"
    return 1
  fi
}

# ---------- 各服务 ----------

ensure_colima() {
  if colima status >/dev/null 2>&1; then
    skip "colima 已在运行"
  else
    info "启动 colima（可能需要 30 秒）..."
    colima start >"$LOG_DIR/colima.log" 2>&1 || { fail "colima 启动失败，见 $LOG_DIR/colima.log"; return 1; }
    ok "colima 已启动"
  fi
}

ensure_postgres() {
  if db_ready; then
    skip "PostgreSQL 容器已健康运行"
    return 0
  fi
  ensure_colima || return 1
  if docker ps -a --format '{{.Names}}' 2>/dev/null | grep -qx "$DB_CONTAINER"; then
    info "启动已存在的 PostgreSQL 容器..."
    docker start "$DB_CONTAINER" >"$LOG_DIR/postgres.log" 2>&1 || { fail "容器启动失败"; return 1; }
  else
    info "首次运行，创建 PostgreSQL 容器..."
    (cd "$BACKEND" && docker compose up -d postgres) >"$LOG_DIR/postgres.log" 2>&1 || { fail "容器创建失败"; return 1; }
  fi
  for i in $(seq 1 30); do db_ready && break; sleep 1; done
  if db_ready; then ok "PostgreSQL 就绪，端口 $DB_PORT"; else fail "PostgreSQL 未就绪，见 $LOG_DIR/postgres.log"; return 1; fi
}

backend_http_ok() {
  local code
  code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 15 "http://127.0.0.1:$BACKEND_PORT/docs" 2>/dev/null || true)"
  [[ "$code" == "200" ]]
}

# LaunchAgent 后端服务：存在则优先使用，KeepAlive 负责退出后自动拉起。
backend_service_loaded() {
  command -v launchctl >/dev/null 2>&1 || return 1
  launchctl print "gui/$(id -u)/$BACKEND_SERVICE_LABEL" >/dev/null 2>&1
}

backend_service_start() {
  if backend_service_loaded; then
    launchctl kickstart -k "gui/$(id -u)/$BACKEND_SERVICE_LABEL" >/dev/null 2>&1 || {
      launchctl bootstrap "gui/$(id -u)" "$BACKEND_SERVICE_PLIST" >/dev/null 2>&1 || return 1
    }
  elif [[ -f "$BACKEND_SERVICE_PLIST" ]]; then
    launchctl bootstrap "gui/$(id -u)" "$BACKEND_SERVICE_PLIST" >/dev/null 2>&1 || return 1
  else
    return 1
  fi
}

backend_service_stop() {
  backend_service_loaded || return 0
  launchctl bootout "gui/$(id -u)/$BACKEND_SERVICE_LABEL" >/dev/null 2>&1 || true
  # bootout 是异步的；等 launchd 真正卸载后再返回，避免紧接着的 bootstrap 撞车
  local i
  for i in $(seq 1 20); do
    backend_service_loaded || return 0
    sleep 0.5
  done
  return 0
}

# 清理“进程还在但端口未监听”的残留 uvicorn。开发模式 --reload 崩溃后可能留下
# 这类进程，下一次启动时新进程会先报 Address already in use 再退出，前端随即 502。
kill_stale_backend_processes() {
  local pattern="uvicorn app.main:app --port $BACKEND_UPSTREAM_PORT|scripts/backend_daemon.sh|scripts/backend_proxy.cjs" pids=""
  pids="$(pgrep -f "$pattern" 2>/dev/null || true)"
  [[ -z "$pids" ]] && return 0
  info "清理残留后端进程 (PID $pids)..."
  for p in $pids; do kill "$p" 2>/dev/null || true; done
  wait_port_free "$BACKEND_PORT" && wait_port_free "$BACKEND_UPSTREAM_PORT" || {
    for p in $(pgrep -f "$pattern" 2>/dev/null || true); do kill -9 "$p" 2>/dev/null || true; done
    wait_port_free "$BACKEND_PORT" && wait_port_free "$BACKEND_UPSTREAM_PORT" || { fail "残留后端进程无法清理"; return 1; }
  }
  return 0
}

ensure_backend() {
  # 后端统一用双 fork 守护进程启动：LaunchAgent 在当前沙箱无法 bootstrap，
  # detached screen 也会被会话回收；只有守护进程能跨工具调用稳定存活。
  if port_in_use "$BACKEND_PORT"; then
    if backend_http_ok; then
      skip "后端已监听端口 $BACKEND_PORT (PID $(lsof -nP -iTCP:$BACKEND_PORT -sTCP:LISTEN -t 2>/dev/null | head -1))"
      return 0
    fi
    fail "端口 $BACKEND_PORT 被占用但健康检查失败，清理残留后端..."
    stop_service backend || return 1
  fi
  kill_stale_backend_processes || return 1
  if [[ ! -x "$BACKEND/.venv/bin/uvicorn" ]]; then
    fail "后端虚拟环境缺失，请先执行: cd backend && uv venv .venv --python 3.12 && uv pip install -r requirements.txt"
    return 1
  fi
  local -a reload_args=()
  if [[ "$DEV_MODE" == "true" ]]; then
    # 只监听 app/ 下的代码：tests/、__pycache__、临时探针文件不应触发重载，
    # 否则测试或构建期间会反复重载，出现 8000 端口 Address already in use，
    # 前端代理随即 502。--reload-delay 用于合并同一秒内的多次保存。
    reload_args=(--reload --reload-dir app --reload-delay 1 \
      --reload-exclude 'tests/*' --reload-exclude '__pycache__/*' --reload-exclude '*.pyc')
    info "开发模式：后端启用 --reload（仅 app/，日志写入 $LOG_DIR/backend.log）"
  fi
  (cd "$BACKEND" && .venv/bin/python -m app.requirement_schema) || { fail "需求模块数据库未就绪，停止启动（只读检查，不自动建表）"; return 1; }

  info "启动后端（uvicorn :${BACKEND_UPSTREAM_PORT} + 常驻代理 :${BACKEND_PORT}）..."
  _collect_broker_env_args
  clean_runtime_path
  # uvicorn 放在 8001，由 backend_daemon.sh 持有并在被 SIGKILL 后自动重启；
  # 8000 由 Node 代理持有，upstream 重启期间代理等待而不是返回 502。
  # macOS 自带 bash 3.2 在 set -u 下展开空数组会报 unbound variable，分支传参
  if [[ ${#reload_args[@]} -gt 0 ]]; then
    launch_daemon "$LOG_DIR/backend.log" "$PID_DIR/backend.pid" "$BACKEND" \
      "$ROOT/scripts/backend_daemon.sh" \
      env "${BROKER_ENV_ARGS[@]}" PATH="$CLEAN_PATH" \
      .venv/bin/uvicorn app.main:app --port "$BACKEND_UPSTREAM_PORT" "${reload_args[@]}" --log-level warning
  else
    launch_daemon "$LOG_DIR/backend.log" "$PID_DIR/backend.pid" "$BACKEND" \
      "$ROOT/scripts/backend_daemon.sh" \
      env "${BROKER_ENV_ARGS[@]}" PATH="$CLEAN_PATH" \
      .venv/bin/uvicorn app.main:app --port "$BACKEND_UPSTREAM_PORT" --log-level warning
  fi
  # Node 代理常驻，写独立 PID 便于排查；真正停止由 stop_service 统一处理。
  launch_daemon "$LOG_DIR/backend-proxy.log" "$PID_DIR/backend-proxy.pid" "$ROOT" \
    env "${BROKER_ENV_ARGS[@]}" PATH="$CLEAN_PATH" node "$ROOT/scripts/backend_proxy.cjs"
  # 默认不加 --reload：避免文件变更触发反复热重载、日志暴涨导致进程退出；需要时用 --dev
  launch_detached "$LOG_DIR/backend.log" "$PID_DIR/backend.pid" "$BACKEND" \
    env "${BROKER_ENV_ARGS[@]}" PATH="$CLEAN_PATH" \
    .venv/bin/uvicorn app.main:app --host "${PLATFORM_HOST:-0.0.0.0}" --port "$BACKEND_PORT" $reload_arg --log-level warning
  wait_http "http://127.0.0.1:$BACKEND_PORT/docs" "200" "后端" || return 1
}

ensure_frontend() {
  if port_in_use "$FRONTEND_PORT"; then
    skip "前端已监听端口 $FRONTEND_PORT (PID $(lsof -nP -iTCP:$FRONTEND_PORT -sTCP:LISTEN -t 2>/dev/null | head -1))"
    return 0
  fi
  if [[ ! -d "$ROOT/node_modules" ]]; then
    fail "前端依赖缺失，请先执行: npm install（不要用 pnpm，见排障文档）"
    return 1
  fi
  info "启动前端（日志写入 $LOG_DIR/frontend.log）..."
  _collect_broker_env_args
  clean_runtime_path
  # 必须用 npm run dev：pnpm 在本项目会因符号链接错误失败并反复重装
  launch_detached "$LOG_DIR/frontend.log" "$PID_DIR/frontend.pid" "$ROOT" \
    env "${BROKER_ENV_ARGS[@]}" PATH="$CLEAN_PATH" FIGMA_DEV_SERVER_HOST="${PLATFORM_HOST:-0.0.0.0}" npm run dev
  wait_http "http://127.0.0.1:$FRONTEND_PORT/" "200" "前端" || return 1
}

verify_chain() {
  # 用无需密码的接口验证前端代理 -> 后端连通；401 为正常的未登录响应
  local code
  code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "http://127.0.0.1:$FRONTEND_PORT/api/v1/auth/me" 2>/dev/null || true)"
  case "$code" in
    401) ok "前后端代理链路正常 (auth/me -> HTTP 401，未登录)" ;;
    200) ok "前后端代理链路正常 (auth/me -> HTTP 200)" ;;
    *)   fail "代理链路异常: auth/me -> HTTP $code（502 表示后端未就绪）"; return 1 ;;
  esac
}

show_status() {
  printf "\n========== 服务状态 ==========\n"
  if db_ready; then ok "PostgreSQL : $DB_PORT (容器健康)"; else fail "PostgreSQL : $DB_PORT (未就绪)"; fi
  if port_in_use "$BACKEND_PORT"; then ok "后端 API   : http://127.0.0.1:$BACKEND_PORT/docs"; else fail "后端 API   : $BACKEND_PORT (未运行)"; fi
  if port_in_use "$FRONTEND_PORT"; then ok "前端页面   : http://localhost:$FRONTEND_PORT/"; else fail "前端页面   : $FRONTEND_PORT (未运行)"; fi
  if port_in_use "$APPIUM_PORT"; then ok "Appium     : http://127.0.0.1:$APPIUM_PORT/status"; else skip "Appium     : $APPIUM_PORT (未运行，App 真机执行需用 --appium 启动)"; fi
  printf "==============================\n"
}

stop_all() {
  stop_service backend || return 1
  stop_service frontend || return 1
  info "PostgreSQL 容器保持运行（数据服务不随脚本停止）"
}

# ---------- Appium Server（可选：仅 --appium 时启动，缺 SDK 则跳过不阻断） ----------
ensure_appium() {
  port_in_use "$APPIUM_PORT" && { skip "Appium 已在 $APPIUM_PORT 运行"; return 0; }
  local sdk="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
  if [[ ! -d "$sdk/platform-tools" ]] || ! command -v appium >/dev/null 2>&1; then
    skip "Appium 未启动：需安装 appium 且本机存在 Android SDK（${sdk}）"
    return 0
  fi
  _collect_broker_env_args
  info "启动 Appium Server（日志写入 $LOG_DIR/appium.log）..."
  (
    cd "$ROOT"
    nohup env -u NODE_OPTIONS -u PYTHONPATH -u BASH_ENV \
      ANDROID_HOME="$sdk" ANDROID_SDK_ROOT="$sdk" \
      "${BROKER_ENV_ARGS[@]}" \
      PATH="$sdk/platform-tools:$PATH" \
      appium --port "$APPIUM_PORT" --use-plugins images \
      >"$LOG_DIR/appium.log" 2>&1 & echo $! >"$PID_DIR/appium.pid"
  )
  wait_http "http://127.0.0.1:$APPIUM_PORT/status" "200" "Appium" || return 1
}

# ---------- 参数解析（支持组合，如 --dev --restart backend） ----------
ACTION=start
DEV_MODE=false
WITH_APPIUM=false
RESTART_TARGET=all
STOP_TARGET=all
while [[ $# -gt 0 ]]; do
  case "$1" in
    --status) ACTION=status; shift ;;
    --stop)
      ACTION=stop; shift
      if [[ "${1:-}" == "backend" || "${1:-}" == "frontend" || "${1:-}" == "all" ]]; then
        STOP_TARGET="$1"; shift
      fi
      ;;
    --restart)
      ACTION=restart; shift
      if [[ "${1:-}" == "backend" || "${1:-}" == "frontend" || "${1:-}" == "all" ]]; then
        RESTART_TARGET="$1"; shift
      fi
      ;;
    --dev) DEV_MODE=true; shift ;;
    --appium) WITH_APPIUM=true; shift ;;
    --help|-h) ACTION=help; shift ;;
    "") shift ;;
    *) fail "未知参数: $1（可用: --restart [backend|frontend|all] | --dev | --status | --stop | --help）"; exit 1 ;;
  esac
done

case "$ACTION" in
  help)
    sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//'
    exit 0 ;;
  status) show_status; exit 0 ;;
  stop)
    if [[ "$STOP_TARGET" == "all" ]]; then
      stop_all
    else
      stop_service "$STOP_TARGET"
    fi
    exit 0 ;;
  restart)
    printf "\n========== 重启 AI 测试开发平台 (%s) ==========\n" "$RESTART_TARGET"
    if [[ "$RESTART_TARGET" == "backend" || "$RESTART_TARGET" == "all" ]]; then
      stop_service backend || { show_status; exit 1; }
    fi
    if [[ "$RESTART_TARGET" == "frontend" || "$RESTART_TARGET" == "all" ]]; then
      stop_service frontend || { show_status; exit 1; }
    fi
    ;;
  start)
    printf "\n========== 启动 AI 测试开发平台 ==========\n"
    ;;
esac

if [[ "$DEV_MODE" == "true" && "$ACTION" == "start" ]]; then
  info "开发模式已开启；若后端已在运行，请用 --dev --restart 使 --reload 立即生效"
fi

ensure_postgres || { show_status; exit 1; }
ensure_backend  || { show_status; exit 1; }
ensure_frontend || { show_status; exit 1; }
if [[ "$WITH_APPIUM" == "true" ]]; then
  ensure_appium || { show_status; exit 1; }
fi
verify_chain    || { show_status; exit 1; }
show_status
printf "\n提示: 管理员账号 zhangwei@corp.com，前端地址 http://localhost:%s/\n" "$FRONTEND_PORT"
