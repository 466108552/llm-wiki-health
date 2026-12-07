#!/usr/bin/env python3
"""万华化学（600309）盘前价格影响因素抓取 —— 从互联网取当日/近 N 日的可核验线索。

为什么要有这支脚本
    事件规则页（600309-trading-event-calendar）回答「发生某类事件该看什么」，但它是静态的：
    每天开盘前需要有人把「昨夜今晨到底发生了什么」抓回来、按 E01–E21 归类，才能联动。
    本脚本就是那只手：定时抓 → 按规则关键词分类 → 落结构化 factors.json → 交给
    build_premarket_brief.py 做加权结论。

数据源（全部公开接口，无 token；可达性实测 2026-12-03）
  1. 东财新闻搜索 search-api-web.eastmoney.com/search/jsonp
     —— 关键词组覆盖产品价、原料、装置、同行、贸易政策、需求；返回标题/日期/链接
  2. 东财公告列表 np-anotice-stock.eastmoney.com/api/security/ann（600309）
     —— 用现成 events.csv 之外，再取近几日的增量公告标题

守界（R1/R5/R6）
  - 只抓「标题 + 日期 + 链接」客观事实，不替新闻下结论、不给买卖建议；
  - 每条线索带 source 与抓取时点，价格数值一律不臆造（标题里出现的价格才登记为「标题自述」）；
  - 关键词命中≠事件成立：分类只用于「提醒该核验哪条规则」，最终判断在结论页且需人工确认；
  - 节假日：非交易日仍可抓（公告/海外消息照发），但结论页会标注休市状态与节前/节后窗口。

产出（04-meta/premarket/）
  YYYY-MM-DD-factors.json   当日线索（含 rule_hits / raw_items / fetch_meta）
  _fetch_manifest.json      本脚本的版本、关键词组、接口、上次抓取状态

用法
  python3 scripts/fetch_premarket_factors.py                    # 抓当日（近 3 天窗口）
  python3 scripts/fetch_premarket_factors.py --days 7           # 放宽到近 7 天
  python3 scripts/fetch_premarket_factors.py --date 2026-12-03  # 指定归属日（补跑）
  python3 scripts/fetch_premarket_factors.py --dry-run          # 只打印不落盘
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INV = ROOT / "wiki" / "06-invest"
OUT = INV / "04-meta" / "premarket"
CST = timezone(timedelta(hours=8))
UA = {"User-Agent": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                     "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"),
      "Referer": "https://data.eastmoney.com/"}

NEWS_API = "https://search-api-web.eastmoney.com/search/jsonp"
ANN_API = "https://np-anotice-stock.eastmoney.com/api/security/ann"
ANN_DETAIL = "https://data.eastmoney.com/notices/detail/600309/{art}.html"

# 关键词组 → 规则 ID：一条新闻可命中多组，全部登记（结论页再做权重筛选）
# 每组第一项是主关键词（用于搜索接口），后面是标题匹配的同义词。
# ⚠️ 同义词必须是「万华/MDI 语境下仍有区分度」的词：泛词（装置/成本/出口/业绩）会
# 把铁路、煤矿、PTA、甲醇全命中——实测首版 153 条里大量错配，已按 CORE_TERMS 门槛收紧。
KEYWORD_GROUPS = [
    ("E01", "MDI装置检修", ("检修", "停产检修", "计划检修", "例行检修", "停车检修")),
    ("E02", "MDI装置复产", ("复产", "重启", "开车成功", "恢复生产", "复工", "开车")),
    ("E16", "MDI不可抗力", ("不可抗力", "计划外停车", "临时停车", "故障停车", "断供", "爆炸")),
    ("E03", "纯苯价格", ("纯苯", "原油", "动力煤", "石脑油", "丙烷")),
    ("E04", "MDI经营数据", ("经营数据", "市场均价", "产品均价")),
    ("E05", "万华化学财报", ("季报", "半年报", "年报", "业绩预告", "业绩快报", "净利润")),
    ("E06", "万华化学回购", ("回购",)),
    ("E07", "万华化学分红", ("分红", "利润分配", "权益分派")),
    ("E08", "万华化学质押", ("质押", "解质押")),
    ("E09", "万华化学业绩说明会", ("说明会", "机构调研")),
    ("E10", "聚合MDI需求", ("冰箱", "冷柜", "家电排产", "地产竣工", "建筑保温", "出口需求")),
    ("E11", "纯苯价差", ("价差", "苯胺", "剪刀差", "纯苯")),
    ("E12", "科思创MDI", ("科思创", "巴斯夫", "亨斯迈", "陶氏", "东曹")),
    ("E13", "聚合MDI价格", ("聚合MDI", "纯MDI", "TDI", "挂牌价", "结算价", "参考价")),
    ("E14", "MDI新装置投产", ("投产", "扩能", "产能落地")),
    ("E15", "万华化学技改", ("技改", "扩建", "在建工程", "资本开支")),
    ("E17", "MDI反倾销", ("反倾销", "关税", "配额", "出口管制", "立案")),
    ("E18", "人民币汇率", ("汇率", "人民币升值", "人民币贬值", "汇兑")),
    ("E19", "MDI库存", ("库存", "开工率", "低库存", "备货")),
    ("E20", "万华新材料", ("POE", "尼龙12", "XLPE", "磷酸铁锂", "新材料", "客户认证")),
    # E21 独立成组，不并入 E03/E11：E03/E11 是价格口径（乙烷-石脑油剪刀差），
    # E21 是可得性口径（有没有货、船能不能到）。混在一起会互相抵消成净零。
    # 拆两条搜索串（乙烷 / VLEC）：拼成「乙烷VLEC」实测只召回 1 条（2026-11-26 三江化工），
    # 而 VLEC 类稿常写「超大型乙烷运输船」不带英文缩写 —— 分串召回后按标题去重合并。
    ("E21", "乙烷", ("乙烷", "液化乙烷", "乙烷船", "乙烷运输", "乙烷出口", "乙烷进口", "净吨")),
    ("E21", "VLEC", ("VLEC", "超大型乙烷运输船", "乙烷运输船")),
]

# 相关性硬门槛：新闻标题必须含这些核心词之一，才可能与万华 MDI 价差相关。
# 公告通道豁免（公司自己的公告天然相关）。
# 注：「冰冷」为家电口径（冰冷洗）保留；若误判请改为「冰冷洗」或并入 E10。
CORE_TERMS = (
    "万华", "MDI", "TDI", "聚氨酯", "聚醚", "异氰酸酯", "纯苯", "苯胺", "聚合",
    "冰冷", "冰箱", "冷柜", "科思创", "巴斯夫", "亨斯迈", "陶氏", "东曹",
    "宝思德", "POE", "尼龙12", "XLPE", "磷酸铁锂",
    # E21 供应安全：只放专指词，不放泛词「船/液化」——后者会把船舶制造、干散货、
    # LNG 全召回，重演 2026-12-03「7/9 条是噪声」那轮误召。
    "乙烷", "液化乙烷", "VLEC", "乙烷船",
)

# 标题匹配用的强信号词：命中这些才认为是「可能改变价差」的线索
PRICE_SIGNALS = ("价格", "报价", "涨价", "跌价", "上涨", "下跌", "涨超", "跌超", "涨幅", "跌幅",
                 "上调", "下调", "检修", "停车", "不可抗力", "断供", "价差", "成本", "原料",
                 "库存", "开工", "投产", "反倾销", "关税", "配额", "需求", "出口", "挂牌",
                 "结算", "复产", "复工", "重启", "恢复", "财报", "业绩", "回购", "分红",
                 "汇率", "汇兑", "新材料", "量产", "认证")
NOISE = ("招聘", "中标结果公示", "招标公告", "人事", "党建", "荣誉", "参观", "党建活动")

# 非价差公司行为：标题即使命中公司名，也不进 E01–E21 方向加权，
# 只标 needs_verify 登记待核验（增资/股权/人事不等同于价格事件）。
CORP_ONLY = ("增资", "注册资本", "股权转让", "股权激励", "减持", "增持", "股东大会",
             "公司章程", "关联交易", "辞职", "聘任", "解聘")


def now_cst() -> datetime:
    return datetime.now(CST)


def http_json(url: str, timeout: int = 12, retries: int = 1) -> dict | None:
    """GET → JSON。失败重试 1 次（对齐 automation「可重试一次」），jsonp 兜底剥壳。"""
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                raw = r.read().decode("utf-8", "ignore").strip()
            # 东财部分端点可能回 callback({...}) 形式的 jsonp，先剥壳再解析
            if not raw.startswith("{") and "(" in raw and raw.endswith(")"):
                raw = raw[raw.index("(") + 1: raw.rindex(")")]
            return json.loads(raw)
        except Exception as e:  # 网络失败如实记，不臆造
            last = e
            if attempt < retries:
                time.sleep(0.8 * (attempt + 1))
    print(f"  [warn] 取数失败(已重试 {retries} 次) {urllib.parse.urlparse(url).netloc}: "
          f"{type(last).__name__} {last}", file=sys.stderr)
    return None


def clean_title(s: str) -> str:
    """东财搜索会给命中词套 <em> 高亮标签，入库前清掉。"""
    return re.sub(r"</?em>", "", s or "").strip()


def _search_one(rid: str, kw: str, day: date, cutoff: date, page_size: int) -> list[dict]:
    """单个关键词组的召回；只做窗口/CORE_TERMS/噪声过滤，不判规则归属。"""
    param = {
        "uid": "", "keyword": kw, "type": ["cmsArticleWebOld"],
        "client": "web", "clientType": "web", "clientVersion": "curr",
        "param": {"cmsArticleWebOld": {"searchScope": "default", "sort": "time",
                                       "pageIndex": 1, "pageSize": page_size}},
    }
    url = NEWS_API + "?cb=&param=" + urllib.parse.quote(json.dumps(param, ensure_ascii=False))
    data = http_json(url)
    hits: list[dict] = []
    if not data or str(data.get("code")) != "0":
        return hits
    for it in (data.get("result") or {}).get("cmsArticleWebOld") or []:
        title = clean_title(it.get("title"))
        dt = (it.get("date") or "")[:10]
        if not title or not dt:
            continue
        try:
            d = date.fromisoformat(dt)
        except ValueError:
            continue
        if not (cutoff <= d <= day):
            continue
        if any(n in title for n in NOISE):
            continue
        # 硬门槛：无核心词的新闻（期货早餐/PTA/铁路/煤矿）与万华价差无关
        if not any(c in title for c in CORE_TERMS):
            continue
        # 搜索组只作「召回」（recall），规则归属统一交给 classify_title。
        # 否则按主体宽松召回的稿（如「万华化学旗下四川公司增资」被 7 个组返回）
        # 会被拼成 E05+E06+E07+E08+E09+E15+E20，伪造方向分（2026-12-03 实测）。
        hits.append({
            "date": dt, "title": title, "rule_id": "",
            "recall_hit": rid,
            "source": "东财新闻搜索", "url": it.get("url") or "",
            "channel": "news",
        })
    return hits


def fetch_news(day: date, days: int, page_size: int = 8, workers: int = 4) -> list[dict]:
    """东财新闻搜索：并发召回各关键词组（4 路，避免 20 次串行超时），去重交给 dedupe。"""
    cutoff = day - timedelta(days=days - 1)
    out: list[dict] = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_search_one, rid, kw, day, cutoff, page_size)
                for rid, kw, _syn in KEYWORD_GROUPS]
        for f in futs:
            try:
                out.extend(f.result())
            except Exception as e:  # 单组异常不拖垮整轮
                print(f"  [warn] 搜索组异常: {type(e).__name__} {e}", file=sys.stderr)
    return out


def fetch_ann(day: date, days: int, pages: int = 2, page_size: int = 20) -> list[dict]:
    """东财公告：600309 近几日公告标题。"""
    out: list[dict] = []
    cutoff = day - timedelta(days=days - 1)
    for p in range(1, pages + 1):
        url = (f"{ANN_API}?sr=-1&page_size={page_size}&page_index={p}"
               "&ann_type=A&client_source=web&stock_list=600309")
        data = http_json(url)
        if not data:
            continue
        for it in (data.get("data") or {}).get("list") or []:
            ts = it.get("notice_date")
            if not ts:
                continue
            # 实测 notice_date 是 'YYYY-MM-DD HH:MM:SS' 字符串（非时间戳）
            dt = str(ts)[:10]
            try:
                d = date.fromisoformat(dt)
            except ValueError:
                continue
            if not (cutoff <= d <= day):
                continue
            title = clean_title(it.get("title"))
            if any(n in title for n in NOISE):
                continue
            art = it.get("art_code") or ""
            out.append({
                "date": dt, "title": title, "rule_id": "",
                "source": "东财公告",
                "url": ANN_DETAIL.format(art=art) if art else "",
                "channel": "announcement",
            })
    return out


def classify_title(title: str) -> list[str]:
    """标题 → 可能相关的规则 ID（按关键词组顺序，去重）。"""
    hits: list[str] = []
    for rid, _kw, syns in KEYWORD_GROUPS:
        if any(s in title for s in syns):
            hits.append(rid)
    return hits


def dedupe(items: list[dict]) -> list[dict]:
    """同一条新闻被多个关键词组返回时合并 rule_id，而不是重复计条目。"""
    merged: dict[tuple[str, str], dict] = {}
    for it in items:
        key = (it["date"], it["title"])
        if key not in merged:
            merged[key] = dict(it)
            merged[key]["_ids"] = set(it["rule_id"].split("+") if it["rule_id"] else [])
            merged[key]["_channels"] = {it["channel"]}
            merged[key]["_recall"] = {it.get("recall_hit", "")}
        else:
            merged[key]["_ids"].update(it["rule_id"].split("+") if it["rule_id"] else [])
            merged[key]["_channels"].add(it["channel"])
            merged[key]["_recall"].update({it.get("recall_hit", "")})
            # 新闻通道有外链，优先保留
            if it["channel"] == "news" and merged[key]["channel"] != "news":
                merged[key]["url"] = it["url"]
                merged[key]["source"] = it["source"]
                merged[key]["channel"] = "news"
    out = []
    for it in merged.values():
        it["rule_id"] = "+".join(sorted(x for x in it.pop("_ids") if x))
        it["channels"] = sorted(it.pop("_channels"))
        it["recall_hits"] = sorted(x for x in it.pop("_recall") if x)
        it.pop("recall_hit", None)  # 标量冗余，统一用 recall_hits 列表
        out.append(it)
    return out


def merge_same_event(items: list[dict]) -> list[dict]:
    """同一事件多篇稿合并：同日期下短标题为长标题子串即视为一稿多版。

    例：2026-12-03「万华化学旗下四川公司增资至32亿 增幅约45%」与
    「万华化学旗下四川公司增资至32亿」是同一稿两版，合并后只计一次，
    避免 build 的 min(n,·) 计数被重复稿放大。
    """
    items = sorted(items, key=lambda x: len(x["title"]), reverse=True)
    kept: list[dict] = []
    for it in items:
        dup = next((k for k in kept if k["date"] == it["date"]
                    and (it["title"] in k["title"] or k["title"] in it["title"])), None)
        if dup:
            dup["rule_ids"] = sorted(set(dup.get("rule_ids", [])) | set(it.get("rule_ids", [])))
            dup["rule_id"] = "+".join(dup["rule_ids"])
            dup["recall_hits"] = sorted(set(dup.get("recall_hits", [])) | set(it.get("recall_hits", [])))
            dup["channels"] = sorted(set(dup.get("channels", [])) | set(it.get("channels", [])))
            dup["needs_verify"] = dup.get("needs_verify", False) or it.get("needs_verify", False)
        else:
            kept.append(it)
    return kept


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", help="归属日 YYYY-MM-DD（补跑用），默认今天")
    ap.add_argument("--days", type=int, default=3, help="回溯窗口天数，默认 3")
    ap.add_argument("--page-size", type=int, default=8, help="每个关键词取数条数")
    ap.add_argument("--dry-run", action="store_true", help="只打印不落盘")
    args = ap.parse_args()

    day = date.fromisoformat(args.date) if args.date else now_cst().date()
    news = fetch_news(day, args.days, args.page_size)
    ann = fetch_ann(day, args.days)
    items = dedupe(news + ann)

    # 规则归属一律以「标题同义词命中」为准（搜索组只作召回，见 _search_one 注释）
    for it in items:
        it["rule_ids"] = sorted(set(classify_title(it["title"])))
        it["rule_id"] = "+".join(it["rule_ids"])
        it["price_signal"] = any(s in it["title"] for s in PRICE_SIGNALS)
        # 非价差公司行为（增资/股权/人事）：登记待核验，但不进 E01–E21 方向加权
        it["needs_verify"] = any(k in it["title"] for k in CORP_ONLY) and not it["price_signal"]
        if it["needs_verify"]:
            it["raw_rule_ids"] = it["rule_ids"]
            it["rule_ids"] = []
            it["rule_id"] = ""

    # 同一事件多篇稿合并，防止「一稿多版」重复计权
    items = merge_same_event(items)

    # 保留：有价格信号 / 有规则命中 / 需人工核验的公司行为
    items = [it for it in items if it["price_signal"] or it["rule_ids"] or it["needs_verify"]]
    items.sort(key=lambda x: (x["date"], x["channel"]), reverse=True)

    rule_hits: dict[str, int] = {}
    for it in items:
        for rid in it["rule_ids"]:
            rule_hits[rid] = rule_hits.get(rid, 0) + 1

    payload = {
        "meta": {
            "code": "600309", "name": "万华化学", "as_of": day.isoformat(),
            "fetched_at": now_cst().isoformat(timespec="seconds"),
            "window_days": args.days,
            "sources": [NEWS_API, ANN_API],
            "item_count": len(items),
            "disclaimer": "线索≠事件成立；标题事实需核验原文，方向票不构成买卖建议（R1/R5/R6）",
        },
        "rule_hits": rule_hits,
        "items": items,
    }

    OUT.mkdir(parents=True, exist_ok=True)
    target = OUT / f"{day.isoformat()}-factors.json"
    if args.dry_run:
        print(json.dumps(payload, ensure_ascii=False, indent=2)[:4000])
        print(f"\n[dry-run] 不落盘；共 {len(items)} 条线索，规则命中 {rule_hits}")
        return 0

    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest = {
        "script": "fetch_premarket_factors.py", "version": 2,
        "last_fetch_at": payload["meta"]["fetched_at"],
        "last_as_of": day.isoformat(), "last_item_count": len(items),
        "keyword_groups": [{"rule_id": r, "search": k, "synonyms": list(s)} for r, k, s in KEYWORD_GROUPS],
        "endpoints": [NEWS_API, ANN_API],
        "known_limits": ["生意社 100ppi 有反爬（返回 noindex 壳页），未纳入自动抓取，价格需外部核实",
                         "关键词命中≠事件成立；冲突时以公司公告/经营数据公告为准",
                         "v2：搜索组只作召回，规则归属=标题同义词匹配；避免『按主体宽松召回』伪造方向分",
                         "v2：增资/股权/人事等非价差公司行为标 needs_verify，不进方向加权"],
    }
    (OUT / "_fetch_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"盘前线索已落盘：{target}")
    print(f"  条目 {len(items)} 条 / 规则命中 {rule_hits}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
