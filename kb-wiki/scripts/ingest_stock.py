"""单标的收录：从可用通道补齐行情四类文件（daily/m5/m30/snapshot）。

设计约束（2026-12-01）：
- 东财 push2 被沙盒代理挡；腾讯 qfq 偶发 WAF 501。故日K用新浪（不复权，绿联
  区间内无除权，已核 11-30/12-01 收盘与腾讯 qfq 完全一致），分钟K用新浪，
  快照用腾讯 qt。
- 只建目标标的，不覆盖已有文件（除非 --force）。
- 覆盖率闸门：日K<60 根 / 5F<100 根 / 30F<20 根 → 拒绝写盘（吸取 sector_funds 教训）。
- 原子写：先写 .tmp 再 rename。

用法：
  python3 scripts/ingest_stock.py 301606 --dry-run
  python3 scripts/ingest_stock.py 301606
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from pathlib import Path

try:
    import requests
except ImportError:
    sys.exit("需要 requests")

KB = Path(__file__).resolve().parents[1]
QDIR = KB / "wiki/06-invest/04-meta/quotes"
UA = {"User-Agent": "Mozilla/5.0"}
SINA = "https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData"
QT = "https://qt.gtimg.cn/q="

# 市场判定走唯一实现 lib_sec：920xxx 是北交所（bj），必须先判，否则被 "9" 吃掉误成 sh
# （2026-12-01 收录机器人21只实证：sh920579 新浪返回 null、腾讯返回 pv_none_match）
sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib_sec import market as _market  # noqa: E402

_MKT_PREFIX = {"SH": "sh", "SZ": "sz", "BJ": "bj"}


def secid(code: str) -> str:
    return _MKT_PREFIX[_market(code)] + str(code).zfill(6)


def fetch_day(code: str, n: int = 500) -> list[dict]:
    sid = secid(code)
    r = requests.get(SINA, params={"symbol": sid, "scale": "240", "ma": "no",
                                   "datalen": str(n)}, headers=UA, timeout=20)
    r.raise_for_status()
    out = []
    for x in r.json():
        out.append(dict(date=x["day"][:10], open=float(x["open"]), close=float(x["close"]),
                        high=float(x["high"]), low=float(x["low"]),
                        volume_lots=int(float(x["volume"]) / 100)))
    return out


def fetch_min(code: str, scale: int, n: int = 1488) -> list[dict]:
    sid = secid(code)
    r = requests.get(SINA, params={"symbol": sid, "scale": str(scale), "ma": "no",
                                   "datalen": str(n)}, headers=UA, timeout=20)
    r.raise_for_status()
    out = []
    for x in r.json():
        out.append(dict(dt=x["day"][:16], open=float(x["open"]), close=float(x["close"]),
                        high=float(x["high"]), low=float(x["low"]),
                        volume_lots=int(float(x["volume"]) / 100)))
    return out


def fetch_qt(code: str) -> dict:
    sid = secid(code)
    r = requests.get(QT + sid, headers=UA, timeout=15)
    r.encoding = "gbk"
    line = [x for x in r.text.split(";") if "~" in x]
    if not line:
        raise RuntimeError("qt 无返回")
    f = line[0].split("~")
    return dict(name=f[1], last=float(f[3]), prev=float(f[4]), open=float(f[5]),
                volume_lots=int(float(f[6])), pct=float(f[32]),
                high=float(f[33]), low=float(f[34]),
                amount_cny=float(f[37]) * 1e4,
                turnover=float(f[38]) if f[38] else None,
                circ_cap=float(f[44]) if len(f) > 44 else None,
                total_cap=float(f[45]) if len(f) > 45 else None,
                pe=float(f[39]) if len(f) > 39 else None,
                pb=float(f[46]) if len(f) > 46 else None)


def enrich_day(rows: list[dict], qt: dict) -> list[dict]:
    """补 amount_cny/amplitude_pct/pct；仅当日 amount 有 qt 真值，历史留空。"""
    out = []
    for i, r in enumerate(rows):
        prev = rows[i - 1]["close"] if i else qt["prev"]
        amp = round((r["high"] - r["low"]) / prev * 100, 2) if prev else None
        pct = round((r["close"] / prev - 1) * 100, 2) if prev else None
        amt = qt["amount_cny"] if r["date"] == qt.get("data_point") else None
        out.append({**r, "amount_cny": amt, "amplitude_pct": amp, "pct": pct})
    return out


def atomic_csv(path: Path, rows: list[dict], cols: list[str]) -> None:
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in cols})
    os.replace(tmp, path)


def atomic_json(path: Path, obj: dict) -> None:
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("code")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true", help="覆盖已存在文件")
    a = ap.parse_args()
    code = a.code

    targets = {QDIR / f"{code}-daily.csv", QDIR / f"{code}-m5.csv",
               QDIR / f"{code}-m30.csv", QDIR / f"{code}-snapshot.json"}
    exists = [p for p in targets if p.exists()]
    if exists and not a.force:
        print("已存在（未覆盖）:", [p.name for p in exists])
        if not all(p.exists() for p in targets):
            print("→ 缺少部分文件，将只补缺失项")
        else:
            print("→ 四类齐全，无需收录；如要重建加 --force")
            return

    print(f"[1/4] 日K {code} ...", flush=True)
    qt = fetch_qt(code)
    qt["data_point"] = None  # 由日K末日期填
    day = fetch_day(code)
    qt["data_point"] = day[-1]["date"] if day else None
    day = enrich_day(day, qt)
    print(f"  日K {len(day)} 根，末 {day[-1]['date'] if day else 'NONE'} 收 {day[-1]['close'] if day else '-'}", flush=True)

    print(f"[2/4] 5F/30F ...", flush=True)
    m5 = fetch_min(code, 5)
    m30 = fetch_min(code, 30)
    print(f"  5F {len(m5)} 根，30F {len(m30)} 根", flush=True)

    # 覆盖率闸门
    if len(day) < 60 or len(m5) < 100 or len(m30) < 20:
        raise RuntimeError(f"覆盖率不足，拒绝写盘: day={len(day)} m5={len(m5)} m30={len(m30)}")
    if day[-1]["close"] != qt["last"]:
        raise RuntimeError(f"日K末收 {day[-1]['close']} != 快照 {qt['last']}，口径不一致，拒绝写盘")

    snap = dict(code=code, name=qt["name"], secid=secid(code),
                fetch_time=None,
                snapshot=dict(name=qt["name"], last=qt["last"], high=qt["high"],
                              low=qt["low"], open=qt["open"], prev_close=qt["prev"],
                              pct=qt["pct"], volume_lots=qt["volume_lots"],
                              amount_cny=qt["amount_cny"],
                              mkt_cap_cny=qt["total_cap"] * 1e8 if qt["total_cap"] else None,
                              float_cap_cny=qt["circ_cap"] * 1e8 if qt["circ_cap"] else None,
                              pe_ttm=qt["pe"], pb=qt["pb"]),
                fund_flow_recent=None, indexes=None, sector_rank=None,
                units="价格元；成交量为手；金额为元；市值为元",
                data_point=qt["data_point"], date_fixes=[],
                source="sina_day+sina_min+tencent_qt（东财push2被沙盒代理挡，降级通道）",
                stale_fields=["fund_flow_recent", "indexes", "sector_rank"])

    if a.dry_run:
        print("[DRY-RUN] 未写盘。快照:", json.dumps(snap["snapshot"], ensure_ascii=False))
        return

    print("[3/4] 原子写盘 ...", flush=True)
    atomic_csv(QDIR / f"{code}-daily.csv", day,
               ["date", "open", "close", "high", "low", "volume_lots",
                "amount_cny", "amplitude_pct", "pct"])
    atomic_csv(QDIR / f"{code}-m5.csv", m5,
               ["dt", "open", "close", "high", "low", "volume_lots"])
    atomic_csv(QDIR / f"{code}-m30.csv", m30,
               ["dt", "open", "close", "high", "low", "volume_lots"])
    atomic_json(QDIR / f"{code}-snapshot.json", snap)
    print("[4/4] 完成:", [p.name for p in targets], flush=True)


if __name__ == "__main__":
    main()
