#!/usr/bin/env python3
"""开盘位置 → 缺口回补 → 全天收盘 的实证分布（OPENFILL-001）。

用途：给「九法开盘用首根 5min 推算全天」提供**本标的自己的**样本依据。
判据全部事先写死在本文件头，不做事后挑参：

  · 基准收红率 = 全样本 close>prev_close 的比例（**必须并列**，否则「开高后收红 64.5%」
    会被误读成信号，实际基准已有 ~50%）
  · 缺口回补 = 当日 low ≤ 前收（开高时）/ 当日 high ≥ 前收（开低时）
  · 分支统计 = 补口之后的全天 close vs prev_close 分布

🚨 已知局限（不许外推）：
  · 单标的历史（600309 2010-01-04 起 3970 根）＝ 单标的样本，禁跨标的搬数字
  · 「开高」只用到日线的 open，**不含首根 5min 方向与首根量能** ⇒ 它验证的是
    「缺口补不补」，不是九法三要素的完整推演；m5 层仅 30 个交易日，无法做首根统计
  · 描述性，不产指令（R5/R6）

用法：
  python3 scripts/probe_open_fill.py                 # 默认 600309
  python3 scripts/probe_open_fill.py 600309 600406   # 多标的
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

KB = Path(__file__).resolve().parents[1]
META = KB / "wiki" / "06-invest" / "04-meta"
PM = META / "price-model"
OUT = META / "open-fill"

GAP_OPEN, GAP_FLAT = 0.3, 0.1   # |gap|≥0.3% 开高/开低；<0.3% 开平（= build_qiankun_signals 同口径）
DIR_DEAD = 0.1                  # |chg|<0.1% 记十字（同口径）

SYMS = sys.argv[1:] or ["600309"]


def load_rows(code: str):
    for kind in ("raw", "qfq"):
        p = PM / f"{code}-daily-2010-{kind}.json"
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))["rows"], kind
    return None, None


def tag_gap(g: float) -> str:
    if abs(g) < GAP_OPEN:
        return "开平"
    return "开高" if g > 0 else "开低"


def split_day(d: float) -> str:
    return "收红" if d > DIR_DEAD else ("收黑" if d < -DIR_DEAD else "收十字")


def probe(code: str) -> dict | None:
    rows, kind = load_rows(code)
    if not rows or len(rows) < 100:
        return None
    n = len(rows)
    red_all = sum(1 for i in range(1, n) if rows[i]["close"] > rows[i - 1]["close"])
    out = {
        "code": code, "source": f"{code}-daily-2010-{kind}.json",
        "span": f"{rows[0]['date']}~{rows[-1]['date']}", "n_days": n - 1,
        "base_red_pct": round(red_all / (n - 1) * 100, 1),
        "by_gap": {},
    }
    bucket: dict[str, list] = {}
    for i in range(1, n):
        r, p = rows[i], rows[i - 1]
        if not p.get("close") or not r.get("open"):
            continue
        g = (r["open"] / p["close"] - 1) * 100
        bucket.setdefault(tag_gap(g), []).append((r, p))

    for tag in ("开高", "开平", "开低"):
        items = bucket.get(tag) or []
        if not items:
            continue
        m = len(items)
        day_red = sum(1 for r, p in items if split_day((r["close"] / p["close"] - 1) * 100) == "收红")
        # 缺口是否被回补：开高看 low 是否跌回前收下方；开低看 high 是否摸回前收上方
        filled = 0
        after = {"收红": 0, "收黑": 0, "收十字": 0}
        after_side = {"收回前收上方": 0, "收在前收下方": 0}
        for r, p in items:
            pc = p["close"]
            hit = (r["low"] <= pc) if tag == "开高" else ((r["high"] >= pc) if tag == "开低" else True)
            if not hit:
                continue
            filled += 1
            after[split_day((r["close"] / pc - 1) * 100)] += 1
            after_side["收回前收上方" if r["close"] > pc else "收在前收下方"] += 1
        d = {
            "n": m,
            "all_day_red_pct": round(day_red / m * 100, 1),
            "red_vs_base_pp": round(day_red / m * 100 - out["base_red_pct"], 1),
            "fill_pct": round(filled / m * 100, 1) if tag != "开平" else None,
            "after_fill_n": filled if tag != "开平" else m,
        }
        base_n = filled if tag != "开平" else m
        if base_n:
            d["after_fill"] = {k: round(v / base_n * 100, 1) for k, v in after.items()}
            d["after_fill_side"] = {k: round(v / base_n * 100, 1) for k, v in after_side.items()}
        out["by_gap"][tag] = d

    out["caveats"] = [
        "单标的样本，禁跨标的搬数字",
        "开高/开低只用日线 open，不含首根 5min 方向与首根量能；m5 层仅约 30 交易日，做不了首根统计",
        "「补口后 收红≈基准」是结论：缺口一补，开盘位置的信息耗尽，此后接近五五开",
        "描述性统计，不产买卖指令（R5/R6）",
    ]
    return out


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    allres = {}
    for c in SYMS:
        r = probe(c)
        if not r:
            print(f"[{c}] 无日线数据，跳过")
            continue
        allres[c] = r
        b = r["by_gap"]
        print(f"[{c}] {r['span']} n={r['n_days']}  基准收红 {r['base_red_pct']}%")
        for tag in ("开高", "开平", "开低"):
            if tag not in b:
                continue
            d = b[tag]
            line = (f"  {tag} n={d['n']:4d} 全天收红 {d['all_day_red_pct']:5.1f}%"
                    f"（vs 基准 {d['red_vs_base_pp']:+.1f}pp）")
            if d.get("fill_pct") is not None:
                line += f" 缺口回补 {d['fill_pct']:5.1f}%"
            print(line)
            af = d.get("after_fill")
            if af:
                print(f"      补口后（n={d['after_fill_n']}）：收红 {af['收红']:.1f}% / "
                      f"收黑 {af['收黑']:.1f}% / 十字 {af['收十字']:.1f}%")
    p = OUT / "open-fill-stats.json"
    p.write_text(json.dumps(allres, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n完成 → {p.relative_to(KB)}")


if __name__ == "__main__":
    main()
