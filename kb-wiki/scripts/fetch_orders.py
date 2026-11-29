#!/usr/bin/env python3
"""订单可见度（可自动量化的部分）：分产品线营收/毛利趋势 + 经营评述原文 + 前瞻代理指标。

为什么只做这些（而不是"出货量/产能/客户占比"三件套）：
  - 歌尔**不披露**分产品出货量，AI 眼镜出货量只有 IDC/Canalys 等第三方口径 → 非一手，不可自动化
  - 产能表（载板/封测投产）与前五大客户占比只在年报 PDF 正文里，属 05-resources 只读区
    （AGENTS.md：人类写、AI 只读）→ 本脚本**不落原件**，只把缺口写进 `gaps` 交人工投喂
  - 能自动拿到且可复现的一手口径只有两类：
      1) 财报「主营构成」（分产品/分地区/分行业 营收、成本、毛利率）—— 一手财报数据
      2) 财报「经营评述」（BUSINESS_REVIEW）—— 公司自述原文，含出货量/供需的定性描述
    再加一类可算的先行指标：合同负债（预收）、存货、应收账款 —— 订单/备货/回款的会计投影

守 R3：每个数值带单位（亿元 CNY / %）、带报告期、带来源与抓取时点。
守 R5：只登记已发生事实，不预测出货、不给目标价/评级。

用法：
  python3 scripts/fetch_orders.py 002241
  python3 scripts/fetch_orders.py 002241 --lines 智能硬件,智能声学整机,精密零组件

产出（04-meta/orders/，AI R/W 数据层）：
  - {code}-lines.csv    分产品线时序（长表，含同比）
  - {code}-orders.json  完整载荷：产品线 / 经营评述 / 前瞻代理 / 缺口清单 / 来源
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import sys
import urllib.parse
import urllib.request
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

from lib_sec import market as market_of

KB_ROOT = Path(__file__).resolve().parents[1]
INV = KB_ROOT / "wiki" / "06-invest"
SEG_DIR = INV / "04-meta" / "segments"
QTR_DIR = INV / "04-meta" / "quarters"
OUT_DIR = INV / "04-meta" / "orders"
CST = timezone(timedelta(hours=8))

F10_BA = "https://emweb.securities.eastmoney.com/PC_HSF10/BusinessAnalysis/PageAjax"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"

DEFAULT_LINES = ("智能硬件", "智能声学整机", "精密零组件")


def secid(code: str) -> str:
    """6 位代码 → 东财 secucode 前缀（SH600406 形式）。

    市场判定统一走 lib_sec：此前这里 `startswith(("6","9"))` 放在 BJ 判断之前，
    920xxx 会被 "9" 吃掉判成沪市，接口静默返回空。
    """
    return f"{market_of(code)}{code}"


def _get(url: str, timeout: int = 25) -> dict:
    """取 JSON，容忍 gzip 响应。

    2026-11-29 实测：F10 PageAjax 开始无视「未声明 Accept-Encoding」直接回 gzip，
    `.decode("utf-8")` 报 `0x8b in position 1`（gzip 魔数）——不是接口挂了、也不是编码错，
    是压缩。故按响应头 + 魔数双判，两种情况都能解。
    """
    req = urllib.request.Request(url, headers={"User-Agent": UA,
                                               "Accept-Encoding": "gzip, deflate",
                                               "Referer": "https://emweb.securities.eastmoney.com/"})
    resp = urllib.request.urlopen(req, timeout=timeout)
    raw = resp.read()
    enc = (resp.headers.get("Content-Encoding") or "").lower()
    if raw[:2] == b"\x1f\x8b" or "gzip" in enc:
        raw = gzip.decompress(raw)
    elif raw[:2] == b"\x78\x9c" or "deflate" in enc:
        raw = zlib.decompress(raw)
    return json.loads(raw.decode("utf-8"))


def fetch_commentary(code: str) -> dict:
    """经营评述：公司自述原文（一手）。返回最新报告期一条。"""
    url = f"{F10_BA}?code={secid(code)}"
    d = _get(url)
    items = d.get("jyps") or []
    if not items:
        return {}
    t = items[0]
    return {
        "report_date": (t.get("REPORT_DATE") or "")[:10],
        "text": t.get("BUSINESS_REVIEW") or "",
        "chars": len(t.get("BUSINESS_REVIEW") or ""),
    }


def load_segments(code: str) -> list[dict]:
    """读已有分部数据（scripts/fetch_segments.py 产出），不重复抓。"""
    p = SEG_DIR / f"{code}-segments.csv"
    if not p.exists():
        return []
    with p.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def build_lines(rows: list[dict], lines: tuple[str, ...]) -> list[dict]:
    """把「按产品」维度整理成产品线时序，并算同报告期同比（同期比同期，非环比）。

    同比只在**同月日**的相邻两期间计算（H1 比 H1、年报比年报）：
    分部数据只有半年/年度频率，跨报告期（如 H1 比上一期年报）相比无意义。
    """
    prod = [r for r in rows if r["dim"] == "按产品" and r["item"] in lines]
    by_date: dict[str, dict[str, dict]] = {}
    for r in prod:
        by_date.setdefault(r["date"], {})[r["item"]] = {
            "revenue_yi": float(r["revenue_yi"] or 0),
            "ratio_pct": float(r["revenue_ratio_pct"]) if r["revenue_ratio_pct"] else None,
            "gross_margin_pct": float(r["gross_margin_pct"]) if r["gross_margin_pct"] else None,
        }

    out: list[dict] = []
    for date in sorted(by_date):
        mmdd = date[5:]
        prevs = sorted([d for d in by_date if d[5:] == mmdd and d < date])
        prev_date = prevs[-1] if prevs else None
        for item, v in by_date[date].items():
            yoy = None
            gm_delta = None
            if prev_date:
                pv = by_date[prev_date].get(item, {})
                if pv.get("revenue_yi"):
                    yoy = round((v["revenue_yi"] / pv["revenue_yi"] - 1) * 100, 2)
                if pv.get("gross_margin_pct") is not None and v["gross_margin_pct"] is not None:
                    gm_delta = round(v["gross_margin_pct"] - pv["gross_margin_pct"], 2)
            out.append({
                "report_date": date, "line": item,
                "revenue_yi": round(v["revenue_yi"], 2),
                "ratio_pct": v["ratio_pct"], "gross_margin_pct": v["gross_margin_pct"],
                "revenue_yoy_pct": yoy, "gross_margin_delta_pct": gm_delta,
                "yoy_base_date": prev_date,
            })
    return out


def load_forward(code: str) -> dict:
    """订单前瞻代理：合同负债（预收）、存货、应收 —— 从累计季报取最新两期。"""
    p = QTR_DIR / f"{code}-cumulative.csv"
    if not p.exists():
        return {}
    with p.open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        return {}

    def fnum(r, k):
        v = r.get(k)
        try:
            return float(v) if v not in (None, "") else None
        except ValueError:
            return None

    latest = rows[-1]
    mmdd = latest["report_date"][5:]
    prev = None
    for r in reversed(rows[:-1]):
        if r["report_date"][5:] == mmdd:
            prev = r
            break
    keys = {
        "contract_liab_yi": "合同负债（预收/在手订单的会计投影）",
        "inventory_yi": "存货（备货节奏）",
        "receivable_yi": "应收账款（出货与回款）",
        "cip_yi": "在建工程（产能投放进度）",
        "revenue_yi": "营业收入（同期参照）",
    }
    out = {"report_date": latest["report_date"], "report_type": latest.get("report_type"),
           "prev_date": prev["report_date"] if prev else None, "items": {}}
    for k, desc in keys.items():
        cur, pv = fnum(latest, k), (fnum(prev, k) if prev else None)
        out["items"][k] = {
            "label": desc, "value_yi": cur,
            "yoy_pct": (round((cur / pv - 1) * 100, 2) if cur is not None and pv else None),
        }
    return out


def load_inventory_days(code: str) -> list[dict]:
    """存货周转天数（近似）= 期末存货 / 单季营业成本 × 91。

    为什么要算：存货同比 +38% 有两种完全相反的解释 ——
      a) 主动备货（对应已签合同负债，是订单可见度的正向信号）
      b) 存储芯片涨价导致的存货**金额**被动膨胀 / 需求转弱导致积压（负向）
    区分判据就是周转天数：若金额涨而周转天数同步大幅拉长，偏向 b；若金额涨但周转天数平稳，偏向 a。
    营业成本用「单季营收 ×（1 − 单季毛利率）」反推，毛利率取 quarters/single-quarter.csv。
    口径限制：算的是**期末快照**天数，不是平均存货口径（无逐季期初数据），故为近似值。
    """
    sp = QTR_DIR / f"{code}-single-quarter.csv"
    cp = QTR_DIR / f"{code}-cumulative.csv"
    if not (sp.exists() and cp.exists()):
        return []
    sg = {r["quarter"]: r for r in csv.DictReader(sp.open(encoding="utf-8-sig"))}
    inv = {}
    for r in csv.DictReader(cp.open(encoding="utf-8-sig")):
        inv[r["report_date"]] = r.get("inventory_yi")

    out = []
    for q, r in sorted(sg.items()):
        y, qq = q[:4], q[4:]
        if qq not in ("Q1", "Q2", "Q3", "Q4"):
            continue
        end_mmdd = {"Q1": "03-31", "Q2": "06-30", "Q3": "09-30", "Q4": "12-31"}[qq]
        inv_val = inv.get(f"{y}-{end_mmdd}")
        try:
            rev = float(r["revenue_yi"])
            gm = float(r["gross_margin_pct"])
            iv = float(inv_val) if inv_val else None
        except (TypeError, ValueError):
            continue
        if iv is None or rev <= 0:
            continue
        cost = rev * (1 - gm / 100)
        out.append({
            "quarter": q, "report_date": f"{y}-{end_mmdd}",
            "inventory_yi": round(iv, 2), "revenue_yi": round(rev, 2),
            "gross_margin_pct": gm, "est_cost_yi": round(cost, 2),
            "inventory_days": round(iv / cost * 91, 1) if cost > 0 else None,
        })
    return out


def build_inv_cover(code: str, inv_days: list[dict]) -> list[dict]:
    """存货 / 合同负债 比值（按期）—— 判断「备货是不是为已到手的订单而备」。

    读法：存货是垫在预收上的杠杆。
      - 比值**下降**（存货增速 < 预收增速）→ 备货有预收支撑，偏向订单驱动
      - 比值**上升** → 备货跑在订单前面，或存货被动膨胀（涨价/滞销）
    ⚠️ 这条常与「存货周转天数」打架：周转天数拉长偏负、比值下降偏正 ——
    两者同时出现即**混合情形**，页内必须并列写，不能只挑支持自己结论的那一条。
    """
    if not inv_days:
        return []
    p = QTR_DIR / f"{code}-cumulative.csv"
    if not p.exists():
        return []
    cl = {r["report_date"]: r.get("contract_liab_yi")
          for r in csv.DictReader(p.open(encoding="utf-8-sig"))}
    out = []
    for r in inv_days:
        raw = cl.get(r["report_date"])
        try:
            clv = float(raw) if raw else None
        except (TypeError, ValueError):
            clv = None
        if not clv:
            continue
        out.append({
            "quarter": r["quarter"], "report_date": r["report_date"],
            "inventory_yi": r["inventory_yi"], "contract_liab_yi": round(clv, 2),
            "cover_x": round(r["inventory_yi"] / clv, 2),
        })
    return out


def build_gaps(code: str) -> list[dict]:
    """显式登记**本脚本拿不到**的订单类数据，交人工投喂一手资料。

    不装作已覆盖：缺口比数据更重要（避免"看着很全"的错觉）。
    status=closed 的条目表示已由其它脚本闭环，保留记录以说明「曾判不可得、后被推翻」的路径。
    """
    return [
        {
            "item": "分产品出货量 / 销量（实物量：吨 / 台 / 片 / 颗）",
            "why_missing": "多数定期报告只披露分产品**金额**（主营构成），不披露实物销量；"
                           "少数行业（水泥/钢铁/化工部分品种）会在经营情况讨论里给产销量，需逐份正文核对",
            "needed_source": "行业第三方追踪（IDC / Canalys / 高工 / 卓创等，多为付费）——二手，引用须标推测",
            "one_hand": False,
            "status": "open",
        },
        {
            "item": "前五名客户销售额及占年度销售总额比例",
            "why_missing": "只在年报 PDF 正文「主要销售客户」小节披露，无结构化接口；半年报不披露",
            "needed_source": "已闭环 → `scripts/fetch_customer_conc.py`（巨潮年报 PDF + pypdf 解析）",
            "one_hand": True,
            "status": "closed",
        },
        {
            "item": "产能表（设计产能 / 达产时间 / 产量）",
            "why_missing": "「设计产能 / 达产」不是强制披露项，年报多数只**定性**描述产能方向；"
                           "是否给出数字取决于公司与行业（重资产化工/面板给得多，代工/组装给得少），"
                           "需逐份年报正文核对，本脚本不做全文判定",
            "needed_source": "无一手数字可投喂；若需量化只能取第三方产线调研（二手，须标推测）",
            "one_hand": False,
            "status": "open",
        },
        {
            "item": "在手订单/框架协议金额",
            "why_missing": "绝大多数公司不逐笔公告订单金额（只有客户定点、中标、框架协议个别会公告），"
                           "财报正文通常只给合同负债这一会计投影",
            "needed_source": "交易所公告「日常经营重大合同」类，需逐份检索",
            "one_hand": True,
            "status": "open",
        },
    ]


def emit_markdown(payload: dict) -> str:
    """生成 ORDERS 标记区段的 markdown（数据表 + 缺口），供 --page 程序化写入。

    只写**数据与口径**，不写强弱判断 —— 判断属人工层，放标记区外，
    避免脚本重跑覆盖掉人的结论。
    """
    lines = [
        "<!-- ORDERS:BEGIN 由 scripts/fetch_orders.py 生成，勿手改 -->",
        "",
        f"> 数据：主营构成 + 定期报告经营评述（公司自述原文）+ 会计科目前瞻代理。"
        f"财报期 {payload['forward_proxies'].get('report_date', '-')}，"
        f"产品线期 {max((r['report_date'] for r in payload['product_lines']), default='-')}。",
        "> **口径边界**：分产品出货量、前五大客户占比、产能表、在手订单**不在本节**（见文末缺口），"
        "脚本不代办，也不拿二手研报充数。",
        "",
    ]

    pl = payload["product_lines"]
    latest = max((r["report_date"] for r in pl), default="-")
    rows = [r for r in pl if r["report_date"] == latest]
    if rows:
        lines += [
            f"### 一、分产品线：收入 / 占比 / 毛利率（{latest}，同期比同期）",
            "",
            "| 产品线 | 营收（亿元） | 收入占比 | 毛利率 | 营收同比 | 毛利率变动 | 同比基期 |",
            "|--------|------------:|--------:|-------:|--------:|----------:|---------|",
        ]
        tot_rev = sum(r["revenue_yi"] for r in rows)
        for r in sorted(rows, key=lambda x: -x["revenue_yi"]):
            yoy = f"{r['revenue_yoy_pct']:+.2f}%" if r["revenue_yoy_pct"] is not None else "—"
            gd = f"{r['gross_margin_delta_pct']:+.2f} pct" if r["gross_margin_delta_pct"] is not None else "—"
            gm = f"{r['gross_margin_pct']:.2f}%" if r["gross_margin_pct"] is not None else "—"
            lines.append(
                f"| {r['line']} | {r['revenue_yi']:.2f} | {r['ratio_pct']:.2f}% | {gm} | {yoy} | {gd} | "
                f"{r['yoy_base_date'] or '—'} |")
        lines.append(f"| **合计（上述产品线）** | **{tot_rev:.2f}** | — | — | — | — | — |")
        lines += ["",
                  f"> 合计 {tot_rev:.2f} 亿元**不含「其他（补充）」业务**，故小于同期营业收入；"
                  f"两者差额即其他业务收入，勿把本表合计当总营收引用。"]

    fp = payload.get("forward_proxies") or {}
    if fp.get("items"):
        lines += [
            "",
            f"### 二、会计前瞻代理（{fp['report_date']} vs {fp['prev_date']}）",
            "",
            "| 科目 | 数值（亿元） | 同比 | 它投影的是什么 |",
            "|------|------------:|-----:|----------------|",
        ]
        for k, v in fp["items"].items():
            if v["value_yi"] is None:
                continue
            yoy = f"{v['yoy_pct']:+.2f}%" if v["yoy_pct"] is not None else "—"
            lines.append(f"| {v['label'].split('（')[0]} | {v['value_yi']:.2f} | {yoy} | "
                         f"{v['label'].split('（')[1].rstrip('）') if '（' in v['label'] else '—'} |")

    iv = payload.get("inventory_days") or []
    if iv:
        cover = {r["quarter"]: r for r in (payload.get("inventory_cover") or [])}
        lines += [
            "",
            "### 三、存货：周转天数（是否积压） × 存货/预收（是否为订单而备）",
            "",
            "两个指标方向**经常打架**，必须并列看：周转天数拉长偏负（积压/成本推动），"
            "存货/合同负债下降偏正（备货有预收支撑）。同时出现即混合情形，不许只挑一条。",
            "",
            "| 季度 | 存货（亿元） | 单季营收（亿元） | 单季毛利率 | 存货周转天数 | 合同负债（亿元） | 存货/合同负债 |",
            "|------|------------:|----------------:|----------:|-----------:|---------------:|-------------:|",
        ]
        for r in iv[-6:]:
            c = cover.get(r["quarter"], {})
            cl = f"{c['contract_liab_yi']:.2f}" if c else "—"
            cov = f"{c['cover_x']:.2f}x" if c else "—"
            lines.append(f"| {r['quarter']} | {r['inventory_yi']:.2f} | {r['revenue_yi']:.2f} | "
                         f"{r['gross_margin_pct']:.2f}% | {r['inventory_days']:.1f} | {cl} | {cov} |")
        lines.append("")
        lines.append("> 近似口径：周转天数 = 期末存货 / 单季营业成本 × 91（营业成本由「单季营收 ×（1 − 单季毛利率）」"
                     "反推，期末快照非平均口径）；存货/合同负债 = 期末存货 ÷ 期末合同负债，单位「倍」。")

    gaps = payload.get("gaps") or []
    if gaps:
        lines += [
            "",
            "### 四、数据缺口（一手可得性逐项核对）",
            "",
            "| 缺口项 | 为何拿不到 | 需要的源 | 一手 | 状态 |",
            "|--------|-----------|---------|:----:|:----:|",
        ]
        for g in gaps:
            st = "✅ 已闭环" if g.get("status") == "closed" else "❌ 仍缺"
            lines.append(f"| {g['item']} | {g['why_missing']} | {g['needed_source']} | "
                         f"{'是' if g['one_hand'] else '否（第三方）'} | {st} |")
        open_n = sum(1 for g in gaps if g.get("status") != "closed")
        lines += ["", f"> 仍缺 {open_n} 项，且都是**结构上拿不到的**（公司不披露 / 代工模式不公告），"
                      "不是「还没去抓」。任何「订单能见度高/低」的结论在补齐这几项前只有一半证据。"]

    lines += ["", f"<!-- ORDERS:END -->"]
    return "\n".join(lines)


def patch_page(page_path: Path, md: str, tag: str = "ORDERS") -> bool:
    if not page_path.exists():
        return False
    text = page_path.read_text(encoding="utf-8")
    begin, end = f"<!-- {tag}:BEGIN", f"<!-- {tag}:END -->"
    b, e = text.find(begin), text.find(end)
    if b == -1 or e == -1:
        return False
    text = text[:b] + md + text[e + len(end):]
    page_path.write_text(text, encoding="utf-8")
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("code", nargs="?", default="002241")
    ap.add_argument("--lines", default=",".join(DEFAULT_LINES),
                    help="产品线名称，逗号分隔（须与 segments 中「按产品」item 一致）")
    ap.add_argument("--page", help="可选：把数据表写入该页面的 ORDERS 标记区段")
    args = ap.parse_args()

    code = args.code
    lines = tuple(x.strip() for x in args.lines.split(",") if x.strip())
    now = datetime.now(CST).isoformat(timespec="seconds")

    seg_rows = load_segments(code)
    if not seg_rows:
        sys.exit(f"缺少分部数据：{SEG_DIR / f'{code}-segments.csv'}\n"
                 f"请先跑 python3 scripts/fetch_segments.py {code}")

    prod_lines = build_lines(seg_rows, lines)
    commentary = fetch_commentary(code)
    forward = load_forward(code)
    inv_days = load_inventory_days(code)
    inv_cover = build_inv_cover(code, inv_days)

    OUT_DIR.mkdir(parents=True, exist_ok=True)

    csv_path = OUT_DIR / f"{code}-lines.csv"
    with csv_path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["code", "report_date", "line", "revenue_yi", "ratio_pct",
                                          "gross_margin_pct", "revenue_yoy_pct",
                                          "gross_margin_delta_pct", "yoy_base_date"])
        w.writeheader()
        for r in prod_lines:
            w.writerow({"code": code, **r})

    payload = {
        "code": code, "built_at": now,
        "data_point": forward.get("report_date") or (commentary.get("report_date") or ""),
        "product_lines": prod_lines,
        "commentary": commentary,
        "forward_proxies": forward,
        "inventory_days": inv_days,
        "inventory_cover": inv_cover,
        "gaps": build_gaps(code),
        "methods": {
            "产品线": "来源 segments（东财 F10 主营构成 RPT_F10_FN_MAINOP），按「按产品」维度；"
                      "同比 = 同月日相邻两期相比（H1 比 H1 / 年报比年报），跨报告期不比",
            "经营评述": "来源东财 F10 BusinessAnalysis.jyps（公司定期报告原文自述），非二次加工",
            "前瞻代理": "来源 quarters/cumulative.csv（合同负债/存货/应收/在建工程），"
                        "同比 = 同月日相邻两期相比；这些是订单的会计投影，不等价于订单本身",
            "存货周转天数": "期末存货 / 单季营业成本 × 91（营业成本 = 单季营收 ×（1 − 单季毛利率）反推）；"
                            "期末快照口径，非平均存货口径，属近似值",
            "缺口": "出货量/客户占比/产能表/在手订单只能从公告原件抽取，脚本不代办",
        },
        "compliance": "R3 数值三件套齐备（数值+单位+期次+来源）；R5 只登记已发生经营事实，"
                      "不预测出货量、不给目标价与评级",
    }
    json_path = OUT_DIR / f"{code}-orders.json"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    latest_date = max((r["report_date"] for r in prod_lines), default="-")
    print(f"[{code}] 产品线 {len(lines)} 条 × {len({r['report_date'] for r in prod_lines})} 期"
          f"（最新 {latest_date}）")
    for r in [x for x in prod_lines if x["report_date"] == latest_date]:
        yoy = f"{r['revenue_yoy_pct']:+.2f}%" if r["revenue_yoy_pct"] is not None else "—"
        gd = f"{r['gross_margin_delta_pct']:+.2f}pct" if r["gross_margin_delta_pct"] is not None else "—"
        gm = f"{r['gross_margin_pct']:.2f}%" if r["gross_margin_pct"] is not None else "—"
        print(f"  {r['line']:10s} 营收 {r['revenue_yi']:>7.2f} 亿（{r['ratio_pct']:>5.2f}%）"
              f" 毛利率 {gm:>7s}（{gd}）  同比 {yoy}")
    if forward:
        print(f"\n前瞻代理（{forward['report_date']}，同比基期 {forward['prev_date']}）:")
        for k, v in forward["items"].items():
            if v["value_yi"] is None:
                continue
            yoy = f"{v['yoy_pct']:+.2f}%" if v["yoy_pct"] is not None else "—"
            print(f"  {v['label']:28s} {v['value_yi']:>9.2f} 亿  {yoy}")
    if commentary:
        print(f"\n经营评述 {commentary['report_date']}（{commentary['chars']} 字，已存原文）")
    if inv_days:
        print(f"\n存货周转天数（期末存货/单季营业成本×91，近似）:")
        for r in inv_days[-6:]:
            print(f"  {r['quarter']}  存货 {r['inventory_yi']:>7.2f} 亿 · 单季营收 {r['revenue_yi']:>7.2f} 亿 · "
                  f"毛利率 {r['gross_margin_pct']:>5.2f}% · 周转 {r['inventory_days']:>6.1f} 天")
    print(f"\n缺口 {len(payload['gaps'])} 项（需一手公告原件，脚本不代办）:")
    for g in payload["gaps"]:
        print(f"  - {g['item']}")
    print(f"\n完成 → {json_path}\n       {csv_path}")

    if args.page:
        if patch_page(Path(args.page), emit_markdown(payload)):
            print(f"已写入页面标记区段 [ORDERS] → {args.page}")
        else:
            print(f"⚠️ 页面未找到 [ORDERS] 标记，未写入 → {args.page}")


if __name__ == "__main__":
    main()
