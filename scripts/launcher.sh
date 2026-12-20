#!/bin/bash
# Study Agent OS launcher: start/stop the backend (uvicorn) and frontend (vite) as managed process groups.
# Usage: launcher.sh start|stop|restart|status|open|url|app-name|app-icon|bundle-id|node-bin
# Works without a login shell (GUI apps get PATH=/usr/bin:/bin:/usr/sbin:/sbin). Compatible with macOS bash 3.2.
set -u

ROOT="$(cd "$(dirname "$0")/.." && pwd -P)"
LOGS="$ROOT/.runtime/logs"
BACKEND_URL="http://127.0.0.1:8000/health"
FRONTEND_PORT=5173
WAIT_S=20
export PATH="/usr/bin:/bin:/usr/sbin:/sbin"

fail() { echo "$*" >&2; exit 1; }

# npm is a `#!/usr/bin/env node` script, so node's bin dir must be on PATH. NODE_BIN overrides detection.
# Newest installed nvm node whose version starts with $1 (empty = any), as its bin dir.
newest_nvm() {
  local nvm="$HOME/.nvm/versions/node" v
  v="$(ls -d "$nvm/v$1"* 2>/dev/null | sed 's#.*/v##' | sort -t. -k1,1n -k2,2n -k3,3n | tail -1)"
  [ -n "$v" ] && [ -x "$nvm/v$v/bin/npm" ] && echo "$nvm/v$v/bin"
}

node_bin() {
  if [ -n "${NODE_BIN:-}" ] && [ -x "$NODE_BIN/npm" ]; then echo "$NODE_BIN"; return; fi
  local alias dir
  if [ -f "$HOME/.nvm/alias/default" ]; then
    alias="$(tr -d '[:space:]' < "$HOME/.nvm/alias/default")"
    case "$alias" in [0-9v]*) newest_nvm "${alias#v}" && return ;; esac
  fi
  newest_nvm "" && return
  for dir in /opt/homebrew/bin /usr/local/bin; do
    [ -x "$dir/npm" ] && { echo "$dir"; return; }
  done
  return 1
}

up_backend() { curl -fsS -m 2 -o /dev/null "$BACKEND_URL" 2>/dev/null; }
# The frontend listens only on this Mac's Tailscale address (so public Wi-Fi cannot reach it),
# or on 127.0.0.1 when Tailscale is off. TAILSCALE_CMD overrides the CLI path.
tailscale_ip() {
  local cli ip
  for cli in "${TAILSCALE_CMD:-}" /Applications/Tailscale.app/Contents/MacOS/Tailscale /opt/homebrew/bin/tailscale /usr/local/bin/tailscale; do
    [ -n "$cli" ] && [ -x "$cli" ] || continue
    ip="$("$cli" ip -4 2>/dev/null | head -1 | tr -d '[:space:]')"
    # Only an address this Mac actually holds right now: a stopped Tailscale may still report its last one.
    [ -n "$ip" ] && ifconfig 2>/dev/null | grep -q "inet $ip " && { echo "$ip"; return 0; }
  done
  return 1
}

# Host the running frontend was bound to (recorded at start), else the one it would bind to now.
frontend_host() {
  local h
  h="$(tr -cd '0-9.' 2>/dev/null < "$LOGS/frontend.host")"
  [ -n "$h" ] && { echo "$h"; return; }
  tailscale_ip || echo 127.0.0.1
}

frontend_url() { echo "http://$(frontend_host):$FRONTEND_PORT"; }

up_frontend() { curl -fsS -m 2 -o /dev/null "$(frontend_url)" 2>/dev/null; }

# Prints the pgid recorded for a managed service if that group is still alive.
managed_pgid() {
  local f="$LOGS/$1.pid" pgid
  [ -f "$f" ] || return 1
  pgid="$(tr -cd '0-9' < "$f")"
  [ -n "$pgid" ] && kill -0 -- "-$pgid" 2>/dev/null && { echo "$pgid"; return; }
  rm -f "$f"
  return 1
}

# Listener pids on a port whose working directory is inside this project (e.g. servers started from a terminal).
project_listeners() {
  local pid cwd
  for pid in $(lsof -t -nP -iTCP:"$1" -sTCP:LISTEN 2>/dev/null); do
    cwd="$(lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p')"
    case "$cwd" in "$ROOT"|"$ROOT"/*) echo "$pid" ;; esac
  done
}

foreign_listeners() {
  local port pid own
  for port in 8000 5173; do
    own=" $(project_listeners "$port" | tr '\n' ' ') "
    for pid in $(lsof -t -nP -iTCP:"$port" -sTCP:LISTEN 2>/dev/null); do
      case "$own" in *" $pid "*) ;; *) echo "$port:$pid" ;; esac
    done
  done
}

status() {
  local b f
  b=stopped; f=stopped
  if managed_pgid backend >/dev/null; then b=managed; elif up_backend || [ -n "$(project_listeners 8000)" ]; then b=external; fi
  if managed_pgid frontend >/dev/null; then f=managed; elif up_frontend || [ -n "$(project_listeners 5173)" ]; then f=external; fi
  if [ "$b" = stopped ] && [ "$f" = stopped ]; then echo stopped; else echo "running backend=$b frontend=$f"; fi
}

load_env() {
  local line key value
  [ -f "$ROOT/.env" ] || return 0
  while IFS= read -r line || [ -n "$line" ]; do
    case "$line" in ''|'#'*) continue ;; esac
    key="${line%%=*}"; value="${line#*=}"
    case "$key" in *[!A-Za-z0-9_]*|'') continue ;; esac
    # Trim surrounding whitespace first, as a shell would ignore it (a trailing space after a closing quote is common).
    value="${value#"${value%%[![:space:]]*}"}"; value="${value%"${value##*[![:space:]]}"}"
    case "$value" in \'*\') value="${value#\'}"; value="${value%\'}" ;; \"*\") value="${value#\"}"; value="${value%\"}" ;; esac
    export "$key=$value"
  done < "$ROOT/.env"
}

# Runs "$@" in the background as the leader of a new process group and records its pgid.
spawn() {
  local name="$1" dir="$2"; shift 2
  echo "===== $(date '+%Y-%m-%d %H:%M:%S') start $name =====" >> "$LOGS/$name.log"
  set -m
  (cd "$dir" && exec "$@") < /dev/null >> "$LOGS/$name.log" 2>&1 &
  set +m
  echo $! > "$LOGS/$name.pid"
}

kill_group() {
  local pgid="$1" i
  kill -TERM -- "-$pgid" 2>/dev/null || return 0
  for i in $(seq 1 40); do
    kill -0 -- "-$pgid" 2>/dev/null || return 0
    sleep 0.2
  done
  kill -KILL -- "-$pgid" 2>/dev/null
  sleep 0.2
}

stop() {
  local name pgid port pid
  for name in frontend backend; do
    if pgid="$(managed_pgid "$name")"; then kill_group "$pgid"; fi
    rm -f "$LOGS/$name.pid"
  done
  rm -f "$LOGS/frontend.host"
  # Servers started outside the app from this project folder are stopped too (their whole process group).
  for port in 5173 8000; do
    for pid in $(project_listeners "$port"); do
      pgid="$(ps -o pgid= -p "$pid" | tr -d ' ')"
      if [ -n "$pgid" ] && [ "$pgid" != "$(ps -o pgid= -p $$ | tr -d ' ')" ]; then kill_group "$pgid"; else kill -TERM "$pid" 2>/dev/null; fi
    done
  done
  [ "$(status)" = stopped ] || fail "서버를 완전히 종료하지 못했습니다: $(status)"
}

start() {
  local nb i b f foreign fhost want
  if [ "$(status)" != stopped ]; then
    # The frontend was bound while Tailscale was off, or Tailscale has since stopped or changed its address:
    # restart onto the address it would pick now. Already up on that address: nothing to do.
    # Half up for any other reason: refuse rather than start a second copy.
    want="$(tailscale_ip || echo 127.0.0.1)"
    if up_backend && [ "$want" != "$(frontend_host)" ]; then
      echo "프론트엔드 주소가 $(frontend_host)에서 $want(으)로 바뀌어 재시작합니다." >&2
      stop && start
      return
    fi
    up_backend && up_frontend && { echo "이미 실행 중입니다: $(status)"; return 0; }
    fail "일부만 실행 중입니다: $(status). 'launcher.sh restart'로 재시작하세요."
  fi
  foreign="$(foreign_listeners)"
  [ -z "$foreign" ] || fail "다른 프로그램이 포트를 사용 중입니다 (포트:PID) $foreign"
  nb="$(node_bin)" || fail "npm을 찾을 수 없습니다. NODE_BIN 환경변수로 node bin 폴더를 지정하세요."
  [ -x "$ROOT/.venv/bin/python" ] || fail "$ROOT/.venv/bin/python 이 없습니다."
  mkdir -p "$LOGS" && chmod 700 "$ROOT/.runtime" "$LOGS"
  ( load_env; spawn backend "$ROOT" "$ROOT/.venv/bin/python" entrypoint.py )
  rm -f "$LOGS/frontend.host"
  fhost="$(tailscale_ip)" || { fhost=127.0.0.1; echo "Tailscale이 꺼져 있어 127.0.0.1에만 엽니다." >&2; }
  echo "$fhost" > "$LOGS/frontend.host"
  ( export PATH="$nb:$PATH"; spawn frontend "$ROOT/frontend" "$nb/npm" run dev -- --host "$fhost" )
  b=0; f=0
  for i in $(seq 1 $((WAIT_S * 2))); do
    [ $b = 1 ] || { up_backend && b=1; }
    [ $f = 1 ] || { up_frontend && f=1; }
    [ $b = 1 ] && [ $f = 1 ] && { echo "started $(frontend_url)"; return 0; }
    sleep 0.5
  done
  local why=""
  [ $b = 1 ] || why="$why 백엔드(8000)"
  [ $f = 1 ] || why="$why 프론트엔드(5173)"
  stop 2>/dev/null
  fail "${WAIT_S}초 안에 응답하지 않아 종료했습니다:$why. 로그: $LOGS"
}

case "${1:-}" in
  start) start ;;
  stop) stop && echo stopped ;;
  restart) stop && start ;;
  status) status ;;
  open) open "$(frontend_url)" ;;
  url) frontend_url ;;
  app-name) load_env; printf '%s\n' "${APP_NAME:-Study Agent OS}" ;;
  app-icon) load_env; printf '%s\n' "${APP_ICON:-StudyAgent.icns}" ;;
  bundle-id) load_env; printf '%s\n' "${APP_BUNDLE_ID:-org.studyagent.desktop}" ;;
  node-bin) node_bin || fail "npm not found" ;;
  *) fail "usage: $0 start|stop|restart|status|open|url|app-name|app-icon|bundle-id|node-bin" ;;
esac
