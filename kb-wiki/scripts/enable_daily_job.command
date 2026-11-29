#!/bin/bash
# =============================================================================
# 双击装载定时刷新任务（macOS）
# =============================================================================
# 为什么需要这个文件：
#   WorkBuddy / 自动化会话跑在应用沙盒里，`launchctl bootstrap` 与 `crontab`
#   都会被系统拒（"Bootstrap failed: 5: Input/output error" / "operation not
#   permitted"），这一点已用最小 plist 复现过 —— 不是 plist 写错。
#   所以最后一步必须由**非沙盒进程**做：双击本文件（在 Terminal 里跑）即可。
#
# 用法：在 Finder 里双击本文件；或终端执行 bash scripts/enable_daily_job.command
# 卸载：bash scripts/install_daily_job.sh --uninstall
# =============================================================================
set -uo pipefail

KB="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LABEL="com.mozw.kbwiki.refresh"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
DOMAIN="gui/$(id -u)"

cd "$KB" || exit 1
echo "=============================================================="
echo " 资料库每日刷新 · 装载 launchd 任务"
echo " 仓库: $KB"
echo "=============================================================="
echo

# 1) plist 不在就先让 installer 生成（installer 只生成 + 尝试装载，沙盒下装载会失败但文件会留）
if [[ ! -f "$PLIST" ]]; then
  echo "未找到 plist，先生成 ..."
  bash scripts/install_daily_job.sh || true
  echo
fi

if [[ ! -f "$PLIST" ]]; then
  echo "✗ 生成 plist 失败，请先跑：bash scripts/install_daily_job.sh"
  echo; read -r -p "按回车关闭窗口 ..." _; exit 1
fi

# 2) 装载（先卸旧的，避免 EEXIST）
launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null
if ! launchctl bootstrap "$DOMAIN" "$PLIST"; then
  echo
  echo "✗ 装载失败。常见原因："
  echo "   · plist 里的解释器路径已不存在（换过 python 环境）→ 重跑 install_daily_job.sh"
  echo "   · 该 label 被 disable 过 → launchctl enable $DOMAIN/$LABEL 后重试"
  echo; read -r -p "按回车关闭窗口 ..." _; exit 2
fi

# 3) 验证：必须真的出现在域里才算成功（`load -w` 会假成功）
if launchctl print "$DOMAIN/$LABEL" >/dev/null 2>&1; then
  echo "✓ 已装载：$LABEL"
  echo
  launchctl print "$DOMAIN/$LABEL" | grep -E "state|program =|runs =|last exit" | sed 's/^/  /'
  echo
  echo "  触发时间：每天 08:35、16:15"
  echo "  下次开机/登录后自动恢复（LaunchAgents 会在登录时自动加载）"
  echo
  read -r -p "现在立刻试跑一次？[y/N] " ans
  if [[ "$ans" == "y" || "$ans" == "Y" ]]; then
    launchctl kickstart -k "$DOMAIN/$LABEL"
    sleep 3
    echo "已触发。看日志：tail -f $KB/log/daily-refresh-$(date +%Y%m%d).log"
  fi
else
  echo "✗ 装载命令返回成功但服务不在域里（假成功），请检查 $PLIST"
  echo; read -r -p "按回车关闭窗口 ..." _; exit 3
fi

echo
read -r -p "按回车关闭窗口 ..." _
