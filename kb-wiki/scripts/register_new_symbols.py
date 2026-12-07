#!/usr/bin/env python3
"""把机器定档的 10 只候选幂等注册进 build_600406_report.py 的 NAMES + MAIN_CFG。

🚨 纪律：
  - 只在末尾追加，不改任何现有档位（600406/309/369/273/000001/399001 逐字节不变）
  - expect 来自 {sym}-picked-config.json（网格同源 B.simulate 复算）
  - label 自带「机器定档·非用户指定」与低收益档的警示
  - 幂等：已注册的代码跳过

用法：python3 scripts/register_new_symbols.py [--dry-run]
非买卖建议 R1/R5/R6。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
META = BASE / "wiki/06-invest/04-meta/price-model"
TARGET = BASE / "scripts/build_600406_report.py"

CODES = ["000333", "000400", "002594", "300007", "300433",
         "300760", "688019", "688981", "002648", "000792"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    src = TARGET.read_text(encoding="utf-8")
    lines = src.split("\n")

    # 1) NAMES 行（第 20-21 行，字典跨两行）——定位含 399001 的那行末尾追加
    names_line_i = next(i for i, l in enumerate(lines) if '"399001": "深证成指"' in l and l.strip().endswith("}"))
    names_line = lines[names_line_i]
    assert names_line.rstrip().endswith("}"), names_line
    add_names = [c for c in CODES if f'"{c}":' not in names_line]
    if add_names:
        # 在最后一个 } 前插入
        pos = names_line.rfind("}")
        seg = ", ".join(f'"{c}": "{json.loads((META / f"{c}-picked-config.json").read_text(encoding="utf-8"))["name"]}"'
                        for c in add_names)
        names_line = names_line[:pos] + (", " if names_line[:pos].rstrip().endswith('"') else "") + seg + names_line[pos:]
        lines[names_line_i] = names_line
        print(f"NAMES 追加: {add_names}")

    # 2) MAIN_CFG 末尾：用 002273 档的 expect_calmar 行做精确锚点，在其后插入
    cfg_end_i = next(i for i in range(names_line_i + 1, len(lines))
                     if '"expect": (44, 574.14)' in lines[i])
    insert_i = cfg_end_i + 1

    insert = []
    existing = "\n".join(lines)
    for c in CODES:
        if f'"{c}": {{"near"' in existing:
            print(f"MAIN_CFG 已注册，跳过: {c}")
            continue
        d = json.loads((META / f"{c}-picked-config.json").read_text(encoding="utf-8"))
        m = d["main_cfg"]
        n, ret = m["expect"]
        low = "（⚠ 收益近零，仅结构参考）" if ret < 10 else ""
        label = f"{m['label']}（机器定档·非用户指定）{low}"
        insert.append(
            f'    "{c}": {{"near": {m["near"]}, "exit": "{m["exit"]}", '
            f'"pair": ({m["pair"][0]}, {m["pair"][1]}), "entry": "{m["entry"]}", '
            f'"label": "{label}", '
            f'"expect": ({n}, {ret:.2f}), "expect_mdd": {m["expect_mdd"]:.2f}, '
            f'"expect_calmar": {m["expect_calmar"]:.2f}}},  # {d["disclosure"][:90]}'
        )
    if insert:
        lines[insert_i:insert_i] = insert
        print(f"MAIN_CFG 追加 {len(insert)} 档")

    out = "\n".join(lines)
    if args.dry_run:
        print("=== dry-run，前 22 行 ===")
        print("\n".join(out.split("\n")[:22]))
        return
    TARGET.write_text(out, encoding="utf-8")
    print(f"written {TARGET}")


if __name__ == "__main__":
    main()
