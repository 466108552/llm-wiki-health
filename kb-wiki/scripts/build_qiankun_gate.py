#!/usr/bin/env python3
"""85 只 × 乾坤九法「双闸门」判读层。

## 这一层和 qiankun-matrix.md 的区别

matrix 给的是**数值矩阵**（Q1–Q7：势 / 隔夜 / 九格 HHI / 量比 / 规则 / 次日超额），
本层不重算任何数值，只做两件 matrix 没做的事：

1. **接上价值闸门（R6.2）**：九法只在 `tracking_anchors` 非空的标的上才是「时机信号」；
   其余标的的九法读数只能当**行为观察**，不得进 03-entry、不得当入场依据。
   —— 85 只里只有 6 只有人工锚点，这个比例本身就是最重要的结论。
2. **把数值翻译成可复核的画像与判读**：势 × 主导格 × 势否决率 → 行为画像；
   攻击/卖出两侧样本 n≥5 → 原文方向在本票上是否站得住。全部阈值写死在脚本里。

## 红线（继承 11-qiankun/AGENTS.md R6）

- R6.1 只定时机，不改价值：本脚本**只读** frontmatter 的 tracking_anchors，从不写回。
- R6.2 双闸门顺序：价值未过 → 判读栏固定为「仅行为观察」，不出现时机窗口。
- R6.3 不荐股：输出只描述「原文方向在样本内站不站得住」，不写买卖建议、目标价。
- R6.4 数值三件套：所有数值在总览页表头统一标注单位与**数据时点**（≠ 入库日期）。
- R6.5 原文证据：画像阈值来自 signal-dictionary（SRC-20261129-QK-003）与九格定义（QK-006）。

用法：
    python3 scripts/build_qiankun_gate.py --dry-run     # 只打印统计，不写盘
    python3 scripts/build_qiankun_gate.py --no-pages    # 只出总览与 csv，不回填标的页
    python3 scripts/build_qiankun_gate.py               # 全量
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

KB_ROOT = Path(__file__).resolve().parents[1]  # scripts/ → kb-wiki/
INV = KB_ROOT / "wiki" / "06-invest"
META = INV / "04-meta"
ASSETS = INV / "02-assets"
DIM_DIR = META / "qiankun-dim"
CSV_OUT = META / "qiankun-dim" / "gate-map.csv"
REPORT = META / "qiankun-gate.md"
PROFIT_CSV = META / "financials" / "profit-quality.csv"

MARK_START = "<!-- AUTO:QK_GATE:START -->"
MARK_END = "<!-- AUTO:QK_GATE:END -->"

DASH = "—"
# 两类红格：原文里「开低红 / 开高红」属建仓或攻击类（signal-dictionary 规则 2/3/5/6/7/8/10/11/14）
RED_GRIDS = {"开低红", "开高红", "开平红"}
BLACK_GRIDS = {"开低黑", "开高黑", "开平黑"}


# ------------------------------------------------------------------ 工具
def fnum(v, default=None):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def f2(v, nd=1):
    x = fnum(v)
    return DASH if x is None else f"{x:.{nd}f}"


def pc(v, nd=0):
    x = fnum(v)
    return DASH if x is None else f"{x:.{nd}f}%"


def page_of(code: str) -> Path | None:
    return next(iter(ASSETS.glob(f"{code}-*.md")), None)


def parse_anchors(p: Path | None) -> list[str]:
    """读 frontmatter 的 tracking_anchors 列表。

    只有人工建过 id 的锚点才算「价值闸门通过」。正文 `AUTO:VERDICT:anchors`
    区块里的 `🔍 待确认` 是机器假设，**不算**（R6.2）——这一条是全层判读的地基。
    """
    if p is None:
        return []
    text = p.read_text(encoding="utf-8")
    if not text.startswith("---"):
        return []
    fm = text.split("---", 2)[1]
    m = re.search(r"^tracking_anchors:\s*(.*)$", fm, re.M)
    if not m:
        return []
    if m.group(1).strip() in ("[]", "null", "~"):
        return []
    return re.findall(r"^\s*- id:\s*(\S+)", fm[m.end():], re.M)


def load_profit() -> dict[str, str]:
    if not PROFIT_CSV.exists():
        return {}
    with PROFIT_CSV.open(encoding="utf-8-sig") as fh:
        return {r["code"]: r.get("level", "") for r in csv.DictReader(fh)}


# ------------------------------------------------------------------ 画像
def profile(d: dict) -> dict:
    """把 Q1/Q3/Q4/Q5/Q6/Q7 组合成可复核的行为画像（互斥，按优先级）。"""
    t = d.get("trend") or {}
    i = d.get("intraday") or {}
    o = d.get("overnight") or {}
    top = (i.get("grid_top") or [[DASH, 0]])[0]
    grid, share = str(top[0]), fnum(top[1], 0) or 0
    hhi = fnum(i.get("grid_hhi"), 0) or 0
    against = fnum(i.get("gate_against_pct"), 0) or 0
    tag = t.get("cur_tag") or DASH

    # 判读样本：攻/卖两侧都 ≥5 才允许谈方向（matrix §5 的口径，不在这里放宽）
    an = int(i.get("attack_n") or 0)
    sn = int(i.get("sell_n") or 0)
    verified = an >= 5 and sn >= 5

    # 画像只是行为描述，不是好坏排序；阈值在此写死，改判据改这一处。
    if tag in ("空头排列", "交织转弱") and grid in RED_GRIDS and against >= 30:
        kind = "逆势红格"
        why = f"势为{tag}，却以{grid}为主（{share:.0f}%），{against:.0f}%命中被势否决"
    elif grid in BLACK_GRIDS and hhi >= 0.20:
        kind = "黑格蓄势"
        why = f"{grid}为主（{share:.0f}%），九格 HHI {hhi:.3f} 有集中度"
    elif hhi < 0.20 and share < 25:
        kind = "结构分散"
        why = f"九格 HHI {hhi:.3f}、最高格仅 {share:.0f}%，无主导手法"
    elif tag in ("多头排列", "交织转强") and grid in RED_GRIDS:
        kind = "顺势红格"
        why = f"势为{tag}，{grid}为主（{share:.0f}%），原文规则前提多数成立"
    else:
        kind = "常规行为"
        why = f"势为{tag}，{grid}为主（{share:.0f}%），未触发前四类判据"

    # 原文方向是否站得住：edge = 攻击类次日超额 − 卖出类次日超额（已减本票基准）
    edge = fnum(i.get("edge"))
    gated = fnum(i.get("gated_edge"))
    if verified and edge is not None:
        # 幅度门槛 0.5pct：+0.21pct 这种量级叫「站得住」是在制造精确性，
        # 30 日未扣成本样本下只能算无差异（与其他判据的实质门槛同口径）。
        if abs(edge) < 0.5:
            direction = "差异微弱（|edge|<0.5pct），不足以支撑方向判读"
        elif edge > 0:
            direction = "原文方向站得住"
        else:
            direction = "原文方向不成立"
        read = f"攻−卖 {edge:+.2f}pct（n={an}/{sn}，未扣成本）→ {direction}"
    else:
        read = f"攻 n={an} / 卖 n={sn}，任一侧 <5 → 样本不足，不判方向"

    return {
        "kind": kind, "why": why, "read": read, "verified": verified,
        "tag": tag, "grid": grid, "share": share, "hhi": hhi,
        "against": against, "an": an, "sn": sn,
        "edge": edge, "gated": gated,
        "gated_an": int(i.get("gated_attack_n") or 0),
        "gated_sn": int(i.get("gated_sell_n") or 0),
        "bias": fnum(o.get("bias")), "gap": fnum(o.get("gap_avg")),
        "bull": fnum(t.get("bull_pct")), "bear": fnum(t.get("bear_pct")),
        "vs72": fnum(t.get("price_vs_ma72_pct")),
        "cur_since": t.get("cur_since") or DASH,
        "cur_days": t.get("cur_days") or 0,
        "vol_med": fnum(i.get("vol_ratio_med")),
        "rule_kinds": i.get("rule_kinds") or 0,
        "hits_per_day": fnum(i.get("hits_per_day")),
        "conflict": i.get("conflict_days") or 0,
        "n_days": i.get("n_days") or 0,
        "n_overnight": o.get("n") or 0,
        "n_trend": t.get("n") or 0,
        "span_intra": (i.get("span") or [DASH, DASH]),
        "span_on": (o.get("span") or [DASH, DASH]),
        "span_trend": (t.get("span") or [DASH, DASH]),
    }


def collect() -> list[dict]:
    profit = load_profit()
    out = []
    for p in sorted(DIM_DIR.glob("*.json")):
        code = p.stem
        d = json.loads(p.read_text(encoding="utf-8"))
        page = page_of(code)
        anchors = parse_anchors(page)
        pr = profile(d)
        name = (page.stem.split("-", 1)[1] if page else code)
        passed = bool(anchors)
        if not passed:
            verdict = ("价值闸门未过（tracking_anchors 为空）——按 R6.2，"
                       "九法信号仅作行为观察，不得作为入场依据")
        else:
            verdict = pr["read"]
        out.append({
            "code": code, "name": name, "anchors": anchors,
            "gate": "✅ 已过" if passed else "⛔ 未过",
            "profit": profit.get(code, DASH), "passed": passed,
            **pr, "verdict": verdict,
        })
    return out


# ------------------------------------------------------------------ 单页区块
def render_page_block(r: dict) -> str:
    """标的页上的精简版：闸门状态 + 画像 + 一句判读。页面已很长，不做数值复述。"""
    n = len(r["anchors"])
    a = "、".join(f"`{x}`" for x in r["anchors"][:4])
    more = " 等" if n > 4 else ""
    gate_line = (f"- **价值闸门 ✅ 已过**：人工锚点 {n} 条（{a}{more}）→ 九法读数可作时机观察。"
                 if r["passed"] else
                 "- **价值闸门 ⛔ 未过**：`tracking_anchors` 为空（正文的 🔍 待确认表是机器假设，"
                 "不是价值结论）→ 按 **R6.2** 九法读数**仅作行为观察**，不得作入场依据。")
    return "\n".join([
        MARK_START,
        "## 乾坤九法 · 双闸门判读",
        "",
        gate_line,
        f"- **九法画像**：{r['kind']} —— {r['why']}。"
        f"势 {r['tag']}（自 {r['cur_since']}，{r['cur_days']} 日）；"
        f"隔夜偏向 {f2(r['bias'])}pct（{r['n_overnight']} 日）；"
        f"九格 {r['n_days']} 日。",
        f"- **原文方向检验**：{r['read']}。",
        (f"- **判读**：价值闸门已过 → 九法读数可进入时机观察；是否执行由人结合价值锚点决定（R6.3）。"
         if r["passed"] else f"- **判读**：{r['verdict']}。"),
        "",
        f"> 九法只定时机、不改价值（R6）；数据截至 {r['span_intra'][1]}（日内）/"
        f"{r['span_trend'][1]}（势与隔夜），非入库日期。"
        f"全池口径见 [[wiki/06-invest/04-meta/qiankun-gate\\|85 只双闸门判读]]。",
        MARK_END,
    ])


def inject_page(code: str, block: str, dry: bool) -> str:
    p = page_of(code)
    if p is None:
        return "no-page"
    text = p.read_text(encoding="utf-8")
    rx = re.compile(re.escape(MARK_START) + r".*?" + re.escape(MARK_END), re.S)
    if rx.search(text):
        out = rx.sub(lambda _: block, text)
    else:
        # 紧跟 QKDIM 区块之后；没有就插在第一个二级标题前
        end = text.find("<!-- AUTO:QKDIM:END -->")
        if end >= 0:
            pos = end + len("<!-- AUTO:QKDIM:END -->")
            out = text[:pos] + "\n\n" + block + text[pos:]
        else:
            m = re.search(r"^## ", text, re.M)
            pos = m.start() if m else len(text)
            out = text[:pos] + block + "\n\n" + text[pos:]
    if out == text:
        return "same"
    if not dry:
        p.write_text(out, encoding="utf-8")
    return "ok"


# ------------------------------------------------------------------ 总览页
def render_report(rows: list[dict]) -> str:
    passed = [r for r in rows if r["passed"]]
    nope = [r for r in rows if not r["passed"]]
    asof = max((r["span_intra"][1] for r in rows), default=DASH)
    asof_long = max((r["span_trend"][1] for r in rows), default=DASH)

    L = [
        "---",
        'title: "85 只 × 乾坤九法双闸门判读（价值定标的 · 九法定时机）"',
        "aliases: [qk-gate, 九法双闸门, 85只九法判读]",
        "tags: [kind:registry, invest:foundation, qk:dimension, meta:map]",
        "created: 2026-11-30",
        "updated: 2026-11-30",
        "status: published",
        "type: overview",
        "layer: L1",
        "domain: qiankun",
        "member: family",
        "confidence: low",
        "---",
        "",
        "# 85 只 × 乾坤九法双闸门判读",
        "",
        "> [!NOTE] **九法不改价值。** 本页不重算 Q1–Q7（那是 [[wiki/06-invest/04-meta/qiankun-matrix\\|九法维度矩阵]] 的事），"
        "只把已有读数接进 **R6.2 双闸门**：`tracking_anchors` 有人工锚点 → 九法可作时机观察；"
        "没有 → 九法**仅作行为观察**，不进 03-entry、不作入场依据。",
        "",
        f"> 数据时点：日内九格/规则/次日超额 **{asof}**（30 个交易日）· "
        f"势与隔夜 **{asof_long}**（429 / 499 个交易日）· 财务标注 2025 年报 · "
        "锚点取各页 frontmatter。**不是入库日期**。",
        "",
        "## 1. 先说结论：双闸门把 85 只切成两堆",
        "",
        "| 闸门 | 只数 | 九法读数的身份 | 可否进 03-entry |",
        "|------|-----:|---------------|:---------------:|",
        f"| ✅ 价值闸门已过（有人工锚点） | {len(passed)} | 时机观察 | 可（仍须人工判读） |",
        f"| ⛔ 价值闸门未过 | {len(nope)} | **仅行为观察** | **不可** |",
        "",
        f"**{len(nope)}/85 = {len(nope)/len(rows)*100:.0f}% 的标的没有人工锚点。** 正文里 73 页虽有 "
        "`AUTO:VERDICT:anchors` 表，但那是脚本扫财务信号提出的 `🔍 待确认` 假设，"
        "未经人确认就不是价值结论 —— 不能拿来冒充闸门通过。"
        "这不是「九法没算」，是**按契约不能把这些读数当买入时点用**。",
        "",
        "> 换句话说：本页完成的是「85 只全部做出九法判读」，"
        "其中 6 只判读可进入时机层，79 只判读明确标注为无效信号。",
        "",
        "## 2. 判读口径（阈值写死在 `scripts/build_qiankun_gate.py`）",
        "",
        "| 项 | 判据 | 来源 |",
        "|:--|------|------|",
        "| 价值闸门 | `tracking_anchors` 非空（人工建 id） | 各页 frontmatter / R6.2 |",
        "| 势 | MA5/12/72 当前排列：多头 / 空头 / 交织转强 / 交织转弱 | `SRC-20261129-QK-002` p1 |",
        f"| 主导格 | 30 日内九格中占比最高者；红格 = {('/'.join(sorted(RED_GRIDS)))} | `SRC-20261129-QK-006` |",
        "| 势否决率 | 命中规则中 `need:` 前提被 T-1 三线排列否决的比例 | `SRC-20261129-QK-003` |",
        "| 方向检验 | 攻击类次日超额 − 卖出类次日超额；**两侧 n≥5 才解读**，且 \\|edge\\| ≥0.5pct 才谈方向 | matrix §2 Q6 + 本文幅度门槛 |",
        "",
        "**行为画像（互斥，按优先级）** —— 只描述习惯，不含好坏：",
        "",
        "| 画像 | 判据 |",
        "|:--|------|",
        "| 逆势红格 | 空头/交织转弱 + 红格主导 + 势否决率 ≥30% |",
        "| 黑格蓄势 | 黑格主导 + HHI ≥0.20 |",
        "| 结构分散 | HHI <0.20 且最高格 <25% |",
        "| 顺势红格 | 多头/交织转强 + 红格主导 |",
        "| 常规行为 | 以上都不命中 |",
        "",
        "> [!WARNING] 画像不是策略收益，不含交易成本、未做行业/市值中性。"
        "「原文方向站得住」只表示在这 30 天窗口里，攻击类命中的次日表现比卖出类好，"
        "不代表能赚钱，更不代表下一期仍成立（R6.3）。",
        "",
        "## 3. 六只过了价值闸门的标的：逐只判读",
        "",
    ]
    if passed:
        L += [
            "| 标的 | 锚点 | 财务 | 势（当前） | 主导格 | 否决率 | 原文方向检验 | 九法画像 |",
            "|------|-----:|:----:|-----------|-------|-------:|-------------|---------|",
        ]
        for r in sorted(passed, key=lambda x: -len(x["anchors"])):
            link = f"[[wiki/06-invest/02-assets/{r['code']}-{r['name']}\\|{r['name']}]]"
            L.append(
                f"| {link} | {len(r['anchors'])} | {r['profit']} | {r['tag']} | "
                f"{r['grid']} {r['share']:.0f}% | {pc(r['against'])} | {r['read']} | {r['kind']} |"
            )
        L += [
            "",
            "**逐条说明（守 R6.3：只给时机窗口，不给买卖结论）**",
            "",
        ]
        for r in sorted(passed, key=lambda x: -len(x["anchors"])):
            link = f"[[wiki/06-invest/02-assets/{r['code']}-{r['name']}\\|{r['name']}]]"
            if r["gated"] is not None:
                gated_txt = (f"剔除势否决后攻−卖 {r['gated']:+.2f}pct"
                             f"（n={r['gated_an']}/{r['gated_sn']}"
                             + ("，样本不足，不解读" if min(r["gated_an"], r["gated_sn"]) < 5
                                else "，两侧 ≥5 可解读") + "）。")
            else:
                gated_txt = "势否决侧无足够样本，不做收敛口径。"
            L.append(
                f"- **{link}**（{r['kind']}）：{r['why']}。"
                f"隔夜偏向 {f2(r['bias'])}pct（{r['n_overnight']} 日）、"
                f"价离 MA72 {f2(r['vs72'])}%、量比中位 {f2(r['vol_med'], 2)}。"
                f"{r['read']}。{gated_txt}"
            )
    else:
        L.append("（无）")

    L += [
        "",
        (f"> 六只里没有一只当前是多头排列（"
         + "、".join(f"{k} {v} 只" for k, v in
                    Counter(r["tag"] for r in passed).most_common())
         + "）；速查表里带 `need: 上涨格局` 的规则，在这六只上今天都**不具备前提**。"
           "这正是「先判势再查表」的必要性。"
         if passed and not any(r["tag"] == "多头排列" for r in passed)
         else f"> 过闸门六只的势分布："
              + "、".join(f"{k} {v} 只" for k, v in
                         Counter(r["tag"] for r in passed).most_common())
              + "；`need: 上涨格局` 的规则只在多头排列的标的上才具备前提。"),
        "",
        "## 4. 全池画像（85 只）",
        "",
        f"时点：日内 {asof}（{rows[0]['n_days']} 个交易日）· 势/隔夜 {asof_long}。"
        "下表数值单位：bias / 否决率 / 占比 = %，HHI 无量纲，edge = pct（未扣成本）。",
        "",
        "| 标的 | 闸门 | 财务 | 势 | 主导格 | HHI | 否决 | 攻/卖 n | edge | 画像 |",
        "|------|:----:|:----:|---|-------|----:|-----:|:------:|-----:|-----|",
    ]
    for r in sorted(rows, key=lambda x: (not x["passed"], x["kind"], x["code"])):
        link = f"[[wiki/06-invest/02-assets/{r['code']}-{r['name']}\\|{r['name']}]]"
        L.append(
            f"| {link} | {r['gate']} | {r['profit']} | {r['tag']} | {r['grid']} {r['share']:.0f}% "
            f"| {f2(r['hhi'], 3)} | {pc(r['against'])} | {r['an']}/{r['sn']} "
            f"| {f2(r['edge'], 2)} | {r['kind']} |"
        )

    kinds = Counter(r["kind"] for r in rows)
    gates = Counter((r["passed"], r["tag"]) for r in rows)
    verified = [r for r in rows if r["verified"]]
    positive = [r for r in verified if (r["edge"] or 0) > 0]
    L += [
        "",
        "## 5. 分布观察（可复核，不排名推荐）",
        "",
        "| 观察 | 读数 |",
        "|:--|:--|",
        "| 画像分布 | " + "、".join(f"{k} {v} 只" for k, v in kinds.most_common()) + " |",
        "| 势分布 | " + "、".join(f"{k} {v} 只" for k, v in
                               Counter(r["tag"] for r in rows).most_common()) + " |",
        f"| 方向可检验（攻/卖两侧 n≥5） | {len(verified)}/{len(rows)} 只；"
        f"其中 edge>0 的 {len(positive)} 只、≤0 的 {len(verified)-len(positive)} 只 |",
        f"| 过闸门且方向可检验 | {sum(1 for r in passed if r['verified'])}/{len(passed)} 只 |",
        f"| 势否决率 ≥40%（速查表最易误用） | "
        f"{sum(1 for r in rows if (r['against'] or 0) >= 40)} 只 |",
        "",
        "> 为什么给出「edge≤0 的只数」而不是只挑最好的："
        "matrix §4 已经证明——全口径 edge 均值 −0.35、中位 +0.09，正负几乎各半。"
        "只报赢家等于把噪声当信号。31 天样本下，本页只做**描述**，不做选股排序。",
        "",
        "## 6. 局限（必读）",
        "",
        "| 局限 | 影响 | 处理 |",
        "|:--|:--|:--|",
        "| 日内样本 30 个交易日（东财 5min 硬上限 1488 根） | 单格平均 3.4 次 | "
        "Q3–Q6 全部 low；两侧 n<5 一律不解读 |",
        "| 价值闸门只看人工锚点有无，不评锚点质量 | 6 只通过的锚点数 4–15 条不等，"
        "质量差异大 | 只判「有无」，不判「好坏」；锚点质量仍由 02-assets 页人工维护 |",
        "| 财务标注来自 2025 年报，与九法时点不同 | 两者时间尺度不同 | "
        "仅并列展示，**不加权、不互相否决** |",
        "| 画像阈值由本脚本定义（HHI 0.20、否决率 30%、最高格 25%） | 换阈值画像会变 | "
        "阈值集中在 `profile()`，改一处全池重算 |",
        "| 无盘中执行验证 | 只能事后判读，无法还原 09:35 当时能否下单 | "
        "不产出入场窗口，守 R6 |",
        "",
        "## 7. 关联",
        "",
        "- [[wiki/06-invest/04-meta/qiankun-matrix\\|九法维度矩阵]] —— Q1–Q7 数值口径与全池对照（本页的上游）",
        "- [[wiki/06-invest/11-qiankun/AGENTS\\|域契约 R6]] · "
        "[[wiki/06-invest/11-qiankun/00-principles\\|双闸门定位]] · "
        "[[wiki/06-invest/11-qiankun/02-signals/signal-dictionary\\|18 条判读规则]]",
        "- [[wiki/06-invest/04-meta/profit-quality\\|近三年业绩与风险标注]] —— 财务标注来源（仅并列）",
        "- `scripts/build_qiankun_gate.py`（只判读不取数）· "
        "`04-meta/qiankun-dim/gate-map.csv`（机器可读全表）",
        "",
        f"> 重跑：`python3 scripts/build_qiankun_gate.py`　|　"
        f"85 页回填区 `AUTO:QK_GATE`　|　数据时点 {asof}",
        "",
    ]
    return "\n".join(L)


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-pages", action="store_true", help="只出总览与 csv，不回填标的页")
    args = ap.parse_args()

    rows = collect()
    if not rows:
        sys.exit("qiankun-dim 下无 JSON，先跑 build_qiankun_dimension.py")

    if not args.dry_run:
        CSV_OUT.parent.mkdir(parents=True, exist_ok=True)
        fields = ["code", "name", "gate", "anchors", "profit", "kind", "why", "read",
                  "verified", "tag", "grid", "share", "hhi", "against", "an", "sn",
                  "edge", "gated", "gated_an", "gated_sn", "bias", "gap", "bull", "bear", "vs72",
                  "vol_med", "rule_kinds", "hits_per_day", "conflict",
                  "n_days", "n_overnight", "n_trend", "span_intra", "span_on",
                  "span_trend", "verdict"]
        with CSV_OUT.open("w", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
            w.writeheader()
            for r in rows:
                d = {k: r[k] for k in fields}
                d["anchors"] = "|".join(r["anchors"])
                for k in ("span_intra", "span_on", "span_trend"):
                    d[k] = "~".join(str(x) for x in r[k])
                w.writerow(d)
        REPORT.write_text(render_report(rows), encoding="utf-8")

    if not args.no_pages:
        ok = same = skip = 0
        for r in rows:
            st = inject_page(r["code"], render_page_block(r), args.dry_run)
            ok += st == "ok"
            same += st == "same"
            skip += st in ("no-page", "")
        print(f"标的页双闸门区：写入 {ok} · 无变化 {same} · 跳过 {skip}")

    passed = sum(1 for r in rows if r["passed"])
    verified = sum(1 for r in rows if r["verified"])
    print(f"池 {len(rows)} 只 · 过价值闸门 {passed} · 仅行为观察 {len(rows)-passed} "
          f"· 方向可检验 {verified}")
    print(f"总览 → {REPORT}　底表 → {CSV_OUT}")


if __name__ == "__main__":
    main()
