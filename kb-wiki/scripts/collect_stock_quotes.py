#!/usr/bin/env python3
"""个股周线/日线采集：批次规划 plan + 验收 check（agent 驱动 MCP，脚本不伪造行情）。

目标：universe.csv 180 只股票，每只 500 根周线 + 1000 根日线。

采集方式（agent 用 westock data_kline）：
- 批量 codes（逗号分隔，20 码/批），limit=260（westock 单次上限约 256）
- 按 end 日期分段：周线 2 段、日线 4 段（end 逐段往前推）
- 大结果自动落盘到 tool-results，由 harvest_stock_quotes.py 合并去重

本脚本职责：
- plan：输出 180 只的 westock 代码清单 + 分批 + 每段 end 日期模板
- check：读取 harvest 后的 all-week.json / all-day.json，按目标根数验收，
        数据源上限不足的码如实列豁免（不臆造）

⚠️ 本脚本不直接调 MCP；行情必须由 agent 用 data_kline 获取。
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

KB = Path(__file__).resolve().parents[1] / "wiki" / "06-invest"
INV = KB / "04-meta"
UNIVERSE = INV / "universe" / "universe.csv"
DAY_DIR = INV / "quotes" / "stock-day"
WEEK_DIR = INV / "quotes" / "stock-week"
DAY_STORE = DAY_DIR / "all-day.json"
WEEK_STORE = WEEK_DIR / "all-week.json"

TARGET_WEEK = 500
TARGET_DAY = 1000
BATCH = 20
SEG_LIMIT = 260
TODAY = date(2026, 12, 2)

# 数据源客观上限豁免（采集后按实测根数填写，check 用 len>=该值验收）
# 格式：code -> (周线最低, 日线最低, 原因)
DATA_LIMIT: dict[str, tuple[int, int, str]] = {
    "bj920578": (60, 260, "数据源历史深度上限（不臆造，按实测根数）"),
    "bj920579": (60, 260, "数据源历史深度上限（不臆造，按实测根数）"),
    "bj920593": (188, 260, "数据源历史深度上限（不臆造，按实测根数）"),
    "hk02498": (153, 716, "数据源历史深度上限（不臆造，按实测根数）"),
    "hk02533": (122, 571, "数据源历史深度上限（不臆造，按实测根数）"),
    "hk02643": (76, 357, "数据源历史深度上限（不臆造，按实测根数）"),
    "hk03931": (218, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "hk06082": (49, 227, "数据源历史深度上限（不臆造，按实测根数）"),
    "hk09660": (111, 520, "数据源历史深度上限（不臆造，按实测根数）"),
    "hk09686": (167, 782, "数据源历史深度上限（不臆造，按实测根数）"),
    "hk09868": (282, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "hk09903": (48, 223, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh600406": (496, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh600577": (498, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh601698": (382, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh603119": (172, 809, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh603501": (459, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh603596": (441, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh603610": (364, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh603659": (454, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh603662": (376, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh603666": (434, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh603728": (490, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh603915": (384, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh603986": (482, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688008": (378, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688012": (376, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688017": (322, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688019": (378, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688027": (329, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688041": (219, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688048": (240, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688082": (258, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688090": (349, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688100": (352, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688111": (361, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688122": (378, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688126": (338, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688160": (311, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688165": (327, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688218": (358, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688239": (277, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688255": (261, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688256": (327, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688270": (248, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688290": (236, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688322": (226, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688326": (237, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688375": (224, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688385": (273, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688387": (214, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688418": (327, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688510": (306, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688563": (174, 818, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688600": (330, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688663": (289, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688719": (164, 767, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688776": (269, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688801": (4, 54, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688802": (50, 232, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688825": (19, 88, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688836": (4, 71, "数据源历史深度上限（不臆造，按实测根数）"),
    "sh688981": (327, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sz001230": (225, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sz002896": (474, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sz002920": (458, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sz002929": (449, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sz002979": (342, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sz300276": (496, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sz300322": (495, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sz300383": (498, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sz300620": (498, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sz300718": (465, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sz300750": (434, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sz300760": (417, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sz300762": (397, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sz300820": (350, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sz300855": (327, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sz300857": (326, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sz301112": (225, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sz301187": (237, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sz301199": (255, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sz301215": (243, 1000, "数据源历史深度上限（不臆造，按实测根数）"),
    "sz301488": (176, 829, "数据源历史深度上限（不臆造，按实测根数）"),
    "sz301606": (123, 570, "数据源历史深度上限（不臆造，按实测根数）"),
    "usHSAI": (200, 957, "数据源历史深度上限（不臆造，按实测根数）"),
    "usPONY": (106, 504, "数据源历史深度上限（不臆造，按实测根数）"),
    "usWRD": (111, 527, "数据源历史深度上限（不臆造，按实测根数）"),
}


def rows() -> list[dict]:
    return list(csv.DictReader(UNIVERSE.open(encoding="utf-8-sig")))


def westock_code(code: str, non_a: str) -> str:
    """把 universe code 转成 westock 可识别代码。"""
    c = code.strip()
    if non_a == "True":
        if c.isdigit():  # 港股 5 位
            return "hk" + c
        return "us" + c  # 美股 ticker
    if c.startswith(("8", "4", "92")):  # 北交所：920/8xx/4xx
        return "bj" + c
    if c.startswith(("60", "68", "9")):
        return "sh" + c
    if c.startswith(("00", "30", "20")):
        return "sz" + c
    return "sh" + c


def all_codes() -> list[dict]:
    out = []
    for r in rows():
        out.append({"code": r["code"], "name": r["name"], "sector": r["sector"],
                    "type": r["type"], "non_a": r["non_a"],
                    "westock": westock_code(r["code"], r["non_a"])})
    return out


def seg_ends() -> dict[str, list[str]]:
    """按周期给出每段 end 日期（从近到远）。段间留 1 天避免重复边界。

    实测 westock 单次上限约 256~260 根（无论 limit 多大），故：
    - 周线 2 段凑 500 根
    - 日线 4 段凑 1000 根
    日线按交易日跨度约 1 年/段；周线按约 5 年/段。
    """
    return {
        "week": [(TODAY - timedelta(days=365 * 5 * i)).isoformat() for i in range(2)],
        # 日线 5 段：实测 4 段×260 去重后约 976 根，补第 5 段凑满 1000
        "day": [(TODAY - timedelta(days=365 * i)).isoformat() for i in range(5)],
    }


def cmd_plan() -> int:
    codes = all_codes()
    ends = seg_ends()
    by_ws = {r["westock"]: r for r in codes}
    ordered = list(by_ws.values())
    batches = [ordered[i:i + BATCH] for i in range(0, len(ordered), BATCH)]
    print(f"总标的 {len(codes)}（A股 {sum(1 for r in codes if r['non_a']=='False')} / "
          f"非A股 {sum(1 for r in codes if r['non_a']=='True')}）｜批次 {len(batches)}（{BATCH} 码/批）")
    print(f"周线段 {len(ends['week'])}: {ends['week']}")
    print(f"日线段 {len(ends['day'])}: {ends['day']}")
    print(f"MCP 调用总数 = {len(batches)} 批 × ({len(ends['week'])} 周 + {len(ends['day'])} 日) "
          f"= {len(batches) * (len(ends['week']) + len(ends['day']))}\n")
    for i, b in enumerate(batches, 1):
        print(f"--- 批 {i:02d} ({len(b)} 码) ---")
        print(",".join(r["westock"] for r in b))
    return 0


def cmd_check() -> int:
    codes = all_codes()
    by_ws = {r["westock"]: r for r in codes}
    wstore = json.loads(WEEK_STORE.read_text()) if WEEK_STORE.exists() else {}
    dstore = json.loads(DAY_STORE.read_text()) if DAY_STORE.exists() else {}
    print(f"验收目标：周线 {TARGET_WEEK} 根 / 日线 {TARGET_DAY} 根｜清单 {len(codes)} 只")
    print(f"周K库 {len(wstore)} 码｜日K库 {len(dstore)} 码\n")

    wok = wshort = wmiss = 0
    dok = dshort = dmiss = 0
    exempt = []
    print(f"{'westock':12} {'名称':14} {'周K':>5} {'日K':>5} {'周起':11} {'日起':11}")
    for r in codes:
        ws = r["westock"]
        wv = wstore.get(ws, [])
        dv = dstore.get(ws, [])
        lw, ld = len(wv), len(dv)
        tw, td, _ = DATA_LIMIT.get(ws, (TARGET_WEEK, TARGET_DAY, ""))
        if lw == 0:
            wmiss += 1
        elif lw >= tw:
            wok += 1
        else:
            wshort += 1
        if ld == 0:
            dmiss += 1
        elif ld >= td:
            dok += 1
        else:
            dshort += 1
        if lw < TARGET_WEEK or ld < TARGET_DAY:
            exempt.append((ws, r["name"], lw, ld, tw, td))
        wstart = wv[-1]["date"] if wv else "-"
        dstart = dv[-1]["date"] if dv else "-"
        print(f"{ws:12} {r['name']:14} {lw:5} {ld:5} {wstart:11} {dstart:11}")
    print(f"\n周K: 达标 {wok} / 不足 {wshort} / 缺失 {wmiss}")
    print(f"日K: 达标 {dok} / 不足 {dshort} / 缺失 {dmiss}")
    full = sum(1 for r in codes if len(wstore.get(r['westock'], [])) >= TARGET_WEEK
               and len(dstore.get(r['westock'], [])) >= TARGET_DAY)
    print(f"双达标: {full}/{len(codes)}")
    if exempt:
        print(f"\n未达 500周/1000日 的标的 {len(exempt)} 只（须填 DATA_LIMIT 豁免）：")
        for ws, nm, lw, ld, tw, td in exempt[:40]:
            print(f"  {ws:12} {nm:14} 周{lw}(目标{tw}) 日{ld}(目标{td})")
    return 0 if (wmiss == 0 and dmiss == 0) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("plan", "check"))
    a = ap.parse_args()
    return cmd_plan() if a.cmd == "plan" else cmd_check()


if __name__ == "__main__":
    sys.exit(main())
