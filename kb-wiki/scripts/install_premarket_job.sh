#!/bin/bash
# =============================================================================
# 安装/卸载「万华化学盘前链路」的 launchd 任务（macOS），默认每个交易日 08:20
# =============================================================================
# 与现有 install_daily_job.sh（08:35 / 16:15 资料库刷新）**互不覆盖**：
#   本脚本用独立 label com.mozw.kbwiki.premarket，只跑 run_premarket.py（抓 → 算 → 落盘）。
#   08:20 早于 08:35，先出结论再刷全库；节假日不需要特殊处理——脚本内 holiday_status
#   会标注休市/节前/节后窗口，公告与海外消息照抓（节假日消息反而更重要）。
#
# 为什么用 launchd：同现有约定（休眠后唤醒补跑），且沙盒内 launchctl 会被拒，
#   故本脚本负责生成 plist + 尝试装载；失败时用 enable_premarket_job.command 双击补装。
#
# 用法
#   bash scripts/install_premarket_job.sh                    # 安装（08:20）
#   bash scripts/install_premarket_job.sh --times 08:20      # 自定义时间
#   bash scripts/install_premarket_job.sh --status           # 看状态
#   bash scripts/install_premarket_job.sh --uninstall        # 卸载
#   bash scripts/install_premarket_job.sh --dry-run          # 只自检不安装
# =============================================================================
set -euo pipefail

LABEL="com.mozw.kbwiki.premarket"
KB="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
DOMAIN="gui/$(id -u)"
TIMES="08:20"
ACTION="install"
PY_OVERRIDE=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --times)     TIMES="$2"; shift 2 ;;
    --python)    PY_OVERRIDE="$2"; shift 2 ;;
    --status)    ACTION="status"; shift ;;
    --uninstall) ACTION="uninstall"; shift ;;
    --dry-run)   ACTION="dryrun"; shift ;;
    -h|--help)   sed -n '2,26p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "未知参数：$1（用 --help）" >&2; exit 2 ;;
  esac
done

mkdir -p "$KB/log"

if [[ "$ACTION" == "status" ]]; then
  if launchctl print "$DOMAIN/$LABEL" >/dev/null 2>&1; then
    launchctl print "$DOMAIN/$LABEL" | grep -E "state|program|runs =|last exit" || true
    echo "plist: $PLIST"
  else
    echo "未装载：$LABEL"
  fi
  exit 0
fi

if [[ "$ACTION" == "uninstall" ]]; then
  launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
  rm -f "$PLIST"
  echo "已卸载 $LABEL（log/ 历史保留）"
  exit 0
fi

pick_python() {
  local c
  for c in ${PY_OVERRIDE:-} ${KB_PYTHON:-} \
           /usr/bin/python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 \
           "$(command -v python3 || true)"; do
    [[ -n "$c" && -x "$c" ]] || continue
    echo "$c"; return 0
  done
  return 1
}
PY="$(pick_python)" || { echo "找不到 python3" >&2; exit 1; }
echo "解释器: $PY"

echo "自检 run_premarket.py --skip-fetch（不联网，只重算结论）..."
if ! ( cd "$KB" && "$PY" scripts/run_premarket.py --skip-fetch >/dev/null 2>&1 ); then
  echo "自检失败：cd $KB && $PY scripts/run_premarket.py --skip-fetch" >&2
  exit 1
fi
echo "自检通过"

if [[ "$ACTION" == "dryrun" ]]; then
  echo "[dry-run] 自检完成，未生成 plist、未装载"
  exit 0
fi

{
  echo '<?xml version="1.0" encoding="UTF-8"?>'
  echo '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">'
  echo '<plist version="1.0"><dict>'
  echo "  <key>Label</key><string>$LABEL</string>"
  echo '  <key>ProgramArguments</key><array>'
  echo "    <string>$PY</string>"
  echo "    <string>$KB/scripts/run_premarket.py</string>"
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
  echo "  <key>StandardOutPath</key><string>$KB/log/premarket.out.log</string>"
  echo "  <key>StandardErrorPath</key><string>$KB/log/premarket.err.log</string>"
  echo '  <key>ProcessType</key><string>Background</string>'
  echo '  <key>LowPriorityIO</key><true/>'
  echo '</dict></plist>'
} > "$PLIST"

plutil -lint "$PLIST" >/dev/null || { echo "plist 格式非法：$PLIST" >&2; exit 1; }
launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
if ! launchctl bootstrap "$DOMAIN" "$PLIST" 2>/dev/null; then
  if ! launchctl load -w "$PLIST" 2>/dev/null; then
    echo "plist 已生成：$PLIST" >&2
    echo "当前会话无法装载（沙盒）。请在本机终端执行：" >&2
    echo "  launchctl bootstrap $DOMAIN $PLIST" >&2
    exit 3
  fi
fi
launchctl enable "$DOMAIN/$LABEL" 2>/dev/null || true
if ! launchctl print "$DOMAIN/$LABEL" >/dev/null 2>&1; then
  echo "⚠️  plist 已生成但未装载：$PLIST" >&2
  echo "   A. 双击 $KB/scripts/enable_premarket_job.command" >&2
  echo "   B. launchctl bootstrap $DOMAIN $PLIST" >&2
  echo "   验证：bash scripts/install_premarket_job.sh --status" >&2
  exit 3
fi

echo
echo "已安装：$LABEL"
echo "  触发时间: ${TIMES}（每天；脚本内标注休市/节前/节后窗口）"
echo "  工作目录: $KB"
echo "  日志: $KB/log/premarket.out.log / premarket.err.log"
echo "  立即试跑: launchctl kickstart -k $DOMAIN/$LABEL"
echo "  查看状态: bash scripts/install_premarket_job.sh --status"
