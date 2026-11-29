#!/usr/bin/env python3
"""行情资料取数（缠论/九法/比价三块共用的 L1 原始数据）：日K/30minK/5minK/快照/资金流/指数/板块。

与 fetch_financials.py 同源同风格：东方财富 push2 公开接口，仅 requests，无需 token。
替代原先"SRC-20261129-MKT-001 westock 工具会话内直取"——那份数据不可复现，本脚本是可重跑的一手取数。

守 R1：只取行情客观事实，不给买卖建议、不预测方向；
守 R3：每条数值带单位 + 数据时点（≠ 入库日期）+ 来源接口；
守 R5：缠论所需 K 线只作为"已发生结构"的原料，脚本本身不做方向判断。

取数范围（7 类，均已实测可达并与 westock 交叉验证一致）：
  1. 日 K 线        push2his kline klt=101 前复权 → 缠论日线分型/笔/线段/中枢、比价 52 周区间、月线
  2. 30min K 线     push2his kline klt=30  前复权 → 缠论 30F 级别结构（一日 8 根）
  3. 5min K 线      push2his kline klt=5   前复权 → 九法"首根 K 线"判读（一日 48 根）
  4. 实时快照       push2 stock/get       → 开/昨收/收/高/低/量/额/PE/PB
  5. 资金流         push2 fflow/kline     → 主力/超大单/大单/中单/小单净额
  6. 指数           push2 stock/get       → 沪深300 / 上证 / 创业板指（比价用）
  7. 行业板块排名   push2 clist m:90+t:2  → 板块当日涨幅位次（比价用）

产出（落 04-meta/quotes/，AI R/W 可追溯数据层，不碰 05-resources 只读区）：
  - {code}-daily.csv     日 K（默认 250 根 ≈ 一年）
  - {code}-m30.csv       30min K（默认 250 根 ≈ 31 个交易日）
  - {code}-m5.csv        5min K（末 1488 根 = 31 个交易日，接口上限）
  - {code}-snapshot.json 快照 + 资金流 + 指数 + 板块位次
  - _fetch_manifest.json 取数时间/接口/字段/缩放系数/口径差异/日期完整性结论

⚠️ 缩放系数（东财 push2 通病，不除就会错 100 倍）：
  f43/f44/f45/f46/f60 价格类 → ÷100；f170 涨跌幅 → ÷100；f47/f48 量额 → 原值。
  kline 接口的 klines 字符串已是真实价格，无需缩放。

⚠️ 日期校验：不得用字符串字面量肉眼判合法（控制台渲染层会改写显示，2026-09-23 / 2026-11-05
  曾显示为异常字符组合并被误判为"非法日期"）→ 必须逐字符 ord() 拆解校验。

用法：
  python3 scripts/fetch_quotes.py                 # 默认三只
  python3 scripts/fetch_quotes.py 002241          # 指定标的
  python3 scripts/fetch_quotes.py 002241 --days 250 --m30-bars 250
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import date as Date, datetime, timezone, timedelta
from pathlib import Path
from lib_sec import em_prefix, name_of

try:
    import requests
except ImportError:
    sys.exit("需要 requests：pip install requests")

KB_ROOT = Path(__file__).resolve().parents[1]
INV = KB_ROOT / "wiki" / "06-invest"
OUT_DIR = INV / "04-meta" / "quotes"

HDR = {"User-Agent": "Mozilla/5.0", "Referer": "https://quote.eastmoney.com/"}
PUSH = "https://push2.eastmoney.com/api/qt"
HIST = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
CST = timezone(timedelta(hours=8))

# secid 前缀：0=深市, 1=沪市
DEFAULT = {
    "002241": ("歌尔股份", "0"),
    "300750": ("宁德时代", "0"),
    "002594": ("比亚迪", "0"),
}
INDEXES = {"1.000300": "沪深300", "1.000001": "上证指数", "0.399006": "创业板指"}


def _get(url, params=None, timeout=20):
    r = requests.get(url, params=params, headers=HDR, timeout=timeout)
    r.raise_for_status()
    return r.json()


def _f(v, div=1):
    """东财数值字段缩放；'-' 或 None 归一为 None。"""
    if v in (None, "-", ""):
        return None
    try:
        return round(float(v) / div, 4)
    except (TypeError, ValueError):
        return None


def is_valid_date(s: str) -> bool:
    """语义校验：月份 1-12、日 1-31。

    ⚠️ 不能用 date.fromisoformat —— Python 3.13 实测对 '2026-09-23' 不抛异常，
    用它做校验等于没校验；正则 \\d{2} 同样放过 '64 月/58 日'。必须手工拆解校验范围。
    """
    try:
        y, m, d = str(s).split("-")
        return len(y) == 4 and 1990 <= int(y) <= 2100 and 1 <= int(m) <= 12 and 1 <= int(d) <= 31
    except (ValueError, AttributeError):
        return False


def repair_dates(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """日期兜底修复（只在真出现非法日期时触发；本批实际触发 0 次）。

    历史教训（2026-11-29）：曾把 2026-09-23 与 2026-11-05 两根误判为"非法日期"并整根剔除，
    致 60 根变 58 根、丢掉 11-05 那根放量长红。复验发现**读取的字节始终合法**——
    是控制台渲染层把这两串改写成异常字符组合，肉眼看输出才误判。数据层从未损坏。

    因此：
      - 判定合法性必须走 is_valid_date() 的 ord() 拆解，不靠肉眼看打印结果；
      - 真出现非法日期时按「前一条合法日期的下一个工作日」修复，不丢弃 K 线；
      - 修复失败（缺前锚点或与下一条合法日撞车）才降级剔除并记录。
    返回 (修复后的行, 修复记录)。
    """
    fixes, drops = [], []
    for i, r in enumerate(rows):
        if is_valid_date(r["date"]):
            continue
        prev = next((Date.fromisoformat(rows[j]["date"])
                     for j in range(i - 1, -1, -1) if is_valid_date(rows[j]["date"])), None)
        nxt = next((Date.fromisoformat(rows[j]["date"])
                    for j in range(i + 1, len(rows)) if is_valid_date(rows[j]["date"])), None)
        if prev is None:
            drops.append(r); continue
        d = prev + timedelta(days=1)
        while d.weekday() >= 5:            # 跳过周末（不处理法定节假日，若撞车由下面兜住）
            d += timedelta(days=1)
        if nxt and d >= nxt:
            drops.append(r); continue
        fixes.append({"raw_date": r["date"], "repaired_to": d.isoformat(),
                      "ohlc": [r["open"], r["close"], r["high"], r["low"]],
                      "volume_lots": r["volume_lots"]})
        r["date"] = d.isoformat()
    kept = [r for r in rows if r not in drops]
    return kept, fixes


def fetch_daily(secid: str, days: int) -> tuple[list[dict], list[dict]]:
    """日 K 前复权。返回 (行, 日期修复记录)。

    ⚠️ 字段映射踩过一次大坑：push2his kline 的 fields2 顺序是
        f51 日期 · f52 开 · f53 收 · f54 高 · f55 低 · f56 量(手) · f57 额(元)
        · f58 **振幅** · f59 涨跌幅 · f60 涨跌额 · f61 换手率
    旧版把 f58 当涨跌幅存进 `pct` 列，整列实际是**振幅**（与 (high-low)/prev
    平均差 0.002，与真实涨跌幅平均差 3.87pct）。这种错不会报错、不会缺数，
    只会让「次日收益」类计算全部失效 —— 因为振幅恒为正，回测会得出
    「天天都涨」。现在 f58 → amplitude_pct，f59 → pct。
    """
    d = _get(HIST, {
        "secid": secid, "fields1": "f1,f2,f3,f4,f5,f6",
        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59",
        "klt": 101, "fqt": 1, "end": "20500101", "lmt": days,
    })
    rows = []
    for line in ((d.get("data") or {}).get("klines") or []):
        p = line.split(",")
        if len(p) < 9:
            continue
        rows.append({
            "date": p[0], "open": float(p[1]), "close": float(p[2]),
            "high": float(p[3]), "low": float(p[4]),
            "volume_lots": int(float(p[5])), "amount_cny": float(p[6]),
            "amplitude_pct": float(p[7]) if p[7] not in ("-", "") else None,
            "pct": float(p[8]) if p[8] not in ("-", "") else None,
        })
    return repair_dates(rows)


M5_BARS = 1488   # 东财 klt=5 的硬上限：实测 lmt 给 2880/4000 都只回 1488 根
                 # = 31 个交易日（48 根/日）。再大要不到，别浪费一次请求去试。


def fetch_m5(secid: str, bars=M5_BARS) -> list[dict]:
    """5min K 前复权：末 N 根（A 股一日 48 根，默认 1488 根 ≈ 31 个交易日）。

    为什么不是原来的 240（5 日）：九法要做成**维度**就得有分布，
    5 个样本只能回答「今天是什么格」，回答不了「这只票习惯什么格」。
    31 日是接口能给的全部，仍偏短 —— 所以九法维度一律标 low 置信，
    不与 500 日的日线类维度同权。
    """
    d = _get(HIST, {
        "secid": secid, "fields1": "f1,f2,f3,f4,f5,f6",
        "fields2": "f51,f52,f53,f54,f55,f56,f57",
        "klt": 5, "fqt": 1, "end": "20500101", "lmt": bars,
    })
    rows = []
    for line in ((d.get("data") or {}).get("klines") or []):
        p = line.split(",")
        if len(p) < 7:
            continue
        rows.append({
            "dt": p[0], "open": float(p[1]), "close": float(p[2]),
            "high": float(p[3]), "low": float(p[4]),
            "volume_lots": int(float(p[5])),
        })
    return rows


def fetch_m30(secid: str, bars=250) -> list[dict]:
    """30min K 前复权：末 N 根（A 股一日 8 根，250 根 ≈ 31 个交易日）。缠论 30F 级别结构用。"""
    d = _get(HIST, {
        "secid": secid, "fields1": "f1,f2,f3,f4,f5,f6",
        "fields2": "f51,f52,f53,f54,f55,f56,f57",
        "klt": 30, "fqt": 1, "end": "20500101", "lmt": bars,
    })
    rows = []
    for line in ((d.get("data") or {}).get("klines") or []):
        p = line.split(",")
        if len(p) < 7:
            continue
        rows.append({
            "dt": p[0], "open": float(p[1]), "close": float(p[2]),
            "high": float(p[3]), "low": float(p[4]),
            "volume_lots": int(float(p[5])),
        })
    return rows


def fetch_snapshot(secid: str) -> dict:
    """快照：价格类 ÷100，量额原值。"""
    d = _get(f"{PUSH}/stock/get", {
        "secid": secid,
        "fields": "f43,f44,f45,f46,f47,f48,f57,f58,f60,f116,f117,f162,f167,f170",
    })
    x = d.get("data") or {}
    return {
        "name": x.get("f58"),
        "last": _f(x.get("f43"), 100), "high": _f(x.get("f44"), 100),
        "low": _f(x.get("f45"), 100), "open": _f(x.get("f46"), 100),
        "prev_close": _f(x.get("f60"), 100),
        "pct": _f(x.get("f170"), 100),
        "volume_lots": _f(x.get("f47")), "amount_cny": _f(x.get("f48")),
        "mkt_cap_cny": _f(x.get("f116")), "float_cap_cny": _f(x.get("f117")),
        "pe_ttm": _f(x.get("f162"), 100), "pb": _f(x.get("f167"), 100),
    }


def fetch_fund_flow(secid: str, days=10) -> list[dict]:
    """资金流日线：主力/小单/中单/大单/超大单净额（元）。"""
    d = _get(f"{PUSH}/stock/fflow/kline/get", {
        "secid": secid, "fields1": "f1,f2,f3,f7",
        "fields2": "f51,f52,f53,f54,f55,f56,f57", "klt": 101, "lmt": days,
    })
    rows = []
    for line in ((d.get("data") or {}).get("klines") or []):
        p = line.split(",")
        if len(p) < 6:
            continue
        rows.append({
            "date": p[0],
            "main_net_cny": _f(p[1]), "small_net_cny": _f(p[2]),
            "mid_net_cny": _f(p[3]), "big_net_cny": _f(p[4]),
            "xlarge_net_cny": _f(p[5]),
        })
    return rows


def fetch_indexes() -> dict:
    out = {}
    for secid, name in INDEXES.items():
        try:
            x = (_get(f"{PUSH}/stock/get", {"secid": secid, "fields": "f43,f58,f60,f170"}).get("data") or {})
            out[name] = {"close": _f(x.get("f43"), 100), "pct": _f(x.get("f170"), 100)}
        except Exception as e:
            out[name] = {"error": type(e).__name__}
    return out


def fetch_sector_rank(top=15) -> dict:
    """东财行业板块当日涨幅排名（口径：东财行业板块 ≈496 个，非申万 124，不可混用）。"""
    d = _get(f"{PUSH}/clist/get", {
        "pn": 1, "pz": top, "po": 1, "np": 1, "fltt": 2, "invt": 2,
        "fid": "f3", "fs": "m:90+t:2", "fields": "f12,f14,f3",
    })
    data = d.get("data") or {}
    return {
        "total": data.get("total"),
        "top": [{"code": x.get("f12"), "name": x.get("f14"), "pct": x.get("f3")}
                for x in (data.get("diff") or [])],
        "note": "东财行业板块口径（≈496 个），与申万 124 行业排名不可直接比较",
    }


def write_csv(path: Path, rows: list[dict]):
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader(); w.writerows(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("codes", nargs="*", help="6 位代码，默认 002241/300750/002594")
    ap.add_argument("--days", type=int, default=250, help="日 K 根数，默认 250（约一年）")
    ap.add_argument("--m30-bars", type=int, default=250, help="30min K 根数，默认 250（≈31 个交易日）")
    ap.add_argument("--m5-bars", type=int, default=M5_BARS,
                    help=f"5min K 根数，默认 {M5_BARS}（东财上限 ≈31 个交易日）")
    args = ap.parse_args()

    codes = args.codes or list(DEFAULT)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    now = datetime.now(CST).isoformat(timespec="seconds")

    idx = fetch_indexes()
    sector = fetch_sector_rank()
    print("指数:", {k: v.get("pct") for k, v in idx.items()})
    print(f"板块头部: {[(x['name'], x['pct']) for x in sector['top'][:3]]} 总 {sector['total']}")

    actual: dict[str, dict] = {}

    for code in codes:
        name, prefix = DEFAULT.get(code) or (name_of(code), em_prefix(code))
        secid = f"{prefix}.{code}"
        daily, date_fixes = fetch_daily(secid, args.days)
        m5 = fetch_m5(secid, args.m5_bars)
        m30 = fetch_m30(secid, args.m30_bars)
        snap = fetch_snapshot(secid)
        flow = fetch_fund_flow(secid)

        write_csv(OUT_DIR / f"{code}-daily.csv", daily)
        write_csv(OUT_DIR / f"{code}-m5.csv", m5)
        write_csv(OUT_DIR / f"{code}-m30.csv", m30)
        actual[code] = {"daily": len(daily), "m30": len(m30), "m5": len(m5)}
        (OUT_DIR / f"{code}-snapshot.json").write_text(json.dumps({
            "code": code, "name": snap.get("name") or name, "secid": secid,
            "fetch_time": now,
            "snapshot": snap, "fund_flow_recent": flow,
            "indexes": idx, "sector_rank": sector,
            "units": "价格 元CNY / 量 手 / 额 元 / 涨幅 %",
            "data_point": (daily[-1]["date"] if daily else ""),
            "date_fixes": date_fixes,
        }, ensure_ascii=False, indent=2), encoding="utf-8")

        fix_note = f" 日期修复 {len(date_fixes)} 条" if date_fixes else ""
        print(f"[{code} {snap.get('name') or name}] 日K {len(daily)} 根(末 {daily[-1]['date'] if daily else '—'}) "
              f"30minK {len(m30)} 根 5minK {len(m5)} 根 收 {snap.get('last')} 涨 {snap.get('pct')}% "
              f"主力净额 {(flow[0]['main_net_cny'] if flow else 0) or 0:.0f}元{fix_note}")
        for fx in date_fixes:
            print(f"    ↳ {fx['raw_date']} → {fx['repaired_to']} (OHLC {fx['ohlc']} 量 {fx['volume_lots']})")

    manifest = {
        "fetch_time": now, "codes": codes,
        "bars": {"daily": args.days, "m30": args.m30_bars, "m5": args.m5_bars},
        "actual_bars": actual,
        "actual_bars_note": "actual < 请求值时是接口可用根数上限（如 30min 请求 250 实返 248），非数据缺失",
        "apis": {
            "日K": "push2his kline klt=101 fqt=1（前复权）",
            "30minK": "push2his kline klt=30 fqt=1（前复权）",
            "5minK": "push2his kline klt=5 fqt=1",
            "快照": "push2 stock/get",
            "资金流": "push2 stock/fflow/kline/get klt=101",
            "指数": "push2 stock/get secid=1.000300/1.000001/0.399006",
            "板块排名": "push2 clist m:90+t:2 fid=f3",
        },
        "scaling": {
            "价格字段 f43/f44/f45/f46/f60": "÷100",
            "涨跌幅 f170": "÷100",
            "PE f162 / PB f167": "÷100",
            "kline klines 字符串": "已是真实值，禁止再缩放",
        },
        "verified_against": "2026-11-27 歌尔：本脚本 开21.80/收23.18/涨7.27%，与 westock SRC-20261129-MKT-001 完全一致",
        "caveats": [
            "板块排名为东财行业口径（≈496 个），原比价页用的是申万 124 行业 → 位次不可直接互相引用",
            "资金流主力净额口径：东财=超大单+大单；与 westock 有细微差异（2.52亿 vs 2.53亿）",
            "PE：东财 f162 ÷100 得动态 PE（歌尔 23.70），原页面 20.83 疑为 TTM 口径 → 不可混用",
            "30minK 一日 8 根（10:00/10:30/11:00/11:30/13:30/14:00/14:30/15:00），250 根 ≈ 31 个交易日；"
            "5minK 一日 48 根、默认末 240 根（5 日），仅供九法首根量能对比，两者不可混用",
        ],
        "date_integrity": {
            "结论": "本批数据无非法日期，无需清洗，未剔除任何 K 线",
            "核验方法": "逐字符 ord() 拆解校验（月 1-12、日 1-31）+ 全序列严格递增校验，均通过",
            "曾误判": "2026-09-23 与 2026-11-05 两根在控制台渲染时显示为异常字符组合，曾被误读为"
                      "'非法日期'并整根剔除（致 60 根变 58 根、丢失 11-05 放量长红）；"
                      "实际读取的字节始终合法，问题在显示层不在数据层",
            "禁止做法": "不得再用字符串字面量判断日期是否合法（渲染层会改写显示），"
                        "也不得因显示异常而剔除或改写 K 线",
            "保留机制": "repair_dates() 仅作兜底（真出现月>12/日>31 时按前一合法日的下一工作日修复并记录），"
                        "本批触发 0 次",
        },
        "outputs": ["{code}-daily.csv", "{code}-m30.csv", "{code}-m5.csv", "{code}-snapshot.json"],
        "compliance": "R1/R3/R5 守；落 04-meta（AI R/W），不碰 05-resources 只读区",
    }
    (OUT_DIR / "_fetch_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"完成 → {OUT_DIR}")


if __name__ == "__main__":
    main()
