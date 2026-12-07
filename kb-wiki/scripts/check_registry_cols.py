#!/usr/bin/env python3
"""source-registry.md 表格列数体检（REGISTRY-COLS-001，2026-12-06）。

🚨 要解决的问题：**渲染时静默丢列**。
GFM/Obsidian 渲染表格时，某行的单元格数 **多于** 表头列数 ⇒ 超出部分被直接丢弃
（内容不是被截断显示，而是根本不存在）；少于表头 ⇒ 补空单元格，内容不丢。

本登记表历史上漂成三套 schema（§二 外部来源 7 栏 / §五 建模留痕 6+1 栏 / 早期 5 栏简版），
真正的缺陷只有两类：
  ① 单元格内的裸 `|`（数学式 `|r|`、`near12|009`、①②③④ 步骤分隔）被当成列分隔符 ⇒ 行被切碎；
  ② 段内出现比表头更宽的行。
两者都会让后半段内容在页面上消失。修法是写成 `\\|`，**不是删内容**。

判据：
  E1 某行未转义竖线数 > 所在块表头列数        ⇒ 丢列风险（硬失败）
  E2 出现列数 = 1 的行（说明整行被切碎到只剩 1 格）  ⇒ 硬失败
  E3 表格块与上一行之间没有空行（Obsidian 不识别为表格） ⇒ 警告
  I1 某行列数 < 表头列数（尾部空单元格，内容不丢）      ⇒ 仅提示

用法：
  python3 scripts/check_registry_cols.py            # 默认查 source-registry.md
  python3 scripts/check_registry_cols.py path.md
退出码：E1/E2 命中 ⇒ 1；仅警告/提示 ⇒ 0。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
DEFAULT = BASE / "wiki/06-invest/04-meta/source-registry.md"

PIPE = re.compile(r"(?<!\\)\|")          # 未转义竖线
SEP = re.compile(r"^\|[\s:\-\|]+\|$")    # 分隔行 |---|:--:|
FENCE = re.compile(r"^\s*```")


def cells(row: str) -> list[str]:
    t = row.strip()
    if t.startswith("|"):
        t = t[1:]
    if t.endswith("|") and not t.endswith("\\|"):
        t = t[:-1]
    return [c.strip() for c in PIPE.split(t)]


def scan(path: Path) -> tuple[list[str], list[str], list[str]]:
    err, warn, info = [], [], []
    lines = path.read_text(encoding="utf-8").split("\n")
    in_fence = False
    cur: dict | None = None
    blocks: list[dict] = []

    for no, raw in enumerate(lines, 1):
        if FENCE.match(raw):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        s = raw.strip()
        if s.startswith("|"):
            if cur is None:
                cur = {"start": no, "width": None, "rows": [], "prev_blank": None}
                # 记录块前一行是否空行
                cur["prev_blank"] = (no == 1) or (lines[no - 2].strip() == "")
            if SEP.match(s):
                continue
            n = len(cells(s))
            if cur["width"] is None:
                cur["width"] = n          # 表头行（块内第一行）
                cur["header_no"] = no
            else:
                cur["rows"].append((no, n, s))
        else:
            if cur is not None:
                blocks.append(cur)
                cur = None
    if cur is not None:
        blocks.append(cur)

    for b in blocks:
        w = b["width"]
        if not b["prev_blank"]:
            warn.append(f"W1 L{b['start']} 表格块与上一行之间无空行（Obsidian 可能不识别为表格）")
        if w is None or w < 2:
            err.append(f"E2 L{b['start']} 表头只有 {w} 列，疑似整块被切碎")
            continue
        for no, n, s in b["rows"]:
            if n > w:
                err.append(f"E1 L{no} 列数 {n} > 表头 {w}（表头在 L{b['header_no']}）"
                           f" ⇒ 渲染丢 {n - w} 列 | {s[:60]}")
            elif n == 1:
                err.append(f"E2 L{no} 列数 1 ⇒ 整行被切碎 | {s[:60]}")
            elif n < w:
                info.append(f"I1 L{no} 列数 {n} < 表头 {w}（尾部空单元格，内容不丢）")
    return err, warn, info


def main() -> int:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT
    err, warn, info = scan(path)
    print(f"体检 {path}")
    print(f"  E1/E2 硬失败 {len(err)} | W1 警告 {len(warn)} | I1 提示 {len(info)}")
    for e in err:
        print("  ❌", e)
    for w in warn:
        print("  ⚠", w)
    if info and "-v" in sys.argv:
        for i in info:
            print("  ·", i)
    elif info:
        print(f"  （I1 明细加 -v 查看；均为尾部空单元格，不影响内容完整性）")
    ok = not err
    print("⇒ ✅ 通过（无丢列风险）" if ok else "⇒ ❌ 失败（存在丢列风险，修法=单元格内竖线写 \\|）")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
