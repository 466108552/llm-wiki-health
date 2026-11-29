#!/usr/bin/env python3
"""财务数据取数 + 多源对账（投资域 P2 起点）。

数据源：东方财富 push2（行情/板块）+ datacenter-web（财报三表/F10）。
仅用 requests（已在环境中），无额外网络依赖；parquet 依赖 pandas/pyarrow 可选，
缺失时自动降级为 CSV + JSON，功能不降级。

用途：把「贵不贵」从人工摘录升级为可复现的真值，供估值层与锚点拆细引用。
守 R1：只输出倍数/分位/财务事实，不给目标价、不构成买卖建议。

产出（落 04-meta/financials/，AI R/W 可追溯数据层，不碰 05-resources 只读区）：
  - quotes.parquet / quotes.csv        行情快照（PE/PB/市值/板块）
  - peers.parquet  / peers.csv         同业板块成分股倍数
  - statements.parquet / .csv          三只三季报 + 三表关键项
  - valuation-reconcile.csv            估值对账表（真值 vs 报告声称，不一致标 ⚠️）
  - anchor-reconcile.csv               锚点对账表（存货/应收/净现比）
  - _fetch_manifest.json               取数时间/接口/口径/依赖状态

用法：
  python3 scripts/fetch_financials.py                 # 拉默认三只
  python3 scripts/fetch_financials.py 002241 300750   # 指定标的
  python3 scripts/fetch_financials.py --no-latest     # 不做行情快照，只拉财报
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

from lib_sec import em_prefix, name_of, secucode

try:
    import requests
except ImportError:
    sys.exit("需要 requests：pip install requests")

KB_ROOT = Path(__file__).resolve().parents[1]
INV = KB_ROOT / "wiki" / "06-invest"
OUT_DIR = INV / "04-meta" / "financials"

HDR = {"User-Agent": "Mozilla/5.0", "Referer": "https://data.eastmoney.com/"}
CST = timezone(timedelta(hours=8))

# 默认三只（用户指定：歌尔/宁德/比亚迪）
DEFAULT = {
    "002241": ("歌尔股份", "0", "SRC-20261129-GE-001"),
    "300750": ("宁德时代", "0", "SRC-20261028-001"),
    "002594": ("比亚迪", "0", "SRC-20261028-002"),
}

# 报告声称值（来自体检报告），仅用于对账，不写入权威页
REPORT_CLAIMS = {
    "002241": {"pe": 23.7, "pb": 2.12, "peer_median_pe": 21.3,
               "inventory_yi": 224.5, "receivable_yi": 186.9, "net_cash_ratio": -1.01},
}

# 可比公司白名单（报告口径：剔除 734x 影石/66x 信维等异常倍数，避免全板块中位被抬高）
# 同业中位按此口径算；全板块中位另记为参考，两者不混用。
PEER_WHITELIST = {
    "BK1037": ["601138", "603296", "601231", "688036", "300866", "002475", "002600", "300433"],
}

DC = "https://datacenter-web.eastmoney.com/api/data/v1/get"
PUSH = "https://push2.eastmoney.com/api/qt"


def _get(url, params, timeout=20):
    r = requests.get(url, params=params, headers=HDR, timeout=timeout)
    r.raise_for_status()
    return r.json()


def secid(code: str, market_prefix: str) -> str:
    return f"{market_prefix}.{code}"


def fetch_quote(sid: str) -> dict:
    """实时行情快照：f43价 f162PE动 f167PB f116总市值 f117流通 f170涨跌 f127板块"""
    d = _get(f"{PUSH}/stock/get", {
        "secid": sid,
        "fields": "f43,f57,f58,f116,f117,f162,f167,f170,f127",
    }).get("data") or {}
    if not d:
        return {}
    scale = 100.0
    return {
        "code": d.get("f57"), "name": d.get("f58"),
        "price": (d.get("f43") or 0) / scale,
        "pe_dyn": (d.get("f162") or 0) / scale,
        "pb": (d.get("f167") or 0) / scale,
        "total_mv_yi": round((d.get("f116") or 0) / 1e8, 2),
        "float_mv_yi": round((d.get("f117") or 0) / 1e8, 2),
        "chg_pct": (d.get("f170") or 0) / scale,
        "board_code": d.get("f127") or "",
    }


def fetch_peers(board_code: str, self_code: str) -> list[dict]:
    """同业板块成分股倍数（f9 PE动 f23 PB f20总市值）"""
    if not board_code:
        return []
    d = _get(f"{PUSH}/clist/get", {
        "pn": 1, "pz": 100, "po": 1, "np": 1, "fltt": 2, "invt": 2,
        "fid": "f20", "fs": f"b:{board_code}", "fields": "f12,f14,f9,f23,f20",
    }).get("data") or {}
    out = []
    for x in d.get("diff") or []:
        pe = x.get("f9")
        if not isinstance(pe, (int, float)) or pe <= 0 or pe > 500:  # 剔除亏损/异常倍数
            continue
        out.append({
            "board": board_code, "code": x.get("f12"), "name": x.get("f14"),
            "pe": pe, "pb": x.get("f23") if isinstance(x.get("f23"), (int, float)) else None,
            "total_mv_yi": round((x.get("f20") or 0) / 1e8, 2),
            "is_self": x.get("f12") == self_code,
        })
    return out


def _f10(report: str, secucode: str, sort_col: str = "REPORT_DATE") -> dict:
    # 注意：F10 三表排序字段是 REPORT_DATE；CPD 主表是 REPORTDATE，传错返回空
    d = _get(DC, {
        "reportName": report, "columns": "ALL",
        "filter": f'(SECUCODE="{secucode}")',
        "pageNumber": 1, "pageSize": 1,
        "sortColumns": sort_col, "sortTypes": -1,
    })
    data = (d.get("result") or {}).get("data") or []
    return data[0] if data else {}


def find_key(row: dict, *needles) -> str | None:
    """在字段里模糊找第一个含全部 needle 的键（应对接口字段改名）。"""
    for k in row:
        ku = k.upper()
        if all(n in ku for n in needles):
            return k
    return None



def num(v):
    return v if isinstance(v, (int, float)) else None


def fetch_statements(code: str, secucode: str) -> dict:
    cpd = _f10("RPT_LICO_FN_CPD", secucode, sort_col="REPORTDATE")  # 主表排序字段是 REPORTDATE
    bal = _f10("RPT_F10_FINANCE_GBALANCE", secucode)
    cf = _f10("RPT_F10_FINANCE_GCASHFLOW", secucode)
    inc = _f10("RPT_F10_FINANCE_GINCOME", secucode)

    # 扣非字段在 F10 利润表可能命名不同，做兜底搜索
    dk = find_key(inc, "DEDUCT") or find_key(cpd, "DEDUCT")
    deduct = num(inc.get(dk) or cpd.get(dk)) if dk else None

    rev = num(cpd.get("TOTAL_OPERATE_INCOME"))
    np = num(cpd.get("PARENT_NETPROFIT"))
    ocf = num(cf.get("NETCASH_OPERATE"))
    inv = num(bal.get("INVENTORY"))
    rec = num(bal.get("ACCOUNTS_RECE"))
    # 净现比 = 经营现金流 / 归母净利
    ncr = round(ocf / np, 4) if (ocf is not None and np) else None

    return {
        "code": code,
        "report_date": (cpd.get("REPORTDATE") or "")[:10],
        "report_type": cpd.get("DATATYPE") or "",
        "revenue_yi": round(rev / 1e8, 2) if rev is not None else None,
        # YSTZ 与 SJLTZ 同为「已是百分数」口径（0.1672 表示 0.1672%），不得再乘 100
        "revenue_yoy_pct": round(num(cpd.get("YSTZ")), 2) if num(cpd.get("YSTZ")) is not None else None,
        "net_profit_yi": round(np / 1e8, 2) if np is not None else None,
        "net_profit_yoy_pct": num(cpd.get("SJLTZ")),
        "deduct_np_yi": round(deduct / 1e8, 2) if deduct is not None else None,
        "deduct_field": dk or "",
        "roe_pct": num(cpd.get("WEIGHTAVG_ROE")),
        "gross_margin_pct": round(num(cpd.get("XSMLL")), 2) if num(cpd.get("XSMLL")) is not None else None,
        "ocf_yi": round(ocf / 1e8, 2) if ocf is not None else None,
        "inventory_yi": round(inv / 1e8, 2) if inv is not None else None,
        "receivable_yi": round(rec / 1e8, 2) if rec is not None else None,
        # YOY 字段接口已返回百分数（如 37.96 = +37.96%），不要再 ×100
        "inventory_yoy_pct": round(num(bal.get("INVENTORY_YOY")), 2) if num(bal.get("INVENTORY_YOY")) is not None else None,
        "net_cash_ratio": ncr,
        "board": cpd.get("BOARD_NAME") or "",
        "board_code": cpd.get("BOARD_CODE") or "",  # BK1037 形态，供同业板块查询
    }


# 三张主表的业务主键：决定「重跑时覆盖哪些旧行、保留哪些」
MERGE_KEY = {
    "quotes": ("code",),
    "statements": ("code",),
    "peers": ("board", "code"),   # 同一只股票在不同板块下可各留一行
}


def _merge_keep_others(name: str, rows: list[dict]) -> list[dict]:
    """把本次结果并入已有 CSV，只替换主键命中的旧行，其余行业务原样保留。

    为什么必须做：这三张表原本是「一次跑完全部代码」的批处理产物，
    写盘直接 w 覆盖。多标的扩展后按赛道分批跑，跑 002371 会把 002241 的行冲掉，
    而下游（build_peer_ops / build_asset_crossview）读的是这张合并表 →
    表现是「某标的数据突然全空」，且不报错。
    """
    import csv
    path = OUT_DIR / f"{name}.csv"
    key_cols = MERGE_KEY.get(name)
    if not (path.exists() and key_cols):
        return rows
    try:
        with path.open(encoding="utf-8-sig") as f:
            old = list(csv.DictReader(f))
    except Exception:
        return rows
    if not old:
        return rows
    new_keys = {tuple(str(r.get(k)) for k in key_cols) for r in rows}
    kept = [r for r in old if tuple(str(r.get(k)) for k in key_cols) not in new_keys]
    return kept + [{k: ("" if v is None else v) for k, v in r.items()} for r in rows]


def _save(name: str, rows: list[dict], use_parquet: bool) -> str:
    """双模落盘：parquet 可用则落 parquet，否则 CSV；CSV 始终写（可读对账）。"""
    import csv
    if not rows:
        return f"{name}: 空数据，跳过"
    own = rows                      # 本次原始行（数值型，供 parquet）
    merged = _merge_keep_others(name, rows)
    kept_n = len(merged) - len(rows)
    keys = list(dict.fromkeys(k for r in merged for k in r))  # 保序列并集
    rows = merged
    with (OUT_DIR / f"{name}.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k) for k in keys})
    if use_parquet:
        try:
            import pandas as pd
            # parquet 写本次原始行：合并后的 CSV 行混了字符串，to_parquet 会类型转换失败
            pd.DataFrame(own).to_parquet(OUT_DIR / f"{name}.parquet", index=False)
            return f"{name}: CSV + parquet ({len(rows)} 行，其中保留旧行 {kept_n})"
        except Exception as e:
            return f"{name}: CSV ({len(rows)} 行，其中保留旧行 {kept_n}) [parquet 失败: {e}]"
    return f"{name}: CSV ({len(rows)} 行，其中保留旧行 {kept_n}) [parquet 依赖未装]"


def _write_merge(fname: str, rows: list[dict], key: str = "code") -> int:
    """对账类小表按 key 合并写（同 _merge_keep_others 的理由：分批跑不能冲掉别的标的）。"""
    import csv
    path = OUT_DIR / fname
    old = []
    if path.exists():
        try:
            with path.open(encoding="utf-8-sig") as f:
                old = list(csv.DictReader(f))
        except Exception:
            old = []
    new_keys = {str(r.get(key)) for r in rows}
    kept = [r for r in old if str(r.get(key)) not in new_keys]
    out = kept + [{k: ("" if v is None else v) for k, v in r.items()} for r in rows]
    keys = list(dict.fromkeys(k for r in out for k in r))
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for r in out:
            w.writerow({k: r.get(k) for k in keys})
    return len(kept)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("codes", nargs="*", help="6 位代码，默认 002241/300750/002594")
    ap.add_argument("--no-latest", action="store_true", help="跳过行情快照")
    args = ap.parse_args()

    codes = args.codes or list(DEFAULT)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    now = datetime.now(CST).isoformat(timespec="seconds")

    # parquet 依赖探测（不阻塞主流程）
    try:
        import pandas, pyarrow  # noqa: F401
        use_parquet = True
    except ImportError:
        use_parquet = False

    quotes, peers_all, statements = [], [], []
    meta_sources = {}

    for code in codes:
        # 未登记代码不再兜底成深市：688/600/920 兜成 "0" 会静默取空数据
        name, prefix, src = DEFAULT.get(code) or (name_of(code), em_prefix(code), "未登记")
        sid = secid(code, prefix)
        sc = secucode(code)
        meta_sources[code] = src

        q = {} if args.no_latest else fetch_quote(sid)
        if q:
            q["fetch_time"] = now
            quotes.append(q)
        # 未在 DEFAULT 登记的代码，把接口返回的真名回填（否则表格里显示 "002371 002371"）
        real_name = q.get("name") or ""
        if name == code and real_name:
            name = real_name
            meta_sources[code] = src
        st = fetch_statements(code, sc)
        st["fetch_time"] = now
        st["source"] = src
        statements.append(st)

        # 说明：多期季报（单季差分 + 现金流三项 + 有息负债）**不在此脚本**，
        # 唯一实现在 scripts/fetch_quarters.py（04-meta/quarters/），避免两套差分并存。
        # 同业板块要用 BK 码（来自 CPD 的 BOARD_CODE），quote.f127 是中文板块名不可用于查询
        board = st.get("board_code") or ""
        peers = fetch_peers(board, code)
        for p in peers:
            p["fetch_time"] = now
        peers_all.extend(peers)
        print(f"[{code} {name}] PE={q.get('pe_dyn')} PB={q.get('pb')} "
              f"营收={st['revenue_yi']}亿(+{st['revenue_yoy_pct']}%) "
              f"存货={st['inventory_yi']}亿 应收={st['receivable_yi']}亿 "
              f"净现比={st['net_cash_ratio']} 板块={board} 同业={len(peers)}只")

    # ---- 估值对账表（真值 vs 报告声称）----
    import csv
    val_rows = []
    for st in statements:
        code = st["code"]
        q = next((x for x in quotes if x["code"] == code), {})
        board_code = st["board_code"]
        peer_all = [p["pe"] for p in peers_all if not p.get("is_self") and p.get("board") == board_code]
        wl = PEER_WHITELIST.get(board_code)
        peer_ref = [p["pe"] for p in peers_all if not p.get("is_self") and p.get("board") == board_code
                    and p.get("code") in wl] if wl else peer_all
        med = round(statistics.median(peer_ref), 2) if peer_ref else None
        med_all = round(statistics.median(peer_all), 2) if peer_all else None
        pe, pb = q.get("pe_dyn"), q.get("pb")
        prem = round((pe / med - 1) * 100, 2) if (pe and med) else None
        claim = REPORT_CLAIMS.get(code, {})
        flags = []
        if claim and pe is not None:
            flags.append("PE" if abs(pe - claim.get("pe", 0)) > 0.15 else "")
        if claim and med is not None:
            flags.append("同业中位" if abs(med - claim.get("peer_median_pe", 0)) > 0.5 else "")
        val_rows.append({
            "code": code, "name": DEFAULT.get(code, (code,))[0],
            "pe_dyn": pe, "pb": pb,
            "peer_board": st["board"], "peer_count": len(peer_ref), "peer_median_pe": med,
            "peer_median_all_board": med_all,
            "peer_basis": "可比公司白名单" if wl else "全板块",
            "pe_premium_vs_peer_pct": prem,
            "report_claim_pe": claim.get("pe"), "report_claim_pb": claim.get("pb"),
            "report_claim_peer_median": claim.get("peer_median_pe"),
            "verify": "⚠️ 差异" if any(flags) else ("✅ 一致" if claim else "— 无报告值"),
            "data_source": "东财 push2 / datacenter-web", "fetch_time": now,
            "note": "只记倍数与分位，不给目标价（R1）；白名单剔除异常倍数，全板块中位仅参考",
        })
    _write_merge("valuation-reconcile.csv", val_rows)

    # ---- 锚点对账表 ----
    anchor_rows = []
    for st in statements:
        code = st["code"]
        claim = REPORT_CLAIMS.get(code, {})
        for field, label, claim_key in [
            ("inventory_yi", "存货(亿¥)", "inventory_yi"),
            ("receivable_yi", "应收账款(亿¥)", "receivable_yi"),
            ("net_cash_ratio", "净现比", "net_cash_ratio"),
            ("revenue_yoy_pct", "营收同比(%)", None),
        ]:
            v = st.get(field)
            cv = claim.get(claim_key)
            same = "—" if cv is None else ("✅ 一致" if v is not None and abs(v - cv) < 0.3 else "⚠️ 差异")
            # 数值合理性：同比超 ±100% 多为接口口径异常（如宁德 +5619%），强制标待核
            suspicious = isinstance(v, (int, float)) and "同比" in label and abs(v) > 100
            if suspicious:
                same = "⚠️ 口径异常待核" if same == "—" else same + "/口径异常"
            anchor_rows.append({
                "code": code, "item": label, "fetched": v,
                "report_claim": cv if cv is not None else "", "verify": same,
                "report_date": st["report_date"], "data_source": st["source"],
                "fetch_time": now,
            })
    _write_merge("anchor-reconcile.csv", anchor_rows, key="code")

    # ---- 主数据落盘 ----
    logs = [
        _save("quotes", quotes, use_parquet),
        _save("peers", peers_all, use_parquet),
        _save("statements", statements, use_parquet),
    ]
    manifest = {
        "fetch_time": now, "codes": codes, "sources": meta_sources,
        "apis": {"行情": f"{PUSH}/stock/get", "同业": f"{PUSH}/clist/get",
                 "主表": "RPT_LICO_FN_CPD", "资产负债表": "RPT_F10_FINANCE_GBALANCE",
                 "现金流量表": "RPT_F10_FINANCE_GCASHFLOW", "利润表": "RPT_F10_FINANCE_GINCOME"},
        "single_quarter_note": "单季差分不在本脚本，见 scripts/fetch_quarters.py → 04-meta/quarters/",
        "parquet_enabled": use_parquet,
        "outputs": logs + ["valuation-reconcile.csv", "anchor-reconcile.csv"],
        "compliance": "R1：仅倍数/分位/财务事实，无目标价与买卖建议；数据落 04-meta（AI R/W），不碰 05-resources 只读区",
    }
    (OUT_DIR / "_fetch_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    for line in logs:
        print(line)
    print(f"完成 → {OUT_DIR}")


if __name__ == "__main__":
    main()
