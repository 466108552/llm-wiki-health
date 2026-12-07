#!/usr/bin/env python3
"""周线方向指标（红K/绿K 数量 + 量能结构）—— 大盘/板块/个股通用。

用户口径（2026-12-02）：「上一次低点周 → 当前周，红K多绿K少、红K量大绿K量小，作为方向参考」。

机械定义（不手推、可复现）：
  1. 红K/绿K：按**周实体**判定 —— close>open 红K，close<open 绿K，相等=十字（不计入）。
     ⚠️ 与"周涨跌"（close vs 上周close）不同：实体反映的是这一周内多空争夺结果。
  2. 低点周（摆动低点 swing low）：第 i 周 low 严格低于前 2 周、后 2 周的 low → 确认低点周。
     取当前周之前**最近**一个这样的周作起点。为什么不用"全局最低"：单边下跌里全局最低
     永远在最新一根，回溯区间退化成 0；摆动低点能在趋势中途给出可复现的锚点。
     不足 5 根或找不到 → 降级用「窗口内最低 low 周」，并标注 degraded。
  3. 量：周成交量。红K均量 / 绿K均量 = 量能比。用户口径「红量大绿量小」→ 比值>1 为多方放量。
  4. 方向分（direction score）：综合数量与量能两个子项，各 -1/0/+1，总分 [-2,+2]：
     - 数量项：红K数 > 绿K数 → +1；< → -1；= → 0（用占比差 >10pct 才算，避免 1:0 噪声）
     - 量能项：红K均量 / 绿K均量 > 1.2 → +1；< 0.83 → -1；中间 → 0
     总分 +2=多方强势 / +1=偏多 / 0=中性 / -1=偏空 / -2=空方强势。
     ⚠️ 这是**方向参考**，不是买卖点，不进九法闸门、不进价值闸门（R1/R6 守界）。

数据源（按 code 自动路由）：
  - 6位个股 → 本地 04-meta/quotes/{code}-daily.csv（日K聚合周K，volume_lots 求和）
  - 6位指数 → 本地 04-meta/indexes/{code}-ohlcv.csv（同上）；本地过期用 MCP 周K补
  - pt 开头板块码 / sh/sz 带前缀 → 由调用方喂 --weekly-json（MCP data_kline period=week 的 data.nodes）
  - 直接喂周K：--weekly-json '<json数组>' 或 --weekly-csv <path>

用法：
  python3 build_weekly_direction.py 600309                       # 个股(本地日K聚合)
  python3 build_weekly_direction.py 000001 --kind index          # 指数(本地日K聚合)
  python3 build_weekly_direction.py sh000001 --weekly-json '...' # MCP周K直接喂
  python3 build_weekly_direction.py pt01801085 --weekly-json '...' --name 消费电子

产出：JSON（04-meta/weekly-direction/{code}.json）+ 控制台表格；--no-write 只读。
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

KB = Path(__file__).resolve().parents[1]
INV = KB / "wiki" / "06-invest"
QUOTES = INV / "04-meta" / "quotes"
IDXDIR = INV / "04-meta" / "indexes"
OUT = INV / "04-meta" / "weekly-direction"
CST = timezone(timedelta(hours=8))
SwingWindow = 2   # 摆动低点前后各看几周
# 十字星（用户口径：可用于判断方向）：实体占比 |close/open-1| <= 0.5% 记十字星。
# 严格 doji(close==open) 太稀，周线上用实体占比阈值更可用；另记「相对前5周均量」判缩量/放量。
DOJI_BODY_MAX = 0.5          # 实体占比上限（%）
DOJI_VOL_SHRINK = 0.8        # 量比 < 0.8 = 缩量
DOJI_VOL_EXPAND = 1.2        # 量比 > 1.2 = 放量
DOJI_LOOKBACK = 5            # 量能基准：十字星周之前 N 周均量


def now_iso() -> str:
    return datetime.now(CST).isoformat(timespec="seconds")


def iso_week(d: str) -> str:
    dt = datetime.strptime(d[:10], "%Y-%m-%d")
    y, w, _ = dt.isocalendar()
    return f"{y}W{w:02d}"


def aggregate_weekly(daily: list[dict]) -> list[dict]:
    """日K → 周K：open=周首日开, close=周末日收, high/low=极值, volume=求和。"""
    buckets: dict[str, list[dict]] = {}
    for r in daily:
        buckets.setdefault(iso_week(r["date"]), []).append(r)
    out = []
    for wk in sorted(buckets):
        g = buckets[wk]
        out.append({
            "week": wk, "date": g[-1]["date"],          # 用周末交易日作标签
            "open": float(g[0]["open"]), "close": float(g[-1]["close"]),
            "high": max(float(x["high"]) for x in g),
            "low": min(float(x["low"]) for x in g),
            "volume": sum(float(x.get("volume_lots") or 0) for x in g),
        })
    return out


def load_daily_csv(path: Path) -> list[dict]:
    if not path.exists():
        sys.exit(f"缺少 {path}")
    with path.open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    return [r for r in rows if r.get("date") and r.get("close")]


def nodes_to_weekly(nodes: list[dict]) -> list[dict]:
    """MCP data_kline period=week 的 nodes → 内部周K（倒序输入，转成正序）。"""
    out = []
    for r in nodes[::-1]:
        out.append({
            "week": iso_week(r["date"]), "date": r["date"],
            "open": float(r["open"]), "close": float(r["last"]),
            "high": float(r["high"]), "low": float(r["low"]),
            "volume": float(r.get("volume") or 0),
        })
    return out


def find_low_week(bars: list[dict], current_idx: int) -> tuple[int, str]:
    """在当前周之前找最近一个摆动低点（前后 SwingWindow 周 low 都更高）。"""
    for i in range(current_idx - SwingWindow, SwingWindow - 1, -1):
        lo = bars[i]["low"]
        prev = [bars[i - k]["low"] for k in range(1, SwingWindow + 1)]
        nxt = [bars[i + k]["low"] for k in range(1, SwingWindow + 1)]
        if lo < min(prev) and lo < min(nxt):
            return i, "swing_low"
    # 降级：窗口内最低（排除当前周）
    cand = min(range(current_idx), key=lambda j: bars[j]["low"])
    return cand, "degraded_min_low"


def doji_detail(bars: list[dict], li: int, closed: list[dict],
                ignore_zero_volume: bool = False) -> dict:
    """十字星方向参考（用户口径：十字星 + 是否缩量，可用于判断方向）。

    只做**事实登记 + 参考标签**，不进现有数量/量能两项投票（R1 守界）：
      - 十字星：周实体 |close/open-1| <= 0.5%（含严格 close==open）；
      - 量能：该周量 / 前 DOJI_LOOKBACK 周均量；<0.8 缩量、>1.2 放量、其余平量；
        volume<=0 或前序无量 → 标「无量数据」，不臆造缩量；
      - 位置：收盘价在窗口 [最低,最高] 的相对位置，<33% 低位、>67% 高位、其余中位；
      - 方向参考（机械标签，SELF-DEFINED，须人工确认）：
        低位+缩量 → 抛压衰竭参考(偏多)；高位+缩量 → 上攻乏力参考(偏空)；
        低位+放量 → 下探承接参考(中性偏多)；高位+放量 → 高位分歧参考(偏空)；
        中位 → 方向待定；无量数据 → 不判。
    """
    out = {
        "threshold_body_pct": DOJI_BODY_MAX,
        "vol_ratio_shrink": DOJI_VOL_SHRINK, "vol_ratio_expand": DOJI_VOL_EXPAND,
        "vol_lookback_weeks": DOJI_LOOKBACK,
        "count": 0, "items": [], "latest": None, "direction_hint": "窗口内无十字星",
        "note": ("十字星（实体≤0.5%）+ 是否缩量 + 窗口内位置 → 方向参考标签；"
                 "SELF-DEFINED 机械近似，须人工看图确认，不进数量/量能投票、不判买卖点"),
    }
    if not closed:
        return out
    lo = min(b["low"] for b in closed)
    hi = max(b["high"] for b in closed)
    span = hi - lo
    for k, b in enumerate(closed):
        body = (b["close"] / b["open"] - 1) * 100 if b["open"] else 0.0
        if abs(body) > DOJI_BODY_MAX:
            continue
        gi = li + k
        prior = bars[max(0, gi - DOJI_LOOKBACK):gi]
        pv = [x["volume"] for x in prior if x["volume"] > 0]
        pavg = sum(pv) / len(pv) if pv else None
        vr = (b["volume"] / pavg) if (pavg and b["volume"] > 0) else None
        if vr is None:
            vol_state = "无量数据"
        elif vr < DOJI_VOL_SHRINK:
            vol_state = "缩量"
        elif vr > DOJI_VOL_EXPAND:
            vol_state = "放量"
        else:
            vol_state = "平量"
        pos_pct = (b["close"] - lo) / span * 100 if span > 0 else 50.0
        zone = "低位" if pos_pct < 33 else ("高位" if pos_pct > 67 else "中位")
        if vol_state == "无量数据":
            hint = "无量数据·不判"
        elif zone == "低位":
            hint = "抛压衰竭参考(偏多)" if vol_state == "缩量" else (
                "下探承接参考(中性偏多)" if vol_state == "放量" else "低位平量·方向待定")
        elif zone == "高位":
            hint = "上攻乏力参考(偏空)" if vol_state == "缩量" else (
                "高位分歧参考(偏空)" if vol_state == "放量" else "高位平量·方向待定")
        else:
            hint = "中位十字·方向待定"
        item = {
            "week": b["week"], "date": b["date"], "body_pct": round(body, 3),
            "volume": round(b["volume"], 2), "prior_avg": round(pavg, 2) if pavg else None,
            "vol_ratio": round(vr, 3) if vr is not None else None,
            "vol_state": vol_state, "pos_pct": round(pos_pct, 1), "zone": zone,
            "direction_hint": hint,
        }
        out["items"].append(item)
    out["count"] = len(out["items"])
    if out["items"]:
        out["latest"] = out["items"][-1]
        out["direction_hint"] = f"最近十字星 {out['latest']['week']}：{out['latest']['direction_hint']}"
    return out


def compute(bars: list[dict], name: str, ignore_zero_volume: bool = False) -> dict:
    """ignore_zero_volume=True 时，量能比只用 volume>0 的周（板块历史无量K场景）。"""
    cur = len(bars) - 1
    li, anchor_kind = find_low_week(bars, cur)
    window = bars[li:cur + 1]          # 含低点周与当前周
    closed = [b for b in window[:-1]]  # 已收盘周（排除进行中的当前周）
    reds = [b for b in closed if b["close"] > b["open"]]
    greens = [b for b in closed if b["close"] < b["open"]]
    doji = [b for b in closed if b["close"] == b["open"]]
    n = len(closed)
    nv, ng = len(reds), len(greens)
    zero_red = sum(1 for b in reds if b["volume"] <= 0)
    zero_green = sum(1 for b in greens if b["volume"] <= 0)
    if ignore_zero_volume:
        rv_list = [b["volume"] for b in reds if b["volume"] > 0]
        gv_list = [b["volume"] for b in greens if b["volume"] > 0]
    else:
        rv_list = [b["volume"] for b in reds]
        gv_list = [b["volume"] for b in greens]
    rv = sum(rv_list) / len(rv_list) if rv_list else 0.0
    gv = sum(gv_list) / len(gv_list) if gv_list else 0.0
    vr = rv / gv if gv else float("inf")

    # 子项打分
    share_diff = (nv - ng) / n if n else 0.0        # 数量占比差
    q = 1 if share_diff > 0.10 else (-1 if share_diff < -0.10 else 0)
    v = 1 if vr > 1.2 else (-1 if vr < 0.83 else 0)
    score = q + v
    label = {2: "多方强势", 1: "偏多", 0: "中性", -1: "偏空", -2: "空方强势"}[score]

    dj = doji_detail(bars, li, closed, ignore_zero_volume)

    c = bars[cur]
    return {
        "name": name,
        "as_of": c["date"],
        "built_at": now_iso(),
        "current_week": {"week": c["week"], "close": c["close"], "open": c["open"],
                         "body_pct": round((c["close"] / c["open"] - 1) * 100, 2),
                         "note": "进行中（未收盘）" if c["date"] == max(b["date"] for b in bars) else "已收盘"},
        "anchor": {"week": bars[li]["week"], "date": bars[li]["date"], "low": bars[li]["low"],
                   "kind": anchor_kind, "weeks_back": cur - li},
        "window": {"start": bars[li]["week"], "end": c["week"], "closed_weeks": n,
                   "red": nv, "green": ng, "doji": len(doji),
                   "red_share": round(nv / n, 3) if n else None,
                   "green_share": round(ng / n, 3) if n else None,
                   "share_diff_pct": round(share_diff * 100, 1)},
        "volume": {"red_avg": round(rv, 2), "green_avg": round(gv, 2),
                   "ratio": round(vr, 3) if vr != float("inf") else None,
                   "vol_unit": "手(lots)或接口原单位，同标的内部可比",
                   "zero_volume_red": zero_red, "zero_volume_green": zero_green,
                   "ignore_zero_volume": ignore_zero_volume},
        "score": {"quantity": q, "volume": v, "total": score, "label": label,
                  "thresholds": {"share_diff": 0.10, "vol_ratio_up": 1.2, "vol_ratio_dn": 0.83}},
        "doji": dj,
        "compliance": "R1 不荐股：仅为方向参考指标，不进九法/价值闸门，不输出买卖指令",
        "weekly_rows": [
            {"week": b["week"], "date": b["date"], "color":
             ("红" if b["close"] > b["open"] else "绿" if b["close"] < b["open"] else "十字"),
             "body_pct": round((b["close"] / b["open"] - 1) * 100, 2),
             "close": b["close"], "volume": b["volume"]}
            for b in window
        ],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("code", help="个股6位/指数6位/板块码，或任意标签(配 --weekly-json)")
    ap.add_argument("--name", help="显示名称")
    ap.add_argument("--kind", choices=["stock", "index", "board"], default="stock")
    ap.add_argument("--weekly-json", help="MCP data_kline period=week 的 data.nodes JSON")
    ap.add_argument("--weekly-csv", help="周K CSV: date,open,close,high,low,volume")
    ap.add_argument("--weekly-txt", help="紧凑周K: 每行 date open close high low volume（空格分隔）")
    ap.add_argument("--no-write", action="store_true", help="不落 JSON，只打印")
    args = ap.parse_args()

    if args.weekly_json:
        nodes = json.loads(args.weekly_json)
        bars = nodes_to_weekly(nodes if isinstance(nodes, list) else nodes["nodes"])
    elif args.weekly_txt:
        rows = [l.split() for l in Path(args.weekly_txt).read_text().strip().splitlines() if l.strip()]
        # txt 约定正序（最旧在前，与本地日K聚合一致）——不反转
        bars = [{"week": iso_week(r[0]), "date": r[0], "open": float(r[1]), "close": float(r[2]),
                 "high": float(r[3]), "low": float(r[4]), "volume": float(r[5])} for r in rows]
    elif args.weekly_csv:
        bars = nodes_to_weekly([{ "date": r["date"], "open": r["open"], "last": r["close"],
                                 "high": r["high"], "low": r["low"], "volume": r["volume"]}
                                for r in load_daily_csv(Path(args.weekly_csv))])
    else:
        c = args.code
        if args.kind == "index":
            p = IDXDIR / f"{c}-ohlcv.csv"
        else:
            p = QUOTES / f"{c}-daily.csv"
        bars = aggregate_weekly(load_daily_csv(p))

    if len(bars) < 12:
        sys.exit(f"周K样本不足（{len(bars)} 根 < 12），不判")
    res = compute(bars, args.name or args.code)

    # 控制台表格
    w, vol = res["window"], res["volume"]
    print(f"\n=== {res['name']} ({args.code}) 周线方向指标 ===")
    print(f"数据时点 {res['as_of']} | 当前周 {res['current_week']['week']} "
          f"实体{res['current_week']['body_pct']:+.2f}% [{res['current_week']['note']}]")
    a = res["anchor"]
    print(f"低点周 {a['week']} ({a['date']} low={a['low']}) 起点 | 距今 {a['weeks_back']} 周 | 识别法 {a['kind']}")
    print(f"区间 {w['start']} → {w['end']} | 已收盘 {w['closed_weeks']} 周 | "
          f"红K {w['red']} / 绿K {w['green']} / 十字 {w['doji']} | 数量占比差 {w['share_diff_pct']:+.1f}pct")
    print(f"量能: 红K均量 {vol['red_avg']:,.0f} / 绿K均量 {vol['green_avg']:,.0f} = {vol['ratio']}×")
    print(f"→ 数量项 {res['score']['quantity']:+d} + 量能项 {res['score']['volume']:+d} "
          f"= {res['score']['total']:+d} 【{res['score']['label']}】")
    dj = res["doji"]
    print(f"十字星(实体≤{dj['threshold_body_pct']}%): {dj['count']} 个 | {dj['direction_hint']}（方向参考，不进投票）")
    print("\n逐周:")
    for r in res["weekly_rows"]:
        mark = " ←当前" if r["week"] == res["current_week"]["week"] else ""
        print(f"  {r['week']} {r['color']:2s} 实体{r['body_pct']:+6.2f}% 收{r['close']:>9.2f} 量{r['volume']:>14,.0f}{mark}")

    if not args.no_write:
        OUT.mkdir(parents=True, exist_ok=True)
        p = OUT / f"{args.code}.json"
        p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n写盘 → {p.relative_to(KB)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
