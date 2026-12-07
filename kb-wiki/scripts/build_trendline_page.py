#!/usr/bin/env python3
"""PL-TRENDROLL-001 S9 标准页面生成器：任意个股 → 一份版式固定的滚动趋势线分析页。

600309 / 600406 两份 HTML 是**手写**的（一份 384 行、一份 224 行，改一次要动几十处），
换第三只股票时必然重写 → 复刻成本最高的环节就在这里。本脚本把页面抽象成 8 个固定板块：

    ① 口径声明 + KPI                     ② L1 三要素图（合成K线蜡烛 + 相邻端点折线）
    ③ L2 候选池卡（池构成 + 池≠折线）      ④ L3 主图（真实交易日 + 动态双线 + 买卖点）
    ⑤ 净值 vs 买入持有                    ⑥ 结构漏斗 + 8 项机械验收
    ⑦ near 全档（含边际笔/平滑/前后段）     ⑧ 分年统计 + 逐笔交易

换标的时**只换数据，不换版式**。数据全部来自 run_trendline_pipeline 的同一套函数，
所以页面上每个数字都能由 --stage check/full 的命令复现。

用法：
    # 单独出页（自己算结构+回测）
    python3 build_trendline_page.py --symbol 600406 --name 国电南瑞 --pair 1,4 --near 20

    # 管线一条龙（推荐）
    python3 run_trendline_pipeline.py --symbol 600406 --stage all --pair 1,4 --near 20

非买卖建议 R1/R5/R6。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "scripts"))

import run_trendline_pipeline as PL  # noqa: E402

VIEWS = BASE / "wiki/06-invest/13-market-views"
META = PL.META

# 7 档离场口径的一句话定义（boundary 与第⑨板块共用，换标的不变）
_EXIT_LABEL = {
    "006": "近压制 + 死叉M12（依赖线距，常死扛）",
    "007": "006 + 收盘跌破支撑",
    "008": "006 + 死叉M72 无条件",
    "009a": f"死叉M12 且（放量≥{PL.FROZEN['exit_vol_th']} 或 M12 向下 W={PL.FROZEN['exit_m12_window']}），不含 M72",
    "009": "死叉M12 过滤 + 死叉M72 无条件",
    "009a+s": "009a + 收盘跌破支撑",
    "全开": "009a + 死叉M72 + 跌破支撑",
}


# ══════════════════════════════════════════════════════════════════════════
# 数据装配：一次算完，页面 / JSON / 终端共用同一份结果
# ══════════════════════════════════════════════════════════════════════════
def _split_trades(trades, cut="2020-01-01"):
    """前后段拆分（S7 证据③）：入场日 < cut 为前段。"""
    def pack(ts):
        n = len(ts)
        if not n:
            return {"n": 0, "win": 0.0, "sum_r": 0.0}
        return {"n": n, "win": round(100 * sum(1 for t in ts if t["r"] > 0) / n, 1),
                "sum_r": round(sum(t["r"] for t in ts), 2)}
    return pack([t for t in trades if t["e"] < cut]), pack([t for t in trades if t["e"] >= cut])


def _near_rows(raw, lines, hq, pair, lo, hi, cut="2020-01-01"):
    """near 逐 1% 扫描 + ±2 邻域平滑 + 边际笔（新放进来的交易质量）。"""
    rows = []
    for k in range(lo, hi + 1):
        r = PL.run_backtest(raw, lines, hq, near=k, pair=pair, or3=False)
        m = PL.metrics(r)
        pre, post = _split_trades(r["trades"], cut)
        rows.append({"near": k, **m, "pre": pre, "post": post,
                     "trades": r["trades"]})

    # ±2 邻域平滑（排除单点凸起）：胜率/收益/笔数各取邻近 5 档均值
    for i, x in enumerate(rows):
        win = [r["win"] for r in rows[max(0, i - 2):i + 3]]
        ret = [r["ret"] for r in rows[max(0, i - 2):i + 3]]
        x["smooth_win"] = round(sum(win) / len(win), 1)
        x["smooth_ret"] = round(sum(ret) / len(ret), 2)

    # 边际笔：k-1 → k 新放进来那几笔的质量（正边际最后一级 = 最优档）
    # 🚨 near 放宽**不是**超集（更早入场会吞掉后续信号）：新增/消失的笔都要算出来
    for i, x in enumerate(rows):
        if i == 0:
            x["marg"] = None
            continue
        prev = rows[i - 1]
        pk = {(t["e"], t["x"]) for t in prev["trades"]}
        ck = {(t["e"], t["x"]) for t in x["trades"]}
        new_tr = [t for t in x["trades"] if (t["e"], t["x"]) not in pk]
        lost = len(pk - ck)
        x["marg"] = {
            "dn": len(x["trades"]) - len(prev["trades"]),
            "new_n": len(new_tr), "lost_n": lost,
            "new_win": round(100 * sum(1 for t in new_tr if t["r"] > 0) / len(new_tr), 1) if new_tr else None,
            "new_avg": round(sum(t["r"] for t in new_tr) / len(new_tr), 2) if new_tr else None,
            "dwin": round(x["win"] - prev["win"], 1),
            "dret": round(x["ret"] - prev["ret"], 2),
        }
    return rows


def _pick_three(rows):
    """机械挑三档（胜率 / 均衡 / 收益）。只给候选，不给结论——定档须人眼过三证据。

    胜率档 = **实测胜率最高**且平滑值不掉坑（排除单点凸起）；收益档 = 复利终值最高；
    均衡档 = **前后段胜率差最小**（证据③）里平滑胜率最高者——不用"收益+胜率排名和"，
    否则在单边有效（near 越小越好）的标的上三档会全落在扫描下界，失去区分意义。
    """
    if not rows:
        return {}
    ok = [r for r in rows if r["smooth_win"] >= r["win"] - 2.0] or rows
    by_win = sorted(ok, key=lambda r: (-r["win"], -int(r["near"])))
    by_bal = sorted(rows, key=lambda r: (abs(r["pre"]["win"] - r["post"]["win"]), -r["smooth_win"]))
    by_ret = max(rows, key=lambda r: r["ret"])
    nw, nb, nr = by_win[0]["near"], by_bal[0]["near"], by_ret["near"]
    return {"win": nw, "bal": nb, "ret": nr, "distinct": len({nw, nb, nr})}


def _pool_comp(pool):
    """候选池构成：kind × skip 计数 + 相邻/跳连拆分。"""
    comp = {"top": {}, "bottom": {}, "adj": {"top": 0, "bottom": 0},
            "jump": {"top": 0, "bottom": 0}}
    for kind in ("top", "bottom"):
        for ln in pool[kind]:
            s = str(ln["skip"])
            comp[kind][s] = comp[kind].get(s, 0) + 1
            comp["adj" if ln["skip"] == 0 else "jump"][kind] += 1
    return comp


def build_payload(symbol, name="", pair=(1, 4), near=20.0, or3=False,
                  pick="tight", ep_basis="realhl", date_basis="realdate",
                  data_dir=META, near_range=(5, 40), do_pairs=True, exit_scan=True,
                  exit_mode=None):
    """S0~S7 全算，返回页面与 JSON 共用的 payload。

    🚨 exit_mode 必须**显式传入**：run_trendline_pipeline 作为脚本运行时是 `__main__`，
    本模块 `import run_trendline_pipeline as PL` 会重新加载一份模块对象，
    两边的 EXIT_MODE 不是同一个变量（双模块陷阱）→ 只靠 PL.EXIT_MODE 会静默用默认 009a。
    """
    exit_mode = exit_mode or PL.EXIT_MODE
    PL.EXIT_MODE = exit_mode            # run_backtest 内部读模块全局，这里统一
    raw = PL.load_series(symbol, "raw", data_dir)
    hq = PL.load_series(symbol, "hfq", data_dir)
    issues = PL.check_series(raw, hq, symbol)
    st = PL.build_structure(raw, pick, ep_basis, date_basis)
    ad = PL.audit(st, raw, hq, pick, ep_basis, date_basis)
    caliber = "P1" if (pick, ep_basis, date_basis) == ("tight", "realhl", "realdate") else "P0"

    # 主档（含逐日序列，供 L3 图与净值）
    main_r = PL.run_backtest(raw, st["lines"], hq, near=near, pair=pair,
                             or3=or3, with_series=True)
    m = PL.metrics(main_r)

    # L3 / 净值序列：价格轴用不复权收盘（结构图只讲结构），净值用 hfq
    hmap = {b["date"]: b for b in hq}
    d0 = main_r["daily"][0]
    base = hmap.get(d0["date"], {}).get("close") or 1.0
    daily = []
    for d in main_r["daily"]:
        daily.append({"date": d["date"], "close": d["close"],
                      "res": d["res"], "sup": d["sup"],
                      "d_sup": d["d_sup"],
                      "nav": round(d["nav"] * 100, 2),
                      "bench": round((hmap.get(d["date"], {}).get("close") or base) / base * 100, 2),
                      # 段标识必须 A|C 全键：同 A 不同 C 是两条不同的线（只比 A 会把换线画成垂直线）
                      "res_seg": f"{d.get('res_A')}|{d.get('res_C')}",
                      "sup_seg": f"{d.get('sup_A')}|{d.get('sup_C')}"})
    # 期末强平那一笔不在 daily.nav 里（nav 只在平仓时更新）→ 末尾对齐到 KPI 的复利终值
    if daily:
        daily[-1]["nav"] = round(100 * (1 + main_r["ret"] / 100), 2)

    # near 全档
    near_rows = []
    if near_range:
        lo, hi = int(near_range[0]), int(near_range[1])
        near_rows = _near_rows(raw, st["lines"], hq, pair, lo, hi)

    # M1~M5 两两（只做① 口径）
    pair_rows = []
    if do_pairs:
        for f in range(1, 6):
            for s in range(f + 1, 6):
                r = PL.run_backtest(raw, st["lines"], hq, near=near, pair=(f, s), or3=False)
                pair_rows.append({"pair": f"M{f}×M{s}", **PL.metrics(r)})
        pair_rows.sort(key=lambda x: -x["win"])

    years = []
    if main_r["trades"]:
        import build_rolling_trendline_backtest as B
        years = B.yearly_stats(main_r["trades"])

    # S6.5 离场口径对照（标准第⑨板块）：与主档完全同源，只换出口
    exit_modes = {}
    if exit_scan:
        exit_modes = PL.scan_exit_modes(raw, st["lines"], hq, pair, near, or3, PL.EXIT_MODE)

    # 图数据瘦身：去掉 trades 内嵌（逐笔表单独给）
    near_out = [{k: v for k, v in r.items() if k != "trades"} for r in near_rows]

    return {
        "symbol": symbol, "name": name or symbol, "caliber": caliber,
        "meta": {**main_r.get("meta", {}),
                 "pick": pick, "ep_basis": ep_basis, "date_basis": date_basis,
                 "near": near, "pair": list(pair) if pair else None, "or3": or3,
                 "frozen": PL.FROZEN,
                 "range": [raw[0]["date"], raw[-1]["date"]],
                 "n_raw": len(raw), "n_hfq": len(hq),
                 "generated": __import__("datetime").date.today().isoformat()},
        "structure": st["stats"],
        "audit": ad,
        "data_issues": issues,
        "main": m,
        "daily": daily,
        "candles": [{"idx": c["idx"], "o": c["open"], "c": c["close"],
                     "h": c["high"], "l": c["low"], "date": c["cross_date"],
                     "type": c["cross_type"], "s": c["start_date"], "e": c["end_date"]}
                    for c in st["candles"]],
        "endpoints": [{"kind": e["kind"], "syn_idx": e["idx"] + 1,
                       "date": e["date"], "price": e["price"]} for e in st["syn"]["endpoints"]],
        "pool_comp": _pool_comp(st["pool"]),
        "near": near_out, "three": _pick_three(near_rows),
        "pairs": pair_rows, "years": years,
        "trades": main_r["trades"],
        "exit_modes": exit_modes,
    }


def render_page(p, out_path=None, note=""):
    """payload → 标准版式 HTML（版式与标的无关）。"""
    sym, name = p["symbol"], p["name"]
    m, s = p["main"], p["structure"]
    out_path = Path(out_path) if out_path else (VIEWS / f"{sym}-rolling-trendline-auto.html")

    def cls(v):
        return "up" if v > 0 else ("dn" if v < 0 else "")

    def pct(v, sign=True):
        return f"{v:+.2f}%" if sign else f"{v:.2f}%"

    # ── 口径声明 ───────────────────────────────────────────────
    pair = p["meta"]["pair"]
    pair_s = f"M{pair[0]}×M{pair[1]}" if pair else "MA5×M12"
    meth = "只做①（近支撑 + 金叉" + pair_s + "）" if not p["meta"]["or3"] else \
           f"三条 OR（①近支撑+金叉{pair_s} / ②金叉M12放量 / ③金叉M72放量）"
    ex_mode = (p.get("exit_modes") or {}).get("meta", {}).get("main_mode") or PL.EXIT_MODE
    ex_label = _EXIT_LABEL.get(ex_mode, ex_mode)
    boundary = (
        f"标的 <b>{sym} {name}</b>｜口径 <b>{p['caliber']}</b>（pick={p['meta']['pick']} / "
        f"ep={p['meta']['ep_basis']} / date={p['meta']['date_basis']}）｜"
        f"M5×M72 交叉 → 合成K线 <b>{s['n_syn']}</b> 根（不做包含处理）→ 分型 {s['n_fractal']} → "
        f"笔 {s['n_stroke']} → 端点 <b>{s['n_ep_syn']}</b> → ABC <b>{s['n_abc']}</b> → "
        f"候选池 <b>{s['pool_top'] + s['pool_bottom']}</b> 条｜主档入场：{meth}｜"
        f"离场口径 <b>{ex_mode}</b>：{ex_label}｜收益 hfq、信号 raw、单边成本 0.1%｜"
        f"数据 {p['meta']['range'][0]}~{p['meta']['range'][1]}，交易 2012 起｜"
        f"near=<b>{p['meta']['near']}%</b>"
    )

    # ── KPI ───────────────────────────────────────────────────
    kpis = "".join([
        f'<div class="kpi"><div class="v">{m["n"]} 笔</div><div class="l">主档笔数</div></div>',
        f'<div class="kpi"><div class="v">{m["win"]}%</div><div class="l">胜率</div></div>',
        f'<div class="kpi"><div class="v {cls(m["ret"])}">{pct(m["ret"])}</div>'
        f'<div class="l">收益(hfq)</div></div>',
        f'<div class="kpi"><div class="v {cls(m["bench"])}">{pct(m["bench"])}</div>'
        f'<div class="l">买入持有</div></div>',
        f'<div class="kpi"><div class="v">{m["mdd"]}%</div><div class="l">最大回撤</div></div>',
        f'<div class="kpi"><div class="v">{m["expo"]}%</div><div class="l">在场时间</div></div>',
    ])

    # ── L1 自检 ───────────────────────────────────────────────
    n_top = sum(1 for e in p["endpoints"] if e["kind"] == "top")
    n_bot = len(p["endpoints"]) - n_top
    n_seg = (n_top - 1) + (n_bot - 1)
    n_parti = 2 * len(p["endpoints"]) - 4
    l1_check = (f"端点 <b>{len(p['endpoints'])}</b>（顶 {n_top} + 底 {n_bot}）；"
                f"段数 = (顶−1)+(底−1) = <b>{n_seg}</b>；"
                f"参与次数 = 2n−4 = <b>{n_parti}</b>（<b>不是</b> {2 * len(p['endpoints'])}）")

    # ── L2 池构成 ─────────────────────────────────────────────
    comp = p["pool_comp"]
    pool_rows = ""
    for kind, label in (("top", "顶-顶（压制）"), ("bottom", "底-底（支撑）")):
        d = comp[kind]
        cells = "".join(f"<td>{d.get(str(k), 0)}</td>" for k in range(PL.FROZEN["pool_max_skip"] + 1))
        pool_rows += (f"<tr><td>{label}</td>{cells}<td>{sum(d.values())}</td></tr>")
    n_pool = sum(sum(d.values()) for d in (comp["top"], comp["bottom"]))
    n_adj = comp["adj"]["top"] + comp["adj"]["bottom"]
    n_jump = comp["jump"]["top"] + comp["jump"]["bottom"]

    # ── 验收表 ────────────────────────────────────────────────
    audit_rows = "".join(
        f'<tr><td>{"✅" if a["pass"] else "❌"} {a["name"]}</td>'
        f'<td class="{"" if a["pass"] else "dn"}">{a["detail"]}</td></tr>' for a in p["audit"])
    n_fail = sum(1 for a in p["audit"] if not a["pass"])

    # ── near 表 ───────────────────────────────────────────────
    near_rows = ""
    for r in p["near"]:
        mg = r.get("marg")
        mg_s = "—" if not mg else f'{mg["dn"]:+d} / {mg["dwin"]:+.1f}pp'
        pre, post = r["pre"], r["post"]
        near_rows += (
            f'<tr><td>{r["near"]}%</td><td>{r["n"]}</td><td>{r["win"]}%</td>'
            f'<td class="{cls(r["ret"])}">{pct(r["ret"])}</td><td>{r["mdd"]}%</td>'
            f'<td>{r["avg_trade"]}%</td>'
            f'<td>{pre["n"]} / {pre["win"]}% / <span class="{cls(pre["sum_r"])}">{pct(pre["sum_r"])}</span></td>'
            f'<td>{post["n"]} / {post["win"]}% / <span class="{cls(post["sum_r"])}">{pct(post["sum_r"])}</span></td>'
            f'<td>{mg_s}</td><td>{r["smooth_win"]}%</td></tr>')
    three = p["three"]
    three_s = ""
    if three:
        three_s = (f"机械候选：胜率档 <b>{three['win']}%</b> / 均衡档 <b>{three['bal']}%</b> / "
                   f"收益档 <b>{three['ret']}%</b> —— 仅为候选，定档必须人眼过三证据"
                   f"（参数平原 + 边际笔质量 + 前后段一致）。")
        if three.get("distinct", 3) < 3:
            three_s += (f' <span class="badge" style="background:#fff0f0;color:#d64545">'
                        f'⚠️ 三档重合 {three["distinct"]}/3：该标的呈现「闸门越严越好」的单边形态，'
                        f'最优档贴近扫描下界 → 把 --scan 下界下移（如 1-40）重跑，'
                        f'或明确报出「near 下界敏感性」而不是硬凑三档。</span>')

    # ── 组合表 ────────────────────────────────────────────────
    pair_block = ""
    if p["pairs"]:
        rows = "".join(
            f'<tr><td>{x["pair"]}</td><td>{x["n"]}</td><td>{x["win"]}%</td>'
            f'<td class="{cls(x["ret"])}">{pct(x["ret"])}</td><td>{x["mdd"]}%</td>'
            f'<td>{x["avg_hold"]}</td></tr>' for x in p["pairs"])
        pair_block = (
            '<div class="card"><h2>只做①：M1~M5 两两组合（按胜率降序）</h2>'
            '<div class="note">10 组同源切片，n≈60~90 时胜率 95%CI 宽 ±15pp，组间差异通常不显著，'
            '只作方向性证据；胜率最高的组合不要直接当主档。</div>'
            '<div class="tblwrap"><table><thead><tr><th>均线对</th><th>笔数</th><th>胜率</th>'
            f'<th>收益</th><th>回撤</th><th>平均持仓</th></tr></thead><tbody>{rows}</tbody></table></div></div>')

    # ── 分年 / 逐笔 ───────────────────────────────────────────
    year_rows = "".join(
        f'<tr><td>{y["year"]}</td><td>{y["n"]}</td><td>{y["win"]}%</td>'
        f'<td class="{cls(y["sum_r"])}">{pct(y["sum_r"])}</td></tr>' for y in p["years"])
    trade_rows = "".join(
        f'<tr><td>{t["e"]}</td><td>{t["ep"]}</td><td>{t["x"]}</td><td>{t["xp"]}</td>'
        f'<td>{t["d"]}</td><td class="{cls(t["r"])}">{pct(t["r"])}</td>'
        f'<td>{t.get("esrc") or "—"}</td><td>{t.get("reason") or "—"}</td>'
        f'<td>{t.get("entry_ds") if t.get("entry_ds") is not None else "—"}</td></tr>'
        for t in p["trades"])

    data_json = json.dumps({"daily": p["daily"], "candles": p["candles"],
                            "endpoints": p["endpoints"], "trades": p["trades"],
                            "near": p["near"]}, ensure_ascii=False, separators=(",", ":"))

    # ── S6.5 离场口径对照（标准第⑨板块）─────────────────────────
    # 数据来自 build_payload 的 exit_modes（与主档同源，只换出口）；
    # 等价档 / 主档排名 / 结论全部由页面 JS 按数字动态识别，不写死任何标的的结论。
    em = p.get("exit_modes") or {}
    exit_json = json.dumps(em, ensure_ascii=False, separators=(",", ":"))
    exit_block = ""
    if em.get("rows"):
        exit_block = (
            '<div class="card" id="excard"><h2>⑨ 离场口径对照：固定入场，只换出口（PL-TRENDROLL-001 S6.5）</h2>'
            '<div class="note">固定项：<b>画法</b>（skip≤' + str(PL.FROZEN["pool_max_skip"]) + ' 跳连池 + '
            + p["meta"]["pick"] + ' 选线）、<b>入场</b>（'
            + meth + "，near=" + str(p["meta"]["near"]) + '%）、<b>收益口径</b>（hfq 后复权，成本单边 0.1%）。'
            '<b>唯一变量是离场</b>。高亮行 = 本页当前主档；下方 KPI / 逐笔 / 净值 / 分年 / near 表都按它计算。</div>'
            '<div class="tblwrap" style="max-height:none"><table><thead><tr><th>#</th><th>离场口径</th><th>笔数</th>'
            '<th>胜率</th><th>收益</th><th>回撤</th><th>收益÷回撤</th><th>超额</th><th>均持仓</th><th>最长</th>'
            '<th>2020+ 笔</th><th>2020+ 胜率</th></tr></thead><tbody id="exrows"></tbody></table></div>'
            '<div class="note" id="exnote"></div>'
            '<div class="boundary" style="margin:10px 0" id="expick"></div>'
            '<h3>① 主档按离场原因拆解</h3>'
            '<div class="tblwrap" style="max-height:none"><table><thead><tr><th class="l">离场原因</th><th>笔数</th>'
            '<th>胜率</th><th>平均单笔</th><th>合计贡献</th><th>均持仓</th></tr></thead>'
            '<tbody id="exreason"></tbody></table></div>'
            '<div class="note" id="exrnote">「合计贡献」是单笔收益直接相加（<b>非复利</b>），只用来比各出口的相对贡献，不等于期末收益。</div>'
            '<h3>② 阈值敏感性：离场参数是被拟合出来的吗</h3>'
            '<div class="tblwrap" style="max-height:none"><table><thead><tr><th class="l">放量阈值 <code>exit_vol_th</code></th>'
            '<th class="l">M12 方向窗口 <code>exit_m12_window</code></th></tr></thead><tbody>'
            '<tr><td class="l" id="exvol"></td><td class="l" id="exwin"></td></tr></tbody></table></div>'
            '<div class="note" id="exsensnote"></div>'
            '<div class="diagbox" style="margin-top:14px" id="exbox"></div></div>')

    html = _TEMPLATE
    for k, v in {
        "__SYM__": sym, "__NAME__": name, "__BOUNDARY__": boundary, "__KPIS__": kpis,
        "__METH__": meth, "__PAIR__": pair_s, "__L1CHECK__": l1_check, "__NPOOL__": str(n_pool),
        "__NADJ__": str(n_adj), "__NJUMP__": str(n_jump), "__POOLROWS__": pool_rows,
        "__AUDIT_ROWS__": audit_rows, "__NFAIL__": str(n_fail),
        "__NEAR_ROWS__": near_rows, "__THREE__": three_s, "__PAIR_BLOCK__": pair_block,
        "__EXIT_BLOCK__": exit_block,
        "__YEAR_ROWS__": year_rows, "__TRADE_ROWS__": trade_rows,
        "__NT__": str(n_top), "__NB__": str(n_bot), "__NSEG__": str(n_seg),
        "__NPARTI__": str(n_parti), "__NEPS__": str(len(p["endpoints"])),
        "__STRUCT__": json.dumps(p["structure"], ensure_ascii=False),
        "__NOTE__": note, "__GENDATE__": p["meta"]["generated"],
        "__DATA__": data_json, "__EXITDATA__": exit_json,
    }.items():
        html = html.replace(k, v)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html, encoding="utf-8")
    return out_path


# ══════════════════════════════════════════════════════════════════════════
# 模板（版式固定，换标的只换 __XX__ 占位）
# ══════════════════════════════════════════════════════════════════════════
_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>__SYM__ __NAME__ · rolling-trendline（PL-TRENDROLL-001 标准页）</title>
<script src="https://cdn.jsdelivr.net/npm/echarts@5.5.0/dist/echarts.min.js"></script>
<style>
:root{--bg:#f7f9fc;--card:#fff;--ink:#1f2733;--muted:#6b7688;--line:#e5e9f0;--blue:#2b5cff;--red:#d64545;--green:#2fa96b}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif;font-size:14px;line-height:1.55}
.wrap{max-width:1400px;margin:0 auto;padding:24px 28px 60px}h1{font-size:23px;margin:0 0 6px}.sub{color:var(--muted);font-size:13px;margin-bottom:16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px 20px;margin-bottom:16px;box-shadow:0 2px 10px rgba(30,50,90,.04)}
.boundary{background:#fff8ec;border:1px solid #f3dfb8;border-radius:8px;padding:11px 14px;font-size:13px;color:#7a5a20}
.kpis{display:grid;grid-template-columns:repeat(6,1fr);gap:12px;margin:14px 0}
.kpi{background:#f9fbff;border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.kpi .v{font-size:20px;font-weight:700;color:var(--blue)}.kpi .l{font-size:12px;color:var(--muted);margin-top:3px}
.chart{height:440px;margin-top:8px}.tblwrap{overflow:auto;max-height:520px;border:1px solid var(--line);border-radius:8px}
table{border-collapse:collapse;width:100%;font-size:13px}th{position:sticky;top:0;background:#eef3fb;z-index:1;padding:8px 10px;text-align:left;white-space:nowrap;border-bottom:1px solid var(--line)}
td{padding:7px 10px;border-bottom:1px solid #eef1f6;white-space:nowrap}tbody tr:nth-child(even){background:#fafbfd}
.hl{background:#fff6e8 !important;font-weight:600}.badge{display:inline-block;padding:2px 7px;border-radius:5px;font-size:11px;font-weight:600}
.up{color:var(--red)}.dn{color:var(--green)}
.note{font-size:12px;color:var(--muted);margin-top:8px}.disc{font-size:12px;color:var(--muted);border-top:1px solid var(--line);padding-top:14px;margin-top:24px}
.diagbox{background:#fff5f5;border:1px solid #f3c9c9;border-radius:8px;padding:11px 14px;font-size:13px;color:#8a3535}
h2{font-size:16px;margin:0 0 12px}h3{font-size:14px;margin:18px 0 8px}
.tag{display:inline-block;background:#eef3fb;border:1px solid #d6e0f5;color:#2b5cff;border-radius:6px;padding:1px 7px;font-size:11px;font-weight:600;margin-right:6px}
.fact{background:#fff8ec;border:1px solid #f3dfb8;border-radius:8px;padding:11px 14px;font-size:13px;color:#7a5a20;margin-top:14px;line-height:1.75}
.dead{background:#fff2f2;border:1px solid #f2c9c9;border-radius:8px;padding:11px 14px;font-size:13px;color:#8c3535;margin-top:12px;line-height:1.75}
</style></head><body><div class="wrap">
<h1>__SYM__ __NAME__ · rolling-trendline 长周期结构</h1>
<div class="sub">标准页（PL-TRENDROLL-001 S9 生成，__GENDATE__）｜三层：L1 画线 → L2 选线 → L3 结果图｜非买卖建议 R1/R5/R6</div>
<div class="boundary">__BOUNDARY__</div>
<div class="kpis">__KPIS__</div>

<div class="card"><h2>八项机械验收</h2>
<div class="note">任一 ❌ → 结论不可用（先把数据/口径修好再跑回测）。本页 __NFAIL__ 项未通过。</div>
<div class="tblwrap"><table><thead><tr><th>断言</th><th>实测</th></tr></thead><tbody>__AUDIT_ROWS__</tbody></table></div></div>

<div class="card"><h2>L1 画线：合成K线(OHLC 蜡烛) + 端点 + 顶顶相连 / 底底相连</h2>
<div class="note">横轴 = <b>合成K线序号</b>（1~__NEPS__ 所在坐标系，非交易日）。每根蜡烛 = 一次 M5×M72 交叉：
<b>金叉</b>=前低开后高收（红）、<b>死叉</b>=前高开后低收（绿）；不做包含处理。
端点 = 合成K线分型 → 严格老笔 gap=2 → 端点（顶 __NT__ / 底 __NB__），端点价 = 该合成K线 high/low。
橙线=顶端点相邻相连、绿线=底端点相邻相连，共 <b>__NSEG__ 段</b>；<b>__L1CHECK__</b>。滚轮缩放。</div>
<div class="chart" id="chart0" style="height:560px"></div></div>

<div class="card"><h2>L2 选线：候选线池 = __NPOOL__ 条（相邻 __NADJ__ + 跳连 __NJUMP__）</h2>
<div class="note">🚨 <b>池 ≠ 折线</b>：L1 的相邻折线只有 __NSEG__ 段（讲结构），候选池 __NPOOL__ 条（供机器逐日挑一条生效）。
同类型端点两两配对、允许跳过中间端点，skip = 中间端点数，skip ≤ 4 全入池；<b>birth = C 端点确认日</b>（无前视）。</div>
<div class="tblwrap"><table><thead><tr><th>类型</th><th>skip=0（相邻）</th><th>1</th><th>2</th><th>3</th><th>4</th><th>合计</th></tr></thead>
<tbody>__POOLROWS__</tbody></table></div>
<div class="note">逐日选线（P1=tight）：压制 = 已出生顶线中「线价 ≥ 收盘」的<b>最低</b>一条；支撑镜像；硬约束 压制 ≥ 支撑。
P0=hits（过端点最多，历史口径，仅对照）。</div></div>

<div class="card"><h2>L3 结果图：价格 + 动态压制/支撑 + 买卖点（横轴=真实交易日）</h2>
<div class="note">🚨 横轴与 L1 不同（L1 是合成K线序号，L3 是真实交易日）→ <b>两图观感天然不同，不是画错</b>。
细线=收盘价（不复权，结构图只讲结构）；橙虚线=顶链、绿虚线=底链（L1 折线还原到日期轴）；
<b>粗线</b>=当日生效的压制/支撑（换段处断开）；红▲=入场、绿▼=离场。滚轮缩放 / 底部滑块拖动。</div>
<div class="chart" id="chart1" style="height:560px"></div></div>

<div class="card"><h2>净值曲线：策略 vs 买入持有（hfq，起点 = 100）</h2>
<div class="chart" id="chart2" style="height:340px"></div>
<div class="note">主档 __METH__，near 见顶部口径声明。净值按<b>已实现收益</b>计（持仓期不记浮盈，故呈阶梯状），
末端已含期末强平那一笔 → 与 KPI 的复利终值一致。收益 hfq、成本单边 0.1%、T+1。</div></div>

<div class="card"><h2>结构漏斗</h2>
<div class="note" id="funnel"></div></div>

<div class="card"><h2>near 全档（只做① + 金叉__PAIR__，逐 1% 扫）</h2>
<div class="note">本表固定<b>只做①</b>口径（关掉 ②③ 放量分支），均线对取 __PAIR__；若主档是三条 OR，主档数字与 near 表不同源，不可直接对号。<br>列说明：<b>边际</b>=near k−1 → k 新放进来的笔数 / 胜率变化（出现「只多 1 笔且亏」即踩坏点）；
<b>平滑</b>=±2 邻域胜率均值（排除单点凸起）。__THREE__</div>
<div class="chart" id="chart3" style="height:360px"></div>
<div class="tblwrap"><table><thead><tr><th>near</th><th>笔数</th><th>胜率</th><th>收益</th><th>回撤</th>
<th>平均单笔</th><th>前段(2012-19) 笔/胜率/累计</th><th>后段(2020-) 笔/胜率/累计</th><th>边际(Δ笔/Δ胜率)</th><th>平滑胜率</th></tr></thead>
<tbody>__NEAR_ROWS__</tbody></table></div></div>

__PAIR_BLOCK__

__EXIT_BLOCK__

<div class="card"><h2>分年统计（主档）</h2>
<div class="tblwrap" style="max-height:420px"><table><thead><tr><th>年份</th><th>笔数</th><th>胜率</th><th>收益合计</th></tr></thead>
<tbody>__YEAR_ROWS__</tbody></table></div></div>

<div class="card"><h2>逐笔交易（主档）</h2>
<div class="tblwrap"><table><thead><tr><th>买入日</th><th>买入价</th><th>卖出日</th><th>卖出价</th><th>持仓日</th>
<th>收益</th><th>入场条件</th><th>离场原因</th><th>入场ds%</th></tr></thead><tbody>__TRADE_ROWS__</tbody></table></div></div>

<div class="disc">本页由 <code>scripts/build_trendline_page.py</code> 从回测 JSON 自动生成（PL-TRENDROLL-001 S9），
版式与标的无关；同源命令可复现每个数字：
<code>python3 scripts/run_trendline_pipeline.py --symbol __SYM__ --stage all --pair __PAIRARG__ --near __NEARARG__</code>。
只描述已发生的结构，不预测方向、不判背驰、不是买卖点（R1/R5/R6）。__NOTE__</div>
</div>
<script>
const D = __DATA__;
const S = __STRUCT__;
const EX = __EXITDATA__;
// 🚨 ECharts CDN 不可达时不能让图表 IIFE 抛错中断整段 script（否则表格全空）
if(typeof echarts==='undefined'){
  window.echarts={init:()=>({setOption:()=>{}})};
  document.querySelectorAll('.chart').forEach(el=>{
    el.style.height='64px';
    el.innerHTML='<div style="color:#9aa3b2;font-size:12px;padding:18px">图表需联网加载 ECharts CDN；下方表格数据不受影响</div>';
  });
}
document.getElementById('funnel').innerHTML =
  '交叉 <b>'+S.n_cross+'</b> → 合成K线 <b>'+S.n_syn+'</b> → 分型 <b>'+S.n_fractal+'</b> → 笔 <b>'+S.n_stroke+
  '</b> → 端点 <b>'+S.n_ep_syn+'</b> → ABC <b>'+S.n_abc+'</b> → 候选池 <b>'+(S.pool_top+S.pool_bottom)+
  '</b>（顶 '+S.pool_top+' + 底 '+S.pool_bottom+'）；有效线日 <b>'+S.n_line_days+'</b>，首条可用双线 <b>'+S.first_line_date+'</b>。';

/* ── L1：合成K线蜡烛 + 相邻端点折线（横轴=合成K线序号） ── */
(function(){
  const CD=D.candles, EP=D.endpoints, n=CD.length;
  const cats=CD.map((c,i)=>String(i+1));
  const ohlc=CD.map(c=>[c.o,c.c,c.l,c.h]);
  const tops=EP.filter(e=>e.kind==='top').map(e=>({x:e.syn_idx-1,v:e.price})).sort((a,b)=>a.x-b.x);
  const bots=EP.filter(e=>e.kind==='bottom').map(e=>({x:e.syn_idx-1,v:e.price})).sort((a,b)=>a.x-b.x);
  const topLine=Array(n).fill(null), botLine=Array(n).fill(null);
  tops.forEach(e=>topLine[e.x]=e.v); bots.forEach(e=>botLine[e.x]=e.v);
  echarts.init(document.getElementById('chart0')).setOption({
    animation:false,
    tooltip:{trigger:'axis',axisPointer:{type:'cross'},formatter:ps=>{
      const i=ps[0].dataIndex,c=CD[i]; if(!c) return '';
      return '#'+c.idx+' '+c.date+' '+c.type+'<br>O '+c.o+' / H '+c.h+' / L '+c.l+' / C '+c.c+'<br>前 '+c.s+' → 后 '+c.e;}},
    legend:{data:['合成K线','顶顶相连','底底相连','顶端点','底端点'],top:4,textStyle:{fontSize:11}},
    grid:{left:60,right:24,top:44,bottom:72},
    xAxis:{type:'category',data:cats,name:'合成K线序号',nameLocation:'middle',nameGap:28,
           axisLabel:{interval:4,fontSize:10}},
    yAxis:{type:'value',scale:true,name:'价格(不复权)',splitLine:{lineStyle:{type:'dashed'}}},
    dataZoom:[{type:'inside'},{type:'slider',height:18,bottom:8}],
    series:[
      {name:'合成K线',type:'candlestick',data:ohlc,
       itemStyle:{color:'#d64545',color0:'#2fa96b',borderColor:'#d64545',borderColor0:'#2fa96b'},z:3},
      {name:'顶顶相连',type:'line',data:topLine,connectNulls:true,showSymbol:false,
       lineStyle:{width:1.6,color:'#e08b2a'},silent:true,z:2},
      {name:'底底相连',type:'line',data:botLine,connectNulls:true,showSymbol:false,
       lineStyle:{width:1.6,color:'#2fa96b'},silent:true,z:2},
      {name:'顶端点',type:'scatter',data:tops.map(e=>[e.x,e.v]),symbolSize:9,itemStyle:{color:'#d64545'},z:6},
      {name:'底端点',type:'scatter',data:bots.map(e=>[e.x,e.v]),symbolSize:9,itemStyle:{color:'#2fa96b'},z:6}
    ]});
})();

/* ── L3：真实交易日 + 动态双线 + 买卖点 ── */
(function(){
  const DL=D.daily, dates=DL.map(d=>d.date);
  const close=DL.map(d=>d.close);
  // 换段断开：同一根线的段内连线，换线处插 null
  const res=[],sup=[];
  DL.forEach((d,i)=>{
    const pv=DL[i-1];
    res.push(d.res==null?null:(pv&&pv.res_seg===d.res_seg?d.res:null));
    sup.push(d.sup==null?null:(pv&&pv.sup_seg===d.sup_seg?d.sup:null));
  });
  // 首日用自身值起头
  if(DL.length){ res[0]=DL[0].res; sup[0]=DL[0].sup; }
  // L1 折线还原到日期轴
  const epTop={},epBot={};
  D.endpoints.forEach(e=>{ (e.kind==='top'?epTop:epBot)[e.date]=e.price; });
  const topChain=dates.map(d=>epTop[d]??null), botChain=dates.map(d=>epBot[d]??null);
  const buys=D.trades.map(t=>[t.e,t.ep]), sells=D.trades.map(t=>[t.x,t.xp]);
  echarts.init(document.getElementById('chart1')).setOption({
    animation:false,
    tooltip:{trigger:'axis',axisPointer:{type:'cross'}},
    legend:{data:['收盘价','顶链','底链','压制(当日)','支撑(当日)','买入','卖出'],top:4,textStyle:{fontSize:11}},
    grid:{left:60,right:24,top:44,bottom:56},
    xAxis:{type:'category',data:dates,axisLabel:{fontSize:10}},
    yAxis:{type:'value',scale:true,name:'价格(不复权)',splitLine:{lineStyle:{type:'dashed'}}},
    dataZoom:[{type:'inside'},{type:'slider',height:18,bottom:8}],
    series:[
      {name:'收盘价',type:'line',data:close,showSymbol:false,lineStyle:{width:1.2,color:'#1f2733'},z:1},
      {name:'顶链',type:'line',data:topChain,connectNulls:true,showSymbol:false,
       lineStyle:{width:1,type:'dashed',color:'#e08b2a',opacity:.65},z:2},
      {name:'底链',type:'line',data:botChain,connectNulls:true,showSymbol:false,
       lineStyle:{width:1,type:'dashed',color:'#2fa96b',opacity:.65},z:2},
      {name:'压制(当日)',type:'line',data:res,showSymbol:false,connectNulls:false,
       lineStyle:{width:2,color:'#d64545'},z:4},
      {name:'支撑(当日)',type:'line',data:sup,showSymbol:false,connectNulls:false,
       lineStyle:{width:2,color:'#2b5cff'},z:4},
      {name:'买入',type:'scatter',data:buys,symbol:'triangle',symbolSize:10,
       itemStyle:{color:'#d64545'},z:8},
      {name:'卖出',type:'scatter',data:sells,symbol:'triangle',symbolRotate:180,symbolSize:10,
       itemStyle:{color:'#2fa96b'},z:8}
    ]});
})();

/* ── 净值 ── */
(function(){
  const DL=D.daily, dates=DL.map(d=>d.date);
  echarts.init(document.getElementById('chart2')).setOption({
    animation:false,
    tooltip:{trigger:'axis',valueFormatter:v=>v==null?'—':v.toFixed(2)},
    legend:{data:['策略净值','买入持有'],top:4,textStyle:{fontSize:11}},
    grid:{left:56,right:24,top:40,bottom:40},
    xAxis:{type:'category',data:dates,axisLabel:{fontSize:10}},
    yAxis:{type:'value',scale:true,name:'净值(起点100)',splitLine:{lineStyle:{type:'dashed'}}},
    dataZoom:[{type:'inside'}],
    series:[
      {name:'策略净值',type:'line',step:'end',data:DL.map(d=>d.nav),showSymbol:false,
       lineStyle:{color:'#d64545',width:2}},
      {name:'买入持有',type:'line',data:DL.map(d=>d.bench),showSymbol:false,
       lineStyle:{color:'#6b7688',width:1.4,type:'dashed'}}
    ]});
})();

/* ── near 曲线 ── */
(function(){
  const NR=D.near, xs=NR.map(r=>r.near+'%');
  echarts.init(document.getElementById('chart3')).setOption({
    animation:false,
    tooltip:{trigger:'axis'},
    legend:{data:['胜率','收益','笔数','平滑胜率'],top:4,textStyle:{fontSize:11}},
    grid:{left:56,right:56,top:40,bottom:40},
    xAxis:{type:'category',data:xs,axisLabel:{fontSize:10}},
    yAxis:[{type:'value',name:'%',scale:true,splitLine:{lineStyle:{type:'dashed'}}},
           {type:'value',name:'笔数',scale:true,splitLine:{show:false}}],
    series:[
      {name:'胜率',type:'line',data:NR.map(r=>r.win),showSymbol:false,lineStyle:{color:'#2b5cff',width:2}},
      {name:'平滑胜率',type:'line',data:NR.map(r=>r.smooth_win),showSymbol:false,
       lineStyle:{color:'#2b5cff',width:1,type:'dashed'}},
      {name:'收益',type:'line',data:NR.map(r=>r.ret),showSymbol:false,lineStyle:{color:'#d64545',width:2}},
      {name:'笔数',type:'line',yAxisIndex:1,data:NR.map(r=>r.n),showSymbol:false,
       lineStyle:{color:'#6b7688',width:1.2}}
    ]});
})();

/* ── S6.5 离场口径对照（第⑨板块）：所有结论按数字动态识别，不写死标的 ── */
(function(){
  if(!EX || !EX.rows || !EX.rows.length) return;
  const R=EX.rows, M=EX.meta, SE=EX.sens||{vol:[],win:[]}, M72=EX.m72_diag, DS=EX.dsup;
  const f=x=>(x>0?'+':'')+Number(x).toFixed(2)+'%';
  const byk={}; R.forEach(r=>byk[r.key]=r);

  // 等价档自动识别：关键指标逐位相同 → 后者标 ≡ 首个同 signature 档
  const sig=r=>[r.n,r.win,r.ret,r.mdd,r.avg_hold,r.hold_max].join('|');
  const first={};
  R.forEach(r=>{ const k=sig(r); if(!(k in first)) first[k]=r.key; });
  const eq=k=>{ const r=byk[k]; return (r && first[sig(r)]!==k) ? '≡ '+first[sig(r)] : ''; };

  document.getElementById('exrows').innerHTML=R.map(r=>{
    const e=eq(r.key);
    return '<tr'+(r.is_main?' class="hl"':'')+(e?' style="opacity:.55"':'')+'>'
      +'<td>'+r.key+'</td><td class="l"><b>'+(r.is_main?'★ ':'')+r.name+'</b>'
      +(e?' <span style="color:#d64545;font-weight:600">'+e+'</span>':'')+'</td>'
      +'<td>'+r.n+'</td><td class="'+(r.win>=50?'up':'')+'">'+r.win.toFixed(1)+'%</td>'
      +'<td class="'+(r.ret>0?'up':'dn')+'">'+f(r.ret)+'</td>'
      +'<td>'+r.mdd.toFixed(2)+'%</td><td>'+r.calmar.toFixed(2)+'</td>'
      +'<td class="'+(r.excess>0?'up':'dn')+'">'+f(r.excess)+'</td>'
      +'<td>'+r.avg_hold.toFixed(1)+' 日</td><td>'+r.hold_max+' 日</td>'
      +'<td>'+r.post_n+'</td><td>'+(r.post_n?r.post_win.toFixed(1)+'%':'-')+'</td></tr>';
  }).join('');

  const main=R.find(x=>x.is_main)||R[0];
  const uniq=R.filter(r=>!eq(r.key));
  const bestR=uniq.slice().sort((a,b)=>b.ret-a.ret)[0];
  const bestC=uniq.slice().sort((a,b)=>b.calmar-a.calmar)[0];
  const bestM=uniq.slice().sort((a,b)=>a.mdd-b.mdd)[0];
  document.getElementById('exnote').innerHTML=
    '<b>读法</b>：'+R.length+' 档里只有 <b>'+uniq.length+'</b> 档互不相同（'+uniq.map(x=>x.key).join(' / ')
    +'），另 '+(R.length-uniq.length)+' 行标 <span style="color:#d64545">≡</span> 与上一档逐笔相同（原因见下方红框）。'
    +'本页主档 <b>'+main.key+'</b>：'+main.n+' 笔 / 胜率 '+main.win.toFixed(1)+'% / 收益 '+f(main.ret)
    +' / 回撤 '+main.mdd.toFixed(2)+'% / 均持仓 '+main.avg_hold.toFixed(1)
    +' 日；样本内收益最高 <b>'+bestR.key+'</b>（'+f(bestR.ret)+'）、收益÷回撤最高 <b>'+bestC.key
    +'</b>（'+bestC.calmar.toFixed(2)+'）、回撤最低 <b>'+bestM.key+'</b>（'+bestM.mdd.toFixed(2)
    +'%）。<b>选主档看可执行性与同源性，不是挑样本内第一名。</b>';

  document.getElementById('expick').innerHTML=
    (main.key===bestR.key && main.key===bestC.key)
      ? ('<b>❓ 当前主档为什么是它</b><br>样本内<b>收益第一与收益÷回撤第一都是 '+main.key+'</b>（'
         +f(main.ret)+' / '+main.calmar.toFixed(2)+'），因此本页直接采用；代价是均持仓 '
         +main.avg_hold.toFixed(1)+' 日、最长 '+main.hold_max+' 日。<br>⚠️ 它是样本内选出来的第一名，样本外不保证复制。')
      : ('<b>❓ 主档不是样本内第一，为什么还用它</b><br>样本内收益第一是 <b>'+bestR.key+'</b>（'+f(bestR.ret)
         +'），收益÷回撤第一是 <b>'+bestC.key+'</b>（'+bestC.calmar.toFixed(2)+'）；主档（'+f(main.ret)
         +' / '+main.calmar.toFixed(2)+'）不是双料第一。<b>保留主档的理由不是收益，是可执行性与同源性</b>：'
         +'① 离场规则不依赖「未来能不能摸到压制线」这类事后条件；② 与 KPI / 逐笔 / 净值 / 分年 / near 表同口径，换离场要同步重算全页；'
         +'③ 在 '+uniq.length+' 档里挑样本内收益最高的本质就是调参，样本外没有保证。');

  // ① 主档按离场原因拆解
  const LBL={'MA5死叉MA72':'MA5 死叉 MA72（无条件）','期末强平':'期末强平（结算，非信号）'};
  const K=Object.keys(main.reasons).sort((a,b)=>main.reasons[b].n-main.reasons[a].n);
  document.getElementById('exreason').innerHTML=K.map(k=>{
    const v=main.reasons[k];
    const cls=k.indexOf('放量')>=0?'（放量破位）':(k.indexOf('M12向下')>=0?'（均线下行）':'');
    return '<tr><td class="l"><b>'+(LBL[k]||k)+'</b>'+(cls?' <span style="font-size:11.5px;color:#9aa3b2">'+cls+'</span>':'')+'</td>'
      +'<td>'+v.n+'</td><td class="'+(v.win>=50?'up':'')+'">'+v.win.toFixed(1)+'%</td>'
      +'<td class="'+(v.avg_r>0?'up':'dn')+'">'+f(v.avg_r)+'</td>'
      +'<td class="'+(v.sum_r>0?'up':'dn')+'">'+f(v.sum_r)+'</td>'
      +'<td>'+v.avg_hold.toFixed(1)+' 日</td></tr>';
  }).join('');

  // 通用主导出口：对所有真实离场信号（排除"期末强平"结算项）按笔数排序，兼容 009a 与 008 主档
  const sigs=K.filter(k=>k!=='期末强平').map(k=>[k,main.reasons[k]]).filter(x=>x[1]);
  if(sigs.length){
    const dlabel=LBL[sigs[0][0]]||sigs[0][0], dom=sigs[0][1], minor=sigs[1]?sigs[1][1]:null;
    let txt=' <b>🚨 主导出口是「'+dlabel+'」</b>：'+dom.n+' 笔贡献 <b>'+f(dom.sum_r)
      +'</b>（占主档 '+Math.round(100*dom.n/main.n)+'%）';
    txt+=minor?('；次分支「'+(LBL[K.find(k=>main.reasons[k]===minor)]||'—')+'」'+minor.n+' 笔合计 '+f(minor.sum_r))
              :'；无其它真实离场分支';
    const hasVol=K.some(k=>k.indexOf('放量')>=0&&main.reasons[k]&&main.reasons[k].n>0);
    const volR=K.filter(k=>k.indexOf('放量')>=0).reduce((s,k)=>s+(main.reasons[k]?main.reasons[k].n:0),0);
    txt+=!hasVol
      ? '。本主档/指数无个股主力资金行为，<b>放量分支 0 笔 —— 不能搬「放量破位才是卖点」的个股结论</b>（踩坑14：离场开关不可跨口径搬）。'
      : (volR<=dom.n
        ? '。放量分支仅 '+volR+' 笔属次要确认，主导仍是均线/结构信号，<b>不可据此搬「放量才是卖点」的个股结论</b>（踩坑14）。'
        : '。放量分支 '+volR+' 笔为主导，利润靠放量离场带走。');
    document.getElementById('exrnote').innerHTML+=txt;
  }

  // ② 阈值敏感性
  const cellv=(x,lbl,hi)=>'<b'+(hi?' style="color:#7a5a20"':'')+'>'+lbl+(hi?'（先验定值，非最优）':'')+'</b> → '
    +x.n+' 笔 / '+x.win.toFixed(1)+'% / '+f(x.ret)+' / 回撤 '+x.mdd.toFixed(2)+'%';
  document.getElementById('exvol').innerHTML=(SE.vol||[]).map(x=>cellv(x,x.v,x.v===M.vol_th)).join('<br>');
  document.getElementById('exwin').innerHTML=(SE.win||[]).map(x=>cellv(x,x.v+' 日',x.v===M.m12_window)).join('<br>');
  if(SE.vol&&SE.vol.length&&SE.win&&SE.win.length){
    const thBest=SE.vol.reduce((a,b)=>b.ret>a.ret?b:a), wBest=SE.win.reduce((a,b)=>b.ret>a.ret?b:a);
    document.getElementById('exsensnote').innerHTML=
      '两个值（放量 <b>'+M.vol_th+'</b> / 窗口 <b>'+M.m12_window+' 日</b>）是 RF-001 先验移植的定值，不是按收益搜出来的：'
      +'放量阈值全表最高 '+thBest.v+' 档 '+f(thBest.ret)+'，窗口全表最高 '+wBest.v+' 日 '+f(wBest.ret)
      +'；若真按样本内收益调参会选这两个，那才是过拟合。收益随阈值<b>非单调</b>，也说明「离场越松→收益越高」不成立。';
  }

  // 红框：死代码 + M72 诊断
  const box=[];
  if(DS){
    box.push('<b>🚨「跌破支撑」离场是死代码，不是一档有效口径</b><br>'
      +'支撑 = 所有底线中 ≤ 当日收盘的最高一条 → <code>sup ≤ close</code> 恒成立 → <code>d_sup ≥ 0</code> 恒成立。'
      +'实测全样本 <b>'+DS.n+'</b> 个交易日：min '+DS.min.toFixed(2)+'%、max '+DS.max.toFixed(2)
      +'%、负值 <b>'+DS.n_neg+'</b> 个 → <code>exit_break_sup</code> 分支永不执行，'
      +'007≡006、009a+s≡009a、全开≡009（踩坑13）。');
  }
  if(M72){
    const p9=byk['009'];
    box.push('<b>M72 的真实代价</b>：与 009a 配对 <b>'+M72.n_common+'</b> 笔共同入场，M72 提前结束 '
      +M72.n_cut+' 笔（避损 '+M72.n_saved+' / 少赚 '+M72.n_lost+'），单笔合计 '+f(M72.sum_delta)
      +'（非复利）；本标的 009 '+f(p9?p9.ret:0)+' / 回撤 '+(p9?p9.mdd.toFixed(2):'—')+'% vs 009a '+f(main.ret)
      +' / '+main.mdd.toFixed(2)+'%。M72 离场后中位 <b>'+M72.reentry_median+' 个交易日</b>就重入（≤5 日 '
      +M72.reentry_le5+' 次）——<b>离场开关的作用随入场口径反向，不能跨标的搬结论（踩坑14）</b>。');
  }
  document.getElementById('exbox').innerHTML=box.join('<br><br>');
})();
</script></body></html>
"""


def main():
    ap = argparse.ArgumentParser(description="PL-TRENDROLL-001 S9 标准页面生成器")
    ap.add_argument("--symbol", required=True)
    ap.add_argument("--name", default="", help="股票名称，如 国电南瑞")
    ap.add_argument("--near", type=float, default=20.0)
    ap.add_argument("--pair", default="1,4", help="条件①均线对；'none' 用 MA5×M12")
    ap.add_argument("--or3", action="store_true", help="保留②③放量分支（三条OR）")
    ap.add_argument("--pick", default="tight", choices=["tight", "hits"])
    ap.add_argument("--ep", default="realhl", choices=["realhl", "close"])
    ap.add_argument("--date", default="realdate", choices=["realdate", "crossdate"])
    ap.add_argument("--scan", default="5-40")
    ap.add_argument("--no-pairs", action="store_true", help="跳过 M1~M5 两两组合")
    ap.add_argument("--no-exit", action="store_true", help="跳过 ⑨ 离场口径对照（省 19 次回测）")
    ap.add_argument("--exit", default=None, choices=list(PL.B.EXIT_PRESETS),
                    help="主档离场口径（缺省读 {sym}-trendline-config.json，再缺省 009a）")
    ap.add_argument("--out", default="")
    ap.add_argument("--data-dir", default=str(META))
    args = ap.parse_args()

    pair = None if args.pair.lower() == "none" else tuple(int(x) for x in args.pair.split(","))
    lo, hi = (int(x) for x in args.scan.split("-"))
    cfg, _ = PL.load_config(args.symbol, args.data_dir)
    exit_mode = args.exit or cfg.get("exit") or PL.EXIT_MODE
    p = build_payload(args.symbol, args.name, pair=pair, near=args.near, or3=args.or3,
                      pick=args.pick, ep_basis=args.ep, date_basis=args.date,
                      data_dir=args.data_dir, near_range=(lo, hi), do_pairs=not args.no_pairs,
                      exit_scan=not args.no_exit, exit_mode=exit_mode)
    out = render_page(p, args.out or (VIEWS / f"{args.symbol}-rolling-trendline-auto.html"))
    m = p["main"]
    print(f"✅ {out}（{out.stat().st_size / 1024:.1f} KB）")
    print(f"   主档 {m['n']} 笔 / 胜率 {m['win']}% / 收益 {m['ret']}% / 回撤 {m['mdd']}% / 基准 {m['bench']}%")
    print("非买卖建议 R1/R5/R6。")


if __name__ == "__main__":
    main()
