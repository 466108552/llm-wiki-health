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


def infer_full_day(pattern: str, vol_tag: str, align_tag: str | None) -> dict:
    """九法开盘推算（盘中专用）：用首根 5min 三要素推全天最可能落哪一支。

    🚨 2026-12-07 立（用户口径纠正）：**九法本义＝用开盘 5 分钟推算全天**，不是等收盘。
    但速查表的表结构确实以「全天收盘」作条件（同格局同量能，收红/收黑结论相反），
    所以盘中不能直接查表，只能**先推定最可能的收盘分支，再落表**：
      · 主分支 = 首根方向「延续」（首根黑 → 倾向收黑，首根红 → 倾向收红）
        —— 依据 01-concepts/opening-behavior-signal 的首根同向率（近30日 7/9=78%）
      · 次分支 = 反向（必须一并算，用来判断「方向相反的两支是否都被否决」）
    首根十字 → 不指定主次，两支并列。
    只输出**表内分支 + 势门控**，不输出买卖指令、不给入场窗口（守 R6）。
    """
    tone = (pattern or "")[-1:]
    main_close = {"红": "收红", "黑": "收黑"}.get(tone)
    alt_close = {"红": "收黑", "黑": "收红"}.get(tone)
    out = {
        "basis": "九法开盘推算：首根 5min 三要素 → 全天最可能分支（推演，非收盘确认）",
        "rule_ref": "速查表 §三 工作表2 + 精确表（开高黑均以收黑为条件）",
        "tone": tone or "—",
        "verdict": "—", "bias": "—",
        "branches": [],
    }
    for role, cl in (("主（延续）", main_close), ("次（反向）", alt_close)):
        if not cl:
            continue
        hs = [r for r in RULES
              if pattern in r["opens"] and vol_tag in r["vols"] and cl in r["closes"]]
        out["branches"].append({
            "role": role, "assumed_close": cl,
            "rules": [{"result": r.get("result"), "need": r.get("need"),
                       "gate": need_gate(r.get("need"), align_tag),
                       "conflict": bool(r.get("conflict"))} for r in hs],
        })

    prof = [x for b in out["branches"] for x in b["rules"]]
    gates = [x["gate"] for x in prof]
    # 主分支方向（用于定「偏空/偏多」：结果里带卖出=偏空，带买=偏多）
    main = out["branches"][0]["rules"] if out["branches"] else []
    b = "偏空" if any("卖出" in (x.get("result") or "") for x in main) else (
        "偏多" if any("买" in (x.get("result") or "") for x in main) else "不定")
    out["bias"] = b

    if not prof:
        out["verdict"] = "格局不在表内（该 开盘×量能 组合无对应条目）⇒ 不产判断"
    elif all(g == "against" for g in gates):
        out["verdict"] = (f"格局{b}，但主分支与反向分支均被势门控否决"
                          f"（当前三线={align_tag}）⇒ 本日九法不产方向结论")
    elif "support" in gates:
        s = next(x for x in prof if x["gate"] == "support")
        out["verdict"] = (f"倾向{b}：主表条目「{s.get('result')}」前提成立（三线={align_tag}），"
                          f"仍须双闸门人工确认")
    elif all(g == "free" for g in gates):
        out["verdict"] = f"倾向{b}：表内条目不要求势，按格局本身读（三线={align_tag}）"
    else:
        out["verdict"] = f"倾向{b}，但势向未定（无三线数据）⇒ 待人工确认"
    return out


def prev_trade_date(code: str, target: str) -> str | None:
    """target 的前一个交易日（按日K序列，不按自然日）。"""
    dp = QUOTES / f"{code}-daily.csv"
    if not dp.exists():
        return None
    with dp.open(encoding="utf-8-sig") as fh:
        dates = [r["date"] for r in csv.DictReader(fh)]
    if target in dates:
        i = dates.index(target)
        return dates[i - 1] if i > 0 else None
    earlier = [d for d in dates if d <= target]
    return earlier[-1] if earlier else None


def load_ma(code: str, target: str) -> dict | None:
    """读 5/12/72（含 20/60）均线快照。九法要 5/12/72，缺了只降级不中断。

    🚨 2026-12-07 修正（盘中时点）：九法的「势」一手口径是 **T-1 日线 MA**
    （见 build_daily_analysis ①A「势：T-1 日线 MA5/12/72」）。旧实现要求快照
    `date == target` —— 但均线只有收盘后才算得出，**盘中「当日收盘均线」物理上
    不存在**，每逢盘中/开盘生成必然 mismatch，页面被误标「均线日期不一致，请重跑」，
    而重跑只会把盘中实时价当收盘价算出假均线。改为按 T-1 交易日取值，返回值标 `_basis`：
      T     = 快照日期 == 目标日（盘后生成，等同于收盘后口径）
      T-1   = 上一交易日收盘（盘中/开盘分析的正常口径，九法原文口径）
      stale = 都取不到 → 仍返回主快照但标 `_date_mismatch`（页面照旧提示重算）
    """
    ma_dir = INV / "04-meta" / "ma"
    main = ma_dir / f"{code}-ma.json"
    prev = prev_trade_date(code, target)
    for path, basis, want in (
        (main, "T", target),
        (ma_dir / f"{code}-ma-asof-{prev}.json" if prev else None, "T-1", prev),
        (main, "T-1", prev),
    ):
        if path is None or not path.exists():
            continue
        try:
            obj = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        if obj.get("date") == want:
            return {**obj, "_basis": basis}
    if main.exists():
        try:
            obj = json.loads(main.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return None
        return {**obj, "_basis": "stale", "_date_mismatch": True}
    return None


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

    now = datetime.now(CST)
    # 🚨 2026-12-07 修正（两次）：盘中跑时 day.close / high / low / volume 是**实时值**，
    # 却被当成「全天收盘」直接查速查表 ⇒ 会把盘中价当收盘结论。速查表三要素之一
    # 明确是「全天收盘」，未收盘就不能查表（这是「前提不成立」，不是「无信号」）。
    # 🚨 2026-12-07 收盘事故：原判定写作 `not (末根==15:00 or now>=15:00)`，
    # 于是「已过 15:00 但 m5 末根停在 09:55（数据没刷）」被当成已收盘，
    # 打印出「全天收 66.90 收十字」——真实收盘是 67.75（收红）。时钟到了 ≠ 数据到了。
    # 现在把两件事分开：盘中（now<15:00）走推算；now>=15:00 但末根≠15:00 记 stale，不出收盘结论。
    last_dt = m5[-1]["dt"]
    day_closed = last_dt.endswith("15:00")
    intraday = None
    stale = None
    if target == now.strftime("%Y-%m-%d") and not day_closed:
        if now.hour < 15:
            intraday = {
                "on": True,
                "as_of": now.strftime("%H:%M"),
                "price": close_px,
                "note": "当日未收盘：close/high/low/volume 为盘中实时值，非收盘口径；"
                        "速查表需「全天收盘」→ 本日不套用（不同于「无信号」）",
            }
        else:
            stale = {
                "on": True, "last_bar": last_dt,
                "note": f"已过 15:00 但 m5 末根停在 {last_dt}（非 15:00）⇒ 数据未更新到收盘，"
                        f"本日不出收盘结论；先刷新 m5 再重跑（时钟到了 ≠ 数据到了）",
            }
            print(f"  ⚠️ [stale] m5 末根 {last_dt} ≠ 15:00，数据未更新到收盘 → 不出收盘结论",
                  file=sys.stderr)

    open_pos, gap_pct = classify_open(open_px, prev_close)
    fb_dir = classify_dir(fb_open, fb_close)
    vol_tag, vol_ratio = classify_volume(fb_vol, avg_vol)
    day_dir = classify_dir(prev_close, close_px)  # 全天：收 vs 昨收

    pattern = f"{open_pos}{fb_dir}"          # 如「开高黑」
    close_tag = "盘中未收盘" if intraday else ("数据未更新" if stale else f"收{day_dir}")

    hits = [] if (intraday or stale) else [
        r for r in RULES
        if pattern in r["opens"] and vol_tag in r["vols"] and close_tag in r["closes"]]

    # ── 均线结构（九法要 5/12/72，缺数据只降级不中断）──────────────────────
    ma = load_ma(args.code, target)
    ma_struct = None
    if ma:
        s = ma.get("snapshot", {})
        al = ma.get("alignment", {})
        ma_struct = {
            "date": ma.get("date"),
            "basis": ma.get("_basis", "?"),
            "basis_note": {"T": "目标日收盘均线（盘后口径）",
                           "T-1": "上一交易日收盘均线（开盘/盘中分析的正常口径）",
                           "stale": "快照滞后，非目标日也非其前一交易日"}.get(ma.get("_basis", ""), "—"),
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

    # ── 盘中：按「首根 5min 推算全天」给九法分支判断（用户口径 2026-12-07）──────
    # 不是等收盘才判：先推全天最可能落哪一支，再把该支落表并过势门控。
    inferred = infer_full_day(pattern, vol_tag, _tag) if intraday else None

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
                      "tag": close_tag, "intraday": bool(intraday), "stale": bool(stale)},
            "high": float(day["high"]), "low": float(day["low"]),
            "volume_lots": float(day["volume_lots"]),
        },
        "pattern": {"grid": pattern, "volume": vol_tag, "close": close_tag,
                    "composite": f"{pattern} · {vol_tag} · {close_tag}"},
        "intraday": intraday,
        "stale": stale,
        "inferred": inferred,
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
    if intraday:
        print(f"  盘中：现价 {close_px:.2f}（vs 昨收 {(close_px/prev_close-1)*100:+.2f}%，"
              f"{intraday['as_of']} 快照）→ 未收盘，**不查全天收盘表**")
    else:
        print(f"  全天：收 {close_px:.2f}（vs 昨收 {(close_px/prev_close-1)*100:+.2f}%）→ {close_tag}")
    print(f"  组合：{payload['pattern']['composite']}")
    if inferred:
        print(f"  ── 九法推算（首根 → 全天分支，非收盘确认）──")
        print(f"     基调：首根{inferred['tone']} → 主分支倾向{inferred['branches'][0]['assumed_close'] if inferred['branches'] else '—'}")
        for b in inferred["branches"]:
            if not b["rules"]:
                print(f"     {b['role']} 若{b['assumed_close']}：表内无对应条目")
            for r in b["rules"]:
                print(f"     {b['role']} 若{b['assumed_close']}：{r['result']}"
                      f"｜need={r['need'] or '无'}｜gate={r['gate']}")
        print(f"     ⇒ {inferred['verdict']}")
    if ma_struct:
        ln = ma_struct["lines"]
        def _v(k):
            v = (ln.get(k) or {}).get("value")
            return "—" if v is None else f"{v:.2f}"
        al = ma_struct["alignment"]
        print(f"  均线：MA5 {_v('ma5')} / MA12 {_v('ma12')} / MA72 {_v('ma72')} 元 → {al.get('tag')}")
        print(f"        {al.get('detail')}")
        print(f"        基准：{ma_struct['date']} 收盘（{ma_struct['basis_note']}）")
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
        print("  命中：" + ("未检 —— 当日未收盘，速查表要求「全天收盘」，本日不套用"
                          if intraday else "0 条（该组合不在速查表内 → 不套用任何规则）"))
    print(f"  ⚠️ 双闸门未过（价值/阶段均待人工），不生成入场窗口")
    print(f"  → {OUT_DIR / f'{args.code}-signals.json'}")


if __name__ == "__main__":
    main()
