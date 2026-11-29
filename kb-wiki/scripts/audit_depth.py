#!/usr/bin/env python3
"""标的深度审计 —— 量化「22 只标的的数据产品，比基准页差多少」。

为什么需要它：数据域（04-meta/*）齐全 ≠ 页面能用来判断。真正拉开差距的是
「页面里有没有把数据变成判断的那几节」。这个脚本把两件事都数出来：
  1. 数据域覆盖：每只标的在各数据域有没有产物；
  2. 页面深度：每只标的的页面有没有那 23 个维度、有多少条真锚点。

三个必须守住的口径（上一轮踩过，写死在这里）：

  A. 技术面不在 02-assets 里。缠论/均线内容在 12-stock-views/{code}-*.md
     与 10-chan/02-tracking/ 下。只看 02-assets 的标题会把基准页误判成
     「技术面 0/2」—— 于是得出完全相反的结论（基准页最差）。
     所以标题必须跨这三处合并再匹配。

  B. 文件后缀不可硬编码。同一域存在 .csv 与 .json 两份（如 valuation 同时有
     band.csv / band.json，ma 有 ma.csv / ma.json），硬编码后缀会让统计静默漏项。
     一律用 {code}-* 前缀判定。

  C. 锚点只数「真 id」。表格首列是 `backtick_id` 或 snake_case 才算建成；
     `—` 表示待建，`id` 是表头。把待建算成建成，会让「有多少判断被验证过」
     这个指标彻底失效。

用法：
    python3 scripts/audit_depth.py              # 打印报告
    python3 scripts/audit_depth.py --json       # 机器可读
    python3 scripts/audit_depth.py --write      # 回填 depth-audit.md 的 AUTO 区
    python3 scripts/audit_depth.py --base 002273  # 换基准（默认 002241 歌尔）
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INV = ROOT / "wiki" / "06-invest"
META = INV / "04-meta"
ASSETS = INV / "02-assets"
VIEWS = INV / "12-stock-views"
CHAN = INV / "10-chan" / "02-tracking"
PAGE = META / "depth-audit.md"

# ---------------------------------------------------------------- 数据域
# (显示名, 目录, 判定方式)
#   per-code : 目录内存在 {code}-* 即算有
#   pooled   : 合并单表，文件正文里出现 code 才算有
DOMAINS: list[tuple[str, str, str]] = [
    ("行情", "quotes", "per-code"),
    ("季度序列", "quarters", "per-code"),
    ("估值分位", "valuation", "per-code"),
    ("均线", "ma", "per-code"),
    ("缠论", "chan-structure", "per-code"),
    ("同业对比", "comparison", "per-code"),
    ("阶段判定", "market-stage", "per-code"),
    ("同业经营", "peer-ops", "per-code"),
    ("乾坤信号", "qiankun-signals", "per-code"),
    ("分部收入", "segments", "per-code"),
    ("存货结构", "inventory", "per-code"),
    ("一致预期", "consensus", "per-code"),
    ("机构持仓", "institution", "per-code"),
    ("事件", "events", "per-code"),
    ("客户集中", "orders", "per-code"),
    ("股东户数", "holder/holder.csv", "pooled"),
    ("资本行为", "insider/insider.csv", "pooled"),
    # 员工：数据在 workforce.csv（22 只）；hiring-checklist.csv 只是 002241 的
    # 人工核对清单，用它会算出「员工 1/22」这种假缺口 —— 选错文件比没数据更误导。
    ("员工", "workforce/workforce.csv", "pooled"),
]

# ---------------------------------------------------------------- 页面维度
# 6 组 23 项。None = 特殊判定（锚点），字符串 = 标题正则。
DIMS: list[tuple[str, list]] = [
    ("技术面", [r"缠论", r"均线与市场阶段|^##.*均线"]),
    ("财务序列", [r"季度序列", r"十年财务序列|十年序列", r"研发投入"]),
    ("结构拆解", [r"收入驱动因子|驱动因子", r"成本结构", r"业务结构演变",
                  r"客户集中|客户与供应商"]),
    ("估值筹码", [r"估值历史分位|估值位置", r"同业经营横比", r"筹码结构",
                  r"三源交叉验证"]),
    ("人工判断", ["ANCHORS", r"观察结论", r"订单可见度",
                  r"人事与利益|股权激励", r"时间线|关键节点"]),
    ("元信息", [r"^##\s*基本信息", r"^##\s*(关键财务|核心财务)", r"财务节奏",
                r"相关事件", r"赛道归属|赛道映射"]),
]
DIM_TOTAL = sum(len(v) for _, v in DIMS)

# 正则之外的「人话名字」，用于输出「到底缺哪一项」
DIM_LABELS = [
    ["缠论结构", "均线与市场阶段"],
    ["季度序列", "十年财务序列", "研发投入序列"],
    ["收入驱动因子", "成本结构", "业务结构演变", "客户集中度"],
    ["估值历史分位", "同业经营横比", "筹码结构", "三源交叉验证"],
    ["至少 1 条验证锚点", "观察结论", "订单可见度", "人事与利益", "历史时间线"],
    ["基本信息", "关键财务", "财务节奏", "相关事件", "赛道归属"],
]

# 这两域只对部分标的开放是有意的（config/refresh-scope.yaml 里 scope: fixed，
# 只解析 6 只的手工 PDF 附注）。把它们算成「个别标的的缺口」会误导优先级 ——
# 16 只都缺同一项时，那是设计边界，不是 16 个待办。
BY_DESIGN = {"存货结构", "客户集中"}

ANCHOR_SEC = re.compile(r"^## 判断与验证锚点\s*$(.*?)(?=^## |\Z)", re.M | re.S)
REAL_ID = re.compile(r"^[a-z_][a-z0-9_]*$")


def count_anchors(text: str) -> int:
    """只数真 id：`backtick` 或 snake_case，且不是表头/待建标记。"""
    m = ANCHOR_SEC.search(text)
    if not m:
        return 0
    n = 0
    for line in m.group(1).splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 3 or set(cells[0]) <= set("-: "):
            continue
        head = cells[0].strip("`").strip()
        if head in ("id", "—", "", "-"):
            continue
        if cells[0].startswith("`") or REAL_ID.match(head):
            n += 1
    return n


def headings(text: str) -> str:
    return "\n".join(l for l in text.splitlines() if l.startswith("#"))


PENDING_MARK = "⏳ **待人工**"


def is_shell_body(body: str) -> bool:
    """待填节只看**节首两个非空行**。

    脚本生成的待填节（NOTICE / MANUAL）首行固定是 `> ⏳ **待人工**：…`，
    用 `PENDING_MARK in body` 判会把深页整节误伤 —— 航发动力「订单可见度」里
    有 4 张真表 + 1 行「某项待核」的 ⏳，整节实际是全场最深的一节，
    却因为那一行被算成「待填」。判据收紧到节首，才分得清「没有」和「差一项」。
    """
    head = [l for l in body.splitlines() if l.strip()][:2]
    return any(PENDING_MARK in l for l in head)


def split_sections(text: str) -> list[tuple[str, str]]:
    """按 `## ` 切出 (标题, 正文)。

    为什么要切：光数标题会把「占位节」也算成已有维度。
    `build_page_depth.py` 给无法自动化的节统一写了 `> ⏳ **待人工**：…` 首行，
    这里据此把它扣出来 —— 否则补齐后每页都是 23/23，审计立刻失去意义。
    """
    parts = re.split(r"^(##\s+.+)$", text, flags=re.M)
    out = []
    for i in range(1, len(parts) - 1, 2):
        title = parts[i].lstrip("#").strip()
        body = parts[i + 1]
        out.append((title, body))
    return out


def collect() -> dict:
    assets = {p.name.split("-")[0]: p for p in ASSETS.glob("[0-9]*.md")}
    views = {p.name.split("-")[0]: p for p in VIEWS.glob("[0-9]*.md")}
    name_of = {}
    for code, p in assets.items():
        name_of[code] = p.stem.split("-", 1)[1] if "-" in p.stem else p.stem

    def domain_hit(disp: str, rel: str, kind: str, code: str) -> bool:
        target = META / rel
        if kind == "pooled":
            if not target.exists():
                return False
            try:
                return code in target.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                return False
        if not target.is_dir():
            return False
        return any(target.glob(f"{code}-*"))

    rows = []
    for code in sorted(assets):
        texts = [assets[code].read_text(encoding="utf-8")]
        # A. 技术面/视图层必须合并进来
        if code in views:
            texts.append(views[code].read_text(encoding="utf-8"))
        for f in CHAN.glob(f"*{code}*"):
            texts.append(f.read_text(encoding="utf-8"))
        blob = "\n".join(texts)
        heads = headings(blob)
        anchors = max([count_anchors(t) for t in texts] + [0])

        sections = split_sections(blob)
        dims: dict[str, int] = {}
        dim_missing: list[str] = []
        shell: list[str] = []
        for gi, (group, pats) in enumerate(DIMS):
            n = 0
            for pi, pat in enumerate(pats):
                label = DIM_LABELS[gi][pi]
                if pat == "ANCHORS":
                    ok = anchors > 0
                else:
                    # ok 仍按「全部标题行」判定 —— 有些维度落在 ### 子标题里
                    # （歌尔的业务结构节就是 ### 级），只看 ## 会漏。
                    ok = bool(re.search(pat, heads, re.M))
                    if ok:
                        # shell 按 ## 节正文判定，### 的内容包含在父节里
                        matched = [b for t, b in sections if re.search(pat, t, re.M)]
                        if any(is_shell_body(b) for b in matched):
                            shell.append(label)
                if ok:
                    n += 1
                else:
                    dim_missing.append(label)
            dims[group] = n
        total = sum(dims.values())

        doms = {d: domain_hit(d, rel, kind, code)
                for d, rel, kind in DOMAINS}
        rows.append({
            "code": code,
            "name": name_of.get(code, code),
            "page_lines": len(texts[0].splitlines()),
            "has_view": code in views,
            "anchors": anchors,
            "dims": dims,
            "dim_total": total,
            "dim_missing": dim_missing,
            "dim_shell": shell,
            "dim_filled": total - len(shell),
            "domain_hits": sum(doms.values()),
            "domain_missing": [d for d, ok in doms.items() if not ok],
        })
    return {"rows": rows, "n_domains": len(DOMAINS)}


def cluster_signature(rows: list[dict]) -> list[dict]:
    """按「维度命中签名」聚类 —— 同一签名 = 同一模板产出。

    这是本审计的结论出口：16 只骨架页缺口完全一致时，它不是 16 个问题，
    而是 1 个模板缺几组。按只数修会做 16 倍无用功。
    """
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        sig = tuple((g, r["dims"][g]) for g, _ in DIMS)
        groups[sig].append(r)
    out = []
    for sig, members in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        out.append({
            "names": [m["name"] for m in members],
            "count": len(members),
            "dims": dict(sig),
            "total": sum(v for _, v in sig),
            "filled": min(m["dim_filled"] for m in members),
        })
    return out


def render(data: dict, base_code: str) -> str:
    rows = data["rows"]
    base = next((r for r in rows if r["code"] == base_code), rows[0])
    n_dom = data["n_domains"]
    L: list[str] = []

    # ---- 概览
    deep = [r for r in rows if r["dim_total"] >= 19]
    skeleton = [r for r in rows if r["anchors"] == 0]
    L.append("### A.1 概览")
    L.append("")
    L.append(f"- 标的页 **{len(rows)}** 只；维度满额 **{DIM_TOTAL}** 项"
             f"（{len(DIMS)} 组）；数据域 **{n_dom}** 项")
    L.append(f"- 基准 **{base['name']} {base['code']}**："
             f"维度 **{base['dim_total']}/{DIM_TOTAL}**（实填 {base['dim_filled']}）、"
             f"锚点 **{base['anchors']}**、数据域 **{base['domain_hits']}/{n_dom}**、"
             f"页面 {base['page_lines']} 行")
    filled_avg = sum(r["dim_filled"] for r in rows) / len(rows)
    L.append(f"- 全池实填均值 **{filled_avg:.1f}/{DIM_TOTAL}**；"
             f"待填节共 **{sum(len(r['dim_shell']) for r in rows)}** 处"
             f"（无法自动化的判断类，标 `⏳ 待人工`，不计入实填）")
    L.append(f"- 深页（≥19 项）**{len(deep)}** 只："
             + "、".join(f"{r['name']}({r['dim_total']})" for r in
                         sorted(deep, key=lambda r: -r["dim_total"])))
    L.append(f"- 零锚点页 **{len(skeleton)}** 只"
             + ("（全部停在同一档，见 A.4 聚类）" if skeleton else ""))
    L.append("")

    # ---- 数据域
    L.append("### A.2 数据域覆盖")
    L.append("")
    L.append("| 数据域 | 覆盖 | 缺口 |")
    L.append("|--------|:----:|------|")
    for d, _, kind in DOMAINS:
        hit = [r for r in rows if d not in r["domain_missing"]]
        lack = [r["name"] for r in rows if d in r["domain_missing"]]
        tag = "（汇总单表）" if kind == "pooled" else ""
        if d in BY_DESIGN:
            tag += " · 设计限定"
            L.append(f"| {d}{tag} | {len(hit)}/{len(rows)} | "
                     f"其余 {len(lack)} 只按 `scope: fixed` 不做（设计选择，非缺口） |")
            continue
        L.append(f"| {d}{tag} | {len(hit)}/{len(rows)} | "
                 f"{'—' if not lack else '、'.join(lack)} |")
    L.append("")

    # ---- 页面深度
    L.append("### A.3 页面维度")
    L.append("")
    L.append("| 代码 | 名称 | 视图页 | 维度 | " +
             " | ".join(g for g, _ in DIMS) + " | 锚点 | 实填 | 缺 |")
    L.append("|---|:--:|:--:|:--:|" + ":--:|" * len(DIMS) + ":--:|:--:|------|")
    for r in sorted(rows, key=lambda r: (-r["dim_total"], -r["anchors"], r["code"])):
        cells = " | ".join(f"{r['dims'][g]}/{len(p)}" for g, p in DIMS)
        miss = "、".join(r["dim_missing"]) or "—"
        shell = f"+{len(r['dim_shell'])} 待填" if r["dim_shell"] else "—"
        L.append(f"| {r['code']} | {r['name']} | {'✓' if r['has_view'] else '—'} | "
                 f"**{r['dim_total']}/{DIM_TOTAL}** | {cells} | {r['anchors']} | "
                 f"**{r['dim_filled']}** | {miss} |")

    L.append("")

    # ---- 聚类
    L.append("### A.4 同模板缺口聚类")
    L.append("")
    L.append("按「维度命中签名」分组 —— 同一签名即同一模板产出，缺口是**模板的**，不是个体的。")
    L.append("")
    L.append("| 只数 | 维度 | 实填 | 标的 | 该组缺失的维度 |")
    L.append("|:----:|:----:|:----:|---|---|")
    for c in cluster_signature(rows):
        lack = [f"{g}({c['dims'][g]}/{len(dict(DIMS)[g])})"
                for g, _ in DIMS if c["dims"][g] < len(dict(DIMS)[g])]
        names = "、".join(c["names"][:6]) + (f" 等 {c['count']} 只" if c["count"] > 6 else "")
        L.append(f"| {c['count']} | {c['total']}/{DIM_TOTAL} | {c['filled']} | {names} | "
                 f"{'、'.join(lack) if lack else '—（满额）'} |")
    L.append("")

    # ---- 单例缺口（只影响个别标的）
    real_lack = [(r, [d for d in r["domain_missing"] if d not in BY_DESIGN])
                 for r in rows]
    real_lack = [(r, ds) for r, ds in real_lack if ds]
    L.append("### A.5 个别缺口（非模板、非设计限定）")
    L.append("")
    if real_lack:
        for r, ds in real_lack:
            L.append(f"- **{r['name']} {r['code']}** 缺：{'、'.join(ds)}")
    else:
        L.append(f"- 无。除 `存货结构`/`客户集中` 两项设计限定外，{len(rows)} 只标的数据域**零缺口** —— "
                 "数据层不是瓶颈，瓶颈在 A.3/A.4 的页面维度。")
    L.append("")

    L.append(f"> 生成于 {datetime.now().strftime('%Y-%m-%d %H:%M')}　"
             f"复现：`python3 scripts/audit_depth.py`")
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="002241", help="基准代码（默认 002241 歌尔）")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--write", action="store_true", help="回填 depth-audit.md 的 AUTO 区")
    args = ap.parse_args()

    data = collect()
    if not data["rows"]:
        sys.exit(f"未找到标的页：{ASSETS}")

    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0

    body = render(data, args.base)

    if args.write:
        if not PAGE.exists():
            sys.exit(f"页面不存在：{PAGE}（先建页，或用 --json 直接看）")
        s = PAGE.read_text(encoding="utf-8")
        start, end = "<!-- AUTO:DEPTH:START -->", "<!-- AUTO:DEPTH:END -->"
        if start not in s or end not in s:
            sys.exit(f"页面缺标记 {start} / {end}")
        head, rest = s.split(start, 1)
        _, tail = rest.split(end, 1)
        PAGE.write_text(head + start + "\n" + body + "\n" + end + tail,
                        encoding="utf-8")
        print(f"已回填 {PAGE.relative_to(ROOT)}")
        return 0

    print(body)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
