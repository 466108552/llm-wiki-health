#!/usr/bin/env python3
"""万华化学股价预测模型——多维周线状态数据集（无前视偏差）。

三个维度，统一降到周线：
  1. 股价 sh600309（库内 stock-week/all-week.json，500 周）
  2. 大宗商品（raw_series.json 日线降周：CL/OIL/NG 外盘 + BZ0/PG0/SA0/EG0/PX0/J0/ZC0/SC0 国内）
  3. 汇率（fx_panel.json fx_daily：USD/CNY、EUR/CNY 日线降周）

每周对每个维度复用库内同口径纯函数打状态分：
  九法方向 jiu_fa_snapshot → {-1,0,1}；九法势 ma_snapshot→vote_of → {-1,0,1}
  缠论末段 chan_snapshot["vote"] → {-1,0,1}；三维 combined_verdict → 偏多/中性/偏空
  → 合成 state_score ∈ [-3,+3]

🚨 防前视：每周 t 只用 bars[:t+1] 计算，绝不用未来数据。
🚨 样本外：2025-12-31 及以前 = 训练/标定段；2026 每周 = 验证/修正段。
🚨 不臆造：某维度某周历史不足（<72周门槛）记 None，不补值。

输出：wiki/06-invest/04-meta/price-model/weekly-states.json
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_global_chan_jiufa as g  # noqa: E402

OUTDIR = BASE / "wiki/06-invest/04-meta/price-model"
OUT = OUTDIR / "weekly-states.json"
STOCK_WEEK = BASE / "wiki/06-invest/04-meta/quotes/stock-week/all-week.json"
RAW = BASE / "wiki/06-invest/04-meta/triad/raw_series.json"
FX = BASE / "wiki/06-invest/04-meta/triad/fx_panel.json"
MIN_BARS = 72  # 与库内一致：MA72/缠论中枢最低门槛
STOCK_KEY = "sh600309"

# 商品 mapping：代码 → 中文名（与 raw_series.json 键一致）
COMMODITIES = {
    "CL_daily": "WTI原油", "OIL_daily": "布伦特原油", "NG_daily": "天然气",
    "BZ0_daily": "纯苯", "PG0_daily": "LPG", "SA0_daily": "纯碱",
    "EG0_daily": "乙二醇", "PX0_daily": "PX", "J0_daily": "焦炭",
    "ZC0_daily": "动力煤", "SC0_daily": "SC原油",
}


def iso_week(d: str) -> str:
    dt = datetime.strptime(d[:10], "%Y-%m-%d")
    y, w, _ = dt.isocalendar()
    return f"{y}-W{w:02d}"


def week_start(d: str) -> str:
    """所在周的周一日期，作为周K统一 key。"""
    dt = datetime.strptime(d[:10], "%Y-%m-%d")
    return (dt - __import__("datetime").timedelta(days=dt.weekday())).strftime("%Y-%m-%d")


def daily_to_bars(series: list[dict] | dict) -> list[dict]:
    """日线（list[date,close] 或 dict{date:close}）→ 周线 bars（OHLC 用周内值，volume=0）。"""
    if isinstance(series, dict):
        nodes = [{"date": d, "close": v} for d, v in sorted(series.items())]
    else:
        nodes = series
    wk = defaultdict(list)
    for n in nodes:
        if n.get("close") is None:
            continue
        wk[week_start(n["date"])].append((n["date"], float(n["close"])))
    bars = []
    for wd in sorted(wk):
        vals = wk[wd]
        closes = [c for _, c in vals]
        bars.append({"week": iso_week(wd + " 00:00:00"), "date": wd,
                     "open": closes[0], "close": closes[-1],
                     "high": max(closes), "low": min(closes), "volume": 0.0})
    return bars


def stock_bars(nodes: list[dict]) -> list[dict]:
    """库内 stock-week 节点是倒序且字段名 last，转成正序标准 bars。"""
    out = []
    for n in nodes[::-1]:
        try:
            out.append({"week": iso_week(n["date"]), "date": n["date"],
                        "open": float(n["open"]), "close": float(n["last"]),
                        "high": float(n["high"]), "low": float(n["low"]),
                        "volume": float(n.get("volume") or 0)})
        except (ValueError, TypeError, KeyError):
            continue
    return out


def state_at(bars: list[dict], upto: int) -> dict | None:
    """用 bars[:upto+1] 计算状态；不足门槛返回 None（不臆造）。"""
    sub = bars[:upto + 1]
    if len(sub) < MIN_BARS:
        return None
    # 与 g.clean_bars 同口径的 low 回填（这里 bars 已标准 close 字段，不再套 nodes_to_weekly）
    clean = []
    for b in sub:
        m = dict(b)
        if m.get("low", 0) <= 0:
            m["low"] = min(x for x in (m["open"], m["close"], m["high"]) if x > 0)
        clean.append(m)
    if len(clean) < MIN_BARS:
        return None
    jf, jv = g.jiu_fa_snapshot(clean, {"name": "dimension"})
    ma = g.ma_snapshot(clean)
    mv = g.vote_of(ma["arrangement"])
    cn = g.chan_snapshot(clean)
    verdict = g.combined_verdict(jv, mv, cn["vote"])
    return {
        "as_of": clean[-1]["date"], "bars": len(clean),
        "close": clean[-1]["close"],
        "jiufa": jv, "jiufa_label": jf["score"]["label"],
        "ma_vote": mv, "ma_arrangement": ma["arrangement"],
        "chan_vote": cn["vote"], "movement": cn["movement"]["type"],
        "center_pos": cn["price_vs_center"],
        "divergence": cn["divergence"]["candidates"],
        "tier": verdict["tier"],
        "score": jv + mv + cn["vote"],  # [-3,+3]
        "votes": verdict["votes"],
    }


def main():
    OUTDIR.mkdir(parents=True, exist_ok=True)
    sw = json.loads(STOCK_WEEK.read_text(encoding="utf-8"))
    stock = stock_bars(sw[STOCK_KEY])
    raw = json.loads(RAW.read_text(encoding="utf-8"))
    fxd = json.loads(FX.read_text(encoding="utf-8"))["fx_daily"]

    series = {"股价": stock}
    for k, name in COMMODITIES.items():
        if k in raw:
            series[name] = daily_to_bars(raw[k])
    series["美元人民币"] = daily_to_bars(fxd["usd_cny"])
    series["欧元人民币"] = daily_to_bars(fxd["eur_cny"])

    print("序列覆盖：")
    for name, bars in series.items():
        print(f"  {name}: {len(bars)} 周 {bars[0]['date']} ~ {bars[-1]['date']}")

    # 以股价周为基准时间轴（对齐到同一 week_start）
    stock_date_to_idx = {b["date"]: i for i, b in enumerate(stock)}
    # 商品/汇率按 week_start 建索引（可能与股价周不完全一致，用 <= 股价周的最近周）
    other_idx = {}
    for name, bars in series.items():
        if name == "股价":
            continue
        other_idx[name] = {b["date"]: i for i, b in enumerate(bars)}

    def nearest_idx(name, date):
        idxmap = other_idx[name]
        cand = [d for d in idxmap if d <= date]
        return idxmap[max(cand)] if cand else None

    rows = []
    for si, sb in enumerate(stock):
        if sb["date"] < "2023-01-01":  # 训练从 2023（商品 BZ0 2025 才有，其他更早）
            continue
        state = {"date": sb["date"], "week": sb["week"],
                 "price": sb["close"], "idx": si}
        state["股价"] = state_at(stock, si)
        for name in series:
            if name == "股价":
                continue
            oi = nearest_idx(name, sb["date"])
            state[name] = state_at(series[name], oi) if oi is not None else None
        rows.append(state)

    meta = {
        "generated": "2026-12-03",
        "subject": "万华化学股价预测模型—多维周线状态（九法+缠论同口径，无前视）",
        "boundary": ("每维每周仅用截至该周数据计算；历史不足72周记None不臆造；"
                     "BZ0纯苯2025-07才有、PX0 2023-09才有，早期状态缺失如实记录；"
                     "缠论只登记结构事实，不判买卖点；九法阶段候选不升格入场窗口（R1/R5/R6）；"
                     "本数据用于模型可行性研究，非买卖建议。"),
        "series_coverage": {name: {"bars": len(b), "start": b[0]["date"], "end": b[-1]["date"]}
                            for name, b in series.items()},
        "split": {"train_end": "2025-12-31", "valid_start": "2026-01-01"},
        "dimensions": list(series.keys()),
    }
    OUT.write_text(json.dumps({"meta": meta, "rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n落盘 {OUT}（{len(rows)} 周状态）")
    # 抽查 2025 末与 2026 各维度得分可用性
    for r in rows:
        if r["date"] in ("2025-12-29", "2026-06-29", "2026-11-30"):
            print(f"  {r['date']} price={r['price']}: " +
                  " ".join(f"{k}={r[k]['score'] if r[k] else 'NA'}" for k in series))


if __name__ == "__main__":
    main()
