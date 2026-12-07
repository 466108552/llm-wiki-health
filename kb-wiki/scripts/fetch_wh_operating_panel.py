#!/usr/bin/env python3
"""抓取万华化学(600309)历年"主要经营数据公告"全文，解析量价面板。

数据源：东财公告详情接口 np-cnotice-stock.eastmoney.com/api/content/ann?art_code=...
解析：产量/销量(万吨)、分产品价格(元/吨)、分原料均价(元/吨或美元/吨)。
口径注意：季报公告为累计数（前三季度累计），年报为全年累计；本脚本保留原始
raw_cumulative，并由 build 阶段差分出单季（Q1=累计，Q2=H1-Q1，Q3=前三季-H1，Q4=全年-前三季）。

红线：只解析公告原文明确写出的数字；解析不到的字段留 None，不臆造。
"""
import csv
import json
import re
import time
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
EVENTS = BASE / "wiki/06-invest/04-meta/events/600309-events.csv"
OUT = BASE / "wiki/06-invest/04-meta/triad/operating_panel.json"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
      "Referer": "https://data.eastmoney.com/"}

# 公告标题 → (年份, 期次)；期次=1/2/3/4(年报)
TITLE_RE = re.compile(r"(20\d{2})年(一季度|半年度|三季度|年度|第一季度)")


def period_of(title):
    m = TITLE_RE.search(title)
    if not m:
        return None, None
    year = int(m.group(1))
    q = {"一季度": 1, "第一季度": 1, "半年度": 2, "三季度": 3, "年度": 4}[m.group(2)]
    return year, q


def fetch_text(art_code):
    u = f"https://np-cnotice-stock.eastmoney.com/api/content/ann?art_code={art_code}&client_source=web&page_index=1"
    d = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=15).read())
    return d["data"].get("notice_content", "")


def num(s):
    try:
        return float(s.replace(",", ""))
    except (ValueError, AttributeError):
        return None


# 各字段合理量程（元/吨或美元/吨），防止正则误抓百分比/年份
RANGES = {
    "纯MDI": (10000, 40000), "聚合MDI": (8000, 35000), "TDI": (8000, 35000), "软泡聚醚": (5000, 25000),
    "纯苯": (3000, 15000), "动力煤": (300, 2000),
    "丙烷CP": (200, 1500), "丁烷CP": (200, 1500), "乙烷MB": (50, 800), "石脑油MOPJ": (300, 1500),
}


def valid(name, value):
    if value is None:
        return False
    lo, hi = RANGES.get(name, (0, 1e9))
    return lo <= value <= hi


def parse(text):
    """从公告正文解析量价；正则按公告原文措辞，宽松匹配空白/换行。"""
    t = re.sub(r"[ \t]+", " ", text)
    out = {"volume_wan_ton": {}, "product_price": {}, "material_price": {}, "revenue_wan": {}}

    # 1) 分产品产量/销量（万吨）：形如 "聚氨酯系列 520 510"
    vol_block = re.search(r"主要产品\s*产量（万吨）\s*销量（万吨）(.*?)注[:：]", t, re.S)
    if vol_block:
        for line in vol_block.group(1).splitlines():
            parts = line.split()
            if len(parts) >= 3 and parts[0] in ("聚氨酯系列", "石化系列", "精细化学品及新材料系列"):
                out["volume_wan_ton"][parts[0]] = {"产量": num(parts[1]), "销量": num(parts[2])}

    # 2) 分系列收入（万元）：形如 "聚氨酯系列产品实现销售收入 7,037,151 万元"
    for m in re.finditer(r"(聚氨酯系列|石化系列|精细化学品及新材料系列)产品?实现销售收入\s*([\d,]+)\s*万元", t):
        out["revenue_wan"][m.group(1)] = num(m.group(2))

    # 3) 产品价格（元/吨）：公告措辞多样（市场均价在/市场价格在/均价为/市场价格），放宽匹配
    for name, pat in [
        ("纯MDI", r"纯\s*MDI[^。]{0,140}?(?:市场均价|市场价格|均价)[^。]{0,40}?在?\s*([\d,]+)\s*元/吨"),
        ("聚合MDI", r"聚合\s*MDI[^。]{0,160}?(?:市场均价|市场价格|均价)[^。]{0,40}?在?\s*([\d,]+)\s*元/吨"),
        ("TDI", r"TDI[^。]{0,140}?(?:市场均价|市场价格|均价)[^。]{0,40}?在?\s*([\d,]+)\s*元/吨"),
        ("软泡聚醚", r"软泡聚醚[^。]{0,180}?(?:市场均价|市场价格|均价)[^。]{0,40}?在?\s*([\d,]+)\s*元/吨"),
    ]:
        for m in re.finditer(pat, t, re.S):
            v = num(m.group(1))
            if valid(name, v):
                out["product_price"][name] = v
                break

    # 4) 原料均价：纯苯(元/吨)、动力煤(元/吨)、丙烷/丁烷/乙烷/石脑油(美元/吨)
    # 早期公告措辞："纯苯价格高位运行...一季度均价 8,241 元/吨" / "纯苯均价为 8,652 元/吨"
    for name, pat in [
        ("纯苯", r"纯苯[^。]{0,220}?(?:均价|价格)[^。]{0,80}?(?:为|在)?\s*([\d,]+)\s*元/吨"),
        ("动力煤", r"动力煤[^。]{0,220}?(?:均价|价格)[^。]{0,80}?(?:为|在)?\s*([\d,]+)\s*元/吨"),
        ("丙烷CP", r"丙烷\s*CP\s*均价\s*([\d,]+)\s*美元/吨"),
        ("丁烷CP", r"丁烷\s*CP\s*均价\s*([\d,]+)\s*美元/吨"),
        ("乙烷MB", r"乙烷\s*MB\s*均价\s*([\d,]+)\s*美元"),
        ("石脑油MOPJ", r"石脑油\s*MOPJ\s*均价\s*([\d,]+)\s*美元/吨"),
    ]:
        # finditer + 量程校验：跳过误抓的百分比/年份，取第一个合理值
        for m in re.finditer(pat, t, re.S):
            v = num(m.group(1))
            if valid(name, v):
                out["material_price"][name] = v
                break

    return out


def main():
    rows = list(csv.DictReader(open(EVENTS, encoding="utf-8-sig")))
    anns = [r for r in rows if "经营数据" in r.get("title", "")]
    panel = []
    for r in sorted(anns, key=lambda x: x["date"]):
        m = re.search(r"AN\d+", r.get("url", ""))
        if not m:
            continue
        art = m.group(0)
        year, q = period_of(r["title"])
        if year is None:
            continue
        print(f"抓取 {r['date']} {year}Q{q} {art}...", flush=True)
        try:
            txt = fetch_text(art)
        except Exception as e:
            print(f"  ERR {e}", flush=True)
            continue
        parsed = parse(txt)
        parsed.update({"year": year, "quarter": q, "ann_date": r["date"], "art_code": art,
                       "title": r["title"]})
        panel.append(parsed)
        print(f"  量={parsed['volume_wan_ton']} 产品价={parsed['product_price']} 原料价={parsed['material_price']}", flush=True)
        time.sleep(0.3)

    OUT.write_text(json.dumps({"asof": "2026-12-03", "source": "东财公告全文 np-cnotice-stock.eastmoney.com（万华经营数据公告）",
                               "unit": "量=万吨(累计口径); 产品价=元/吨; 纯苯/煤=元/吨; 丙烷/丁烷/乙烷/石脑油=美元/吨",
                               "panel": panel}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n落盘 {OUT} ({len(panel)} 期)")


if __name__ == "__main__":
    main()
