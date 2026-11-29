#!/usr/bin/env python3
"""证券代码 → 市场/接口前缀 的**唯一实现**。

为什么单独成库
    此前市场判定散落在 4 个脚本里，规则互不一致，且踩过同一个坑两次：
      fetch_orders.py    `startswith(("6","9"))` → 920xxx 先命中 "9" 被误判沪市（北交所取不到数）
      build_peer_ops.py  已修，但仍自成一套
      fetch_quarters.py  又一套
      fetch_quotes.py    DEFAULT 白名单里直接写死 "0"
    多标的扩展（歌尔标准复制到 12 赛道 40+ 标的）时，任何一处漏改都会静默取错市场 →
    接口返回空而不报错，页面看着"数据齐全"其实是空的。故统一到这里。

规则（按优先级，不重叠）
    920 / 83 / 87 / 88 / 43   → 北交所 BJ   （920 是 2024 起新段，**必须先判**，否则被 "9" 吃掉）
    6 / 9 开头                → 上交所 SH   （900 为沪 B 股）
    0 / 2 / 3 开头            → 深交所 SZ   （200 为深 B 股）
    4 / 8 开头                → 北交所 BJ   （老三板/新三板转板，极少）

用法
    from lib_sec import market, em_secid, secucode, is_a_share
    market("002241")     -> "SZ"
    em_secid("600406")   -> "1.600406"      # push2 接口 secid
    secucode("688012")   -> "688012.SH"     # datacenter-web 接口 SECUCODE
"""
from __future__ import annotations

BJ_PREFIX = ("920", "83", "87", "88", "43", "40")
SH_PREFIX = ("6", "9")
SZ_PREFIX = ("0", "2", "3")


def market(code: str) -> str:
    """6 位代码 → "SH" / "SZ" / "BJ"。无法判定时抛错，不静默兜底。

    静默兜底是本模块存在的原因：兜成 SZ 会让 688xxx 取到空数据，
    然后被当成"该标的无数据"写进缺口表 —— 错得很安静。
    """
    c = str(code).strip().zfill(6)
    if not (len(c) == 6 and c.isdigit()):
        raise ValueError(f"非法证券代码: {code!r}（应为 6 位数字）")
    if c.startswith(BJ_PREFIX):
        return "BJ"
    if c.startswith(SH_PREFIX):
        return "SH"
    if c.startswith(SZ_PREFIX):
        return "SZ"
    raise ValueError(f"无法判定市场: {code!r}")


def em_prefix(code: str) -> str:
    """push2.eastmoney.com 的 secid 市场前缀：1=沪，0=深/京。"""
    return "1" if market(code) == "SH" else "0"


def em_secid(code: str) -> str:
    """push2 完整 secid，如 "1.600406"。"""
    c = str(code).strip().zfill(6)
    return f"{em_prefix(c)}.{c}"


def secucode(code: str) -> str:
    """datacenter-web 的 SECUCODE，如 "688012.SH"。"""
    c = str(code).strip().zfill(6)
    return f"{c}.{market(c)}"


def board(code: str) -> str:
    """板块归属（仅用于展示与分组，不参与接口参数）。"""
    c = str(code).strip().zfill(6)
    m = market(c)
    if m == "BJ":
        return "北交所"
    if c.startswith("688") or c.startswith("689"):
        return "科创板"
    if c.startswith("30"):
        return "创业板"
    return "主板"


def is_a_share(code: str) -> bool:
    """粗判是否 A 股 6 位代码（用于过滤港股 5 位 / 美股代码）。"""
    c = str(code).strip()
    if not (len(c) == 6 and c.isdigit()):
        return False
    try:
        market(c)
        return True
    except ValueError:
        return False


def normalize(code: str) -> str:
    """去空白、补零到 6 位。港股 5 位代码不补零（返回原值）。"""
    c = str(code).strip()
    return c.zfill(6) if c.isdigit() and len(c) <= 6 else c


# ---------------------------------------------------------------- 名称解析
# 白名单之外的新标的，各脚本原先把 `code` 直接当名字 → 表格里出现 "002371 002371"。
# 名称的真源是东财行情快照，已落在 04-meta/financials/quotes.csv（fetch_financials 产），
# 这里只读缓存，不联网：脚本间不需要各自再造一遍取数逻辑。
_NAME_CACHE: dict[str, str] = {}


def name_of(code: str) -> str:
    """尽力从本地行情表取标的简称；取不到则返回代码本身（不阻断流程）。"""
    c = normalize(code)
    if c in _NAME_CACHE:
        return _NAME_CACHE[c]
    if not _NAME_CACHE:
        import csv
        from pathlib import Path
        p = (Path(__file__).resolve().parent.parent / "wiki" / "06-invest"
             / "04-meta" / "financials" / "quotes.csv")
        try:
            with p.open(encoding="utf-8-sig") as f:
                for r in csv.DictReader(f):
                    k, v = (r.get("code") or "").strip(), (r.get("name") or "").strip()
                    if k and v:
                        _NAME_CACHE[k] = v
        except Exception:
            pass
    _NAME_CACHE.setdefault(c, c)
    return _NAME_CACHE[c]



if __name__ == "__main__":
    samples = ["002241", "300750", "002594", "600406", "688012", "688256",
               "920819", "832000", "430047", "900901", "200011"]
    print(f"{'代码':<8}{'市场':<6}{'secid':<12}{'SECUCODE':<14}{'板块'}")
    for s in samples:
        try:
            print(f"{s:<8}{market(s):<6}{em_secid(s):<12}{secucode(s):<14}{board(s)}")
        except ValueError as e:
            print(f"{s:<8}ERR  {e}")
