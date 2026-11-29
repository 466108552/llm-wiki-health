#!/usr/bin/env python3
"""存货结构取数：从定期报告 PDF 的「存货」附注解析分类明细。

为什么必须做这件事（此前判定为"需一手 PDF、不可自动化"）：
  资产负债表只给存货**总额**（歌尔 2026Q3 = 224.51 亿），而总额涨了到底是
  「为订单备产（原材料/在产品先行）」还是「成品卖不动（库存商品堆）」——
  这两种情况对经营的判断完全相反，总额本身分辨不出来。
  唯一来源是年报/半年报附注里的存货分类表。实测该表在 PDF 里是可稳定解析的
  三线表（期末/期初 × 账面余额/跌价准备/账面价值），不需要人工抄。

数据源：巨潮资讯（cninfo）定期报告 PDF（一手），非东财转述。
  1) POST /new/information/topSearch/query       取 orgId
  2) POST /new/hisAnnouncement/query              按标题匹配「20xx年年度报告 / 半年度报告」
  3) GET  static.cninfo.com.cn/finalpage/...      PDF 原件
  4) pypdf 提取文本 → 顺序定位「原材料/在产品/库存商品/周转材料/发出商品/合同履约成本/合计」行

产出（04-meta/inventory/，AI R/W 可追溯层）：
  - {code}-inventory-structure.csv   逐期 × 逐分类（账面余额/跌价准备/占比/环比）
  - {code}-inventory.json            判定（备产型 vs 成品积压型）+ 来源页码 + 解析告警
  - _fetch_manifest.json             取数时间/接口/PDF 地址

用法：
  python3 scripts/fetch_inventory_note.py 002241
  python3 scripts/fetch_inventory_note.py --all --periods 3
  python3 scripts/fetch_inventory_note.py 002241 --keep-pdf     # 保留 PDF 以便人工核对

守 R1：只陈述存货结构与变动方向，不判断"好/坏"，不给目标价与买卖建议。
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
import tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path

try:
    import requests
except ImportError:
    sys.exit("需要 requests：pip install requests")
try:
    from pypdf import PdfReader
except ImportError:
    sys.exit("需要 pypdf：pip install pypdf")

KB_ROOT = Path(__file__).resolve().parents[1]
INV = KB_ROOT / "wiki" / "06-invest"
OUT_DIR = INV / "04-meta" / "inventory"
PDF_DIR = OUT_DIR / "_pdf"

HDR = {"User-Agent": "Mozilla/5.0", "Referer": "https://www.cninfo.com.cn/"}
CST = timezone(timedelta(hours=8))
KNOWN = {"002241": "歌尔股份", "300750": "宁德时代", "002594": "比亚迪"}

# 顺序定位用的分类名（公司间措辞有小差异，按常见顺序；缺项自动跳过）
ITEM_ORDER = ["原材料", "在产品", "库存商品", "发出商品", "周转材料",
              "自制半成品", "委托加工物资", "合同履约成本", "消耗性生物资产"]
NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
TITLE_PAT = re.compile(r"^(?:.{0,24}?)(\d{4})\s*年\s*(半年度|年度)报告$")


def _post(url: str, data: dict) -> dict:
    r = requests.post(url, data=data, headers=HDR, timeout=30)
    r.raise_for_status()
    return r.json()


def org_id(code: str) -> str | None:
    j = _post("https://www.cninfo.com.cn/new/information/topSearch/query",
              {"keyWord": code, "maxNum": "10"})
    for x in j if isinstance(j, list) else []:
        if x.get("code") == code:
            return x.get("orgId")
    return None


def period_reports(code: str, oid: str, want: int) -> list[dict]:
    """按标题精确匹配「20xx年年度报告 / 半年度报告」，剔除摘要/英文/更正/已取消。"""
    col = "sse" if code.startswith(("60", "68")) else "szse"
    out: list[dict] = []
    seen: set[str] = set()
    for pn in range(1, 13):
        j = _post("https://www.cninfo.com.cn/new/hisAnnouncement/query", {
            "pageNum": str(pn), "pageSize": "30", "column": col, "tabName": "fulltext",
            "plate": "", "stock": f"{code},{oid}", "searchkey": "", "secDate": "",
            "tdate": "", "type": "", "trade": "", "seDate": "",
            "sortName": "", "sortType": "", "isHLtitle": "true",
        })
        for a in j.get("announcements") or []:
            title = (a.get("announcementTitle") or "").strip()
            m = TITLE_PAT.match(title)
            if not m or "摘要" in title or "英文" in title or "取消" in title or "更正" in title:
                continue
            if title in seen:
                continue
            seen.add(title)
            year, kind = m.group(1), m.group(2)
            out.append({
                "title": title,
                "year": int(year),
                "report_date": f"{year}-06-30" if kind == "半年度" else f"{year}-12-31",
                "url": "https://static.cninfo.com.cn/" + a["adjunctUrl"],
                "notice_date": a.get("announcementTime"),
            })
        if len(out) >= want:
            break
    out.sort(key=lambda x: x["report_date"], reverse=True)
    return out[:want]


def _needs_join(t: str) -> bool:
    """该片段是不是「数字还没写完」。

    金额固定两位小数，所以以 . 或 , 结尾必定未写完；小数只到 1 位（'.2'）
    也是残片。反过来，'.29' 结尾就是完整数，不能接。
    """
    if re.search(r"[.,]$", t) or re.search(r"\.\d$", t):
        return True
    # 整数部分被折断：千分位末组只剩 1–2 位（'1,026,488,06' 后面还有 '6.05'）
    return bool(re.search(r",\d{1,2}$", t))


def _rejoin(s: str) -> str:
    """把被 PDF 列宽折断的数字接回去。

    不能用「前一位是数字就接」这类字符级规则：这类附表**每列独占一行**，
    '...694.' / '46' / '12,491,330.2' / '9' 四行里，只有 46 和 9 是残片，
    12,491,330.2 是新列的完整整数部分。字符级粘连会把 46 和 12 焊在一起
    （水晶 002273 实测：期初 3.26 亿被算成 0.01 亿）。
    所以判据是「上一片段未写完」+「本片段是 1–6 位纯数字」。
    """
    frags = [t.strip() for t in s.split("\n") if t.strip()]
    out: list[str] = []
    for t in frags:
        # 残位可能与本列下一段同处一行（'1 17,435,517.4'：1 是上一位小数的尾数），
        # 所以要「只摘开头的 1–6 位数字」，剩下的另起一段，不能整行吞掉。
        if out and _needs_join(out[-1]):
            # 整段就是一个数（'6.05'、'9'）→ 全接上
            if re.fullmatch(r"\d[\d,]*(?:\.\d+)?", t):
                out[-1] += t
                continue
            # 残位与本列下一段同处一行（'1 17,435,517.4'）→ 只摘开头残位，其余另起
            m2 = re.match(r"^(\d{1,6})(?:\s+|$)", t)
            if m2:
                out[-1] += m2.group(1)
                rest = t[m2.end():].strip()
                if rest:
                    out.append(rest)
                continue
        out.append(t)
    return "\n".join(out)


def norm(s: str) -> str:
    """先把折行数字接回，再把空白压成单空格。"""
    return re.sub(r"\s+", " ", _rejoin(s))


def _label_re(label: str) -> re.Pattern:
    """标签在 PDF 里可能被折行：'原材\\n料' → 允许字符间任意空白。"""
    return re.compile(r"\s*".join(label))


def _row_re(label: str) -> re.Pattern:
    """表格行标签：后面必须紧跟数字。

    正文里也会出现同名标签 —— 歌尔 2025 半年报预付段有「为确保关键原材料的供应」，
    只按标签匹配会把锚点落到说明文字上，整张表偏位（旧版因此把 prep 静默算成
    24.32 亿，只取到在产品一行，正确值 83.37 亿）。
    """
    return re.compile(r"\s*".join(label) + r"\s*(?=\d)")


def _cut_label(seg: str) -> str:
    """只取一行之内的数字：遇到下一个中文标签就停。

    未登记的分类行（万华的「房地产开发成本（注）」）不在 ITEM_ORDER 里，
    不截断会把它的 6 个数字并进上一行（库存商品），12 个数被判「不符」整行丢弃。
    """
    m = re.search(r"\s(?=[\u4e00-\u9fa5（(])", seg)
    return seg[:m.start()] if m else seg


def detect_unit(text: str) -> tuple[float, str]:
    """识别表头单位。宁德/比亚迪用「千元」，歌尔用「元」——不识别会差 1000 倍。

    顺序敏感：必须先匹配「百万元」「千元」「万元」，最后才匹配「元」，
    否则「单位：千元」会被「元」先吃掉。
    """
    m = re.search(r"单位\s*[:：]\s*(?:人民币)?\s*(百万元|千元|万元|元)", text)
    if not m:
        return 1.0, "未标注（按元处理）"
    unit = m.group(1)
    return {"元": 1.0, "千元": 1e3, "万元": 1e4, "百万元": 1e6}[unit], unit


def parse_table(text: str) -> tuple[dict, list[str], float, str]:
    """解析存货分类表。返回 ({item: {...}}, notes, 单位换算系数, 单位文字)。

    表头是「项目 | 期末余额(账面余额/跌价准备/账面价值) | 期初余额(同三列)」。
    两个坑：
      ① 空列（无跌价准备的类别）导致该行只有 4 个数字，须按"余额==价值"反推，
         不能硬按 6 列取，否则整行错位；
      ② 各行顺序因公司而异（宁德把合同履约成本排在周转材料之后），
         不能用固定顺序游标推进，否则前一行的数字会把后几行吃掉。
    """
    n = norm(text)
    notes: list[str] = []
    mult, unit = detect_unit(text)   # 这里只作「声明值」，最终以与资产负债表校准为准
    # 锚点必须用「允许字符间空白」的正则：PDF 里常折成「原材 料」，
    # 用 n.find("原材料") 会跳到后面「存货跌价准备变动表」的同一行上去（两处都有"原材料"）。
    m_anchor = _row_re("原材料").search(n)
    if not m_anchor:
        return {}, ["未找到『原材料』行，可能不是存货附注页"], mult, unit
    body = n[m_anchor.start():]

    # 先切「表尾」再找行：第一张分类表的「合计」即表尾，之后是「存货跌价准备变动表」，
    # 其行名同样叫原材料/库存商品/合计，且小节标题含「合同履约成本」四个字。
    # 不先切表尾，hits 尾部会被后文小节标题污染 —— 万华 600309 实测：
    #   库存商品段吃进 20 个数字整行丢弃、合计段取到跌价准备表的 5 个数（419,132,630.85 那组）。
    m_end = re.compile(r"合\s*计\s*(?=\d)").search(body)
    table = body[:m_end.start()] if m_end else body

    # 每个标签只取**首次**出现的位置，再整体按位置排序 —— 顺序无关，才不会被跨行吞掉
    hits: list[tuple[int, str]] = []
    for label in ITEM_ORDER:
        mm = _row_re(label).search(table)
        if mm:
            hits.append((mm.start(), label))
    hits.sort()
    if not hits:
        return {}, ["存货分类行一个都没匹配到"], mult, unit

    if m_end:
        hits.append((m_end.start(), "合计_"))

    items: dict[str, dict] = {}
    for k, (st, label) in enumerate(hits):
        end = hits[k + 1][0] if k + 1 < len(hits) else len(body)
        seg = _cut_label(body[st + len(label): end])
        if label == "合计_":
            # 合计行后面紧跟「（2）存货跌价准备变动表」，不截断会把第二张表的数字全吃进来
            for stop in ("（2）", "(2)", "按组合计提", "注："):
                j = seg.find(stop)
                if j > 0:
                    seg = seg[:j]
        vals = []
        for x in NUM.findall(seg):
            try:
                vals.append(float(x.replace(",", "")))
            except ValueError:
                pass
        key = "合计" if label == "合计_" else label
        if len(vals) == 6:
            end3, beg3 = vals[0:3], vals[3:6]
        elif len(vals) == 2:
            # 当年新增科目（如合同履约成本）：只披露期末余额与账面价值，期初三列全空
            if abs(vals[0] - vals[1]) < 0.01:
                end3, beg3 = [vals[0], 0.0, vals[1]], [None, None, None]
                notes.append(f"{key} 仅期末两列（无跌价、无期初），同比留空不猜")
            else:
                notes.append(f"{key} 只有 2 个数字且不相等，无法确定列义，该行不入库")
                continue
        elif len(vals) == 4:
            # 该类别无跌价准备：期末(余额, 价值) + 期初(余额, 价值)
            if abs(vals[0] - vals[1]) < 0.01 and abs(vals[2] - vals[3]) < 0.01:
                end3, beg3 = [vals[0], 0.0, vals[1]], [vals[2], 0.0, vals[3]]
                notes.append(f"{key} 无跌价准备列（余额=价值），已按 0 计提处理")
            else:
                end3, beg3 = [vals[0], None, vals[1]], [vals[2], None, vals[3]]
                notes.append(f"{key} 只有 4 个数字且余额≠价值，跌价准备置空不猜")
        else:
            notes.append(f"{key} 数字个数 {len(vals)} 不符（期望 6 或 4），该行不入库")
            continue
        items[key] = {"book_end": end3[0], "prov_end": end3[1], "net_end": end3[2],
                      "book_beg": beg3[0], "prov_beg": beg3[1], "net_beg": beg3[2]}
    return items, notes, mult, unit


def extract_pdf(url: str, keep: Path | None) -> tuple[str, int, int]:
    """返回 (存货附注页文本, 页码[1基], 总页数)。"""
    r = requests.get(url, headers=HDR, timeout=120)
    r.raise_for_status()
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
        f.write(r.content)
        tmp = Path(f.name)
    try:
        if keep:
            keep.parent.mkdir(parents=True, exist_ok=True)
            keep.write_bytes(r.content)
        rd = PdfReader(str(tmp))
        for i, page in enumerate(rd.pages):
            t = page.extract_text() or ""
            if "原材料" in t and "库存商品" in t and ("期末余额" in t or "账面余额" in t):
                return t, i + 1, len(rd.pages)
        raise ValueError("全文未找到含『原材料+库存商品+期末余额』的页")
    finally:
        tmp.unlink(missing_ok=True)


def judge(items: dict) -> dict:
    """备产型 vs 成品积压型：只看方向，不判好坏（R1）。"""
    tot = items.get("合计") or {}
    book_end, book_beg = tot.get("book_end"), tot.get("book_beg")
    prep = sum((items[k]["book_end"] or 0) for k in ("原材料", "在产品", "自制半成品") if k in items)
    prep_beg = sum((items[k]["book_beg"] or 0) for k in ("原材料", "在产品", "自制半成品") if k in items)
    fin = (items.get("库存商品") or {}).get("book_end")
    fin_beg = (items.get("库存商品") or {}).get("book_beg")
    out: dict = {"total_book_end_yi": round(book_end / 1e8, 2) if book_end else None,
                 "total_book_beg_yi": round(book_beg / 1e8, 2) if book_beg else None,
                 "prep_end_yi": round(prep / 1e8, 2) if prep else None,
                 "prep_beg_yi": round(prep_beg / 1e8, 2) if prep_beg else None,
                 "finished_end_yi": round(fin / 1e8, 2) if fin else None,
                 "finished_beg_yi": round(fin_beg / 1e8, 2) if fin_beg else None}
    for k, key in (("prep", "prep"), ("finished", "finished")):
        a, b = out[f"{key}_end_yi"], out[f"{key}_beg_yi"]
        out[f"{key}_chg_pct"] = round((a / b - 1) * 100, 2) if (a and b) else None
    p, fc = out.get("prep_chg_pct"), out.get("finished_chg_pct")
    if p is None or fc is None:
        out["verdict"] = "原材料/在产品或库存商品缺数，无法判定增量落点"
    elif p > fc + 1:
        out["verdict"] = (f"增量偏原料/在制：原材料+在产品 {p:+.2f}%，高于库存商品 {fc:+.2f}%"
                          f"（对应投料/备产先行）")
    elif fc > p + 1:
        out["verdict"] = (f"增量偏成品：库存商品 {fc:+.2f}%，高于原材料+在产品 {p:+.2f}%"
                          f"（对应产品已完工待售）")
    else:
        out["verdict"] = f"两端同步：原材料+在产品 {p:+.2f}% ≈ 库存商品 {fc:+.2f}%"
    # 发出商品 = 已发出但未确认收入，口径独立，不并入上面两端
    ship = items.get("发出商品") or {}
    if ship.get("book_end") and ship.get("book_beg"):
        out["shipped_chg_pct"] = round((ship["book_end"] / ship["book_beg"] - 1) * 100, 2)
        out["shipped_end_yi"] = round(ship["book_end"] / 1e8, 2)
        out["verdict"] += (f"；另「发出商品」{out['shipped_chg_pct']:+.2f}%"
                           f"（{out['shipped_end_yi']} 亿，已发出未确认收入）")
    prov = tot.get("prov_end")
    if prov is not None and book_end:
        out["provision_ratio_pct"] = round(prov / book_end * 100, 2)
    return out


CANDS = [(1.0, "元"), (1e3, "千元"), (1e4, "万元"), (1e6, "百万元")]


def load_bs_inventory(code: str, report_date: str) -> float | None:
    """读 04-meta/quarters 里的资产负债表存货（账面价值，亿元），用于校准 PDF 单位。"""
    p = INV / "04-meta" / "quarters" / f"{code}-cumulative.csv"
    if not p.exists():
        return None
    with p.open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r.get("code") == code and r.get("report_date") == report_date:
                try:
                    return float(r["inventory_yi"])
                except (TypeError, ValueError):
                    return None
    return None


def calibrate_unit(code: str, report_date: str, net_end_raw: float | None,
                   declared_mult: float, declared_unit: str) -> tuple[float, str]:
    """用「资产负债表存货」反推 PDF 单位。

    为什么不能只信表头：比亚迪半年报的存货分类表**不写单位**（单位声明在附注开篇），
    按「元」处理会得到 1.95 亿（实为 1950 亿，差 1000 倍）。
    与独立的资产负债表数值对齐，比猜表头可靠——差额 > 10% 就明确报"校准失败"而不硬套。
    """
    bs = load_bs_inventory(code, report_date)
    if not bs or not net_end_raw:
        return declared_mult, f"{declared_unit}（未校准：缺资产负债表存货可比）"
    target = bs * 1e8 / net_end_raw
    best = min(CANDS, key=lambda x: abs(math.log(target / x[0])))
    ratio = target / best[0]
    if 0.9 <= ratio <= 1.1:
        return best[0], f"{best[1]}（与资产负债表存货校准，偏差 {abs(ratio - 1) * 100:.2f}%）"
    return declared_mult, (f"{declared_unit}（⚠️ 校准失败：隐含系数 {target:.4g}，"
                           f"与最近候选 {best[1]} 差 {abs(ratio - 1) * 100:.1f}%，请人工核对）")


def build(code: str, periods: int, keep_pdf: bool) -> tuple[dict, list[dict]]:
    oid = org_id(code)
    if not oid:
        raise RuntimeError(f"巨潮未查到 {code} 的 orgId")
    reports = period_reports(code, oid, periods)
    if not reports:
        raise RuntimeError(f"{code} 未匹配到年报/半年报标题")

    rows, parsed, notes_all = [], [], {}
    for rep in reports:
        keep = (PDF_DIR / f"{code}-{rep['report_date']}.pdf") if keep_pdf else None
        try:
            text, page_no, total = extract_pdf(rep["url"], keep)
        except Exception as e:
            notes_all[rep["report_date"]] = [f"PDF 解析失败：{e}"]
            continue
        items, notes, mult, unit = parse_table(text)
        if not items:
            notes_all[rep["report_date"]] = notes
            continue
        net_raw = (items.get("合计") or {}).get("net_end")
        mult, unit_note = calibrate_unit(code, rep["report_date"], net_raw, mult, unit)
        if mult != 1.0:
            for v in items.values():
                for k in list(v):
                    v[k] = v[k] * mult if v[k] is not None else None
        notes = [f"单位：{unit_note}"] + notes
        # 分项加总校验：只有合计对得上资产负债表还不够，须验证每行没串列
        parts = sum(v["book_end"] for k, v in items.items()
                    if k != "合计" and v.get("book_end") is not None)
        tot_book = (items.get("合计") or {}).get("book_end")
        if tot_book:
            gap = parts - tot_book
            pct = abs(gap) / tot_book * 100
            if pct <= 0.1:
                notes.append(f"分项加总 {parts / 1e8:.2f} 亿 ≈ 合计 {tot_book / 1e8:.2f} 亿"
                             f"（差 {gap / 1e8:+.2f} 亿，四舍五入内）")
            else:
                notes.append(f"⚠️ 分项加总 {parts / 1e8:.2f} 亿 ≠ 合计 {tot_book / 1e8:.2f} 亿"
                             f"（差 {pct:.2f}%），疑有行串列，请人工核对 PDF")
        notes_all[rep["report_date"]] = notes
        tot = (items.get("合计") or {}).get("book_end")
        for name, v in items.items():
            if name == "合计_":
                continue
            rows.append({
                "code": code, "report_date": rep["report_date"], "report_title": rep["title"],
                "item": "合计" if name == "合计" else name,
                "book_end_yi": round(v["book_end"] / 1e8, 2) if v.get("book_end") is not None else None,
                "provision_end_yi": round(v["prov_end"] / 1e8, 2) if v.get("prov_end") is not None else None,
                "net_end_yi": round(v["net_end"] / 1e8, 2) if v.get("net_end") is not None else None,
                "book_begin_yi": round(v["book_beg"] / 1e8, 2) if v.get("book_beg") is not None else None,
                "share_pct": (round(v["book_end"] / tot * 100, 2)
                              if (tot and v.get("book_end") is not None and name != "合计") else None),
                "provision_ratio_pct": (round(v["prov_end"] / v["book_end"] * 100, 2)
                                        if (v.get("prov_end") is not None and v.get("book_end")) else None),
                "change_vs_begin_pct": (round((v["book_end"] / v["book_beg"] - 1) * 100, 2)
                                        if (v.get("book_end") and v.get("book_beg")) else None),
                "source_page": page_no, "source_url": rep["url"], "unit_basis": unit_note,
            })
        parsed.append({"report_date": rep["report_date"], "title": rep["title"],
                       "page": page_no, "pdf_pages": total, "url": rep["url"],
                       "unit_basis": unit_note, "judgement": judge(items)})

    parsed.sort(key=lambda x: x["report_date"], reverse=True)
    data = {
        "code": code, "name": KNOWN.get(code, code),
        "built_at": datetime.now(CST).isoformat(timespec="seconds"),
        "source": "巨潮资讯 cninfo 定期报告 PDF（一手），pypdf 提取存货附注分类表",
        "latest": parsed[0] if parsed else None,
        "periods": parsed,
        "parse_notes": notes_all,
        "caveats": [
            "口径为『账面余额』（未扣跌价准备）；资产负债表存货为『账面价值』，两者差跌价准备",
            "PDF 为人工排版的表格，数字跨行断开已复原；若某行数字个数异常该行不入库（见 parse_notes）",
            "半年报一般只披露期末/期初两列，与年报口径一致，可跨期比",
            "只陈述结构与方向，不判断好坏（R1）",
        ],
    }
    return data, rows


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("code", nargs="?", default="002241")
    ap.add_argument("--all", action="store_true", help="三只都跑")
    ap.add_argument("--periods", type=int, default=3, help="取最近 N 期定期报告（默认 3）")
    ap.add_argument("--keep-pdf", action="store_true", help="保留 PDF 原件到 04-meta/inventory/_pdf/")
    args = ap.parse_args()

    codes = list(KNOWN) if args.all else [args.code]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest = {}
    man_p = OUT_DIR / "_fetch_manifest.json"
    if man_p.exists():
        try:
            manifest = json.loads(man_p.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            manifest = {}

    for code in codes:
        print(f"[{code} {KNOWN.get(code, code)}] 存货结构（一手 PDF 附注）")
        try:
            d, rows = build(code, args.periods, args.keep_pdf)
        except Exception as e:
            print(f"  ❌ {e}")
            continue
        write_csv(OUT_DIR / f"{code}-inventory-structure.csv", rows)
        (OUT_DIR / f"{code}-inventory.json").write_text(
            json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")

        print(f"  期数 {len(d['periods'])}，最新 {d['latest']['report_date'] if d['latest'] else '—'}")
        if d.get("latest"):
            j = d["latest"]["judgement"]
            print(f"  最新：存货账面余额 {j['total_book_end_yi']} 亿（年初 {j['total_book_beg_yi']} 亿）"
                  f" / 跌价计提 {j.get('provision_ratio_pct')}%")
            print(f"  判定：{j['verdict']}")
            for k, v in d["parse_notes"].items():
                if v:
                    print(f"  ℹ️ {k} 解析提示 {len(v)} 条：{v[0]}")

        manifest[code] = {
            "name": d["name"], "periods": [p["report_date"] for p in d["periods"]],
            "built_at": d["built_at"],
            "source": "cninfo 定期报告 PDF + pypdf",
            "files": [f"{code}-inventory-structure.csv", f"{code}-inventory.json"],
        }
    man_p.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
