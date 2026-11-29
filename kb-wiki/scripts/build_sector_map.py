#!/usr/bin/env python3
"""赛道页 → 标的映射表（把 universe 落到 06-themes 的「关联标的」小节）。

为什么单独一步
    12 条赛道的「关联标的」此前是手工 dot 连接的 wikilink（"宁德时代 · 比亚迪 · 歌尔"），
    既看不出**谁在哪一层**（龙头/配套）、也看不出**为什么在这条赛道**，
    更看不出**哪些是港股/美股（本管线取不到数）**。82 条标的靠手维护必然漂移。

映射规则（写进表里，可核对）
    T1 + 已建标的页   → 链接 + 「全量数据包」
    T1 + 未建页       → 纯代码 + 「全量数据包（页待建）」
    T2                → 纯代码 + 「仅登记」
    非 A（港股/美股） → 纯代码 + 「本管线不取数」
    人工标注          → 原文里链了但不在 universe 的标的，追加到表尾保留，**不丢人工判断**

用法
    python3 scripts/build_sector_map.py --dry-run
    python3 scripts/build_sector_map.py            # 回写 10 个赛道页
"""
from __future__ import annotations

import argparse
import csv
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

INV = Path(__file__).resolve().parent.parent / "wiki" / "06-invest"
UNI = INV / "04-meta" / "universe" / "universe.csv"
THEMES = INV / "06-themes"
ASSETS = INV / "02-assets"
CST = timezone(timedelta(hours=8))
TAG = "SECTOR_MAP"

TIER_NOTE = {"T1": "全量数据包", "T2": "轻量包（行情/估值/均线/三大报表）"}
LINK_RE = re.compile(r"\[\[wiki/06-invest/02-assets/(\d{6})-[^|\]]*\|([^\]]+)\]\]")


def load_universe() -> dict[str, list[dict]]:
    if not UNI.exists():
        raise SystemExit("缺 universe.csv，先跑 scripts/build_universe.py")
    by: dict[str, list[dict]] = {}
    with UNI.open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            by.setdefault(r["sector"], []).append(r)
    # T1 在前，层内按代码排序（稳定性：重跑不抖动）
    for k in by:
        by[k].sort(key=lambda r: (r["tier"] != "T1", r["code"]))
    return by


def asset_pages() -> dict[str, str]:
    """已建标的页：code → 页面文件名（不含 .md）。"""
    out = {}
    for p in ASSETS.glob("*.md"):
        m = re.match(r"(\d{6})-(.+)", p.stem)
        if m:
            out[m.group(1)] = p.stem
    return out


def render(slug: str, rows: list[dict], pages: dict[str, str], origin: str) -> str:
    L = [f"<!-- {TAG}:BEGIN 由 scripts/build_sector_map.py 生成，勿手改 -->"]
    L.append("> [!NOTE] 下表由标的池自动生成（`04-meta/universe/universe.csv`）。"
             "「层级」= 取数深度：T1 跑全量数据包（行情/季报/分部/预期/估值/均线/缠论/比价/阶段/同业/机构/三源交叉），"
             "T2 跑轻量包（行情/估值/均线/三大报表）。**只做赛道→标的映射，不含买卖建议**（R1）。")
    L.append("")
    L.append("| 层级 | 标的 | 代码 | 在赛道里的角色（转述，非原创判断） | 数据状态 |")
    L.append("|:----:|------|:----:|-----------------------------------|----------|")

    seen_codes = set()
    for r in rows:
        code, name, tier = r["code"], r["name"], r["tier"]
        seen_codes.add(code)
        if r["non_a"] == "True":
            tier_s, link, state = "非 A", name, "港股/美股，本管线不取数"
        else:
            tier_s = tier
            if code in pages:
                link = f"[[wiki/06-invest/02-assets/{pages[code]}\\|{name}]]"
                state = f"{TIER_NOTE[tier]}（页已建）"
            else:
                link = name
                state = f"{TIER_NOTE[tier]}（页待建）"
        role = r["role"].replace("|", "/")
        # 只有真正需要人工确认的才打 ⚠️；「显式登记」是说明不是告警
        note = ""
        if r.get("note"):
            tag = "⚠️ " if "需人工确认" in r["note"] else ""
            note = f" · {tag}{r['note']}"
        L.append(f"| {tier_s} | {link} | `{code}` | {role}{note} | {state} |")

    # 人工标注：原文链了但不在 universe 的标的 → 保留，不当垃圾删掉
    extra = [m for m in LINK_RE.finditer(origin) if m.group(1) not in seen_codes]
    if extra:
        L.append("")
        L.append("**人工补充（原文已有映射，未进标的池 → 待确认是否纳入取数）**")
        L.append("")
        for m in extra:
            code, label = m.group(1), m.group(2)
            p = pages.get(code)
            link = f"[[wiki/06-invest/02-assets/{p}\\|{label}]]" if p else label
            L.append(f"- {link}（`{code}`）")
    L.append(f"<!-- {TAG}:END -->")
    return "\n".join(L)


def patch(page: Path, block: str, dry: bool) -> str:
    text = page.read_text(encoding="utf-8")
    m = re.search(r"^## 关联标的\s*\n(.*?)(?=^## )", text, re.S | re.M)
    if not m:
        return "无「## 关联标的」小节"
    origin = m.group(1)
    new_sec = f"## 关联标的\n\n{block}\n\n"
    text = text[: m.start()] + new_sec + text[m.end():]
    if not dry:
        page.write_text(text, encoding="utf-8")
    return f"已写入（原 {len(origin.strip().splitlines())} 行 → {block.count(chr(10)) + 1} 行）"


def render_asset_index(uni: dict[str, list[dict]], pages: dict[str, str]) -> str:
    """02-assets/_index 的个股段：按赛道分组，只列已建页 + 未建页的 T1。"""
    L = ["<!-- ASSET_INDEX:BEGIN 由 scripts/build_sector_map.py --index 生成，勿手改 -->",
         "> [!NOTE] 按赛道分组，**只列已建页的标的**。"
         "**T1** = 全量数据包（11 类派生数据）；**T2** = 轻量包（行情/估值/均线/三大报表）+ 数据骨架页。"
         "未建页的 T2 只登记在 `04-meta/universe/universe.csv`，不在本表 —— "
         "索引缺某只不代表池里没有它，只代表还没建页。", ""]
    have = set(pages)
    for slug, rows in uni.items():
        built = [r for r in rows if r["code"] in have]
        if not built:
            continue
        cn = rows[0]["sector_cn"]
        L.append(f"**{cn}**")
        for r in built:
            # 角色原先按「（」截断，但 L3 标的的 role 是「L3 关联度：直接（域控）。…」，
            # 一截就只剩「L3 关联度：直接」，把最关键的环节名砍掉了。改按长度收口。
            role = r["role"].replace("|", "/").strip()
            if len(role) > 42:
                role = role[:42].rstrip("，。、 ") + "…"
            L.append(f"- [[wiki/06-invest/02-assets/{pages[r['code']]}\\|{r['code']} {r['name']}]]"
                     f" · {'T1' if r['tier'] == 'T1' else 'T2'} · {role}")
        L.append("")
    # 有页但不在赛道池的标的（如基准标的歌尔：先有页、后建池）→ 单列，别让它们从索引里消失
    in_uni = {r["code"] for rs in uni.values() for r in rs}
    orphans = [c for c in have if c not in in_uni]
    if orphans:
        L += ["**未进赛道池的已建页**（先有页、后建池，或跨赛道基准标的）"]
        for c in sorted(orphans):
            L.append(f"- [[wiki/06-invest/02-assets/{pages[c]}\\|{pages[c]}]]")
        L.append("")
    pending = [r for rs in uni.values() for r in rs
               if r["code"] not in have and r["non_a"] == "False" and r["tier"] == "T1"]
    if pending:
        L += ["**T1 待建页**：" + "、".join(f"{r['name']}({r['code']})" for r in pending), ""]
    L.append(f"<!-- ASSET_INDEX:END -->")
    return "\n".join(L)


def patch_index(block: str, dry: bool) -> str:
    page = ASSETS / "_index.md"
    if not page.exists():
        return "缺 02-assets/_index.md"
    text = page.read_text(encoding="utf-8")
    m = re.search(r"^## 个股\s*\n(.*?)(?=^## )", text, re.S | re.M)
    if not m:
        return "无「## 个股」小节"
    text = text[: m.start()] + f"## 个股\n\n{block}\n\n" + text[m.end():]
    if not dry:
        page.write_text(text, encoding="utf-8")
    return "已写入"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--index", action="store_true", help="同时刷新 02-assets/_index 的个股段")
    args = ap.parse_args()
    uni = load_universe()
    pages = asset_pages()
    print(f"标的池 {sum(len(v) for v in uni.values())} 条 / {len(uni)} 赛道｜已建标的页 {len(pages)} 个\n")

    miss = []
    for slug, rows in uni.items():
        page = THEMES / f"{slug}.md"
        if not page.exists():
            miss.append(slug)
            print(f"  ✗ {slug}: 赛道页不存在")
            continue
        text = page.read_text(encoding="utf-8")
        mm = re.search(r"^## 关联标的\s*\n(.*?)(?=^## )", text, re.S | re.M)
        origin = mm.group(1) if mm else ""
        block = render(slug, rows, pages, origin)
        res = patch(page, block, args.dry_run)
        t1 = sum(1 for r in rows if r["tier"] == "T1" and r["non_a"] == "False")
        print(f"  ✓ {slug:20s} {len(rows):2d} 条（A股T1 {t1}）  {res}")
    if args.index:
        res = patch_index(render_asset_index(uni, pages), args.dry_run)
        print(f"\n  ✓ 02-assets/_index 个股段：{res}")
    print(f"\n完成 {len(uni) - len(miss)}/{len(uni)}｜{datetime.now(CST).strftime('%H:%M:%S')}")
    if args.dry_run:
        print("（--dry-run：未落盘）")


if __name__ == "__main__":
    main()
