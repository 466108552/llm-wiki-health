#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""指数日操作关键价位排序地图（000001 / 399001）。

对标单股日操作页的关键价位地图（600309-万华化学.md §四），把 8 类关键价位
按价格从高到低排序成阶梯，标出每档相对现价的百分比与含义：

  ZG / ZD  = 缠论中枢上沿 / 下沿（线段中枢主口径，线段不足降级笔中枢并标注）
  M5/M12/M72 = 日线均线（与全局九法脚本同口径，非周线）
  压力线/支撑线 = tight 选线（auto 页内嵌 daily 末根 res/sup）
  现价 = 日线 raw 末根收盘（管线基准，非盘中）

口径纪律（R1/R5/R6）：
  - 指数无主力资金行为假设；ZG/ZD 只登记结构事实，不判买卖点
  - 中枢窗口近 500 根（对齐个股 ~503 根口径），线段不足 3 段时降级笔中枢并标注
  - 所有价位只作结构定位，非买卖建议

用法：
  python3 scripts/build_index_daily_levels.py
输出：
  wiki/06-invest/13-market-views/index-daily-levels.md
"""
import sys
import json
import re
from pathlib import Path

KB = Path(__file__).resolve().parents[1]
INV = KB / "wiki" / "06-invest"
BASE = INV / "04-meta" / "price-model"
VIEWS = INV / "13-market-views"
sys.path.insert(0, str(KB / "scripts"))
import build_chan_structure as B  # noqa: E402

SYMS = [("000001", "上证指数"), ("399001", "深证成指")]
WINDOW = 500  # 对齐个股 ~503 根口径


def calc_center(rows: list[dict]) -> tuple[dict | None, dict | None, str]:
    """近 WINDOW 根日线算线段中枢（主）+ 笔中枢（辅），返回 (SC, CC, 采用口径说明)。"""
    bars = [{"date": r["date"], "open": r["open"], "close": r["close"],
             "high": r["high"], "low": r["low"],
             "volume_lots": int(r.get("volume", 0))} for r in rows[-WINDOW:]]
    merged = B.merge_inclusive(bars)
    frac = B.find_fractals(merged)
    strokes = B.build_strokes(frac, min_gap=4)
    segs = B.build_segments(strokes)
    sc = B.build_segment_centers(segs)
    cc = B.build_centers(strokes)
    if sc:
        return sc[-1], (cc[-1] if cc else None), "线段中枢（主口径）"
    if cc:
        return None, cc[-1], "笔中枢（降级·线段不足3段）"
    return None, None, "无中枢（样本内笔不足）"


def collect(sym: str, name: str) -> dict:
    raw = json.loads((BASE / f"{sym}-daily-2010-raw.json").read_text())
    rows = raw["rows"]
    last = rows[-1]
    close = last["close"]
    close_date = last["date"]
    cl = [r["close"] for r in rows]
    ma = {n: round(sum(cl[-n:]) / n, 2) for n in (5, 12, 72)}

    sc, cc, ctype = calc_center(rows)
    c = sc or cc
    if c:
        zg, zd = c["zg"], c["zd"]
        cspan = f'{c["start_date"]}～{c["end_date"]}'
        cn = c.get("segment_count") or c.get("stroke_count")
        cw = c["width_pct"]
    else:
        zg = zd = None
        cspan, cn, cw = "—", "—", "—"

    # tight 选线：从 auto 页内嵌 daily 末根取
    html = (VIEWS / f"{sym}-rolling-trendline-auto.html").read_text()
    m = re.search(r"const D = (\{.*?\});\n", html, re.S)
    D = json.loads(m.group(1))
    dl = D["daily"][-1]
    res, sup = dl["res"], dl["sup"]
    res_seg, sup_seg = dl.get("res_seg", ""), dl.get("sup_seg", "")

    # 8 类关键价位
    items = [
        {"key": "压力线", "val": res, "tag": "动态压制", "src": f"tight选线 [{res_seg}]"},
        {"key": "ZG 中枢上沿", "val": zg, "tag": "结构转强确认", "src": f"{ctype} {cspan}"},
        {"key": "MA72", "val": ma[72], "tag": "九法阶段分水岭", "src": "日线MA72"},
        {"key": "MA12", "val": ma[12], "tag": "中短期均线", "src": "日线MA12"},
        {"key": "MA5", "val": ma[5], "tag": "短期均线", "src": "日线MA5"},
        {"key": "支撑线", "val": sup, "tag": "动态支撑", "src": f"tight选线 [{sup_seg}]"},
        {"key": "ZD 中枢下沿", "val": zd, "tag": "结构恶化确认", "src": f"{ctype} {cspan}"},
    ]
    items = [x for x in items if x["val"] is not None]
    for x in items:
        x["pct"] = round((x["val"] / close - 1) * 100, 2)
    items.sort(key=lambda x: -x["val"])
    return {
        "sym": sym, "name": name, "close": close, "close_date": close_date,
        "ma": ma, "center": {"zg": zg, "zd": zd, "type": ctype, "span": cspan,
                             "n": cn, "width_pct": cw},
        "res": res, "sup": sup, "res_seg": res_seg, "sup_seg": sup_seg,
        "items": items, "window": WINDOW, "bars": len(rows),
    }


def anchor(pct: float) -> str:
    a = abs(pct)
    if a < 1:
        return "贴身（<1%）"
    if a < 3:
        return "近端（1~3%）"
    if a < 8:
        return "中距（3~8%）"
    return "远端（>8%）"


def render(data: list[dict]) -> str:
    L = []
    A = L.append
    A("---")
    A('title: "上证/深成指数 · 日操作关键价位排序地图"')
    A("aliases: [指数日操作价位地图, 两指数关键价位排序, 000001-399001价位阶梯]")
    A("tags: [kind:view, invest:screening, qk:applied, freq:week]")
    A("cssclasses: [sticky-table]")
    A("created: 2026-12-04")
    A("updated: 2026-12-04")
    A("status: published")
    A("type: view")
    A("layer: L5")
    A("domain: general")
    A("member: family")
    A("---")
    A("")
    A("> [!NOTE] 两指数按单股日操作同口径，把 ZG/ZD（缠论中枢上下沿）、M5/M12/M72（日线均线）、压力线/支撑线（tight 选线）、现价 8 类关键价位按价格从高到低排序成阶梯地图；指数无主力行为假设，只作结构定位、非买卖建议（R1/R5/R6）。")
    A("")
    A("## 一、口径对齐单股日操作")
    A("")
    A("| 指标 | 定义 | 本页口径 | 单股（600309）对照 |")
    A("|------|------|----------|--------------------|")
    A("| ZG / ZD | 缠论中枢上沿/下沿 | 近 500 根日线，线段中枢主口径，不足降级笔中枢 | 线段中枢 ZD62.66–ZG71.20（9 线段） |")
    A("| M5 / M12 / M72 | 短期/中期/长期均线 | 日线收盘 MA5/12/72（非周线） | 日线 MA5 69.09 / MA12 68.91 / MA72 70.93 |")
    A("| 压力线 / 支撑线 | 动态趋势线 | tight 选线（auto 页 daily 末根 res/sup） | 单股页同款 tight 选线 |")
    A("| 现价 | 基准价 | 日线 raw 末根收盘 2026-12-03（非盘中） | 68.72（当时收盘） |")
    A("")
    A("> [!warning] 指数 vs 个股的结构差异：`000001` 近 500 根仅 2 段，**无法形成线段中枢**，ZG/ZD 降级为笔中枢（辅口径）；`399001` 有 6 段、可出线段中枢（取最后一段 3 线段中枢）。两者中枢级别不同，**不可横向比中枢强弱**。指数中枢 ZG/ZD 距现价普遍 >8%（远端），而单股万华 ZG/ZD 就在现价 ±3~9% 内——反映指数当前处在中期中枢下沿之外，不是贴身结构位。")
    A("")
    for d in data:
        A(f'## 二·{data.index(d)+1} {d["name"]} {d["sym"]} · 关键价位阶梯')
        A("")
        unit = "线段" if "线段中枢" in d["center"]["type"] else "笔"
        A(f'基准现价 **{d["close"]:.2f}**（{d["close_date"]} 收盘）｜中枢口径：{d["center"]["type"]}'
          f'（{d["center"]["span"]}，{d["center"]["n"]} {unit}，宽 {d["center"]["width_pct"]}%）')
        A("")
        A("```")
        # 现价在阶梯中的位置
        insert = next((i for i, x in enumerate(d["items"]) if x["val"] < d["close"]), len(d["items"]))
        for i, x in enumerate(d["items"]):
            if i == insert:
                A(f'{"":>10} ──────── 现价 {d["close"]:.2f} ────────')
            A(f'{x["val"]:10.2f}  {x["pct"]:+6.2f}%  {x["key"]:<12s}  {x["tag"]:<10s}  [{anchor(x["pct"])}]')
        if insert == len(d["items"]):
            A(f'{"":>10} ──────── 现价 {d["close"]:.2f} ────────')
        A("```")
        A("")
        A("| 价位 | 相对现价 | 指标 | 含义 | 来源 |")
        A("|------|----------|------|------|------|")
        for x in d["items"]:
            star = " ★" if x["key"] in ("ZG 中枢上沿", "ZD 中枢下沿") else ""
            A(f'| {x["val"]:.2f} | {x["pct"]:+.2f}% | {x["key"]}{star} | {x["tag"]} | {x["src"]} |')
        A(f'| **{d["close"]:.2f}** | 0.00% | **现价（基准）** | 末根收盘 | {d["close_date"]} |')
        A("")
        # 自动结论
        above = [x for x in d["items"] if x["val"] > d["close"]]
        below = [x for x in d["items"] if x["val"] < d["close"]]
        near_above = min(above, key=lambda x: x["pct"]) if above else None
        near_below = max(below, key=lambda x: x["pct"]) if below else None
        if near_above and near_below:
            A(f'**读图**：现价上方最近一档是 **{near_above["key"]} {near_above["val"]:.2f}**（+{near_above["pct"]:.2f}%，{anchor(near_above["pct"])}），'
              f'下方最近一档是 **{near_below["key"]} {near_below["val"]:.2f}**（{near_below["pct"]:.2f}%，{anchor(near_below["pct"])}）。')
        # 现价相对中枢的结构位置
        if d["center"]["zg"] and d["center"]["zd"]:
            c = d["close"]
            zg, zd = d["center"]["zg"], d["center"]["zd"]
            if c > zg:
                pos, meaning = "中枢上方", "已站上 ZG，结构转强区（中枢对现价构成支撑）"
            elif c < zd:
                pos, meaning = "中枢下方", "已跌破 ZD，结构恶化区（中枢对现价构成压制，ZD 变压力）"
            else:
                pctl = (c - zd) / (zg - zd) * 100
                pos, meaning = f"中枢内 {pctl:.0f}% 分位", "仍在中枢区间内震荡"
            A(f'**现价 vs 中枢**：现价 {c:.2f} 位于 **{pos}**（ZD {zd:.2f} / ZG {zg:.2f}）—— {meaning}。')
            A("")
    A("## 三、纪律与边界")
    A("")
    A("- 价位阶梯只是**结构定位坐标**：每档标注的是「到了这个价位意味着什么结构状态」，不是「到价就买卖」——三类买卖点须人工看图确认（R5）。")
    A("- ZG/ZD 级别不同（上证笔中枢 / 深成线段中枢），**不可横向比两指数中枢强弱**；tight 压力/支撑是长周期线段（标签年份可追到 2013/2014），当下贴身度以百分比为准。")
    A("- 近 500 根窗口对齐个股口径；指数波动小于个股，线段数偏少是数据事实，降级笔中枢已如实标注，不臆造线段中枢。")
    A("- 现价取 2026-12-03 收盘（管线基准）；12-04 盘中价需收盘后重跑管线再更新，本页不混入未收盘数据。")
    A("- 非买卖建议 R1/R5/R6。")
    A("")
    A("## 关联")
    A("")
    A("- [[wiki/06-invest/13-market-views/000001-rolling-trendline-auto|上证指数滚动趋势线]] · [[wiki/06-invest/13-market-views/399001-rolling-trendline-auto|深证成指滚动趋势线]]")
    A("- [[wiki/06-invest/11-qiankun/03-entry/600309-万华化学|万华化学单股日操作（价位地图样板）]] · [[wiki/06-invest/11-qiankun/01-concepts/trendline-resistance-support|压力线支撑线原理]]")
    A("")
    return "\n".join(L)


def main():
    data = [collect(s, n) for s, n in SYMS]
    out = VIEWS / "index-daily-levels.md"
    out.write_text(render(data), encoding="utf-8")
    payload = {d["sym"]: d for d in data}
    (BASE / "index-daily-levels.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    for d in data:
        print(f'{d["sym"]} {d["name"]} 现价={d["close"]:.2f} 口径={d["center"]["type"]} '
              f'ZG={d["center"]["zg"]} ZD={d["center"]["zd"]} '
              f'压={d["res"]:.2f} 撑={d["sup"]:.2f} 档位={len(d["items"])}')
    print(f"完成 → {out}")


if __name__ == "__main__":
    main()
