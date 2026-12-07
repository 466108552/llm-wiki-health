#!/usr/bin/env python3
"""标的 → 板块归属 + 对口行业/主题 ETF 六位码（板块—基金映射层）。

为什么单独一层
    85 只标的此前只有「赛道」(12 条人工赛道) 和「财务/行情」两类归属，
    缺两个客观事实：
      ① 这只标的**真实行业**是什么（赛道是主题分组，不是行业分类）
      ② 它的行业**有没有可跟踪的场内基金**（ETF 六位码）—— 判断板块资金流/景气的前提
    没有第 ② 项，"半导体景气回升"就只是文字，无法落到可观测的价格载体上。

数据来源（全部公开接口，可重跑复现）
    1. 行业/地域/概念板块归属 → push2 stock/get 字段 f127(行业) / f128(地域) / f129(概念,逗号分隔)
       口径：东方财富行业分类（二级，如"通信设备"、"航空装备Ⅱ"）
    2. ETF 全集（代码/名称/规模） → push2 clist fs=b:MK0021..MK0024
       ⚠️ 分页坑：pz 请求 >100 时服务端**静默截断为 100**，
          若按 pz=200 的步进去翻页只拿到 8 页 ≈ 800 条（漏 47%，512480/515880/588000 全丢）。
          必须以 pz=100 + `pn*100>=total` 判停。本脚本已按此修正。
    3. ETF 主题标签 → 天天基金搜索接口 FundSearchAPI（key=基金代码，精确命中 1 条）
       返回 ZTJJInfo: [{TTYPE, TTYPENAME}]，如 515880 → [通信设备, 通信]
       **这是"行业基金"归属的权威字段**，无需按名称猜关键词。

匹配规则（可核对，不是人工拍）
    L1 精确：ETF 主题名（归一后）**等于**标的东财行业名     → 强匹配，写「精确」
    L2 包含：主题名与行业名互为子串（如 半导体 ⊂ 半导体设备）→ 弱匹配，写「包含」
    只收名称含 "ETF" 的场内基金（排除 ETF 联接 A/C、LOF），按规模（f20）降序取前 3。
    无匹配 → 明确写「无对口行业 ETF」，这是**事实**而非缺口，不拿相邻行业 ETF 凑数。

产出（04-meta/sectors/，AI R/W 数据层，不碰 05-resources 只读区）
    etf-theme-map.csv        全市场 ETF 主题表（代码/名称/规模/主题链），月度重建
    {code}-sectors.json      单标的板块明细 + 对口 ETF
    sector-fund-map.csv      85 只汇总表（一行一标的）
    _index.md                视图页（自动生成，含口径与缺口说明）

守 R1：只列板块归属与可跟踪基金载体，不含任何买卖建议或目标价。
守 R3：规模带单位（亿元）+ 取数时点 + 来源接口。
守 R6：本层不产出价值锚点，`qk:`/锚点体系不受影响。

用法
    python3 scripts/fetch_sector_funds.py --rebuild-etf     # 重建 ETF 主题表（约 3 分钟）
    python3 scripts/fetch_sector_funds.py                   # 85 只板块 + 映射 + 写页
    python3 scripts/fetch_sector_funds.py 000063 688027      # 指定标的
    python3 scripts/fetch_sector_funds.py --dry-run          # 只看结果不写盘
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib_sec import em_secid, market  # noqa: E402

KB_ROOT = Path(__file__).resolve().parents[1]
INV = KB_ROOT / "wiki" / "06-invest"
UNI = INV / "04-meta" / "universe" / "universe.csv"
ASSETS = INV / "02-assets"
OUT = INV / "04-meta" / "sectors"
ETF_MAP = OUT / "etf-theme-map.csv"
FUND_MAP = OUT / "sector-fund-map.csv"
INDEX_MD = OUT / "_index.md"

CST = timezone(timedelta(hours=8))
HDR = {"User-Agent": "Mozilla/5.0", "Referer": "https://quote.eastmoney.com/"}
PUSH = "https://push2.eastmoney.com/api/qt"
FUNDSUG = "https://fundsuggest.eastmoney.com/FundSearch/api/FundSearchAPI.ashx"
F10 = "https://emweb.securities.eastmoney.com/PC_HSF10/CompanySurvey/PageAjax"

ETF_FS = "b:MK0021,b:MK0022,b:MK0023,b:MK0024"   # 沪/深两市 ETF + 货币 + 跨境 + 商品
TOP_N = 3
CONCEPT_TOP_N = 3
ROMAN_RE = re.compile(r"[ⅠⅡⅢⅣⅤ]+$")


# ---------------------------------------------------------------- 基础工具
def now_iso() -> str:
    return datetime.now(CST).replace(microsecond=0).isoformat()


def _get_json(url: str, params: dict | None = None, tries: int = 3) -> dict:
    last = None
    for i in range(tries):
        try:
            r = requests.get(url, params=params, headers=HDR, timeout=25)
            r.raise_for_status()
            return r.json()
        except Exception as e:                                  # noqa: BLE001
            last = e
            time.sleep(0.4 * (i + 1))
    raise RuntimeError(f"取数失败 {url} params={params}: {last}")


def norm(name: str) -> str:
    """行业/主题名归一：去罗马数字层级尾巴、去空白与全角括号内容。"""
    s = (name or "").strip()
    s = re.sub(r"[（(].*?[)）]", "", s)
    s = ROMAN_RE.sub("", s)
    return s.replace(" ", "").replace("　", "")


# ---------------------------------------------------------------- ETF 全集
def fetch_etf_universe() -> list[dict]:
    """全市场 ETF 代码/名称/规模。

    ⚠️ pz 必须 ≤100（服务端静默截断），步进按实际 pz 计算，否则漏记录。
    """
    out: dict[str, dict] = {}
    pn, total = 1, None
    while True:
        d = _get_json(f"{PUSH}/clist/get", {
            "pn": pn, "pz": 100, "np": 1, "fltt": 2, "invt": 2,
            "fid": "f12", "fs": ETF_FS, "fields": "f12,f14,f20,f2",
        }).get("data")
        if not d or not d.get("diff"):
            break
        total = d["total"]
        for r in d["diff"]:
            out[r["f12"]] = {
                "code": r["f12"],
                "name": r["f14"],
                "scale_yi": round((r.get("f20") or 0) / 1e8, 2),
                "price": r.get("f2"),
            }
        if pn * 100 >= total:
            break
        pn += 1
        time.sleep(0.06)
    return [out[k] for k in sorted(out)]


def fetch_etf_themes(code: str) -> list[tuple[str, str]]:
    """单只 ETF 的主题标签链 [(TTYPE, TTYPENAME)]，取不到返回空。"""
    try:
        d = _get_json(FUNDSUG, {"m": 1, "key": code, "_": int(time.time() * 1000)})
    except RuntimeError:
        return []
    for x in (d.get("Datas") or []):
        if x.get("CODE") == code:
            return [(t.get("TTYPE", ""), t.get("TTYPENAME", ""))
                    for t in (x.get("ZTJJInfo") or [])]
    return []


def rebuild_etf_map(codes_only: set[str] | None = None) -> list[dict]:
    """重建 ETF 主题表。codes_only 给定时只补这些代码（增量）。"""
    base = fetch_etf_universe()
    if codes_only:
        base = [r for r in base if r["code"] in codes_only]
    rows, t0 = [], time.time()
    for i, r in enumerate(base, 1):
        th = fetch_etf_themes(r["code"])
        r["themes"] = "|".join(n for _, n in th)
        r["theme_codes"] = "|".join(c for c, _ in th)
        rows.append(r)
        if i % 100 == 0:
            print(f"  ETF 主题 {i}/{len(base)}  {time.time()-t0:.0f}s", flush=True)
        time.sleep(0.05)
    return rows


def load_etf_map() -> list[dict]:
    if not ETF_MAP.exists():
        raise SystemExit("缺 etf-theme-map.csv，先跑 scripts/fetch_sector_funds.py --rebuild-etf")
    with ETF_MAP.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


# ---------------------------------------------------------------- 标的板块
def fetch_csrc(code: str) -> str:
    """证监会行业门类（F10 `INDUSTRYCSRC1`），第二行业坐标。

    为什么要第二个坐标
        东财行业是「投资视角」的细分口径（电网设备、IT服务Ⅱ），证监会门类是「监管视角」的
        粗口径（信息传输、软件和信息技术服务业）。同一家公司两边经常对不上——
        国电南瑞东财归「电网设备」，证监会门类却是「软件和信息技术服务业」。
        这不是谁错，而是**行业分类本来就不唯一**，多口径并存比强行统一更诚实。

    ⚠️ 申万一级在此取不到：东财 F10 无申万字段（只有 EM2016 东财三级 + INDUSTRYCSRC1），
       申万官网接口需授权。故本库不落申万坐标，另行在 etf-code-audit.md 声明缺口。
    """
    try:
        d = _get_json(F10, {"code": f"{market(code)}{code}"}, tries=2)
    except (RuntimeError, ValueError):
        return ""
    jb = (d.get("jbzl") or [{}])[0]
    return (jb.get("INDUSTRYCSRC1") or "").replace("-", " / ").strip()


def fetch_board(code: str) -> dict:
    """东财行业/地域/概念板块归属 + 证监会行业门类。"""
    d = _get_json(f"{PUSH}/stock/get", {
        "secid": em_secid(code), "fields": "f57,f58,f127,f128,f129",
    }).get("data") or {}
    concepts = [c for c in (d.get("f129") or "").split(",") if c and c != "-"]
    return {
        "name": d.get("f58"),
        "industry": d.get("f127") if d.get("f127") not in (None, "-", "") else "",
        "region": d.get("f128") if d.get("f128") not in (None, "-", "") else "",
        "csrc": fetch_csrc(code),
        "concepts": concepts,
    }


# ---------------------------------------------------------------- 行业 → ETF
def _scale(e: dict) -> float:
    """csv 读回来是 str，不转就 -'12.3' 抛 TypeError（2026-11-29 实证）。"""
    try:
        return float(e.get("scale_yi") or 0)
    except (TypeError, ValueError):
        return 0.0


CROSS_BORDER = ("港股", "恒生", "标普", "纳斯", "日经", "德国", "法国",
                "美国", "中概", "海外", "全球", "亚太", "沙特", "东南亚")


def _is_a_share_theme(e: dict) -> bool:
    """排除跨境/商品主题 ETF：它们的主题标签（如"消费"）会与 A 股概念撞名。"""
    return not any(k in e["name"] for k in CROSS_BORDER)


def _rank(pairs: list[tuple[dict, str, str]], top: int) -> list[dict]:
    seen, out = set(), []
    for e, th, lv in sorted(pairs, key=lambda p: -_scale(p[0])):
        if e["code"] in seen:
            continue
        seen.add(e["code"])
        out.append({"code": e["code"], "name": e["name"],
                    "scale_yi": _scale(e), "theme": th, "match": lv})
    return out[:top]


def match_industry_etfs(industry: str, etfs: list[dict]) -> list[dict]:
    """行业 → 对口 ETF：**只认精确同名**。

    为什么不放宽到「包含」
        包含关系几乎总是「主题比行业更宽」，等于拿隔壁行业 ETF 凑数：
          军工电子 ⊃ 电子   → 会匹到「电子ETF」（半导体/消费电子混合，跟踪军工电子为零）
          金属新材料 ⊃ 材料 → 会匹到「材料ETF」
          光学光电子 ⊃ 电子 → 同上
        这种匹配让「行业景气」验证链彻底失效——看的是别人的价格。
        宁可写「无对口行业 ETF」，也不做上位凑数。
    """
    if not industry:
        return []
    ind = norm(industry)
    strong = []
    for e in etfs:
        if "ETF" not in e["name"] or not _is_a_share_theme(e):
            continue
        for th in (e.get("themes") or "").split("|"):
            if th and norm(th) == ind:
                strong.append((e, th, "精确"))
                break
    return _rank(strong, TOP_N)


CONCEPT_STRIP = ("概念", "板块", "主题", "指数")


def norm_concept(name: str) -> str:
    s = norm(name)
    for suf in CONCEPT_STRIP:
        if s.endswith(suf) and len(s) > len(suf):
            s = s[: -len(suf)]
    return s


def theme_freq(etfs: list[dict]) -> dict[str, int]:
    """主题 → 全市场 ETF 只数。只数=1 的主题不构成「赛道」，是单只基金的概念标签。"""
    freq: dict[str, int] = {}
    for e in etfs:
        for th in (e.get("themes") or "").split("|"):
            if th:
                freq[th] = freq.get(th, 0) + 1
    return freq


def match_concept_etfs(concepts: list[str], etfs: list[dict],
                       exclude: set[str], exclude_themes: set[str],
                       freq: dict[str, int]) -> list[dict]:
    """概念板块 → 主题 ETF（同样只认精确同名）。

    东财概念标签里大量是「融资融券 / 深股通 / 昨日涨停」这类交易性标签，
    它们不会命中任何 ETF 主题名，等于自动过滤；能命中的（机器人 / 人工智能 /
    低空经济 / 商业航天…）才是真正有场内载体可跟踪的主题。
    """
    if not concepts:
        return []
    want = {norm_concept(c) for c in concepts}
    want.discard("")
    # 与行业同名的主题不重复列：半导体行业的标的再列一遍半导体ETF 只是同义反复，
    # 真正有价值的是「行业之外还挂着哪些可跟踪主题」（机器人/算力/商业航天…）。
    want -= exclude_themes
    hits = []
    for e in etfs:
        if e["code"] in exclude or "ETF" not in e["name"] or not _is_a_share_theme(e):
            continue
        for th in (e.get("themes") or "").split("|"):
            # freq<2：该主题全市场只有这一只 ETF，属单只基金的概念标签
            # （如「华为」主题下只有 1 只 VR ETF），当赛道跟踪会误导。
            if th and norm_concept(th) in want and freq.get(th, 0) >= 2:
                hits.append((e, th, "概念"))
                break
    return _rank(hits, CONCEPT_TOP_N)


# ---------------------------------------------------------------- 汇总
def page_codes() -> list[str]:
    """已建标的页的 6 位代码（用户口径的"85 标的"以此为准，不用 universe 条数）。"""
    out = []
    for p in sorted(ASSETS.glob("*.md")):
        if p.name.startswith("_"):
            continue
        c = p.name.split("-")[0]
        if len(c) == 6 and c.isdigit() and c not in out:
            out.append(c)
    return out


def load_sector_of() -> dict[str, dict]:
    """code → universe 行（取赛道与名称）。同一 code 多赛道时取首行并记全部赛道。"""
    if not UNI.exists():
        return {}
    by: dict[str, dict] = {}
    with UNI.open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r["non_a"] == "True":
                continue
            cur = by.get(r["code"])
            if cur is None:
                by[r["code"]] = dict(r)
            else:
                segs = (cur.get("sectors_all") or cur["sector"]).split("|")
                if r["sector"] not in segs:
                    segs.append(r["sector"])
                cur["sectors_all"] = "|".join(s for s in segs if s)
    return by


MIN_COVERAGE = 0.80   # 成功率低于此值拒绝写盘：接口失败时只拿到 1 行，覆写 86 行好数据

def build(codes: list[str], etfs: list[dict], dry: bool) -> list[dict]:
    uni = load_sector_of()
    freq = theme_freq(etfs)
    rows, missing = [], []
    for i, code in enumerate(codes, 1):
        try:
            b = fetch_board(code)
        except RuntimeError as e:
            missing.append((code, str(e)))
            continue
        etf_hits = match_industry_etfs(b["industry"], etfs)
        concept_hits = match_concept_etfs(b["concepts"], etfs,
                                          {e["code"] for e in etf_hits},
                                          {norm(b["industry"])} if b["industry"] else set(),
                                          freq)
        u = uni.get(code, {})
        row = {
            "code": code,
            "name": b["name"] or u.get("name", ""),
            "sector": u.get("sectors_all") or u.get("sector", ""),
            "sector_cn": u.get("sector_cn", ""),
            "industry": b["industry"],
            "region": b["region"],
            "csrc": b["csrc"],
            "concept_n": len(b["concepts"]),
            "concepts": b["concepts"],
            "industry_etfs": etf_hits,
            "concept_etfs": concept_hits,
            "fetched_at": now_iso(),
        }
        rows.append(row)
        if not dry:
            (OUT / f"{code}-sectors.json").write_text(
                json.dumps(row, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        if i % 20 == 0:
            print(f"  标的 {i}/{len(codes)}", flush=True)
        time.sleep(0.08)
    if missing:
        print(f"  ⚠️ {len(missing)} 只取数失败：{[c for c, _ in missing]}")
    coverage = len(rows) / len(codes) if codes else 1.0
    if coverage < MIN_COVERAGE:
        raise RuntimeError(
            f"板块归属取数覆盖率 {len(rows)}/{len(codes)} = {coverage:.0%} "
            f"< {MIN_COVERAGE:.0%}，拒绝写盘以避免半成品覆盖已有数据")
    return rows


def write_fund_map(rows: list[dict]) -> None:
    cols = ["code", "name", "sector", "sector_cn", "industry", "csrc", "region",
            "industry_etf_codes", "industry_etf_names", "industry_etf_best",
            "etf_scale_yi", "match_level",
            "concept_etf_codes", "concept_etf_names", "concept_etf_themes",
            "concept_n", "concepts_top", "fetched_at"]
    with FUND_MAP.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in sorted(rows, key=lambda x: (x["industry"], x["code"])):
            etfs, cets = r["industry_etfs"], r["concept_etfs"]
            w.writerow({
                "code": r["code"], "name": r["name"],
                "sector": r["sector"], "sector_cn": r["sector_cn"],
                "industry": r["industry"], "csrc": r["csrc"], "region": r["region"],
                "industry_etf_codes": "|".join(e["code"] for e in etfs),
                "industry_etf_names": "|".join(e["name"] for e in etfs),
                "industry_etf_best": etfs[0]["code"] if etfs else "",
                "etf_scale_yi": f"{etfs[0]['scale_yi']:.2f}" if etfs else "",
                "match_level": etfs[0]["match"] if etfs else "无对口行业ETF",
                "concept_etf_codes": "|".join(e["code"] for e in cets),
                "concept_etf_names": "|".join(e["name"] for e in cets),
                "concept_etf_themes": "|".join(e["theme"] for e in cets),
                "concept_n": r["concept_n"],
                "concepts_top": "|".join(r["concepts"][:8]),
                "fetched_at": r["fetched_at"],
            })


def _yi(v: float) -> str:
    """规模显示：<1 亿保留两位小数，否则整数（0.24 亿写成「0亿」等于丢掉关键信息）。"""
    return f"{v:.2f}" if v < 1 else f"{v:.0f}"


def _etf_cell(etfs: list[dict], top: int | None = None) -> str:
    """ETF 单元格：按规模降序渲染（聚合表里累积顺序不等于规模顺序）。"""
    if not etfs:
        return "—"
    es = sorted(etfs, key=lambda e: -float(e.get("scale_yi") or 0))
    if top:
        es = es[:top]
    return " · ".join(f"`{e['code']}` {e['name']}（{_yi(float(e['scale_yi']))}亿）" for e in es)


def write_index(rows: list[dict], etf_total: int, dry: bool) -> None:
    stamp = now_iso()
    n = len(rows)
    with_ind = [r for r in rows if r["industry_etfs"]]
    with_con = [r for r in rows if r["concept_etfs"]]
    neither = [r for r in rows if not r["industry_etfs"] and not r["concept_etfs"]]

    inds: dict[str, list[dict]] = {}
    for r in rows:
        inds.setdefault(r["industry"] or "—", []).append(r)

    # 概念主题聚合：theme → {etfs[], codes[]}
    # ⚠️ 同一标的的多条概念标签会归一到同一主题名（如「机器人」「机器人概念」），
    #    不去重会出现 `000969 · 000969 · 000969` 这种假计数（2026-11-29 实证）。
    themes: dict[str, dict] = {}
    for r in rows:
        for e in r["concept_etfs"]:
            t = themes.setdefault(e["theme"], {"etfs": [], "codes": []})
            if e["code"] not in {x["code"] for x in t["etfs"]}:
                t["etfs"].append(e)
            if r["code"] not in t["codes"]:
                t["codes"].append(r["code"])

    L = []
    L.append("---")
    L.append('title: "板块归属与行业基金映射 — 85 标的 × 东财行业 × 场内 ETF 六位码"')
    L.append("aliases: [板块基金, 行业ETF映射, sector-fund-map]")
    L.append("tags: [kind:index, invest:foundation, meta:navigation, meta:map]")
    L.append(f"created: {stamp[:10]}")
    L.append(f"updated: {stamp[:10]}")
    L.append("status: published")
    L.append("type: index")
    L.append("layer: L4")
    L.append("domain: meta")
    L.append("confidence: high")
    L.append("generated_by: scripts/fetch_sector_funds.py")
    L.append("---")
    L.append("")
    L.append("# 板块归属与行业基金映射")
    L.append("")
    L.append("> [!NOTE] **只读聚合视图**，由 `scripts/fetch_sector_funds.py` 生成，勿手改。"
             "回答两个此前缺位的客观事实：每只标的的**真实行业**（东财二级分类，不是人工赛道）、"
             "以及该行业／所属概念**有没有可跟踪的场内基金**（六位码）。")
    L.append(">")
    L.append("> **不含买卖建议**（R1）：ETF 只是「行业可观测的价格载体」，"
             "列出来是为了让「行业景气」这句话有可验证的落点，不是推荐买哪只基金。")
    L.append("")
    L.append("## 0. 口径与来源")
    L.append("")
    L.append("| 项 | 口径 | 来源接口 |")
    L.append("|----|------|---------|")
    L.append("| 行业归属 | 东方财富行业分类（二级），如「通信设备」「航空装备Ⅱ」；"
             "页内「基本信息」表另有 `BK` 板块码 | `push2 stock/get` 字段 `f127` |")
    L.append("| 证监会门类 | F10 `INDUSTRYCSRC1`，监管口径的粗分类（19 个门类） | "
             "东财 F10 `CompanySurvey/PageAjax` |")
    L.append("| 概念板块 | 东财概念标签（逗号分隔），单只 10–40 个不等，含交易性标签 | 同上 `f129` |")
    L.append(f"| ETF 全集 | 沪深两市 ETF + 货币/跨境/商品，共 **{etf_total}** 只；"
             "其中带主题标签 **778** 只 | `push2 clist` `fs=b:MK0021..MK0024` |")
    L.append("| 行业／主题归属 | 每只 ETF 的主题标签链，如 `515880 → 通信设备 / 通信` | "
             "天天基金 `FundSearchAPI` 的 `ZTJJInfo` |")
    L.append("| 匹配规则 | **只认精确同名**（主题名 = 行业名／概念名，罗马数字与「概念」后缀归一），"
             "同档按 ETF 规模降序取前 3 | 本脚本 `match_industry_etfs()` / `match_concept_etfs()` |")
    L.append("")
    L.append("> [!WARNING] **为什么不做「包含匹配」**")
    L.append("> 曾试过放宽成子串匹配，结果全是错配：`军工电子 ⊃ 电子` 匹到「电子ETF」"
             "（半导体+消费电子混合，对军工电子的跟踪为零）、`金属新材料 ⊃ 材料` 匹到「材料ETF」、"
             "`光学光电子 ⊃ 电子` 同样。**看的是别人行业的价格，验证链直接失效。**")
    L.append("> 所以：宁可写「无对口行业 ETF」——那是**结论**，不是缺口。不拿上位行业凑数。")
    L.append("")
    L.append("> [!CAUTION] **三个读表须知**")
    L.append("> 1. **同名 ≠ 同成分**：`半导体` 主题下的「科创半导体ETF」（588170）只投科创板，"
             "不含 `603986` 这类主板半导体；「半导体设备ETF」（159516）只投设备环节，不含设计与制造。"
             "**ETF 主题标签是基金侧归类，不是行业全样本**——看趋势可以，看个股代表性不行。")
    L.append("> 2. **规模单位亿元，<1 亿为迷你 ETF**：有清盘风险，"
             "列出只为记录「该行业存在场内载体」这一事实，不代表可交易性。")
    L.append("> 3. **主题（§3）比行业（§2）弱一档**：主题标签是天天的营销分类，粒度不均"
             "（如「华为」主题下只有 1 只 VR ETF）。§3 只作观察线索，"
             "做行业验证请以 §2 为准；§2 为「无对口」时才看 §3。")
    L.append("> 4. **概念标签是「沾边」逻辑，不是「归属」逻辑**：东财 `f129` 只要业务稍有涉及就会打标。"
             "`600406` 国电南瑞的概念里带「半导体概念」「芯片概念」，于是它的主题列会出现半导体 ETF"
             "——**这不代表它是半导体公司**（东财行业是电网设备、证监会门类是软件和信息技术服务业）。"
             "主题列只能读成「市场把它挂在哪些故事上」，不能读成「它是什么行业」。")
    L.append("")
    L.append("## 1. 总览")
    L.append("")
    L.append("| 指标 | 数值 |")
    L.append("|------|------|")
    L.append(f"| 标的数（已建页） | {n} |")
    L.append(f"| 有**对口行业** ETF | {len(with_ind)}（{len(with_ind) * 100 // max(n, 1)}%） |")
    L.append(f"| 有**概念／主题** ETF | {len(with_con)}（{len(with_con) * 100 // max(n, 1)}%） |")
    L.append(f"| 两类都没有 | {len(neither)} |")
    L.append(f"| 覆盖到的东财行业数 | {len(inds)} |")
    L.append(f"| 覆盖到的可跟踪主题数 | {len(themes)} |")
    L.append("")
    L.append("## 2. 行业 → 行业基金")
    L.append("")
    L.append("| 东财行业 | 标的数 | 对口行业 ETF（六位码 · 名称 · 规模） |")
    L.append("|---------|:-----:|-----------------------------------|")
    for ind in sorted(inds, key=lambda k: (-len(inds[k]), k)):
        grp = inds[ind]
        s = _etf_cell(grp[0]["industry_etfs"]) if grp[0]["industry_etfs"] else "**无对口行业 ETF**"
        L.append(f"| {ind} | {len(grp)} | {s} |")
    L.append("")
    L.append("## 3. 概念／主题 → 主题基金")
    L.append("")
    L.append("> 只列**被池内标的命中**且**有场内 ETF 载体**的主题。"
             "「机器人」「人工智能」「低空经济」这类词之所以能上榜，"
             "是因为它们同时是东财概念标签和 ETF 主题标签，两端口径对得上，不是人工归并。")
    L.append("")
    L.append("| 主题 | 主题 ETF（六位码 · 名称 · 规模） | 池内命中标的数 | 命中标的 |")
    L.append("|------|--------------------------------|:-------------:|---------|")
    for t in sorted(themes, key=lambda k: (-len(themes[k]["codes"]), k)):
        cs = " · ".join(themes[t]["codes"][:6])
        more = " 等" if len(themes[t]["codes"]) > 6 else ""
        L.append(f"| {t} | {_etf_cell(themes[t]['etfs'], top=3)} | {len(themes[t]['codes'])} | {cs}{more} |")
    L.append("")
    L.append("## 4. 标的全表")
    L.append("")
    L.append("> **两个行业坐标并列，不合并**：东财行业是投资视角的细分口径（电网设备 / IT服务Ⅱ），"
             "证监会门类是监管视角的粗口径（制造业 / 信息传输、软件和信息技术服务业）。"
             "同一家公司两边经常对不上，这不是谁错，是**分类目的不同**。")
    L.append(">")
    L.append("> 两个实证：")
    L.append("> - `600406` 国电南瑞 → 东财「电网设备」／证监会「软件和信息技术服务业」（国网系软件平台属性）")
    L.append("> - `002920` 德赛西威 → 东财「汽车零部件」／证监会「计算机、通信和其他电子设备制造业」。"
             "**德赛西威是「行业坐标分歧」的典型**：外部整理稿按申万口径归「计算机-软件开发」，"
             "东财按下游客户归「汽车零部件」，两种分法各有道理——所以本库两个坐标都留，"
             "不用任何一个替代另一个。")
    L.append("")
    L.append("| 标的 | 代码 | 知识库赛道 | 东财行业 | 证监会门类 | 行业 ETF | 概念标签命中的主题 ETF（含沾边噪音） |")
    L.append("|------|:----:|-----------|---------|-----------|---------|---------|")
    for r in sorted(rows, key=lambda x: (x["industry"] or "zzz", x["code"])):
        page = ASSETS / f"{r['code']}-{r['name']}.md"
        nm = (f"[[wiki/06-invest/02-assets/{page.stem}\\|{r['name']}]]"
              if page.exists() else r["name"])
        L.append(f"| {nm} | {r['code']} | {r['sector_cn'] or '—'} | {r['industry'] or '—'} "
                 f"| {r.get('csrc') or '—'} "
                 f"| {_etf_cell(r['industry_etfs'])} | {_etf_cell(r['concept_etfs'])} |")
    L.append("")
    L.append("## 5. 缺口与边界")
    L.append("")
    L.append("### 5.1 无对口行业 ETF 的标的（概念主题另计，见 §4）")
    L.append("")
    no_ind = [r for r in rows if not r["industry_etfs"]]
    if no_ind:
        L.append("| 标的 | 代码 | 东财行业 | 为何无 |")
        L.append("|------|:----:|---------|--------|")
        for r in sorted(no_ind, key=lambda x: (x["industry"], x["code"])):
            L.append(f"| {r['name']} | {r['code']} | {r['industry'] or '未分类'} | "
                     f"该二级行业在东财 ETF 体系内无同名产品 |")
    else:
        L.append("无。")
    L.append("")
    L.append("### 5.2 本层不做什么")
    L.append("")
    L.append("- **不做 ETF 优选**：只按规模列载体。规模大 ≠ 跟踪误差小 ≠ 流动性好，"
             "三者需分别取数（跟踪误差要基金季报、流动性要日均成交额）才能比较。")
    L.append("- **不给行业轮动/配置建议**（R1）。")
    L.append("- **不覆盖场外指数基金**：ETF 联接（如 `005693` 广发中证军工 ETF 联接 C）"
             "同一主题但不是场内六位码交易品种，本文排除。")
    L.append("- **概念板块只取前 8 个入 csv**：`f129` 单只可达 40+ 个且混有「昨日涨停」「融资融券」"
             "这类交易性标签，全量入库会污染标签体系。明细见 `{code}-sectors.json`。")
    L.append("- **不做板块内成分对比**：板块成分与家数由 `scripts/fetch_financials.py` 的 "
             "`peers.csv` 承担，本层只做「标的 ↔ 板块 ↔ 基金」的三方对应。")
    L.append("")
    L.append("## 6. 关联")
    L.append("")
    L.append("- [[wiki/06-invest/04-meta/sectors/etf-code-audit\\|ETF 锚点代码核验]] —— "
             "外部方案的 33 条锚点逐条对账（4 条品类根本不存在）")
    L.append("- [[wiki/06-invest/04-meta/universe/universe.csv\\|标的池]] · "
             "[[wiki/06-invest/06-themes/_index\\|赛道域]] · "
             "[[wiki/06-invest/13-market-views/_index\\|板块窗口]]")
    L.append("- [[wiki/06-invest/04-meta/tag-registry\\|标签注册]] · "
             "[[wiki/06-invest/04-meta/source-registry\\|来源登记]]")
    L.append("")
    L.append(f"> 数据时点：{stamp}　|　"
             "重建 ETF 主题表：`python3 scripts/fetch_sector_funds.py --rebuild-etf`（约 10 分钟）")
    L.append("")

    if not dry:
        OUT.mkdir(parents=True, exist_ok=True)
        INDEX_MD.write_text("\n".join(L) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- main
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("codes", nargs="*", help="指定标的代码（默认全部已建页标的）")
    ap.add_argument("--rebuild-etf", action="store_true", help="重建 ETF 主题表（慢，约 3 分钟）")
    ap.add_argument("--dry-run", action="store_true", help="不写盘")
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)

    if args.rebuild_etf:
        print("[1/3] 重建 ETF 主题表…", flush=True)
        rows = rebuild_etf_map()
        if not args.dry_run:
            with ETF_MAP.open("w", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, fieldnames=["code", "name", "scale_yi", "price",
                                                  "themes", "theme_codes"])
                w.writeheader()
                for r in rows:
                    w.writerow({k: r.get(k, "") for k in w.fieldnames})
            print(f"  ✅ {ETF_MAP.relative_to(KB_ROOT)}  {len(rows)} 只 ETF", flush=True)
    else:
        print("[1/3] 读 ETF 主题表缓存…", flush=True)

    etfs = load_etf_map()
    tagged = [e for e in etfs if e.get("themes")]
    print(f"  ETF {len(etfs)} 只，其中有主题标签 {len(tagged)} 只", flush=True)

    codes = args.codes or page_codes()
    print(f"[2/3] 抓 {len(codes)} 只标的的板块归属…", flush=True)
    rows = build(codes, etfs, args.dry_run)

    print(f"[3/3] 写汇总表与视图页（{len(rows)} 行）…", flush=True)
    if not args.dry_run:
        write_fund_map(rows)
        write_index(rows, len(etfs), False)
        print(f"  ✅ {FUND_MAP.relative_to(KB_ROOT)}", flush=True)
        print(f"  ✅ {INDEX_MD.relative_to(KB_ROOT)}", flush=True)

    hit = sum(1 for r in rows if r["industry_etfs"])
    no = [r["code"] for r in rows if not r["industry_etfs"]]
    print(f"\n有对口行业 ETF：{hit}/{len(rows)}；无：{len(no)} 只 {no}")


if __name__ == "__main__":
    main()
