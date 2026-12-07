#!/usr/bin/env python3
"""均线数据（九法 5/12/72 + 阶段辅助 20/60）：日K收盘价简单均线 + 斜率/排列/金叉死叉/偏离。

为什么单独一支脚本：
  乾坤九法要 5日/12日/72日 三条均线（一手原文：乾坤九法看短线 4.09.pdf p1「移動平均：72多、12多、5多」），
  market-stage 阶段判据要 20日/60日 两条 + 量能均线。两类均线同一份日K算出，
  口径必须一次算清、可重跑、可复核 —— 手算会漂，页面数字对不上脚本（本库已踩过）。

守 R3：每条数值带单位 + 数据时点（交易日）+ 来源文件；
守 R5：均线只描述"已发生的均线位置关系"，不预测方向、不给买卖；
守 R6：本脚本不进任何闸门判定，输出仅为客观事实 + 派生口径标注。

均线口径：
  - 5/12/72：九法组。evidence_src = 一手原文 SRC-20261129-QK-002（乾坤九法看短线 4.09.pdf p1：
             「移動平均：72多、12多、5多　屬於上漲多頭格局」）；阈值仍为自建
  - 20/60  ：阶段组。evidence_src = SELF-DEFINED（见 11-qiankun/01-concepts/market-stage §一）
  - 全部为**收盘价简单均线（SMA）**，前复权序列；不做 EMA、不做加权。

派生判定（阈值均为脚本约定，非原书原文）：
  - 排列：MA5>MA12>MA72 → 多头排列；MA5<MA12<MA72 → 空头排列；其余 → 交织
  - 斜率：均线相对 5 个交易日前的变化率（%）
  - 金叉/死叉：MA5 上穿/下穿 MA12（另算 MA12 vs MA72），记录发生日与距今根数
  - 偏离：收盘价相对各均线的百分比

产出（04-meta/ma/，派生数据层）：
  - {code}-ma.csv   全序列（date, close, ma5, ma12, ma72, ma20, ma60, vol_ma5, vol_ma20）
  - {code}-ma.json  最新快照 + 派生判定 + 覆盖范围 + caveat

用法：
  python3 scripts/build_ma_lines.py 002241
  python3 scripts/build_ma_lines.py 002241 --date 2026-11-27
  python3 scripts/build_ma_lines.py 002241 --page wiki/.../002241-歌尔股份.md
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

KB_ROOT = Path(__file__).resolve().parents[1]
INV = KB_ROOT / "wiki" / "06-invest"
QUOTES = INV / "04-meta" / "quotes"
OUT_DIR = INV / "04-meta" / "ma"
CST = timezone(timedelta(hours=8))

# 九法组 / 阶段组
QK_WINDOWS = (5, 12, 72)
STAGE_WINDOWS = (20, 60)
VOL_WINDOWS = (5, 20)


def load_daily(code: str) -> list[dict]:
    dp = QUOTES / f"{code}-daily.csv"
    if not dp.exists():
        sys.exit(f"缺少日K，请先跑：python3 scripts/fetch_quotes.py {code}")
    with dp.open(encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f) if r.get("close")]
    if not rows:
        sys.exit(f"{dp} 无有效行")
    return rows


def sma(vals: list[float], n: int) -> list[float | None]:
    """简单均线；不足 n 根的位置为 None（不前置填充、不用未来数据）。"""
    out: list[float | None] = []
    run = 0.0
    for i, v in enumerate(vals):
        run += v
        if i >= n:
            run -= vals[i - n]
        out.append(round(run / n, 4) if i >= n - 1 else None)
    return out


def pct(a: float | None, b: float | None) -> float | None:
    if a is None or b in (None, 0):
        return None
    return round((a / b - 1) * 100, 2)


def classify_alignment(m5, m12, m72) -> tuple[str, str]:
    """三线排列。返回 (标签, 说明)。"""
    if None in (m5, m12, m72):
        return "不足样本", "72日线尚未成型（日K不足 72 根）"
    if m5 > m12 > m72:
        return "多头排列", "MA5 > MA12 > MA72，三线依次向上"
    if m5 < m12 < m72:
        return "空头排列", "MA5 < MA12 < MA72，三线依次向下"
    if m5 > m12 and m12 <= m72:
        return "交织转强", "MA5 已上穿 MA12，但 MA12 仍在 MA72 下方 —— 尚未成多头排列"
    if m5 < m12 and m12 >= m72:
        return "交织转弱", "MA5 已下穿 MA12，但 MA12 仍在 MA72 上方 —— 多头排列已被破坏"
    return "交织", "三线相对位置不成序列"


def alignment_since(dates, m5s, m12s, m72s, tag: str) -> str | None:
    """当前排列从哪一天开始（回溯到最近一次排列变化）。"""
    if tag not in ("多头排列", "空头排列"):
        return None
    for i in range(len(dates) - 1, -1, -1):
        t, _ = classify_alignment(m5s[i], m12s[i], m72s[i])
        if t != tag:
            return dates[i + 1] if i + 1 < len(dates) else None
    return dates[0]


def last_cross(dates, fast, slow, upto: int) -> dict | None:
    """最近一次快线上穿/下穿慢线。返回 {type, date, bars_ago}。"""
    for i in range(upto, 0, -1):
        a0, b0, a1, b1 = fast[i - 1], slow[i - 1], fast[i], slow[i]
        if None in (a0, b0, a1, b1):
            continue
        if a0 <= b0 and a1 > b1:
            return {"type": "金叉", "date": dates[i], "bars_ago": upto - i}
        if a0 >= b0 and a1 < b1:
            return {"type": "死叉", "date": dates[i], "bars_ago": upto - i}
    return None


def build(code: str, target: str | None) -> dict:
    rows = load_daily(code)
    dates = [r["date"] for r in rows]
    close = [float(r["close"]) for r in rows]
    vol = [float(r["volume_lots"]) for r in rows]

    ma = {n: sma(close, n) for n in (*QK_WINDOWS, *STAGE_WINDOWS)}
    vol_ma = {n: sma(vol, n) for n in VOL_WINDOWS}

    idx = len(rows) - 1 if not target else next(
        (i for i, d in enumerate(dates) if d == target), -1)
    if idx < 0:
        sys.exit(f"日K中找不到 {target}")
    if not target and dates[idx] == datetime.now(CST).strftime("%Y-%m-%d") \
            and datetime.now(CST).hour < 15:
        # 🚨 2026-12-07：盘中默认取末根会拿「未完成K线的收盘价（=实时价）」算均线，
        # 产出假收盘均线并覆盖主快照（{code}-ma.json）。默认回退到上一根最近已收盘日；
        # 确需当日盘中均线请显式 --date 指定（该路径只写 asof 归档，不覆盖主快照）。
        idx -= 1

    def slope(series: list[float | None], back: int = 5) -> float | None:
        if idx - back < 0:
            return None
        return pct(series[idx], series[idx - back])

    m = {f"ma{n}": {"value": ma[n][idx], "slope_5d_pct": slope(ma[n]),
                    "price_vs_pct": pct(close[idx], ma[n][idx])}
         for n in (*QK_WINDOWS, *STAGE_WINDOWS)}

    m5, m12, m72 = ma[5][idx], ma[12][idx], ma[72][idx]
    tag, detail = classify_alignment(m5, m12, m72)

    # 量能比（market-stage 用）
    v_ratio = (round(vol_ma[5][idx] / vol_ma[20][idx], 2)
               if vol_ma[5][idx] and vol_ma[20][idx] else None)

    # 20 日结构（用日内高低价，不用收盘价——市场阶段判"创新高/新低"要看真实高低点）
    hi = [float(r["high"]) for r in rows]
    lo = [float(r["low"]) for r in rows]
    w, pw = slice(max(0, idx - 19), idx + 1), slice(max(0, idx - 39), max(0, idx - 19))

    first_ma72 = next((dates[i] for i, v in enumerate(ma[72]) if v is not None), None)

    payload = {
        "code": code,
        "date": dates[idx],
        "built_at": datetime.now(CST).isoformat(timespec="seconds"),
        "units": "价格 元CNY / 量 手 / 幅度 %",
        "source": {
            "file": f"04-meta/quotes/{code}-daily.csv",
            "adjust": "前复权（东财 push2his klt=101 fqt=1）",
            "method": "收盘价简单均线 SMA，无前置填充，不使用未来数据",
        },
        "params": {
            "qiankun_ma": list(QK_WINDOWS),
            "stage_ma": list(STAGE_WINDOWS),
            "vol_ma": list(VOL_WINDOWS),
            "slope_back": 5,
        },
        "coverage": {
            "bars": len(rows),
            "first_date": dates[0],
            "last_date": dates[-1],
            "ma72_first_valid_date": first_ma72,
            "ma72_valid_points": sum(1 for v in ma[72] if v is not None),
        },
        "snapshot": {"close": close[idx], **m},
        "alignment": {
            "tag": tag, "detail": detail,
            "since": alignment_since(dates, ma[5], ma[12], ma[72], tag),
            "evidence_src": "SELF-DEFINED（阈值口径为脚本约定，非原书原文）",
        },
        "cross": {
            "ma5_ma12": last_cross(dates, ma[5], ma[12], idx),
            "ma12_ma72": last_cross(dates, ma[12], ma[72], idx),
        },
        "stage_aux": {
            "vol_ma5_over_ma20": v_ratio,
            "window_20d": [dates[w][0] if w.start < w.stop else None,
                           dates[w.stop - 1] if w.start < w.stop else None],
            "high_20d": max(hi[w]) if hi[w] else None,
            "low_20d": min(lo[w]) if lo[w] else None,
            "high_prev_20d": max(hi[pw]) if hi[pw] else None,
            "low_prev_20d": min(lo[pw]) if lo[pw] else None,
            "price_basis": "日内最高/最低价（非收盘价），前复权",
        },
        "caveats": [
            "5/12/72 为九法所需均线，一手原文见 SRC-20261129-QK-002（乾坤九法看短线 4.09.pdf p1）",
            "原文只写「72多、12多、5多」这一句定性，未给量化阈值；斜率/排列/交叉的阈值均为脚本约定（SELF-DEFINED）",
            "排列/斜率/金叉死叉的定性阈值是脚本约定，原表未给出可量化定义",
            f"日K共 {len(rows)} 根，MA72 自 {first_ma72} 起才有值，之前区间不可用",
            "均线只描述已发生的位置关系，不含方向预测；阶段判定权在人（R6.2）",
        ],
    }

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    # --date 指定历史交易日 → 另存 asof 归档，**不覆盖**最新快照
    # （否则跑一次回测就把 {code}-ma.json 换成历史日的值，下游会误当最新）
    latest = target is None or target == dates[-1]
    json_path = OUT_DIR / (f"{code}-ma.json" if latest else f"{code}-ma-asof-{dates[idx]}.json")
    json_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    with (OUT_DIR / f"{code}-ma.csv").open("w", encoding="utf-8-sig", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["date", "close", "ma5", "ma12", "ma72", "ma20", "ma60",
                     "vol_ma5", "vol_ma20"])
        for i, d in enumerate(dates):
            wr.writerow([d, close[i]] + [ma[n][i] if ma[n][i] is not None else ""
                                         for n in (5, 12, 72, 20, 60)]
                        + [vol_ma[n][i] if vol_ma[n][i] is not None else ""
                           for n in VOL_WINDOWS])
    return payload, json_path


def fmt(v, nd=2, unit=""):
    return "—" if v is None else f"{v:.{nd}f}{unit}"


def emit_markdown(p: dict, show: int = 10) -> str:
    s, a, c = p["snapshot"], p["alignment"], p["cross"]
    L = [
        "<!-- MA_LINES:BEGIN 由 scripts/build_ma_lines.py 生成，勿手改 -->",
        f"### 均线结构（{p['date']} 收盘，前复权）",
        "",
        f"> 数据：`{p['source']['file']}`（{p['coverage']['bars']} 根日K，"
        f"{p['coverage']['first_date']} → {p['coverage']['last_date']}）· "
        f"口径：{p['source']['method']} · 生成：`scripts/build_ma_lines.py`",
        "",
        "| 均线 | 数值（元 CNY） | 距 5 日前（%） | 收盘相对偏离（%） | 九法/阶段用途 |",
        "|------|---------------|---------------|------------------|--------------|",
    ]
    uses = {"ma5": "九法短线组", "ma12": "九法短线组", "ma72": "九法中期骨架",
            "ma20": "阶段辅助", "ma60": "阶段辅助"}
    for k in ("ma5", "ma12", "ma72", "ma20", "ma60"):
        v = s[k]
        L.append(f"| **{k.upper()[2:]} 日** | {fmt(v['value'])} | "
                 f"{fmt(v['slope_5d_pct'], 2, '%')} | {fmt(v['price_vs_pct'], 2, '%')} | {uses[k]} |")
    L += [
        "",
        f"- **三线排列**：**{a['tag']}** —— {a['detail']}"
        + (f"（自 {a['since']} 起）" if a.get("since") else ""),
        f"- **MA5 × MA12 最近交叉**：" + (
            f"{c['ma5_ma12']['type']} @ {c['ma5_ma12']['date']}（距今 {c['ma5_ma12']['bars_ago']} 根）"
            if c.get("ma5_ma12") else "有效区间内无交叉"),
        f"- **MA12 × MA72 最近交叉**：" + (
            f"{c['ma12_ma72']['type']} @ {c['ma12_ma72']['date']}（距今 {c['ma12_ma72']['bars_ago']} 根）"
            if c.get("ma12_ma72") else "有效区间内无交叉"),
        f"- **量能均线比（MA5量 ÷ MA20量）**：{fmt(p['stage_aux']['vol_ma5_over_ma20'], 2, 'x')}",
        f"- **近 20 日区间**：{fmt(p['stage_aux']['low_20d'])} – {fmt(p['stage_aux']['high_20d'])} 元 "
        f"（前 20 日 {fmt(p['stage_aux']['low_prev_20d'])} – {fmt(p['stage_aux']['high_prev_20d'])} 元）",
        "",
        "**均线序列（近 %d 个交易日）**" % show,
        "",
        "| 日期 | 收盘 | MA5 | MA12 | MA72 | 排列 |",
        "|------|------|-----|------|------|------|",
    ]
    rows = load_daily(p["code"])
    dates = [r["date"] for r in rows]
    close = [float(r["close"]) for r in rows]
    ma = {n: sma(close, n) for n in QK_WINDOWS}
    for i in range(max(0, len(dates) - show), len(dates)):
        t, _ = classify_alignment(ma[5][i], ma[12][i], ma[72][i])
        L.append(f"| {dates[i]} | {close[i]:.2f} | {fmt(ma[5][i])} | {fmt(ma[12][i])} | "
                 f"{fmt(ma[72][i])} | {t} |")
    L += [
        "",
        "> ⚠️ 5/12/72 为九法所需均线，原文见 `SRC-20261129-QK-002`「移動平均：72多、12多、5多　屬於上漲多頭格局」；20/60 为阶段辅助口径（自建）。",
        "> 排列/斜率阈值均为脚本约定。均线只描述已发生的位置关系，**不构成入场依据**（R6）。",
        "<!-- MA_LINES:END -->",
    ]
    return "\n".join(L)


def patch_page(page: Path, md: str) -> bool:
    if not page.exists():
        return False
    txt = page.read_text(encoding="utf-8")
    begin, end = "<!-- MA_LINES:BEGIN", "<!-- MA_LINES:END -->"
    i, j = txt.find(begin), txt.find(end)
    if i < 0 or j < 0:
        return False
    page.write_text(txt[:i] + md + txt[j + len(end):], encoding="utf-8")
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("code", nargs="?", default="002241")
    ap.add_argument("--date", help="指定交易日 YYYY-MM-DD，默认最后一根")
    ap.add_argument("--show", type=int, default=10, help="页面里列出最近 N 根序列")
    ap.add_argument("--page", help="把均线表写入该页面的 MA_LINES 标记区段")
    args = ap.parse_args()

    p, json_path = build(args.code, args.date)
    s, a, c = p["snapshot"], p["alignment"], p["cross"]
    print(f"[{args.code}] {p['date']} 均线（前复权收盘 SMA）")
    for k in ("ma5", "ma12", "ma72", "ma20", "ma60"):
        v = s[k]
        print(f"  {k.upper():5s} {fmt(v['value'])} 元  斜率5日 {fmt(v['slope_5d_pct'],2,'%'):>8s}"
              f"  偏离 {fmt(v['price_vs_pct'],2,'%'):>7s}")
    print(f"  排列：{a['tag']} — {a['detail']}" + (f"（自 {a['since']}）" if a.get('since') else ""))
    for key, label in (("ma5_ma12", "MA5×MA12"), ("ma12_ma72", "MA12×MA72")):
        x = c.get(key)
        print(f"  {label} 最近交叉：" + (f"{x['type']} @ {x['date']}（{x['bars_ago']} 根前）" if x else "无"))
    print(f"  量能比 MA5/MA20：{fmt(p['stage_aux']['vol_ma5_over_ma20'],2,'x')}")
    print(f"  覆盖：{p['coverage']['bars']} 根，MA72 自 {p['coverage']['ma72_first_valid_date']} 起有效")
    print(f"  → {OUT_DIR / f'{args.code}-ma.csv'} / {json_path.name}")

    if args.page:
        ok = patch_page(Path(args.page), emit_markdown(p, args.show))
        print(("  ✅ 已写入页面标记区：" if ok else "  ⚠️ 页面无 MA_LINES 标记，未写入：") + args.page)


if __name__ == "__main__":
    main()
