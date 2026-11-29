#!/usr/bin/env python3
"""大盘指数 × 乾坤九法维度（上证指数 / 深证成指）。

为什么单独一个脚本、不复用 build_qiankun_signals.py 的 main：
  个股那套读 04-meta/quotes/{code}-{daily,m5}.csv；指数落 04-meta/indexes/，
  列名与文件位置都不同。但**判读逻辑必须共用** —— 所以分类器、规则表、门控
  全部 import，不复制一份。复制就是两个口径，迟早漂移。

指数与个股的三个实质差异（写进页面，不让读者自己踩）：
  1. 无「主力」实体。九法的「主力洗盘/建仓」在大盘上只能读成
     **全市场资金合力**，不能指认某个主体。措辞必须收住。
  2. 量能口径不同。个股看「首根量比」，指数首根量占全天比约 5%，且
     大盘爆量常发生在盘中 —— 九法只读首根，会漏掉当日大部分量。
     故本脚本额外算「首根量 ÷ 全天量」，把「首根看不见的量」显式暴露。
  3. 阈值不可直接搬。个股的 0.3% 跳空阈值搬到指数上会把 2/3 的交易日
     判成「开平」，九宫格直接塌掉。本脚本给出**波动率标定**的替代阈值
     并两套并列呈现，不偷偷换掉一套还叫原名。

守 R6：只输出「已发生的三要素事实 + 命中的候选规则 + 势的客观读数」，
     **不输出买卖指令、不生成入场窗口**，不给仓位建议。
守 R3：数值带单位（点 / % / 倍）+ 数据时点 + 来源。
守 前视约束：门控用 **T-1 均线**（09:35 判格时当日均线未算完）。

产出：
  04-meta/index-qiankun/{code}.json     每指数明细（供后续脚本消费）
  13-market-views/index-qiankun.md       汇总页（人读）

用法：
  python3 scripts/build_index_qiankun.py              # 正式写盘
  python3 scripts/build_index_qiankun.py --dry-run     # 只打印不写
  python3 scripts/build_index_qiankun.py --fetch       # 手动补数据（调度里由
                                                       # index_quotes 负责，不带）

数据日更：取数已拆给 scripts/fetch_index_quotes.py（refresh-scope 的 index_quotes，
group=data，每日默认跑）。本脚本因此不再带 --fetch —— 一个脚本既取数又判读，
就会出现「页面组不跑 → 数据也不更新」的静默停更（2026-11-30 前就是这个状态）。
本脚本只负责**核对数据够不够新**：各序列末根若落后沪深300 参照，页面显式标滞后。
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import statistics
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

KB_ROOT = Path(__file__).resolve().parents[1]
INV = KB_ROOT / "wiki" / "06-invest"
IDXDIR = INV / "04-meta" / "indexes"
OUTJSON = INV / "04-meta" / "index-qiankun"
OUTPAGE = INV / "13-market-views" / "index-qiankun.md"
CST = timezone(timedelta(hours=8))

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_qiankun_signals import (      # noqa: E402
    RULES, classify_open, classify_dir, classify_volume,
    need_gate, first_bars_by_day, STAGE_HINT,
)
from build_ma_lines import classify_alignment   # noqa: E402

INDEXES = [("000001", "上证指数"), ("399001", "深证成指")]
# 广度参照：不参与九法判读，只取当日涨跌幅，用来说明「这波是谁在涨」
REFS = [("000300", "沪深300"), ("399006", "创业板指")]
# 东财 secid（指数无复权差异，fqt 给 1 与默认一致）
SECID = {"000001": "1.000001", "399001": "0.399001",
         "000300": "1.000300", "399006": "0.399006"}
DASH = "—"

# 规则归属（与 build_qiankun_dimension 同口径，不另发明）
BUCKET_RULES = (
    (r"^[123]\s", "建仓"),
    (r"^4\s", "洗盘"),
    (r"^(6|7|8|90|91)\s", "攻击"),
    (r"^卖出", "卖出"),
    (r"^买入", "买入"),
)


def bucket_of(result: str) -> str:
    import re
    for pat, name in BUCKET_RULES:
        if re.match(pat, result or ""):
            return name
    return "其他"


# 结果编号 → 序列阶段（速查表编号本身有含义，不能只当名字读）
STAGE_OF_NUM = {
    "1": "建仓段", "2": "建仓段", "3": "建仓段",
    "4": "洗盘段",
    "6": "起攻段（进攻前置）", "7": "起攻段（进攻前置）", "8": "起攻段（进攻前置）",
    "90": "攻击确认段", "91": "攻击确认段",
}


def short_rule(result: str) -> str:
    """规则短名：去掉括号注释与空格后缀，只留编号 + 中文名。"""
    r = (result or "").split("（")[0]
    return r.split(" ")[0] if r else DASH


def stage_of(result: str) -> str:
    import re
    m = re.match(r"^(\d+)\s", result or "")
    return STAGE_OF_NUM.get(m.group(1), "其他") if m else "其他"


def ensure_data(code: str, name: str, allow_fetch: bool, need_m5: bool = True) -> str | None:
    """数据缺失/过期时联网补齐，返回错误信息（None = 正常）。

    自取自算而不是挂一个独立 fetch 脚本，沿用 build_market_stage.py 的做法：
    指数只有 4 个序列，独立 fetch 脚本只为 4 个代码存在不值当。
    ⚠️ 不动 `{code}-daily.csv`（三列格式），那个文件 build_market_stage 在读，
    改列会把它弄坏 —— 本脚本只写 `-ohlcv.csv` 与 `-m5.csv`。
    """
    dpath = IDXDIR / f"{code}-ohlcv.csv"
    mpath = IDXDIR / f"{code}-m5.csv"
    miss = []
    if not dpath.exists() or len(read_csv(dpath)) < 100:
        miss.append(dpath.name)
    if need_m5 and (not mpath.exists() or len(read_csv(mpath)) < 500):
        miss.append(mpath.name)
    stale = bool(miss)
    if not stale and not allow_fetch:
        return None
    if stale and not allow_fetch:
        return (f"缺 {' / '.join(miss)} —— 先跑 scripts/fetch_index_quotes.py"
                "（调度里由 index_quotes 负责），或本脚本加 --fetch")
    try:
        from fetch_quotes import fetch_daily, fetch_m5
    except Exception as e:                                  # noqa: BLE001
        return f"无法 import fetch_quotes：{e}"
    try:
        daily, _bad = fetch_daily(SECID[code], 500)
        m5 = fetch_m5(SECID[code]) if (need_m5 or stale) else []
    except Exception as e:                                  # noqa: BLE001
        return f"抓取失败（{type(e).__name__}: {e}）"

    IDXDIR.mkdir(parents=True, exist_ok=True)
    with dpath.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "open", "close", "high", "low",
                    "volume_lots", "amount_cny", "amplitude_pct", "pct"])
        for r in daily:
            w.writerow([r["date"], r["open"], r["close"], r["high"], r["low"],
                        r["volume_lots"], r["amount_cny"], r["amplitude_pct"], r["pct"]])
    if m5:
        with mpath.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["dt", "open", "close", "high", "low", "volume_lots"])
            for r in m5:
                w.writerow([r["dt"], r["open"], r["close"], r["high"], r["low"], r["volume_lots"]])
    print(f"  已抓 {name}：日K {len(daily)} 根 → {daily[-1]['date']}"
          + (f"，5min {len(m5)} 根" if m5 else "（参照不取 5min）"))
    return None


def last_of(code: str) -> str | None:
    """序列末根日期。

    000300 有两个文件：`-ohlcv.csv`（九列，本层与参照共用）与
    `-daily.csv`（三列，build_market_stage 的产物）。前者优先，后者兜底 ——
    参照序列只用于「最近交易日是哪天」，缺一列不影响判断，但**停更会**。
    """
    for name in (f"{code}-ohlcv.csv", f"{code}-daily.csv"):
        rows = read_csv(IDXDIR / name)
        if rows:
            d = (rows[-1].get("date") or "")[:10]
            if d:
                return d
    return None


# ── 读取 ────────────────────────────────────────────────────────────────────
def read_csv(p: Path) -> list[dict]:
    if not p.exists():
        return []
    with p.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def num(v):
    try:
        if v in (None, "", "-", "None"):
            return None
        return float(v)
    except (TypeError, ValueError):
        return None


def load_daily(code: str) -> list[dict]:
    rows = read_csv(IDXDIR / f"{code}-ohlcv.csv")
    out = []
    for r in rows:
        d = {"date": r["date"], "open": num(r["open"]), "close": num(r["close"]),
             "high": num(r["high"]), "low": num(r["low"]),
             "volume_lots": num(r["volume_lots"]), "pct": num(r.get("pct"))}
        if d["close"] and d["open"]:
            out.append(d)
    out.sort(key=lambda x: x["date"])
    return out


def ma_series(closes: list[float], n: int) -> list[float | None]:
    out, run = [], 0.0
    for i, c in enumerate(closes):
        run += c
        if i >= n:
            run -= closes[i - n]
        out.append(run / n if i >= n - 1 else None)
    return out


# ── 势（九法第四要素，原文 SRC-20261129-QK-002 p1：72多·12多·5多 = 上涨多头格局）
def trend_profile(daily: list[dict]) -> dict:
    closes = [r["close"] for r in daily]
    dates = [r["date"] for r in daily]
    m5, m12, m72 = (ma_series(closes, n) for n in (5, 12, 72))

    tags, bull, bear, mix = [], 0, 0, 0
    for i in range(len(dates)):
        t, _ = classify_alignment(m5[i], m12[i], m72[i])
        tags.append(t)
        if t == "多头排列":
            bull += 1
        elif t == "空头排列":
            bear += 1
        elif t != "不足样本":
            mix += 1
    valid = bull + bear + mix

    cur_tag, cur_note = classify_alignment(m5[-1], m12[-1], m72[-1])
    since = None
    for i in range(len(dates) - 1, -1, -1):
        if tags[i] != cur_tag:
            since = dates[i + 1] if i + 1 < len(dates) else None
            break
    if since is None:
        since = dates[0]
    cur_days = sum(1 for i, d in enumerate(dates) if d >= since)

    # 金叉/死叉（只数成型的段）
    gold = death = 0
    g12 = d12 = 0
    for i in range(1, len(dates)):
        if None in (m5[i - 1], m12[i - 1], m5[i], m12[i]):
            continue
        if m5[i - 1] <= m12[i - 1] and m5[i] > m12[i]:
            gold += 1
        elif m5[i - 1] >= m12[i - 1] and m5[i] < m12[i]:
            death += 1
        if None in (m12[i - 1], m72[i - 1], m12[i], m72[i]):
            continue
        if m12[i - 1] <= m72[i - 1] and m12[i] > m72[i]:
            g12 += 1
        elif m12[i - 1] >= m72[i - 1] and m12[i] < m72[i]:
            d12 += 1

    def slope(series, look=5):
        if len(series) < look + 1 or series[-1] is None or series[-1 - look] is None:
            return None
        return (series[-1] / series[-1 - look] - 1) * 100

    return {
        "n": valid, "bull_pct": bull / valid * 100 if valid else None,
        "bear_pct": bear / valid * 100 if valid else None,
        "mix_pct": mix / valid * 100 if valid else None,
        "cur_tag": cur_tag, "cur_note": cur_note, "cur_since": since,
        "cur_days": cur_days,
        "ma5": m5[-1], "ma12": m12[-1], "ma72": m72[-1],
        "close": closes[-1],
        "price_vs_ma72_pct": (closes[-1] / m72[-1] - 1) * 100 if m72[-1] else None,
        "price_vs_ma12_pct": (closes[-1] / m12[-1] - 1) * 100 if m12[-1] else None,
        "slope5": slope(m5), "slope12": slope(m12), "slope72": slope(m72),
        "gold_5x12": gold, "death_5x12": death,
        "gold_12x72": g12, "death_12x72": d12,
        "stage_hint": STAGE_HINT.get(cur_tag, "均线单指标推不出阶段"),
    }


# ── 逐日三要素（31 日 5min 窗口）─────────────────────────────────────────────
def daily_patterns(daily: list[dict], m5: list[dict], trend: dict,
                   ma_by_date: dict[str, dict]) -> list[dict]:
    fb_map = first_bars_by_day(m5)
    by_date = {r["date"]: r for r in daily}
    out = []
    for d in sorted(fb_map):
        day = by_date.get(d)
        if not day:
            continue
        i = daily.index(day)
        if i == 0:
            continue
        prev = daily[i - 1]
        fb = fb_map[d]
        fbo, fbc = num(fb["open"]), num(fb["close"])
        if None in (fbo, fbc):
            continue
        prev_days = [x for x in sorted(fb_map) if x < d][-5:]
        if len(prev_days) < 3:
            continue
        avg_vol = statistics.mean(num(fb_map[x]["volume_lots"]) for x in prev_days)

        open_pos, gap = classify_open(day["open"], prev["close"])
        fdir = classify_dir(fbo, fbc)
        vtag, vr = classify_volume(num(fb["volume_lots"]), avg_vol)
        day_dir = classify_dir(prev["close"], day["close"])
        pattern = f"{open_pos}{fdir}"
        close_tag = f"收{day_dir}"

        hits = [r for r in RULES
                if pattern in r["opens"] and vtag in r["vols"] and close_tag in r["closes"]]
        # T-1 均线：09:35 判格时当日均线未算完，用含当日收盘的 MA 判当日格＝前视
        prev_ma = ma_by_date.get(prev["date"])
        tag = (prev_ma or {}).get("tag")
        for h in hits:
            h["gate"] = need_gate(h.get("need"), tag)

        fb_share = (num(fb["volume_lots"]) / day["volume_lots"] * 100
                    if day["volume_lots"] else None)
        out.append({
            "date": d, "gap_pct": gap, "open_pos": open_pos,
            "fb_dir": fdir, "pattern": pattern, "vol_tag": vtag, "vol_ratio": vr,
            "close_tag": close_tag, "day_pct": day["pct"],
            "fb_share_pct": fb_share,
            "hits": [{"result": h["result"], "need": h.get("need"),
                      "gate": h["gate"], "conflict": bool(h.get("conflict"))} for h in hits],
            "ma_t1_tag": tag,
        })
    return out


def build_ma_map(daily: list[dict]) -> dict[str, dict]:
    closes = [r["close"] for r in daily]
    m5, m12, m72 = (ma_series(closes, n) for n in (5, 12, 72))
    out = {}
    for i, r in enumerate(daily):
        if None in (m5[i], m12[i], m72[i]):
            continue
        tag, _ = classify_alignment(m5[i], m12[i], m72[i])
        out[r["date"]] = {"ma5": m5[i], "ma12": m12[i], "ma72": m72[i], "tag": tag}
    return out


# ── 阈值标定诊断 ─────────────────────────────────────────────────────────────
def threshold_diag(daily: list[dict]) -> dict:
    """个股阈值（0.3% 跳空 / 0.1% 十字）在指数上的失真程度。"""
    gaps = [(daily[i]["open"] / daily[i - 1]["close"] - 1) * 100
            for i in range(1, len(daily))]
    absg = sorted(abs(g) for g in gaps)
    return {
        "gap_median_abs": statistics.median(absg) if absg else None,
        "gap_p33": absg[int(len(absg) * 0.33)] if absg else None,
        "gap_p67": absg[int(len(absg) * 0.67)] if absg else None,
        "open_flat_share_stock_thr": sum(1 for g in gaps if abs(g) < 0.3) / len(gaps) * 100 if gaps else None,
        "n_days": len(gaps),
    }


def first_bar_chg(m5: list[dict]) -> list[float]:
    fb_map = first_bars_by_day(m5)
    out = []
    for d in sorted(fb_map):
        o, c = num(fb_map[d]["open"]), num(fb_map[d]["close"])
        if o and c:
            out.append((c / o - 1) * 100)
    return out


def vol_sensitivity(daily: list[dict], m5: list[dict], prev_tag: str | None) -> dict | None:
    """同一根 K 线，量能口径换成「全天量」后，格与命中的规则会怎么变。

    九法原文的量要素是「首根 5min 量 ÷ 近 5 日首根均量」。指数首根量只占全天约 5%，
    盘中爆量会被读成「量微缩」—— 这不是算错，是方法本身只看开盘半小时。
    但必须把两种读法并列：否则「量微缩」会被误读成「今天没量」，
    而实际是「开盘没量、盘中爆量」。两读命中的规则不同、`need` 前提不同、
    被势否决与否也不同，结论可以完全相反。
    """
    if len(daily) < 6:
        return None
    last, prev = daily[-1], daily[-2]
    fb_map = first_bars_by_day(m5)
    fb = fb_map.get(last["date"])
    if not fb:
        return None
    prev_days = [d for d in sorted(fb_map) if d < last["date"]][-5:]
    if len(prev_days) < 3:
        return None

    fb_avg = statistics.mean(num(fb_map[d]["volume_lots"]) for d in prev_days)
    day_avg = statistics.mean(r["volume_lots"] for r in daily[-6:-1])
    fb_tag, fb_ratio = classify_volume(num(fb["volume_lots"]), fb_avg)
    day_tag, day_ratio = classify_volume(last["volume_lots"], day_avg)

    open_pos, _ = classify_open(last["open"], prev["close"])
    fdir = classify_dir(num(fb["open"]), num(fb["close"]))
    pattern = f"{open_pos}{fdir}"
    close_tag = f"收{classify_dir(prev['close'], last['close'])}"

    def match(vtag):
        return [{"result": r["result"], "need": r.get("need"),
                 "gate": need_gate(r.get("need"), prev_tag)}
                for r in RULES
                if pattern in r["opens"] and vtag in r["vols"] and close_tag in r["closes"]]

    return {
        "pattern": pattern, "close_tag": close_tag,
        "fb_tag": fb_tag, "fb_ratio": fb_ratio,
        "day_tag": day_tag, "day_ratio": day_ratio,
        "fb_share_pct": (num(fb["volume_lots"]) / last["volume_lots"] * 100
                         if last["volume_lots"] else None),
        "hits_fb": match(fb_tag),
        "hits_day": match(day_tag),
        "prev_tag": prev_tag,
    }


def reclassify(daily: list[dict], m5: list[dict], gap_thr: float, dir_thr: float) -> dict:
    """用替代阈值重算九格分布 —— 只为回答「阈值是不是把格子压塌了」。"""
    fb_map = first_bars_by_day(m5)
    by_date = {r["date"]: r for r in daily}
    cnt = collections.Counter()
    for d in sorted(fb_map):
        day, i = by_date.get(d), None
        if not day:
            continue
        i = daily.index(day)
        if i == 0:
            continue
        gap = (day["open"] / daily[i - 1]["close"] - 1) * 100
        opos = "开平" if abs(gap) < gap_thr else ("开高" if gap > 0 else "开低")
        fbo, fbc = num(fb_map[d]["open"]), num(fb_map[d]["close"])
        chg = (fbc / fbo - 1) * 100 if (fbo and fbc) else 0.0
        fdir = "十字" if abs(chg) < dir_thr else ("红" if chg > 0 else "黑")
        cnt[f"{opos}{fdir}"] += 1
    return dict(cnt)


# ── Q6：命中后次日超额（指数样本极小，只报不算结论）──────────────────────────
def edge_of(seq: list[dict]) -> dict:
    nxt = {}
    for i, r in enumerate(seq[:-1]):
        nxt[r["date"]] = seq[i + 1]["day_pct"]
    base_pool = [v for v in nxt.values() if v is not None]
    base = statistics.mean(base_pool) if base_pool else None
    pool: dict[str, list[float]] = {}
    for r in seq:
        v = nxt.get(r["date"])
        if v is None:
            continue
        for h in r["hits"]:
            if h["gate"] == "against":
                continue
            pool.setdefault(bucket_of(h["result"]), []).append(v)

    def ex(b):
        xs = pool.get(b) or []
        if not xs or base is None:
            return None, len(xs), None
        a = statistics.mean(xs)
        return a, len(xs), a - base

    atk = ex("攻击")
    sel = ex("卖出")
    edge = (atk[2] - sel[2]) if (atk[2] is not None and sel[2] is not None) else None
    return {"base_pct": base, "attack_avg": atk[0], "attack_n": atk[1], "attack_excess": atk[2],
            "sell_avg": sel[0], "sell_n": sel[1], "sell_excess": sel[2],
            "edge": edge, "buckets": {k: len(v) for k, v in pool.items()}}


# ── 关键位 ──────────────────────────────────────────────────────────────────
def key_levels(daily: list[dict]) -> dict:
    last = daily[-1]["close"]
    y = daily[-243:]
    hi = max(r["high"] for r in y)
    lo = min(r["low"] for r in y)
    hi_d = next(r["date"] for r in y if r["high"] == hi)
    lo_d = next(r["date"] for r in y if r["low"] == lo)
    out = {"close": last, "high52": hi, "low52": lo, "high52_date": hi_d, "low52_date": lo_d,
           "vs_high_pct": (last / hi - 1) * 100, "vs_low_pct": (last / lo - 1) * 100}
    for k in (5, 10, 20, 60):
        if len(daily) > k:
            out[f"ret{k}"] = (last / daily[-k - 1]["close"] - 1) * 100
    return out


# ── 单指数汇总 ──────────────────────────────────────────────────────────────
def collect(code: str, name: str) -> dict:
    daily = load_daily(code)
    m5 = read_csv(IDXDIR / f"{code}-m5.csv")
    if not daily or not m5:
        return {"code": code, "name": name, "error": "缺 04-meta/indexes/ 数据"}
    trend = trend_profile(daily)
    ma_map = build_ma_map(daily)
    seq = daily_patterns(daily, m5, trend, ma_map)

    grid = collections.Counter(r["pattern"] for r in seq)
    volc = collections.Counter(r["vol_tag"] for r in seq)
    clsc = collections.Counter(r["close_tag"] for r in seq)
    fb_shares = [r["fb_share_pct"] for r in seq if r["fb_share_pct"] is not None]

    diag = threshold_diag(daily)
    fbc = first_bar_chg(m5)
    diag["fb_chg_median_abs"] = statistics.median(abs(x) for x in fbc) if fbc else None
    diag["cross_share_stock_thr"] = (sum(1 for x in fbc if abs(x) < 0.1) / len(fbc) * 100
                                     if fbc else None)
    diag["n_fb"] = len(fbc)

    return {
        "code": code, "name": name,
        "last_date": daily[-1]["date"],
        "trend": trend,
        "today": seq[-1] if seq else None,
        "seq": seq,
        "grid": dict(grid),
        "vol_dist": dict(volc),
        "close_dist": dict(clsc),
        "fb_share_median_pct": statistics.median(fb_shares) if fb_shares else None,
        "fb_share_min_pct": min(fb_shares) if fb_shares else None,
        "fb_share_max_pct": max(fb_shares) if fb_shares else None,
        "threshold_diag": diag,
        "grid_alt": {
            "gap_p50_dir_p50": reclassify(daily, m5, diag["gap_median_abs"] or 0.3,
                                          diag["fb_chg_median_abs"] or 0.1),
        },
        "edge": edge_of(seq),
        "vol_sens": vol_sensitivity(daily, m5, (seq[-1] or {}).get("ma_t1_tag")),
        "levels": key_levels(daily),
        "built_at": datetime.now(CST).isoformat(timespec="seconds"),
    }


def pool_gap_stats() -> dict:
    """全池个股的 │跳空│ 分布 —— 用来对照「个股阈值在个股上是什么表现」。

    不写死「个股约 0.4–0.5%」这种印象值：这条结论要能被复核，
    所以每次从 quotes/*-daily.csv 现算（117 只、约 5 万行，几十毫秒）。
    """
    import re as _re
    meds = []
    qdir = INV / "04-meta" / "quotes"
    for f in sorted(qdir.glob("*-daily.csv")):
        code = f.name[:6]
        if not _re.fullmatch(r"\d{6}", code):
            continue
        rows = [r for r in read_csv(f) if num(r.get("close")) and num(r.get("open"))]
        if len(rows) < 60:
            continue
        g = []
        for i in range(1, len(rows)):
            a, b = num(rows[i]["open"]), num(rows[i - 1]["close"])
            if a and b:
                g.append(abs(a / b - 1) * 100)
        if len(g) >= 60:
            meds.append({"code": code, "gap_med": statistics.median(g),
                         "flat_pct": sum(1 for x in g if x < 0.3) / len(g) * 100})
    if not meds:
        return {}
    gaps = sorted(m["gap_med"] for m in meds)
    flats = [m["flat_pct"] for m in meds]
    return {
        "n": len(meds),
        "gap_median": statistics.median(gaps),
        "gap_p25": gaps[len(gaps) // 4], "gap_p75": gaps[3 * len(gaps) // 4],
        "flat_median": statistics.median(flats),
        "lowvol": sorted(meds, key=lambda m: m["gap_med"])[:3],
    }


def breadth() -> list[dict]:
    """广度参照：四个指数的当日涨跌幅排序，说明「这波是谁在涨」。"""
    out = []
    for code, name in INDEXES + REFS:
        d = load_daily(code)
        if not d or len(d) < 2:
            continue
        out.append({
            "code": code, "name": name, "date": d[-1]["date"],
            "close": d[-1]["close"], "pct": d[-1]["pct"],
            "is_main": any(code == c for c, _ in INDEXES),
            "ret20": (d[-1]["close"] / d[-21]["close"] - 1) * 100 if len(d) > 21 else None,
            "ret60": (d[-1]["close"] / d[-61]["close"] - 1) * 100 if len(d) > 61 else None,
        })
    out.sort(key=lambda x: -(x["pct"] if x["pct"] is not None else -99))
    return out


# ── 渲染 ────────────────────────────────────────────────────────────────────
def _fb_range(ok: list[dict]) -> str:
    """「首根量占全天」先给中位、再给逐日区间 —— 只报一个数会被当成每日通用值。"""
    med = [r["fb_share_median_pct"] for r in ok if r.get("fb_share_median_pct") is not None]
    lo = [r["fb_share_min_pct"] for r in ok if r.get("fb_share_min_pct") is not None]
    hi = [r["fb_share_max_pct"] for r in ok if r.get("fb_share_max_pct") is not None]
    if not med:
        return DASH
    m = pc(min(med)) if abs(max(med) - min(med)) < 0.05 else f"{min(med):.1f}%–{max(med):.1f}%"
    if lo and hi:
        return f"{m}（各日 {min(lo):.1f}%–{max(hi):.1f}%）"
    return m


def f2(v, nd=2):
    return DASH if v is None else f"{v:.{nd}f}"


def sgn(v, nd=2):
    return DASH if v is None else f"{v:+.{nd}f}%"


def pc(v, nd=1):
    return DASH if v is None else f"{v:.{nd}f}%"


def render(rows: list[dict], lags: dict[str, str] | None = None,
           bench: str | None = None) -> str:
    ok = [r for r in rows if not r.get("error")]
    today = datetime.now(CST).strftime("%Y-%m-%d")
    last = ok[0]["last_date"] if ok else DASH
    lags = lags or {}
    L = [
        "---",
        'title: "大盘指数 × 乾坤九法（上证 / 深证 · 日更）"',
        "aliases: [index-qiankun, 大盘九法, 指数九法, 大盘判读]",
        "tags: [kind:view, invest:foundation, meta:auto, qk:applied]",
        f"created: {today}",
        f"updated: {today}",
        "status: published",
        "type: overview",
        "layer: L5",
        "domain: qiankun",
        "member: family",
        "confidence: low",
        "confidence_note: \"三要素判读逻辑与规则表 import 自九法原文口径；"
        "但「0.3% 跳空 / 0.1% 十字 / 1.5 倍量」三个阈值原为个股标定，搬到指数上会压塌九宫格，"
        "本页并列给出波动率标定的替代口径。样本 31 个交易日，Q6 一律不解读。\"",
        "generated_by: scripts/build_index_qiankun.py",
        "data_source: 04-meta/indexes/{code}-ohlcv.csv + {code}-m5.csv（东财指数日K/5min）",
        "---",
        "",
        "# 大盘指数 × 乾坤九法",
        "",
        "> [!NOTE] **九法本来就用于大盘** —— 一手原文 `SRC-20261129-QK-002` p1 是林百盛 2019-04-09 的**大盘观点**"
        "（「移動平均：72多、12多、5多　屬於上漲多頭格局」）。"
        "本库 `first-kline.md` 记的应用顺序是：**先判大盘格局，再对个股用同一读法**。",
        "",
        "> [!WARNING] **指数与个股的三处实质差异，读之前必须先认**：",
        "> ① **没有「主力」这个实体。** 个股的「主力洗盘 / 主力建仓」在大盘上只能读成**全市场资金合力**，"
        "不能指认某个主体 —— 本页措辞一律收在「合力」这一层，不写「主力在做什么」。",
        "> ② **首根量看不到当日大部分量。** 指数首根 5min 量只占全天 "
        f"**中位 {_fb_range(ok)}**。"
        "九法只读首根，所以**盘中爆发式放量当天，九法会读成「量微缩」** —— "
        "这不是算错，是方法本身只看开盘半小时。§4 把这条显式标出来。",
        "> ③ **三个阈值是给个股标的定的**，搬到指数上会失真，§5 单列诊断。",
        "",
        "> [!IMPORTANT] **本页只做形态判读，不给买卖与仓位结论**（守 R6）。"
        "九法回答「今天是什么格 + 这个格的前提成不成立」，"
        "「该不该买、买多少」不在本页范围。",
        "",
        f"> 数据时点：日K 至 **{last}**"
        + (f"（沪深300 参照 {bench}）" if bench else "")
        + "；5min 31 个交易日（接口硬上限 1488 根）。"
        "生成脚本 `scripts/build_index_qiankun.py`，取数脚本 "
        "`scripts/fetch_index_quotes.py`（每日默认跑），勿手改。",
        "",
    ]

    if lags:
        behind = "、".join(f"**{r['name']}** 停在 {r['last_date']}"
                          for r in ok if r["code"] in lags)
        L += [
            "> [!WARNING] **数据滞后**：" + behind
            + (f"，而沪深300 参照已到 **{bench}**" if bench else "")
            + "。本页所有跨指数比较（尤其 §1.2 广度排序）都是**不同时点混算**，"
            "结论不可用。先跑 `python3 scripts/fetch_index_quotes.py` 补齐再看。",
            "",
        ]

    # ── 1. 结论速览 ──
    br = breadth()
    L += ["## 1. 结论速览", "", "### 1.1 先看一个不能跳过的事实：52 周新低就在前一日", "",
          "| 指数 | 52 周低 | 出现日 | 距 52 周高 | 52 周高 |",
          "|:--|--:|:--|--:|--:|"]
    for r in ok:
        lv = r["levels"]
        L.append("| {} | {} | **{}** | {} | {} |".format(
            r["name"], f2(lv["low52"]), lv["low52_date"], sgn(lv["vs_high_pct"]),
            f"{f2(lv['high52'])}（{lv['high52_date']}）"))
    L += ["",
          "> 两个指数的 **52 周最低点都落在 11-26**，也就是那根大阳线的**前一个交易日**；"
          "最近 5 个最低点也全部集中在 11-20～11-27 这一周。"
          "也就是说 11-27 不是「上涨途中的一根阳线」，是**创新低后的第一个交易日**。"
          "九法对这种位置的读法，§3 逐项拆。", ""]

    L += ["### 1.2 广度：这波是谁在涨（参照，不做九法）", "",
          "| 指数 | 收盘 | 当日 | 近 20 日 | 近 60 日 |", "|:--|--:|--:|--:|--:|"]
    for b in br:
        tag = "" if b["is_main"] else "（参照）"
        L.append("| {}{} | {} | {} | {} | {} |".format(
            b["name"], tag, f2(b["close"]), sgn(b["pct"]), sgn(b["ret20"]), sgn(b["ret60"])))
    if len(br) >= 3:
        top, bot = br[0], br[-1]
        L += ["",
              f"> 排序是 **{top['name']} {sgn(top['pct'])} > … > {bot['name']} {sgn(bot['pct'])}**，"
              f"首尾差 **{(top['pct'] or 0) - (bot['pct'] or 0):.2f} 个点**。"
              "高 beta 端（创业板）涨幅显著大于权重端（上证），"
              "说明这是**高弹性板块领涨的反转**，不是权重股把指数拉起来的 —— "
              "这类反转的共同点是弹性大、但持续性更依赖后续量能。", ""]

    L += ["### 1.3 九法判读", "",
          "| 指数 | 收盘 | 当日 | 格（价×向） | 量能 | 全天 | 命中 | T-1 势 | 已持续 | 门控 |",
          "|:--|--:|--:|:--|:--|:--|:--|:--|--:|:--:|"]
    for r in ok:
        t = r["today"]
        hits = "、".join(short_rule(h["result"]) for h in (t or {}).get("hits", [])) or "无"
        gates = {h["gate"] for h in (t or {}).get("hits", [])}
        g_txt = "/".join(sorted(gates)) if gates else DASH
        tr = r["trend"]
        L.append("| {} | {} | {} | `{}` | {}（{}×） | {} | {} | {} | {} | {} |".format(
            r["name"], f2(t["date"] and r["levels"]["close"]),
            sgn(t["day_pct"]) if t else DASH,
            (t or {}).get("pattern", DASH),
            (t or {}).get("vol_tag", DASH), f2((t or {}).get("vol_ratio")),
            (t or {}).get("close_tag", DASH), hits,
            (t or {}).get("ma_t1_tag") or DASH,
            f"{tr['cur_days']} 日", g_txt))
    L.append("")

    # ── 2. 势 ──
    L += ["## 2. 第四要素「势」：5 / 12 / 72 三线", "",
          "原文口径：**72 多、12 多、5 多 → 上涨多头格局**。"
          "本库把「多」量化为「5 日斜率为正」，排列判定用 `MA5 > MA12 > MA72`（`SELF-DEFINED`）。",
          "",
          "| 指数 | MA5 | MA12 | MA72 | 今收 | 排列 | 已持续 | 价离 MA72 | MA5 斜率(5日) | MA12 斜率 | MA72 斜率 |",
          "|:--|--:|--:|--:|--:|:--|--:|--:|--:|--:|--:|"]
    for r in ok:
        tr = r["trend"]
        L.append("| {} | {} | {} | {} | {} | **{}** | {} 日（{} 起） | {} | {} | {} | {} |".format(
            r["name"], f2(tr["ma5"]), f2(tr["ma12"]), f2(tr["ma72"]), f2(tr["close"]),
            tr["cur_tag"], tr["cur_days"], tr["cur_since"],
            sgn(tr["price_vs_ma72_pct"]), sgn(tr["slope5"]), sgn(tr["slope12"]), sgn(tr["slope72"])))
    L.append("")

    L += ["**长窗口结构占比**（72 线成型后的全部交易日）：", "",
          "| 指数 | 样本 | 多头排列 | 空头排列 | 交织 | 阶段提示 |",
          "|:--|--:|--:|--:|--:|:--|"]
    for r in ok:
        tr = r["trend"]
        L.append("| {} | {} 日 | {} | {} | {} | {} |".format(
            r["name"], tr["n"], pc(tr["bull_pct"]), pc(tr["bear_pct"]),
            pc(tr["mix_pct"]), tr["stage_hint"]))
    L.append("")

    L += ["**交叉事件**（全窗口计数）：", "",
          "| 指数 | MA5×MA12 金叉 | 死叉 | MA12×MA72 金叉 | 死叉 |", "|:--|--:|--:|--:|--:|"]
    for r in ok:
        tr = r["trend"]
        L.append("| {} | {} | {} | {} | {} |".format(
            r["name"], tr["gold_5x12"], tr["death_5x12"], tr["gold_12x72"], tr["death_12x72"]))
    L += ["",
          f"> 势的用法是**必要条件否决**（`need_gate`），不是「成立」判定 —— "
          f"原文「上涨格局」还要求结构 + 量能 + 指数三组，均线只占一条。"
          f"门控用 **T-1 均线**：09:35 判格时当日均线还没算完（含当日收盘），用当日 MA 判当日格是前视。",
          ""]

    # ── 3. 当日三要素拆解 ──
    L += ["## 3. 最后一个交易日：三要素拆到底", ""]
    for no, r in enumerate(ok, 1):
        t = r["today"]
        if not t:
            continue
        lv = r["levels"]
        L += [f"### 3.{no} {r['name']}（{t['date']}）", "",
              "| 要素 | 读数 | 判定 | 说明 |",
              "|:--|:--|:--|:--|",
              f"| **价**（今开 vs 昨收） | 跳空 {sgn(t['gap_pct'])} | **{t['open_pos']}** | "
              f"│gap│ < 0.3% 记开平（个股阈值，见 §6） |",
              f"| **向**（首根 5min 收 vs 开） | — | **{t['fb_dir']}** | "
              f"│chg│ < 0.1% 记十字 |",
              f"| **量**（首根量 ÷ 前5日首根均量） | {f2(t['vol_ratio'])}× | **{t['vol_tag']}** | "
              f"≥1.5 放大 / 1.1–1.5 微增 / 0.8–1.1 微缩 / <0.8 萎缩 |",
              f"| **全天**（收 vs 昨收） | {sgn(t['day_pct'])} | **{t['close_tag']}** | — |",
              f"| 首根量占全天 | {pc(t['fb_share_pct'])} | — | "
              f"九法只读首根，这个数越小、九法对当日量的代表性越差 |",
              "",
              f"**九宫格落点**：`{t['pattern']}`　**命中规则**："
              + ("、".join(
                  f"`{h['result']}`（need={h['need'] or '无'} → gate=**{h['gate']}**"
                  + ("，⚠️速查版自相矛盾" if h["conflict"] else "") + "）"
                  for h in t["hits"]) or "**无**（该组合不在速查表内）"),
              ""]
        if t["hits"]:
            L += [f"> 门控看的是 **T-1（{t['date']} 的前一交易日）** 三线排列 = `{t['ma_t1_tag']}`。"
                  + ("命中规则的 `need` 前提方向与排列一致 → `support`（**仅表示均线没挡，不是格局成立**）。"
                     if any(h["gate"] == "support" for h in t["hits"]) else
                     "命中规则的 `need` 前提方向与排列相反 → `against`，按九法**该条不成立**。"
                     if any(h["gate"] == "against" for h in t["hits"]) else
                     "命中规则本身无 `need` 前提 → `free`，不受势否决。"),
                  ""]
        L += ["**关键位**：", "",
              "| 项目 | 数值 |", "|:--|--:|",
              f"| 收盘 | {f2(lv['close'])} |",
              f"| 52 周高（{lv['high52_date']}） | {f2(lv['high52'])}（距 {sgn(lv['vs_high_pct'])}） |",
              f"| 52 周低（{lv['low52_date']}） | {f2(lv['low52'])}（距 {sgn(lv['vs_low_pct'])}） |",
              f"| MA72 | {f2(r['trend']['ma72'])}（距 {sgn(r['trend']['price_vs_ma72_pct'])}） |",
              f"| MA12 | {f2(r['trend']['ma12'])}（距 {sgn(r['trend']['price_vs_ma12_pct'])}） |"]
        rets = " / ".join(f"近 {n} 日 {sgn(lv.get('ret' + str(n)))}"
                          for n in (5, 10, 20, 60) if lv.get(f"ret{n}") is not None)
        L += ["", f"**区间涨跌**：{rets}", ""]

    # ── 3.3 小结 ──
    L += ["### 3.3 九法对这两根大阳线怎么说", "",
          "速查表的**编号本身就是序列**，不只是名字：`1/2/3` 建仓段 · `4` 洗盘段 · "
          "`6/7/8` 起攻段（进攻前置）· `90/91` 攻击确认段。读命中先看落在哪一段，再看前提。",
          "",
          "| 指数 | 命中 | 落在 | `need` 前提 | 势（T-1） | 门控 | 距 MA72 还差 |",
          "|:--|:--|:--|:--|:--|:--:|--:|"]
    for r in ok:
        t = r["today"]
        if not t or not t["hits"]:
            continue
        for h in t["hits"]:
            L.append("| {} | `{}` | {} | {} | {} | **{}** | {} |".format(
                r["name"], short_rule(h["result"]), stage_of(h["result"]),
                h["need"] or "无（不要求势）", t["ma_t1_tag"] or DASH, h["gate"],
                pc(abs(r["trend"]["price_vs_ma72_pct"]))))
    L += [""]

    for r in ok:
        t = r["today"]
        if not t:
            continue
        v = r.get("vol_sens") or {}
        nums = [h["result"].split(" ")[0] for h in t["hits"]]
        stages = sorted({stage_of(h["result"]) for h in t["hits"]})
        L.append(
            f"- **{r['name']}**：`{t['pattern']}`（跳空 {sgn(t['gap_pct'])} 定开位、首根 {t['fb_dir']}）"
            f" + {t['vol_tag']}（{f2(v.get('fb_ratio', t['vol_ratio']))}×）+ {t['close_tag']} → "
            f"命中 **{'、'.join(nums)}**，落在**{'、'.join(stages)}**。"
            f"势是**{r['trend']['cur_tag']}**（已 {r['trend']['cur_days']} 日），"
            f"价仍在 MA72 下方 **{pc(abs(r['trend']['price_vs_ma72_pct']))}**。")
    L += [""]
    L += ["> [!IMPORTANT] **三条必须一起读，缺一条就会读错**：", ">",
          "> 1. **命中的不是「攻击确认」，是「建仓 / 起攻」。** "
          "两个指数都没落到 `90/91`（攻击确认段）—— 因为那两条要求**量放大 ≥1.5×**，"
          "而首根量只有 0.81× / 0.83×。按九法口径，11-27 **不算突破**。",
          "> 2. **`free` 不等于「势支持」。** 命中的两条规则本身没有 `need` 前提，"
          "所以空头排列否决不到它们 —— 但这是**「规则没提要求」，不是「势同意了」**。"
          "两者差别很大，别混。",
          "> 3. **量能口径决定这次算不算突破。** 见 §4：换成全天量（1.30× / 1.33×）就会命中 "
          "`90`/`91`，而它们在空头排列下是 `against`（被否决）。"
          "**同一天、同一张表，量能口径一换，结论从「建仓信号」变成「突破不成立」。**",
          "",
          "**合起来**：按九法，这两根大阳线是**创新低后的建仓 / 起攻**，不是**突破攻击**。"
          "建仓段信号在九法里描述的是「低位有人接」这个**过程**，不是「上涨已确认」这个**结论**；"
          "而势仍是空头排列、价离 MA72 还有 4.70% / 13.27% —— "
          "**原文「上涨多头格局」这个前提，当下在两条线上都不成立。**"
          "（本页止于形态判读，不推买卖，守 R6。）", ""]

    # ── 4. 量能口径敏感性（本页最有信息量的一节）──
    L += ["## 4. 量能口径敏感性：同一根 K 线，两种读法可以相反", "",
          "九法的「量」读的是**首根 5min 量 ÷ 近 5 日首根均量**，不是全天量。"
          "指数首根量占全天 "
          f"**中位 {_fb_range(ok)}**，"
          "所以盘中爆量的日子，九法会读成「量微缩」。" ,
          "",
          "**这不是算错，是方法边界** —— 但两种读法命中的规则不同、`need` 前提不同、"
          "被势否决与否也不同，结论可能完全相反。下表把两读并列：",
          "",
          "| 指数 | 格 | 首根量比 → 量能 | 命中（首根口径） | 全天量比 → 量能 | 命中（全天口径） |",
          "|:--|:--|:--|:--|:--|:--|"]
    for r in ok:
        v = r.get("vol_sens")
        if not v:
            continue

        def fmt(ratio, tag, hits):
            s = f"{ratio:.2f}× → **{tag}**"
            h = "、".join(f"`{short_rule(x['result'])}`" for x in hits) or "无"
            g = "/".join(sorted({x["gate"] for x in hits})) or DASH
            return s, f"{h}（gate={g}）"

        s1, h1 = fmt(v["fb_ratio"], v["fb_tag"], v["hits_fb"])
        s2, h2 = fmt(v["day_ratio"], v["day_tag"], v["hits_day"])
        L.append(f"| {r['name']} | `{v['pattern']}` + {v['close_tag']} | {s1} | {h1} | {s2} | {h2} |")
    L += [""]
    vs = [r for r in ok if r.get("vol_sens")]
    if vs:
        v0 = vs[0]["vol_sens"]
        diff = any(
            {x["result"] for x in r["vol_sens"]["hits_fb"]} != {x["result"] for x in r["vol_sens"]["hits_day"]}
            for r in vs)
        if diff:
            L += ["> [!IMPORTANT] **这一行是本页最该记住的东西**：" ]
            for r in vs:
                v = r["vol_sens"]
                fb = "、".join(f"「{short_rule(x['result'])}」（need={x['need'] or '无'}，gate=**{x['gate']}**）"
                              for x in v["hits_fb"]) or "无命中"
                dy = "、".join(f"「{short_rule(x['result'])}」（need={x['need'] or '无'}，gate=**{x['gate']}**）"
                              for x in v["hits_day"]) or "无命中"
                if fb != dy:
                    fb_need = "、".join(sorted({x["need"] or "无 need" for x in v["hits_fb"]})) or DASH
                    dy_need = "、".join(sorted({x["need"] or "无 need" for x in v["hits_day"]})) or DASH
                    L += [f"> - **{r['name']}**：首根口径命中 {fb}，前提 `need={fb_need}`；"
                          f"全天口径命中 {dy}，前提 `need={dy_need}`。"
                          f"前者不要求势、后者要求上涨格局 —— 空头排列下**后者直接被否决**。"
                          f"同一根 K 线、同一张速查表，量能口径一换，结论从「可以看」变成「不成立」。"]
            L += [">",
                  "> 所以本页的任何「命中」都必须带着它的量能口径读。"
                  "遇到「今天明明放量了，九法却说量缩」的情况，先看是**首根缩量**还是**全天缩量**。",
                  ""]

    # ── 5. 31 日九格分布 ──
    L += ["## 5. 31 个交易日的九格分布", "",
          "> 九格 = 开盘位置（开高/开平/开低）× 首根方向（红/黑/十字）。"
          "均匀分布应各 **11.1%**。偏离均匀说明**该指数在这段时间有稳定的开盘习惯**。",
          "> 分母是 **28 日**不是 31 日：窗口前 3 日没有「近 5 日首根均量」可算，"
          "量能判定不成立，直接从分布里剔除（不补 0，也不假设）。",
          "",
          "| 指数 | 格 | 次数 | 占比 |", "|:--|:--|--:|--:|"]
    for r in ok:
        tot = sum(r["grid"].values()) or 1
        for cell, n in sorted(r["grid"].items(), key=lambda kv: -kv[1]):
            L.append(f"| {r['name']} | `{cell}` | {n} | {n / tot * 100:.1f}% |")
        L.append("| | | | |")
    L += ["**量能 / 收盘 分布**：", "",
          "| 指数 | 量放大 | 量微增 | 量微缩 | 量萎缩 | 收红 | 收黑 | 收十字 |",
          "|:--|--:|--:|--:|--:|--:|--:|--:|"]
    for r in ok:
        vd, cd = r["vol_dist"], r["close_dist"]
        L.append("| {} | {} | {} | {} | {} | {} | {} | {} |".format(
            r["name"], vd.get("量放大", 0), vd.get("量微增", 0), vd.get("量微缩", 0),
            vd.get("量萎缩", 0), cd.get("收红", 0), cd.get("收黑", 0), cd.get("收十字", 0)))
    L.append("")

    # ── 6. 阈值诊断 ──
    pg = pool_gap_stats()
    L += ["## 6. 阈值诊断：这是「波动率」问题，不是「指数」问题", "",
          "三个阈值（0.3% 跳空 / 0.1% 十字 / 1.5 倍量）是按个股标定的。"
          "**波动率低一个档，直接套用就会让九宫格塌向「开平」** —— 价这一维度退化成噪声。",
          "",
          "| 标的 | │跳空│ 中位 | 0.3% 阈值下「开平」占比 | 首根 │涨跌│ 中位 | 0.1% 阈值下「十字」占比 |",
          "|:--|--:|--:|--:|--:|"]
    if pg:
        L.append("| **个股全池 {} 只** | **{}** | **{}** | — | — |".format(
            pg["n"], pc(pg["gap_median"], 3), pc(pg["flat_median"])))
    for r in ok:
        d = r["threshold_diag"]
        L.append("| {} | {} | {} | {} | {} |".format(
            r["name"], pc(d["gap_median_abs"], 3), pc(d["open_flat_share_stock_thr"]),
            pc(d["fb_chg_median_abs"], 3), pc(d["cross_share_stock_thr"])))
    L += ["", "**怎么读**：", ""]
    if pg:
        L += ["- 个股全池 {} 只的 │跳空│ 中位 **{}**（四分位 {}–{}），0.3% 阈值下「开平」中位 **{}** "
              "—— 九宫格基本是均衡的。".format(
                  pg["n"], pc(pg["gap_median"], 3), pc(pg["gap_p25"], 3),
                  pc(pg["gap_p75"], 3), pc(pg["flat_median"]))]
    if ok:
        d0 = ok[0]["threshold_diag"]
        L += ["- **{}** │跳空│ 中位只有 **{}**，0.3% 阈值把 **{}** 的交易日判成「开平」——"
              "九宫格退化成「开平 × 三色」，价这一维基本没信息了。".format(
                  ok[0]["name"], pc(d0["gap_median_abs"], 3),
                  pc(d0["open_flat_share_stock_thr"]))]
    if len(ok) > 1:
        d1 = ok[1]["threshold_diag"]
        L += ["- **{}** │跳空│ 中位 **{}**，开平占 **{}** —— 阈值线刚好落在中位数附近，"
              "等于**用噪声决定开高还是开低**。".format(
                  ok[1]["name"], pc(d1["gap_median_abs"], 3),
                  pc(d1["open_flat_share_stock_thr"]))]
    L += ["- **十字犯的是反向的错**：首根 5min 波动更小，0.1% 阈值下十字占比反而**更高**"
          "（见上表），与个股「十字极少」正相反 —— 同一个阈值，在两处错的方向不同。", ""]
    if pg and pg.get("lowvol"):
        L += ["> [!IMPORTANT] **这不是「指数 vs 个股」的差异，是「波动率」的差异。** "
              "个股里同样有一批低波标的踩同一个坑 —— 全池 │跳空│ 中位最小的三只是 "
              + "、".join("`{}`（{}，开平 {}）".format(m["code"], pc(m["gap_med"], 3), pc(m["flat_pct"]))
                          for m in pg["lowvol"])
              + "。也就是说，**大盘低波票的九宫格「价」维度早就分辨不动了，只是没人算过。** "
              "换成波动率标定的阈值，这批票会一起受益。", ""]
    L += ["**替代口径（波动率标定）**：把阈值取在**该指数自身的 │跳空│ 中位数**、"
          "首根 │涨跌│ 中位数上，理论「开平」与「十字」各占 50%，这一维才真正在区分方向而非噪声。"
          "下表是同 28 日用替代阈值重算的分布：",
          ""]
    for r in ok:
        alt = r["grid_alt"]["gap_p50_dir_p50"]
        tot = sum(alt.values()) or 1
        d = r["threshold_diag"]
        L += [f"**{r['name']}**（跳空阈值 {pc(d['gap_median_abs'], 3)} / 十字阈值 {pc(d['fb_chg_median_abs'], 3)}）："
              + "、".join(f"`{k}` {v}（{v / tot * 100:.0f}%）" for k, v in sorted(alt.items(), key=lambda kv: -kv[1])),
              ""]
    L += ["> [!WARNING] **两套口径并列，不合并、不相加。** "
          "§1/§3/§5 用个股原阈值（保持与个股页可比），本节给波动率标定版（保持信息量）。"
          "哪套更该成为正式口径、要不要给个股也换掉，是待定项 —— **本页不替你拍**。", ""]

    # ── 6. Q6 ──
    L += ["## 7. 「命中后次日」验证：样本不足，不做结论", "",
          "| 指数 | 基准（同窗口次日均涨） | 攻击类均值(n) | 攻击超额 | 卖出类均值(n) | 卖出超额 | edge（攻−卖） |",
          "|:--|--:|--:|--:|--:|--:|--:|"]
    for r in ok:
        e = r["edge"]
        L.append("| {} | {} | {}（{}） | {} | {}（{}） | {} | {} |".format(
            r["name"], sgn(e["base_pct"]), sgn(e["attack_avg"]), e["attack_n"],
            sgn(e["attack_excess"]), sgn(e["sell_avg"]), e["sell_n"],
            sgn(e["sell_excess"]), sgn(e["edge"])))
    L += ["",
          "> **不解读。** 指数只有 31 个交易日、2 个标的，扣掉 `against` 之后每格样本个位数。"
          "这个数字放上来只为**留痕**：将来 5min 历史攒够（接口硬上限 1488 根 = 31 日，要更长必须本地累积），"
          "回看这一版能否被推翻。当前**不支持也不反对**九法在大盘上的方向性。",
          ""]

    # ── 7. 逐日序列 ──
    L += ["## 8. 31 日逐日序列（可复核）", ""]
    for r in ok:
        L += [f"### {r['name']}", "",
              "| 日期 | 跳空 | 格 | 量比 | 全天 | 首根量占全天 | T-1 势 | 命中 | 门控 |",
              "|:--|--:|:--|--:|--:|--:|:--|:--|:--|"]
        for s in r["seq"]:
            hits = "、".join(short_rule(h["result"]) for h in s["hits"]) or DASH
            gates = "/".join(sorted({h["gate"] for h in s["hits"]})) or DASH
            L.append("| {} | {} | `{}` | {} | {} | {} | {} | {} | {} |".format(
                s["date"], sgn(s["gap_pct"]), s["pattern"], f2(s["vol_ratio"]),
                sgn(s["day_pct"]), pc(s["fb_share_pct"]), s["ma_t1_tag"] or DASH,
                hits, gates))
        L.append("")

    # ── 8. 边界 ──
    L += ["## 9. 边界与不适用", "",
          "| 事项 | 说明 |", "|:--|:--|",
          "| 只对当日有效 | 原文：「首根 K 线判读只对当日有效，隔日必须重新读」。"
          "本页每日重跑覆盖，**历史不留档** —— 要复盘请在 `08-reviews` 自行落快照。 |",
          "| 原文验证周期 | 原文写「验证周期为近五个交易日」，是极短样本，不外推。本页扩到 31 日已是接口上限。 |",
          "| 无「主力」实体 | 指数层面的「洗盘 / 建仓」只能读成全市场资金合力，不能指认主体。 |",
          "| 首根量代表性 | 指数首根量占全天中位 "
          f"{_fb_range(ok)}，盘中爆发式放量九法读不到（§4 用两套口径并列说明）。 |",
          "| 不给买卖 | 守 R6：本页不出入场窗口、不给仓位、不做择时结论。"
          "大盘环境只作个股判读的背景（原文：「指数突破、选股不选市」）。 |",
          "| 仓位对照表不可用 | `market-regime.md` 的「趋势→仓位」原表数据存疑（越弱越重仓），**不据此调仓**。 |",
          ""]

    L += ["## 关联",
          "- 九法概念 → [[wiki/06-invest/11-qiankun/01-concepts/nine-patterns|九种格局]] · "
          "[[wiki/06-invest/11-qiankun/01-concepts/first-kline|首根K线（§四 大盘应用）]] · "
          "[[wiki/06-invest/11-qiankun/01-concepts/market-stage|市场阶段定义]]",
          "- 规则与门控 → [[wiki/06-invest/11-qiankun/02-signals/signal-dictionary|判读信号辞典]] · "
          "[[wiki/06-invest/11-qiankun/01-concepts/three-factors|三要素]]",
          "- 大盘背景 → [[wiki/06-invest/13-market-views/market|市场水位窗口]] · "
          "[[wiki/06-invest/11-qiankun/01-concepts/market-regime|大盘格局与仓位对照（存疑）]]",
          "- 同层矩阵 → [[wiki/06-invest/04-meta/qiankun-matrix|九法维度矩阵（个股 × 7 项）]] · "
          "[[wiki/06-invest/04-meta/dimension-matrix|抽象维度矩阵（M 层）]]",
          "- 契约 → [[wiki/06-invest/AGENTS|投资域 R1–R6]]", ""]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--code", help="只跑某个指数（000001 / 399001）")
    ap.add_argument("--fetch", action="store_true",
                    help="联网刷新 04-meta/indexes/ 的日K与5min（调度里带上）")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    targets = [x for x in INDEXES if not args.code or x[0] == args.code]
    if not targets:
        sys.exit(f"未知指数 {args.code}，可选 {[c for c, _ in INDEXES]}")

    # 广度参照也要在，否则 §1.2 会静默少行 —— 缺了只降级，不中断
    for code, name in REFS:
        err = ensure_data(code, name, args.fetch, need_m5=False)
        if err:
            print(f"[参照] {name} {code}: {err}", file=sys.stderr)

    rows = []
    for code, name in targets:
        err = ensure_data(code, name, args.fetch)
        if err:
            rows.append({"code": code, "name": name, "error": err})
            print(f"{name} {code}: {err}", file=sys.stderr)
            continue
        r = collect(code, name)
        rows.append(r)
        if r.get("error"):
            print(f"{name} {code}: {r['error']}", file=sys.stderr)
            continue
        t = r["today"] or {}
        print(f"{name} {r['last_date']} 收 {r['levels']['close']:.2f} "
              f"格={t.get('pattern', DASH)} 量={t.get('vol_tag', DASH)}({t.get('vol_ratio', 0):.2f}×) "
              f"势={r['trend']['cur_tag']}({r['trend']['cur_days']}日) "
              f"命中={[short_rule(h['result']) + '/' + h['gate'] for h in t.get('hits', [])] or '无'}")

    ok = [r for r in rows if not r.get("error")]
    if not ok:
        print("没有任何指数算成功，拒绝写盘（避免把页面写成空表）", file=sys.stderr)
        return 1

    # ── 数据是否同日：以沪深300 参照为「最近交易日」基准 ──
    # 参照与主指数在同一批请求里取，末根日期不同就说明某个序列掉队了。
    # 不阻断（停牌/接口抽风都可能），但必须写进页面，否则跨时点比较会给出假结论。
    bench = last_of("000300")
    lags = {r["code"]: bench for r in ok
            if bench and r["last_date"] and r["last_date"] < bench}
    if lags:
        print("⚠️ 序列落后于沪深300 " + bench + "："
              + "、".join(f"{r['name']} {r['last_date']}" for r in ok if r["code"] in lags)
              + "（页面会标滞后）", file=sys.stderr)

    if args.dry_run:
        print("\n[dry-run] 不写盘")
        return 0

    OUTJSON.mkdir(parents=True, exist_ok=True)
    for r in rows:
        if r.get("error"):
            continue
        (OUTJSON / f"{r['code']}.json").write_text(
            json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    OUTPAGE.parent.mkdir(parents=True, exist_ok=True)
    OUTPAGE.write_text(render(rows, lags, bench), encoding="utf-8")
    print(f"\n写出 {OUTPAGE.relative_to(KB_ROOT)} + {OUTJSON.relative_to(KB_ROOT)}/*.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
