#!/usr/bin/env python3
"""2024基准版——多维周线状态数据集（股价+商品+汇率+大盘，九法+缠论同口径，无前视）。

与 build_price_model_data.py 的差异（其余完全复用同口径纯函数）：
  1. 新增大盘维度：上证(sh000001)/沪深300(sh000300)/科创50(sh000688)/创业板(sz399006)
     来自库内 global-index-week/all-week.json（1000周，节点倒序+last字段，与股价同构）
  2. 切分点前移：训练/标定 ≤2024-12-31；验证段 2025-01-01~2026-12（跨两年样本外）
  3. 输出 weekly-states-2024base.json（不覆盖原 weekly-states.json）

🚨 防前视：每周 t 只用 bars[:t+1]；大盘节点按 week_start 与股价周对齐，取 <= 当周的最近周。
🚨 不臆造：历史不足72周记 None；科创50 2020 起、创业板 2010 起，2024基准均足够。
输出：wiki/06-invest/04-meta/price-model/weekly-states-2024base.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_price_model_data as bpmd  # noqa: E402  复用 state_at/stock_bars/daily_to_bars

OUTDIR = BASE / "wiki/06-invest/04-meta/price-model"
OUT = OUTDIR / "weekly-states-2024base.json"
INDEX_WEEK = BASE / "wiki/06-invest/04-meta/quotes/global-index-week/all-week.json"

INDEXES = {
    "sh000001": "上证指数", "sh000300": "沪深300",
    "sh000688": "科创50", "sz399006": "创业板指",
}

# 大盘指数节点是倒序+last字段，与股价同构，直接复用 stock_bars


def main():
    OUTDIR.mkdir(parents=True, exist_ok=True)
    sw = json.loads(bpmd.STOCK_WEEK.read_text(encoding="utf-8"))
    stock = bpmd.stock_bars(sw[bpmd.STOCK_KEY])
    raw = json.loads(bpmd.RAW.read_text(encoding="utf-8"))
    fxd = json.loads(bpmd.FX.read_text(encoding="utf-8"))["fx_daily"]
    idxw = json.loads(INDEX_WEEK.read_text(encoding="utf-8"))

    series = {"股价": stock}
    for k, name in bpmd.COMMODITIES.items():
        if k in raw:
            series[name] = bpmd.daily_to_bars(raw[k])
    series["美元人民币"] = bpmd.daily_to_bars(fxd["usd_cny"])
    series["欧元人民币"] = bpmd.daily_to_bars(fxd["eur_cny"])
    for code, name in INDEXES.items():
        nodes = idxw.get(code, [])
        if nodes:
            series[name] = bpmd.stock_bars(nodes)

    print("序列覆盖：")
    for name, bars in series.items():
        print(f"  {name}: {len(bars)} 周 {bars[0]['date']} ~ {bars[-1]['date']}")

    other_idx = {name: {b["date"]: i for i, b in enumerate(bars)}
                 for name, bars in series.items() if name != "股价"}

    def nearest_idx(name, date):
        idxmap = other_idx[name]
        cand = [d for d in idxmap if d <= date]
        return idxmap[max(cand)] if cand else None

    rows = []
    for si, sb in enumerate(stock):
        if sb["date"] < "2023-01-01":
            continue
        state = {"date": sb["date"], "week": sb["week"],
                 "price": sb["close"], "idx": si}
        state["股价"] = bpmd.state_at(stock, si)
        for name in series:
            if name == "股价":
                continue
            oi = nearest_idx(name, sb["date"])
            state[name] = bpmd.state_at(series[name], oi) if oi is not None else None
        rows.append(state)

    meta = {
        "generated": "2026-12-03",
        "subject": "2024基准版—多维周线状态（股价+商品+汇率+大盘，九法+缠论同口径，无前视）",
        "base_year": 2024,
        "boundary": ("每维每周仅用截至该周数据计算；历史不足72周记None不臆造；"
                     "BZ0纯苯2025-07才有、PX0 2023-09才有，早期状态缺失如实记录；"
                     "大盘周线取 <= 股价周的最近周（避免前视）；缠论只登记结构事实不判买卖点；"
                     "本数据用于模型可行性研究，非买卖建议（R1/R5/R6）。"),
        "series_coverage": {name: {"bars": len(b), "start": b[0]["date"], "end": b[-1]["date"]}
                            for name, b in series.items()},
        "split": {"train_end": "2024-12-31", "valid_start": "2025-01-01",
                  "valid_note": "2025+2026跨两年样本外，检验商品/大盘信号是否稳健"},
        "dimensions": list(series.keys()),
        "index_dimensions": list(INDEXES.values()),
    }
    OUT.write_text(json.dumps({"meta": meta, "rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n落盘 {OUT}（{len(rows)} 周状态）")
    for r in rows:
        if r["date"] in ("2024-12-30", "2025-06-30", "2026-06-29", "2026-11-30"):
            print(f"  {r['date']} price={r['price']}: " +
                  " ".join(f"{k}={r[k]['score'] if r[k] else 'NA'}" for k in series))


if __name__ == "__main__":
    main()
