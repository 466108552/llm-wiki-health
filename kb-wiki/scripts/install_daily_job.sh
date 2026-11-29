#!/bin/bash
# =============================================================================
# 安装/卸载「每天定时刷新资料库」的 launchd 任务（macOS）
# =============================================================================
# 为什么用 launchd 而不是 cron：
#   macOS 已弃用 cron（休眠错过的任务不会补跑）；launchd 的 StartCalendarInterval
#   在机器休眠后会于唤醒时补跑一次，正好适合「收盘后刷数据」这种错过就得补的场景。
#
# 用法
#   bash scripts/install_daily_job.sh                 # 安装（默认 08:35 + 16:15）
#   bash scripts/install_daily_job.sh --times 16:20   # 自定义时间，逗号分隔
#   bash scripts/install_daily_job.sh --status        # 看是否已装载、下次触发时间
#   bash scripts/install_daily_job.sh --uninstall     # 卸载
#   bash scripts/install_daily_job.sh --python /opt/homebrew/bin/python3
#
# 注意
#   1. 只写 ~/Library/LaunchAgents/ 与 kb-wiki/log/，不动系统目录；
#   2. 解释器必须能 import yaml + requests（脚本会自检，不满足直接报错，不静默降级）；
#   3. 换路径/换时间重跑本脚本即可，会先 unload 旧的再装新的。
# =============================================================================
set -euo pipefail

LABEL="com.mozw.kbwiki.refresh"
KB="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
DOMAIN="gui/$(id -u)"
TIMES="08:35,16:15"
PY_OVERRIDE=""
ACTION="install"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --times)     TIMES="$2"; shift 2 ;;
    --python)    PY_OVERRIDE="$2"; shift 2 ;;
    --status)    ACTION="status"; shift ;;
    --uninstall) ACTION="uninstall"; shift ;;
    -h|--help)   sed -n '2,22p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "未知参数：$1（用 --help）" >&2; exit 2 ;;
  esac
done

mkdir -p "$KB/log"

if [[ "$ACTION" == "status" ]]; then
  if launchctl print "$DOMAIN/$LABEL" >/dev/null 2>&1; then
    launchctl print "$DOMAIN/$LABEL" | grep -E "state|program|runs =|last exit" || true
    echo "plist: $PLIST"
    echo "日志:  $KB/log/launchd.out.log"
  else
    echo "未装载：$LABEL"
  fi
  exit 0
fi

if [[ "$ACTION" == "uninstall" ]]; then
  launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
  rm -f "$PLIST"
  echo "已卸载 $LABEL（log/ 里的历史日志保留）"
  exit 0
fi

# ---- 挑解释器：必须能 import yaml + requests ----
pick_python() {
  local c
  # 顺序刻意把系统 python 放前：command -v python3 常指向版本化路径
  # （如 ~/.workbuddy/binaries/python/versions/3.x/bin/python3），升级后路径就变，
  # launchd 里写死的绝对路径会静默失效。系统 python 路径稳定，优先。
  for c in ${PY_OVERRIDE:-} ${KB_PYTHON:-} \
           /usr/bin/python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 \
           "$(command -v python3 || true)"; do
    [[ -n "$c" && -x "$c" ]] || continue
    if "$c" -c "import yaml, requests" >/dev/null 2>&1; then
      echo "$c"; return 0
    fi
  done
  return 1
}
PY="$(pick_python)" || {
  echo "找不到同时具备 yaml 与 requests 的 python3。" >&2
  echo "先装依赖（例：python3 -m pip install pyyaml requests），或用 --python 指定。" >&2
  exit 1
}
echo "解释器: $PY ($("$PY" -c 'import sys;print(sys.version.split()[0])'))"
case "$PY" in
  *".workbuddy"*|*"/versions/"*) echo "⚠️  该解释器路径带版本号，升级后可能失效；建议加 --python /usr/bin/python3 固定" ;;
esac

# ---- 自检：脚本能跑通 --dry-run 才装，避免装个每天静默失败的任务 ----
echo "自检 --dry-run ..."
if ! ( cd "$KB" && "$PY" scripts/daily_refresh.py --dry-run >/dev/null 2>&1 ); then
  echo "自检失败：手动跑一次看报错 → cd $KB && $PY scripts/daily_refresh.py --dry-run" >&2
  exit 1
fi
echo "自检通过"

# ---- 生成 plist ----
{
  echo '<?xml version="1.0" encoding="UTF-8"?>'
  echo '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">'
  echo '<plist version="1.0"><dict>'
  echo "  <key>Label</key><string>$LABEL</string>"
  echo '  <key>ProgramArguments</key><array>'
  echo "    <string>$PY</string>"
  echo "    <string>$KB/scripts/daily_refresh.py</string>"
  echo '  </array>'
  echo "  <key>WorkingDirectory</key><string>$KB</string>"
  echo '  <key>StartCalendarInterval</key><array>'
  IFS=',' read -ra ARR <<< "$TIMES"
  for t in "${ARR[@]}"; do
    h="${t%%:*}"; m="${t##*:}"
    echo "    <dict><key>Hour</key><integer>$((10#$h))</integer><key>Minute</key><integer>$((10#$m))</integer></dict>"
  done
  echo '  </array>'
  echo '  <key>RunAtLoad</key><false/>'
  echo '  <key>EnvironmentVariables</key><dict>'
  echo '    <key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>'
  echo '    <key>LANG</key><string>zh_CN.UTF-8</string>'
  echo '    <key>PYTHONIOENCODING</key><string>utf-8</string>'
  echo '    <key>PYTHONUNBUFFERED</key><string>1</string>'
  echo '  </dict>'
  echo "  <key>StandardOutPath</key><string>$KB/log/launchd.out.log</string>"
  echo "  <key>StandardErrorPath</key><string>$KB/log/launchd.err.log</string>"
  echo '  <key>ProcessType</key><string>Background</string>'
  echo '  <key>LowPriorityIO</key><true/>'
  echo '</dict></plist>'
} > "$PLIST"

plutil -lint "$PLIST" >/dev/null || { echo "plist 格式非法：$PLIST" >&2; exit 1; }

launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
# bootstrap 在非 GUI 会话（ssh / 沙盒）里会报 "Bootstrap failed: 5: Input/output error"，
# 退到老的 load -w 再试一次，仍失败就明确告诉人在本机终端里跑哪条命令。
if ! launchctl bootstrap "$DOMAIN" "$PLIST" 2>/dev/null; then
  if ! launchctl load -w "$PLIST" 2>/dev/null; then
    echo "plist 已生成：$PLIST" >&2
    echo "但当前会话无法装载（非 GUI 会话/沙盒）。请在本机终端执行：" >&2
    echo "  launchctl bootstrap $DOMAIN $PLIST" >&2
    echo "或直接双击登录后在「系统设置 → 通用 → 登录项」里确认。" >&2
    exit 3
  fi
fi
launchctl enable "$DOMAIN/$LABEL" 2>/dev/null || true

# 装载后必须验证：`launchctl load -w` 在非 GUI 会话里会「成功返回但什么也没装」，
# 不校验就会得到一句骗人的「已安装」。
if ! launchctl print "$DOMAIN/$LABEL" >/dev/null 2>&1; then
  echo
  echo "⚠️  plist 已生成但**未装载进 launchd**：$PLIST" >&2
  echo "    当前会话被应用沙盒拦住（launchctl / crontab 都被拒，与 plist 内容无关）。三选一：" >&2
  echo "      A. 双击   $KB/scripts/enable_daily_job.command" >&2
  echo "      B. 终端   launchctl bootstrap $DOMAIN \"$PLIST\"" >&2
  echo "      C. 不管它 下次登录/重启时 LaunchAgents 会自动加载" >&2
  echo "    装完验证：bash scripts/install_daily_job.sh --status" >&2
  exit 3
fi

echo
echo "已安装：$LABEL"
echo "  触发时间: ${TIMES}（每天）"
echo "  工作目录: $KB"
echo "  命令日志: $KB/log/daily-refresh-YYYY-MM-DD.log"
echo "  launchd: $KB/log/launchd.out.log / launchd.err.log"
echo
echo "立即试跑一次: launchctl kickstart -k $DOMAIN/$LABEL"
echo "查看状态:     bash scripts/install_daily_job.sh --status"
echo "卸载:         bash scripts/install_daily_job.sh --uninstall"
