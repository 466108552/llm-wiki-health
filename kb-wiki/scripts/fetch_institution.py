#!/usr/bin/env python3
"""机构侧持仓：机构汇总 / 基金明细 / 十大流通股东进出 / 北向持股。

为什么要有这支脚本：
  股东户数只说明"散户侧在收敛还是扩散"，看不到"谁在买"。机构侧四个口径互补：
    ① 机构汇总（jgcc）     家数 + 占流通比 的四期趋势 → 机构在增配还是撤退
    ② 基金明细（jjcg）     具体哪只基金、持多少 → 谁在买
    ③ 十大流通股东（多期） 新进/退出/增减 → 筹码集中度变化
    ④ 北向持股（逐日）     外资口径的边际变化

⚠️ 口径陷阱（必须写进产物）：
  ORG_TYPE "07=其他" 常把控股股东/一般法人一并计入，占比可能远大于"基金/券商"。
  看到"机构占流通 24.8%"不能直接读成"公募重仓"——必须按 ORG_TYPE 拆开看。

数据源：
  · PC_HSF10/ShareholderResearch/PageAjax → jgcc（机构汇总）/ jjcg（基金明细）/ sdltgd（十大流通）
  · datacenter RPT_F10_EH_FREEHOLDERS      → 十大流通股东（多期，可比进出）
  · datacenter RPT_MUTUAL_HOLD_DET         → 北向持股（逐日）

守 R5：只登记持仓事实与边际变化，不推断"机构看好/看空"。

产出（04-meta/institution/）：
  {code}-institution-history.csv  机构汇总多期（ORG_TYPE 拆分）
  {code}-funds.csv                基金持仓明细（最新期）
  {code}-top10.csv                十大流通股东（最近 2 期，含进出）
  {code}-northbound.csv           北向持股（最近 60 期）
  {code}-institution.json         摘要（趋势 + 集中度 + 北向边际）
  _fetch_manifest.json

用法：
  python3 scripts/fetch_institution.py
  python3 scripts/fetch_institution.py 002241
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
from lib_sec import market as market_of, name_of

try:
    import requests
except ImportError:
    sys.exit("需要 requests：pip install requests")

KB_ROOT = Path(__file__).resolve().parents[1]
INV = KB_ROOT / "wiki" / "06-invest"
OUT_DIR = INV / "04-meta" / "institution"
CST = timezone(timedelta(hours=8))

HDR = {"User-Agent": "Mozilla/5.0", "Referer": "https://emweb.securities.eastmoney.com/"}
AJAJX = "https://emweb.securities.eastmoney.com/PC_HSF10/ShareholderResearch/PageAjax"
DC = "https://datacenter-web.eastmoney.com/api/data/v1/get"

DEFAULT = {"002241": ("歌尔股份", "SZ"), "300750": ("宁德时代", "SZ"), "002594": ("比亚迪", "SZ")}

ORG_TYPE = {"00": "全部机构", "01": "基金", "02": "QFII", "03": "社保",
            "04": "券商", "05": "保险", "06": "信托", "07": "其他(含法人)"}


def _get(url: str, params: dict, timeout: int = 25) -> dict:
    r = requests.get(url, params=params, headers=HDR, timeout=timeout)
    r.raise_for_status()
    return r.json()


def dc(report: str, flt: str, sort: str, size: int = 60) -> list[dict]:
    j = _get(DC, {"reportName": report, "columns": "ALL", "filter": flt,
                  "pageNumber": 1, "pageSize": size,
                  "sortColumns": sort, "sortTypes": -1})
    return (j.get("result") or {}).get("data") or []


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader(); w.writerows(rows)


def disc_basis(report_date: str) -> str:
    """披露口径：中报/年报披露**全部**基金持仓，一/三季报只披露**前十大**基金。

    这条不改会出大错：某标的基金家数 462 → 31 看着像"基金撤退 93%"，
    实际只是 2026-06-30（中报）→ 2026-09-30（三季报）的披露范围变化。
    因此家数**只能同口径比**（年报↔年报、季报↔季报），占比可比、家数不可跨类型比。
    """
    return "年报/中报（全量披露）" if report_date[5:7] in ("06", "12") else "季报（仅前十大）"


def org_history(code: str, market: str, dates: list[str], max_pages: int = 14) -> list[dict]:
    """按给定报告期逐期精确拉取机构持仓明细。

    为什么必须逐期过滤：大票（如宁德）单期就有 1887 家机构，
    若"按日期降序一直翻页凑够几个日期"，首页 500 条全在一个报告期内，
    聚合出来的家数会严重偏小（曾出现 502 vs F10 1845 的假不一致）。
    报告期列表由 F10 的 jgcc_date 提供（一次请求拿全），再按期过滤翻页才能保证完整。
    """
    out: list[dict] = []
    for dt in dates:
        flt = f'(SECUCODE="{code}.{market}")(REPORT_DATE=\'{dt}\')'
        for pn in range(1, max_pages + 1):
            j = _get(DC, {"reportName": "RPT_MAIN_ORGHOLDDETAIL", "columns": "ALL",
                          "filter": flt, "pageNumber": pn, "pageSize": 500,
                          "sortColumns": "TOTAL_SHARES", "sortTypes": -1})
            d = (j.get("result") or {}).get("data") or []
            out.extend(d)
            if len(d) < 500:
                break
    return out


def aggregate_org(code: str, rows: list[dict]) -> list[dict]:
    """按 (报告期, 机构类型) 聚合：家数（去重）+ 合计持股 + 占流通比。"""
    agg: dict[tuple[str, str], dict] = {}
    for r in rows:
        dt = (r.get("REPORT_DATE") or "")[:10]
        ty = str(r.get("ORG_TYPE") or "")
        a = agg.setdefault((dt, ty), {"holders": set(), "shares": 0.0, "ratio": 0.0})
        a["holders"].add(r.get("HOLDER_CODE") or r.get("HOLDER_NAME"))
        a["shares"] += r.get("TOTAL_SHARES") or 0
        a["ratio"] += r.get("FREESHARES_RATIO") or 0     # 已是百分数（2.24 = 2.24%）
    out = [{"code": code, "report_date": dt, "org_type": ty,
            "org_type_name": ORG_TYPE.get(ty, ty),
            "org_count": len(a["holders"]),
            "free_shares_yi": round(a["shares"] / 1e8, 4),
            "free_ratio_pct": round(a["ratio"], 2),
            "disc_basis": disc_basis(dt)}
           for (dt, ty), a in sorted(agg.items())]
    return out


def build(code: str, market: str, name: str) -> dict:
    sh = _get(AJAJX, {"code": f"{market}{code}"})
    jgcc = sh.get("jgcc") or []
    jjcg = sh.get("jjcg") or []

    # ① 机构汇总：用 datacenter 明细聚合（F10 jgcc 只回最新一期，看不出趋势）
    dates = [(d.get("REPORT_DATE") or "")[:10] for d in (sh.get("jgcc_date") or [])][:4]
    raw = org_history(code, market, dates) if dates else []
    inst_rows = aggregate_org(code, raw)

    # 校验：聚合结果与 F10 jgcc（最新期权威值）应对得上
    jgcc_check = None
    if jgcc and inst_rows:
        latest = max(r["report_date"] for r in inst_rows)
        agg_fund = next((r for r in inst_rows
                         if r["report_date"] == latest and r["org_type"] == "01"), None)
        f10_fund = next((r for r in jgcc if str(r.get("ORG_TYPE")) == "01"), None)
        if agg_fund and f10_fund:
            jgcc_check = {"report_date": latest,
                          "agg_fund_count": agg_fund["org_count"],
                          "f10_fund_count": f10_fund.get("TOTAL_ORG_NUM"),
                          "match": agg_fund["org_count"] == f10_fund.get("TOTAL_ORG_NUM")}


    # ② 基金明细（最新期）
    fund_rows = [{"code": code,
                  "report_date": (r.get("REPORT_DATE") or "")[:10],
                  "fund": r.get("HOLDER_NAME"),
                  "shares": r.get("TOTAL_SHARES"),
                  "free_ratio_pct": round(r["TOTALSHARES_RATIO"], 4) if isinstance(r.get("TOTALSHARES_RATIO"), (int, float)) else None,
                  "hold_value_yi": round((r.get("HOLD_VALUE") or 0) / 1e8, 2),
                  } for r in jjcg]
    fund_rows.sort(key=lambda x: -(x["hold_value_yi"] or 0))

    # ③ 十大流通股东（最近 2 期，可比进出）
    fh = dc("RPT_F10_EH_FREEHOLDERS", f'(SECUCODE="{code}.{market}")', "END_DATE", 40)
    by_date: dict[str, list[dict]] = {}
    for r in fh:
        d = (r.get("END_DATE") or "")[:10]
        by_date.setdefault(d, []).append(r)
    recent = sorted(by_date, reverse=True)[:2]
    top_rows = []
    for d in recent:
        for r in sorted(by_date[d], key=lambda x: x.get("HOLDER_RANK") or 99):
            top_rows.append({"code": code, "report_date": d,
                             "rank": r.get("HOLDER_RANK"), "holder": r.get("HOLDER_NAME"),
                             "hold_num_yi": round((r.get("HOLD_NUM") or 0) / 1e8, 4),
                             "free_ratio_pct": round(r["FREE_HOLDNUM_RATIO"], 2) if isinstance(r.get("FREE_HOLDNUM_RATIO"), (int, float)) else None,
                             "change_shares_yi": round((r.get("HOLD_NUM_CHANGE") or 0) / 1e8, 4) if isinstance(r.get("HOLD_NUM_CHANGE"), (int, float)) else None,
                             "is_org": r.get("IS_HOLDORG")})
    # 进出对照
    in_out = None
    if len(recent) == 2:
        cur_set = {r.get("HOLDER_NAME") for r in by_date[recent[0]]}
        pre_set = {r.get("HOLDER_NAME") for r in by_date[recent[1]]}
        in_out = {"cur": recent[0], "prev": recent[1],
                  "new_in": sorted(cur_set - pre_set), "exit": sorted(pre_set - cur_set)}

    # ④ 北向（逐日）
    north = dc("RPT_MUTUAL_HOLD_DET", f'(SECURITY_CODE="{code}")', "HOLD_DATE", 60)
    north_rows = []
    for r in north:
        north_rows.append({"code": code,
                           "hold_date": (r.get("HOLD_DATE") or "")[:10],
                           "org": r.get("ORG_NAME"),
                           "hold_num_yi": round((r.get("HOLD_NUM") or 0) / 1e8, 4),
                           "hold_ratio_pct": round(r["HOLD_SHARES_RATIO"], 3) if isinstance(r.get("HOLD_SHARES_RATIO"), (int, float)) else None,
                           "hold_value_yi": round((r.get("HOLD_MARKET_CAP") or 0) / 1e8, 2)})
    north_rows.sort(key=lambda x: x["hold_date"])

    # 摘要：按机构类型给出"同口径可比"的最近两期
    trend = {}
    for t_id, t_name in (("01", "基金"), ("07", "其他(含法人)"), ("04", "券商"),
                         ("02", "QFII"), ("03", "社保"), ("05", "保险")):
        sel = [r for r in inst_rows if r["org_type"] == t_id]
        if sel:
            trend[t_name] = [{"date": r["report_date"], "org_count": r["org_count"],
                              "free_ratio_pct": r["free_ratio_pct"],
                              "disc_basis": r["disc_basis"]} for r in sel]

    top_conc = None
    if recent:
        d0 = recent[0]
        pct = sum(r["free_ratio_pct"] or 0 for r in top_rows if r["report_date"] == d0)
        top_conc = {"report_date": d0, "top10_free_ratio_sum_pct": round(pct, 2)}

    north_delta = None
    if len(north_rows) >= 2:
        a, b = north_rows[0], north_rows[-1]
        north_delta = {"from": a["hold_date"], "to": b["hold_date"],
                       "ratio_from_pct": a["hold_ratio_pct"], "ratio_to_pct": b["hold_ratio_pct"],
                       "delta_pct_point": (round(b["hold_ratio_pct"] - a["hold_ratio_pct"], 3)
                                           if a["hold_ratio_pct"] is not None and b["hold_ratio_pct"] is not None else None)}

    return {
        "code": code, "name": name,
        "as_of": datetime.now(CST).isoformat(timespec="seconds"),
        "institution_trend": trend,
        "fund_count": len(fund_rows),
        "fund_total_value_yi": round(sum(r["hold_value_yi"] or 0 for r in fund_rows), 2),
        "top10_concentration": top_conc,
        "top10_in_out": in_out,
        "northbound": north_delta,
        "org_type_map": ORG_TYPE,
        "jgcc_check": jgcc_check,
        "caveats": [
            "🚨 家数与占比都不可跨披露类型比：中报/年报披露全部基金持仓，一/三季报只披露前十大基金；"
            "季报口径下家数少、占比也天然偏低（只统计已披露的前十大）。"
            "年报家数掉到季报口径的零头，看着像「赎回 90%+」，实为披露范围变化（见 disc_basis 字段）",
            "ORG_TYPE 07「其他」常含控股股东/一般法人，机构占流通比不可直接读作公募重仓",
            "基金明细为最新报告期披露的前若干只，非全部公募持仓（披露有滞后与门槛）",
            "十大流通股东进出按名称比对，更名/合并会造成误判，须回公告核对",
            "北向逐日披露已于 2024-08 起改为季度披露（交易所规则变更），逐日序列止于 2024-09-30，"
            "之后不可用本接口判断边际变化",
        ],
        "_rows": (inst_rows, fund_rows, top_rows, north_rows),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("codes", nargs="*", help="6 位代码，默认三只")
    args = ap.parse_args()
    codes = args.codes or list(DEFAULT)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest = {"fetch_time": datetime.now(CST).isoformat(timespec="seconds"),
                "apis": {"机构汇总/基金/十大流通": AJAJX,
                         "十大流通股东(多期)": "RPT_F10_EH_FREEHOLDERS",
                         "北向": "RPT_MUTUAL_HOLD_DET"},
                "files": {}}

    for code in codes:
        name, market = DEFAULT.get(code) or (name_of(code), market_of(code))
        try:
            d = build(code, market, name)
        except Exception as e:
            print(f"[{code}] ❌ {type(e).__name__}: {e}")
            continue
        inst_rows, fund_rows, top_rows, north_rows = d.pop("_rows")
        write_csv(OUT_DIR / f"{code}-institution-history.csv", inst_rows)
        write_csv(OUT_DIR / f"{code}-funds.csv", fund_rows)
        write_csv(OUT_DIR / f"{code}-top10.csv", top_rows)
        write_csv(OUT_DIR / f"{code}-northbound.csv", north_rows)
        (OUT_DIR / f"{code}-institution.json").write_text(
            json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")

        manifest["files"][code] = {"name": name, "inst_rows": len(inst_rows),
                                   "funds": len(fund_rows), "top10": len(top_rows),
                                   "north": len(north_rows)}

        print(f"[{code} {name}] 机构侧")
        for t, rows in d["institution_trend"].items():
            if rows:
                a, b = rows[0], rows[-1]
                same_basis = a["disc_basis"] == b["disc_basis"]
                note = "" if same_basis else "  ⚠️ 跨披露口径：家数与占比均不可比，须同口径（年报↔年报 / 季报↔季报）比较"
                print(f"   {t:<10} 家数 {a['org_count']} → {b['org_count']}"
                      f"（{a['date']} → {b['date']}），占流通 {a['free_ratio_pct']}% → {b['free_ratio_pct']}%{note}")
        if d.get("jgcc_check"):
            c = d["jgcc_check"]
            print(f"   F10 校验：聚合基金家数 {c['agg_fund_count']} vs F10 {c['f10_fund_count']} → "
                  f"{'✅ 一致' if c['match'] else '⚠️ 不一致'}")
        if d["top10_concentration"]:
            c = d["top10_concentration"]
            print(f"   十大流通股东合计占流通 {c['top10_free_ratio_sum_pct']}%（{c['report_date']}）")
        if d["top10_in_out"]:
            io = d["top10_in_out"]
            print(f"   进出 {io['prev']}→{io['cur']}：新进 {len(io['new_in'])} 家 / 退出 {len(io['exit'])} 家")
        if d["northbound"]:
            n = d["northbound"]
            print(f"   北向 {n['from']} {n['ratio_from_pct']}% → {n['to']} {n['ratio_to_pct']}%"
                  f"（{n['delta_pct_point']:+}pct）")
        print(f"   基金 {d['fund_count']} 只，合计 {d['fund_total_value_yi']} 亿")

    (OUT_DIR / "_fetch_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"完成 → {OUT_DIR}")


if __name__ == "__main__":
    main()
