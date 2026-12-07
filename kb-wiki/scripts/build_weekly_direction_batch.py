#!/usr/bin/env python3
"""个股 + 指数周线方向指标批量计算（纯本地日K派生，可入 daily_refresh 调度）。

背景
    build_weekly_direction.py 是单码工具，daily_refresh 若按 per_code 调 165+4 次，
    既慢又把「一次全池重算」拆成几百个进程。本脚本一次遍历全部：
      - 个股：04-meta/quotes/{code}-daily.csv（东财/新浪补数通道）
      - 指数：04-meta/indexes/{code}-ohlcv.csv
    复用 build_weekly_direction.compute，判据完全一致，不复制阈值。

产出
    04-meta/weekly-direction/{code}.json       逐只（与单码脚本同格式）
    04-meta/weekly-direction/ranking.csv       全池排名（方向分→量能比→数量差）
    13-market-views/stock-weekly-direction.md  只读视图

守界：只判方向不荐股（R1/R6）；排名是机械排序不是买卖建议。
"""
from __future__ import annotations

import csv
import io
import json
import sys
from pathlib import Path

KB = Path(__file__).resolve().parents[1]
INV = KB / "wiki" / "06-invest"
META = INV / "04-meta"
QDIR = META / "quotes"
IDXDIR = META / "indexes"
OUT = META / "weekly-direction"
UNIVERSE = META / "universe" / "universe.csv"
VIEW = INV / "13-market-views" / "stock-weekly-direction.md"

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_weekly_direction as bwd  # noqa: E402

INDEX_NAMES = {"000001": "上证指数", "000300": "沪深300", "399001": "深证成指", "399006": "创业板指"}


def targets() -> list[tuple[str, str, str]]:
    """返回 [(code, name, kind), ...]。"""
    out = []
    with UNIVERSE.open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r.get("non_a") == "False":
                out.append((r["code"], r.get("name") or r["code"], "stock"))
    for code, name in INDEX_NAMES.items():
        out.append((code, name, "index"))
    return out


def load(code: str, kind: str) -> list[dict]:
    p = (IDXDIR if kind == "index" else QDIR) / (
        f"{code}-ohlcv.csv" if kind == "index" else f"{code}-daily.csv")
    if not p.exists():
        return []
    with p.open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    return [r for r in rows if r.get("date") and r.get("close")]


def main() -> int:
    rows = []
    built = 0
    missing = []
    for code, name, kind in targets():
        daily = load(code, kind)
        if not daily:
            missing.append(f"{code}({kind}) 无日K")
            continue
        bars = bwd.aggregate_weekly(daily)
        if len(bars) < 12:
            missing.append(f"{code}({kind}) 周K不足({len(bars)})")
            continue
        res = bwd.compute(bars, name)
        # 与单码脚本同格式：补 built_at 便于追溯（compute 不写该字段）
        res["built_at"] = bwd.now_iso()
        res["kind"] = kind
        p = OUT / f"{code}.json"
        p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        built += 1
        rows.append({
            "code": code, "name": name, "kind": kind,
            "as_of": res["as_of"], "week": res["current_week"]["week"],
            "anchor_week": res["anchor"]["week"], "anchor_kind": res["anchor"]["kind"],
            "weeks_back": res["anchor"]["weeks_back"],
            "red": res["window"]["red"], "green": res["window"]["green"],
            "share_diff_pct": res["window"]["share_diff_pct"],
            # 无绿K时 ratio=inf，json 落盘为 null；排序按 0 处理，视图显 —
            "vol_ratio": res["volume"]["ratio"] if isinstance(res["volume"]["ratio"], (int, float)) and res["volume"]["ratio"] != float("inf") else None,
            "score": res["score"]["total"], "label": res["score"]["label"],
        })

    OUT.mkdir(parents=True, exist_ok=True)
    rows.sort(key=lambda r: (-r["score"], -(r["vol_ratio"] or 0), -r["share_diff_pct"]))
    rank = OUT / "ranking.csv"
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0]) if rows else ["code"], lineterminator="\n")
    w.writeheader(); w.writerows(rows)
    rank.write_text(buf.getvalue(), encoding="utf-8-sig")

    VIEW.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "---",
        'title: "个股与指数周线方向（低点周→当前周 红K/绿K + 量能结构）"',
        "tags: [kind:view, invest:equity, meta:navigation]",
        "created: 2026-12-02", "updated: 2026-12-02",
        "status: published", "type: overview", "layer: L5", "domain: general", "member: family",
        "confidence: high", "generated_by: scripts/build_weekly_direction_batch.py", "---", "",
        "# 个股与指数周线方向", "",
        "> [!NOTE] 由 `scripts/build_weekly_direction_batch.py` 从本地日K聚合周K后重算，"
        "判据见 [[wiki/06-invest/03-foundation/weekly-direction-indicator]]。只判方向、不荐股（R1/R6）。", "",
        f"> 覆盖 {built} 只（个股 {sum(1 for r in rows if r['kind']=='stock')} / "
        f"指数 {sum(1 for r in rows if r['kind']=='index')}）｜"
        f"数据时点 {max((r['as_of'] for r in rows), default='—')}｜排序=方向分→量能比→数量占比差（机械排序）。", "",
        "| 代码 | 名称 | 类型 | 方向分 | 判读 | 低点周 | 距今周 | 红:绿 | 数量差 | 量能比 | 时点 |",
        "|:--|:--|:--|:--:|:--|:--|:--:|:--:|:--:|:--:|:--|",
    ]
    for r in rows:
        lines.append(f"| {r['code']} | {r['name']} | {'指数' if r['kind']=='index' else '个股'} | "
                     f"{r['score']:+d} | {r['label']} | {r['anchor_week']} | {r['weeks_back']} | "
                     f"{r['red']}:{r['green']} | {r['share_diff_pct']:+.1f}pct | "
                     f"{('%.3f' % r['vol_ratio']) if r['vol_ratio'] is not None else '—'} | {r['as_of']} |")
    if missing:
        lines += ["", "## 未纳入", "", "（本地日K缺失或周K样本 < 12，不臆造）", ""]
        lines += [f"- {m}" for m in missing[:20]]
        if len(missing) > 20:
            lines.append(f"- 另 {len(missing)-20} 只")
    lines += ["", "## 关联", "",
              "- [[wiki/06-invest/03-foundation/weekly-direction-indicator|方法页]] · "
              "[[wiki/06-invest/13-market-views/sector-weekly-direction|板块周线]] · "
              "[[wiki/06-invest/13-market-views/global-index-weekly-direction|全球指数周线]]", ""]
    VIEW.write_text("\n".join(lines), encoding="utf-8")

    print(f"周线方向批量完成：{built} 只（个股 {sum(1 for r in rows if r['kind']=='stock')} / "
          f"指数 {sum(1 for r in rows if r['kind']=='index')}）｜未纳入 {len(missing)}"
          f"｜时点 {max((r['as_of'] for r in rows), default='—')}")
    print(f"排名 → {rank.relative_to(KB)}")
    print(f"视图 → {VIEW.relative_to(KB)}")
    if missing:
        print("未纳入（前10）：" + "; ".join(missing[:10]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
