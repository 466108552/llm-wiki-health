#!/usr/bin/env python3
"""市场阶段候选（九法「上涨格局」等前提的机械化判定 + 逐条判据留痕）。

为什么要有这支脚本：
  九法速查表多条规则的适用前提是「上涨格局」「下跌」，而 market-stage.md 定的 5 个阶段
  此前只能手算（均线、结构、量能、指数四项）。手算会漂、会跳步、会挑对自己有利的那组。
  本脚本把 5 个阶段按**优先级**逐条走一遍，每条判据输出 passed + 实测值，**不跳步、不并项**。

守 R6：只输出「阶段候选 + 判据留痕」，**不判买卖、不生成入场窗口**。阶段结论由人确认（R6.2）。
守 R3：每条数值带单位 + 数据时点；守 R5：只描述已发生的均线/结构关系，不预测方向。

判据来源分层：
  - 5/12/72 三线方向 = 一手原文（SRC-20261129-QK-002：移動平均 72多、12多、5多 → 上漲多頭格局）
  - 量化阈值（斜率>0 记为"多"、3%/0.9/0.8/1.2 等分档）= 自建（SELF-DEFINED，见 market-stage §二）
  - 指数同步 = 沪深300 日K（04-meta/indexes/，本脚本自取自算）

指数同步为何不再读 comparison 产物（2026-11-29 改造）：
  comparison.json 里附带板块排名、行业位次等**实时**接口数据，重跑一次就换一个时点；
  用它当指数源，等于让"阶段判定"依赖一个随时漂移的旁路文件，且三只标的各自重复拉同一指数。
  现改为：指数日K 单独落 04-meta/indexes/{code}-daily.csv（可复现、可 diff），
  本脚本按**个股交易日**逐日对齐后自算近20日涨跌与超额；
  comparison.json 仅作回退（且必须 date 与个股末根一致，不允许跨时点拼接）。

输入：
  04-meta/quotes/{code}-daily.csv        日K（250 根，前复权）
  04-meta/ma/{code}-ma.json             均线快照（build_ma_lines.py 产出）
  04-meta/indexes/000300-daily.csv       沪深300 日K（缺失/过期时自动拉取，可 --no-fetch 禁止）
  04-meta/comparison/{code}-comparison.json  指数回退源（仅在无指数 CSV 时使用）

产出：
  04-meta/indexes/000300-daily.csv + _fetch_manifest.json
  04-meta/market-stage/{code}-stage.json    阶段候选 + 5 个阶段逐条判据 + 矛盾检测

用法：
  python3 scripts/build_market_stage.py 002241
  python3 scripts/build_market_stage.py 002241 --page <md>
  python3 scripts/build_market_stage.py --all
  python3 scripts/build_market_stage.py 002241 --refresh-index   # 强制重拉指数日K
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
MADIR = INV / "04-meta" / "ma"
CMPDIR = INV / "04-meta" / "comparison"
IDXDIR = INV / "04-meta" / "indexes"
OUT_DIR = INV / "04-meta" / "market-stage"
CST = timezone(timedelta(hours=8))

HDR = {"User-Agent": "Mozilla/5.0", "Referer": "https://quote.eastmoney.com/"}
HIST = "https://push2his.eastmoney.com/api/qt/stock/kline/get"

# 指数同步基准（§1.2 辅助组「指数同步」用的就是它）
BENCH = {"secid": "1.000300", "code": "000300", "name": "沪深300", "bars": 300}

# 自建阈值（原文只给定性字，阈值是本库补的；改这里必须同步改 market-stage §二）
TH = {
    "ma_spread_pct": 3.0,     # 均线两两差距 < 3% 记为"缠绕/交织"
    "vol_ok_up": 0.9,         # 上涨格局量能下限
    "vol_shrink": 0.8,        # 洗盘缩量上限
    "vol_flat": (0.8, 1.2),   # 整理"平稳"区间
    "index_flat_pct": 3.0,    # 指数近20日 |涨跌| < 3% 记为横盘
    "cross_recent_bars": 60,  # "刚金叉"的时效窗口
    "lookback": 20,           # 结构/量能/指数同步统一回看 20 根
}


# ── 基础读写 ────────────────────────────────────────────────────────────────
def load_json(p: Path) -> dict | None:
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def load_daily(code: str) -> list[dict]:
    p = QUOTES / f"{code}-daily.csv"
    if not p.exists():
        sys.exit(f"缺少日K，请先跑：python3 scripts/fetch_quotes.py {code}")
    with p.open(encoding="utf-8-sig") as f:
        return [r for r in csv.DictReader(f) if r.get("close")]


def load_ma(code: str, want_date: str) -> tuple[dict, str]:
    """取 target 日的均线快照：最新日用 {code}-ma.json，历史日用 {code}-ma-asof-{date}.json。

    build_ma_lines.py --date 会把历史快照另存为 asof 归档（不覆盖最新），这里按日期挑；
    必须 date 完全一致才可用——均线与日K 时点不一致时，斜率/排列/结构全部失效（R3）。
    """
    cands = [MADIR / f"{code}-ma-asof-{want_date}.json", MADIR / f"{code}-ma.json"]
    seen = []
    for p in cands:
        d = load_json(p)
        if d is None:
            continue
        seen.append(d.get("date"))
        if d.get("date") == want_date:
            return d, f"04-meta/ma/{p.name}"
    if not seen:
        sys.exit(f"缺少均线数据，请先跑：python3 scripts/build_ma_lines.py {code}")
    sys.exit(f"缺少 {want_date} 的均线快照（现有：{seen}）\n"
             f"  跑：python3 scripts/build_ma_lines.py {code} --date {want_date}")


def save_json(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def chk(label: str, passed: bool | None, detail: str, kind: str = "判据") -> dict:
    """一条判据。

    kind: 判据=参与通过判定 / 加强=只记录不计入 / 记录=不参与
    passed=None 表示**数据缺失**（不是"不满足"）——缺失项不否决阶段，但在结果上标"未确认"，
    避免"指数没数据"被静默当成"指数不支持"，把上涨格局错杀（宁可标未确认，不许猜）。
    """
    return {"label": label,
            "passed": None if passed is None else bool(passed),
            "detail": detail, "kind": kind}


# ── 指数日K（04-meta/indexes/）──────────────────────────────────────────────
def _valid_date(s: str) -> bool:
    """语义校验：月 1-12、日 1-31。

    与 fetch_quotes.is_valid_date 同口径：必须手工拆范围，不能用 date.fromisoformat
    （Python 3.13 实测对 '2026-09-23' 不抛异常），也不能只看打印结果
    （2026-11-29 曾把两根合法日期误判为坏数据并整根剔除，见 fetch_quotes 注释）。
    """
    try:
        y, m, d = str(s).split("-")
        return len(y) == 4 and 1990 <= int(y) <= 2100 and 1 <= int(m) <= 12 and 1 <= int(d) <= 31
    except (ValueError, AttributeError):
        return False


def read_index_csv(p: Path) -> list[dict]:
    if not p.exists():
        return []
    with p.open(encoding="utf-8-sig") as f:
        rows = [{"date": r["date"], "close": float(r["close"])}
                for r in csv.DictReader(f) if r.get("close")]
    return [r for r in rows if _valid_date(r["date"])]


def write_index_csv(p: Path, rows: list[dict]) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "close", "pct"])
        prev = None
        for r in rows:
            pct = "" if prev is None else round((r["close"] - prev) / prev * 100, 2)
            w.writerow([r["date"], r["close"], pct])
            prev = r["close"]


def fetch_index_daily(secid: str, bars: int) -> list[dict]:
    """指数日K（klt=101）。指数无复权差异，fqt=1 与默认一致。"""
    import requests
    r = requests.get(HIST, params={
        "secid": secid, "fields1": "f1,f2,f3,f4,f5,f6",
        "fields2": "f51,f53", "klt": 101, "fqt": 1, "end": "20500101", "lmt": bars,
    }, headers=HDR, timeout=20)
    r.raise_for_status()
    out = []
    for line in ((r.json().get("data") or {}).get("klines") or []):
        part = line.split(",")
        if len(part) >= 2 and _valid_date(part[0]):
            out.append({"date": part[0], "close": float(part[1])})
    return out


def update_index_manifest(path: Path, rows: list[dict], fetched: bool) -> None:
    mp = IDXDIR / "_fetch_manifest.json"
    man = load_json(mp) or {"files": {}}
    man.setdefault("files", {})[path.name] = {
        "benchmark": BENCH["name"],
        "secid": BENCH["secid"],
        "source": "push2his kline klt=101 fqt=1（指数日K，收盘）",
        "bars_requested": BENCH["bars"],
        "actual_bars": len(rows),
        "first_date": rows[0]["date"] if rows else None,
        "last_date": rows[-1]["date"] if rows else None,
        "fetched_at": datetime.now(CST).isoformat(timespec="seconds") if fetched else None,
        "note": "指数日K独立落盘，供 market-stage 指数同步自算；不依赖 comparison 实时产物",
    }
    man["built_at"] = datetime.now(CST).isoformat(timespec="seconds")
    save_json(mp, man)


def ensure_index_daily(refresh: bool = False, allow_fetch: bool = True) -> dict | None:
    """拿到基准指数日K：本地 CSV 优先；缺/过期且允许联网时拉取并落盘。"""
    path = IDXDIR / f"{BENCH['code']}-daily.csv"
    if not refresh:
        rows = read_index_csv(path)
        if rows:
            return {"rows": rows, "last_date": rows[-1]["date"],
                    "method": "local-csv", "path": f"04-meta/indexes/{path.name}"}
    if not allow_fetch:
        return None
    try:
        rows = fetch_index_daily(BENCH["secid"], BENCH["bars"])
    except ImportError:
        print("  ⚠️ 环境无 requests，无法拉取指数日K（可先跑 fetch_quotes.py，或用 --no-fetch 静默降级）",
              file=sys.stderr)
        return None
    except Exception as e:                                    # 网络/接口异常一律降级，不中断
        print(f"  ⚠️ 指数日K拉取失败：{type(e).__name__}: {e}", file=sys.stderr)
        rows = read_index_csv(path)
        return ({"rows": rows, "last_date": rows[-1]["date"],
                 "method": "local-csv(stale)", "path": f"04-meta/indexes/{path.name}"}
                if rows else None)
    if not rows:
        return None
    write_index_csv(path, rows)
    update_index_manifest(path, rows, fetched=True)
    return {"rows": rows, "last_date": rows[-1]["date"],
            "method": "fetched", "path": f"04-meta/indexes/{path.name}"}


def benchmark_sync(idx_data: dict | None, dates: list[str], idx: int,
                   stock_close: float) -> tuple[dict | None, list[str]]:
    """按**个股交易日**对齐指数，自算近 20 日指数涨跌与个股超额。

    对齐规则（R3 时点一致，不许跨时点拼接）：
      - 指数末根必须 == 个股末日，否则返回 None（宁缺不猜）；
      - 基准日取个股 20 根前那根；指数该日缺失则前推到最近不晚于它的交易日，并记 note。
    """
    notes: list[str] = []
    n = TH["lookback"]
    if idx < n:
        return None, [f"个股日K不足 {n + 1} 根，无法算近 {n} 日指数同步"]

    want = dates[idx]
    if idx_data is None:
        return None, ["无指数日K（04-meta/indexes 缺失且未联网拉取）"]
    rows = idx_data["rows"]
    last = rows[-1]["date"]
    if last < want:
        return None, [f"指数末根 {last} 早于个股目标日 {want}（拒绝跨时点比对，先刷新指数日K）"]

    close_map = {r["date"]: r["close"] for r in rows}
    idx_dates = [r["date"] for r in rows]

    def pick(d: str) -> float | None:
        if d in close_map:
            return close_map[d]
        cand = [x for x in idx_dates if x <= d]
        if not cand:
            return None
        notes.append(f"指数缺 {d}，前推至 {cand[-1]}")
        return close_map[cand[-1]]

    base_date = dates[idx - n]
    i0, i1 = pick(base_date), pick(want)
    if i0 is None or i1 is None:
        return None, [f"指数日K未覆盖 {base_date} ～ {want}"]

    idx_pct = round((i1 - i0) / i0 * 100, 2)
    idx_1d = None
    prev_map = {(r["date"]): r["close"] for r in rows}
    prev_date = dates[idx - 1] if idx >= 1 else None
    if prev_date and prev_date in prev_map:
        idx_1d = round((i1 - prev_map[prev_date]) / prev_map[prev_date] * 100, 2)

    return {
        "index": BENCH["name"],
        "secid": BENCH["secid"],
        "as_of": want,
        "window": {"from": base_date, "to": want, "bars": n},
        "pct_20d": idx_pct,
        "pct_1d": idx_1d,
        "method": idx_data["method"],
        "source": idx_data["path"],
        "notes": notes,
    }, notes


# ── 判定 ────────────────────────────────────────────────────────────────────
def evaluate(code: str, target: str | None = None,
             refresh_index: bool = False, allow_fetch: bool = True) -> dict:
    rows = load_daily(code)
    dates = [r["date"] for r in rows]
    idx = len(rows) - 1 if not target else next(
        (i for i, d in enumerate(dates) if d == target), -1)
    if idx < 0:
        sys.exit(f"日K中找不到 {target}")

    ma, ma_rel = load_ma(code, dates[idx])
    snap = load_json(QUOTES / f"{code}-snapshot.json") or {}
    name = snap.get("name") or ma.get("name")

    s = ma["snapshot"]
    lines = {k: s[k]["value"] for k in ("ma5", "ma12", "ma72", "ma20", "ma60")}
    slopes = {k: s[k]["slope_5d_pct"] for k in ("ma5", "ma12", "ma72", "ma20", "ma60")}
    aux = ma["stage_aux"]
    cross = ma.get("cross", {})
    alignment = ma.get("alignment", {})
    close = float(rows[idx]["close"])

    # ── 指数同步：本地指数日K 自算（缺/过期→刷新→回退 comparison→仍缺则标未确认）──
    idx_data = ensure_index_daily(refresh=refresh_index, allow_fetch=allow_fetch)
    want = dates[idx]
    if idx_data and idx_data["last_date"] < want and allow_fetch and not refresh_index:
        print(f"  指数末根 {idx_data['last_date']} 落后个股 {want} → 刷新指数日K")
        idx_data = ensure_index_daily(refresh=True, allow_fetch=True) or idx_data

    index_sync, idx_notes = benchmark_sync(idx_data, dates, idx, close)

    # 回退：comparison 产物（必须 date 与个股末根一致，否则视为跨时点，拒绝使用）
    if index_sync is None:
        cmp = load_json(CMPDIR / f"{code}-comparison.json")
        v = (cmp or {}).get("vs_index", {}).get("沪深300")
        if v and cmp.get("data_point") == want:
            index_sync = {
                "index": "沪深300", "secid": BENCH["secid"], "as_of": want,
                "window": {"from": dates[max(0, idx - TH["lookback"])], "to": want,
                           "bars": TH["lookback"]},
                "pct_20d": v["index_pct"].get("近20日"),
                "pct_1d": v["index_pct"].get("当日"),
                "method": "comparison-fallback",
                "source": f"04-meta/comparison/{code}-comparison.json",
                "notes": idx_notes + ["指数日K不可用，回退 comparison 产物（data_point 已校验一致）"],
            }
            idx_notes = index_sync["notes"]
        elif v:
            idx_notes = idx_notes + [
                f"comparison 产物 data_point={cmp.get('data_point')} ≠ {want}，拒绝跨时点使用"]

    stock_base = float(rows[idx - TH["lookback"]]["close"]) if idx >= TH["lookback"] else None
    if index_sync is not None and stock_base:
        stock_pct = round((close - stock_base) / stock_base * 100, 2)
        index_sync["stock_pct_20d"] = stock_pct
        index_sync["excess_20d"] = round(stock_pct - index_sync["pct_20d"], 2)

    up_dirs = all(v is not None and v > 0 for v in slopes.values())
    dn_dirs = all(v is not None and v < 0 for v in slopes.values())

    # 新股/次新股样本不足时 ma72 或 ma60 可能为 None（如 688836 仅 70 根日K，
    # 2026-12-02 实证）→ 该项 spread 记 None 并由下游按「缺数据」处理，不崩溃。
    def _spread(a, b):
        if a is None or b is None or b == 0:
            return None
        return abs(a - b) / b * 100

    spread_5_12 = _spread(lines["ma5"], lines["ma12"])
    spread_12_72 = _spread(lines["ma12"], lines["ma72"])
    spread_20_60 = _spread(lines["ma20"], lines["ma60"])

    def _spread_fmt(x) -> str:
        return f"{x:.2f}%" if x is not None else "缺(样本不足)"

    def _spread_ok(x) -> bool | None:
        return None if x is None else x < TH["ma_spread_pct"]

    def _n(x, plus=False) -> str:
        """None 安全格式化：新股样本不足时 slope/ma 可为 None，不得崩脚本。"""
        if x is None:
            return "缺"
        return f"{x:+.2f}%" if plus else f"{x:.2f}"

    def _chain(a, b, c, op) -> bool | None:
        """三线排列 None 安全：任一均线无效（新股样本不足）→ 缺数据，不判 False。"""
        if a is None or b is None or c is None:
            return None
        return (a > b > c) if op == ">" else (a < b < c)

    def _above(price, *mas) -> bool | None:
        if price is None or any(m is None for m in mas):
            return None
        return all(price > m for m in mas)

    hi, lo = aux["high_20d"], aux["low_20d"]
    phi, plo = aux["high_prev_20d"], aux["low_prev_20d"]
    new_high = hi > phi
    new_low = lo < plo
    hold_low = lo >= plo
    hold_high = hi <= phi
    v = aux["vol_ma5_over_ma20"]
    vol_txt = f"{v}x" if v is not None else "缺量能数据"

    # 指数三项：显式 None 判断（0.0% 不得被 `x or 默认值` 吞掉）
    p20 = index_sync.get("pct_20d") if index_sync else None
    e20 = index_sync.get("excess_20d") if index_sync else None
    idx_up = None if p20 is None or e20 is None else (p20 > 0 or e20 > 0)
    idx_down = None if p20 is None or e20 is None else (p20 < 0 or e20 < 0)
    idx_flat = None if p20 is None else abs(p20) < TH["index_flat_pct"]
    idx_stop = None if p20 is None else p20 > -TH["index_flat_pct"]

    def idx_fmt() -> str:
        if not index_sync:
            return "缺指数日K（04-meta/indexes 无该时点数据；不当作指数向下，见 caveats）"
        w = index_sync["window"]
        parts = [f"{index_sync['index']} 近20日 {p20:+.2f}%（{w['from']}→{w['to']}）"]
        if e20 is not None:
            parts.append(f"个股同期 {index_sync['stock_pct_20d']:+.2f}% / 超额 {e20:+.2f}%")
        if index_sync["notes"]:
            parts.append("对齐说明：" + "；".join(index_sync["notes"]))
        return "；".join(parts)

    stages = []

    # ① 上涨格局
    stages.append({
        "priority": 1, "stage": "上涨格局",
        "checks": [
            chk("三线方向皆多（原文口径）", up_dirs,
                f"MA5 {_n(slopes['ma5'], True)} / MA12 {_n(slopes['ma12'], True)} / MA72 {_n(slopes['ma72'], True)}"),
            chk("三线多头排列", _chain(lines["ma5"], lines["ma12"], lines["ma72"], ">"),
                f"MA5 {_n(lines['ma5'])} / MA12 {_n(lines['ma12'])} / MA72 {_n(lines['ma72'])}", "加强"),
            chk("结构：创20日新高或回撤未破前低", new_high or hold_low,
                f"20日高 {hi} / 前高 {phi}（{'创新高' if new_high else '未创新高'}）；"
                f"20日低 {lo} / 前低 {plo}（{'未破前低' if hold_low else '已破前低'}）"),
            chk(f"量能 ≥ {TH['vol_ok_up']}", None if v is None else v >= TH["vol_ok_up"],
                f"MA5量/MA20量 = {vol_txt}"),
            chk("指数同步（指数向上或个股强于指数）", idx_up, idx_fmt()),
            chk("价格相对三线位置（价站上≠线向上）",
                _above(close, lines["ma5"], lines["ma12"], lines["ma72"]),
                f"收盘 {close} vs MA5 {_n(lines['ma5'])} / MA12 {_n(lines['ma12'])} / "
                f"MA72 {_n(lines['ma72'])}（价站上≠线向上）", "记录"),
        ],
    })

    # ② 下跌格局
    stages.append({
        "priority": 2, "stage": "下跌格局",
        "checks": [
            chk("三线方向皆空", dn_dirs,
                f"MA5 {_n(slopes['ma5'], True)} / MA12 {_n(slopes['ma12'], True)} / MA72 {_n(slopes['ma72'], True)}"),
            chk("三线空头排列", _chain(lines["ma5"], lines["ma12"], lines["ma72"], "<"),
                f"MA5 {_n(lines['ma5'])} / MA12 {_n(lines['ma12'])} / MA72 {_n(lines['ma72'])}", "加强"),
            chk("结构：创20日新低或反弹未过前高", new_low or hold_high,
                f"20日低 {lo} / 前低 {plo}（{'创新低' if new_low else '未创新低'}）；"
                f"20日高 {hi} / 前高 {phi}（{'未过前高' if hold_high else '已过前高'}）"),
            chk("量能（放量下跌更确认）", None, f"MA5量/MA20量 = {vol_txt}（该项不参与否决）", "记录"),
            chk("指数同步（指数向下或个股弱于指数）", idx_down, idx_fmt()),
        ],
    })

    # ③ 震荡反弹
    m12_x = cross.get("ma12_ma72")
    just_golden = bool(m12_x and m12_x["type"] == "金叉" and m12_x["bars_ago"] <= TH["cross_recent_bars"])
    stages.append({
        "priority": 3, "stage": "震荡反弹",
        "checks": [
            chk("三线未成多头（MA5 < MA12）且中期已转多或短期转强",
                (lambda a, b: None if a is None or b is None else (a < b and just_golden) or (slopes["ma5"] or 0) > 0)(lines["ma5"], lines["ma12"]),
                f"MA5 {_n(lines['ma5'])} vs MA12 {_n(lines['ma12'])}；"
                f"MA12×MA72 最近 {m12_x['type'] if m12_x else '无交叉'}"
                + (f" @ {m12_x['date']}（{m12_x['bars_ago']} 根前）" if m12_x else "")
                + f"；MA5 斜率 {_n(slopes['ma5'], True)}"),
            chk("MA20 斜率转正（辅助）", (slopes["ma20"] or 0) > 0, f"MA20 斜率 {_n(slopes['ma20'], True)}"),
            chk("自 20 日低点回升但未创 20 日新高", close > lo and not new_high,
                f"收盘 {close} vs 20日低 {lo}；20日高 {hi} vs 前高 {phi}"),
            chk("量能未极端缩量（0.8–1.5）", None if v is None else 0.8 <= v <= 1.5,
                f"MA5量/MA20量 = {vol_txt}"),
            chk(f"指数止跌（近20日 > -{TH['index_flat_pct']}%）", idx_stop, idx_fmt()),
        ],
    })

    # ④ 震荡洗盘
    stages.append({
        "priority": 4, "stage": "震荡洗盘",
        "checks": [
            chk(f"三线交织（两两差距 < {TH['ma_spread_pct']}%）",
                (lambda a, b: None if a is None or b is None else a < TH["ma_spread_pct"] and b < TH["ma_spread_pct"])(spread_5_12, spread_12_72),
                f"|MA5−MA12|/MA12 = {_spread_fmt(spread_5_12)}；|MA12−MA72|/MA72 = {_spread_fmt(spread_12_72)}"),
            chk(f"MA20/60 缠绕（< {TH['ma_spread_pct']}%）", _spread_ok(spread_20_60),
                f"|MA20−MA60|/MA60 = {_spread_fmt(spread_20_60)}", "加强"),
            chk("结构：不创新高也不创新低（振幅收敛）", (not new_high) and (not new_low),
                f"20日高 {hi} vs 前高 {phi}；20日低 {lo} vs 前低 {plo}"),
            chk(f"量能 < {TH['vol_shrink']}（明显缩量）", None if v is None else v < TH["vol_shrink"],
                f"MA5量/MA20量 = {vol_txt}"),
            chk("指数横盘", idx_flat, idx_fmt()),
        ],
    })

    # ⑤ 震荡整理
    stages.append({
        "priority": 5, "stage": "震荡整理",
        "checks": [
            chk("三线交织（间距不限）或轻微空头",
                (lambda a, b: None if a is None or b is None else
                 (a < TH["ma_spread_pct"] and b < TH["ma_spread_pct"])
                 or (lines["ma5"] < lines["ma12"] and not dn_dirs))(spread_5_12, spread_12_72),
                f"排列 {alignment.get('tag')}；间距 {_spread_fmt(spread_5_12)} / {_spread_fmt(spread_12_72)}"),
            chk("区间震荡（高低点无收敛，不判）", None, "定性项，本库不做量化（记录不否决）", "记录"),
            chk(f"量能 {TH['vol_flat'][0]}–{TH['vol_flat'][1]}（平稳）",
                None if v is None else TH["vol_flat"][0] <= v <= TH["vol_flat"][1],
                f"MA5量/MA20量 = {vol_txt}"),
            chk("指数横盘", idx_flat, idx_fmt()),
        ],
    })

    # ── 逐条走：第一个「判据项」全过即命中；缺数据项不否决，但记「未确认」──────
    hit = None
    for st in stages:
        judged = [c for c in st["checks"] if c["kind"] == "判据"]
        known = [c for c in judged if c["passed"] is not None]
        st["passed_all"] = bool(known) and all(c["passed"] for c in known)
        st["failed"] = [c["label"] for c in known if not c["passed"]]
        st["unconfirmed"] = [c["label"] for c in judged if c["passed"] is None]
        if st["passed_all"] and hit is None:
            hit = st

    # 矛盾检测：九法三线（5/12/72）与辅助组（20/60）方向相反 → 一律阶段未定
    conflict = None
    tag = alignment.get("tag")
    if tag == "多头排列" and lines["ma20"] < lines["ma60"]:
        conflict = "九法组多头排列（MA5>MA12>MA72）但辅助组 MA20 < MA60"
    elif tag == "空头排列" and lines["ma20"] > lines["ma60"]:
        conflict = "九法组空头排列（MA5<MA12<MA72）但辅助组 MA20 > MA60"

    candidate = hit["stage"] if (hit and not conflict) else "阶段未定"
    unconfirmed = hit["unconfirmed"] if (hit and not conflict) else []

    caveats = [
        "原文只示范了『上涨多头格局』一种（SRC-20261129-QK-002），其余 4 类阈值为本库自建",
        "均线组与辅助组方向矛盾时，一律输出『阶段未定』，不挑对自己有利的那组",
        "指数同步按个股交易日对齐后自算（04-meta/indexes）；指数末根与个股末根不一致时拒绝比对",
        "指数缺数据时该项标『未确认』而非『不满足』——不把「没数据」当成「指数不支持」，避免错杀阶段",
    ]

    payload = {
        "code": code,
        "name": name,
        "date": dates[idx],
        "built_at": datetime.now(CST).isoformat(timespec="seconds"),
        "units": "价格 元CNY / 量 手 / 幅度 %",
        "inputs": {
            "daily": f"04-meta/quotes/{code}-daily.csv",
            "ma": ma_rel,
            "index": index_sync["source"] if index_sync else None,
            "index_method": index_sync["method"] if index_sync else None,
        },
        "thresholds": {**TH, "声明": "阈值为本库自建（原文只给定性字），改这里须同步 market-stage §二"},
        "facts": {
            "close": close,
            "lines": lines,
            "slopes_5d": slopes,
            "alignment": tag,
            "cross": cross,
            "structure": {"high_20d": hi, "low_20d": lo, "high_prev_20d": phi,
                          "low_prev_20d": plo, "new_high": new_high, "new_low": new_low,
                          "basis": aux.get("price_basis")},
            "vol_ma5_over_ma20": v,
            "index_sync": index_sync,
            "index_notes": idx_notes,
        },
        "evaluation": stages,
        "candidate": candidate,
        "hit_priority": hit["priority"] if (hit and not conflict) else None,
        "unconfirmed": unconfirmed,
        "conflict": conflict,
        "gates": {
            "nature": "阶段候选，非判定（R6.2：判定权在人）",
            "entry_window": "不生成（R6.3）",
            "usage": "仅用于判断九法规则的一级前提「上涨格局/下跌」是否成立；不构成买卖信号",
        },
        "caveats": caveats,
    }
    latest = target is None or target == dates[-1]
    out_path = OUT_DIR / (f"{code}-stage.json" if latest
                          else f"{code}-stage-asof-{dates[idx]}.json")
    payload["out_file"] = f"04-meta/market-stage/{out_path.name}"
    save_json(out_path, payload)
    return payload


# ── 页面回填 ────────────────────────────────────────────────────────────────
def emit_markdown(p: dict) -> str:
    L = [
        "<!-- MARKET_STAGE:BEGIN 由 scripts/build_market_stage.py 生成，勿手改 -->",
        f"### 阶段候选（脚本机械化复算 · {p['date']}）",
        "",
        f"> **候选：{p['candidate']}**"
        + (f"（命中优先级 {p['hit_priority']}）" if p["hit_priority"] else "（无阶段全过）")
        + (f"　·　⚠️ 矛盾：{p['conflict']}" if p["conflict"] else "")
        + (f"　·　⚠️ 未确认项：{'、'.join(p['unconfirmed'])}" if p["unconfirmed"] else ""),
        ">",
        "> 判定原则：按优先级 1→5 逐条走，第一个「判据项」全过即命中；都不满足或两组指标矛盾 → 阶段未定。",
        "",
        "| 优先级 | 阶段 | 结果 | 未过的判据 |",
        "|:---:|------|:---:|-----------|",
    ]
    for st in p["evaluation"]:
        mark = "✅ 命中" if st["passed_all"] else "❌"
        if st["passed_all"] and p["hit_priority"] == st["priority"] and not p["conflict"]:
            mark = "✅ **命中**"
        fails = "；".join(st["failed"]) if st["failed"] else "—"
        if st["unconfirmed"]:
            fails += ("" if not st["failed"] else "　") + "（未确认：" + "、".join(st["unconfirmed"]) + "）"
        L.append(f"| {st['priority']} | {st['stage']} | {mark} | {fails} |")
    L += ["", "**判据明细（逐条留痕，不跳步）**", ""]
    for st in p["evaluation"]:
        L.append(f"<details><summary>{st['priority']}. {st['stage']} — "
                 f"{'全过' if st['passed_all'] else '未过'}</summary>")
        L.append("")
        L.append("| 判据 | 结果 | 实测 |")
        L.append("|------|:---:|------|")
        for c in st["checks"]:
            suffix = "" if c["kind"] == "判据" else f"（{c['kind']}项）"
            if c["passed"] is None:
                mark = "—（缺数据）" if c["kind"] == "判据" else "（不计）"
            else:
                mark = "✅" if c["passed"] else "❌"
            L.append(f"| {c['label']}{suffix} | {mark} | {c['detail']} |")
        L.append("")
        L.append("</details>")
        L.append("")
    idx = p["facts"]["index_sync"]
    idx_line = (f" · 指数 `{idx['source']}`（{idx['method']}，{idx['window']['from']}"
                f"→{idx['window']['to']}）" if idx else " · 指数：缺该时点日K（指数项标未确认）")
    L += [
        f"> 数据：`{p['inputs']['daily']}`（{p['date']} 收盘）· 均线 `{p['inputs']['ma']}`" + idx_line,
        "> ⚠️ 三线方向（5/12/72）为一手原文口径（SRC-QK-002）；斜率>0 记为「多」以及 3%/0.9/0.8/1.2 等分档阈值均为**本库自建**。",
        "> 本表只判「前提是否成立」，**不输出买卖指令、不生成入场窗口**（R6.2/R6.3）；阶段结论仍由人确认。",
        "<!-- MARKET_STAGE:END -->",
    ]
    return "\n".join(L)


def patch_page(page: Path, md: str) -> bool:
    if not page.exists():
        return False
    txt = page.read_text(encoding="utf-8")
    begin, end = "<!-- MARKET_STAGE:BEGIN", "<!-- MARKET_STAGE:END -->"
    i, j = txt.find(begin), txt.find(end)
    if i < 0 or j < 0:
        return False
    page.write_text(txt[:i] + md + txt[j + len(end):], encoding="utf-8")
    return True


def report(p: dict, verbose: bool = True) -> None:
    print(f"[{p['code']} {p.get('name') or ''}] {p['date']} 阶段候选：{p['candidate']}"
          + (f"（优先级 {p['hit_priority']}）" if p["hit_priority"] else "（无阶段全过）"))
    if p["conflict"]:
        print(f"  ⚠️ 矛盾 → 判未定：{p['conflict']}")
    if p["unconfirmed"]:
        print(f"  ⚠️ 未确认项（数据缺失，未参与否决）：{'、'.join(p['unconfirmed'])}")
    if verbose:
        for st in p["evaluation"]:
            flag = "✅" if st["passed_all"] else "❌"
            tail = "" if st["passed_all"] else "  未过：" + "；".join(st["failed"])
            print(f"  {flag} {st['priority']}. {st['stage']}{tail}")
        idx = p["facts"]["index_sync"]
        if idx:
            print(f"  指数：{idx['index']} 近20日 {idx['pct_20d']:+.2f}%"
                  f" / 个股 {idx.get('stock_pct_20d', 0):+.2f}% → 超额 {idx.get('excess_20d', 0):+.2f}%"
                  f"（{idx['method']}）")
        else:
            print("  ⚠️ 指数同步未确认：" + "；".join(p["facts"]["index_notes"]))
    out = OUT_DIR / (p.get("out_file") or f"{p['code']}-stage.json").split("/")[-1]
    print(f"  → {out}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("code", nargs="?", default="002241")
    ap.add_argument("--all", action="store_true", help="跑 002241 / 300750 / 002594 并出横向对照")
    ap.add_argument("--date", help="指定交易日，默认最后一根")
    ap.add_argument("--page", help="把阶段表写入该页面的 MARKET_STAGE 标记区")
    ap.add_argument("--refresh-index", action="store_true", help="强制重拉沪深300 日K")
    ap.add_argument("--no-fetch", action="store_true", help="禁止联网，只用本地指数日K")
    args = ap.parse_args()

    codes = ["002241", "300750", "002594"] if args.all else [args.code]
    results = []
    for code in codes:
        p = evaluate(code, args.date, args.refresh_index, not args.no_fetch)
        report(p, verbose=not args.all)
        results.append(p)

    if args.all:
        print("\n横向对照（同一时点，同一口径）")
        print(f"{'代码':<8}{'名称':<10}{'阶段候选':<12}{'优先级':<7}{'沪深300·20日':<14}{'超额':<9}")
        for p in results:
            idx = p["facts"]["index_sync"] or {}
            pct = f"{idx['pct_20d']:+.2f}%" if idx.get("pct_20d") is not None else "—"
            ex = f"{idx['excess_20d']:+.2f}%" if idx.get("excess_20d") is not None else "—"
            pri = p["hit_priority"] or "—"
            print(f"{p['code']:<8}{(p.get('name') or ''):<10}{p['candidate']:<12}{str(pri):<7}{pct:<14}{ex:<9}")
        dates = {p["date"] for p in results}
        if len(dates) > 1:
            print(f"⚠️ 各标的时点不一致：{sorted(dates)} —— 横向可比性存疑")

    if args.page:
        p = results[0]
        ok = patch_page(Path(args.page), emit_markdown(p))
        print(("  ✅ 已写入页面标记区：" if ok else "  ⚠️ 页面无 MARKET_STAGE 标记，未写入：") + args.page)


if __name__ == "__main__":
    main()
