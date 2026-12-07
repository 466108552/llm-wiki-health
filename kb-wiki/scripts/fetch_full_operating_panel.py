#!/usr/bin/env python3
"""从东财公告列表拉全量「主要经营数据公告」，PDF 全文解析产销量，补 Q4 与历史。

与 fetch_wh_operating_panel.py 的区别：
- 不依赖 events.csv，直接按股票代码 600309 拉公告列表（覆盖 2017Q1-2026Q3 共 39 期，含年报 Q4）
- 内容走 pdf.dfcfw.com PDF 直链 + pypdf 提取（原 np-cnotice-stock 接口易断连）
- 单位自动识别：早期公告「吨」/ 近期「万吨」，统一换算为万吨

口径：公告数字均为累计值。单季差分由 build 阶段完成：
  Q1=一季度累计；Q2=半年度累计−Q1；Q3=三季度累计−半年度；Q4=全年累计−三季度累计。

红线：只解析公告原文明确写出的数字；解析不到留 None，不臆造。
"""
import io
import json
import re
import time
import urllib.request
from pathlib import Path

from pypdf import PdfReader

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / "wiki/06-invest/04-meta/triad/operating_panel_full.json"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
      "Referer": "https://data.eastmoney.com/"}

LIST_API = ("https://np-anotice-stock.eastmoney.com/api/security/ann?sr=-1&page_size=100"
            "&page_index={p}&ann_type=A&client_source=web&stock_list=600309")
PDF_API = "https://pdf.dfcfw.com/pdf/H2_{code}_1.pdf"


def get(url, retries=3, timeout=25):
    for i in range(retries):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout).read()
        except Exception as e:
            if i == retries - 1:
                raise
            time.sleep(1 + i)


def period_of(title):
    """公告标题 → (年份, 期次 1/2/3/4)。年度公告即 Q4 全年累计。"""
    m = re.search(r"(20\d{2})\s*(年度|年)\s*(一季度|第一季度|半年度|三季度|主要经营数据|经营数据)?", title)
    if not m:
        return None, None
    year = int(m.group(1))
    if m.group(2) == "年度":
        return year, 4
    tok = m.group(3)
    if tok is None:
        return None, None
    q = {"一季度": 1, "第一季度": 1, "半年度": 2, "三季度": 3,
         "主要经营数据": 4, "经营数据": 4}[tok]
    return year, q


def pdf_text(code):
    b = get(PDF_API.format(code=code))
    r = PdfReader(io.BytesIO(b))
    return "\n".join((p.extract_text() or "") for p in r.pages)


def num(s):
    try:
        return float(s.replace(",", "").replace(" ", ""))
    except (ValueError, AttributeError):
        return None


def parse_volume(t):
    """解析主要产品产量/销量，统一返回万吨。识别表头单位（吨/万吨）。"""
    out = {}
    # 表头：主要产品 产量（万吨） 销量（万吨）  或  产量（吨） 销量（吨） 营业收入（万元）
    m = re.search(r"主要产品\s*产量[（(]\s*(万?吨)\s*[)）]\s*销量[（(]\s*万?吨\s*[)）](.*?)(?:注[:：]|以上销售|二、|$)", t, re.S)
    if not m:
        return out
    unit = m.group(1)  # "万吨" or "吨"
    scale = 1.0 if unit == "万吨" else 1.0 / 10000.0
    for line in m.group(2).splitlines():
        parts = line.split()
        # 形如 "聚氨酯系列 623 631" 或 "聚氨酯系列 1,874,161 1,921,244 3,095,189"
        if len(parts) >= 3 and parts[0] in ("聚氨酯系列", "石化系列", "精细化学品及新材料系列"):
            prod, sell = num(parts[1]), num(parts[2])
            if prod is not None and sell is not None:
                out[parts[0]] = {"产量": round(prod * scale, 2), "销量": round(sell * scale, 2)}
    return out


def parse_revenue(t):
    out = {}
    for m in re.finditer(r"(聚氨酯系列|石化系列|精细化学品及新材料系列)产品?实现销售收入\s*([\d,]+)\s*万元", t):
        out[m.group(1)] = num(m.group(2))
    return out


def main():
    # 1) 拉公告列表，筛经营数据公告
    hits = []
    for p in range(1, 21):
        lst = json.loads(get(LIST_API.format(p=p)))["data"]["list"]
        hits += [r for r in lst if "经营数据" in r["title"]]
        if not lst:
            break
        time.sleep(0.15)
    # 按公告日期升序、art_code 去重
    seen = set()
    anns = []
    for r in sorted(hits, key=lambda x: x["notice_date"]):
        if r["art_code"] in seen:
            continue
        seen.add(r["art_code"])
        y, q = period_of(r["title"])
        if y is None:
            continue
        anns.append({"art_code": r["art_code"], "date": r["notice_date"][:10],
                     "title": r["title"], "year": y, "quarter": q})
    print(f"筛出经营数据公告 {len(anns)} 期（{anns[0]['date']} ~ {anns[-1]['date']}）")

    # 2) 逐期下载 PDF 解析
    panel = []
    for r in anns:
        try:
            t = pdf_text(r["art_code"])
        except Exception as e:
            print(f"  ERR {r['date']} {r['art_code']}: {e}")
            continue
        vol = parse_volume(t)
        rec = dict(r)
        rec["volume_wan_ton"] = vol
        rec["revenue_wan"] = parse_revenue(t)
        panel.append(rec)
        print(f"  {r['date']} {r['year']}Q{r['quarter']} 量={vol}")
        time.sleep(0.35)

    OUT.write_text(json.dumps({
        "asof": "2026-12-03",
        "source": "东财公告列表 np-anotice-stock + PDF pdf.dfcfw.com（万华主要经营数据公告全量）",
        "unit": "量=万吨(累计口径，早期吨已换算); 收入=万元",
        "note": "公告数字为累计值；单季差分在 build 阶段完成（Q4=全年-前三季）",
        "panel": panel,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n落盘 {OUT}（{len(panel)} 期）")


if __name__ == "__main__":
    main()
