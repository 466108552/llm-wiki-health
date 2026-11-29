#!/usr/bin/env python3
"""乾坤九法三要素信号提取 + 速查表规则匹配（候选，不判入场）。

守 R6：只输出「已发生的三要素事实 + 命中的候选规则」，**不输出买卖指令、不生成入场窗口**。
    双闸门：① 价值闸门（02-assets）② 阶段前提（market-stage）——两者均由人确认，脚本不代判。
守 R3：数值带单位（元 CNY / 手）+ 数据时点 + 来源。

三要素（原文口径）：
  价 = 开盘位置：今开 vs 昨收 → 开高 / 开平 / 开低
  向 = 首根 5min K 线方向：09:35 那根的 收 vs 开 → 收红 / 收黑 / 收十字
  量 = 首根量 vs 近 5 日首根均量 → 量放大 / 量微增 / 量微缩 / 量萎缩
  合称「开高黑」等九种格局（开盘位置 × 首根方向）+ 量能 + 全天收盘 → 查表

⚠️ 阈值是脚本约定，非原书原文（原表只给定性描述）：
  开盘位置：|今开/昨收 - 1| < 0.3% 记「开平」，否则 高/低
  首根方向、全天收盘：|收/开 - 1| < 0.1% 记「十字」
  量能：首根量 / 近5日首根均量，≥1.5 放大；1.1–1.5 微增；0.8–1.1 微缩；<0.8 萎缩

产出：04-meta/qiankun-signals/{code}-signals.json
用法：
  python3 scripts/build_qiankun_signals.py 002241
  python3 scripts/build_qiankun_signals.py 002241 --date 2026-11-27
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
OUT_DIR = INV / "04-meta" / "qiankun-signals"
CST = timezone(timedelta(hours=8))

# ── 速查表（signal-dictionary §三，工作表2 合并规则）──────────────────────────
# opens: 开盘九宫格形态；vols: 量能；closes: 全天收盘；need: 一级前提（None=无前提）
RULES = [
    {"opens": ["开低黑", "开低红", "开平红", "开平十字", "开低十字"], "vols": ["量微增"],
     "closes": ["收红"], "result": "4 主力洗盘", "need": None},
    {"opens": ["开低黑", "开平黑", "开低红", "开平红", "开平十字", "开低十字"], "vols": ["量放大"],
     "closes": ["收红"], "result": "90 突破攻击", "need": "上涨格局"},
    {"opens": ["开低黑", "开平黑", "开平十字", "开低十字"], "vols": ["量微缩"],
     "closes": ["收黑"], "result": "2 依然建仓", "need": None},
    {"opens": ["开低红"], "vols": ["量萎缩"], "closes": ["收红"], "result": "7 进行攻击", "need": None},
    {"opens": ["开低红", "开平红"], "vols": ["量微缩"], "closes": ["收黑"], "result": "3 持续建仓", "need": None},
    {"opens": ["开低红", "开平红"], "vols": ["量放大"], "closes": ["收黑"], "result": "91 持续攻击", "need": None},
    {"opens": ["开低红", "开平红", "开平十字", "开低十字", "开低黑", "开平黑"], "vols": ["量萎缩"],
     "closes": ["收红"], "result": "1 主力建仓", "need": None},
    {"opens": ["开低红", "开平红", "开平十字", "开低十字", "开低黑", "开平黑"], "vols": ["量萎缩"],
     "closes": ["收黑"], "result": "3 持续建仓", "need": None},
    {"opens": ["开低红", "开平红", "开平十字", "开低十字", "开低黑", "开平黑"], "vols": ["量微缩"],
     "closes": ["收红"], "result": "8 起攻阶段", "need": None},
    {"opens": ["开低十字", "开平十字"], "vols": ["量萎缩"], "closes": ["收十字"], "result": "1 主力建仓", "need": None},
    {"opens": ["开高黑"], "vols": ["量萎缩", "量微缩"], "closes": ["收红", "收黑"],
     "result": "6 准备进攻", "need": "上涨格局"},
    {"opens": ["开高黑"], "vols": ["量微增", "量放大"], "closes": ["收红"],
     "result": "买入（市场乐观、主力洗盘结束、准备进攻）", "need": "上涨格局",
     "note": "工作表2 第14行原文；精确表无此条（精确表开高黑均以收黑为条件）"},
    {"opens": ["开高红", "开高十字"], "vols": ["量微增", "量放大"], "closes": ["收红"],
     "result": "91 持续攻击", "need": "上涨格局"},
    {"opens": ["开高红", "开高十字"], "vols": ["量萎缩", "量微缩"], "closes": ["收红", "收黑"],
     "result": "2 依然建仓", "need": None},
    {"opens": ["开高红", "开高十字", "开高黑", "开低黑", "开平黑", "开平十字", "开低十字"],
     "vols": ["量微增"], "closes": ["收黑"], "result": "卖出", "need": "下跌"},
    {"opens": ["开高红", "开高十字", "开高黑", "开低黑", "开平黑", "开平十字", "开低十字"],
     "vols": ["量放大"], "closes": ["收黑"], "result": "卖出", "need": "下跌"},
    {"opens": ["开平黑"], "vols": ["量微增"], "closes": ["收红"], "result": "90 突破攻击", "need": "上涨格局"},
    # 速查版自相矛盾的两条（同条件不同结论）→ 按执行口径第5条标待核，与之一并输出
    {"opens": ["开低红", "开平红"], "vols": ["量微增"], "closes": ["收黑"],
     "result": "2 依然建仓 / 5 落底信号（速查版两处口径冲突）", "need": None, "conflict": True},
]


# 均线排列 → 阶段候选的弱映射（只作提示，不作判定；判据见 01-concepts/market-stage）
STAGE_HINT = {
    "多头排列": "上涨格局候选（5>12>72 三线多头）——仍须结构/量能/指数三组指标确认",
    "空头排列": "下跌候选（5<12<72 三线空头）",
    "交织转强": "震荡反弹候选（MA5 已上穿 MA12，但 MA12 仍在 MA72 下方）",
    "交织转弱": "多头排列已被破坏（MA5 下穿 MA12，MA12 仍站在 MA72 上方）",
    "交织": "阶段未定（三线不成序列，任一规则前提都不成立）",
}

# ── 第四要素「势」的门控（九法原文 p1：72多·12多·5多 = 上涨多头格局）──────────
# 规则表里的 need 前提就靠这三条线判。均线只做**必要条件否决**，不做格局成立判定：
# 「上涨格局」原文还要求结构 + 量能 + 指数，均线只是其中一条（守 R6.2）。
NEED_REQUIRES = {"上涨格局": "多头排列", "下跌": "空头排列"}


def need_gate(need: str | None, align_tag: str | None) -> str:
    """候选规则的阶段前提 vs 三线排列。

    free     规则本身不要求势（如「4 主力洗盘」）
    support  均线不否决（方向与排列一致；仍须结构/量能/指数确认）
    against  均线否决（空头排列下说「上涨格局」＝必要条件不满足）
    unknown  无三线数据 / 72 线未成型
    """
    if not need:
        return "free"
    want = NEED_REQUIRES.get(need)
    if want is None or align_tag is None:
        return "unknown"
    return "support" if align_tag == want else "against"


def load_ma(code: str, target: str) -> dict | None:
    """读 5/12/72（含 20/60）均线快照。九法要 5/12/72，缺了只降级不中断。"""
    p = INV / "04-meta" / "ma" / f"{code}-ma.json"
    if not p.exists():
        return None
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    return d if d.get("date") == target else {**d, "_date_mismatch": True}


def load_rows(code: str):
    dp = QUOTES / f"{code}-daily.csv"
    mp = QUOTES / f"{code}-m5.csv"
    if not dp.exists() or not mp.exists():
        sys.exit(f"缺少数据，请先跑：python3 scripts/fetch_quotes.py {code}")
    with dp.open(encoding="utf-8-sig") as f:
        daily = list(csv.DictReader(f))
    with mp.open(encoding="utf-8-sig") as f:
        m5 = list(csv.DictReader(f))
    return daily, m5


def classify_open(open_px: float, prev_close: float) -> tuple[str, float]:
    gap = (open_px / prev_close - 1) * 100
    if abs(gap) < 0.3:
        return "开平", round(gap, 2)
    return ("开高" if gap > 0 else "开低"), round(gap, 2)


def classify_dir(o: float, c: float) -> str:
    chg = (c / o - 1) * 100
    if abs(chg) < 0.1:
        return "十字"
    return "红" if chg > 0 else "黑"


def classify_volume(vol: float, avg: float) -> tuple[str, float]:
    if not avg:
        return "未知", 0.0
    ratio = vol / avg
    if ratio >= 1.5:
        return "量放大", round(ratio, 2)
    if ratio >= 1.1:
        return "量微增", round(ratio, 2)
    if ratio >= 0.8:
        return "量微缩", round(ratio, 2)
    return "量萎缩", round(ratio, 2)


def first_bars_by_day(m5: list[dict]) -> dict[str, dict]:
    """按日期分组，取每日第一根 5min K（09:35）。"""
    out: dict[str, dict] = {}
    for r in m5:
        d = r["dt"][:10]
        if d not in out:
            out[d] = r
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("code", nargs="?", default="002241")
    ap.add_argument("--date", help="指定日期 YYYY-MM-DD，默认最后一个交易日")
    args = ap.parse_args()

    daily, m5 = load_rows(args.code)
    target = args.date or daily[-1]["date"]
    idx = next((i for i, r in enumerate(daily) if r["date"] == target), None)
    if idx is None or idx == 0:
        sys.exit(f"日K中找不到 {target} 或它没有前一日")

    day = daily[idx]
    prev = daily[idx - 1]
    opens = {r["date"]: r for r in daily}

    # 首根 5min
    fb_map = first_bars_by_day(m5)
    fb = fb_map.get(target)
    if not fb:
        sys.exit(f"5min 数据中没有 {target} 的首根K线，请加大 fetch_quotes 的 m5 根数")

    # 近 5 日首根量均值（不含当日）
    prev_days = [d for d in sorted(fb_map) if d < target][-5:]
    prev_vols = [float(fb_map[d]["volume_lots"]) for d in prev_days]
    avg_vol = sum(prev_vols) / len(prev_vols) if prev_vols else 0.0

    open_px, prev_close, close_px = float(day["open"]), float(prev["close"]), float(day["close"])
    fb_open, fb_close, fb_vol = float(fb["open"]), float(fb["close"]), float(fb["volume_lots"])

    open_pos, gap_pct = classify_open(open_px, prev_close)
    fb_dir = classify_dir(fb_open, fb_close)
    vol_tag, vol_ratio = classify_volume(fb_vol, avg_vol)
    day_dir = classify_dir(prev_close, close_px)  # 全天：收 vs 昨收

    pattern = f"{open_pos}{fb_dir}"          # 如「开高黑」
    close_tag = f"收{day_dir}"               # 如「收红」/「收十字」

    hits = [r for r in RULES
            if pattern in r["opens"] and vol_tag in r["vols"] and close_tag in r["closes"]]

    # ── 均线结构（九法要 5/12/72，缺数据只降级不中断）──────────────────────
    ma = load_ma(args.code, target)
    ma_struct = None
    if ma:
        s = ma.get("snapshot", {})
        al = ma.get("alignment", {})
        ma_struct = {
            "date": ma.get("date"),
            "as_of_match": not ma.get("_date_mismatch", False),
            "lines": {k: s.get(k) for k in ("ma5", "ma12", "ma72", "ma20", "ma60")},
            "alignment": al,
            "cross": ma.get("cross", {}),
            "stage_hint": STAGE_HINT.get(al.get("tag"), "均线单指标推不出阶段"),
            "evidence_src": "5/12/72 = 一手原文 SRC-20261129-QK-002；量化阈值 = SELF-DEFINED",
            "note": "均线只给「阶段前提」的客观读数，阶段结论仍由人判定（R6.2）",
        }

    # ── 第四要素门控：命中规则按当日三线排列打标 ─────────────────────────────
    # 不打标就会出现「90 突破攻击（需上涨格局）命中」而票是空头排列的荒谬结果。
    # 缺均线时全标 unknown —— 不假设前提成立。
    _tag = ((ma_struct or {}).get("alignment") or {}).get("tag")
    for h in hits:
        h["gate"] = need_gate(h.get("need"), _tag)

    payload = {
        "code": args.code, "date": target,
        "built_at": datetime.now(CST).isoformat(timespec="seconds"),
        "units": "价格 元CNY / 量 手 / 幅度 %",
        "facts": {
            "prev_close": {"value": prev_close, "date": prev["date"]},
            "open": {"value": open_px, "gap_vs_prev_close_pct": gap_pct, "position": open_pos},
            "first_bar_5min": {
                "dt": fb["dt"], "open": fb_open, "close": fb_close,
                "direction": fb_dir, "volume_lots": fb_vol,
                "volume_vs_5d_avg_ratio": vol_ratio, "volume_tag": vol_tag,
                "avg_5d_first_bar_volume": round(avg_vol, 0),
                "compare_days": prev_days,
            },
            "close": {"value": close_px, "vs_prev_close_pct": round((close_px / prev_close - 1) * 100, 2),
                      "tag": close_tag},
            "high": float(day["high"]), "low": float(day["low"]),
            "volume_lots": float(day["volume_lots"]),
        },
        "pattern": {"grid": pattern, "volume": vol_tag, "close": close_tag,
                    "composite": f"{pattern} · {vol_tag} · {close_tag}"},
        "ma_structure": ma_struct,
        "matched_rules": hits,
        "thresholds": {
            "开盘位置": "|今开/昨收-1| < 0.3% 记开平",
            "首根/全天方向": "|收/开-1| < 0.1% 记十字",
            "量能": "首根量 / 近5日首根均量：≥1.5 放大 / 1.1-1.5 微增 / 0.8-1.1 微缩 / <0.8 萎缩",
            "声明": "阈值为脚本约定，原表仅给定性描述，非原书原文",
        },
        "gates": {
            "value_gate": "02-assets 价值闸门 — 由人确认，脚本不代判（R6.2）",
            "stage_gate": "市场阶段前提 — 九法用 5/12/72 三线排列（见 ma_structure）；"
                          "阶段判据见 11-qiankun/01-concepts/market-stage，由人确认",
            "entry_window": "不生成",
            "note": "命中规则仅为候选；双闸门未同时通过前不得视为入场时机（R6.1/R6.3）",
        },
        "compliance": "R6 只登记信号事实与候选规则，不输出买卖指令；R3 数值带单位+时点",
    }

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / f"{args.code}-signals.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    f = payload["facts"]
    print(f"[{args.code}] {target}")
    print(f"  价：昨收 {prev_close:.2f} → 今开 {open_px:.2f}（{gap_pct:+.2f}%）→ {open_pos}")
    print(f"  向：首根 {fb['dt']} 开 {fb_open:.2f} 收 {fb_close:.2f} → {fb_dir}")
    print(f"  量：首根 {fb_vol:.0f} 手 / 近5日均 {avg_vol:.0f} 手 = {vol_ratio:.2f}x → {vol_tag}")
    print(f"  全天：收 {close_px:.2f}（vs 昨收 {(close_px/prev_close-1)*100:+.2f}%）→ {close_tag}")
    print(f"  组合：{payload['pattern']['composite']}")
    if ma_struct:
        ln = ma_struct["lines"]
        def _v(k):
            v = (ln.get(k) or {}).get("value")
            return "—" if v is None else f"{v:.2f}"
        al = ma_struct["alignment"]
        print(f"  均线：MA5 {_v('ma5')} / MA12 {_v('ma12')} / MA72 {_v('ma72')} 元 → {al.get('tag')}")
        print(f"        {al.get('detail')}")
        cx = ma_struct["cross"] or {}
        for key, label in (("ma5_ma12", "MA5×MA12"), ("ma12_ma72", "MA12×MA72")):
            x = cx.get(key)
            print(f"        {label}：" + (f"{x['type']} @ {x['date']}（{x['bars_ago']} 根前）" if x else "无交叉"))
        print(f"        阶段提示（非判定）：{ma_struct['stage_hint']}")
        if not ma_struct["as_of_match"]:
            print("        ⚠️ 均线文件日期与本次交易日不一致，请重跑 build_ma_lines.py")
    else:
        print("  均线：缺 5/12/72 数据 → 先跑 python3 scripts/build_ma_lines.py " + args.code)
    if hits:
        n_ok = sum(1 for h in hits if h["gate"] in ("free", "support"))
        print(f"  命中 {len(hits)} 条候选规则（势不否决 {n_ok} 条）：")
        for h in hits:
            need = h["need"] or "无前提"
            g = h["gate"]
            mark = {"free": "", "support": " ✅势不否决",
                    "against": " ❌势否决(前提不成立)", "unknown": " ⚠️势未知"}[g]
            flag = " ⚠️速查版自相矛盾(待核)" if h.get("conflict") else ""
            print(f"    · {h['result']}  [前提：{need}]{mark}{flag}")
        if n_ok == 0:
            print("    → 全部被势否决：今日不适用这张表（不是「无信号」，是「前提不成立」）")
    else:
        print("  命中：0 条（该组合不在速查表内 → 不套用任何规则）")
    print(f"  ⚠️ 双闸门未过（价值/阶段均待人工），不生成入场窗口")
    print(f"  → {OUT_DIR / f'{args.code}-signals.json'}")


if __name__ == "__main__":
    main()
