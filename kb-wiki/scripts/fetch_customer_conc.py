#!/usr/bin/env python3
"""客户/供应商集中度（一手）：从巨潮定期报告 PDF 正文「主要销售客户和主要供应商情况」解析。

为什么必须走 PDF：客户集中度只在年报「主要销售客户」小节披露，东财 F10/主营构成接口均不提供，
也没有任何结构化接口 —— 但它恰恰是订单可见度与风险锚点的核心变量（第一大客户占比 = 单客户依赖度）。

口径（页内引用时必须带这三条）：
  1. **只有年报披露**：实测 2025H1/2026H1 半年报全文均无「前五名客户」小节（A 股半年报不强制披露），
     故客户集中度是**年度序列**，不能按半年/季度滚动。年度间可直接比（分母都是年度销售总额）。
  2. 原文只称「客户一/客户五」，**不披露名称**；任何「客户一=苹果/Meta」的说法都是外部推断，
     引用时必须标 🔄 推测，不得当作本脚本结论。
  3. 金额单位为元（原文如此），本脚本同时给亿元便于阅读，换算 1 亿元 = 1e8 元。

自校验：2024 年报解析出前五 88.57%（894.10 亿元）、第一大 31.96%（322.66 亿元），
与既有页面记录完全一致；2025 年报前五 79.05% × 反算总营收 = 965.5 亿元 = 2025 营业收入，勾稽成立。

复用 fetch_inventory_note.py 的巨潮查询管线（org_id / period_reports），不重复造轮子。

用法：
  python3 scripts/fetch_customer_conc.py 002241
  python3 scripts/fetch_customer_conc.py 002241 --periods 5 --keep-pdf

产出（04-meta/orders/）：
  - {code}-customers.csv   逐期：合计/占比 + 客户一~五 明细
  - {code}-customers.json  完整载荷（含供应商 + 页面/URL 溯源）
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    import requests
except ImportError:
    sys.exit("需要 requests：pip install requests")
try:
    from pypdf import PdfReader
except ImportError:
    sys.exit("需要 pypdf：pip install pypdf")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_inventory_note import org_id, period_reports  # noqa: E402

KB_ROOT = Path(__file__).resolve().parents[1]
INV = KB_ROOT / "wiki" / "06-invest"
OUT_DIR = INV / "04-meta" / "orders"
PDF_DIR = OUT_DIR / "_pdf"

HDR = {"User-Agent": "Mozilla/5.0", "Referer": "https://www.cninfo.com.cn/"}
CST = timezone(timedelta(hours=8))

NUM = r"([\d,]+\.\d{2})"
PCT = r"([\d.]+)\s*%"
# 一句话式（沪深主板 2025 年新版年报格式）：整段不带明细表，单位是**万元**。
#   前五名客户销售额1,540,010.80万元，占年度销售总额7.58%；其中…关联方销售额0万元，占年度销售总额0%。
# 与旧式表格式（单位元、含「合计销售金额（元）」）是两套完全不同的版式：
# 实测 600309/600893 走前者、002273/002241 走后者，只认一套会在另一套上静默出「—」。
NUM_U = r"([\d,]+(?:\.\d+)?)"
RE_ONELINE_CUST = re.compile(
    r"前五名客户销售额\s*" + NUM_U + r"\s*(万元|元)\s*[，,]\s*占年度销售总额\s*" + PCT)
RE_ONELINE_CUST_REL = re.compile(
    r"关联方销售额\s*" + NUM_U + r"\s*(万元|元)\s*[，,]\s*占年度销售总额\s*" + PCT)
RE_ONELINE_SUP = re.compile(
    r"前五名供应商采购额\s*" + NUM_U + r"\s*(万元|元)\s*[，,]\s*占年度采购总额\s*" + PCT)
RE_ONELINE_SUP_REL = re.compile(
    r"关联方采购额\s*" + NUM_U + r"\s*(万元|元)\s*[，,]\s*占年度采购总额\s*" + PCT)
RE_TOTAL_AMT = re.compile(r"前五名客户合计销售金额（元）\s*" + NUM)
RE_TOTAL_PCT = re.compile(r"前五名客户合计销售金额占年度销售总额比例\s*" + PCT)
RE_ITEM = re.compile(r"(\d)\s*客户([一二三四五])\s*" + NUM + r"\s*" + PCT)
RE_SUP_TOTAL_AMT = re.compile(r"前五名供应商合计采购金额（元）\s*" + NUM)
RE_SUP_TOTAL_PCT = re.compile(r"前五名供应商合计采购金额占年度采购总额比例\s*" + PCT)
RE_SUP_ITEM = re.compile(r"(\d)\s*供应商([一二三四五])\s*" + NUM + r"\s*" + PCT)


def _to_yi(s: str, unit: str = "元") -> float:
    """金额 → 亿元。unit 必须跟着原文走：一句话式格式的单位是万元，差 10^4。"""
    v = float(s.replace(",", ""))
    return round(v / 1e4 if unit == "万元" else v / 1e8, 2)


def grab_page_text(url: str, keywords: tuple[str, ...], keep: Path | None = None) -> tuple[str, int, int]:
    """下载 PDF，返回**首个同时含全部关键词**的页文本（客户与供应商通常在同一页相邻）。"""
    r = requests.get(url, headers=HDR, timeout=180)
    r.raise_for_status()
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
        f.write(r.content)
        tmp = Path(f.name)
    try:
        if keep:
            keep.parent.mkdir(parents=True, exist_ok=True)
            keep.write_bytes(r.content)
        rd = PdfReader(str(tmp))
        first_hit = None
        for i, page in enumerate(rd.pages):
            t = page.extract_text() or ""
            if not all(k in t for k in keywords):
                continue
            if first_hit is None:
                first_hit = (t, i + 1)
            # 客户明细表可能跨页：把后续 1 页也并入（到「合计」行出现即停）
            if "合计" in t and "客户一" in t:
                return t, i + 1, len(rd.pages)
        if first_hit:
            t, pg = first_hit
            # 客户与供应商经常跨页：本页只有客户表时，把下一页并进来再解析一次
            # （002273 2025 年报实测：客户在 p21、供应商在 p22，只取首屏会丢供应商口径）。
            # 客户与供应商经常跨页：本页只有客户时，把下一页并进来再解析一次。
            # 判据不能用「含『供应商』三字」——小节标题本身就叫「主要销售客户和主要供应商情况」，
            # 页眉页脚式命中会让合并永不触发（002273 p21 实测）。改为认**金额锚点**。
            if pg < len(rd.pages) and not any(k in t for k in ("供应商合计采购金额", "供应商采购额")):
                t2 = rd.pages[pg].extract_text() or ""
                if any(k in re.sub(r"\s+", "", t2) for k in ("供应商合计采购金额", "供应商采购额")):
                    t = t + "\n" + t2
            return t, pg, len(rd.pages)
        # 半年报普遍不披露「前五名客户销售额占年度销售总额比例」（年报「主要销售客户情况」
        # 才有强制要求）。注意半年报里的「前五大客户」是信用风险集中度口径（应收+合同资产
        # 余额占比），与销售额占比不是一回事，不能拿来顶替（002594 2026H1 p173 实测）。
        raise ValueError("本期报告未披露「前五名客户销售额」")
    finally:
        tmp.unlink(missing_ok=True)


def parse(text: str) -> dict:
    """从页文本解析客户与供应商集中度。解析不到就留 None，不猜。

    flat：把换行/空格全部压掉的副本，**只给一句话式正则用**。
    PDF 抽取会把「关\n联方销售额」这类词组从中间断行，直接匹配必然落空
    （600893 2025 年报实测：关联方 3.10% 因断行被漏掉）。表格式正则依赖
    空白分列，故仍用原文。
    """
    flat = re.sub(r"\s+", "", text)
    out: dict = {"customers": {}, "suppliers": {}, "raw_notes": []}

    m = RE_TOTAL_AMT.search(text)
    p = RE_TOTAL_PCT.search(text)
    if m:
        out["customers"]["top5_total_yi"] = _to_yi(m.group(1))
        out["customers"]["top5_total_raw"] = m.group(1)
    if p:
        out["customers"]["top5_ratio_pct"] = float(p.group(1))

    # 一句话式（新版年报，单位万元）：只有合计与关联方两个数，**没有** 客户一~五 明细，
    # 故 top1 一律留空——不要用「前五合计 ÷ 5」之类的估算去填，那是编数。
    if "top5_total_yi" not in out["customers"]:
        mo = RE_ONELINE_CUST.search(flat)
        if mo:
            out["customers"]["top5_total_yi"] = _to_yi(mo.group(1), mo.group(2))
            out["customers"]["top5_total_raw"] = f"{mo.group(1)}{mo.group(2)}"
            out["customers"]["top5_ratio_pct"] = float(mo.group(3))
            out["customers"]["disclosure_format"] = "一句话式（新版年报，无明细）"
            mr = RE_ONELINE_CUST_REL.search(flat)
            if mr:
                out["customers"]["related_party_yi"] = _to_yi(mr.group(1), mr.group(2))
                out["customers"]["related_party_ratio_pct"] = float(mr.group(3))

    items = []
    for m in RE_ITEM.finditer(text):
        items.append({
            "rank": int(m.group(1)), "label": f"客户{m.group(2)}",
            "amount_yi": _to_yi(m.group(3)), "amount_raw": m.group(3),
            "ratio_pct": float(m.group(4)),
        })
    if items:
        # 去重（同一 rank 可能因跨页重复出现），保留首次
        seen, uniq = set(), []
        for it in items:
            if it["rank"] in seen:
                continue
            seen.add(it["rank"])
            uniq.append(it)
        out["customers"]["items"] = sorted(uniq, key=lambda x: x["rank"])
        if uniq:
            out["customers"]["top1_ratio_pct"] = uniq[0]["ratio_pct"]
            out["customers"]["top1_amount_yi"] = uniq[0]["amount_yi"]

    m = RE_SUP_TOTAL_AMT.search(text)
    p = RE_SUP_TOTAL_PCT.search(text)
    if m:
        out["suppliers"]["top5_total_yi"] = _to_yi(m.group(1))
    if p:
        out["suppliers"]["top5_ratio_pct"] = float(p.group(1))
    if "top5_ratio_pct" not in out["suppliers"]:
        mo = RE_ONELINE_SUP.search(flat)
        if mo:
            out["suppliers"]["top5_total_yi"] = _to_yi(mo.group(1), mo.group(2))
            out["suppliers"]["top5_ratio_pct"] = float(mo.group(3))
            out["suppliers"]["disclosure_format"] = "一句话式（新版年报，无明细）"
            mr = RE_ONELINE_SUP_REL.search(flat)
            if mr:
                out["suppliers"]["related_party_yi"] = _to_yi(mr.group(1), mr.group(2))
                out["suppliers"]["related_party_ratio_pct"] = float(mr.group(3))
    sup = []
    for m in RE_SUP_ITEM.finditer(text):
        sup.append({"rank": int(m.group(1)), "label": f"供应商{m.group(2)}",
                    "amount_yi": _to_yi(m.group(3)), "ratio_pct": float(m.group(4))})
    if sup:
        seen, uniq = set(), []
        for it in sup:
            if it["rank"] in seen:
                continue
            seen.add(it["rank"])
            uniq.append(it)
        out["suppliers"]["items"] = sorted(uniq, key=lambda x: x["rank"])

    if not out["customers"]:
        out["raw_notes"].append("本期未解析到客户集中度（可能该期报告未披露或版式不同）")
    return out


def build(code: str, periods: int, keep_pdf: bool) -> tuple[dict, list[dict]]:
    oid = org_id(code)
    if not oid:
        raise RuntimeError(f"巨潮未查到 {code} 的 orgId")
    reps = period_reports(code, oid, periods)
    if not reps:
        raise RuntimeError(f"巨潮未查到 {code} 的定期报告")

    rows: list[dict] = []
    detail: list[dict] = []
    for rep in reps:
        keep = (PDF_DIR / f"{code}-{rep['report_date']}.pdf") if keep_pdf else None
        try:
            text, page, total = grab_page_text(
                # 关键词取「占年度销售总额」而非「占年度销售总额比例」：
                # 新版一句话式写的是「占年度销售总额7.58%」，多一个「比例」就匹配不到，
                # 600309/600893 五期全被误判成「未找到页面」。
                rep["url"], ("前五名客户", "占年度销售总额"), keep)
            parsed = parse(text)
        except Exception as e:  # noqa: BLE001  — 单期失败不拖垮整体，如实记录
            detail.append({"report_date": rep["report_date"], "title": rep["title"],
                           "url": rep["url"], "error": str(e)})
            continue
        row = {
            "code": code, "report_date": rep["report_date"], "title": rep["title"],
            "top5_total_yi": parsed["customers"].get("top5_total_yi"),
            "top5_ratio_pct": parsed["customers"].get("top5_ratio_pct"),
            "top1_label": (parsed["customers"].get("items") or [{}])[0].get("label"),
            "top1_amount_yi": parsed["customers"].get("top1_amount_yi"),
            "top1_ratio_pct": parsed["customers"].get("top1_ratio_pct"),
            "cust_related_pct": parsed["customers"].get("related_party_ratio_pct"),
            "sup5_ratio_pct": parsed["suppliers"].get("top5_ratio_pct"),
            "sup1_ratio_pct": (parsed["suppliers"].get("items") or [{}])[0].get("ratio_pct"),
            "sup_related_pct": parsed["suppliers"].get("related_party_ratio_pct"),
            "format": parsed["customers"].get("disclosure_format", "表格式（含客户一~五明细）"),
            "pdf_page": page, "pdf_pages": total, "url": rep["url"],
        }
        rows.append(row)
        detail.append({"report_date": rep["report_date"], "title": rep["title"],
                       "url": rep["url"], "page": page, **parsed})

    rows.sort(key=lambda r: r["report_date"])
    payload = {
        "code": code,
        "built_at": datetime.now(CST).isoformat(timespec="seconds"),
        "source": "巨潮资讯 cninfo 定期报告 PDF 正文「主要销售客户和主要供应商情况」（一手），pypdf 提取 + 正则解析",
        "periods": detail,
        "methods": {
            "解析目标": "「前五名客户合计销售金额（元）」/「占年度销售总额比例」+ 客户一~五明细 + 供应商同构",
            "单位": "原文为元，同时折算亿元（1 亿 = 1e8 元）",
            "口径陷阱1": "**只有年报披露**：实测半年报全文无「前五名客户」小节，"
                         "故为年度序列、无法按半年滚动；年度间可直接比（分母同为年度销售总额）",
            "口径陷阱2": "原文只称「客户一…客户五」，不披露名称；"
                         "任何具名归属（苹果/Meta 等）均为外部推断，引用须标「🔄 推测」",
        },
        "compliance": "R3 数值带单位与期次与 URL 溯源；R5 只登记已发生的披露事实，不推断客户身份、不预测订单",
    }
    return payload, rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("code", nargs="?", default="002241")
    ap.add_argument("--periods", type=int, default=4, help="取最近 N 期定期报告，默认 4")
    ap.add_argument("--keep-pdf", action="store_true", help="保留 PDF 到 04-meta/orders/_pdf/ 供人工核对")
    args = ap.parse_args()

    payload, rows = build(args.code, args.periods, args.keep_pdf)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    csv_path = OUT_DIR / f"{args.code}-customers.csv"
    if rows:
        with csv_path.open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)

    json_path = OUT_DIR / f"{args.code}-customers.json"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[{args.code}] 解析 {len(payload['periods'])} 期定期报告")
    for r in rows:
        p5 = f"{r['top5_ratio_pct']:.2f}%" if r["top5_ratio_pct"] is not None else "—"
        p1 = f"{r['top1_ratio_pct']:.2f}%" if r["top1_ratio_pct"] is not None else "—"
        a1 = f"{r['top1_amount_yi']:.2f} 亿" if r["top1_amount_yi"] is not None else "—"
        s5 = f"{r['sup5_ratio_pct']:.2f}%" if r["sup5_ratio_pct"] is not None else "—"
        rel = f"  关联方占销售 {r['cust_related_pct']:.2f}%" if r.get("cust_related_pct") is not None else ""
        print(f"  {r['report_date']}  {r['title']:<14s} 前五客户 {p5:>7s}  第一大客户 {p1:>7s}（{a1}）"
              f"  前五供应商 {s5:>7s}{rel}  [p{r['pdf_page']}/{r['pdf_pages']}]")
    errs = [p for p in payload["periods"] if p.get("error")]
    for e in errs:
        if e["report_date"].endswith("-06-30") and "未披露" in e["error"]:
            print(f"  ⏭ {e['report_date']} 半年报未披前五名客户销售额（法规不强制）→ 正常缺失，非解析失败")
        else:
            print(f"  ⚠️ {e['report_date']} 解析失败：{e['error']}")
    print(f"\n完成 → {json_path}\n       {csv_path}")


if __name__ == "__main__":
    main()
