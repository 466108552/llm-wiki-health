#!/usr/bin/env python3
"""外部 ETF 锚点方案 → 逐条代码核验（把"看起来对"变成"接口可验证"）。

为什么需要这一步
    2026-11-29 收到一份「申万一级 → 12 赛道 → 个股 → ETF 锚点」的整理稿，
    33 条锚点里 6 条有问题，其中最危险的不是拼写错，而是**品类根本不存在**：

        核电ETF（561260）     → 561260 实为「能源ETF工银」，全市场名称含「核电」的 ETF = 0
        半导体材料ETF（159516）→ 159516 实为「半导体设备ETF国泰」，材料与设备是两个环节
        数据中心ETF（159729）  → 159729 实为「互联网ETF汇添富」，IDC ≠ 互联网
        新能源车ETF（159797）  → 159797 实为「医疗器械ETF汇添富」，方向完全相反

    这类错误的杀伤力在于：**代码是真的、能查到行情、看起来完全正常**，
    只有把「代码 → 实际名称」这张表拉出来对一遍才会暴露。
    一旦写进知识库，后面所有"看核电ETF走势验证聚变景气"的分析全部建立在别的东西上。

核验口径（两条硬断言，均可自动判定）
    1. 代码存在性：claim_code 必须在 ETF 全集表（1684 只）里，否则直接判「代码不存在」
    2. 名称一致性：接口实际名称需包含声称名称的核心词（去「ETF」/空格后），否则判「名称不符」
       —— 但「名称不符」不等于不可用，需人工区分「同义改名」与「张冠李戴」，
          故最终 verdict 取人工在 config 里的判定，脚本只做**冲突检测**：
          人工标 ✅ 但名称对不上 → 输出 ⚠️冲突，强制复核。

数据源
    config/etf-anchors-audit.csv          人工核验清单（claim_code / claim_name / verdict / correct_code / note）
   04-meta/sectors/etf-theme-map.csv      ETF 全集真值（scripts/fetch_sector_funds.py --rebuild-etf 产出）
   名称与规模**一律从接口表回填**，不接受手录 —— 手录时 512170 被写成 0 亿（实为 228.96 亿）、
   159997 被写成 0.61 亿（实为 10.13 亿），凭记忆写数字必错。

产出
    wiki/06-invest/04-meta/sectors/etf-code-audit.md

守 R1：只做代码与品类的存在性核验，不含任何配置或买卖建议。
守 R3：规模带单位与取数时点。

用法
    python3 scripts/build_etf_anchors.py
    python3 scripts/build_etf_anchors.py --dry-run
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path

KB_ROOT = Path(__file__).resolve().parents[1]
INV = KB_ROOT / "wiki" / "06-invest"
META = INV / "04-meta"
OUT = META / "sectors"
ETF_MAP = OUT / "etf-theme-map.csv"
AUDIT_CSV = KB_ROOT / "config" / "etf-anchors-audit.csv"
AUDIT_MD = OUT / "etf-code-audit.md"
CST = timezone(timedelta(hours=8))


def now_iso() -> str:
    return datetime.now(CST).replace(microsecond=0).isoformat()


def rows_of(p: Path) -> list[dict]:
    with p.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def core(name: str) -> str:
    """名称核心词：去掉 ETF/空格/基金公司后缀噪音，用于一致性比对。"""
    s = (name or "").replace(" ", "").replace("ETF", "").replace("etf", "")
    return s


def check(claim: dict, etf: dict[str, dict]) -> dict:
    """单条核验：返回接口真值 + 自动判定 + 与人工判定的冲突标记。"""
    code = claim["claim_code"].strip()
    real = etf.get(code)
    manual = claim["verdict"].strip()
    if real is None:
        auto = "❌代码不存在"
    elif core(claim["claim_name"]) and core(claim["claim_name"]) in core(real["name"]):
        auto = "✅名称一致"
    else:
        auto = "⚠️名称不符"
    # 冲突检测：人工说"一致"但接口名称对不上 → 必须重新看
    conflict = manual.startswith("✅") and auto != "✅名称一致"
    return {
        "claim_code": code,
        "claim_name": claim["claim_name"],
        "source": claim.get("source", ""),
        "actual_name": real["name"] if real else "【该代码不在 ETF 全集内】",
        "actual_scale_yi": float(real["scale_yi"]) if real and real.get("scale_yi") else None,
        "themes": real.get("themes", "") if real else "",
        "auto": auto,
        "manual": manual,
        "conflict": conflict,
        "correct_code": (claim.get("correct_code") or "").strip(),
        "note": claim.get("note", ""),
    }


def yi(v: float | None) -> str:
    if v is None:
        return "—"
    return f"{v:.2f}" if v < 1 else f"{v:.0f}"


def render(items: list[dict], etf: dict[str, dict], etf_total: int) -> str:
    stamp = now_iso()
    n = len(items)
    ok = [x for x in items if x["manual"].startswith("✅")]
    warn = [x for x in items if x["manual"].startswith("⚠️")]
    bad_missing = [x for x in items if "品类不存在" in x["manual"]]
    bad_wrong = [x for x in items if "方向错" in x["manual"]]
    bad = bad_missing + bad_wrong
    conflicts = [x for x in items if x["conflict"]]

    L = []
    L.append("---")
    L.append('title: "ETF 锚点代码核验 — 外部方案 33 条锚点的逐条对账"')
    L.append("aliases: [ETF代码核验, 锚点核验, etf-code-audit]")
    L.append("tags: [kind:index, invest:foundation, meta:decision]")
    L.append(f"created: {stamp[:10]}")
    L.append(f"updated: {stamp[:10]}")
    L.append("status: published")
    L.append("type: index")
    L.append("layer: L4")
    L.append("domain: meta")
    L.append("confidence: high")
    L.append("generated_by: scripts/build_etf_anchors.py")
    L.append("---")
    L.append("")
    L.append("# ETF 锚点代码核验")
    L.append("")
    L.append("> [!NOTE] 2026-11-29 收到一份「申万一级 → 12 赛道 → 个股 → ETF 锚点」的整理稿，"
             "本文把稿子里 **33 条 ETF 锚点**逐条拉到接口上对账。"
             "核验对象只有一件事：**这个六位码，真的是这个名字的基金吗？**")
    L.append(">")
    L.append("> 不做配置建议（R1）。核验清单在 `config/etf-anchors-audit.csv`，"
             "名称与规模一律从 `04-meta/sectors/etf-theme-map.csv` 回填，不接受手录。")
    L.append("")
    L.append("## 1. 结论")
    L.append("")
    L.append("| 判定 | 条数 | 含义 |")
    L.append("|------|:----:|------|")
    L.append(f"| ✅ 一致 | {len(ok)} | 代码与名称对得上，可直接引用 |")
    L.append(f"| ⚠️ 名称不符 | {len(warn)} | 代码能用，但名字不是稿子里写的那个 |")
    L.append(f"| ❌ 品类不存在 | {len(bad_missing)} | **A 股根本没有这个品类**，给出的代码指向别的东西 |")
    L.append(f"| ❌ 方向错 | {len(bad_wrong)} | 代码指向的品种与声称品类毫无关系 |")
    L.append(f"| 合计 | {n} | 核验基数 |")
    L.append("")
    L.append("> [!WARNING] **最危险的不是写错名，是「品类不存在」**")
    L.append("> 4 条 ❌ 的共同特征：**代码真实、行情可查、看起来毫无异常**。")
    L.append("> 但把它当「核电ETF」去看核聚变景气、当「半导体材料ETF」去看材料环节、")
    L.append("> 当「数据中心ETF」去看 IDC，看的其实是能源宽基、半导体设备、互联网——**验证链从根上就错了**。")
    L.append(">")
    L.append("> 判断方法只有一个：把「代码 → 接口实际名称」这张表拉出来对一遍。凭代码数字的记忆无法分辨。")
    L.append("")
    L.append("## 2. 逐条核验")
    L.append("")
    L.append("| 稿中代码 | 稿中名称 | 接口实际名称 | 规模（亿元） | 判定 | 建议替代 | 出处标的 |")
    L.append("|:--------:|---------|-------------|:-----------:|------|---------|---------|")
    for x in items:
        alt = "—"
        if x["correct_code"]:
            c = etf.get(x["correct_code"])
            alt = (f"`{x['correct_code']}` {c['name']}（{yi(float(c['scale_yi']) if c.get('scale_yi') else None)}亿）"
                   if c else f"`{x['correct_code']}`（未在表内）")
        flag = " ⚠️冲突" if x["conflict"] else ""
        L.append(f"| `{x['claim_code']}` | {x['claim_name']} | {x['actual_name']} "
                 f"| {yi(x['actual_scale_yi'])} | {x['manual']}{flag} | {alt} | {x['source']} |")
    L.append("")
    if conflicts:
        L.append("> ⚠️ 上表出现「冲突」标记：人工判定为一致但接口名称对不上，需重新复核。")
        L.append("")
    L.append("## 3. 「品类不存在」逐条说清")
    L.append("")
    L.append("> 这一类错误的本质：**A 股 ETF 市场没有这个细分产品**，"
             "但整理稿按「逻辑上应该有」补齐了代码，"
             "而补上的代码恰好是另一只真实存在的基金。代码能查、行情能看，错误因此隐身。")
    L.append("")
    for x in bad_missing:
        L.append(f"### {x['claim_name']}（稿中 `{x['claim_code']}`）")
        L.append("")
        L.append(f"- 稿中给的是 **{x['claim_name']}**，接口实际是 **{x['actual_name']}**"
                 + (f"，规模 {yi(x['actual_scale_yi'])} 亿元" if x['actual_scale_yi'] is not None else ""))
        if x["themes"]:
            # 主题标签含某词 ≠ 产品跟踪该环节：159516 主题带「材料」，但产品名与跟踪方向是设备。
            # 只陈述接口真值，不替读者推断环节归属。
            L.append(f"- 该 ETF 的真实主题标签：`{x['themes']}`"
                     "（**主题标签含某词 ≠ 产品跟踪该环节**，判环节以产品名与跟踪指数为准）")
        if x["correct_code"]:
            c = etf.get(x["correct_code"])
            if c:
                L.append(f"- 最接近的可跟踪载体：**`{x['correct_code']}` {c['name']}**"
                         f"（{yi(float(c['scale_yi']) if c.get('scale_yi') else None)} 亿元）"
                         f"，主题标签 `{c.get('themes', '')}`")
        else:
            L.append("- **无对口替代**：该品类在 A 股 ETF 体系内没有纯正产品，"
                     "只能用上位/相邻品类，且必须写明是上位替代")
        L.append(f"- 核验注记：{x['note']}")
        L.append("")
    if bad_wrong:
        L.append("## 4. 「方向错」：代码指向完全无关的品类")
        L.append("")
        for x in bad_wrong:
            L.append(f"- **`{x['claim_code']}`**：稿中称 {x['claim_name']}，"
                     f"接口实为 **{x['actual_name']}**（{yi(x['actual_scale_yi'])} 亿元，"
                     f"主题 `{x['themes']}`）。{x['note']}")
            if x["correct_code"]:
                c = etf.get(x["correct_code"])
                if c:
                    L.append(f"  - 该品类真实载体：**`{x['correct_code']}` {c['name']}**"
                             f"（{yi(float(c['scale_yi']) if c.get('scale_yi') else None)} 亿元，"
                             f"主题 `{c.get('themes', '')}`）")
            L.append("")
    L.append("## 5. 「名称不符但语义近似」")
    L.append("")
    L.append("这两条不是错，是**名字的精确度问题**——代码可用，但名称必须改口，"
             "否则会引出「科创50 = 科创板全样本」「515050 就是 5G 主题」这类过度推断。")
    L.append("")
    for x in warn:
        L.append(f"- **{x['claim_name']}（{x['claim_code']}）** → 接口名 **{x['actual_name']}**"
                 f"（{yi(x['actual_scale_yi'])} 亿元）。{x['note']}")
    L.append("")
    L.append("## 6. 与本地接口口径的关系")
    L.append("")
    L.append("本文只核验「稿子里的代码对不对」。**真正落到标的页上的锚点不取稿子，取接口口径**：")
    L.append("")
    L.append("| 层 | 口径 | 产物 |")
    L.append("|----|------|------|")
    L.append("| 行业 → 行业 ETF | 「ETF 主题标签名 = 东财行业名」精确匹配 | [[wiki/06-invest/04-meta/sectors/_index\\|板块与行业基金映射]] |")
    L.append("| 标的 → 行业/主题 ETF | 同一口径，逐标的展开 | 同上 §4 标的全表 |")
    L.append("| 外部方案 → 代码真伪 | 本文，人工清单 + 接口对账 | 本页 |")
    L.append("")
    L.append("> 为什么以接口口径为准：稿子的锚点是**人工记忆 + 拼装**的产物（33 条里 6 条有误，错误率 18%），"
             "而接口口径每次都能重跑、每个数字都能回溯到 `etf-theme-map.csv` 的某一行。"
             "稿子的价值在**结构**（申万一级 → 赛道 → 个股 → 锚点 的四层组织），不在数字。")
    L.append("")
    L.append("## 7. 未落库的部分（缺口，如实记录）")
    L.append("")
    L.append("| 稿中内容 | 状态 | 原因 |")
    L.append("|---------|------|------|")
    L.append("| 申万一级行业归属（如「德赛西威归计算机-软件开发」） | **未落库** | "
             "东财 `push2` 无申万字段、申万官网接口需授权，本地无可验证数据源。"
             "本库行业坐标统一用东财二级行业（可重跑、可回溯）；"
             "若需申万坐标，须先接通申万数据源，不能用记忆补齐 |")
    L.append("| 申万一级指数代码（801080 / 801730 …） | **未落库** | 同上，无法验证代码与名称的对应关系；"
             "行业惯例编号不等于已验证事实 |")
    L.append("| 稿中的「跨赛道重叠」「ST 风险」两条建议 | **已在库内** | "
             "`universe.csv` 的 `multi_sector` / `role` 字段已承载；"
             "688270 ST臻镭、600363 ST联光 在 `role` 里写明 ST 原因与日期 |")
    L.append("| 稿中「非 A 股不强行映射 ETF」 | **已遵循** | "
             "15 条港美股在 `universe.csv` 标 `non_a=True`，不进 ETF 映射 |")
    L.append("")
    L.append("## 8. 关联")
    L.append("")
    L.append("- [[wiki/06-invest/04-meta/sectors/_index\|板块归属与行业基金映射]] —— "
             "以接口口径生成的标的 → 行业 → ETF 全表（本文核验的是外部方案，两者互为校验）")
    L.append("- [[wiki/06-invest/04-meta/universe/universe.csv\|标的池]] · "
             "[[wiki/06-invest/00-dashboard\|总览仪表盘]]")
    L.append("- `config/etf-anchors-audit.csv` —— 本文的人工核验清单（改判据改这里，不改脚本）")
    L.append("")
    L.append(f"> 数据时点：{stamp}　|　ETF 全集 {etf_total} 只　|　"
             "重跑：`python3 scripts/build_etf_anchors.py`")
    L.append("")
    return "\n".join(L)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if not ETF_MAP.exists():
        raise SystemExit("缺 etf-theme-map.csv，先跑 scripts/fetch_sector_funds.py --rebuild-etf")
    if not AUDIT_CSV.exists():
        raise SystemExit(f"缺核验清单 {AUDIT_CSV.relative_to(KB_ROOT)}")

    etf = {r["code"]: r for r in rows_of(ETF_MAP)}
    claims = rows_of(AUDIT_CSV)
    items = [check(c, etf) for c in claims]

    conflicts = [x for x in items if x["conflict"]]
    miss_code = [x["claim_code"] for x in items if x["actual_name"].startswith("【")]
    print(f"核验 {len(items)} 条：✅ {sum(1 for x in items if x['manual'].startswith('✅'))}"
          f" / ⚠️ {sum(1 for x in items if x['manual'].startswith('⚠️'))}"
          f" / ❌ {sum(1 for x in items if x['manual'].startswith('❌'))}")
    if miss_code:
        print(f"  ⚠️ 代码不在全集内：{miss_code}")
    if conflicts:
        print(f"  ⚠️ 人工判定与接口冲突 {len(conflicts)} 条："
              f"{[(x['claim_code'], x['actual_name']) for x in conflicts]}")

    text = render(items, etf, len(etf))
    if args.dry_run:
        print("\n--- 预览前 40 行 ---")
        print("\n".join(text.split("\n")[:40]))
        return
    OUT.mkdir(parents=True, exist_ok=True)
    AUDIT_MD.write_text(text, encoding="utf-8")
    print(f"  ✅ {AUDIT_MD.relative_to(KB_ROOT)}")


if __name__ == "__main__":
    main()
