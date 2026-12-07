#!/usr/bin/env python3
"""只读分析：从标的页 AUTO:SCREEN 块提取风格判定字段，输出分布与判定草案。

口径（对齐 stock-style-decision-tree 与 screen-rules.yaml）：
  - growth: 归母同比增速（景气维度）
  - pe_pct: PE 三年分位（估值维度）
  - pb_pct: PB 分位（位置维度）
  - peg:    PEG（估值维度，仅增速 >=5% 有效）

本脚本只读，不写任何文件。判定阈值集中在 STYLE_RULES，改口径改这里。
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "wiki/06-invest/02-assets"

# 判定阈值 —— 经验值，按行业估值中枢调整；两步都过才归类
STYLE_RULES = {
    # 价值型必须是「低估值 + 正的低速增长」。负增长 + 低 PE 是周期顶部的
    # 价值陷阱信号，不能自动归价值型 —— 单列为 value_trap 待人工判。
    "value": {"pe_pct_max": 30, "growth_max": 15, "growth_min": 0},
    "growth": {"growth_min": 25, "peg_max": 1.5},
    "loss": {"growth_floor": -30},  # 低于此增速视为亏损/周期底，PE 无意义
}


def parse_num(s):
    m = re.search(r"-?\d+(?:\.\d+)?", s or "")
    return float(m.group()) if m else None


def extract(path):
    text = path.read_text(encoding="utf-8", errors="ignore")
    block = ""
    m = re.search(r"<!-- AUTO:SCREEN:START.*?-->(.*?)<!-- AUTO:SCREEN:END -->", text, re.S)
    if m:
        block = m.group(1)
    out = {"code": path.stem.split("-")[0], "name": path.stem.split("-", 1)[-1],
           "growth": None, "pe_pct": None, "pb_pct": None, "peg": None, "grade": None}
    for line in block.splitlines():
        if "| 景气 |" in line:
            vals = re.findall(r"([+-]?\d+(?:\.\d+)?)%", line)
            if len(vals) >= 2:
                out["growth"] = float(vals[1])  # 归母同比（第二个百分比）
            elif vals:
                out["growth"] = float(vals[0])
        elif "| 估值 |" in line:
            p = re.search(r"PE3y分位\s*(\d+)%", line)
            if p:
                out["pe_pct"] = float(p.group(1))
            g = re.search(r"PEG\s*([\d.]+)", line)
            if g:
                out["peg"] = float(g.group(1))
        elif "| 位置 |" in line:
            p = re.search(r"PB分位\s*(\d+)%", line)
            if p:
                out["pb_pct"] = float(p.group(1))
        elif "合计" in line:
            g = re.search(r"(\d+)/10", line)
            if g:
                out["grade"] = int(g.group(1))
    return out


def classify(r):
    # 数据不足判定 —— 宁可不标，不臆测
    if r["growth"] is None or r["pe_pct"] is None:
        return "unrated", "缺增速或PE分位"
    v = STYLE_RULES["value"]
    g = STYLE_RULES["growth"]
    loss_floor = STYLE_RULES["loss"]["growth_floor"]
    # 亏损/周期底：大幅负增长，PE 失去意义，不能归任何风格
    if r["growth"] < loss_floor:
        return "unrated", f"亏损/周期底 增速{r['growth']:+.1f}%"
    # 成长型优先：高增速 + PEG 有效（PEG 缺失则单看增速，标低置信）
    if r["growth"] >= g["growth_min"]:
        if r["peg"] is not None and r["peg"] <= g["peg_max"]:
            return "growth", f"增速{r['growth']:+.1f}% PEG{r['peg']}"
        if r["peg"] is None:
            return "growth", f"增速{r['growth']:+.1f}% PEG缺失(低置信)"
    # 价值型：低估值分位 + 正的低速增长（排除负增长的价值陷阱）
    if (r["pe_pct"] <= v["pe_pct_max"]
            and v["growth_min"] <= r["growth"] <= v["growth_max"]):
        return "value", f"PE3y{r['pe_pct']:.0f}%分位 增速{r['growth']:+.1f}%"
    return "balanced", f"PE3y{r['pe_pct']:.0f}%分位 增速{r['growth']:+.1f}%"


def main():
    rows = []
    for p in sorted(ASSETS.glob("[0-9]*.md")):
        rows.append(extract(p))
    for r in rows:
        r["style"], r["reason"] = classify(r)

    print(f"总标的: {len(rows)}")
    from collections import Counter
    c = Counter(r["style"] for r in rows)
    for k in ("value", "balanced", "growth", "unrated"):
        print(f"  {k:9s}: {c[k]}")
    print("\n=== 数据完整性 ===")
    for f in ("growth", "pe_pct", "pb_pct", "peg"):
        print(f"  {f:8s}: {sum(1 for r in rows if r[f] is not None)}/{len(rows)}")

    print("\n=== 判定明细 (代码 名称 风格 增速 PE分位 PEG 依据) ===")
    for r in rows:
        print(f"{r['code']} {r['name'][:8]:8s} {r['style']:9s} "
              f"g={str(r['growth']):>7s} pe={str(r['pe_pct']):>5s} "
              f"peg={str(r['peg']):>5s} | {r['reason']}")

    if "--json" in sys.argv:
        import json
        print("\n=== JSON ===")
        print(json.dumps(rows, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
