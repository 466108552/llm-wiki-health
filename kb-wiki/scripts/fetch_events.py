#!/usr/bin/env python3
"""事件日历：把公告按「激励 / 解禁 / 回购 / 分红 / 业绩 / 增减持」归档成可查的时间轴。

为什么要有这支脚本：
  04-meta/events 此前是空目录——事件散落在公告里，人只能靠记忆。而股权激励的考核目标
  是**管理层自己划的线**，比任何研报都硬；解禁与回购进度直接改变筹码供给。
  这类信息不进结构化表，复盘时永远翻不到。

数据源：`np-anotice-stock.eastmoney.com/api/security/ann`（东财公告列表，含 art_code 可直达原文）

守 R5（边界，必须说清）：
  本脚本只登记**已发生的公告**，不预测未来日期，不推算"下一次解禁/下一期考核"。
  唯一例外是公告里**已经写死的约束条件**（如"2026 年净利不低于 X 亿方可行权"）——
  那是已披露事实，不是本库的预测，故标注 kind=filed_constraint。

产出（04-meta/events/）：
  {code}-events.csv    全量事件（date / category / title / url）
  {code}-events.json   分类摘要（每类最近 N 条 + 最近公告节奏）
  _fetch_manifest.json

用法：
  python3 scripts/fetch_events.py
  python3 scripts/fetch_events.py 002241 --pages 3
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path

try:
    import requests
except ImportError:
    sys.exit("需要 requests：pip install requests")

KB_ROOT = Path(__file__).resolve().parents[1]
INV = KB_ROOT / "wiki" / "06-invest"
OUT_DIR = INV / "04-meta" / "events"
CST = timezone(timedelta(hours=8))

HDR = {"User-Agent": "Mozilla/5.0", "Referer": "https://data.eastmoney.com/"}
ANN = "https://np-anotice-stock.eastmoney.com/api/security/ann"
DETAIL = "https://data.eastmoney.com/notices/detail/{code}/{art}.html"

DEFAULT = {"002241": "歌尔股份", "300750": "宁德时代", "002594": "比亚迪"}

# 分类规则：按标题关键词，顺序敏感（先匹配到的类别生效）
RULES = [
    ("股权激励", ("激励计划", "股票期权", "限制性股票", "行权", "持股计划", "授予")),
    ("解禁", ("解除限售", "限售股上市", "上市流通")),
    ("回购", ("回购",)),
    ("分红", ("权益分派", "利润分配", "分红")),
    ("业绩", ("业绩预告", "业绩快报", "季度报告", "半年度报告", "年度报告", "主要经营数据")),
    ("增减持", ("减持", "增持")),
    ("融资/担保", ("向特定对象发行", "可转债", "担保", "募集资金")),
    ("投资/关联交易", ("关联交易", "投资基金", "产业投资基金", "认购", "收购", "设立子公司")),
    ("H股/海外", ("H股", "海外监管", "翌日披露", "月报表")),
    ("公司治理", ("董事会决议", "股东大会", "股东会", "章程", "会计师事务所", "持股计划")),
]
TOP_N = 6


def classify(title: str) -> str:
    for cat, kws in RULES:
        if any(k in title for k in kws):
            return cat
    return "其他"


def fetch_ann(code: str, pages: int = 3, page_size: int = 100) -> list[dict]:
    out: list[dict] = []
    for i in range(1, pages + 1):
        r = requests.get(ANN, params={
            "sr": -1, "page_size": page_size, "page_index": i,
            "ann_type": "A", "client_source": "web", "stock_list": code, "f_node": 0,
        }, headers=HDR, timeout=25)
        r.raise_for_status()
        lst = ((r.json().get("data") or {}).get("list")) or []
        out.extend(lst)
        if len(lst) < page_size:
            break
    return out


def fetch_incentive(code: str) -> list[dict]:
    """股权激励计划（结构化）：进度 / 方式 / 股数 / 行权价 / 授权日。

    注意：本接口给的是**计划要素**，不含「业绩考核目标」原文（那在计划草案 PDF 里）。
    故这里只登记可核的计划要素，并把"考核目标需读原文"写进 caveat —— 不用推断填空。
    另：该报表的排序列只认 SECURITY_CODE，传 REPORT_DATE 会返回空（实测）。
    """
    sc = f"{code}.SH" if code.startswith(("60", "68")) else f"{code}.SZ"
    try:
        r = requests.get("https://datacenter-web.eastmoney.com/api/data/v1/get", params={
            "reportName": "RPT_EQUITY_INCENTIVE", "columns": "ALL",
            "filter": f'(SECUCODE="{sc}")', "pageNumber": 1, "pageSize": 50,
            "sortColumns": "SECURITY_CODE", "sortTypes": -1,
        }, headers=HDR, timeout=25)
        d = (r.json().get("result") or {}).get("data") or []
    except Exception:
        return []
    out = []
    for x in d:
        out.append({
            "code": code,
            "notice_date": (x.get("LASTEST_NOTICE_DATE") or "")[:10],
            "process": x.get("PLAN_PROCESS"),
            "way": x.get("EI_WAY"),
            "target": x.get("EI_TARGET"),
            "shares_wan": x.get("INCENTIVE_SHARES"),
            "exercise_price": x.get("EXERCISE_PRICE"),
            "authorize_date": (x.get("AUTHORIZE_DATE") or "")[:10],
            "is_done": x.get("IS_DONE"),
        })
    out.sort(key=lambda x: x["notice_date"], reverse=True)
    return out


def build(code: str, name: str, pages: int) -> dict:
    raw = fetch_ann(code, pages)
    rows, seen = [], set()
    for r in raw:
        title = (r.get("title") or "").strip()
        art = r.get("art_code") or ""
        if not title or art in seen:
            continue
        seen.add(art)
        date = (r.get("notice_date") or "")[:10]
        rows.append({"code": code, "date": date,
                     "category": classify(title),
                     "title": title,
                     "url": DETAIL.format(code=code, art=art) if art else ""})
    rows.sort(key=lambda x: x["date"], reverse=True)

    by_cat: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_cat[r["category"]].append(r)
    summary = {cat: {"count": len(v), "recent": v[:TOP_N]} for cat, v in
               sorted(by_cat.items(), key=lambda kv: -len(kv[1]))}

    plans = fetch_incentive(code)
    return {
        "code": code, "name": name,
        "as_of": datetime.now(CST).isoformat(timespec="seconds"),
        "span": [rows[-1]["date"], rows[0]["date"]] if rows else None,
        "total": len(rows),
        "by_category": summary,
        "incentive_plans": plans,
        "cadence": {
            "latest_announcement": rows[0]["date"] if rows else None,
            "this_year_count": sum(1 for r in rows if r["date"][:4] == str(datetime.now(CST).year)),
        },
        "gates": {"filed_only": "R5：只登记已发布公告，不预测未来日期、不推算下次解禁/考核",
                  "no_signal": "事件事实不等于买卖信号（R6）",
                  "incentive_gap": "股权激励只登记计划要素（股数/行权价/进度）；"
                                   "**业绩考核目标**（如\"净利不低于 X 亿方可行权\"）在计划草案 PDF 里，"
                                   "本库未结构化，须读原文后人工补入 events 页"},
        "_rows": rows,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("codes", nargs="*", help="6 位代码，默认三只")
    ap.add_argument("--pages", type=int, default=3, help="公告翻页数（每页 100 条）")
    args = ap.parse_args()
    codes = args.codes or list(DEFAULT)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest = {"fetch_time": datetime.now(CST).isoformat(timespec="seconds"),
                "api": ANN, "pages": args.pages, "files": {}}

    for code in codes:
        name = DEFAULT.get(code, code)
        try:
            d = build(code, name, args.pages)
        except Exception as e:
            print(f"[{code}] ❌ {type(e).__name__}: {e}")
            continue
        rows = d.pop("_rows")
        if rows:
            with (OUT_DIR / f"{code}-events.csv").open("w", newline="", encoding="utf-8-sig") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0]))
                w.writeheader(); w.writerows(rows)
        (OUT_DIR / f"{code}-events.json").write_text(
            json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
        plans = d.get("incentive_plans") or []
        if plans:
            with (OUT_DIR / f"{code}-incentive-plans.csv").open("w", newline="", encoding="utf-8-sig") as f:
                w = csv.DictWriter(f, fieldnames=list(plans[0]))
                w.writeheader(); w.writerows(plans)
        manifest["files"][code] = {"name": name, "events": len(rows),
                                   "incentive_plans": len(plans),
                                   "span": d["span"], "pages": args.pages}

        print(f"[{code} {name}] 公告 {len(rows)} 条（{d['span'][0]} ～ {d['span'][1]}）"
              if rows else f"[{code}] 无公告")
        for cat, v in sorted(d["by_category"].items(), key=lambda kv: -kv[1]["count"]):
            latest = v["recent"][0]
            print(f"   {cat:<10} {v['count']:>3} 条 | 最近 {latest['date']} {latest['title'][:42]}")

    (OUT_DIR / "_fetch_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"完成 → {OUT_DIR}")


if __name__ == "__main__":
    main()
