#!/bin/bash
# =============================================================================
# 双击装载「万华盘前链路」launchd 任务（macOS，非沙盒进程）
# =============================================================================
# 与现有的 enable_daily_job.command 同理：WorkBuddy 会话跑在沙盒里，launchctl
# bootstrap 会被拒（Bootstrap failed: 5），最后一步必须由本机 Terminal 进程做。
# 用法：Finder 双击本文件；或终端 bash scripts/enable_premarket_job.command
# =============================================================================
set -uo pipefail

KB="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LABEL="com.mozw.kbwiki.premarket"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
DOMAIN="gui/$(id -u)"

cd "$KB" || exit 1
echo "=============================================================="
echo " 万华化学盘前链路 · 装载 launchd 任务"
echo " 仓库: $KB"
echo "=============================================================="
echo

if [[ ! -f "$PLIST" ]]; then
  echo "未找到 plist，先生成 ..."
  bash scripts/install_premarket_job.sh || true
  echo
fi
if [[ ! -f "$PLIST" ]]; then
  echo "✗ 生成 plist 失败，先跑：bash scripts/install_premarket_job.sh"
  echo; read -r -p "按回车关闭窗口 ..." _; exit 1
fi

launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null
if ! launchctl bootstrap "$DOMAIN" "$PLIST"; then
  echo "✗ 装载失败。检查 plist 里的 python 路径是否存在：bash scripts/install_premarket_job.sh --python /usr/bin/python3"
  echo; read -r -p "按回车关闭窗口 ..." _; exit 2
fi

if launchctl print "$DOMAIN/$LABEL" >/dev/null 2>&1; then
  echo "✓ 已装载：$LABEL"
  launchctl print "$DOMAIN/$LABEL" | grep -E "state|program =|runs =|last exit" | sed 's/^/  /'
  echo
  echo "  触发时间：每天 08:20（节假日由脚本内窗口提示处理）"
  echo "  验证：bash scripts/install_premarket_job.sh --status"
  echo
  read -r -p "现在立刻试跑一次？[y/N] " ans
  if [[ "$ans" == "y" || "$ans" == "Y" ]]; then
    launchctl kickstart -k "$DOMAIN/$LABEL"
    sleep 3
    echo "已触发。日志：tail -f $KB/log/premarket.out.log"
  fi
else
  echo "✗ 装载命令返回成功但服务不在域里（假成功），检查 $PLIST"
fi
echo
read -r -p "按回车关闭窗口 ..." _
