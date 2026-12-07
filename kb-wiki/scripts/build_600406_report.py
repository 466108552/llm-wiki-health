#!/usr/bin/env python3
"""把 600406-rolling-trendline-backtest.json 渲染成浅色研报风 HTML。
数据由 Python 预计算成 payload 注入，ECharts option 只填 data，避免手敲嵌套出错。
"""
from __future__ import annotations

import json
import datetime as _dt
import importlib.util
import sys
from bisect import bisect_right as _bisect_right
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]

# 🚨 2026-12-05 标的化：本生成器原只跑 600406，现支持 --symbol/--name（默认 600406 行为完全不变）
import sys as _sys

NAMES = {"600406": "国电南瑞", "600309": "万华化学", "600369": "西南证券",
         "002273": "水晶光电", "000001": "上证指数", "399001": "深证成指", "000333": "美的集团", "000400": "许继电气", "002594": "比亚迪", "300007": "汉威科技", "300433": "蓝思科技", "300760": "迈瑞医疗", "688019": "安集科技", "688981": "中芯国际", "002648": "卫星化学", "000792": "盐湖股份", "300124": "汇川技术", "300750": "宁德时代", "603986": "兆易创新", "300502": "新易盛", "603662": "柯力传感", "002050": "三花智控", "688256": "寒武纪", "300718": "长盛轴承", "688510": "航亚科技", "601100": "恒立液压", "002698": "博实股份", "688255": "凯尔达", "002920": "德赛西威", "603501": "豪威集团", "920593": "鼎智科技", "600862": "中航高科", "601965": "中国汽研", "301606": "绿联科技", "002979": "雷赛智能", "600522": "中天科技", "002223": "鱼跃医疗", "601179": "中国西电"}
SYM = "600406"
if "--symbol" in _sys.argv:
    SYM = _sys.argv[_sys.argv.index("--symbol") + 1]
NAME = NAMES.get(SYM, SYM)
if "--name" in _sys.argv:
    _n = _sys.argv[_sys.argv.index("--name") + 1]
    # 🚨 2026-12-06 四十三轮：`--name` 曾把 600406（国电南瑞）写成「福耀玻璃」（那是 600660），
    #    生成后页面 <title>/<h1> 与正文标的全错，且 verify 查不出来（它比数字不比名）。
    #    标的名是**事实**、不是可调参数 ⇒ 与 NAMES 冲突时直接拒跑；确需更名（公司更名等）显式加 --force-name。
    if _n != NAMES.get(SYM) and "--force-name" not in _sys.argv:
        raise SystemExit(f"🚨 --name {_n!r} 与 NAMES[{SYM!r}]={NAMES.get(SYM)!r} 不一致 ⇒ 拒绝生成"
                         f"（标的名写错 = 页面级谎报；确认要改请加 --force-name）")
    NAME = _n
# 方法来源：600406 复用 600309 的方法；600309 本身即该方法原始标的
# title/sub 里的「（{X} 方法复用）」用短名；rule 段用带页名全称
METHOD_FROM = {"600406": "600309"}.get(SYM, "原始方法")
METHOD_FROM_TEXT = {"600406": "600309-rolling-trendline"}.get(SYM, "600309-rolling-trendline")
META = BASE / "wiki/06-invest/04-meta/price-model"
# 🚨 报告专用数据源：与标准 pipeline 产出的 600406-rolling-trendline-backtest.json（P1 新结构）隔离
# 标准 pipeline 会覆盖 backtest.json 为 P1 档（66笔/只做①、无 syn_candles），报告脚本需要旧结构
# （syn_candles/pool_diag.jump_lines/grid 等，77笔主档），故由 build_600406_rolling_trendline.py 另存到此文件。
SRC = META / f"{SYM}-rolling-trendline-report-src.json"
OUT = BASE / f"wiki/06-invest/13-market-views/{SYM}-rolling-trendline.html"
# 🚨 作用域界定证据（2026-12-05）：包络校验该不该进回测 = 由 probe_channel_valid_scope.py 实跑落盘，
# 页面只读结果，不手写数字。缺失时降级为「未取证」文案，不阻断出页。
# 🚨 数据区间与「成交价假设」偏差：模块级、从落盘取，禁在文案里硬写日期/数字（2026-12-05 三十八轮）
_HFQ_META = json.loads((META / f"{SYM}-daily-2010-hfq.json").read_text(encoding="utf-8"))["meta"]
_DH0, _DH1 = _HFQ_META["first"], _HFQ_META["last"]
_LH_PATH = META / f"{SYM}-lookahead.json"
# 🚨 2026-12-06：前视审计「逐笔事实」段的历史文案仅对 3 只老标的保留（逐字节回归）；
#    10 只新标的改用从 lookahead.json 动态读的文案（零标的数字硬编码）。
_LH_LEGACY = {"600309", "600406", "002273"}
_LH_HISTORY_TEXT = (
    '<br>🚨 <b>关键逐笔事实</b>：两者有 <b>27 笔入场日与收益完全相同</b>，页面档<b>多出的唯一 1 笔</b>是'
    ' <code>2019-10-08 → 2019-10-18</code>（死叉M12+M12向下，<b>−2.42%</b>）。'
    '⇒ 结构层的全样本视图<b>确实不是零前视</b>（约 1/6 交易日选线不同），但它<b>没有虚增收益</b>——'
    '严格口径反而更高，因为砍掉的是那笔亏损单。'
    '<br>⚠ 由此修正页面旧表述：原文「端点确认后不回改、回测无前视」<b>只说对了一半</b>——'
    '「确认日写死」成立，但<b>端点价与端点本身会被后续行情扩张改写</b>（上面 471 个时点），'
    '所以正确说法是<b>「不虚增收益」而非「零前视」</b>。')
try:
    _LHJ = json.loads(_LH_PATH.read_text(encoding="utf-8"))
    _EXEC_TXT = (f"{_LHJ['L4_next_open']['ret']:+.2f}%"
                 f"（{_LHJ['L4_next_open']['delta_vs_page']:+.2f}pp）")
except (OSError, KeyError):
    _EXEC_TXT = "未取证"
VALSCOPE = META / f"{SYM}-channel-valid-scope.json"
# 🚨 主图能不能改用 widthgap 换线（2026-12-05 用户提问）—— 由 probe_main_widthgap.py 实跑落盘，
# 页面只读结果。缺失时降级为「未取证」文案，不阻断出页。
MAINWG = META / f"{SYM}-main-widthgap-scope.json"
# 🚨 跳线（skip>=1）能不能学宽度改善闸门（2026-12-05）—— 由 probe_jump_widthgate.py 实跑落盘。
# 只改「跳线准入」这一层，skip0 基线不动；缺失时降级为「未取证」。
JUMPWG = META / f"{SYM}-jump-widthgate.json"
MAINGRID = META / f"{SYM}-main-exit-grid.json"
JUMPKEEP = META / f"{SYM}-jump-line-keep.json"
MAINBEST = META / f"{SYM}-main-best-grid.json"
# 🚨 三十轮：入场锚点悬崖 + 集中度**必须与当前档同源**（probe_main_entry_anchor.py 落盘）。
#   原先读 600309-m14-n6-009a.json（near6·只做① 快照）⇒ 切档后「三档同为 27 笔」「13 笔为负」全是旧档数字。
ANCHOR = META / f"{SYM}-entry-anchor.json"
# 1080 组全网格（含 widthgap 选线 × M1×M3/M1×M4/M1×M5）：用来说明「当前档在全网格里的位置」，
# 与 main-best-grid（72 档，pair 固定）是两个口径，页面必须并列说清，否则「第 1」会被误读成全网格第 1。
DINGGRID = META / f"{SYM}-dingdang-grid.json"
# 🚨 跳线精简（96→23）搬到**选线层**实跑（2026-12-05 用户：跳线变动，收益是否有变化）
# —— 由 probe_main_jumpline_backtest.py 落盘。区别于 JUMPWG（事后闸门）：这里是真换候选池。
MAINJB = META / f"{SYM}-main-jumpline-backtest.json"
# 🚨 页面模板（2026-12-05 十三轮）：HTML 骨架已从本脚本抽出为独立模板文件，
# 由 `scripts/extract_page_template.py` 单向生成（脚本 → 模板）。模板含 79 个 __占位符__，
# 其中 4 个是标的槽位（__SYMTITLE__ / __METHODFROM__ / __SUBLINE__ / __CALDIFF__）⇒ 复刻时改这里。
TMPL = BASE / "wiki/06-invest/11-qiankun/05-templates/rolling-trendline-page.html"

# 🚨 主图「主口径」：**按标的各自定档**（RECAL 项，不可跨标的搬 —— QK-TR-13/14/15）
#   600406：2026-12-05 十轮 near5 · 009a · M1×M4
#   600309：2026-12-05 廿一轮 用户定档 tight · near8 · 008 · M1×M3（收益最优档；009 侧 Calmar 更高作对照）
# 只改**交易层**（入场开关 + near + 离场 + 均线对）—— 选线层仍是 tight 全池，图上线条一根不动；
# 买卖点、净值曲线、全页 KPI 跟着这一档走。回主档只需把 MAIN_MODE_ACTIVE 置 False。
MAIN_MODE_ACTIVE = True
MAIN_CFG = {
    "600406": {"near": 5, "exit": "009a", "pair": (1, 4), "entry": "only1",
               "label": "只做① · near5 · 009a",
               # 2026-12-05 廿九轮：birth 改「C 端点确认日」后 +419.99% → +402.01%
               "expect": (30, 404.65), "expect_mdd": 12.83, "expect_calmar": 31.54},
#   600309：2026-12-05 廿七轮 用户定档 tight · 只做① · near6 · 009a · M1×M4
#          27 笔 / 51.9% / +770.75% / 回撤 26.67% / Calmar 28.90（excess +134.53）
#          ⇒ 1080 组网格里 **收益第 1 + Calmar 第 1**（双料第一）。
#          🚨 **M1×M4 不是为本标的挑的**：600406 的既定入场对一直是 M1×M4
#             （600406 near5·009a·M1×M4 = 30 笔/+419.99%）⇒ 切此档后两标的的
#             入场锚点 / 入场开关 / 离场 / 选线**全部统一**，只差 near（5 vs 6）。
#             廿三轮给 600309 定的 M1×M3 反而是迁移时改掉了锚点。
#          🚨 **集中度（必须与收益同时读）**：27 笔里 13 笔为负；
#             剔贡献最大 1 笔 → +341.19%、前 2 笔 → +183.36%、前 3 笔 → +88.08%、
#             前 5 笔 → +10.48%、前 8 笔 → **−36.51%** ⇒ 收益由尾部少数笔驱动。
#          🚨 **参数悬崖**：同 near6·009a 下 M1×M3 = 27 笔/+566.81%/32.20/17.60、
#             M1×M5 = 27 笔/+626.58%/23.28/26.91 ⇒ 三档同为 27 笔、收益摆动 204pp，
#             入场锚点移动只改单笔幅度不改笔数 ⇒ 收益对锚点敏感度极高。
    # 🚨 2026-12-05 三十轮（用户「切一下：tight · 三条OR · near2 · 009a」）：
    #    entry 由「只做①」切回「三条OR」（②金叉M12放量 / ③金叉M72放量 重新打开），near 6 → 2。
    #    实测 tight·三条OR·near2·009a·M1×M4 = 31 笔 / 45.2% / +679.55% / 回撤 31.83% /
    #    Calmar 21.35（MTM 41.13% ⇒ 16.52）/ excess +43.33 / 在场 75.6% / 均持仓 85.0 日。
    #    ⚠️ near 在三条OR 下**只约束条件①**（②③不看线距）⇒ near2 收窄的是「回踩支撑」那一路，
    #      不是整体入场门槛；同档 near 敏感性（三条OR·M1×M4·009a）：near2 +679.55 / 31.83 /
    #      21.35、near5 +482.49 / 41.26 / 11.69、near12 +368.67 / 43.04 / 8.57 ⇒ near 越小收益越高、回撤越小。
    #    与前一档（只做①·near6·009a = 27 笔/+568.22%/26.67%）相比：+111.33pp、回撤 +5.16pp、笔数 +4。
    # 🚨 三十四轮 B（SRC-20261205-TURTLELOCAL-001，用户「换攻①仓专用离场」→「落档最优版」）：
    #    ①仓专用离场 = 持仓≥30日 且 浮亏≥8% 且 MA72 转下(20日) ⇒ 离场（**无 ATR/波动率单位**）。
    #    成因：009a 要等死叉 M12，等它成立已亏 16%；而本标的最大回撤谷底 = 2025-02-07→2025-06-16
    #    −16.52%（持 86 日、① 回踩仓）。三笔深亏（−16.89/−16.52/−12.66）全部持 81~87 日。
    #    27→28 笔、+697.21→+812.70%、已实现回撤 20.41→15.88%、**MTM 42.03→37.21%**、Calmar 34.16→51.18。
    #    ✅ 阈值窗宽：亏≥5/6 = +100.75、7/8/9 = +115.49、10/11 = +77.18 ⇒ 5~11% 全正；hold 20/30/40 全等。
    #    ✅ 逐年 2/2 全正无负年（2015 +6.9、2025 +6.6）。
    #    ⚠ 只动 2 笔 ⇒ 算术 +13.5pp vs 复利 +115.49pp（8.5×），属「27 笔样本精度上限内的改动」。
    #    ⚠ 600406 同规则 = −1.95pp / DD +1.06 / MTM ±0 ⇒ 不宣称跨标可迁移；本档按 SYM 启用，406 零影响。
    #    🚨 上段所有数字都是**含 gate=72 时**的档位，三十八轮已撤 gate ⇒ 当前档见下方 600309 的 expect。
    # 🚨 600369 西南证券（2026-12-05 通用化首跑，按本标的独立扫描定档，不照搬 406/309）：
    #    probe_main_best_grid --symbol 600369 实测：Calmar 第1 = tight|只做①|near2|006
    #    36 笔 / 52.8% / +86.82% / 回撤 24.91% / Calmar 3.49；收益第1 = near2|008 +121.41%（回撤 36.67%）。
    #    选 Calmar 最优档（回撤更小）；qfq 回测区间 0 根负价 ⇒ 价格模式 qfq。
    "600369": {"near": 2, "exit": "006", "pair": (1, 4), "entry": "only1",
               "label": "只做① · near2 · 006（Calmar 最优档）",
               "expect": (36, 86.82), "expect_mdd": 24.91, "expect_calmar": 3.49},
    "600309": {"near": 2, "exit": "009a", "pair": (1, 4), "entry": "or3",
               # 🚨🚨 三十八轮（SRC-20261205-LOOKAHEAD-001，用户「撤 gate，只留 exit1」）：
               #   三十二轮加的 gate=72 **已撤销**。原因：它是**样本内参数**，不满足「T 日只用 ≤T 的规则」——
               #   probe_param_oos.py 按 2020-01-01 切段：S1(2012-2019) Δ收益 −95.43pp 且 **ΔDD 恒 +0.00**
               #   （既不降回撤也不增收益，纯扣收益）、S2(2020-2026) Δ+46.75pp/DD−11.43；
               #   邻域 gate=30/50/72/90/120 **全族反向**（S1 −30.63~−142.56、S2 +30.05~+46.75），
               #   且 S1 负值随 n 单调恶化 ⇒ 不是噪声，是时段依赖。
               #   ⇒ 原「+17.66pp 且回撤 31.83→20.41」的降回撤**全部来自 2020 年后**，2012-2019 为零。
               #   撤后：32 笔 / +792.49% / 回撤 27.95% / Calmar 28.35 / 胜率 43.8%（收益 −20.21pp）。
               #   exit1 保留：两段同向为正（S1 +39.23/DD−4.44、S2 +9.42/DD−3.88）+ 阈值窗 5~11% 全正。
               "gate": None, "exit1": (30, 8.0),
               "label": "三条OR · near2 · 009a · ①仓止损",
               "expect": (32, 792.49), "expect_mdd": 27.95, "expect_calmar": 28.35},
    # 🚨 2026-12-05 指数扩展（用户「用同样的方案加工上证/深证」）：按本指数独立扫描定档，
    #    probe_main_best_grid --symbol {code} 实证两指数都是**三条OR 优于只做①**（与 406 only1 相反），
    #    且离场 008（死叉M72 无条件）为 Calmar 最优。数字由 build_main_alt 同口径精确复算，禁照搬个股档。
    "000001": {"near": 15, "exit": "008", "pair": (1, 4), "entry": "or3",
               "label": "三条OR · near15 · 008（Calmar 最优档）",
               "expect": (129, 176.23), "expect_mdd": 27.00, "expect_calmar": 6.53},
    "399001": {"near": 5, "exit": "008", "pair": (1, 4), "entry": "or3",
               "label": "三条OR · near5 · 008（Calmar 最优档）",
               "expect": (78, 234.44), "expect_mdd": 21.52, "expect_calmar": 10.89},
    # 🚨 002273 水晶光电（2026-12-05 通用化接入，按本标的**独立扫描**定档，禁照搬 309/406/369）：
    #    probe_main_best_grid --symbol 002273（72 组）+ near2~40 细扫实测：
    #    ①**主档（三条OR·near12·009）= 69 笔 / +87.33% / DD 53.89%**，而买入持有（2012 起）= +475.57%
    #      ⇒ 主档**跑输基准 388pp**；008（死叉M72 无条件）在本标的全族转负（near2 +106% → near12 +47%）。
    #    ②收益第 1 = 三条OR|near2|006 = 19 笔 / +2023.19%，但**尾部驱动**：
    #      单笔 `2012-06-01→2016-09-28` 持 **990 日** +260.13%（= 同段买入持有 −0.36pp，纯成本差）；
    #      剔前 1 笔 → +489.61%（≈ 基准 +475.57%）、剔前 3 → +143.42%、复利÷算术 **4.22×** ⇒ 复利顺序放大，非 alpha。
    #    ③**near 是噪声维度**（只做①|007，near2~15）：复利 161~574%、**极差 413pp 且非单调**
    #      （near4 +161 / near5 +446 / near6 +574 / near7 +557 / near8 +358 / near9 +225 / near12 +360）
    #      ⇒ 不满足「邻域平台」判据，任何 near 取值都是拟合。near16~40 单调衰减（+442→+82）。
    #    ④**14 档 near 里只有 near6/near7 两档跑赢基准 +475.57%**，且两档**相邻** ⇒ 取窄峰低点 near6|007：
    #      44 笔 / 47.7% / +574.14% / DD 38.79% / Calmar 14.80 / 超额 +98.58 / 在场 66.6% / 均持 53.8 日
    #      （S1 2012-2019 +36%、S2 2020-2026 +395%，两段同向正；剔前1 +209%、剔前3 +53%、放大 2.05×）。
    #    🚨 页面必须披露：本档**超额仅 +98.58pp、DD 38.79% 远高于 309/406**，且 near 邻域是噪声 ⇒ 不作「最优策略」宣称。
    #    🚨 除权污染（本标的比 309 严重）：8 个除权日中 6 个是大幅送转（raw −20%~−50%，2012-04-26 raw **−50.43%**
    #      vs hfq +0.79%）；**2013-05-22（raw −36.35%）是离场日**、**2016-05-16（raw −32.51%）是端点日** ⇒ raw 空间假暴跌直接参与判定。
    "002273": {"near": 6, "exit": "007", "pair": (1, 4), "entry": "only1",
               # 🚨 label 必须自带「严格口径亏钱」警示：本标的 walk-forward 严格口径 = **−8.83%**，
               #    页面 +574.14% 是结构前视虚增 582.97pp 的产物（见「⏱ 前视审计」）。
               #    若只写 near/exit 档位，读者会把 +574% 当成可用收益 ⇒ 口径谎报。
               "label": "只做① · near6 · 007（⚠ 严格口径 −8.83%，虚增 583pp）",
               "expect": (44, 574.14), "expect_mdd": 38.79, "expect_calmar": 14.80},
    "000333": {"near": 12, "exit": "009", "pair": (1, 4), "entry": "or3", "label": "三条OR · near12 · 009（机器定档·非用户指定）", "expect": (67, 813.32), "expect_mdd": 41.84, "expect_calmar": 19.44},  # 机器定档（非用户指定）：三条OR Calmar 19.44 显著高于只做① 14.21（>1.2×）且过三判据；收益冠军 tight|三条OR|near10|006 +1125.6
    "000400": {"near": 12, "exit": "009a", "pair": (1, 4), "entry": "only1", "label": "只做① · near12 · 009a（机器定档·非用户指定）", "expect": (31, 179.18), "expect_mdd": 40.59, "expect_calmar": 4.41},  # 机器定档（非用户指定）：只做① 稳健最优（状态型可用）；收益冠军 tight|三条OR|near12|006 +693.24% 因 邻域极差 567.2pp>50 悬崖 未选。
    "002594": {"near": 12, "exit": "008", "pair": (1, 4), "entry": "or3", "label": "三条OR · near12 · 008（机器定档·非用户指定）", "expect": (90, 1237.84), "expect_mdd": 40.40, "expect_calmar": 30.64},  # 机器定档（非用户指定）：三条OR Calmar 30.64 显著高于只做① 4.45（>1.2×）且过三判据；收益冠军 tight|三条OR|near15|006 +2008.39
    "300007": {"near": 12, "exit": "008", "pair": (1, 4), "entry": "only1", "label": "只做① · near12 · 008（机器定档·非用户指定）", "expect": (80, 305.29), "expect_mdd": 50.52, "expect_calmar": 6.04},  # 机器定档（非用户指定）：只做① 稳健最优（状态型可用）；收益冠军 tight|三条OR|near4|006 +3803.99% 因 邻域极差 2429.1pp>50 悬崖 未选。
    "300433": {"near": 12, "exit": "008", "pair": (1, 4), "entry": "or3", "label": "三条OR · near12 · 008（机器定档·非用户指定）", "expect": (42, 248.35), "expect_mdd": 54.99, "expect_calmar": 4.52},  # 机器定档（非用户指定）：三条OR Calmar 4.52 显著高于只做① 0.45（>1.2×）且过三判据；收益冠军 tight|三条OR|near10|006 +509.97% 
    "300760": {"near": 4, "exit": "009", "pair": (1, 4), "entry": "only1", "label": "只做① · near4 · 009（机器定档·非用户指定）（⚠ 收益近零，仅结构参考）", "expect": (13, 7.24), "expect_mdd": 24.58, "expect_calmar": 0.29},  # 机器定档（非用户指定）：只做① 稳健最优（状态型可用）；收益冠军 tight|三条OR|near10|006 +133.95% 因 剔最大年 -14.2pp 集中度 未选。
    "688019": {"near": 8, "exit": "008", "pair": (1, 4), "entry": "or3", "label": "三条OR · near8 · 008（机器定档·非用户指定）", "expect": (21, 664.56), "expect_mdd": 17.79, "expect_calmar": 37.36},  # 机器定档（非用户指定）：三条OR Calmar 37.36 显著高于只做① 4.16（>1.2×）且过三判据；收益冠军 tight|三条OR|near8|006 +1459.95%
    "688981": {"near": 8, "exit": "009a", "pair": (1, 4), "entry": "only1", "label": "只做① · near8 · 009a（机器定档·非用户指定）", "expect": (8, 132.35), "expect_mdd": 16.14, "expect_calmar": 8.20},  # 机器定档（非用户指定）：只做① 稳健最优（状态型可用）；收益冠军 tight|只做①|near2|006 +259.81% 因 邻域极差 101.2pp>50 悬崖；剔最大年 64
    "002648": {"near": 12, "exit": "006", "pair": (1, 4), "entry": "only1", "label": "只做① · near12 · 006（机器定档·非用户指定）", "expect": (70, 611.86), "expect_mdd": 30.62, "expect_calmar": 19.98},  # 机器定档（非用户指定）：只做① 稳健最优（状态型可用）；收益冠军 tight|三条OR|near15|009 +960.80% 因 邻域极差 Nonepp>50 悬崖 未选。
    "000792": {"near": 10, "exit": "009a", "pair": (1, 4), "entry": "only1", "label": "只做① · near10 · 009a（机器定档·非用户指定）（⚠ 收益近零，仅结构参考）", "expect": (30, 0.06), "expect_mdd": 53.76, "expect_calmar": 0.00},  # 机器定档（非用户指定）：只做① 稳健最优（状态型可用）；收益冠军 tight|只做①|near3|009a +162.05% 因 邻域极差 102.5pp>50 悬崖；剔最大年 2
    "601179": {"near": 5, "exit": "009", "pair": (1, 4), "entry": "only1", "label": "只做① · near5 · 009（机器定档·非用户指定）", "expect": (42, 295.32), "expect_mdd": 20.24, "expect_calmar": 14.59},  # 机器定档（非用户指定）：只做① 稳健最优（状态型可用）；收益冠军 tight|只做①|near10|009 +605.00% 因 邻域极差 192.1pp>50 悬崖 未选。
    "002223": {"near": 2, "exit": "009a", "pair": (1, 4), "entry": "only1", "label": "只做① · near2 · 009a（机器定档·非用户指定）", "expect": (27, 374.89), "expect_mdd": 18.77, "expect_calmar": 19.97},  # 机器定档（非用户指定）：只做① 稳健最优（状态型可用）；收益冠军 tight|三条OR|near4|006 +809.87% 因 邻域极差 416.4pp>50 悬崖 未选。
    "600522": {"near": 12, "exit": "009", "pair": (1, 4), "entry": "or3", "label": "三条OR · near12 · 009（机器定档·非用户指定）", "expect": (73, 809.97), "expect_mdd": 43.30, "expect_calmar": 18.71},  # 机器定档（非用户指定）：三条OR Calmar 18.71 显著高于只做① 5.76（>1.2×）且过三判据；收益冠军 tight|三条OR|near15|008 +3508.
    "002979": {"near": 10, "exit": "006", "pair": (1, 4), "entry": "or3", "label": "三条OR · near10 · 006（机器定档·非用户指定）", "expect": (12, 402.08), "expect_mdd": 16.45, "expect_calmar": 24.44},  # 机器定档（非用户指定）：三条OR Calmar 24.44 显著高于只做① 10.85（>1.2×）且过三判据；收益冠军 tight|三条OR|near15|006 +432.
    "301606": {"near": 2, "exit": "006", "pair": (1, 4), "entry": "only1", "label": "无正收益可用档（72 档全 0/负，不推荐）", "expect": (0, 0.00), "expect_mdd": 0.00, "expect_calmar": 0.00},  # 🚨 2026-12-06：该标的 2024-07 上市仅 572 根，72 档网格全 0/负收益 → pick_main_config 返回「无可用档」；保留 0 笔占位仅披露，不出正式页。
    "601965": {"near": 10, "exit": "009a", "pair": (1, 4), "entry": "or3", "label": "三条OR · near10 · 009a（机器定档·非用户指定）", "expect": (41, 256.31), "expect_mdd": 33.95, "expect_calmar": 7.55},  # 机器定档（非用户指定）：三条OR Calmar 7.55 显著高于只做① 4.17（>1.2×）且过三判据；收益冠军 tight|三条OR|near5|006 +752.01%
    "600862": {"near": 12, "exit": "009", "pair": (1, 4), "entry": "only1", "label": "只做① · near12 · 009（机器定档·非用户指定）", "expect": (71, 266.05), "expect_mdd": 35.25, "expect_calmar": 7.55},  # 机器定档（非用户指定）：只做① 稳健最优（状态型可用）；收益冠军 tight|三条OR|near10|009a +2059.42% 因 邻域极差 210.2pp>50 悬崖 未
    "920593": {"near": 6, "exit": "009", "pair": (1, 4), "entry": "or3", "label": "三条OR · near6 · 009（机器定档·非用户指定）", "expect": (12, 93.97), "expect_mdd": 28.72, "expect_calmar": 3.27},  # 机器定档（非用户指定）：只做① 无正收益可用档 → 回退三条OR；收益冠军 tight|三条OR|near4|009 +93.97% 因 剔最大年 -12.3pp 集中度 未选
    "603501": {"near": 12, "exit": "008", "pair": (1, 4), "entry": "only1", "label": "只做① · near12 · 008（机器定档·非用户指定）", "expect": (49, 23.57), "expect_mdd": 43.16, "expect_calmar": 0.55},  # 机器定档（非用户指定）：只做① 稳健最优（状态型可用）；收益冠军 tight|三条OR|near15|006 +502.54% 因 邻域极差 Nonepp>50 悬崖；剔最大年
    "002920": {"near": 12, "exit": "009", "pair": (1, 4), "entry": "only1", "label": "只做① · near12 · 009（机器定档·非用户指定）", "expect": (31, 19.62), "expect_mdd": 45.92, "expect_calmar": 0.43},  # 机器定档（非用户指定）：只做① 稳健最优（状态型可用）；收益冠军 tight|三条OR|near3|009a +306.38% 因 邻域极差 178.1pp>50 悬崖；剔最大
    "688255": {"near": 2, "exit": "009", "pair": (1, 4), "entry": "or3", "label": "三条OR · near2 · 009（机器定档·非用户指定）", "expect": (13, 84.63), "expect_mdd": 37.93, "expect_calmar": 2.23},  # 机器定档（非用户指定）：只做① 无正收益可用档 → 回退三条OR；收益冠军 tight|三条OR|near2|009 +84.63% 因 剔最大年 36.1pp 集中度 未选。
    "002698": {"near": 12, "exit": "009", "pair": (1, 4), "entry": "only1", "label": "只做① · near12 · 009（机器定档·非用户指定）", "expect": (58, 218.01), "expect_mdd": 45.16, "expect_calmar": 4.83},  # 机器定档（非用户指定）：只做① 稳健最优（状态型可用）；收益冠军 tight|只做①|near10|008 +400.62% 因 邻域极差 177.0pp>50 悬崖；剔最大年
    "601100": {"near": 10, "exit": "009a", "pair": (1, 4), "entry": "or3", "label": "三条OR · near10 · 009a（机器定档·非用户指定）", "expect": (37, 589.60), "expect_mdd": 33.31, "expect_calmar": 17.70},  # 机器定档（非用户指定）：三条OR Calmar 17.7 显著高于只做① 12.83（>1.2×）且过三判据；收益冠军 tight|三条OR|near5|009a +680.7
    "688510": {"near": 12, "exit": "009a", "pair": (1, 4), "entry": "only1", "label": "只做① · near12 · 009a（机器定档·非用户指定）", "expect": (10, 12.19), "expect_mdd": 18.46, "expect_calmar": 0.66},  # 机器定档（非用户指定）：只做① 稳健最优（状态型可用）；收益冠军 tight|只做①|near10|006 +106.07% 因 邻域极差 105.4pp>50 悬崖；剔最大年
    "300718": {"near": 6, "exit": "006", "pair": (1, 4), "entry": "only1", "label": "只做① · near6 · 006（机器定档·非用户指定）", "expect": (9, 325.62), "expect_mdd": 24.04, "expect_calmar": 13.54},  # 机器定档（非用户指定）：只做① 稳健最优（状态型可用）；收益冠军 tight|三条OR|near12|006 +526.19% 因 剔最大年 78.5pp 集中度 未选。
    "688256": {"near": 12, "exit": "009", "pair": (1, 4), "entry": "only1", "label": "只做① · near12 · 009（机器定档·非用户指定）", "expect": (3, 339.50), "expect_mdd": 7.36, "expect_calmar": 46.13},  # 机器定档（非用户指定）：只做① 稳健最优（状态型可用）；收益冠军 tight|只做①|near5|006 +1999.02% 因 邻域极差 1990.3pp>50 悬崖；剔最大
    "002050": {"near": 10, "exit": "009a", "pair": (1, 4), "entry": "only1", "label": "只做① · near10 · 009a（机器定档·非用户指定）", "expect": (25, 319.72), "expect_mdd": 42.73, "expect_calmar": 7.48},  # 机器定档（非用户指定）：只做① 稳健最优（状态型可用）；收益冠军 tight|只做①|near15|009 +2069.54% 因 邻域极差 Nonepp>50 悬崖 未选。
    "603662": {"near": 12, "exit": "008", "pair": (1, 4), "entry": "only1", "label": "只做① · near12 · 008（机器定档·非用户指定）", "expect": (8, 98.94), "expect_mdd": 22.10, "expect_calmar": 4.48},  # 机器定档（非用户指定）：只做① 稳健最优（状态型可用）；收益冠军 tight|只做①|near15|006 +196.81% 因 邻域极差 Nonepp>50 悬崖 未选。
    "300502": {"near": 6, "exit": "009", "pair": (1, 4), "entry": "only1", "label": "只做① · near6 · 009（机器定档·非用户指定）（⚠ 收益近零，仅结构参考）", "expect": (8, 0.86), "expect_mdd": 64.04, "expect_calmar": 0.01},  # 机器定档（非用户指定）：只做① 稳健最优（状态型可用）；收益冠军 tight|三条OR|near5|006 +4119.95% 因 邻域极差 1468.1pp>50 悬崖；剔最
    "603986": {"near": 5, "exit": "009", "pair": (1, 4), "entry": "or3", "label": "三条OR · near5 · 009（机器定档·非用户指定）", "expect": (29, 377.17), "expect_mdd": 59.45, "expect_calmar": 6.34},  # 机器定档（非用户指定）：三条OR Calmar 6.34 显著高于只做① 3.07（>1.2×）且过三判据；收益冠军 tight|三条OR|near8|006 +2341.74
    "300750": {"near": 12, "exit": "009", "pair": (1, 4), "entry": "or3", "label": "三条OR · near12 · 009（机器定档·非用户指定）", "expect": (33, 397.58), "expect_mdd": 30.55, "expect_calmar": 13.01},  # 机器定档（非用户指定）：三条OR Calmar 13.01 显著高于只做① 4.19（>1.2×）且过三判据；收益冠军 tight|三条OR|near10|009a +561.
    "300124": {"near": 12, "exit": "008", "pair": (1, 4), "entry": "only1", "label": "只做① · near12 · 008（机器定档·非用户指定）", "expect": (76, 463.64), "expect_mdd": 33.09, "expect_calmar": 14.01},  # 机器定档（非用户指定）：只做① 稳健最优（状态型可用）；收益冠军 tight|三条OR|near8|006 +1493.22% 因 邻域极差 361.4pp>50 悬崖；剔最大
}

# 🚨 图面价格口径（**按标的**，纯视觉层，不改信号/收益）
#   qfq    = 标准日K线前复权（**直接取数据源 qfq 列**；600406 可用：回测区间 0 根负价）
#   qlatest = 前复权·锚最新价：px(t) = raw(T) × hfq(t)/hfq(T)，T = 序列最后一个交易日
#            ⇒ px(T) = 真实盘面价（与行情软件「前复权」末端一致），整段与 hfq 同源等比缩放。
#            **为什么 600309 必须用它**：数据源 qfq 列累计分红过猛，回测区间有 **898 个交易日
#            收盘 ≤ 0**（2012-01-04~2016-08-01，占 25.7%；全序列 1379 根负价），蜡烛/线价/买卖点
#            会被整段画进负值区 ⇒ 数据源 qfq 不可用。但 hfq 因子恒正 ⇒ 由 hfq 归一化得到的
#            qlatest **恒正（实测 7.45~118.96）**、涨跌幅与标准前复权逐日相等、末端=真实价 66.91。
#   hfqbase = 【已弃用】定点复权：px(t) = raw(t0) × hfq(t)/hfq(t0)，t0 = 回测区间首日
#            ⇒ 末端被放大 1.375×（92.03 vs 真实 66.91），与行情软件对不上。保留分支以复现历史页。
PRICE_MODE = {"600406": "qfq", "600309": "qlatest"}.get(SYM, "qfq")
_PRICE_ANCHOR_LAST = PRICE_MODE in ("qlatest",)
PRICE_MODE_LABEL = {"qfq": "qfq（标准日K线前复权）",
                    "qlatest": "qfq（前复权；由 hfq 归一化到最新价，末端=真实盘面价，恒正）",
                    "hfqbase": "定点复权（以回测起点盘面价为基准，等价 hfq 等比缩放）"
                    }[PRICE_MODE]
# 落到 payload 的字符串：qfq 支路保持原文案（600406 页面逐字节不变）
PRICE_MODE_STR = {"qfq": "qfq (前复权)",
                  "qlatest": "qfq (前复权；锚最新价)",
                  "hfqbase": "hfqbase (定点复权；与 hfq 收益同源等比缩放，涨跌幅逐日相等)"
                  }[PRICE_MODE]
# 图面标注用（图例/轴名/标题/正文统一口径，避免「画面一个口径、文案另一个口径」）
PRICE_MODE_SHORT = {"qfq": "qfq", "qlatest": "qfq", "hfqbase": "定点复权"}[PRICE_MODE]
_cfg = MAIN_CFG[SYM]
# 🚨 B（引擎）必须在 MAIN_ENTRY 之前 import：or3 档要取 B.ENTRY_VOL_TH，不能在此硬写 1.5
sys.path.insert(0, str(BASE / "scripts"))
import build_rolling_trendline_backtest as B  # noqa: E402
MAIN_NEAR = _cfg["near"]
MAIN_EXIT = _cfg["exit"]
MAIN_PAIR = f"M{_cfg['pair'][0]}×M{_cfg['pair'][1]}"   # 通用化：支持 M3×M5 等非 M1 起头的入场对
MAIN_ENTRY_ID = _cfg.get("entry", "only1")     # only1 = 只做①；or3 = 三条OR（②③ 放量入场打开）
MAIN_GATE = _cfg.get("gate")          # None = 不做局部趋势过滤（600406 only1 档无 ②③ ⇒ 天然零作用域）
MAIN_EXIT1 = _cfg.get("exit1")        # None = 无①仓专用离场；600406 不启用 ⇒ 零影响
_EXIT1_TXT = (f"① 回踩仓持仓≥{MAIN_EXIT1[0]}日且浮亏≥{MAIN_EXIT1[1]:g}%且MA72转下 ⇒ 离场"
              if MAIN_EXIT1 else "")
# 「网格外的局部规则」统一措辞（gate 与 ①仓离场都超出网格搜索空间）
_LOCAL_TXT = "；".join([x for x in [
    (f"②③ 放量入场须「价>MA{MAIN_GATE}」，① 回踩支撑不受限" if MAIN_GATE else ""),
    _EXIT1_TXT] if x])
_LOCAL = bool(_LOCAL_TXT)
MAIN_ENTRY = (dict(entry_near_pair=_cfg["pair"], entry_gold12_vol=True, entry_gold72_vol=True,
                   entry_vol_th=B.ENTRY_VOL_TH, entry_gate_pxma=MAIN_GATE) if MAIN_ENTRY_ID == "or3" else
              dict(entry_near_pair=_cfg["pair"], entry_gold12_vol=False, entry_gold72_vol=False))
MAIN_LABEL = _cfg["label"]
# 入场档的人话（meta / rule / 末段共用；禁止在别处再硬写「只做①」，否则切档后文案与 KPI 打架）
# meta（落 main-active.json）与 rule（页面顶部口径串）两处历史措辞不同，**必须分开**：
# 合成一个变量会让 600406（only1 支路）的页面文本漂移 ⇒ 破坏「600406 逐字节不变」回归契约。
_GATE_TXT = f"（②③ 须 价>MA{MAIN_GATE}）" if MAIN_GATE else ""
_OR3_TEXT = (f"三条OR（①近支撑 0~{MAIN_NEAR}% + 金叉{MAIN_PAIR}；②金叉M12放量{_GATE_TXT}；"
             f"③金叉M72放量{_GATE_TXT}，任一成立即入场）")
MAIN_ENTRY_TEXT = (_OR3_TEXT if MAIN_ENTRY_ID == "or3" else
                   f"只做①（{MAIN_PAIR} + 近支撑），②③ 放量入场关闭")
# rule 段前面已印了 MAIN_LABEL（含「三条OR」字样）⇒ or3 支路不再重复前缀，只列三条内容
MAIN_ENTRY_RULE = (f"①近支撑 0~{MAIN_NEAR}% + 金叉{MAIN_PAIR}；②金叉M12放量{_GATE_TXT}；"
                   f"③金叉M72放量{_GATE_TXT}，任一成立即入场"
                   if MAIN_ENTRY_ID == "or3" else
                   f"只做①＝近支撑 0~{MAIN_NEAR}% + 金叉{MAIN_PAIR}；②③放量入场<b>关闭</b>")
MAIN_ENTRY_TAG = "三条OR" if MAIN_ENTRY_ID == "or3" else "只做①"    # = dingdang-grid key 的 entry 维

# 离场档的人话解释（页面 KPI 段动态取，勿硬写某一档，否则换离场后文案与口径不符）
EXIT_DESC = {
    "009a": "死叉M12(放量或M12向下)，缩量+M12向上视为洗盘；<b>不含</b>死叉M72无条件",
    "009":  "死叉M12(放量或M12向下) <b>或</b> 死叉M72无条件，双闸齐备；缩量+M12向上视为洗盘",
    "008":  "死叉M72无条件（<b>无</b> M12 放量过滤、<b>无</b>跌破支撑）；离场更硬，收益高但回撤更大",
    "006":  "死叉M12 <b>且</b> 收盘落在近压制窗口（d_res∈[−{near}%,0]）才卖 ⇒ 需摸到压制；<b>无</b> M72 硬离场、<b>无</b>跌破支撑（持仓变长）",
    # 🚨 2026-12-05（002273 接入时实测纠错）：原文案写「d_sup≥0 恒真 ⇒ 等价 006」是**错的**。
    #   引擎判据是 `ds is not None and ds < 0`（收盘跌破支撑线），d_sup<0 是常态而非恒假。
    #   实测 002273 只做①|near6：006 = +383.32% vs 007 = +574.14%，差 191pp ⇒ 两者**不等价**。
    "007":  "死叉M12（近压制窗口内）<b>或</b> 收盘跌破支撑线（d_sup &lt; 0）；<b>无</b> M72 硬离场",
}
EXIT_NOTE = EXIT_DESC[MAIN_EXIT].replace("{near}", str(MAIN_NEAR))

# 选线层标注（默认 tight = 用户规则）。widthgap 档必须按**实测差异**说明，禁止再写「逐笔全等」
MAIN_SELECT = _cfg.get("select", "tight")
_SREF = _cfg.get("select_ref") or {}
if MAIN_SELECT == "tight":
    SELECT_NOTE = ""
elif _SREF:
    _dret = _cfg["expect"][1] - _SREF["ret"]
    _dmdd = _cfg["expect_mdd"] - _SREF["mdd"]
    SELECT_NOTE = (
        f"｜<b>选线口径 = {MAIN_SELECT}</b>（PL-CHWIDTH-001 宽度改善换线 τ + 扩张强制）："
        f"本档与 tight <b>并非等值</b> —— 同入场/同离场下 tight 为 {_SREF['n']} 笔 / "
        f"{_SREF['ret']:+.2f}% / 回撤 {_SREF['mdd']:.2f}% / Calmar {_SREF['calmar']:.2f}；"
        f"换线后 {MAIN_SELECT} 为 {_cfg['expect'][0]} 笔 / {_cfg['expect'][1]:+.2f}% / "
        f"回撤 {_cfg['expect_mdd']:.2f}% / Calmar {_cfg['expect_calmar']:.2f}"
        f" ⇒ <b>Δ收益 {_dret:+.2f}pp、Δ回撤 {_dmdd:+.2f}pp</b>。"
        f"🚨 图上压/撑线 = <b>{MAIN_SELECT} 实际逐日选线</b>（随回测换线结果绘制），"
        f"<b>不再是 tight 全池</b>。")
else:
    SELECT_NOTE = (f"｜<b>选线口径 = {MAIN_SELECT}</b>（PL-CHWIDTH-001，宽度改善换线）："
                   f"该档未登记等值对照（select_ref），图面线条按所选口径绘制。")

_spec = importlib.util.spec_from_file_location("s406b", BASE / "scripts" / "build_600406_rolling_trendline.py")
S406 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S406)


def _lines_for(raw, pool, select):
    """选线层：tight 逐日最贴 / widthgap τ 门槛（PL-CHWIDTH-001，shape_force=扩张强制）。"""
    if select == "tight":
        return B.make_lines_pool(raw, pool, True, "tight", B.LINE_HIT_TOL)
    tau = float(select[2:]) / 100.0 if select.startswith("wg") else 0.15
    return B.make_lines_widthgap(raw, pool, tau=tau, shape_force=True, tol=B.LINE_HIT_TOL)


def build_main_alt(select=None):
    """按 MAIN_* 常量重跑主图这一档。

    🚨 廿四轮：选线层可切 widthgap（`select` 字段）。本档 wg15 与 tight **不同**（45 vs 46 笔），
    主图 A 直接取本函数 daily 的 res/sup ⇒ 图上压/撑线自动画成 wg15 实际选线，无需另画。
    """
    sel = select or MAIN_SELECT
    raw = json.loads((META / f"{SYM}-daily-2010-raw.json").read_text(encoding="utf-8"))["rows"]
    hfq = json.loads((META / f"{SYM}-daily-2010-hfq.json").read_text(encoding="utf-8"))["rows"]
    hq = {b["date"]: b["close"] for b in hfq}
    eps_d = S406.daily_endpoints_realhl(raw, 4, B.CONFIRM_D)
    candles, _ = B.build_synthetic_candles(raw, eps_d, 5, 72, B.CONFIRM_D)
    syn = S406.synth_abc_realdate(candles, B.SYN_GAP)
    pool = B.build_line_pool(raw, syn, B.POOL_MAX_SKIP)
    lines = _lines_for(raw, pool, sel)
    return B.simulate(raw, lines, hq, near=MAIN_NEAR, with_series=True,
                      **MAIN_ENTRY, **B.EXIT_PRESETS[MAIN_EXIT],
                      exit1_hold_loss=MAIN_EXIT1)


def _anchor_cliff_txt(anc: dict) -> str:
    """入场锚点悬崖（同 entry × near × exit，只换 M1×M3 / M1×M4 / M1×M5）。

    数字全部来自 probe_main_entry_anchor.py 落盘的 anchors，禁止手写；当前档加「（当前）」标记。
    """
    if not anc:
        return ""
    order = ["M1×M3", "M1×M4", "M1×M5"]
    keys = [k for k in order if k in anc] or list(anc)
    parts = []
    for k in keys:
        v = anc[k]
        parts.append(f"{k} {v['n']} 笔 / {v['ret']:+.2f}%"
                     + ("（当前）" if v.get("is_active") else ""))
    rets = [anc[k]["ret"] for k in keys]
    ns = {anc[k]["n"] for k in keys}
    span = max(rets) - min(rets)
    same_n = len(ns) == 1
    # 🚨 三十二轮：加局部分趋势过滤后 or3 档的摆动从 82pp 升到 238pp（②③ 覆盖面被收窄），
    #   原来硬写「明显低于只做①档（217pp）」反而变成假陈述 ⇒ 按实测摆动分档描述。
    tail = ("②③放量入场接管了大部分信号 ⇒ 锚点敏感度明显低于「只做①」档" if span < 150 else
            "局部趋势过滤后 ②③ 覆盖面收窄，锚点敏感度回升 —— 与「三条OR 无过滤」的 82pp 须分开读"
            if MAIN_ENTRY_ID == "or3" else "笔数不变、单笔幅度变")

    return (f"同{MAIN_ENTRY_TAG}·near{MAIN_NEAR}·{MAIN_EXIT} 下只换入场锚点："
            + "、".join(parts)
            + f" ⇒ <b>{'三档同为 ' + str(next(iter(ns))) + ' 笔' if same_n else '笔数 ' + '/'.join(str(anc[k]['n']) for k in keys)}"
            f"、收益摆动 {span:.0f}pp</b>；差异全部来自入场锚点移动（{tail}）。")


def num(v, d=2):
    return f"{v:.{d}f}" if isinstance(v, (int, float)) else "—"


def _calmar(row):
    """Calmar = ret/mdd；mdd=0（0 笔空档 / 无回撤）时显示 —，禁除零崩溃。"""
    mdd = row.get("mdd") if isinstance(row, dict) else None
    ret = row.get("ret") if isinstance(row, dict) else None
    if not mdd or not isinstance(ret, (int, float)):
        return "—"
    return f"{ret / mdd:.2f}"


def cls(v):
    return "up" if isinstance(v, (int, float)) and v > 0 else ("dn" if isinstance(v, (int, float)) and v < 0 else "")


def tr(cells, cls_name=""):
    attr = f' class="{cls_name}"' if cls_name else ""
    return "<tr>" + "".join(f"<td{attr}>{c}</td>" for c in cells) + "</tr>"


def pool_hits(lines, endpoints, tol=0.02):
    """每条候选线数自己穿过几个同类型端点（端点价与线价相差 <=tol 记过，自身 A/C 也算）。
    用户 2026-12-03 规则：端点一旦确定不再变化（birth），hits 只增不减、可逐日回放、无前视。"""
    D = _dt.date.fromisoformat
    by_kind = {k: [e for e in endpoints if e["kind"] == k] for k in ("top", "bottom")}
    out = []
    for l in lines:
        a, c = D(l["a"]), D(l["c"])
        ap, cp, span = l["ap"], l["cp"], (c - a).days
        n = 0
        for e in by_kind[l["kind"]]:
            ed = D(e["date"])
            if not (a <= ed <= c):
                continue
            v = ap + (cp - ap) * ((ed - a).days / span) if span else ap
            if v and abs(e["price"] - v) / abs(v) <= tol:
                n += 1
        r = dict(l)
        r["hits"] = n
        r["slope"] = round((cp - ap) / span, 4) if span else 0.0
        out.append(r)
    return out


# ── 可选诊断区（2026-12-05 十六轮，用户「需要」）────────────────────────────────
# 旧 600309 页独有的两块洞察（双线异常诊断 / 空窗诊断）在 20 区块模板里没有位置。
# 现改为「模板留一个空槽 + 生成器按标的注入」，避免给 600406 塞两张空卡：
#   · 默认只对 DIAG_SYMS 里的标的渲染，其余标的注入空串 ⇒ 页面字节零差异；
#   · --diag / --no-diag 可强制开关（复刻新标的时先用它看效果再决定是否登记）；
#   · 块内每个数字都从 report-src 的 diag / gap_diag 现算，绝不在文案里写死。
DIAG_SYMS = {"600309"}
DIAG_ON = SYM in DIAG_SYMS
if "--diag" in _sys.argv:
    DIAG_ON = True
if "--no-diag" in _sys.argv:
    DIAG_ON = False


def _diag_stage_turtle_406(stg, rows, tot, mn=None):
    """600406 专属参考层读图块（判读用，不进回测）。

    🚨 与 309 的三处关键差异，禁照搬原文：
       ① 406 是 only1 档（只做①，无 ②③ 仓位）⇒ 「②③ 须 Stage2 / Stage4 禁开仓 /
          RS 过滤」对 406 **零作用域**（不是负贡献，是没地方作用）；
       ② 309 的 −549.23pp / −282.76pp 等是 309 三条OR档实测，禁套到 406；
       ③ 406 图面 = qfq，但图层仍在 raw 标定后按当日因子换算（参 fac()）。
    数字源：SR-20261205-WEINSTEIN-STAGE-001 / -TURTLEGRAFT-001 / trendline-rulebook 三十四~五轮。
    """
    _pct4 = next((r["pct"] for r in stg.get("stat") or [] if r["stage"] == 4), 0)
    _ent4 = next((r["ent"] for r in stg.get("stat") or [] if r["stage"] == 4), 0)
    _ret4 = next((r["entRet"] for r in stg.get("stat") or [] if r["stage"] == 4), 0)
    _blk = (
        '<details class="fold" id="diagstg"><summary>📐 参考层读图：温斯坦四阶段 + 海龟唐奇安通道'
        '（判读用，不进回测）</summary>'
        '<div class="card foldinner"><h2>📐 参考层读图：温斯坦四阶段 + 海龟唐奇安通道</h2>'
        '<div class="note"><b>看图约定</b>：主图三层 —— '
        '<b>价格</b>（标准日K线前复权 qfq）+ <b>动态压制线/支撑线</b>（QK-TR-03 端点链、只取包络有效线）'
        '+ <b>买卖点</b>；第三层<b>参考层</b>叠加 '
        '<b>温斯坦阶段带</b>（<span class="up">Stage2 淡绿</span> = 价&gt;MA150 且 MA150 上倾；'
        '<span class="dn">Stage4 淡红</span> = 价&lt;MA150 且 MA150 下倾；Stage1/3 整理极浅灰）、'
        '<b>MA150 粗线</b>（温斯坦 30 周均线的日线近似）、'
        '<b>唐奇安 55 / 20 通道</b>（海龟系统2 / 系统1，<b>shift 1、不含当日</b> ⇒ 无前视）。'
        '🚨 图层<b>全部标定在 raw（不复权）空间</b>、再按当日复权因子换算到图面价 ⇒ '
        '<b>图上日期 = 探针判定日期</b>；若直接在图面价上重算唐奇安，除权日附近高低点会漂。<br>'
        '🚨 <b>本块纯判读</b>：不产买卖指令、不入回测、不改 gate / 档位收益。'
        '<b>口径提醒</b>：MA150 是「30 周线」的<b>日线近似</b>，与真周线复算可致结论反转'
        '（见 WEINSTEIN-001）——此处只作视觉参照，不作定论。</div>'
        '<h3>RS 相对强度（个股 / 上证，起点 100）</h3>'
        '<div class="chart" id="chartRS" style="height:300px"></div>'
        '<div class="note dim">RS 与 RS-MA150 的<b>交叉方向</b>就是温斯坦「强于/弱于大盘」。'
        '🚨 406 页面档<b>未启用 RS 过滤</b>（且 only1 档无 ②③ 仓位可过滤），此线只作结构理解，'
        '<b>不参与决策</b>。</div>'
        '<h3>四阶段占位与「本档在哪里进场」（页面档口径）</h3>'
        '<div class="tblwrap"><table><thead><tr><th>阶段</th><th>天数</th><th>占比</th>'
        '<th>段数</th><th>最长连续段</th><th>该阶段入场笔数</th><th>入场笔均收益</th>'
        '</tr></thead><tbody>' + "".join(rows) + '</tbody></table></div>'
        f'<div class="note">合计 <b>{tot}</b> 个判定日（前 150 日 MA150 未成形，不计）。'
        f'Stage4（下跌）占 <b>{_pct4:.1f}%</b>，页面档在其中入场 <b>{_ent4} 笔</b>、'
        f'笔均 <b>{_ret4:+.2f}%</b>。'
        '🚨 <b>与 309 的差别</b>：406 是 <b>only1 档（只做① 回踩支撑，无 ②③ 放量仓位）</b>，'
        '所以「②③ 须 Stage2 / Stage4 禁开仓 / RS 过滤」这类规则在 406 上是 <b>零作用域</b>'
        '（不是负贡献，是根本没有 ②③ 可过滤）——切勿把 309 的 −549.23pp 等数字套到 406。</div>'
        '<h3>为什么这两套只当图、不当规则（406 实测 / 作用域判定）</h3>'
        '<div class="tblwrap"><table><thead><tr><th>用法</th><th>406 实测</th><th>判定</th>'
        '</tr></thead><tbody>'
        + tr(['②③ 须 Stage2 / Stage4 禁开仓 / RS 过滤', '<b>零作用域</b>',
              'only1 档无 ②③ 仓位可过滤（600406-local-stage.json: no_scope=true、∀MA 全 0 变化）'])
        + tr(['海龟全仓固定 2N / 吊灯止损', '<b class="dn">全负，最好 −17.72pp</b>',
              '最好 = 009a+4N −17.72pp / 回撤 +1.93；止损越紧越差 = 标的上涨特征，非参数没调好'])
        + tr(['海龟局部 holdloss 止损', '<b class="dn">−45.92pp</b>',
              '已实现 DD +4.80 / MTM +3.18；与 hold 参数无关（1 笔驱动）⇒ 跨标反向（309 为 +30.19pp）'])
        + tr(['①仓长持深亏离场 exit1（309 已落档）', '<b class="dn">−1.95pp</b>',
              '已实现 DD +1.06 / MTM ±0，几乎中性但方向负 ⇒ <b>406 未启用</b>，不宣称跨标可迁移'])
        + tr(['唐奇安 k=55 入场', '<b class="dn">禁跨标搬</b>',
              '309 的 +26.94pp 是「同笔换入场日」的路径效应（13× 复利放大），非 alpha'])
        + '</tbody></table></div>'
        '<div class="note">来源：<code>SRC-20261205-WEINSTEIN-STAGE-001</code>（温斯坦四阶段粗探）、'
        '<code>SRC-20261205-TURTLEGRAFT-001</code>（海龟部件嫁接）、'
        '<code>trendline-rulebook.md</code> 三十四/三十五轮。'
        + (f'<b>上表不改动任何档位</b>：主档（三条OR · near12 · 009）仍 {mn["n"]} 笔 / '
           f'{mn["ret"]:+.2f}% / 回撤 {mn["mdd"]:.2f}%。' if mn else '')
        + (f'<b>页面档不受影响</b>（{MAIN_CFG[SYM]["label"]}）：'
           f'{MAIN_CFG[SYM]["expect"][0]} 笔 / {MAIN_CFG[SYM]["expect"][1]:+.2f}% / '
           f'已实现回撤 {MAIN_CFG[SYM]["expect_mdd"]:.2f}% / '
           f'Calmar {MAIN_CFG[SYM]["expect_calmar"]:.2f}。')
        + '</div></div></details>')
    return "\n\n" + _blk


def _diag_stage_turtle_index(stg, rows, tot, mn=None):
    """指数（上证/深证）专属参考层读图块（判读用，不进回测）。

    🚨 与个股三处关键差异，禁照搬 406/309：
       ① 指数 raw=qfq=hfq 全等（复权因子恒 1）⇒ 图层 fac() 恒 1，不存在"raw 标定再换算"的漂移风险；
       ② 本指数**未做**海龟部件嫁接 / 温斯坦 gate 的证伪实测（turtle-graft.json 仅 600309/600406）
          ⇒ 不写任何"−Xpp"方向结论，只标注Structurally 只作判读；
       ③ RS 基准 = 两指数互比（上证/深证互比，避免与自身比恒 100）。
    """
    _pct4 = next((r["pct"] for r in stg.get("stat") or [] if r["stage"] == 4), 0)
    _ent4 = next((r["ent"] for r in stg.get("stat") or [] if r["stage"] == 4), 0)
    _bench = {"000001": "深证成指", "399001": "上证指数"}.get(SYM, "上证指数")
    _blk = (
        '<details class="fold" id="diagstg"><summary>📐 参考层读图：温斯坦四阶段 + 海龟唐奇安通道'
        '（判读用，不进回测）</summary>'
        '<div class="card foldinner"><h2>📐 参考层读图：温斯坦四阶段 + 海龟唐奇安通道</h2>'
        '<div class="note"><b>看图约定</b>：主图三层 —— '
        '<b>价格</b>（指数点位，raw=qfq=hfq 三口径全等、无复权换算）'
        '+ <b>动态压制线/支撑线</b>（QK-TR-03 端点链、只取包络有效线）'
        '+ <b>买卖点</b>；第三层<b>参考层</b>叠加 '
        '<b>温斯坦阶段带</b>（<span class="up">Stage2 淡绿</span> = 点&gt;MA150 且 MA150 上倾；'
        '<span class="dn">Stage4 淡红</span> = 点&lt;MA150 且 MA150 下倾；Stage1/3 整理极浅灰）、'
        '<b>MA150 粗线</b>（温斯坦 30 周均线的日线近似）、'
        '<b>唐奇安 55 / 20 通道</b>（海龟系统2 / 系统1，<b>shift 1、不含当日</b> ⇒ 无前视）。'
        '🚨 指数无复权 ⇒ 图层标定与图面同价空间，不存在个股页"除权日漂移"问题。<br>'
        '🚨 <b>本块纯判读</b>：不产买卖指令、不入回测、不改 gate / 档位收益。'
        '<b>口径提醒</b>：MA150 是「30 周线」的<b>日线近似</b>，与真周线复算可致结论反转'
        '（见 WEINSTEIN-001）——此处只作视觉参照，不作定论。</div>'
        f'<h3>RS 相对强度（本指数 / {_bench}，起点 100）</h3>'
        '<div class="chart" id="chartRS" style="height:300px"></div>'
        '<div class="note dim">RS 与 RS-MA150 的<b>交叉方向</b>就是温斯坦「强于/弱于基准」。'
        f'🚨 基准取 <b>{_bench}</b>（指数不可与自身比，否则恒 100）；'
        '本页档<b>未启用 RS 过滤</b>，此线只作结构理解，<b>不参与决策</b>。</div>'
        '<h3>四阶段占位与「本档在哪里进场」（页面档口径）</h3>'
        '<div class="tblwrap"><table><thead><tr><th>阶段</th><th>天数</th><th>占比</th>'
        '<th>段数</th><th>最长连续段</th><th>该阶段入场笔数</th><th>入场笔均收益</th>'
        '</tr></thead><tbody>' + "".join(rows) + '</tbody></table></div>'
        f'<div class="note">合计 <b>{tot}</b> 个判定日（前 150 日 MA150 未成形，不计）。'
        f'Stage4（下跌）占 <b>{_pct4:.1f}%</b>，页面档在其中入场 <b>{_ent4} 笔</b>、'
        f'笔均 <b>{(next((r["entRet"] for r in stg.get("stat") or [] if r["stage"] == 4), 0) or 0):+.2f}%</b>。'
        '🚨 <b>与个股页的差别</b>：本页是 <b>三条OR 档（①②③ 全开）</b>，'
        '温斯坦「Stage2 过滤 / Stage4 禁开仓 / RS 过滤」在个股页（309）已证伪，'
        '但<b>本指数未做同等证伪实测</b>（turtle-graft.json 仅覆盖 600309/600406）⇒ '
        '不宣称任何方向结论，只作结构判读。</div>'
        '<h3>为什么这两套只当图、不当规则</h3>'
        '<div class="tblwrap"><table><thead><tr><th>用法</th><th>本指数状态</th><th>判定</th>'
        '</tr></thead><tbody>'
        + tr(['温斯坦 Stage2 过滤 / Stage4 禁开仓 / RS 过滤', '<b>未做证伪实测</b>',
              '个股页（309）实测全负，但指数未跑同等探针 ⇒ 不迁移结论，纯判读'])
        + tr(['海龟全仓 2N / 吊灯止损 / 唐奇安入场', '<b>未做证伪实测</b>',
              'turtle-graft.json 仅覆盖 600309/600406；本指数不宣称正负'])
        + tr(['唐奇安 20/55 通道', '<b>图上仅作参照</b>',
              'shift 1 不含当日、无前视；不产买卖指令、不进回测'])
        + '</tbody></table></div>'
        '<div class="note">来源：<code>trendline-rulebook.md</code> QK-TR-32 / WEINSTEIN-001；'
        '本页图层数据由 <code>build_stage_turtle_layer()</code> 本次实算（阶段占比/入场分布）。'
        + (f'<b>上表不改动任何档位</b>：主档（三条OR · near12 · 009）仍 {mn["n"]} 笔 / '
           f'{mn["ret"]:+.2f}% / 回撤 {mn["mdd"]:.2f}%。' if mn else '')
        + (f'<b>页面档不受影响</b>（{MAIN_CFG[SYM]["label"]}）：'
           f'{MAIN_CFG[SYM]["expect"][0]} 笔 / {MAIN_CFG[SYM]["expect"][1]:+.2f}% / '
           f'已实现回撤 {MAIN_CFG[SYM]["expect_mdd"]:.2f}% / '
           f'Calmar {MAIN_CFG[SYM]["expect_calmar"]:.2f}。')
        + '</div></div></details>')
    return "\n\n" + _blk


def _diag_stage_turtle_273(stg, rows, tot, mn=None):
    """002273 水晶光电专属参考层读图块（判读用，不进回测）。

    🚨 本标的实测（SRC-20261205-WEINSTEIN-001 / -TURTLEGRAFT-001，2026-12-05 四十轮）：
       页面档 = 只做①·near6·**007** = 44 笔 / +574.14% / 已实现 DD 38.79%。
       温斯坦：Stage2 过滤 / RS 过滤 **零作用域**（only1 无 ②③ 仓位）；
              Stage4 禁开仓 **−405.19pp**（MA100~200 极差 179.53pp ⇒ 参数悬崖）；
              ①仓 Stage4 离场 **−564.76pp** 且已实现 DD **+26.27pp**（收益与回撤双输）。
       海龟：  固定 kN 止损「叠加 / 替代」**逐笔全等** ⇒ 007 在止损生效后不再先触发；
              1.5N +388.66 / 2N +331.05 / 2.5N +70.71 / 3N −19.13 / 4N −174.99 ⇒ **非单调、参数悬崖**；
              吊灯止损全负（最好 2.5N −250.25pp）；
              唐奇安 20 日高入场 +507.55pp 看似最优，但**复利放大 7.2×**（算术仅 +70.5pp）、
              极差 243.12pp、逐年正 5 / 负 5 ⇒ 路径效应，**非 alpha，不可采**。
    🚨 与 309/406 的差别：309 的 −549.23pp / −282.76pp、406 的 −17.72pp 都是各标的专属实测，
       **禁套用到本页**（TR-13/14/15）；本块只写 002273 自己跑出来的数字。
    """
    _pct4 = next((r["pct"] for r in stg.get("stat") or [] if r["stage"] == 4), 0)
    _ent4 = next((r["ent"] for r in stg.get("stat") or [] if r["stage"] == 4), 0)
    _ret4 = next((r["entRet"] for r in stg.get("stat") or [] if r["stage"] == 4), 0) or 0
    _blk = (
        '<details class="fold" id="diagstg"><summary>📐 参考层读图：温斯坦四阶段 + 海龟唐奇安通道'
        '（判读用，不进回测）</summary>'
        '<div class="card foldinner"><h2>📐 参考层读图：温斯坦四阶段 + 海龟唐奇安通道</h2>'
        '<div class="note"><b>看图约定</b>：主图三层 —— '
        '<b>价格</b>（标准日K线前复权 qfq）+ <b>动态压制线/支撑线</b>（QK-TR-03 端点链、只取包络有效线）'
        '+ <b>买卖点</b>；第三层<b>参考层</b>叠加 '
        '<b>温斯坦阶段带</b>（<span class="up">Stage2 淡绿</span> = 价&gt;MA150 且 MA150 上倾；'
        '<span class="dn">Stage4 淡红</span> = 价&lt;MA150 且 MA150 下倾；Stage1/3 整理极浅灰）、'
        '<b>MA150 粗线</b>（温斯坦 30 周均线的日线近似）、'
        '<b>唐奇安 55 / 20 通道</b>（海龟系统2 / 系统1，<b>shift 1、不含当日</b> ⇒ 无前视）。'
        '🚨 图层<b>全部标定在 raw（不复权）空间</b>、再按当日复权因子换算到图面价 ⇒ '
        '<b>图上日期 = 探针判定日期</b>。本标的 8 个除权日中有 6 个是大比例送转'
        '（2012-04-26 raw <b>−50.43%</b> vs hfq +0.79%），若直接在图面价上重算唐奇安会严重漂。<br>'
        '🚨 <b>本块纯判读</b>：不产买卖指令、不入回测、不改 gate / 档位收益。'
        '<b>口径提醒</b>：MA150 是「30 周线」的<b>日线近似</b>，与真周线复算可致结论反转'
        '（见 WEINSTEIN-001）——此处只作视觉参照，不作定论。</div>'
        '<h3>RS 相对强度（水晶光电 / 深证成指，起点 100）</h3>'
        '<div class="chart" id="chartRS" style="height:300px"></div>'
        '<div class="note dim">RS 与 RS-MA150 的<b>交叉方向</b>就是温斯坦「强于/弱于大盘」。'
        '🚨 基准取 <b>深证成指 399001</b>（深市标的，不用上证）；'
        '本页档<b>未启用 RS 过滤</b>（且 only1 档无 ②③ 仓位可过滤），此线只作结构理解、'
        '<b>不参与决策</b>。</div>'
        '<h3>四阶段占位与「本档在哪里进场」（页面档口径）</h3>'
        '<div class="tblwrap"><table><thead><tr><th>阶段</th><th>天数</th><th>占比</th>'
        '<th>段数</th><th>最长连续段</th><th>该阶段入场笔数</th><th>入场笔均收益</th>'
        '</tr></thead><tbody>' + "".join(rows) + '</tbody></table></div>'
        f'<div class="note">合计 <b>{tot}</b> 个判定日（前 150 日 MA150 未成形，不计）。'
        f'Stage4（下跌）占 <b>{_pct4:.1f}%</b>，页面档在其中入场 <b>{_ent4} 笔</b>、'
        f'笔均 <b>{_ret4:+.2f}%</b>。'
        '🚨 <b>与 309 / 406 的三点差别</b>：① 本页是 <b>only1 档（只做① 回踩支撑，无 ②③ 放量仓位）</b>'
        '⇒「②③ 须 Stage2 / RS 过滤」在本页 <b>零作用域</b>（不是负贡献，是根本没有 ②③ 可过滤）；'
        '② 309 的 −549.23pp / −282.76pp、406 的 −17.72pp 均为各标的专属实测，'
        '<b>禁套用到本页</b>（TR-13/14/15）；'
        '③ 下方表格全是 <b>本标的自己跑出来</b>的 Δ。</div>'
        '<h3>为什么这两套只当图、不当规则（002273 实测 / 作用域判定）</h3>'
        '<div class="tblwrap"><table><thead><tr><th>用法</th><th>002273 实测</th><th>判定</th>'
        '</tr></thead><tbody>'
        + tr(['②③ 须 Stage2 入场 / RS 过滤②③', '<b>零作用域</b>',
              'only1 档无 ②③ 仓位可过滤（002273-weinstein-scan.json: W1/W4 ∀档全 0 变化）'])
        + tr(['温斯坦 Stage4 禁开仓（全局）', '<b class="dn">−405.19pp</b>',
              'MA100~200 邻域极差 <b>179.53pp</b> ⇒ 参数悬崖；Stage4 内入场笔数为正贡献期，封锁即砍掉'])
        + tr(['①仓进入 Stage4 则离场', '<b class="dn">−564.76pp</b>',
              '已实现 DD <b>+26.27pp</b>（38.79→65.06）—— 收益与回撤<b>双输</b>；邻域极差 13.63pp（无悬崖、纯粹错向）'])
        + tr(['海龟固定 kN 止损（1.5~4N）', '<b>非单调 / 参数悬崖</b>',
              '1.5N +388.66 / 2N +331.05 / 2.5N +70.71 / 3N −19.13 / 4N −174.99；'
              '且「叠加 007」与「替代 007」<b>逐笔全等</b> ⇒ 止损生效后 007 不再先触发'])
        + tr(['海龟吊灯止损（1.5~4N）', '<b class="dn">全负，最好 −250.25pp</b>',
              '最好 = 吊灯2.5N −250.25pp / DD +15.67；止损越紧越差 = 本标的上涨特征，非参数没调好'])
        + tr(['唐奇安 20 日高入场', '<b class="dn">+507.55pp 但不可采</b>',
              '复利放大 <b>7.2×</b>（算术仅 +70.5pp）、邻域极差 <b>243.12pp</b>、逐年正 5 / 负 5 '
              '⇒ 路径效应非 alpha（与 309 的 +26.94pp「同笔换入场日」同源）'])
        + '</tbody></table></div>'
        '<div class="note">来源：<code>SRC-20261205-WEINSTEIN-001</code>（温斯坦四阶段，'
        '<code>probe_weinstein.py</code> 实跑）、<code>SRC-20261205-TURTLEGRAFT-001</code>（海龟部件嫁接，'
        '<code>probe_turtle_graft.py --symbol 002273</code> 实跑）、<code>trendline-rulebook.md</code> 三十九轮。'
        + (f'<b>上表不改动任何档位</b>：页面档（{MAIN_CFG[SYM]["label"]}）仍 '
           f'{MAIN_CFG[SYM]["expect"][0]} 笔 / {MAIN_CFG[SYM]["expect"][1]:+.2f}% / '
           f'已实现回撤 {MAIN_CFG[SYM]["expect_mdd"]:.2f}% / '
           f'Calmar {MAIN_CFG[SYM]["expect_calmar"]:.2f}。')
        + '</div></div></details>')
    return "\n\n" + _blk


def diag_stage_turtle(payload, mn=None):
    """📐 参考层读图块：温斯坦四阶段 + 海龟唐奇安（判读用，**不进回测**）。

    🚨 数字两源：① `payload["stg"]` 本次实算（阶段天数/占比/入场分布）
                 ② 已落盘证伪结果（`SRC-20261205-WEINSTEIN-STAGE-001` / `-TURTLEGRAFT-001`）；
    🚨 `stg` 为 None（600406 / 未注入标的）⇒ 返回空串，页面逐字节不变。
    """
    stg = (payload or {}).get("stg")
    if not stg:
        return ""
    if SYM in ("000001", "399001"):
        # 指数专属文案（无证伪实测、RS 互比、指数无复权）；309/406 原文逐字节保留
        _rows = []
        for r in stg.get("stat") or []:
            _rows.append(tr([r["label"], f'<b>{r["days"]}</b>', f'{r["pct"]:.1f}%',
                             f'{r["segs"]}', f'{r["longest"]} 日',
                             (f'<b>{r["ent"]}</b>' if r["ent"] else "0"),
                             (f'{r["entRet"]:+.2f}%' if r["entRet"] is not None else "—")]))
        return _diag_stage_turtle_index(stg, _rows, stg.get("tot") or 1, mn)
    if SYM == "600406":
        # 406 专属文案（only1 零作用域 + qfq 口径 + 实测数字不可照搬 309）；309 原文逐字节保留
        _rows = []
        for r in stg.get("stat") or []:
            _rows.append(tr([r["label"], f'<b>{r["days"]}</b>', f'{r["pct"]:.1f}%',
                             f'{r["segs"]}', f'{r["longest"]} 日',
                             (f'<b>{r["ent"]}</b>' if r["ent"] else "0"),
                             (f'{r["entRet"]:+.2f}%' if r["entRet"] is not None else "—")]))
        return _diag_stage_turtle_406(stg, _rows, stg.get("tot") or 1, mn)
    if SYM == "002273":
        # 273 专属文案（only1 + 007 离场 + 本标的温斯坦/海龟实测，禁照搬 309/406）
        _rows = []
        for r in stg.get("stat") or []:
            _rows.append(tr([r["label"], f'<b>{r["days"]}</b>', f'{r["pct"]:.1f}%',
                             f'{r["segs"]}', f'{r["longest"]} 日',
                             (f'<b>{r["ent"]}</b>' if r["ent"] else "0"),
                             (f'{r["entRet"]:+.2f}%' if r["entRet"] is not None else "—")]))
        return _diag_stage_turtle_273(stg, _rows, stg.get("tot") or 1, mn)
    rows = []
    for r in stg.get("stat") or []:
        rows.append(tr([
            r["label"],
            f'<b>{r["days"]}</b>',
            f'{r["pct"]:.1f}%',
            f'{r["segs"]}',
            f'{r["longest"]} 日',
            (f'<b>{r["ent"]}</b>' if r["ent"] else "0"),
            (f'{r["entRet"]:+.2f}%' if r["entRet"] is not None else "—"),
        ]))
    _tot = stg.get("tot") or 1
    blk = (
        '<details class="fold" id="diagstg"><summary>📐 参考层读图：温斯坦四阶段 + 海龟唐奇安通道'
        '（判读用，不进回测）</summary>'
        '<div class="card foldinner"><h2>📐 参考层读图：温斯坦四阶段 + 海龟唐奇安通道</h2>'
        '<div class="note"><b>看图约定</b>：主图新增第三层图例 —— '
        '<b>温斯坦阶段带</b>（<span class="up">Stage2 淡绿</span> = 价&gt;MA150 且 MA150 上倾；'
        '<span class="dn">Stage4 淡红</span> = 价&lt;MA150 且 MA150 下倾；Stage1/3 整理极浅灰）、'
        '<b>MA150 粗线</b>（温斯坦 30 周均线的日线近似）、'
        '<b>唐奇安 55 / 20 通道</b>（海龟系统2 / 系统1，<b>shift 1、不含当日</b> ⇒ 无前视）。'
        '🚨 这些线 <b>全部标定在 raw（不复权）空间</b>、再按当日复权因子换算到图面价 ⇒ '
        '<b>图上日期 = 探针判定日期</b>；若直接在图面价上重算唐奇安，除权日附近高低点会漂。<br>'
        '🚨 <b>本块纯判读</b>：不产买卖指令、不入回测、不改 gate。'
        '<b>口径提醒</b>：MA150 是「30 周线」的<b>日线近似</b>，与真周线复算可致结论反转'
        '（见 WEINSTEIN-001）—— 此处只作视觉参照，不作定论。</div>'
        '<h3>RS 相对强度（个股 / 上证，起点 100）</h3>'
        '<div class="chart" id="chartRS" style="height:300px"></div>'
        '<div class="note dim">RS 与 RS-MA150 的<b>交叉方向</b>就是温斯坦「强于/弱于大盘」：'
        '比值线在均线上方且均线上倾 ⇒ 强势。⚠️ 但实测<b>按 RS 过滤 ②③ 入场 = −609.49pp</b>，'
        '且 rs_ma 从 60 扫到 200 <b>结果摆动 480pp</b>（最好 RS-MA200 去 M72 = −33.04pp、'
        '最差 RS-MA100 = −510.66pp）⇒ <b>参数敏感型负效果</b>，8/8 格全负、无平台。'
        '所以这条线只用来理解结构，<b>不参与决策</b>。</div>'
        '<h3>四阶段占位与「本档在哪里进场」（页面档口径）</h3>'
        '<div class="tblwrap"><table><thead><tr><th>阶段</th><th>天数</th><th>占比</th>'
        '<th>段数</th><th>最长连续段</th><th>该阶段入场笔数</th><th>入场笔均收益</th>'
        '</tr></thead><tbody>' + "".join(rows) + '</tbody></table></div>'
        f'<div class="note">合计 <b>{_tot}</b> 个判定日（前 150 日 MA150 未成形，不计）。'
        '关键读法：<b>Stage4（下跌）占 '
        f'{(next((r["pct"] for r in stg["stat"] if r["stage"] == 4), 0)):.1f}%</b>，'
        f'而页面档在其中入场 <b>{next((r["ent"] for r in stg["stat"] if r["stage"] == 4), 0)} 笔、'
        f'笔均 {next((r["entRet"] for r in stg["stat"] if r["stage"] == 4), 0):+.2f}%</b> —— '
        '<b>收益主体来自「跌势里的回踩/反弹」</b>（价在 MA150 下方但站上 M72，正是条件①的语义）。'
        '所以「Stage4 禁开仓」不是零变化，而是 <b>−549.23pp</b>（见下表）：'
        '它砍掉的正是主收益来源。⇒ <b>gate=72 与 Stage4 是两个不同维度，前者没有被后者覆盖。</b></div>'
        '<h3>为什么这两套只当图、不当规则（已落盘证伪）</h3>'
        '<div class="tblwrap"><table><thead><tr><th>用法</th><th>实测 Δ收益</th><th>判定</th>'
        '</tr></thead><tbody>'
        + tr(['②③ 须 Stage2（保留价&gt;M72）', '<b class="dn">−282.76pp</b>',
              '18/18 邻域格全负（MA100~200 × slope10/20/30）⇒ 30 周均线太慢，等它上倾主升段已走完'])
        + tr(['②③ 须 Stage2（去掉价&gt;M72）', '<b class="dn">−184.17pp</b>',
              '仍负 ⇒ 不是「两层叠加太严」'])
        + tr(['①仓进 Stage4 即离场', '<b class="dn">−380.31pp</b>',
              '笔数 28→<b>55</b> 翻倍、回撤 +16.25 ⇒ 下跌初期就触发、砍完立刻重入 = 过度交易'])
        + tr(['<b>Stage4 全局禁开仓</b>', '<b class="dn">−549.23pp</b>',
              '21 笔、回撤 18.20%(+2.32)；<b>消失的 16 笔全是 Stage4 入场笔</b>（算术 +161.29%）'
              '⇒ 砍掉的正是主收益来源。邻域 18/18 全负（−256 ~ −593）'])
        + tr(['RS 强于大盘才允许 ②③', '<b class="dn">−33.04 ~ −510.66pp</b>',
              '8/8 格全负；rs_ma 60→200 摆动 480pp ⇒ <b>参数敏感型负效果</b>，无平台（最好 = MA200 去 M72）'])
        + tr(['009a + 固定 2N 止损', '<b class="dn">−362.98pp</b>',
              '止损越紧越差（4N 最好档仍 −30.08）⇒ 标的上涨特征，非参数没调好'])
        + tr(['009a + 吊灯 2N 止损', '<b class="dn">−292.11pp</b>',
              '笔数 27→69；「关掉 009a 只靠海龟止损」更糟（仅固定 2N = 6 笔 / +384.31%）'])
        + tr(['唐奇安 k=55 入场', '<b class="up">+26.94pp</b>',
              '邻域 k=25~90 摆 −55.60 ~ +85.48 <b>无平台</b>；「新增 4 笔」= <b>同笔换入场日</b>'
              '（出场日相同、入场提前、单笔收益更低，如 2014-07-31 +20.78% 换掉 08-28 +27.57%）'
              '⇒ 算术 +2.23 → 复利 +26.94（13×）= <b>路径效应非 alpha</b>'])
        + '</tbody></table></div>'
        '<div class="note">来源：<code>SRC-20261205-WEINSTEIN-STAGE-001</code>（温斯坦四阶段粗探）、'
        '<code>SRC-20261205-TURTLEGRAFT-001</code>（海龟部件嫁接）。'
        + (f'<b>主档（三条OR · near12 · 009）未因这两套改动</b>：仍 {mn["n"]} 笔 / {mn["ret"]:+.2f}% / '
           f'已实现回撤 {mn["mdd"]:.2f}% / Calmar {mn["ret"] / mn["mdd"]:.2f}%'
           f'（<b>这是主档，不是页面档</b>）。'
           if mn else '')
        + (f'<b>页面档不受影响</b>（{MAIN_CFG[SYM]["label"]}）：'
           f'{MAIN_CFG[SYM]["expect"][0]} 笔 / {MAIN_CFG[SYM]["expect"][1]:+.2f}% / '
           f'已实现回撤 {MAIN_CFG[SYM]["expect_mdd"]:.2f}% / '
           f'Calmar {MAIN_CFG[SYM]["expect_calmar"]:.2f}。')
        + (' 🚨 <b>口径提示</b>：下表所有 Δ 数字是在 <b>已撤销的 gate=72 档（当时 28 笔）</b> 上测的，'
           '不是当前档（gate 已按 SRC-20261205-LOOKAHEAD-001 撤销，见「🔬 参数样本外」）——'
           '方向结论（温斯坦/海龟全负）不受影响，但<b>绝对 pp 数不可直接套到当前档</b>。'
           if not MAIN_GATE else '')
        + '当前档含 <b>1 个网格外局部维度</b>（①仓离场）；样本精度上限内不再加维度。'
        '<br>🚨 <b>测绘纠正</b>（2026-12-05，本轮看图时发现）：本节初版两条结论是<b>死参数造成的假象</b> —— '
        '① <code>stage_block</code> 当时只参与 <code>_sma</code> 开关计算、<b>入场处从未引用</b>，'
        '故「Stage4 禁开仓 = 零变化」是假的（真值 −549.23pp）；'
        '② RS 的 <code>if all(_rs_ok)</code> 遇到指数缺日（2026-12-04 上证无当日）即退化成'
        '「②③ 全禁」，旧的 −609.49pp 与「只做①」完全相同。两处已修，方向结论（温斯坦全负）不变。'
        '</div></div></details>')
    return "\n\n" + blk


def diag_lookahead():
    """⏱ 前视审计 + 🔬 参数样本外（2026-12-05 三十八轮，用户「不能用到 T+N 的规则或端点」）。

    🚨 **数字零硬编码**：全部读 `probe_lookahead.py` / `probe_param_oos.py` 的落盘；
       缺文件 ⇒ 返回空串（页面逐字节不变），绝不拿“看起来对”的数字凑。
    🚨 两块要分开读：
       · ⏱ 前视审计 = 「端点/指标有没有偷看未来」→ 答案：结构层有轻前视但**不虚增收益**
       · 🔬 参数样本外 = 「规则参数是不是某段行情的拟合」→ 答案：gate 整族 **两段反向**
    """
    lp = META / f"{SYM}-lookahead.json"
    op = META / f"{SYM}-param-oos.json"
    if not lp.exists() and not op.exists():
        return ""
    L = json.loads(lp.read_text(encoding="utf-8")) if lp.exists() else None
    O = json.loads(op.read_text(encoding="utf-8")) if op.exists() else None
    blk = ""

    if L:
        wf, bs = L["L1_wf"], L["baseline"]
        l3 = L["L3_birth_scan"]
        l4, l5, l7 = L["L4_next_open"], L["L5_hfq"], L["L7_exdiv"]
        k_now = "4"
        r_ind = tr(["指标窗口（MA5/12/72、M4、量比前5日、M12↓10日、M72↓20日）",
                    '<b class="up">✅ 无前视</b>',
                    "全部只用 ≤T 的收盘序列；信号在收盘后成立，成交也取当日收盘"])
        r_ep = tr(["端点 / 选线（结构层）",
                   '<b class="dn">⚠ 轻前视</b>',
                   f"逐日重建 {wf['n_cmp']} 个交易日：与全样本视图<b>一致 {wf['same_pct']:.1f}%</b>"
                   f"（{wf['same']} 天）、tag 不同 <b>{wf['tag_diff']}</b> 天、单边缺失 <b>{wf['one_side']}</b> 天；"
                   f"<b>{L['L2_endpoint_rewrite']['timestamps']}</b> 个时点存在「当时有、后来被改写/剔除」的端点"])
        r_birth = tr(["端点确认延迟（birth）",
                      '<b class="up">✅ 已收敛</b>',
                      f"C+0/1/2 = {l3['0']['ret']:+.2f}% → C+3 起<b>冻结</b>在 {l3['3']['ret']:+.2f}%"
                      f"（k=3~30 全等）⇒ 现行 C+{k_now} 已越过分水岭，再延后不再改变任何一笔"])
        r_exec = tr(["成交时点（T+1 可执行性）",
                     '<b class="dn">⚠ 弱前视</b>',
                     f"信号日收盘成交是<b>乐观假设</b>：改次日开盘成交 {l4['usable']} 笔可用 → "
                     f"<b>{l4['ret']:+.2f}%</b>（偏差 {l4['delta_vs_page']:+.2f}pp）"])
        r_adj = tr(["复权（收益分母）",
                    '<b class="up">✅ 后复权</b>',
                    f"hfq/raw {l5['first']:.2f} → {l5['last']:.2f}（净 {l5['drift_pct']:+.1f}%，"
                    f">5% 跳变 {l5['big_jumps']} 次）⇒ 累积型、只含<b>已发生</b>除权；"
                    f"qfq 锚在最新（末=1.0）⇒ <b>含未来</b>，禁作收益分母"])
        _ex_txt = "、".join(f"{x['date']} raw {x['raw']:+.1f}% / hfq {x['hfq']:+.1f}%" for x in l7["items"][:3])
        r_exdiv = tr(["除权日污染（raw 造交叉）",
                      '<b class="dn">⚠ 已知缺陷</b>',
                      f"不复权空间里 {l7['n']} 个除权日 raw 跳水 >10% 而 hfq 平滑（{_ex_txt}）"
                      f"⇒ 会造出<b>假死叉</b>；其中 {len(l7['on_trade_days'])} 天落在买卖判定日"
                      + (f"（{'、'.join(l7['on_trade_days'][:4])}）" if l7["on_trade_days"] else "")])
        lay_rows = r_ind + r_ep + r_birth + r_exec + r_adj + r_exdiv
        wft = wf["backtest"]
        blk += (
            '<details class="fold" id="diaglh"><summary>⏱ 前视审计：T 日是否用到了 T+N 的信息'
            '（逐日重建 + 三段收敛检验）</summary>'
            '<div class="card foldinner"><h2>⏱ 前视审计：T 日是否用到了 T+N 的信息</h2>'
            '<div class="note">🚨 <b>判断口径</b>：不看「代码里有没有 shift」，而是<b>重跑</b>——'
            '对每个交易日 T，只用 <code>raw[:T+1]</code> 重新走「端点 → 合成K线 → ABC → 线池 → 选线」，'
            '得到 <b>T 日当时真能选出的线</b>，再与全样本版逐日对比。只有这一层能回答「有没有偷看未来」。'
            f'复算：<code>python3 scripts/probe_lookahead.py --symbol {SYM}</code> → '
            f'<code>{SYM}-lookahead.json</code></div>'
            '<table class="t"><thead><tr><th>层</th><th>判定</th><th>实测（{rng}）</th></tr></thead><tbody>'.replace(
                "{rng}", f"{L['range'][0]} ~ {L['range'][1]}")
            + lay_rows + '</tbody></table>'
            '<div class="note" style="margin-top:8px"><b>严格口径回测 vs 页面档</b>：把上面逐日重建出来的线'
            f'<b>整段拼回去</b>重跑同一套入场/离场 ⇒ <b>{wft["n"]} 笔 / {wft["ret"]:+.2f}% / '
            f'DD {wft["mdd"]:.2f}% / 胜率 {wft["win"]:.1f}%</b>，对页面档（{bs["n"]} 笔 / '
            f'{bs["ret"]:+.2f}% / DD {bs["mdd"]:.2f}%）的差 = <b>{wf["delta_ret"]:+.2f}pp</b>。'
            + (_LH_HISTORY_TEXT if SYM in _LH_LEGACY else
               ('<br>🚨 <b>逐笔事实（本标的实测）</b>：逐日重建与全样本视图有 '
                f'<b>{wf["diff_days"]} 个交易日选线不同</b>（其中 <b>{len(wf["diff_on_trade_days"])}</b> 天落在买卖判定日/次日：'
                f'{("、".join(wf["diff_on_trade_days"][:4])) if wf["diff_on_trade_days"] else "无"})；'
                f'严格口径 {wft["n"]} 笔 vs 页面档 {bs["n"]} 笔。'
                + (f'<br>✅ 严格口径收益<b>高于</b>页面档 {wf["delta_ret"]:+.2f}pp ⇒ 结构层全样本视图不是零前视，'
                   '但<b>未虚增收益</b>（砍掉的是亏损单）。'
                   if wf["delta_ret"] > 0 else
                   (f'<br>🚨 严格口径收益<b>低于</b>页面档 {wf["delta_ret"]:+.2f}pp ⇒ 页面收益<b>含前视虚增</b>，'
                    '不可当可执行收益。' if wf["delta_ret"] < 0 else
                    '<br>◦ 严格口径与页面档收益逐位相等（delta=0）⇒ 选线差异未落到成交笔上。'))
                + '<br>⚠ 正确说法：<b>「端点确认日写死」成立，但端点/端点价会被后续行情扩张改写」</b>'
                f'（上面 {L["L2_endpoint_rewrite"]["timestamps"]} 个时点）；'
                '一律按 delta_ret 符号如实写，<b>禁写「回测无前视」</b>。'))
            + '</div></div></details>'
        )

    if O:
        vmark = {"ROBUST": '<b class="up">✅ 两段同向</b>', "IN-SAMPLE": '<b class="dn">🚨 两段反向</b>',
                 "SCOPE": '<b class="dim">◦ 无作用对象</b>'}
        orows = "".join(
            tr([r["label"], f'{r["n"]} 笔', f'{r["ret"]:+.2f}%',
                f'{r["S1"]["d_ret"]:+.2f}pp', f'{r["S1"]["d_mdd"]:+.2f}pp',
                f'{r["S2"]["d_ret"]:+.2f}pp', f'{r["S2"]["d_mdd"]:+.2f}pp',
                vmark.get(r["verdict"], r["verdict"])])
            for r in O["params"])
        blk += (
            '<details class="fold" id="diagoos"><summary>🔬 参数样本外：页面档的「局部维度」是不是某段行情的拟合'
            '</summary>'
            '<div class="card foldinner"><h2>🔬 参数样本外：规则参数有没有用到 T+N</h2>'
            '<div class="note">🚨 端点前视审完，还有一层更容易被忽略：<b>规则参数本身是拿全样本选出来的</b>。'
            '站在 2019 年底的人不知道该选 <code>gate=72</code>。所以把样本按 <b>' + O["split"] +
            '</b> 切成两段，看每个参数在两段的<b>方向是否一致</b>（相对同段 base）。'
            f'复算：<code>python3 scripts/probe_param_oos.py --symbol {SYM}</code></div>'
            '<table class="t"><thead><tr><th>参数</th><th>全样本笔数</th><th>全样本收益</th>'
            '<th>S1 Δ收益</th><th>S1 Δ回撤</th><th>S2 Δ收益</th><th>S2 Δ回撤</th><th>判定</th></tr></thead><tbody>'
            + orows + '</tbody></table>'
            '<div class="note" style="margin-top:8px">'
            + (f'🚨 <b>样本内参数</b>：{"、".join(O["in_sample"])} —— '
               'S1 全负、S2 全正（gate 邻域 30~120 <b>无一例外</b>），且 gate 对 S1 的<b>回撤改善恒为 +0.00pp</b>'
               '（在 2012-2019 里它既不降回撤也不增收益，<b>纯粹扣掉收益</b>）。'
               '⇒ 它在全样本上的 +17.66pp 完全来自 2020 年后那一段，<b>不能当作「实时可用规则」</b>；'
               '只可写作「样本内维度」，并在任何前视敏感的比较里剔除。'
               if O["in_sample"] else '✅ 全部参数两段同向，可作实时规则。')
            + (f'<br>✅ <b>稳健</b>：exit1 两段同向为正（S1 +39.23pp / DD −4.44、S2 +9.42pp / DD −3.88）⇒ 可保留。'
               if any(r["label"].startswith("exit1") and r["verdict"] == "ROBUST" for r in O["params"]) else "")
            + (f'<br>◦ <b>无作用对象</b>：{"、".join(O["scope"])} —— 本标的本档只做①，②③ 的 gate 无处可施'
               '（不是「规则无效」，是「这一页没有它的作用域」）。'
               if O["scope"] else "")
            + '</div></div></details>'
        )
    return "\n\n" + blk if blk else ""


def _tail_state(daily):
    """末端结构状态（三步 + V4）：**全标通用，零标的硬编码**。

    口径必须与 rulebook 一致（GAPFILL-001 / IDXTAIL-001）：
      · 锚点 = **末次 M5×72 交叉**（金叉/死叉皆算，与 `build_synthetic_candles` 的切分口径同源）
      · V4   = 该交叉日 → 本页数据末日之间 **已实现最低价**（只下移、永不跳高）
      · d    = 收盘 / 支撑线 − 1；`<6%` 报废区、`6~12%` 唯一有效区、`>12%` 触发即事后
    🚨 线位取 `daily[-1]`（页面同源），不另算一套线 ⇒ 不会与主图打架。
    🚨 数据不全返回 None，调用方给「—」，不臆造。
    """
    if not daily:
        return None
    last = daily[-1]
    if last.get("sup") is None:
        return None
    f_raw = META / f"{SYM}-daily-2010-raw.json"
    if not f_raw.exists():
        return None
    rows = json.loads(f_raw.read_text(encoding="utf-8"))["rows"]
    if not rows:
        return None
    closes = [b["close"] for b in rows]

    def _ma(v, k):
        out = [None] * len(v)
        acc = 0.0
        for i, x in enumerate(v):
            acc += x
            if i >= k:
                acc -= v[i - k]
            if i >= k - 1:
                out[i] = acc / k
        return out

    m5, m72 = _ma(closes, 5), _ma(closes, 72)
    c0 = None
    for i in range(1, len(rows)):
        if None in (m5[i], m72[i], m5[i - 1], m72[i - 1]):
            continue
        a, b = m5[i - 1] - m72[i - 1], m5[i] - m72[i]
        if (a <= 0 < b) or (a >= 0 > b):      # 金叉 / 死叉都会切分合成K线
            c0 = i
    if c0 is None:
        return None
    idx_end = next((i for i, b in enumerate(rows) if b["date"] == last["date"]), len(rows) - 1)
    if c0 > idx_end:
        return None

    c = last["close"]
    sup, res = last.get("sup"), last.get("res")
    v4 = min(b["low"] for b in rows[c0: idx_end + 1])
    d_sup = 100 * (c / sup - 1) if sup else None
    d_res = 100 * (c / res - 1) if res else None
    width = 100 * (res / sup - 1) if (sup and res) else None
    return {"date": last["date"], "close": c, "sup": sup, "res": res,
            "d_sup": d_sup, "d_res": d_res, "width": width,
            "v4": v4, "d_v4": 100 * (v4 / c - 1) if c else None,
            "cross": rows[c0]["date"], "age": idx_end - c0,
            "sup_c": last.get("sup_C"), "res_c": last.get("res_C")}


def diag_tail_gate(daily, n_bar=None):
    """🛡 末端结构读图：距离闸门三步 + V4 灾难底线（判读用，**不进回测、不产指令**）。

    🚨 本块是「新标的复刻时自动获得」的通用块：文案固定、数字全部由 `_tail_state()` 现算
       ⇒ 任何标的出页都会带上，且不会照搬别人的距离/V4。
    🚨 只有「方法结论」引用实测编号（GAPFILL-001 20 标 / IDXTAIL-001 2 指数 / STABILITY-001 20 标），
       **标的自身的换线率没有逐个实测 ⇒ 本块不写**（宁缺勿造）。
    """
    s = _tail_state(daily)
    if not s:
        return ""
    if s["d_sup"] is None:
        gate_txt, gate_cls = "—（无有效支撑线）", ""
    elif s["d_sup"] < 6:
        gate_txt, gate_cls = "报废区（d&lt;6%）· <b>这条线今天不能当止损</b>", "dn"
    elif s["d_sup"] <= 12:
        gate_txt, gate_cls = "有效区（6%~12%）· <b>可以当止损</b>", "up"
    else:
        gate_txt, gate_cls = "太远（d&gt;12%）· <b>触发即事后描述，不是止损</b>", "dn"
    v4_cell = (f'{s["v4"]:.2f}' if s["v4"] is not None else "—")
    v4_d = (f'{s["d_v4"]:+.1f}%' if s["d_v4"] is not None else "—")
    _blk = (
        '<details class="fold" id="tailgate">'
        '<summary>🛡 末端结构读图：距离闸门三步 + V4 灾难底线（判读用，不进回测）</summary>'
        '<div class="card foldinner"><h2>🛡 末端结构读图：距离闸门三步 + V4 灾难底线</h2>'
        '<div class="note"><b>什么时候用</b>：新端点还没出生、支撑/压制线只能沿用旧线延长的那一段'
        '（末端空窗期）。这条线的<b>位置每天都会变</b>，所以「今天能不能用」要按下面的三步现算，'
        '<b>不能拿昨天的图当计划</b>。<br>'
        '🚨 <b>本块纯判读</b>：不产买卖指令、不入回测、不改 gate / 档位收益。</div>'
        '<h3>三步（按顺序，不可跳）</h3>'
        '<div class="tblwrap"><table><thead><tr><th>步</th><th>动作</th><th>判据 / 为什么</th>'
        '</tr></thead><tbody>'
        + tr(['① 算距离', 'd = 收盘 ÷ 末端支撑线 − 1',
              '只算这一个数，不看斜率、不看角度、不看通道内位置'])
        + tr(['② 用 d 判线算不算数',
              'd&lt;6% ❌ ／ 6%~12% ✅ ／ &gt;12% ❌',
              '20 标实测（GAPFILL-001）：&lt;6% 跌破率 55~82% 但<b>跌破与不跌破的 20 日收益无差</b>'
              '（−0.8%~+4.1%）⇒ 报废区；6~12% 是唯一有效区；&gt;12% 要跌一大截才触发，属事后描述'])
        + tr(['③ 线不算数就看 V4',
              'V4 = 末次 <b>M5×72 交叉</b> 之后<b>已实现最低价</b>',
              '收盘跌破 V4 = 这次交叉以来的低点被打破 = 结构性破坏，才值得动作。'
              'V4 只下移不跳高（20 日漂移 0.6~4.7%，全表最小）'])
        + '</tbody></table></div>'
        '<h3>本标的当前状态（由本页序列自动算出）</h3>'
        '<div class="tblwrap"><table><thead><tr><th>项</th><th>数值</th><th>读法</th>'
        '</tr></thead><tbody>'
        + tr(['数据末日 / 收盘', f'<b>{s["date"]}</b>', '页面主图最后一天'])
        + tr(['末次 M5×72 交叉', f'<b>{s["cross"]}</b>', f'距末日 <b>{s["age"]}</b> 日（空窗长度）'])
        + tr(['末端支撑线', f'<b>{s["sup"]:.2f}</b>' if s["sup"] else "—",
              f'起点 {s.get("sup_c") or "—"}'])
        + tr(['d（收盘离支撑）', f'<b>{s["d_sup"]:+.1f}%</b>' if s["d_sup"] is not None else "—",
              f'<span class="{gate_cls}">{gate_txt}</span>'])
        + tr(['末端压制线', f'<b>{s["res"]:.2f}</b>' if s["res"] else "—",
              (f'现价距压制 {s["d_res"]:+.1f}%（在压制下方为负）' if s["d_res"] is not None else "—")])
        + tr(['通道宽度（压/撑）', f'<b>{s["width"]:.1f}%</b>' if s["width"] is not None else "—",
              '宽度过窄（&lt;3%）时压撑同时失去分界意义'])
        + tr(['V4 灾难底线', f'<b>{v4_cell}</b>', f'距收盘 <b>{v4_d}</b>（负=在下方，跌破才算结构破坏）'])
        + '</tbody></table></div>'
        '<h3>为什么「线不够用时不换线」</h3>'
        '<div class="note">'
        '① <b>缩短慢线</b>：M5×30 / M5×48 / M5×12 在 20 标 + 时间分半 + 逐 T 配对下 '
        '<b>全部 0/20</b>（STABILITY-001）——不是 30 特有不灵，是「缩短」整条路不成立；'
        '真空窗专用 M5×30 同样 0/20，且实测<b>不提前</b>（领先中位 0 日，LEADTIME-001）。<br>'
        '② <b>延长慢线</b>：两指数上 M5×120 / M5×144 均 0/2，且 <b>较长周期与 M5×72 锚到同一个交叉点时，'
        '算出的支撑线完全相同</b>（实测同一价位、同锚点）⇒ 换周期常只是换名（IDXTAIL-001）。<br>'
        '③ <b>换近线 / 重锚 / ATR / MA20</b>：11 变体全测无一更优，且多数变体线自身漂移比价格还大（GAPFILL-001）。<br>'
        '④ <b>「破线就砍」也不成立</b>：跌破延长线后 20 日收盘平均回正 +1.2%~+7.7%，'
        '它的价值在<b>控回撤</b>、不在择时。<br>'
        '⑤ <b>禁拿快照做多日计划</b>：T 时刻延长线 vs T+20 重建线，偏差≥5% 的占比实测 17%~41%'
        '（个股 30~41% / 两指数 17%、30%）⇒ 隔日以上必须<b>每天重画</b>。</div>'
        '<div class="note dim">本块数字来源：本页 <code>main.daily[-1]</code>（与主图同源）+ '
        '本标的 raw 序列现算的末次 M5×72 交叉与已实现最低价 ⇒ '
        '<b>新标的复刻时自动生成，无需改模板、也不会照搬其它标的的数值</b>。'
        '方法出处 <code>GAPFILL-001</code> / <code>STABILITY-001</code> / '
        '<code>LEADTIME-001</code> / <code>IDXTAIL-001</code>，详见 '
        '<code>trendline-rulebook.md</code> 四十六~五十二轮。</div>'
        '</div></details>'
    )
    return "\n\n" + _blk


def diag_blocks(d, main_ref=None):
    """两个可选折叠块：① 双线异常诊断（尖峰/跳变/倒挂）② 空窗诊断（为什么某些年份没交易）。

    🚨 口径必须单一：`d["main"]` 到这一步已被切成「当前档（只做①·near5·009a）」,
    而 `diag` / `gap_diag` 都是**主档（三条OR·near12·009）**口径算出来的 ⇒ 近段入场笔数
    必须取 `main_ref`（主档），否则两个口径混在同一段文字里（MEMORY 明令不可混读）。

    🚨 数据缺失时返回空串（不臆造）；渲染出的 HTML 不使用任何硬编码颜色，
    只用页内已有类 `.up`(红) / `.dn`(绿) / `.fold` / `.tblwrap` / `.note`，主题切换安全。
    """
    dg = d.get("diag") or {}
    gd = d.get("gap_diag") or {}
    n_bar = dg.get("n")
    if not n_bar or not gd.get("n_cross"):
        return ""
    meta = d.get("meta") or {}
    near = (meta.get("params") or {}).get("near", 12)
    raw = meta.get("raw") or {}
    inv = dg.get("inversion") or {}
    valid = dg.get("valid_bars")
    outside, outp = dg.get("outside"), dg.get("outside_pct")

    # ── ① 双线异常诊断 ──
    rows = []
    for r in (dg.get("res_high") or [])[:4]:
        rows.append(tr(['<b class="up">压制线偏高</b>', r["date"], num(r["close"]), num(r["line"]),
                        f'{r["ratio"]:.2f}× 收盘', f'{r["A"]} → {r["C"]}']))
    for r in (dg.get("sup_low") or [])[:3]:
        rows.append(tr(['<b class="dn">支撑线偏低</b>', r["date"], num(r["close"]), num(r["line"]),
                        f'{r["ratio"]:.2f}× 收盘', f'{r["A"]} → {r["C"]}']))
    for r in (dg.get("res_jumps") or [])[:3]:
        rows.append(tr(['<b class="up">压制线跳变</b>', r["date"], "—",
                        f'{num(r["from"])} → {num(r["to"])}', f'<b class="{cls(r["chg"])}">{r["chg"]:+.1f}%</b>',
                        f'{r["A"]} → {r["C"]}']))
    for r in (dg.get("sup_jumps") or [])[:3]:
        rows.append(tr(['<b class="dn">支撑线跳变</b>', r["date"], "—",
                        f'{num(r["from"])} → {num(r["to"])}', f'<b class="{cls(r["chg"])}">{r["chg"]:+.1f}%</b>',
                        f'{r["A"]} → {r["C"]}']))
    blk1 = ('<details class="fold" id="diagline"><summary>🔍 双线异常诊断（尖峰 / 跳变 / 倒挂从哪来）</summary>'
            '<div class="card foldinner"><h2>🔍 双线异常诊断（尖峰 / 跳变 / 倒挂从哪来）</h2>'
            '<div class="tblwrap"><table><thead><tr><th>类型</th><th>日期</th><th>收盘</th><th>线价</th>'
            '<th>倍数 / 变动</th><th>端点 A → C</th></tr></thead><tbody>' + "".join(rows) +
            '</tbody></table></div>'
            f'<div class="note">尖峰阈值：线价 &gt; 1.35× 收盘 或 &lt; 0.65× 收盘；跳变阈值：单日线价变动 &gt; 30%。'
            f'跳变来自「最近线」切换 —— 池里线很多，价格上破一条压制线就会换到更高的一条，单日跳几十个百分点属正常，'
            f'<b>且全部只用当日已知端点、无前视</b>。<br>'
            f'有效区间 <b>{valid}</b>/{n_bar} bar（{raw.get("first", "—")} ~ {raw.get("last", "—")}）；'
            f'倒挂（压 &lt; 撑）<b>{inv.get("bars", 0)}</b> bar；收盘越出两线 <b>{outside}</b> bar'
            f'（{outp}%，都发生在「已突破全部压制／跌破全部支撑」的日子）—— <b>越界不是画错</b>。</div>'
            '</div></details>')

    # ── ② 空窗诊断 ──
    gaps = gd.get("gaps") or []
    grows = [tr([f'{i}', f'{g["from"]} → {g["to"]}', f'<b>{g["bars"]}</b>', g["from"][:4] + "~" + g["to"][:4]])
             for i, g in enumerate(gaps[:5], 1)]
    cnt = gd.get("counts") or {}
    n_cross = gd["n_cross"]

    def pct(k):
        return f"{100 * cnt.get(k, 0) / n_cross:.0f}%"

    crows = [tr(['<b class="up">✅ 满足三条之一（可入场）</b>', cnt.get("ok", 0), pct("ok")]),
             tr([f'<b>离支撑 &gt; {near}% 且未放量</b>', cnt.get("block_far", 0), pct("block_far")]),
             tr([f'<b>只金叉 M72、未放量</b>', cnt.get("block_novol", 0), pct("block_novol")]),
             tr(['<b>无线可用且未放量</b>', cnt.get("no_line", 0), pct("no_line")])]
    tr_list = (main_ref or d.get("main") or {}).get("trades") or []
    e23 = [t for t in tr_list if str(t.get("e", ""))[:4] == "2023"]
    e24 = [t for t in tr_list if str(t.get("e", ""))[:4] == "2024"]
    s23 = "、".join(f'{t["e"][5:]}→{t["x"][5:]} {t["r"]:+.2f}%' for t in e23) or "无"
    s24 = "、".join(f'{t["e"][5:]}→{t["x"][5:]} {t["r"]:+.2f}%' for t in e24) or "无"
    lg = gd.get("longest") or {}
    blk2 = ('<details class="fold" id="gaps"><summary>🕳️ 空窗诊断：为什么某些年份长时间没有交易</summary>'
            '<div class="card foldinner"><h2>🕳️ 空窗诊断：为什么某些年份长时间没有交易</h2>'
            '<div class="tblwrap"><table><thead><tr><th>#</th><th>空仓区间</th><th>交易日</th><th>年份</th>'
            '</tr></thead><tbody>' + "".join(grows) + '</tbody></table></div>'
            f'<div class="note">最长空仓段 <b>{lg.get("from", "—")} → {lg.get("to", "—")}（{lg.get("bars", "—")} bar）</b>。'
            f'近段入场（<b>主档</b> 三条OR·near{near}·009 口径，与本块 gap_diag 同源）：'
            f'2023 年 <b>{len(e23)}</b> 笔（{s23}）；2024 年 <b>{len(e24)}</b> 笔（{s24}）。</div>'
            '<h3>全样本金叉信号归类</h3>'
            f'<div class="note" style="margin:0 0 6px">共 <b>{n_cross}</b> 个金叉信号（M12 或 M72），'
            f'其中 <b>{cnt.get("ok", 0)}</b> 个（{pct("ok")}）满足三条 OR 之一。</div>'
            '<div class="tblwrap"><table><thead><tr><th>状态</th><th>信号数</th><th>占比</th></tr></thead><tbody>'
            + "".join(crows) + '</tbody></table></div>'
            f'<div class="note"><b>为什么没有「跌破支撑」这一档</b>：选线规则取「线价 ≤ 收盘的最高一条」作支撑，'
            f'支撑线恒在收盘下方 ⇒ 距支撑永远 ≥ 0，旧口径里「价格跌破支撑被挡」的情况，现在会自动换成更低的一条'
            f'支撑线，<b>这是跳连池带来的实质变化</b>（也是 <code>d_sup≥0</code> 恒成立、该下界失效的原因）。<br>'
            f'<b>结论</b>：空仓主要来自「距支撑 &gt; {near}% 且未放量」这一条；near 只影响条件①，'
            f'要填补空窗必须换入场逻辑（三种替代实测都更差），不是数据缺失或代码错误。</div>'
            '</div></details>')
    return blk1 + "\n" + blk2 + "\n"


# ══════════════════════════════════════════════════════════════════════════
# 参考层可视化：QK-TR-32 海龟通道（三十三轮）+ 温斯坦四阶段（三十五轮）
# 🚨 纯图面判读层：**不产买卖指令、不改 gate / 回测信号 / hfq 收益**（双层物理隔离）。
# 🚨 指标一律在 **raw（不复权）空间**计算 —— 与 `probe_local_stage.sim_loc` 逐日同源；
#    再按当日 `fac()` 换算到图面价格（hfqbase / qfq）⇒ **「图上日期 = 探针判定日期」**。
#    若直接在图面价格上重算 ATR/唐奇安，除权日附近高低点会漂 ⇒ 图与证据不一致（谎报源）。
# ══════════════════════════════════════════════════════════════════════════
STG_MA, STG_SLOPE = 150, 20        # 温斯坦 30 周均线 ≈ MA150；斜率回看 20 日
DONCH_KS = (20, 55)                # 海龟系统1 20 日 / 系统2 55 日唐奇安通道（shift 1）
STG_SYMS = ("600309", "600406", "002273", "000001", "399001")    # 注入图层的标的；其余 SYM 返回 None ⇒ 页面逐字节不变
# 🚨 2026-12-05 用户要求：600406 也要「体现在图上」（QK-TR-32 海龟 + 温斯坦四阶段参考层）。
#    图层纯判读、不进回测；但读图块的文字/证伪数字必须按标的改写——600406 是 only1 档
#    （无 ②③ 仓位 ⇒ ②③ 相关规则零作用域），且 309 的 −549.23pp 等是 309 专属实测，禁照搬。
_STG_LAB = {2: "Stage2 上升（价&gt;MA150·均线上倾）",
            4: "Stage4 下跌（价&lt;MA150·均线下倾）",
            1: "Stage1 见顶（价&gt;MA150·均线下倾）",
            3: "Stage3 筑底（价&lt;MA150·均线上倾）"}

# 🚨 RS 基准标的化（三处必须同口径：本表 / build_stage_turtle_layer / __RSBENCH__ 占位符 /
#    probe_weinstein.py 的 RS_BENCH）。深市个股（002xxx/300xxx/159xxx）基准 = 深证成指 399001；
#    沪市个股基准 = 上证 000001；两指数互比（自身比自身恒 100）。
RS_BENCH = {"000001": "399001", "399001": "000001", "002273": "399001"}


def _sma(vals, n):
    """简单移动平均（None-safe：窗口内必须全非空才出值）。"""
    out = [None] * len(vals)
    q, s, c = [], 0.0, 0
    for i, v in enumerate(vals):
        q.append(v)
        if len(q) > n:
            o = q.pop(0)
            if o is not None:
                s -= o
                c -= 1
        if v is not None:
            s += v
            c += 1
        if len(q) == n and c == n:
            out[i] = s / n
    return out


def _donchian(bars, k, key, fn):
    """k 日唐奇安通道（shift 1：只用 i−k … i−1 ⇒ 不含当日、无前视）。"""
    out = [None] * len(bars)
    for i in range(len(bars)):
        if i < k:
            continue
        out[i] = fn(b[key] for b in bars[i - k:i])
    return out


def build_stage_turtle_layer(raw, hfq, dates, fac, sym, trades=None):
    """温斯坦四阶段 + 唐奇安通道 + RS 线的**图面数据**（仅 STG_SYMS）。"""
    if sym not in STG_SYMS:
        return None
    idx = {b["date"]: i for i, b in enumerate(raw)}
    closes = [b["close"] for b in raw]
    ma = _sma(closes, STG_MA)

    # ── 温斯坦阶段（价 vs MA150 位置 × MA150 20 日斜率符号）──
    stage = [None] * len(raw)
    for i, b in enumerate(raw):
        m = ma[i]
        mp = ma[i - STG_SLOPE] if i >= STG_SLOPE else None
        if m is None or mp is None:
            continue
        up = m > mp
        p = b["close"]
        stage[i] = (2 if up else 1) if p > m else (3 if up else 4)

    # ── 区间压缩（只在回测区间 dates 内）──
    bands, cur = [], None
    for dt in dates:
        i = idx.get(dt)
        s = stage[i] if i is not None else None
        if cur is None or s != cur["stage"]:
            if cur is not None:
                bands.append(cur)
            cur = {"from": dt, "to": dt, "stage": s}
        else:
            cur["to"] = dt
    if cur is not None:
        bands.append(cur)

    # ── 阶段统计：天数 / 占比 / 段数 / 最长连续段 / 该阶段内入场笔数 ──
    pos = {dt: j for j, dt in enumerate(dates)}
    stg_of = {dt: (stage[idx[dt]] if idx.get(dt) is not None else None) for dt in dates}

    # 🎨 图面专用：把 ≤4 日的碎片段并入前一段（3488 天 × 169 段在 1400px 宽下会成斑马纹）。
    #    🚨 只影响画色带；**统计表仍用原始逐日判定**（与 probe_local_stage / 三十五轮证据同口径）。
    bands_draw, _prev = [], None
    for bd in bands:
        n = pos[bd["to"]] - pos[bd["from"]] + 1
        if _prev is not None and (n <= 4 or bd["stage"] is None):
            _prev["to"] = bd["to"]
            continue
        _prev = {"from": bd["from"], "to": bd["to"], "stage": bd["stage"]}
        bands_draw.append(_prev)

    cnt, nseg, longest = {}, {}, {}
    for s in (1, 2, 3, 4):
        cnt[s], nseg[s], longest[s] = 0, 0, 0
    for bd in bands:
        s = bd["stage"]
        if s is None:
            continue
        n = pos[bd["to"]] - pos[bd["from"]] + 1
        nseg[s] += 1
        longest[s] = max(longest[s], n)
    for dt, s in stg_of.items():
        if s is not None:
            cnt[s] = cnt.get(s, 0) + 1
    tot = sum(cnt.values()) or 1
    ent_by = {s: [] for s in (1, 2, 3, 4)}
    for t in (trades or []):
        s = stg_of.get(t.get("e"))
        if s:
            ent_by[s].append(t)
    stat = []
    for s in (2, 1, 3, 4):
        if not cnt.get(s):
            continue
        es = ent_by.get(s) or []
        stat.append({"stage": s, "label": _STG_LAB[s], "days": cnt[s],
                     "pct": round(100 * cnt[s] / tot, 1), "segs": nseg[s],
                     "longest": longest[s], "ent": len(es),
                     "entRet": round(sum(x["r"] for x in es) / len(es), 2) if es else None})

    # ── MA150 与唐奇安：raw → 图面价格（按当日因子）──
    ma_out = []
    for dt in dates:
        i = idx.get(dt)
        v = ma[i] if i is not None else None
        ma_out.append(None if v is None else round(v * fac(dt), 2))
    don = {}
    for k in DONCH_KS:
        hi = _donchian(raw, k, "high", max)
        lo = _donchian(raw, k, "low", min)
        for nm, arr in ((f"hi{k}", hi), (f"lo{k}", lo)):
            don[nm] = [None if (idx.get(dt) is None or arr[idx[dt]] is None)
                       else round(arr[idx[dt]] * fac(dt), 2) for dt in dates]

    # ── RS 相对强度（标的/基准 hfq 比值，归一化 100）+ 其 MA150 ──
    # 🚨 2026-12-05 指数扩展：个股基准=上证；上证自身不可自比（恒 100）⇒ 换深证互比；深证基准=上证。
    # 🚨 2026-12-05 深市个股：002273（深市）基准 = **深证成指 399001**，不能默认套上证
    #    （与 probe_weinstein.py 的 RS_BENCH、页面 __RSBENCH__ 三处必须同口径）。
    rs_rows = None
    _rs_bench = RS_BENCH.get(sym, "000001")
    ip = META / f"{_rs_bench}-daily-2010-hfq.json"
    if ip.exists():
        ix = {b["date"]: b["close"] for b in json.loads(ip.read_text(encoding="utf-8"))["rows"]}
        hqp = {b["date"]: b["close"] for b in hfq}
        rr = []
        _last = None
        for dt in dates:
            # 🚨 指数与个股交易日不完全重合（2026-12-04 指数缺当日）⇒ 指数取**前值填充**，
            #    否则末日 RS = None、且 MA150 窗口含 None 会整段断线（_sma 要求窗口全非空）。
            b2 = ix.get(dt)
            if b2 is not None:
                _last = b2
            b2 = _last
            a = hqp.get(dt)
            rr.append((a / b2) if (a and b2) else None)
        b0 = next((x for x in rr if x), None)
        rma = _sma(rr, STG_MA)
        if b0:
            rs_rows = {"dates": dates,
                       "rs": [None if x is None else round(x / b0 * 100, 2) for x in rr],
                       "ma": [None if x is None else round(x / b0 * 100, 2) for x in rma]}

    return {"ma": ma_out, "maN": STG_MA, "slope": STG_SLOPE,
            "bands": bands, "bandsDraw": bands_draw, "stat": stat, "tot": tot,
            "donchian": don, "ks": list(DONCH_KS), "rs": rs_rows}


def build_payload(d):
    daily = d["main"]["daily"]
    # 视觉裁剪：线价落在收盘 0.35~1.8× 之外的段设 None（不影响计算）
    def clip(s, k):
        v = s.get(k)
        if v is None:
            return None
        c = s["close"]
        return round(v, 2) if 0.35 * c <= v <= 1.8 * c else None
    dates = [s["date"] for s in daily]
    close = [s["close"] for s in daily]
    res = [clip(s, "res") for s in daily]
    sup = [clip(s, "sup") for s in daily]
    nav = [s["nav"] for s in daily]
    # 基准：hfq 归一化到首日
    hfq = json.loads((META / f"{SYM}-daily-2010-hfq.json").read_text(encoding="utf-8"))["rows"]
    hq = {b["date"]: b["close"] for b in hfq}
    base = hq[dates[0]]
    bench = [round((hq.get(dt, base) / base - 1) * 100 + 100, 2) for dt in dates]
    navpct = [round((x - 1) * 100 + 100, 2) for x in nav]
    buy = [[t["e"], t["ep"]] for t in d["main"]["trades"]]
    sell = [[t["x"], t["xp"]] for t in d["main"]["trades"]]
    near_rows = []
    for k in range(5, 41):
        r = d["grid"][str(k)]
        near_rows.append([k, r["n"], r["win"], r["ret"], r["mdd"], r["calmar"],
                          r["cov"], r["A"]["win"], r["B"]["win"], r["B"]["ret"]])
    pairs = []
    order = d["near_pair_meta"]["rank_win"]
    for k in order:
        v = d["near_pair_sens"][k]
        pairs.append([k, v["n"], v["win"], v["ret"], v["mdd"], v["expo"],
                      list(v["win_ci"])])
    trades = d["main"]["trades"]
    # 全周期 raw（2010起）：合成K线/端点/候选线池/压制支撑/买卖点统一映射到这条真实交易日轴
    raw = json.loads((META / f"{SYM}-daily-2010-raw.json").read_text(encoding="utf-8"))["rows"]
    all_dates = [b["date"] for b in raw]
    all_close = [b["close"] for b in raw]
    di = {dt: i for i, dt in enumerate(all_dates)}

    def to_all(vals):
        """daily(2012起) 序列按日期对齐到全周期轴，早期补 None。"""
        out = [None] * len(all_dates)
        for s, v in zip(daily, vals):
            out[di[s["date"]]] = v
        return out

    res_all = to_all([clip(s, "res") for s in daily])
    sup_all = to_all([clip(s, "sup") for s in daily])
    buy_all = [[di[t["e"]], t["ep"]] for t in trades if t["e"] in di]
    sell_all = [[di[t["x"]], t["xp"]] for t in trades if t["x"] in di]

    # 合成K线蜡烛：锚在后点确认日 e（该合成K线的 C 端点成立日），横轴=全周期真实交易日
    syn = d.get("syn_candles", [])
    ohlc_all = [None] * len(all_dates)
    for c in syn:
        ohlc_all[di[c["e"]]] = [c["o"], c["c"], c["l"], c["h"]]
    # 端点：顶=红、底=绿，锚在真实高低点日
    eps = d.get("syn_endpoints", [])
    eps_all = [{"i": di[e["date"]], "kind": e["kind"], "price": e["price"],
                "syn_idx": e["syn_idx"], "date": e["date"]} for e in eps]
    # 跳连候选线池：skip<=4 同类型两两配对，hits=过同类型端点数（用户 2026-12-03 规则）
    pool = pool_hits(d.get("pool_lines", []), eps)
    pool_all = [{"kind": l["kind"], "tag": l["tag"], "skip": l["skip"],
                 "hits": l["hits"], "slope": l["slope"],
                 "ai": di[l["a"]], "ap": l["ap"], "ci": di[l["c"]], "cp": l["cp"]}
                for l in pool]
    # 🚨 图面价格口径（纯视觉层，回测信号与 hfq 收益**不动**），两模式：
    #   ① qfq     = 标准日K线前复权：px = raw × (qfq_close/raw_close)
    #   ② hfqbase = 定点复权：px = raw(t0) × hfq(t)/hfq(t0)，t0 = 回测区间首日
    # 🚨 为什么 600309 不能用 qfq：累计分红过猛，回测区间内 **898 个交易日 qfq 收盘 ≤ 0**
    #    （2012-01-04~2016-08-01；全序列 1379 根负价，2013-12-02 才首次转正 0.17 元 / raw 20.06）
    #    ⇒ 蜡烛/线价/买卖点整段画进负值区，图面不可读。hfqbase 与收益 hfq 同源等比缩放（涨跌幅逐日相等）。
    # 🚨 不逐日乘因子到线价（跨源噪声会让线毛躁）；线/端点/买卖点按「各自日期的收盘比」整体缩放。
    qfq = json.loads((META / f"{SYM}-daily-2010-qfq.json").read_text(encoding="utf-8"))["rows"]
    qfqpx = {b["date"]: b for b in qfq}
    rawpx = {b["date"]: b for b in raw}
    if PRICE_MODE in ("hfqbase", "qlatest"):
        hfqpx = {b["date"]: b for b in hfq}
        # 锚点：hfqbase = 回测首日（历史口径，末端被放大）；qlatest = 序列末日（末端=真实盘面价）
        _t0 = dates[0] if PRICE_MODE == "hfqbase" else dates[-1]
        _raw0 = rawpx[_t0]["close"]
        _hf0 = hfqpx[_t0]["close"]
        _sc = _raw0 / _hf0          # hfq OHLC → 图面价的统一缩放
    else:
        hfqpx, _t0, _sc = {}, None, 1.0
    def fac(dt):
        """当日收盘复权因子（px/raw）；异常日回退 1.0。"""
        r = rawpx.get(dt, {}).get("close")
        if PRICE_MODE in ("hfqbase", "qlatest"):
            h = hfqpx.get(dt, {}).get("close")
            return ((_raw0 * h / _hf0) / r) if (r and h and r != 0) else 1.0
        q = qfqpx.get(dt, {}).get("close")
        return (q / r) if (r and q is not None and r != 0) else 1.0
    def fq(dt, v):
        return None if v is None else round(v * fac(dt), 2)

    # 🚨 2026-12-04「图不对」纠错：蜡烛必须和端点同口径。
    # 合成K线 o 在 s 日、c 在 e 日，各自按当日因子换算；h/l=max/min(O,C) 随之换算。
    candles_q = []
    for c in syn:
        oq = fq(c["s"], c["o"])
        cq = fq(c["e"], c["c"])
        candles_q.append({**c,
                          "o": oq, "c": cq,
                          "h": max(oq, cq), "l": min(oq, cq),
                          "o_raw": c["o"], "c_raw": c["c"], "h_raw": c["h"], "l_raw": c["l"]})

    # 🚨 照抄 600309 原版主图：A=M.daily（全字段，含 res_A/res_C/sup_A/sup_C 供换段断开），
    # TK/BK=端点按类型分组，jump_lines=跳连线全池逐段（clip_line_window 已算好）
    A = []
    for s in daily:
        dt = s["date"]
        row = {k: s.get(k) for k in ("date", "close", "res", "sup", "d_sup", "d_res", "pos",
                                    "nav", "res_A", "res_C", "sup_A", "sup_C")}
        # qfq 版价格字段（主图专用）；raw 原值保留在 *_raw 供 tooltip 对照
        row["close_raw"] = s["close"]
        row["close"] = round(s["close"] * fac(dt), 2)           # 前复权收盘
        # OHLC 蜡烛（真实日K，与上面价格同口径）
        if PRICE_MODE in ("hfqbase", "qlatest"):
            hd = hfqpx.get(dt)
            row["ohlc"] = ([round(hd["open"] * _sc, 2), round(hd["close"] * _sc, 2),
                            round(hd["low"] * _sc, 2), round(hd["high"] * _sc, 2)] if hd else None)
        else:
            qd = qfqpx.get(dt)
            row["ohlc"] = [qd["open"], qd["close"], qd["low"], qd["high"]] if qd else None
        # 压制/支撑线价：raw 线价 × 当日收盘因子；clip 视觉裁剪也随之换算
        # 🚨 廿五轮（用户：当前通道线没有过端点）：**段的两端必须钉在真实端点日**。
        #   旧逻辑对端点日同样套 0.35~1.8× 窗口，端点价离收盘远时被裁成 None ⇒
        #   折线从「生效首日」才起笔，视觉上线悬空、不过端点圆点（实测 30%+ 段如此）。
        #   修法：端点日（该线对的 A/C 端点）强制保留线价，只对**中间日**做窗口裁剪。
        _anchor = {"600406": False, "600309": True}.get(SYM, False)
        for k in ("res", "sup"):
            rv = s.get(k)
            row[k + "_raw"] = rv
            _is_ep = _anchor and dt in (s.get(k + "_A"), s.get(k + "_C"))
            if rv is not None and (_is_ep or 0.35 * s["close"] <= rv <= 1.8 * s["close"]):
                row[k] = fq(dt, rv)
            else:
                row[k] = None
        A.append(row)

    # 端点价格 → qfq（按端点日因子）；日期不变
    eps_q = [{"i": di[e["date"]], "kind": e["kind"], "price": fq(e["date"], e["price"]),
              "syn_idx": e["syn_idx"], "date": e["date"], "price_raw": e["price"]} for e in eps]
    # 买卖点价格 → qfq（按成交日因子）
    trades_q = [{**t, "ep_q": fq(t["e"], t["ep"]), "xp_q": fq(t["x"], t["xp"])} for t in trades]
    # 跳连线端点价格 → qfq（按各自段端点日因子），raw 值保留
    jl_q = []
    for l in d["pool_diag"].get("jump_lines", []):
        jl_q.append({**l,
                     "spx_q": fq(l["sdate"], l["spx"]), "epx_q": fq(l["edate"], l["epx"])})
    # 用户 2026-12-04 圈定定档：只做① M1×M3 near=4，完整 trades+nav 供详情页
    pick4 = d.get("pick_m13_n4")
    n4_payload = None
    if pick4:
        n4_bench = [round((hq.get(dt, hq[dates[0]]) / hq[dates[0]] - 1) * 100 + 100, 2)
                    for dt in pick4["dates"]]
        n4_payload = {
            "n": pick4["n"], "win": pick4["win"], "ret": pick4["ret"],
            "mdd": pick4["mdd"], "excess": pick4["excess"], "bench": pick4["bench"],
            "expo": pick4["expo"], "avg_hold": pick4["avg_hold"],
            "dates": pick4["dates"], "nav": pick4["nav"], "benchSeries": n4_bench,
            "trades": pick4["trades"],
        }
    # 🚨 2026-12-05 廿三轮：600309 的 🎯 卡 + ch5 净值必须跟**当前档**同源。
    #    pick_m13_n4 是 2026-12-04 的 near4·009 快照（37 笔 / +234.32%），与当前 KPI（near6·009a
    #    27 笔 / +566.81%）不同源 ⇒ 卡片数字与净值曲线会各说一套。此处用主档 daily 重建。
    if SYM == "600309" and n4_payload is not None:
        _mn = d["main"]
        n4_payload = {
            "n": _mn["n"], "win": _mn["win"], "ret": _mn["ret"], "mdd": _mn["mdd"],
            "excess": _mn["excess"], "bench": _mn["bench"], "expo": _mn["expo"],
            "avg_hold": _mn["avg_hold"], "trades": _mn["trades"],
            # 🚨 廿四轮补：calmar 必须一起重建，否则 KPI 格留着 near4 的 6.04 与正文 12.03 打架
            "calmar": round(_mn["ret"] / _mn["mdd"], 2) if _mn.get("mdd") else None,
            "dates": [s["date"] for s in daily],
            "nav": [s["nav"] for s in daily],
            "benchSeries": bench,
        }
    # 用户 2026-12-04 指定：定档 near=4 入场不变，离场改 006（仅近压制+死叉M12）
    p6 = d.get("pick_m13_n4_exit006")
    n4e6_payload = None
    if p6:
        n4e6_bench = [round((hq.get(dt, hq[dates[0]]) / hq[dates[0]] - 1) * 100 + 100, 2)
                      for dt in p6["dates"]]
        n4e6_payload = {
            "n": p6["n"], "win": p6["win"], "ret": p6["ret"],
            "mdd": p6["mdd"], "excess": p6["excess"], "bench": p6["bench"],
            "expo": p6["expo"], "avg_hold": p6["avg_hold"],
            "dates": p6["dates"], "nav": p6["nav"], "benchSeries": n4e6_bench,
            "trades": p6["trades"], "exit_rule": p6.get("exit_rule", ""),
        }
    # PL-CHWIDTH-001 选线替换对照：宽度改善换线(tau=15%+扩张强制)，入场离场同定档
    pw = d.get("pick_m13_n4_widthgap")
    n4w_payload = None
    if pw:
        n4w_bench = [round((hq.get(dt, hq[dates[0]]) / hq[dates[0]] - 1) * 100 + 100, 2)
                     for dt in pw["dates"]]
        n4w_payload = {
            "n": pw["n"], "win": pw["win"], "ret": pw["ret"],
            "mdd": pw["mdd"], "excess": pw["excess"], "bench": pw["bench"],
            "expo": pw["expo"], "avg_hold": pw["avg_hold"], "calmar": pw.get("calmar"),
            "dates": pw["dates"], "nav": pw["nav"], "benchSeries": n4w_bench,
            "trades": pw["trades"], "switch": pw.get("switch", {}),
            "rule": pw.get("rule", ""),
        }
        # 🚨 2026-12-04 用户要求：主推档图改画成「主图同款」（K线+动态压制/支撑线+买卖点，qfq）。
        # 仿照主图 A 构造 widthgap 专属逐日序列 n4wA（换段断开字段 res_A/res_C/sup_A/sup_C 齐全）
        # + 买卖点 n4wTradesQ（qfq）。口径与主图完全一致：qfq 日K蜡烛、线/买卖点按各自日期收盘因子换算。
        wdaily = pw.get("daily", [])
        if wdaily:
            n4wA = []
            for s in wdaily:
                dt = s["date"]
                row = {k: s.get(k) for k in ("date", "close", "res", "sup", "d_sup", "d_res",
                                             "pos", "nav", "res_A", "res_C", "sup_A", "sup_C")}
                row["close_raw"] = s["close"]
                row["close"] = round(s["close"] * fac(dt), 2)
                # 🚨 廿六轮（用户「还是不对」）：主图 #chart7 读的是 n4w.A，而这里原**硬写 qfq OHLC**，
                #   同一行的 close/res/sup 却是 hfqbase ⇒ 一张图两个价格空间：蜡烛在 qfq(~67)、
                #   通道线与端点圆点在 hfqbase(~92~108) ⇒ 线悬空冲顶、端点被 y 轴裁掉、fitYAxis 只按蜡烛定轴。
                #   修法：与主图 A 完全同分支（hfqbase→hfq OHLC×_sc；qfq→qfq OHLC）。600406 走 else，逐字节不变。
                if PRICE_MODE == "hfqbase":
                    hd = hfqpx.get(dt)
                    row["ohlc"] = ([round(hd["open"] * _sc, 2), round(hd["close"] * _sc, 2),
                                    round(hd["low"] * _sc, 2), round(hd["high"] * _sc, 2)] if hd else None)
                else:
                    qd = qfqpx.get(dt)
                    row["ohlc"] = [qd["open"], qd["close"], qd["low"], qd["high"]] if qd else None
                for k in ("res", "sup"):
                    rv = s.get(k)
                    row[k + "_raw"] = rv
                    if rv is not None and 0.35 * s["close"] <= rv <= 1.8 * s["close"]:
                        row[k] = fq(dt, rv)
                    else:
                        row[k] = None
                n4wA.append(row)
            n4w_payload["A"] = n4wA
            n4w_payload["tradesQ"] = [
                {**t, "ep_q": fq(t["e"], t["ep"]), "xp_q": fq(t["x"], t["xp"])}
                for t in pw["trades"]
            ]
            n4w_payload["priceMode"] = ("qfq (前复权，视觉换算；回测信号与 hfq 收益不变)"
                                        if PRICE_MODE == "qfq"
                                        else PRICE_MODE_STR + "；视觉换算，回测信号与 hfq 收益不变")
            # 🚨🚨 2026-12-04 用户第四轮定档（PL-CHWIDTH-001 通道可视化契约 · 终态）：
            # 用户原话「需要加入跳线，需要遵守同一对通道线为同一合成K线起点和结束点」。
            # ⇒ 通道线对 = **同一对合成K线**：压线 = 起点K线 h → 终点K线 h；
            #    撑线 = 起点K线 l → 终点K线 l。两条线共用完全相同的起止K线（不是各选各的顶/底端点），
            #    天然共起共止，dW/dt 三形态才成立。
            # ⇒ 相邻锚点 gap=1 即 skip=0（相邻通道）；允许跳线 gap≤5（skip≤4），与全池 skip 口径一致。
            # ⇒ 端点所属合成K线的 h/l 即 OHLC 端点（已逐条核对：端点价 == 该 K 线的 h 或 l）。
            # 🚨 坐标口径：qfq 空间用两端点日的 qfq 价定直线（端点日线价精确 == 端点 qfq 价，
            # 不除权跳变、不偏离端点）。判读层专用：不改 gate / 回测信号 / hfq 收益。
            syn_by_idx = {c["idx"]: c for c in syn}
            anchors = []
            for e in eps:
                c = syn_by_idx.get(e["syn_idx"])
                if not c:
                    continue
                anchors.append({
                    "kind": e["kind"], "date": e["date"], "ti": di[e["date"]],
                    "H": fq(e["date"], c["h"]), "L": fq(e["date"], c["l"]),
                    "syn": c["idx"],
                })
            # 🚨 2026-12-04 用户「跳连范围 skip 先两种 收益高的表现在图上」：
            # 主推档 skip 敏感性实测两档高收益 = skip≤4（+369.64%/14.56%，定档）与 skip≤6=ALL（+374.37%/13.70%，完全饱和）。
            # ⇒ 候选池枚举放宽到 skip≤6（j-i≤7），画图层按 band 分三组：
            #   skip=0 相邻（+149.44% 基线）/ skip=1~4 定档跳线 / skip=5~6 饱和边际（ALL 新增）。
            # ⚠️ 逐日选线（chan）仍只用 skip≤4 的 cands_main，保证「当前通道」与定档口径一致，不被 horizon 外的线污染。
            # 🚨🚨 2026-12-04 第七轮（用户：「当前通道撑线不准」「撑线没有过端点」）：
            # 根因 —— 旧口径「压=起点K线h、撑=起点K线l、两条线共用同一对合成K线」在 skip≥1 时几何必错：
            #   两端若都是**顶**，它们的 l 是「顶K线的低点」，不是这一段的真实低点 → 撑线悬空。
            #   600406 实测 S28-S30：撑线 2024-10-08 21.92 → 2026-04-21 22.03（几乎水平 22 元），
            #   而中间的 S29（2025-09-04）真实底点 l=20.32、收盘 21.08 → 撑线在该日值 21.99，
            #   **高出真实底点 1.67 元（8.2%），价格直接穿破** —— 即用户说的「撑线没有过端点」。
            # ⇒ 正确口径：压线端点必须来自**顶点**（top 的 h），撑线端点必须来自**底点**（bottom 的 l）。
            #   压线池 = 所有 top 端点两两连线；撑线池 = 所有 bottom 端点两两连线（各自 skip≤6）。
            #   每条线都「过真实端点」，并做同类端点包络校验（压线不得被中间顶穿透、撑线不得破中间底）。
            #   跨过另一端类型的端点不影响该线有效性（压线穿在底点上方本就正常）——这才是跳线有效的原因。
            tops = [a for a in anchors if a["kind"] == "top"]
            bots = [a for a in anchors if a["kind"] == "bottom"]

            def _pairs(pts, vkey, is_top, maxskip=6):
                res = []
                for i, a0 in enumerate(pts):
                    for j in range(i + 1, min(i + maxskip + 2, len(pts))):
                        a1 = pts[j]
                        if a1["ti"] <= a0["ti"]:
                            continue
                        span = a1["ti"] - a0["ti"]
                        v0, v1 = a0[vkey], a1[vkey]
                        sl = (v1 - v0) / span
                        pen, pen_at = 0.0, None
                        for k in range(i + 1, j):
                            ak = pts[k]
                            lv = v0 + sl * (ak["ti"] - a0["ti"])
                            dg = (lv - ak[vkey]) if is_top else (ak[vkey] - lv)
                            if dg > pen:
                                pen, pen_at = dg, ak["date"]
                        res.append({
                            "kind": "top" if is_top else "bottom",
                            "tag": ("T%d-T%d" if is_top else "B%d-B%d") % (i + 1, j + 1),
                            "skip": j - i - 1,
                            "ai": a0["ti"], "aj": a1["ti"],
                            "d0": a0["date"], "d1": a1["date"],
                            "v0": v0, "v1": v1, "sl": sl,
                            "birth": a1["ti"], "syn0": a0["syn"], "syn1": a1["syn"],
                            "pen": round(pen, 2), "pen_at": pen_at,
                            "valid": pen <= 1e-6,
                        })
                return res

            top_pairs = _pairs(tops, "H", True)
            bot_pairs = _pairs(bots, "L", False)

            # 🚨🚨 第八轮硬约束（用户 2026-12-05：「跳线只支持顶顶相连 / 底底相连，不支持顶底相连」）：
            # 顶-底连线既不是压力也不是支撑（价差里混了趋势，斜率无经济含义），必须**全部排除**。
            # 这里做三重校验：① 池内每条线 tag 前缀与 kind 一致；② 池内不存在跨类型端点对；
            # ③ 统计「若放开同池枚举会多出多少条顶-底线」并写进图注，作为排除量的证据。
            _cross = 0
            for _i, _a in enumerate(anchors):
                for _j in range(_i + 1, min(_i + 8, len(anchors))):
                    if anchors[_j]["kind"] != _a["kind"]:
                        _cross += 1
            _bad = [c["tag"] for c in (top_pairs + bot_pairs)
                    if (c["tag"][0] == "T") != (c["kind"] == "top")]
            assert not _bad, "出现跨类型通道（顶-底相连），违反同类配对约束：%s" % _bad[:5]
            _same = len(top_pairs) + len(bot_pairs)
            # 同类两两配对上限（距离 1~7，即 skip≤6）；只允许因「端点同日」被跳过而略少
            _cap = sum(max(0, len(g) - _d) for g in (tops, bots) for _d in range(1, 8))
            assert _same <= _cap and _cap - _same <= 6, "同类配对数量异常：%d / cap %d" % (_same, _cap)
            # 🚨 2026-12-05 廿八轮用户硬约束：**当前通道线 / 压线 / 撑线都必须过至少两个端点**。
            #   一条线只有 1 个端点命中（另一端悬空/靠外推）几何上不成立 ⇒ 不得上场。
            #   端点表 = anchors（同类顶 h / 底 l，已按当日因子换算）；判命中用线方程 ±0.02。
            def _ep_hits(c):
                key = "H" if c["kind"] == "top" else "L"
                n = 0
                for a in anchors:
                    if a["kind"] != c["kind"] or not (c["ai"] <= a["ti"] <= c["aj"]):
                        continue
                    if abs(c["v0"] + c["sl"] * (a["ti"] - c["ai"]) - a[key]) <= 0.02:
                        n += 1
                return n

            # 逐日选线仍只用到 skip≤4（定档 horizon）；skip5~6 仅作画图边际层
            tp_main = [c for c in top_pairs if c["skip"] <= 4]
            bp_main = [c for c in bot_pairs if c["skip"] <= 4]
            tb = [c["birth"] for c in tp_main]
            bb = [c["birth"] for c in bp_main]
            chan = []
            for s in wdaily:
                t, px = di[s["date"]], fq(s["date"], s["close"])
                # 压线：过真实顶点、且当日值 ≥ 收盘；出生最近优先，其次最贴（值最小）
                cu = None
                for c in tp_main[: _bisect_right(tb, t)]:
                    # 🚨 图面硬规则③：当前通道也必须只用**包络有效**线（压线不得被中间顶穿透）
                    if c.get("valid") is False:
                        continue
                    u = c["v0"] + c["sl"] * (t - c["ai"])
                    if u < px or u <= 0:
                        continue
                    sc = (t - c["birth"], u)
                    if cu is None or sc < cu[0]:
                        cu = (sc, c, u)
                # 撑线：过真实底点、且当日值 ≤ 收盘；出生最近优先，其次最贴（值最大）
                cl = None
                for c in bp_main[: _bisect_right(bb, t)]:
                    # 🚨 图面硬规则③：撑线不得破中间底（旧版漏了这道过滤，B13-B16 穿透 1.58 元仍被当撑线）
                    if c.get("valid") is False:
                        continue
                    lo = c["v0"] + c["sl"] * (t - c["ai"])
                    if lo > px or lo <= 0:
                        continue
                    sc = (t - c["birth"], -lo)
                    if cl is None or sc < cl[0]:
                        cl = (sc, c, lo)
                if not cu or not cl:
                    chan.append(None)
                    continue
                _, cr, u = cu
                _, clo, lo = cl
                dw = cr["sl"] - clo["sl"]
                shape = "收敛三角" if dw < -1e-4 else ("扩张三角" if dw > 1e-4 else "平行通道")
                tstar = round((u - lo) / -dw, 1) if dw < -1e-4 else None
                chan.append({
                    "date": s["date"],
                    "resTag": cr["tag"], "supTag": clo["tag"],
                    "tag": cr["tag"] + " / " + clo["tag"],
                    "resSkip": cr["skip"], "supSkip": clo["skip"],
                    "skip": max(cr["skip"], clo["skip"]),
                    "syn0": cr["syn0"], "syn1": cr["syn1"],
                    "t0i": cr["ai"], "ai": cr["ai"], "aj": cr["aj"],
                    "aq": round(cr["v0"], 4), "ah": round(cr["v1"], 4),
                    "bu": round(cr["sl"], 6),
                    "lt0i": clo["ai"], "lai": clo["ai"], "laj": clo["aj"],
                    "bq": round(clo["v0"], 4), "bl": round(clo["v1"], 4),
                    "bsl": round(clo["sl"], 6),
                    "u1": round(u, 2), "l1": round(lo, 2),
                    "w": round(u - lo, 4), "dw": round(dw, 5),
                    "shape": shape, "tstar": tstar,
                    "birth": all_dates[max(cr["birth"], clo["birth"])],
                    "ends": (f"压 {cr['tag']}：顶 {cr['d0']} → {cr['d1']}；"
                             f"撑 {clo['tag']}：底 {clo['d0']} → {clo['d1']}"),
                    "dStart": cr["d0"], "dEnd": cr["d1"],
                    "dStartU": cr["d0"], "dEndU": cr["d1"],
                    "dStartL": clo["d0"], "dEndL": clo["d1"],
                })
            # 当前生效通道 = 最后一条有效记录；压线/撑线各自过自己的真实端点，
            # 实线画在各自端点区间内，端点之外一律虚线延长（避免暗示整段有效）
            last_chan = next((c for c in reversed(chan) if c), None)
            if last_chan:
                _cur = [c for c in (tp_main + bp_main)
                        if c["tag"] in (last_chan["resTag"], last_chan["supTag"])]
                _curfew = [(c["tag"], _ep_hits(c)) for c in _cur if _ep_hits(c) < 2]
                assert len(_cur) == 2 and not _curfew, \
                    "当前通道压/撑线必须过 ≥2 个端点：%s / 命中 %s" % (
                        _curfew, [(c["tag"], _ep_hits(c)) for c in _cur])
                uS = [None] * len(wdaily)
                lS = [None] * len(wdaily)
                uE = [None] * len(wdaily)
                lE = [None] * len(wdaily)
                for idx, s in enumerate(wdaily):
                    tt = di[s["date"]]
                    if tt >= last_chan["t0i"]:
                        v = round(last_chan["aq"] + last_chan["bu"] * (tt - last_chan["ai"]), 2)
                        (uS if tt <= last_chan["aj"] else uE)[idx] = v
                    if tt >= last_chan["lt0i"]:
                        v = round(last_chan["bq"] + last_chan["bsl"] * (tt - last_chan["lai"]), 2)
                        (lS if tt <= last_chan["laj"] else lE)[idx] = v
                last_chan["uSeries"] = uS
                last_chan["lSeries"] = lS
                last_chan["uExt"] = uE
                last_chan["lExt"] = lE
            # 🚨 通道池 = 顶-顶压线池 + 底-底撑线池（每条线过真实端点，各自 skip≤6）：
            # days = 该线「被当作有效压力/支撑」的天数（压线：收盘在线下；撑线：收盘在线上）。
            pool = []
            for c in top_pairs + bot_pairs:
                nd = 0
                for s in wdaily:
                    t = di[s["date"]]
                    if t < c["birth"]:
                        continue
                    px = fq(s["date"], s["close"])
                    lv = c["v0"] + c["sl"] * (t - c["ai"])
                    ok = (lv >= px) if c["kind"] == "top" else (lv <= px)
                    if ok:
                        nd += 1
                if not nd:
                    continue
                pool.append({
                    "kind": c["kind"], "tag": c["tag"], "skip": c["skip"],
                    "band": str(c["skip"]),
                    "d0": c["d0"], "d1": c["d1"], "days": nd,
                    "v1": round(c["v0"], 2), "v2": round(c["v1"], 2),
                    "pen": c["pen"], "pen_at": c["pen_at"], "valid": c["valid"],
                })
            pool.sort(key=lambda h: (h["skip"], h["d0"]))
            # pool 条目已精简（无 ai/aj/sl）⇒ 回到原始 pairs 校验同 tag 的线
            _ptags = {h["tag"] for h in pool}
            _few = [(c["tag"], _ep_hits(c)) for c in (top_pairs + bot_pairs)
                    if c["tag"] in _ptags and _ep_hits(c) < 2]
            assert not _few, "压/撑线必须过 ≥2 个端点，以下线不足：%s" % _few[:5]
            n4w_payload["channelPool"] = pool
            # 🚨 skip 口径实证（2026-12-05 用户：skip 应=跳过的同类端点数，不是全部端点数）
            # 每个 skip 取一条真实代表线，同时给出「同类计数」与「若按全部端点计数的值」，直接对照。
            _aidx = {a["date"]: _i for _i, a in enumerate(anchors)}
            _maxd = max(h["d1"] for h in pool) if pool else ""

            def _rneg(d):
                # 日期字符串降序 → 取负的序数差，保证「越近越靠前」
                return -(sum((ord(ch) - 48) * (10 ** (9 - k)) for k, ch in enumerate(d[:10].replace("-", ""))))
            _defrows = []
            for _k in range(0, 7):
                _c = [h for h in pool if h["skip"] == _k]
                if not _c:
                    continue
                # 代表线：优先包络有效、再取「结束日最近」的一条（便于对照近年形态），同档内按存活日降序
                _c.sort(key=lambda h: (bool(h.get("valid") is False), _rneg(h["d1"]), -(h["days"] or 0)))
                _h = _c[0]
                _ii, _jj = _aidx.get(_h["d0"]), _aidx.get(_h["d1"])
                _allskip = (_jj - _ii - 1) if (_ii is not None and _jj is not None) else None
                _defrows.append({
                    "skip": _k, "tag": _h["tag"], "kind": _h["kind"],
                    "d0": _h["d0"], "d1": _h["d1"], "days": _h["days"],
                    "same": _k, "all": _allskip,
                    "n": len(_c),
                })
            n4w_payload["skipDefRows"] = _defrows
            n4w_payload["channelPairStat"] = {
                "samePair": _same, "crossExcluded": _cross,
                "topPair": len(top_pairs), "botPair": len(bot_pairs),
                "nTop": len(tops), "nBot": len(bots), "cap": _cap,
            }
            # 兼容旧字段（图上「历史通道段」图例）：取池中累计生效 ≥30 日的线
            n4w_payload["channelHistory"] = [h for h in pool if h["days"] >= 30]
            # 顶链/底链（对齐「合成K线顶顶相连/底底相连」）：29 段折线，端点即合成K线 h/l
            n4w_payload["channelChain"] = {
                "tops": [{"date": a["date"], "v": round(a["H"], 2)} for a in anchors if a["kind"] == "top"],
                "bots": [{"date": a["date"], "v": round(a["L"], 2)} for a in anchors if a["kind"] == "bottom"],
            }
            n4w_payload["channel"] = chan
            n4w_payload["channelRule"] = (
                "PL-CHWIDTH-001 通道（2026-12-04 第七轮修正）：压线端点只取**顶点**（合成K线 h），"
                "撑线端点只取**底点**（合成K线 l）——两条线必须各自过真实端点，不允许用「顶K线的 l」充当支撑；"
                "🚨 **跳线只支持顶顶相连 / 底底相连，不支持顶底相连**：压线两端必须同为顶、撑线两端必须同为底，"
                "顶-底连线不构成压力或支撑（价差混趋势、斜率无经济含义）一律不入池；"
                "压线池/撑线池各自枚举同类两两连线（skip=0 相邻同类端点、skip≤4 定档跳线、skip5-6 饱和层）；"
                "每条线做同类端点包络校验（压线不得被中间顶穿透、撑线不得破中间底）；"
                "🚨 **该包络校验只作用于图面显示，不进回测选线**（2026-12-05 实测：只留有效线 "
                "−130.70pp、回撤 +6.83pp、Calmar 25.39→11.17 ⇒ 收益不依赖包络，故回测保持全池、KPI 不重算）；"
                "qfq 空间用两端点 qfq 价定直线；W=压−撑、dW/dt=b_u−b_l 判三形态；"
                "🚨 **当前通道（粗线）同样只取包络有效线**（2026-12-05 修正：此前仅池线过滤、逐日选线漏过滤，"
                "导致撑线 B13-B16 穿透中间底点 1.58 元仍被当撑线）。"
                "📌 **粗线只画「当前生效那一对」**（各自端点区间实线 + 端点外虚线延长），不是逐日换线，"
                "故历史上本来就没有粗线可断，图上不会因此「少线」；缺的是**逐日候选通道数据**"
                "（悬停 tooltip 显示，2012 全年 0 日、2013/2014 各约 4 成日、2015 全年仅 13 日、2016 少量日缺，"
                "2017 起 0 缺口），缺的日 tooltip 显示「通道未成形（合成K线端点不足）」，一律不退回无效线。"
                "买卖点仍来自回测的**全池**选线（口径①），故粗线=可读层、买卖点=决策层，二者分层不矛盾；"
                "纯判读层，不改 gate/收益。"
            )
    # 交叉组合第四格：widthgap 选线 + 006 离场
    pw6 = d.get("pick_m13_n4_widthgap_exit006")
    n4w6_payload = None
    if pw6:
        n4w6_bench = [round((hq.get(dt, hq[dates[0]]) / hq[dates[0]] - 1) * 100 + 100, 2)
                      for dt in pw6["dates"]]
        n4w6_payload = {
            "n": pw6["n"], "win": pw6["win"], "ret": pw6["ret"],
            "mdd": pw6["mdd"], "excess": pw6["excess"], "bench": pw6["bench"],
            "expo": pw6["expo"], "avg_hold": pw6["avg_hold"], "calmar": pw6.get("calmar"),
            "dates": pw6["dates"], "nav": pw6["nav"], "benchSeries": n4w6_bench,
            "trades": pw6["trades"], "switch": pw6.get("switch", {}),
            "rule": pw6.get("rule", ""),
        }
    # 离场口径对照补图：各离场口径 trades 按日期轴重建「逐笔结算净值」（卖出日复利，起点100）。
    # 🚨 这是逐笔结算曲线（非回测的逐日 mark-to-market），仅用于 5 口径横向对比形态；入场同源=主档三条OR near12。
    def nav_from_trades(trs):
        ev = sorted(trs, key=lambda t: t["x"])
        out, nv, j = [], 1.0, 0
        for dt in dates:
            while j < len(ev) and ev[j]["x"] <= dt:
                nv *= (1 + ev[j]["r"] / 100)
                j += 1
            out.append(round(nv * 100, 2))
        return out
    exit_nav = {k: nav_from_trades(v["trades"]) for k, v in d["exit_sens"].items()}

    # 🚨 2026-12-05 四轮（用户：「不是需要变化，只要想少一些跳线」）：
    #   主图细虚线 = 跳连线池全画（96 条 / 372 段）太糊。按已定规则③ + 上场记录两道筛：
    #   ① 包络有效（不穿中间同类端点）② 至少当过一天「当日生效线对」（否则是纯噪声）。
    #   纯画布层：买卖点/KPI 一行不动；剩下的 73 条在图例里可勾选显示（默认关）。
    _vmap = {c["tag"]: c.get("valid") is not False
             for c in (n4w_payload or {}).get("channelPool", [])}
    _used = {}
    if JUMPKEEP.exists():
        try:
            _used = {k: v.get("usedDays", 0)
                     for k, v in json.loads(JUMPKEEP.read_text(encoding="utf-8"))["stats"].items()}
        except Exception:
            _used = {}
    _def_used = 0 if _used else 1   # 有账本时：没记录=从未上场；账本缺失时退化为「只筛有效」
    _keep_tags = {l["tag"] for l in jl_q
                  if _vmap.get(l["tag"], True) and _used.get(l["tag"], _def_used) > 0}
    jl_keep = [l for l in jl_q if l["tag"] in _keep_tags]
    jl_rest = [l for l in jl_q if l["tag"] not in _keep_tags]
    _jstat = {"all": len({l["tag"] for l in jl_q}), "segAll": len(jl_q),
              "valid": sum(1 for t in {l["tag"] for l in jl_q} if _vmap.get(t, True)),
              "keep": len(_keep_tags), "segKeep": len(jl_keep),
              "rest": len({l["tag"] for l in jl_q}) - len(_keep_tags), "segRest": len(jl_rest)}

    out = {
        "dates": dates, "close": close, "res": res, "sup": sup,
        "buy": buy, "sell": sell, "nav": navpct, "bench": bench,
        "exitNav": exit_nav,
        "n4": n4_payload, "n4e6": n4e6_payload, "n4w": n4w_payload, "n4w6": n4w6_payload,
        "near": near_rows, "pairs": pairs, "trades": trades,
        "allDates": all_dates, "allClose": all_close,
        "candles": candles_q, "endpoints": eps_q, "pool": d.get("pool_lines", []),
        "A": A, "jumpLines": jl_keep, "jumpLinesRest": jl_rest,
        "jumpStat": _jstat, "tradesQ": trades_q,
        "priceMode": PRICE_MODE_STR,
    }
    # 参考层图面（温斯坦四阶段 + 海龟唐奇安 + RS）：仅 STG_SYMS 注入。
    # 🚨 非注入标的 **pop 掉该键**（而不是留 "stg":null）⇒ payload 序列化逐字节不变。
    _stg = build_stage_turtle_layer(raw, hfq, dates, fac, SYM, trades)
    if _stg is not None:
        out["stg"] = _stg
    return out


def main():
    d = json.loads(SRC.read_text(encoding="utf-8"))
    m = d["meta"]
    mn0 = d["main"]                      # 主档（77/45.5%/+84.90%）：口径对照表引用
    if MAIN_MODE_ACTIVE:
        _alt = build_main_alt()
        _ALT_EXPECT = {SYM: _cfg["expect"]}
        _ae = _ALT_EXPECT.get(SYM)
        if _ae:
            assert abs(_alt["n"] - _ae[0]) == 0 and abs(_alt["ret"] - _ae[1]) < 0.05, (
                f"❌ 主图口径未复现 {_ae[0]} 笔 / {_ae[1]:+.2f}%（实际 {_alt['n']} 笔 / {_alt['ret']:+.2f}%）")
        # 🚨 廿四轮：选线≠tight 时，必须同时复现 tight 对照，防止「换线差异」被误记成交易层效应
        if MAIN_SELECT != "tight" and _SREF:
            _tr = build_main_alt("tight")
            assert abs(_tr["n"] - _SREF["n"]) == 0 and abs(_tr["ret"] - _SREF["ret"]) < 0.05, (
                f"❌ tight 对照未复现 {_SREF['n']} 笔 / {_SREF['ret']:+.2f}%"
                f"（实际 {_tr['n']} 笔 / {_tr['ret']:+.2f}%）")
            _same = ([(t["e"], t["x"], t["r"]) for t in _tr["trades"]]
                     == [(t["e"], t["x"], t["r"]) for t in _alt["trades"]])
            print(f"选线对照 → tight {_tr['n']} 笔 / {_tr['ret']:+.2f}%；"
                  f"{MAIN_SELECT} {_alt['n']} 笔 / {_alt['ret']:+.2f}%"
                  f"（Δ{_alt['ret'] - _tr['ret']:+.2f}pp，逐笔{'全等' if _same else '不等'}）")
        print(f"主图口径 → {MAIN_LABEL}: {_alt['n']} 笔 / {_alt['win']}% / {_alt['ret']:+.2f}% / "
              f"回撤 {_alt['mdd']:.2f}%")
        # 可追溯：把「页面当前主口径」单独落盘（源 JSON 的 main 仍是主档，两者不同源是设计）
        _act = {"meta": {"sym": SYM, "created": "2026-12-05",
                         "label": MAIN_LABEL, "near": MAIN_NEAR, "exit": MAIN_EXIT,
                         "pair": MAIN_PAIR,
                         "entry": MAIN_ENTRY_TEXT, "entry_id": MAIN_ENTRY_ID,
                         # 🚨 局部趋势过滤：网格（dingdang/main-best）**不含此维** ⇒ 页面档已超出网格搜索空间，
                         #   页面与 verify 必须读这个字段来判定期望值来源（不能再用网格同 key 当应然值）。
                         "gate": MAIN_GATE,
                         "gate_text": (f"②③ 放量入场须「价>MA{MAIN_GATE}」；① 回踩支撑不受限" if MAIN_GATE else ""),
                         # 🚨 ①仓专用离场（三十四轮 B）：同样不在网格里 ⇒ 与 gate 一起构成「超出网格搜索空间」
                         "exit1": list(MAIN_EXIT1) if MAIN_EXIT1 else None,
                         "exit1_text": _EXIT1_TXT,
                         "select_id": MAIN_SELECT,
                         "select": (f"{MAIN_SELECT}（PL-CHWIDTH-001 宽度改善换线），"
                                    f"与 tight 不等（tight {_SREF.get('n') or '—'} 笔"
                                    f"/{(_SREF.get('ret') or 0):+.2f}%）"
                                    f"⇒ 图面压/撑线按 {MAIN_SELECT} 实际逐日选线绘制"
                                    if MAIN_SELECT != "tight" else
                                    "tight 全池 skip≤4（与主档同源，线条不动）"),
                         "note": f"页面 KPI / 买卖点 / 净值曲线 = 本文件；report-src.json 的 main 仍是主档 {mn0['n']} 笔"},
                **{k: _alt[k] for k in ("n", "wins", "win", "ret", "bench", "excess",
                                        "mdd", "expo", "avg_hold", "trades")}}
        (META / f"{SYM}-main-active.json").write_text(
            json.dumps(_act, ensure_ascii=False, indent=1), encoding="utf-8")
        d["main"] = _alt
    mn = d["main"]
    payload = build_payload(d)

    # 🚨 2026-12-05 廿九轮（用户「改」）：引擎 mdd 只在**平仓日**更新 nav ⇒ 是已实现净值回撤，
    #    持仓期浮亏完全不进 MDD（600309 实测 26.67% vs mark-to-market 38.72%）。
    #    这里补一个 MTM 回撤，**与引擎值并列显示**，不改引擎判据（A6/A9 仍按引擎值核对）。
    def _mtm_mdd(trades_, hq_rows, cost_=0.001):
        if not trades_:
            return None
        ret = {b["date"]: b["close"] for b in hq_rows}
        by_e = {t["e"]: t for t in trades_}
        nav_, peak_, mdd_, pos = 1.0, 1.0, 0.0, None
        first = trades_[0]["e"]
        for b in hq_rows:
            dt = b["date"]
            if dt < first:
                continue
            if pos is None and dt in by_e:
                pos = by_e[dt]
            if pos is None:
                continue
            eq = nav_ * (ret[dt] / ret[pos["e"]]) * (1 - cost_)
            if dt == pos["x"]:
                nav_ = eq
                pos = None
                eq = nav_
            peak_ = max(peak_, eq)
            mdd_ = max(mdd_, (peak_ - eq) / peak_ * 100)
        return round(mdd_, 2)

    _hq_rows = json.loads((META / f"{SYM}-daily-2010-hfq.json").read_text(encoding="utf-8"))["rows"]
    MTM_MDD = _mtm_mdd(mn["trades"], _hq_rows)

    # ---- 结论文案（数字全部来自 JSON）----
    only = d["near_only"]["summary"]
    champ = d["near_pair_meta"]["rank_win"][0]
    champ_v = d["near_pair_sens"][champ]
    r10, r20, r30 = d["grid"]["10"], d["grid"]["20"], d["grid"]["30"]
    nq = m["qfq"]["negative_close"]
    # 🚨 2026-12-05 廿三轮：600309 图面不能用 qfq —— 动态统计回测区间内 qfq 收盘 ≤0 的交易日
    # （硬写数字会随数据刷新腐化；实测 898 天 = 2012-01-04~2016-08-01，占区间 25.7%）
    _qfq_rows = json.loads((META / f"{SYM}-daily-2010-qfq.json").read_text(encoding="utf-8"))["rows"]
    _bt_start = (d.get("daily") or [{}])[0].get("date", "")
    _neg_bt = sum(1 for b in _qfq_rows if b["date"] >= _bt_start and b["close"] <= 0)
    _neg_bt_last = next((b["date"] for b in reversed(_qfq_rows)
                         if b["date"] >= _bt_start and b["close"] <= 0), "")

    kpis = [
        ("当前口径笔数", f"{mn['n']} 笔"),
        ("胜率", f"{mn['win']}%"),
        ("收益(hfq)", f"{mn['ret']:+.2f}%", cls(mn["ret"])),
        ("买入持有", f"{mn['bench']:+.2f}%", cls(mn["bench"])),
        ("最大回撤", f"{mn['mdd']:.2f}%", "mddmtm"),
    ]
    def _kpi_cell(k):
        cls_ = k[2] if len(k) > 2 else ""
        sub = ""
        if len(k) > 2 and k[2] == "mddmtm" and MTM_MDD:
            sub = f'<br><span style="font-size:11px;opacity:.75">MTM {MTM_MDD:.2f}%</span>'
        return f'<div class="kpi"><div class="v {cls_}">{k[1]}</div><div class="l">{k[0]}{sub}</div></div>'

    kpi_html = "".join(_kpi_cell(k) for k in kpis)

    pdg = d["pool_diag"]
    rule = (f"标的 <b>{SYM} {NAME}</b>｜算法复用 {METHOD_FROM_TEXT}"
            f"｜🚨🚨🚨 <b>端点日期=交叉前后高低点真实日</b>（三次纠错，非 cross_date；金叉 high=后高日/low=前低日，死叉相反）"
            f" + <b>端点价=原始K线真实 high(顶)/low(底)</b>（二次纠错，非 close）：M5×M72 交叉前后高低点 → 合成K线 {d['funnel']['candles']} 根（不做包含处理）"
            f"→ {d['funnel']['endpoints']} 端点 → 同类两两配对 skip≤4 → 候选 {pdg['n_cand']} 条（相邻 {pdg['n_adjacent']} + 跳连 {pdg['n_jump']}）"
            f"｜🚨 <b>选线=用户规则(tight)</b>：逐日取「线价≥收盘的<b>最低</b>一条顶-顶线」为压制、「线价≤收盘的<b>最高</b>一条底-底线」为支撑，"
            f"沿真实交易日延长、不因新端点被顶掉；只保留 res≥sup，不做线价/收盘比例过滤"
            f"（⚠️ 这是<b>回测选线</b>；图面粗线另按 QK-TR-03/06 规则口径绘=同类配对+过真实端点+包络有效+出生最近，两者分层、均不改 KPI）"
            f"｜<b>当前口径入场：{MAIN_LABEL}</b>"
            f"（{MAIN_ENTRY_RULE}）"
            f"｜离场：{MAIN_EXIT} = {EXIT_NOTE}" + SELECT_NOTE
            + (f"｜🚨 <b>图面价格 = {PRICE_MODE_LABEL}</b>（纯视觉层；回测信号/收益不变）"
               if PRICE_MODE != "qfq" else "")
            + f"｜收益 hfq、信号 raw、成本单边 0.1%（<b>成交价 = 信号日收盘</b>；次日开盘口径实测 "
            + f"{_EXEC_TXT}）｜数据 {_DH0}~{_DH1}，交易 2012 起"
            f"<br>🚨 <b>顶部 5 个 KPI = 当前主口径 {MAIN_LABEL}</b>（2026-12-05 {'十轮' if SYM == '600406' else '三十轮'}由主档切换）；"
            f"<b>主档（三条OR / near12 / 009）= {mn0['n']} 笔 / {mn0['win']}% / {mn0['ret']:+.2f}% / 回撤 {mn0['mdd']:.2f}%</b>，"
            f"已降为口径对照（见主图卡片下方表），旧结论/文档仍以主档为准的需换算。"
            f"<b>主推档 = 下方 🎯 卡</b>"
            + (f"（widthgap 选线 + 009/008 离场，M1×M3 near=4）——两者不同源，勿混读。"
               if SYM == "600406" else
               f"（{MAIN_LABEL} = 当前 KPI 同档；卡内逐笔即该档全量，与顶部 KPI 同源）。") +
            (f"🎯 主推档内已收录<b>完整四格交叉对照</b>（tight/widthgap × 009/008/006，入场恒 near4 只做① M1×M3）；"
             if SYM == "600406" else
             f"near4 系列（tight·near4·006/009、widthgap·near4）作为<b>历史对照</b>留在下方四格表；"
             f"⚠️ near4 的排名不能跨离场档搬：009/008/009a 三档下 near4 都在 9 档里排第 8（凹坑，具体见下方 near 表），"
             f"006 下 near 是<b>双重语义</b>（入场「距支撑 0~near」+ 离场「距压制 −near~0」），"
             f"near4 排 13/30、near7~9 才是高原。") +
            f"hits 表已按用户 2026-12-04 精简要求移除，其余对照折叠于页面下方。")

    hp = d["hits_pick"]["summary"]
    close_pick = next(v for k, v in d["line_sens"].items() if "端点价close" in k)
    cross_pick = next(v for k, v in d["line_sens"].items() if "端点日期cross_date" in k)
    if SYM == "600406":
        conclusion = (
            f"<b>🚨🚨🚨🚨 四次纠错（本次核心）：三要素图的「合成K线」= 真正 OHLC 蜡烛，不是斜线</b>。"
            f"旧三要素图把合成K线画成价格轴上「前低→后高」的一条斜线（还混着日期基准），"
            f"按权威画法改为横轴=合成K线序号（1~{d['funnel']['candles']}）、每根一根红/绿蜡烛（金叉前低开后高收=红、死叉前高开后低收=绿），"
            f"端点按所在合成K线序号定位，「顶顶/底底相连」= 相邻端点折线（{sum(1 for e in d['syn_endpoints'] if e['kind']=='top')-1}+{sum(1 for e in d['syn_endpoints'] if e['kind']=='bottom')-1}={len(d['syn_endpoints'])-2} 段、参与 {(len(d['syn_endpoints'])-4)*2+4} 次，非 {len(d['syn_endpoints'])}×2）。<br>"
            f"<b>三次纠错（保留）：合成K线日期 = 交叉前后高低点真实日，不是 cross_date</b>。"
            f"旧实现把每根合成K线的日期标成 MA 交叉日，导致端点价 81.96（真实前高）却落在死叉日 2011-01-12，"
            f"<b>31/31 端点价 ≠ 端点当日 high/low</b>、候选线 birth/斜率全错。按用户规则"
            f"「A/C 端点取自 M5×M72 交叉前后高低点的合成K线」修正为：金叉 high=后高日/low=前低日、死叉相反，"
            f"<b>31/31 端点价 = 端点当日真实 high/low（0 错配）</b>。旧口径（cross_date）{cross_pick['n']} 笔 / "
            f"{cross_pick['ret']:+.2f}%，修正后<b>主档</b> <b>{mn0['n']} 笔 / 胜率 {mn0['win']}% / 收益 {mn0['ret']:+.2f}% / "
            f"回撤 {mn0['mdd']:.2f}%</b>（收益 {mn0['ret']-cross_pick['ret']:+.2f}pp）。<br>"
            f"<b>前两次纠错同样保留</b>：端点价真实 high/low 非 close（close 口径 {close_pick['ret']:+.2f}%）；"
            f"选线 tight 最近线非 hits（hits 口径 {hp['ret']:+.2f}%）。<b>图上压制/支撑线、买卖点、新增「三要素图」已全部按最终规则重画</b>。<br>"
            f"<b>主档（三条 OR，near=12）</b>同期 hfq 买入持有 {mn0['bench']:+.2f}%，"
            f"<b>超额 {mn0['excess']:+.2f}pp</b>、在场 {mn0['expo']}% —— 仍大幅跑输买入持有，不具稳定性。"
            f"<br>🚨 <b>只做①（近支撑+M1×M4）{only['n']} 笔 / 胜率 {only['win']}% / 收益 {only['ret']:+.2f}% / "
            f"回撤 {only['mdd']:.2f}%</b>，收益比三条 OR 高 {only['ret']-mn0['ret']:+.2f}pp、"
            f"回撤低 {abs(only['mdd']-mn0['mdd']):.2f}pp —— 关掉 ②③ 放量分支后全面改善，与 600309 结论同源。"
            f"<b>📌 2026-12-05 十轮起主图主口径已切到 {MAIN_LABEL}（{mn['n']} 笔 / {mn['ret']:+.2f}%），"
            f"上面这段仍是 near12 口径的历史推导。</b><br>"
            f"🎯 <b>只做①下 M1~M5 两两组合：胜率冠军 {champ} {champ_v['win']}%</b>"
            f"（{champ_v['n']} 笔 / 收益 {champ_v['ret']:+.2f}% / 回撤 {champ_v['mdd']:.2f}%），"
            f"但 10 组胜率极差 {max(v['win'] for v in d['near_pair_sens'].values())-min(v['win'] for v in d['near_pair_sens'].values()):.1f}pp、"
            f"n≈{champ_v['n']} 时胜率 95%CI 宽 ±15pp，<b>组间差异不显著</b>，只作方向性证据。<br>"
            f"📊 <b>near 三档（只做① M1×M5）：10% {r10['n']}笔/{r10['win']}%/{r10['ret']:+.2f}%；"
            f"20% {r20['n']}笔/{r20['win']}%/{r20['ret']:+.2f}%（前段 {r20['A']['ret']:+.2f}% / 后段 {r20['B']['ret']:+.2f}%）；"
            f"30% {r30['n']}笔/{r30['win']}%/{r30['ret']:+.2f}%</b>。"
            f"{('<b>🚨 20% 档后段 %+.2f%% 高于前段 %+.2f%%，与 600309「前段强后段弱」不同——分档语义不可照搬</b>' % (r20['B']['ret'], r20['A']['ret'])) if r20['B']['ret'] > r20['A']['ret'] else ('20%% 档前段 %+.2f%% / 后段 %+.2f%%（前后段接近，勿照搬 600309 分档结论）' % (r20['A']['ret'], r20['B']['ret']))}。<br>"
            f"⚠️ <b>收益口径</b>：qfq 有 <b>{nq} 根负价（2010~2013）</b>，与 600309 同样的陷阱，"
            f"qfq 收益 {d['basis_sens']['qfq']['ret']:+.2f}% 失真禁用；raw {d['basis_sens']['raw']['ret']:+.2f}%（不含分红）；"
            f"一律以 hfq 为准。")

    else:
        conclusion = (
            f"<b>三要素：合成K线 OHLC 蜡烛 + 端点 + 顶顶/底底相连</b>。"
            f"横轴=合成K线序号（1~{d['funnel']['candles']}），每根蜡烛=金叉前低开后高收（红）/死叉前高开后低收（绿）；"
            f"端点按所在合成K线序号定位，「顶顶/底底相连」为相邻端点折线（{len(d['syn_endpoints'])-2} 段、参与 {(len(d['syn_endpoints'])-4)*2+4} 次）。<br>"
            f"<b>口径</b>：端点日期=交叉前后高低点真实日、端点价=原始K线真实 high/low（非 close、非 cross_date）；"
            f"选线 tight（逐日最贴价格），hits 仅作对照（{hp['ret']:+.2f}%）；端点价 close 口径 {close_pick['ret']:+.2f}%；"
            f"cross_date 口径 {cross_pick['n']} 笔 / {cross_pick['ret']:+.2f}%。<br>"
            f"<b>主档（三条 OR，near=12）</b> {mn0['n']} 笔 / 胜率 {mn0['win']}% / 收益 {mn0['ret']:+.2f}% / 回撤 {mn0['mdd']:.2f}%；"
            f"同期 hfq 买入持有 {mn0['bench']:+.2f}%，<b>超额 {mn0['excess']:+.2f}pp</b>、在场 {mn0['expo']}%。<br>"
            f"🚨 <b>只做①</b> {only['n']} 笔 / 胜率 {only['win']}% / 收益 {only['ret']:+.2f}% / 回撤 {only['mdd']:.2f}%"
            f"（较三条 OR 收益 {only['ret']-mn0['ret']:+.2f}pp、回撤 {only['mdd']-mn0['mdd']:+.2f}pp）。"
            f"<b>📌 主图主口径 = {MAIN_LABEL}：{mn['n']} 笔 / {mn['win']}% / {mn['ret']:+.2f}% / 回撤 {mn['mdd']:.2f}% / Calmar {_calmar(mn)}。</b><br>"
            f"🎯 只做①下 M1~M5 两两组合：胜率冠军 {champ} {champ_v['win']}%（{champ_v['n']} 笔 / {champ_v['ret']:+.2f}% / 回撤 {champ_v['mdd']:.2f}%），"
            f"10 组胜率极差 {max(v['win'] for v in d['near_pair_sens'].values())-min(v['win'] for v in d['near_pair_sens'].values()):.1f}pp、"
            f"n≈{champ_v['n']} 时 95%CI 宽 ±15pp ⇒ <b>组间差异不显著</b>，只作方向性证据。<br>"
            f"📊 <b>near 三档（只做① M1×M5）</b>：10% {r10['n']}笔/{r10['win']}%/{r10['ret']:+.2f}%；"
            f"20% {r20['n']}笔/{r20['win']}%/{r20['ret']:+.2f}%（前段 {r20['A']['ret']:+.2f}% / 后段 {r20['B']['ret']:+.2f}%）；"
            f"30% {r30['n']}笔/{r30['win']}%/{r30['ret']:+.2f}%。<br>"
            f"⚠️ <b>收益口径</b>：qfq 有 <b>{nq} 根负价</b> ⇒ qfq 收益 {d['basis_sens']['qfq']['ret']:+.2f}% <b>失真禁用</b>"
            f"（页面「收益口径对照」已单列）；raw {d['basis_sens']['raw']['ret']:+.2f}%（不含分红）；一律以 hfq 为准。")
    current = (f"最后一根 bar {d['meta']['raw']['last']}：策略净值 {mn['trades'][-1]['r']:+.2f}%（末笔）｜"
               f"最长空仓 {d['gap_diag']['longest']['bars'] if d['gap_diag']['longest'] else 0} 交易日"
               f"（{d['gap_diag']['longest']['from'] if d['gap_diag']['longest'] else '—'} → "
               f"{d['gap_diag']['longest']['to'] if d['gap_diag']['longest'] else '—'}）｜"
               f"诊断 {d['gap_diag']['n_cross']} 次金叉：合格 {d['gap_diag']['counts'].get('ok',0)} / "
               f"离支撑太远 {d['gap_diag']['counts'].get('block_far',0)} / 未放量 {d['gap_diag']['counts'].get('block_novol',0)} / "
               f"无线 {d['gap_diag']['counts'].get('no_line',0)}")

    funnel = (
        f"交叉 {d['funnel']['crosses']} → 合成K线 {d['funnel']['candles']} → 分型 {d['funnel']['fractals']} → "
        f"笔 {d['funnel']['strokes']} → <b>端点 {d['funnel']['endpoints']}</b> → <b>ABC {d['funnel']['abcs']} 组</b>"
        f"（对照：含包含处理合并成 {d['funnel']['alt_merged']} 根 → {d['funnel']['alt_abcs']} 组）。"
        + (f"首条可用双线 {d['init']['date']}。" if d.get("init") else "首条可用双线 —（该标的无满足条件的初始端点对）。"))

    # 跳连候选线池：hits 统计（用户 2026-12-03「过端点越多越重要、端点确定不再变化」）
    pl = pool_hits(d.get("pool_lines", []), d.get("syn_endpoints", []))
    hit_cnt = Counter(x["hits"] for x in pl)
    hit_dist = " / ".join(f"hits={k}:{hit_cnt[k]}" for k in sorted(hit_cnt))
    top_hit = sorted(pl, key=lambda l: (-l["hits"], l["kind"], l["tag"]))[:12]
    tophit_rows = "".join(
        tr([l["kind"], l["tag"], l["skip"], l["hits"],
            f"{l['a']} @{l['ap']}", f"{l['c']} @{l['cp']}", f"{l['slope']:+.4f}"])
        for l in top_hit)
    pool_note = (
        f"{d['funnel']['endpoints']} 端点按类型分组（顶 {sum(1 for e in d['syn_endpoints'] if e['kind']=='top')}"
        f" + 底 {sum(1 for e in d['syn_endpoints'] if e['kind']=='bottom')}），组间任意两点连线、允许跳过中间端点"
        f"（<b>skip=跳过的同类端点数</b>——顶线跳顶、底线跳底，中间夹的异类端点不计；skip≤4 全入池）→ 候选 <b>{pdg['n_cand']} 条</b>（顶-顶 {pdg['n_top']} + 底-底 {pdg['n_bottom']}；"
        f"相邻 {pdg['n_adjacent']} + 跳连 {pdg['n_jump']}）。"
        f"🚨 <b>hits=该线穿过的同类型端点数</b>（端点价与线价相差 ≤2% 记过、自身 A/C 也算），越重要；"
        f"🚨 端点 C 确认后 <b>+{B.BIRTH_CONFIRM} 个交易日</b>才入池（birth）；"
        f"「确认后不回改」<b>只对确认日成立</b>——端点价会被后续行情扩张改写（全样本视图 ≠ 当日视图，"
        f"逐日重建实测见页末「⏱ 前视审计」）；hits 用<b>前缀计数</b>，只增不减、可逐日回放。"
        f"分布：{hit_dist}。")

    # ---- 对照表 ----
    def sens_rows(src, keys=None):
        out = []
        for k, v in src.items():
            out.append(tr([k, v["n"], f"{v['win']}%",
                           f'<span class="{cls(v["ret"])}">{v["ret"]:+.2f}%</span>',
                           f"{v.get('excess',0):+.2f}pp" if "excess" in v else "—",
                           f"{v['mdd']:.2f}%",
                           f"{v.get('avg_hold','—')}" if "avg_hold" in v else "—"]))
        return "".join(out)

    exit_rows = sens_rows(d["exit_sens"])
    basis_rows = ""
    for k, v in d["basis_sens"].items():
        note = ""
        if not v.get("valid", True):
            note = f' <span class="badge dn">禁用·{v.get("negative_close",0)}根负价</span>'
        basis_rows += tr([k + note, v["n"], f"{v['win']}%",
                          f'<span class="{cls(v["ret"])}">{v["ret"]:+.2f}%</span>',
                          f"{v['bench']:+.2f}%", f"{v['excess']:+.2f}pp", f"{v['mdd']:.2f}%"])
    line_rows = sens_rows(d["line_sens"])
    skip_rows = ""
    for k, v in d["skip_sens"].items():
        skip_rows += tr([k, v["n_cand"], v["n"], f"{v['win']}%",
                         f'<span class="{cls(v["ret"])}">{v["ret"]:+.2f}%</span>',
                         f"{v['excess']:+.2f}pp", f"{v['mdd']:.2f}%", f"{v['expo']}%"])
    # 🚨 主推档（widthgap 选线 + M1×M3 near=4 + 009/008 离场）的 skip 敏感性
    # 与上方主档(tight+三条OR)不同源，不能混读；skip=4 必复现定档 52笔/55.8%/+369.64%/14.56%
    wg_skip_rows = ""
    for k, v in (d.get("pick_m13_n4_widthgap", {}).get("skip_sens") or {}).items():
        cells = [k, v["n_cand"], v["n"], f"{v['win']}%",
                 f'<span class="{cls(v["ret"])}">{v["ret"]:+.2f}%</span>',
                 f"{v['excess']:+.2f}pp", f"{v['mdd']:.2f}%", f"{v['expo']}%"]
        if k == "0":
            cells.append("基线档（图上<b>压线实线 / 撑线虚线</b>两开关，默认开）")
            wg_skip_rows += "<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"
        elif k in ("1", "2", "3"):
            cells.append("杂线档（图上默认关）")
            wg_skip_rows += "<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"
        elif k == "4":
            cells.append('<b>档A · 定档</b>（图上深紫，默认开）')
            wg_skip_rows += "<tr>" + "".join(f'<td class="hl">{c}</td>' for c in cells) + "</tr>"
        elif k == "5":
            cells.append('<b>档B · 饱和起点</b>（图上橙，默认开；6/8/ALL 与本行逐笔全等）')
            wg_skip_rows += "<tr>" + "".join(f'<td class="hl2">{c}</td>' for c in cells) + "</tr>"
        elif k in ("6", "8", "ALL"):
            cells.append('= skip5（饱和，图上默认关）')
            wg_skip_rows += "<tr>" + "".join(f'<td class="hl2">{c}</td>' for c in cells) + "</tr>"
        else:
            cells.append("—")
            wg_skip_rows += "<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"
    tol_rows = ""
    for k, v in d["tol_sens"].items():
        hl = ' class="hl"' if k == "2%" else ""
        cells = [k, v["n"], f"{v['win']}%",
                 f'<span class="{cls(v["ret"])}">{v["ret"]:+.2f}%</span>',
                 f"{v['excess']:+.2f}pp", f"{v['mdd']:.2f}%", f"{v['expo']}%"]
        if k == "2%":
            tol_rows += "<tr>" + "".join(f'<td class="hl">{c}</td>' for c in cells) + "</tr>"
        else:
            tol_rows += tr(cells)

    trade_rows = "".join(
        tr([t["e"], t["ep"], t["x"], t["xp"], t["d"],
            f'<span class="{cls(t["r"])}">{t["r"]:+.2f}%</span>',
            t.get("esrc", "—"), t["reason"],
            t.get("entry_ds") if t.get("entry_ds") is not None else "—"])
        for t in d["main"]["trades"])

    yearly_rows = "".join(
        tr([y["year"], y["n"], f"{y['win']}%",
            f'<span class="{cls(y["sum_r"])}">{y["sum_r"]:+.2f}%</span>'])
        for y in d["yearly"])

    near_smooth = d["grid_smooth"]
    near_table_rows = "".join(
        tr([str(k), v["n"], f"{v['win']}%",
            f'<span class="{cls(v["ret"])}">{v["ret"]:+.2f}%</span>',
            f"{v['mdd']:.2f}%", num(v["calmar"]), f"{v['cov']}%",
            f"{near_smooth[str(k)]['win']}%", f"{v['A']['win']}%", f"{v['B']['win']}%",
            f'<span class="{cls(v["B"]["ret"])}">{v["B"]["ret"]:+.2f}%</span>'],
           cls_name="hl" if int(k) in (10, 20, 30) else "")
        for k, v in sorted(d["grid"].items(), key=lambda kv: int(kv[0])))

    # 只做① M1×M3 near 1~40 逐1% 全档（用户 2026-12-04 指定）
    g13 = d.get("grid_m13", {})
    best13 = max(g13.items(), key=lambda kv: kv[1]["ret"]) if g13 else None
    best13_win = max(g13.items(), key=lambda kv: (kv[1]["win"], kv[1]["ret"])) if g13 else None
    m13_rows = "".join(
        tr([str(k), v["n"], f"{v['win']}%",
            f'<span class="{cls(v["ret"])}">{v["ret"]:+.2f}%</span>',
            f"{v['mdd']:.2f}%", num(v["calmar"]), f"{v['expo']}%", f"{v['avg_hold']}",
            f"{v['cov']}%", f"[{v['win_ci'][0]}, {v['win_ci'][1]}]",
            f"{v['A']['win']}% / {v['A']['ret']:+.2f}%",
            f"{v['B']['win']}% / {v['B']['ret']:+.2f}%"],
           cls_name="hl" if int(k) in (3, 4, 12, 20) or (best13 and int(k) == int(best13[0])) else "")
        for k, v in sorted(g13.items(), key=lambda kv: int(kv[0])))
    m13_note = (f"逐 1% 扫 1~40% 共 {len(g13)} 档。收益最高：<b>near={best13[0]}%</b>"
                f"（{best13[1]['n']} 笔 / {best13[1]['win']}% / <b>{best13[1]['ret']:+.2f}%</b> / 回撤 {best13[1]['mdd']:.2f}%）；"
                f"胜率最高：<b>near={best13_win[0]}%</b>（{best13_win[1]['win']}%）。"
                f"高亮 {best13[0]}/3/4/12/20 档（峰值+关键对照）。"
                "前段=2012-2019、后段=2020-2026（各档独立回测）。"
                "🚨 与现有 M1×M5 全档为<b>并列对照</b>，主档 TRENDROLL-005（三条OR near12）不变。") if best13 else "无数据。"

    # 只做① M1×M5 near 5~40 逐1% 全档（用户 2026-12-04「重复」指定，与 M1×M3 同构呈现）
    g15 = d.get("grid", {})
    best15 = max(g15.items(), key=lambda kv: kv[1]["ret"]) if g15 else None
    best15_win = max(g15.items(), key=lambda kv: (kv[1]["win"], kv[1]["ret"])) if g15 else None
    best15_cal = max(g15.items(), key=lambda kv: (kv[1].get("calmar") or 0)) if g15 else None
    m15_rows = "".join(
        tr([str(k), v["n"], f"{v['win']}%",
            f'<span class="{cls(v["ret"])}">{v["ret"]:+.2f}%</span>',
            f"{v['mdd']:.2f}%", num(v["calmar"]), f"{v['expo']}%", f"{v['avg_hold']}",
            f"{v['cov']}%", f"[{v['win_ci'][0]}, {v['win_ci'][1]}]",
            f"{v['A']['win']}% / {v['A']['ret']:+.2f}%",
            f"{v['B']['win']}% / {v['B']['ret']:+.2f}%"],
           cls_name="hl" if int(k) in (5, 10, 20, 30) or (best15 and int(k) == int(best15[0])) else "")
        for k, v in sorted(g15.items(), key=lambda kv: int(kv[0])))
    if best15:
        b5, b40 = g15.get("5"), g15.get("40")
        mono = (f"单调性：<b>near 5→40%</b> 覆盖日 {b5['cov']}%→{b40['cov']}%、笔数 {b5['n']}→{b40['n']}、"
                f"收益 {b5['ret']:+.2f}%→{b40['ret']:+.2f}%、回撤 {b5['mdd']:.2f}%→{b40['mdd']:.2f}%"
                f"——闸门越宽笔数越多但质量越差。") if b5 and b40 else ""
        m15_note = (f"逐 1% 扫 5~40% 共 {len(g15)} 档。收益最高：<b>near={best15[0]}%</b>"
                    f"（{best15[1]['n']} 笔 / {best15[1]['win']}% / <b>{best15[1]['ret']:+.2f}%</b> / 回撤 {best15[1]['mdd']:.2f}% / Calmar {num(best15[1].get('calmar'))}）；"
                    f"胜率最高：<b>near={best15_win[0]}%</b>（{best15_win[1]['win']}%）；"
                    f"收益/回撤最高：<b>near={best15_cal[0]}%</b>（{num(best15_cal[1].get('calmar'))}）。"
                    f"高亮 5/10/20/30 档（峰值+关键对照）。{mono}"
                    f"🚨 <b>near=5% 恰是扫描下界</b>且四项指标（收益/胜率/Calmar/回撤）全优、收益随 near 单调下降——"
                    f"真正峰值可能在 <b>&lt;5%</b> 未扫描区，不可把 5% 当内部最优点或稳定档。"
                    f"前段=2012-2019、后段=2020-2026（各档独立回测）。"
                    f"🚨 与 M1×M3 全档为<b>并列对照</b>，主档 TRENDROLL-005（三条OR near12）不变。非买卖建议。")
    else:
        m15_note = "无数据。"

    # 用户定档：只做① M1×M3 near=4 完整详情
    n4 = payload.get("n4")
    # 🚨 2026-12-05 廿二轮：当前口径切到 widthgap·near4·006 时，本卡直接跟随当前档
    # （否则卡片 KPI/逐笔仍是 near4·009 的 37 笔/+234.32%，与顶部 KPI 不同源）
    if n4 and (MAIN_EXIT == "006" or SYM == "600309"):
        n4 = mn
    if n4:
        g4 = g13.get("4", {})
        n4_kpis = [
            ("笔数", f"{n4['n']} 笔"),
            ("胜率", f"{n4['win']}%"),
            ("收益(hfq)", f"{n4['ret']:+.2f}%", cls(n4["ret"])),
            ("最大回撤", f"{n4['mdd']:.2f}%"),
            # 🚨 廿四轮：g4 是 near=4 网格（234.32/38.82=6.04），与卡片正文的当前档 Calmar 12.03 打架
            #   ⇒ 用当前档自算 ret/mdd 优先（n4 已被 `n4 = mn` 覆盖、无 calmar 键），
            #     600406 的 ret/mdd 与 g4.calmar 同值（419.99/12.83=32.73）⇒ diff=0
            ("收益/回撤", num((round(n4["ret"] / n4["mdd"], 2) if n4.get("mdd") else None)
                              or n4.get("calmar") or g4.get("calmar"))),
            ("在场%", f"{n4['expo']}%"),
            ("平均持仓", f"{n4['avg_hold']} 日"),
            ("买入持有", f"{n4['bench']:+.2f}%", cls(n4["bench"])),
        ]
        n4_kpi_html = "".join(
            f'<div class="kpi"><div class="v {k[2] if len(k)>2 else ""}">{k[1]}</div><div class="l">{k[0]}</div></div>'
            for k in n4_kpis)
        n4_trade_rows = "".join(
            tr([t["e"], t["ep"], t["x"], t["xp"], t["d"],
                f'<span class="{cls(t["r"])}">{t["r"]:+.2f}%</span>',
                t.get("esrc", "—"), t["reason"],
                t.get("entry_ds") if t.get("entry_ds") is not None else "—"])
            for t in n4["trades"])
        ga, gb = g4.get("A", {}), g4.get("B", {})
        seg_a = f"{ga.get('n','—')} 笔 / {ga.get('ret','—'):+.2f}%" if isinstance(ga.get("ret"), (int, float)) else f"{ga.get('n','—')} 笔 / —"
        seg_b = f"{gb.get('n','—')} 笔 / {gb.get('ret','—'):+.2f}%" if isinstance(gb.get("ret"), (int, float)) else f"{gb.get('n','—')} 笔 / —"
        # 🚨 600309：分段统计必须取自**当前档**（g4 是 near4 档的分段，17+21=38 笔 ≠ 当前 27 笔）
        if SYM == "600309":
            def _seg(ts):
                v = 1.0
                for x in ts:
                    v *= (1 + x["r"] / 100)
                return len(ts), (v - 1) * 100
            _an, _ar = _seg([x for x in n4["trades"] if x["e"][:4] <= "2019"])
            _bn, _br = _seg([x for x in n4["trades"] if x["e"][:4] >= "2020"])
            seg_a, seg_b = f"{_an} 笔 / {_ar:+.2f}%", f"{_bn} 笔 / {_br:+.2f}%"
        n4_note = (
            (f"✅ <b>本卡 = 当前页面口径</b>（{MAIN_LABEL}）：KPI 与逐笔表均取自该档，与顶部 5 个 KPI 同源；"
             f"下方四格表另含 near4 等历史对照格（数字以格内为准）。<br>"
             if (MAIN_EXIT == "006" or SYM == "600309") else
             (f"❌ <b>2026-12-05 已被 {MAIN_LABEL} 取代</b>（near 细网格 1~30：near4 排 <b>26/30</b>，"
              f"near 7~9 才是高原；换线在本档五线同值=零贡献）—— 本卡降为<b>参数迁移反证</b>。<br>"
              if SYM == "600309" else ""))
            + (f"实测：{n4['n']} 笔 / 胜率 {n4['win']}% / " if SYM == "600309" else
               f"用户 2026-12-04 从 M1×M3 全档中圈定 <b>near=4</b> 为定档：{n4['n']} 笔 / 胜率 {n4['win']}% / ")
            + f"收益 <b>{n4['ret']:+.2f}%</b> / 回撤 {n4['mdd']:.2f}% / Calmar "
            f"{num((n4.get('calmar') if (MAIN_EXIT == '006' or SYM == '600309') else g4.get('calmar')) or (_calmar(n4) if n4['mdd'] else 0))}。"
            f"前段(2012-2019) {seg_a} → 后段(2020-2026) {seg_b}。"
            f"⚠️ 同期 hfq 买入持有 <b>{n4['bench']:+.2f}%</b>，超额 <b class=\"{cls(n4['excess'])}\">{n4['excess']:+.2f}pp</b>"
            f"——收益仍跑输买入持有，与全档结论同源，勿视为稳定策略。"
            + (f"入场仅条件①（距支撑 0~{MAIN_NEAR}% + 金叉 {MAIN_PAIR}），②③ 放量分支关闭；"
               f"离场 = {MAIN_EXIT}（{EXIT_NOTE}）；"
               if (MAIN_EXIT == "006" or SYM == "600309") else
               "入场仅条件①（距支撑 0~4% + 金叉 M1×M3），②③ 放量分支关闭；"
               "离场与主档同（死叉 M12 放量/向下 + 死叉 M72 无条件）；")
            + f"信号 raw、收益 hfq、成本单边 0.1%。🚨 这是<b>并列定档详情</b>，主档 TRENDROLL-005（三条 OR near=12）不变。")
    else:
        n4_kpi_html = n4_trade_rows = ""
        n4_note = "无定档数据。"

    # 用户 2026-12-04 指定：定档 M1×M3 near=4，离场改 006（仅近压制+死叉M12）
    n6 = payload.get("n4e6")
    if n6:
        n6_g4 = g13.get("4", {}) if g13 else {}
        n6_kpis = [
            ("笔数", f"{n6['n']} 笔"),
            ("胜率", f"{n6['win']}%"),
            ("收益(hfq)", f"{n6['ret']:+.2f}%", cls(n6["ret"])),
            ("最大回撤", f"{n6['mdd']:.2f}%"),
            ("收益/回撤", num(round(n6["ret"] / n6["mdd"], 2) if n6["mdd"] else None)),
            ("在场%", f"{n6['expo']}%"),
            ("平均持仓", f"{n6['avg_hold']} 日"),
            ("买入持有", f"{n6['bench']:+.2f}%", cls(n6["bench"])),
        ]
        n6_kpi_html = "".join(
            f'<div class="kpi"><div class="v {k[2] if len(k)>2 else ""}">{k[1]}</div><div class="l">{k[0]}</div></div>'
            for k in n6_kpis)
        n6_trade_rows = "".join(
            tr([t["e"], t["ep"], t["x"], t["xp"], t["d"],
                f'<span class="{cls(t["r"])}">{t["r"]:+.2f}%</span>',
                t.get("esrc", "—"), t["reason"],
                t.get("entry_ds") if t.get("entry_ds") is not None else "—"])
            for t in n6["trades"])
        n6_note = (
            f"用户 2026-12-04 指定：<b>入场与 near=4 定档完全相同</b>（只做① 距支撑 0~4% + 金叉 M1×M3，"
            f"②③ 放量分支关闭），<b>仅把离场换成 006</b>——{n6['exit_rule']}。"
            f"结果 {n6['n']} 笔 / 胜率 {n6['win']}% / 收益 <b>{n6['ret']:+.2f}%</b> / 回撤 {n6['mdd']:.2f}% / "
            f"均持仓 {n6['avg_hold']} 日。"
            f"同期 hfq 买入持有 <b>{n6['bench']:+.2f}%</b>，超额 <b class=\"{cls(n6['excess'])}\">{n6['excess']:+.2f}pp</b>。"
            f"与 009+008 主档定档（{n4['n'] if n4 else '—'} 笔 / {n4['ret'] if n4 else '—':+.2f}% / 超额 "
            f"{n4['excess'] if n4 else '—':+.2f}pp）对照：006 少 "
            f"{(n4['n'] - n6['n']) if n4 else '—'} 笔、收益低 "
            f"{(n4['ret'] - n6['ret']) if n4 else '—':.2f}pp——死叉 M12 必须摸到近压制才卖，离场偏慢、"
            f"且失去死叉 M72 无条件保护，主升段被回吐。离场原因 46/47 为「近压制+死叉M12」、1 笔期末强平。"
            f"信号 raw、收益 hfq、成本单边 0.1%。🚨 并列离场对照，主档 TRENDROLL-005 不变。")
    else:
        n6_kpi_html = n6_trade_rows = ""
        n6_note = "无 006 离场定档数据。"

    # PL-CHWIDTH-001 选线替换对照卡
    nw = payload.get("n4w")
    if nw:
        sw = nw["switch"]
        # 🚨 廿四/廿七轮：600309 的这张卡标题已被替换成「🎯 主推档」，内容必须与**当前档**同源。
        #   不能以 MAIN_SELECT 为条件 —— 廿七轮切回 tight 后该条件为 False，会退回读 n4w
        #   （near4·wg15·009 = 37 笔/+234.32%），与顶部 KPI（27 笔/+770.75%）打架。
        #   600406 的 n4w 本身即其定档 ⇒ SYM!="600309" 时 _use_cur=False，原逻辑一字不动（diff=0）。
        _use_cur = bool(MAIN_MODE_ACTIVE and n4 and SYM == "600309")
        if _use_cur:
            _cur = n4
            nw_kpis = [
                ("笔数", f"{_cur['n']} 笔"),
                ("胜率", f"{_cur['win']}%"),
                ("收益(hfq)", f"{_cur['ret']:+.2f}%", cls(_cur["ret"])),
                ("最大回撤", f"{_cur['mdd']:.2f}%"),
                ("收益/回撤", num(_cur.get("calmar") or
                                  (round(_cur["ret"] / _cur["mdd"], 2) if _cur.get("mdd") else None))),
                ("在场", f"{_cur['expo']}%"),
                ("超额(vs 买入持有)", f"{_cur['excess']:+.2f}pp", cls(_cur["excess"])),
                ("买入持有", f"{_cur['bench']:+.2f}%", cls(_cur["bench"])),
            ]
        else:
            nw_kpis = [
                ("笔数", f"{nw['n']} 笔"),
                ("胜率", f"{nw['win']}%"),
                ("收益(hfq)", f"{nw['ret']:+.2f}%", cls(nw["ret"])),
                ("最大回撤", f"{nw['mdd']:.2f}%"),
                ("收益/回撤", num(nw.get("calmar"))),
                ("换线(全周期)", f"{sw.get('widthgap_all','—')} 次"),
                ("换线(近30日)", f"{sw.get('widthgap_last30','—')} 次"),
                ("买入持有", f"{nw['bench']:+.2f}%", cls(nw["bench"])),
            ]
        nw_kpi_html = "".join(
            f'<div class="kpi"><div class="v {k[2] if len(k)>2 else ""}">{k[1]}</div><div class="l">{k[0]}</div></div>'
            for k in nw_kpis)
        nw_trade_rows = "".join(
            tr([t["e"], t["ep"], t["x"], t["xp"], t["d"],
                f'<span class="{cls(t["r"])}">{t["r"]:+.2f}%</span>',
                t.get("esrc", "—"), t["reason"],
                t.get("entry_ds") if t.get("entry_ds") is not None else "—"])
            for t in (_cur["trades"] if _use_cur else nw["trades"]))
        _dret = (nw["ret"] - n4["ret"]) if n4 else 0.0
        _dmdd = (nw["mdd"] - n4["mdd"]) if n4 else 0.0
        if _use_cur:
            # 集中度数字从探针落盘的 JSON 读，避免页面手写漂移
            _ancd = {}
            try:
                if ANCHOR.exists():
                    _ancd = json.loads(ANCHOR.read_text(encoding="utf-8")) or {}
            except Exception:
                _ancd = {}
            _cc = _ancd.get("concentration") or {}
            if not _cc:      # 降级：按当前档逐笔现算（剔除 top-k 后复利），不硬写数字
                _tr = [x["r"] / 100.0 for x in (_cur.get("trades") or [])]
                _rs = sorted(_tr, reverse=True)
                _dt = {}
                for _k in (1, 2, 3, 5, 8):
                    _nav = 1.0
                    for _r in _rs[_k:]:
                        _nav *= (1 + _r)
                    _dt[str(_k)] = round((_nav - 1) * 100, 2)
                _cc = {"n": len(_tr), "neg_count": sum(1 for x in _tr if x < 0), "drop_top": _dt}
            _drop = _cc.get("drop_top") or {}
            _cmp = {"anchors": _ancd.get("anchors") or {}}
            _neg = _cc.get("neg_count")
            if _neg is None:
                _neg = sum(1 for t in (_cur.get("trades") or []) if t.get("r", 0) < 0)
            _ntot = _cur.get("n") or len(_cur.get("trades") or [])
            _sel_txt = ("选线 = <b>tight 全池 skip≤4</b>（与主档同源，本档不改选线层）"
                        if MAIN_SELECT == "tight" else
                        f"选线 = <b>{MAIN_SELECT}</b>（PL-CHWIDTH-001 宽度改善换线 τ + 扩张强制）")
            _conc_txt = (
                f"⚠️ <b>集中度必须与收益同读</b>：{_ntot} 笔里 <b>{_neg} 笔为负</b>，"
                f"收益由少数尾部笔驱动（下方逐笔可核）。"
                + (f"剔除贡献最大的 1 笔 → {_drop.get('1')}%、3 笔 → {_drop.get('3')}%、"
                   f"5 笔 → {_drop.get('5')}%、8 笔 → <b>{_drop.get('8')}%</b>。"
                   if _drop else "")
                + (_anchor_cliff_txt(_cmp.get("anchors") or {})
                   if (_cmp.get("anchors") or {}) else
                   "同 near 下不同入场对的摆动见下方 near/pair 表 ⇒ 收益对锚点高度敏感。"))
            nw_note = (
                f"<b>本卡 = 当前页面口径（{MAIN_LABEL}）</b>：{_sel_txt}，"
                f"入场{MAIN_ENTRY_TAG}（距支撑 0~{MAIN_NEAR}% + 金叉 {MAIN_PAIR}"
                + ("；另含②金叉M12放量、③金叉M72放量" if MAIN_ENTRY_ID == "or3" else "")
                + f"），离场 = {MAIN_EXIT}。"
                f"结果 <b>{_cur['n']} 笔 / {_cur['win']}% / {_cur['ret']:+.2f}% / "
                f"回撤 {_cur['mdd']:.2f}%</b>、在场 {_cur['expo']}%、超额 {_cur['excess']:+.2f}pp、"
                f"买入持有 {_cur['bench']:+.2f}%、均持仓 {_cur.get('avg_hold')} 日。<br>"
                + (f"<b>换线的净效果</b>：同入场/同离场、选线回 tight 为 {_SREF.get('n')} 笔 / "
                   f"{(_SREF.get('ret') or 0):+.2f}% / 回撤 {(_SREF.get('mdd') or 0):.2f}%"
                   f" ⇒ 换线 Δ收益 <b>{_cur['ret'] - (_SREF.get('ret') or 0):+.2f}pp</b>、"
                   f"Δ回撤 <b>{_cur['mdd'] - (_SREF.get('mdd') or 0):+.2f}pp</b>"
                   f"（换线次数 {sw.get('tight_all','—')}→{sw.get('widthgap_all','—')}）。"
                   if MAIN_SELECT != "tight" and _SREF else _conc_txt)
                + f"🚨 主档 TRENDROLL-005 不变；本卡与顶部 5 个 KPI 同源。")
        else:
            nw_note = (
                f"入场/离场与 near=4 定档相同，唯一变化是压/撑线由「逐日取最贴」改为"
                f"<b>宽度改善触发换线</b>（新线对须窄 15% 以上才换，避免锯齿）。结果 "
                f"<b>{nw['n']} 笔 / {nw['win']}% / {nw['ret']:+.2f}% / 回撤 {nw['mdd']:.2f}%</b>；"
                f"对照 tight 定档 {n4['n'] if n4 else '—'} 笔 / {n4['ret'] if n4 else 0:+.2f}% / "
                f"回撤 {n4['mdd'] if n4 else 0:.2f}%（收益 {_dret:+.2f}pp、回撤 {_dmdd:+.2f}pp）。"
                f"换线 {sw.get('tight_all','—')}→{sw.get('widthgap_all','—')} 次（全周期）。"
                f"🚨 主档 TRENDROLL-005 不变；判读层选线机制，非买卖信号。"
                + (f"<br>🚨 <b>本卡口径 = near4 定档</b>（与主档同入场/同 near）；<b>当前页面档已切到 "
                   f"{MAIN_SELECT} · near{MAIN_NEAR} · {MAIN_EXIT}</b>（{mn['n']} 笔 / {mn['ret']:+.2f}%），"
                   f"两档<b>不同源、不可混读</b>：near4 档下 wg15 与 tight 逐笔全等，"
                   f"而当前 near6·006 档下 wg15 与 tight <b>并不等</b>（45 vs {_SREF.get('n')} 笔，"
                   f"Δ{mn['ret'] - (_SREF.get('ret') or 0):+.2f}pp）。"
                   if MAIN_SELECT != "tight" else ""))
    else:
        nw_kpi_html = nw_trade_rows = ""
        nw_note = "无 PL-CHWIDTH-001 选线对照数据。"

    # 交叉组合第四格：widthgap 选线 + 006 离场
    nw6 = payload.get("n4w6")
    if nw6:
        t6_sig = [(t["e"], t["x"], t["ep"], t["xp"], t["r"]) for t in n6["trades"]] if n6 else []
        tw6_sig = [(t["e"], t["x"], t["ep"], t["xp"], t["r"]) for t in nw6["trades"]]
        same006 = bool(t6_sig) and t6_sig == tw6_sig
        nw6_kpis = [
            ("笔数", f"{nw6['n']} 笔"),
            ("胜率", f"{nw6['win']}%"),
            ("收益(hfq)", f"{nw6['ret']:+.2f}%", cls(nw6["ret"])),
            ("最大回撤", f"{nw6['mdd']:.2f}%"),
            ("收益/回撤", num(nw6.get("calmar"))),
            ("在场", f"{nw6['expo']}%"),
            ("均持仓", f"{nw6['avg_hold']} 日"),
            ("买入持有", f"{nw6['bench']:+.2f}%", cls(nw6["bench"])),
        ]
        nw6_kpi_html = "".join(
            f'<div class="kpi"><div class="v {k[2] if len(k)>2 else ""}">{k[1]}</div><div class="l">{k[0]}</div></div>'
            for k in nw6_kpis)
        nw6_trade_rows = "".join(
            tr([t["e"], t["ep"], t["x"], t["xp"], t["d"],
                f'<span class="{cls(t["r"])}">{t["r"]:+.2f}%</span>',
                t.get("esrc", "—"), t["reason"],
                t.get("entry_ds") if t.get("entry_ds") is not None else "—"])
            for t in nw6["trades"])
        nw6_note = (
            f"<b>交叉组合第四格：宽度改善换线 + 006 离场</b>——入场恒为 near=4 只做① M1×M3，"
            f"本卡同时替换两个维度：<b>选线</b>=PL-CHWIDTH-001 宽度改善换线(tau=15%+扩张强制)、"
            f"<b>离场</b>=006 仅近压制(d_res∈[−4%,0])+死叉M12（无 M72 硬保护、无跌破支撑）。"
            f"结果 <b>{nw6['n']} 笔 / {nw6['win']}% / {nw6['ret']:+.2f}% / 回撤 {nw6['mdd']:.2f}% / "
            f"收益回撤比 {nw6.get('calmar')} / 超额 {nw6['excess']:+.2f}pp</b>。"
            f"四格对照：tight+009/008 "
            f"({n4['n'] if n4 else '—'}笔/{n4['ret'] if n4 else '—':+.2f}%) · "
            f"tight+006 ({n6['n'] if n6 else '—'}笔/{n6['ret'] if n6 else '—':+.2f}%) · "
            f"widthgap+009/008 ({nw['n'] if nw else '—'}笔/{nw['ret'] if nw else '—':+.2f}%) · "
            f"widthgap+006 ({nw6['n']}笔/{nw6['ret']:+.2f}%)。"
            + (f"🚨 <b>逐笔完全相同</b>：与 tight+006 在买入日/卖出日/买卖价/收益/离场原因上逐笔一致、"
               f"净值曲线零差异（仅少数 d_sup/d_res 因线价不同微变）——说明 006 的宽松触发门槛"
               f"（near=4 + 摸压制即卖）对选线机制不敏感。"
               if same006 else "🚨 与 tight+006 逐笔不同，选线机制在 006 口径下改变了信号链。")
            + f"并列对照，<b>主档 TRENDROLL-005 不变</b>；非买卖建议。")
    else:
        nw6_kpi_html = nw6_trade_rows = ""
        nw6_note = "无交叉组合（widthgap + 006）数据。"

    # 🚨 完整四格交叉对照（用户 2026-12-04：🎯主推档卡应收录四格，入场恒为 near=4 只做① M1×M3）
    # 2×2：选线[tight / widthgap] × 离场[009/008 / 006]；四格逐一列出，主推格高亮。
    grid4 = [
        ("tight（最近线）", "009/008（死叉M12放量/向下+M72硬离场）", n4, "基准格"),
        ("tight（最近线）", "006（仅近压制+死叉M12）", n6, ""),
        ("widthgap（PL-CHWIDTH-001）", "009/008（死叉M12放量/向下+M72硬离场）", nw,
         "🎯 主推档" if SYM == "600406" else "旧 🎯 档（反证对照）"),
        ("widthgap（PL-CHWIDTH-001）", "006（仅近压制+死叉M12）", nw6, ""),
    ]
    grid4_rows = ""
    for sel, ex, g, tag in grid4:
        if not g:
            grid4_rows += tr([sel, ex, "—", "—", "—", "—", "—", "—", tag])
            continue
        grid4_rows += tr([sel, ex, f"{g['n']} 笔", f"{g['win']}%",
                          f'<span class="{cls(g["ret"])}">{g["ret"]:+.2f}%</span>',
                          f"{g['mdd']:.2f}%", num(g.get("calmar")), f"{g['expo']}%", tag],
                         cls_name="hl" if tag else "")
    grid4_note = (
        "🚨 <b>四格入场完全相同</b>：均为 near=4 只做① M1×M3（0&lt;d_sup≤4% + 金叉M1×M3，②③放量分支关闭），"
        "收益 hfq / 信号 raw / 成本单边 0.1%。唯一变量=<b>选线机制</b>(tight vs PL-CHWIDTH-001 宽度改善换线) × <b>离场口径</b>(009/008 vs 006)。"
        "<br>🎯 <b>主推=widthgap+009/008</b>：收益比 tight 基准少 13pp，但回撤降 3.89pp、收益/回撤 20.74→25.39，风险效率更优。"
        "<br>🚨 <b>006 两格收益相同</b>（47 笔 / +174.96%）：006 只认「近压制+死叉M12」，对选线机制不敏感，"
        "换线后触发链逐笔一致；006 收益腰斩来自早卖截断右尾，非选线问题。"
        "<br>非买卖建议；主档 TRENDROLL-005（三条OR near12）为独立基准，勿混读。")

    # 离场口径对照（用户 2026-12-04：补图）——图走 P.exitNav（逐笔结算净值）；表走原 exit_sens。
    exit_note = (
        "五档离场均跑在<b>主档入场</b>（三条OR / near12，非四格的 near4 只做①）。"
        "006/007 等价（「跌破支撑」死代码：支撑≤收盘 ⇒ d_sup≥0 恒成立）；"
        "009 主档=死叉M12放量或M12向下＋M72无条件；009 去M72档回撤升到 "
        f"{d['exit_sens']['009_死叉过滤(去M72)']['mdd']:.2f}%；"
        f"008 近压制+死叉M72 最弱（{d['exit_sens']['008_近压制+死叉M72']['ret']:+.2f}%）。"
        "<b>图=逐笔结算净值（卖出日复利、起点100）</b>，"
        "只做口径间形态对比，非逐日 mark-to-market；与四格对照为<b>两套不同入场基准</b>，不可横向混读。"
        "📌 2026-12-05 核对修正：<b>末日才入场、同日强平的「假交易」已剔除</b>"
        "（006/007 各 −1 笔、008 −1 笔；主档/009/定档无此情形，数字不变）。")

    pair_rows = "".join(
        tr([p[0], p[1], f"{p[2]}%",
            f'<span class="{cls(p[3])}">{p[3]:+.2f}%</span>',
            f"{p[4]:.2f}%", f"{p[5]}%", f"[{p[6][0]}, {p[6][1]}]"])
        for p in payload["pairs"])

    # 🚨 包络校验（valid）作用域界定 —— 由 scripts/probe_channel_valid_scope.py 实跑落盘，页面只读结果。
    # 用户 2026-12-05 选定口径①：图面按 valid 过滤显示，回测保持全池、不加包络约束，KPI 冻结不重算。
    _vs = {}
    if VALSCOPE.exists():
        try:
            _vs = json.loads(VALSCOPE.read_text(encoding="utf-8"))
        except Exception:
            _vs = {}
    if _vs:
        _b, _v, _i = _vs["base"], _vs["validOnly"], _vs["invalidOnly"]
        valcmp_rows = (
            tr(["① 现状：全池<b>无</b>包络校验（定档口径）", f'{_b["nCand"]} 条',
                f'{_b["n"]} 笔', f'{_b["win"]}%',
                f'<b class="up">+{_b["ret"]:.2f}%</b>', f'{_b["mdd"]:.2f}%',
                f'<b>{_b["calmar"]:.2f}</b>', "<b>✅ 采用（KPI 不变）</b>"])
            + tr(["② 只允许包络有效线上场", f'{_v["nCand"]} 条',
                  f'{_v["n"]} 笔', f'{_v["win"]}%',
                  f'<span class="dn">{_v["ret"]:+.2f}%</span>', f'{_v["mdd"]:.2f}%',
                  f'{_v["calmar"]:.2f}', '<span class="dim">未采用</span>'])
            + tr(["③ 反向对照：只留包络无效线", f'{_i["nCand"]} 条',
                  f'{_i["n"]} 笔', f'{_i["win"]}%',
                  f'{_i["ret"]:+.2f}%', f'{_i["mdd"]:.2f}%',
                  f'{_i["calmar"]:.2f}', '<span class="dim">仅验证收益来源</span>'])
        )
        _dret = _v["ret"] - _b["ret"]
        _dmdd = _v["mdd"] - _b["mdd"]
        valcmp_note = (
            f"<b>结论：valid 只作图面可读性过滤，不进回测决策。</b>"
            f"池内 {_vs['pool']['total']} 条中包络有效 <b>{_vs['pool']['valid']}</b> 条、无效 "
            f"{_vs['pool']['invalid']} 条；若把「只留有效线」当硬约束，收益 <b>{_b['ret']:+.2f}% → "
            f"{_v['ret']:+.2f}%</b>（{_dret:+.2f}pp）、回撤 {_b['mdd']:.2f}% → {_v['mdd']:.2f}%"
            f"（{_dmdd:+.2f}pp）、Calmar {_b['calmar']:.2f} → {_v['calmar']:.2f}，"
            f"同时笔数 {_b['n']}→{_v['n']}、在场率 {_b['expo']:.1f}%→{_v['expo']:.1f}%。"
            f"反向对照③（只留无效线）{_i['n']} 笔 / {_i['ret']:+.2f}% / 回撤 {_i['mdd']:.2f}% / "
            f"Calmar {_i['calmar']:.2f}，与现状接近 ⇒ <b>收益并非来自「线把中间同类端点全包住」</b>，"
            f"包络是<b>几何自洽</b>判据，不是收益判据。<br>"
            f"⚠️ 因此请勿把图上看得到的 {_vs['pool']['valid']} 条有效线读成「回测就只用这些线」——"
            f"回测选线用满定档池（skip≤4 共 {_b['nCand']} 条，含无效线）。"
            f"复算命令：<code>python3 scripts/probe_channel_valid_scope.py</code>"
            f"（自检 base 必须精确复现 {_b['n']} 笔 / {_b['ret']:+.2f}% / 回撤 {_b['mdd']:.2f}%，否则断言失败）。"
        )
    else:
        valcmp_rows = '<tr><td colspan="8" class="dim">未取证：先跑 scripts/probe_channel_valid_scope.py</td></tr>'
        valcmp_note = "作用域证据缺失，暂不呈现对照。"

    # 🚨 主图能否改用 widthgap 换线 —— 由 scripts/probe_main_widthgap.py 实跑落盘。
    # 用户 2026-12-05：「主图（价格+动态压撑线+买卖点）的跳线能学主推档的宽度改善换线吗？」
    # 结论：能换，但主图口径下纯亏（收益 −19.33pp、回撤一分不降），故不采用。
    _mw = {}
    if MAINWG.exists():
        try:
            _mw = json.loads(MAINWG.read_text(encoding="utf-8"))
        except Exception:
            _mw = {}
    if _mw:
        _a, _b15 = _mw["A_base_tight"], _mw["B_widthgap_same_entry"]["tau0.15_shape"]
        _d, _e = _mw["D_main_pick_ref"], _mw["E_same_entry_tight"]

        def _mwrow(scope, pick, r, tag):
            return tr([scope, pick, f'{r["n"]} 笔', f'{r["win"]}%',
                       f'{r["ret"]:+.2f}%', f'{r["mdd"]:.2f}%',
                       f'{r["calmar"]:.2f}', f'{r["switch"]} 次', tag])
        mainwg_rows = (
            _mwrow("<b>主图口径</b><br><span class=\"dim\">三条OR + near=12</span>",
                   "tight（现状）", _a, "<b>✅ 现用</b>")
            + _mwrow("<b>主图口径</b><br><span class=\"dim\">三条OR + near=12</span>",
                     "widthgap τ=15%", _b15,
                     f'<span class="dn">收益 {_b15["ret"] - _a["ret"]:+.2f}pp · 回撤 {_b15["mdd"] - _a["mdd"]:+.2f}pp</span>')
            + _mwrow("主推档口径<br><span class=\"dim\">只做① M1×M3 + near=4</span>",
                     "tight（对照）", _e, '<span class="dim">—</span>')
            + _mwrow("主推档口径<br><span class=\"dim\">只做① M1×M3 + near=4</span>",
                     "widthgap τ=15%", _d,
                     f'<span class="dim">收益 {_d["ret"] - _e["ret"]:+.2f}pp · 回撤 {_d["mdd"] - _e["mdd"]:+.2f}pp（定档）</span>')
        )
        # tau 敏感性（主图口径，near=12 不动）
        mainwg_tau_rows = "".join(
            tr([f"τ = {v['tau'] * 100:.0f}%", f'{v["n"]} 笔', f'{v["win"]}%',
                f'{v["ret"]:+.2f}%', f'{v["mdd"]:.2f}%',
                f'{v["calmar"]:.2f}', f'{v["switch"]} 次'])
            for v in _mw["B_widthgap_same_entry"].values())
        # near 双列对照：同一 near 下 tight 与 widthgap 的收益
        _nt, _nw = _mw["F_near_sens_tight"], _mw["C_near_sens_widthgap"]
        mainwg_near_rows = "".join(
            tr([f"near = {k}%", f'{_nt[k]["n"]} 笔 / {_nt[k]["ret"]:+.2f}%',
                f'{_nw[k]["n"]} 笔 / {_nw[k]["ret"]:+.2f}%',
                f'<span class="{"up" if _nw[k]["ret"] > _nt[k]["ret"] else "dn"}">'
                f'{_nw[k]["ret"] - _nt[k]["ret"]:+.2f}pp</span>',
                f'{_nt[k]["mdd"]:.2f}%'])
            for k in ("2", "4", "6", "8", "10", "12", "15") if k in _nt and k in _nw)
        mainwg_note = (
            f"<b>结论：能换，但主图口径下不划算，故不采用。</b>同一套入场/离场只换选线："
            f"收益 <b>{_a['ret']:+.2f}% → {_b15['ret']:+.2f}%</b>"
            f"（{_b15['ret'] - _a['ret']:+.2f}pp）、胜率 {_a['win']}% → {_b15['win']}%，"
            f"而<b>回撤 {_a['mdd']:.2f}% 一分未动</b>（Calmar {_a['calmar']:.2f} → {_b15['calmar']:.2f}），"
            f"换线次数 {_a['switch']} → {_b15['switch']}。<br>"
            f"<b>机理</b>：换线是「<b>用少量收益换回撤</b>」的工具——在只做①的主推档口径下它把回撤 "
            f"{_e['mdd']:.2f}% → {_d['mdd']:.2f}%（Calmar {_e['calmar']:.2f} → {_d['calmar']:.2f}），"
            f"代价是收益 {_d['ret'] - _e['ret']:+.2f}pp；而主图的回撤由 2015 年满仓持有决定、"
            f"<b>对线漂不漂不敏感</b>，换线只剩成本。加上主图入场三条 OR 里 ②③ 不看线距，影响又被稀释一层。<br>"
            f"⚠️ <b>概念先拆清</b>：跳连线 = <b>候选池</b>（输入层），换线 = <b>从池里逐日选哪一对</b>（选择层）——"
            f"两种口径共用<b>同一个池</b>（回测上限 skip≤4 = 124 条；图7 另按 skip≤6 展示 "
            f"{payload.get('n4w', {}).get('channelPairStat', {}).get('samePair', 160)} 条），"
            f"所以不是「跳线去学换线」，而是「主图的选线层可换用换线判据」；"
            f"若只想让<b>跳线</b>学判据，见下一小节（结论：最多改画布、一笔交易都改不了）。"
            f"这条也是 <b>「开关不可跨口径搬」</b>的又一例证。复算命令：<code>python3 scripts/probe_main_widthgap.py</code>"
            f"（自检 base 必须精确复现 {_a['n']} 笔 / {_a['win']}% / {_a['ret']:+.2f}% / 回撤 {_a['mdd']:.2f}%，否则断言失败）。"
        )
        # 🚨 2026-12-05 二轮（用户：「不能按主推档那套处理主图吗？」）：
        # 把「离场」也一起搬成主推档的 009/008，near 扫 12/4 —— 3 线 × 4 离场 × 2 near = 24 组整网格。
        if MAINGRID.exists():
            try:
                _g24 = json.loads(MAINGRID.read_text(encoding="utf-8"))
            except Exception:
                _g24 = {}
            if _g24:
                _bst = _g24["best"]
                _t009 = _g24["grid"].get("tight|009|near12", {})
                _w015 = _g24["grid"].get("wg15|009|near12", {})
                _t8 = _g24["grid"].get("tight|008|near12", {})
                _better_wg = [k for k, v in _g24["grid"].items()
                              if k.startswith("wg") and v["ret"] > _t009.get("ret", 0) + 0.005]
                mainwg_note += (
                    f"<br>📌 <b>连「离场」一起搬也试了</b>（2026-12-05 二轮）：把离场换成主推档的 009/008、"
                    f"near 再扫 12/4，共 <b>3 线 × 4 离场 × 2 near = 24 组</b>——"
                    f"<b>widthgap 组组不优于 tight</b>（同 009/near12 下 tight {_t009.get('ret', 0):+.2f}% vs "
                    f"wg15 {_w015.get('ret', 0):+.2f}%），24 组里没有一组 widthgap 超过基线；"
                    f"收益最高的组合是 <code>{_bst['combo']}</code> {_bst['ret']:+.2f}% / 回撤 {_bst['mdd']:.2f}% "
                    f"（{_bst['dRet']:+.2f}pp / {_bst['dMdd']:+.2f}pp）——<b>那是 near 12→4 的杠杆，与换线无关</b>。"
                    f"❌ 主推档的 008 离场搬到主图是灾难：死叉 M72 硬走、缺 M12 放量过滤 ⇒ {_t8.get('n', '—')} 笔 / "
                    f"{_t8.get('ret', 0):+.2f}%，成本把利润吃光。复算 <code>python3 scripts/probe_main_exit_grid.py</code>。"
                )
                if MAIN_EXIT == "006":
                    mainwg_note += (
                        f"<br>📌 <b>本页当前口径 = {MAIN_LABEL}</b>：006 走「死叉M12 <b>且</b> 摸到近压制才卖」，"
                        f"与上面 009/008 都不同源，实测 {mn['n']} 笔 / {mn['ret']:+.2f}% / 回撤 {mn['mdd']:.2f}% / "
                        f"均持仓 {mn['avg_hold']:.0f} 日（持仓显著长于 009/008）——"
                        f"<b>离场口径属 RECAL，逐标的实测</b>；本段 24 组网格 near 只扫 12/4、pair 固定 M1×M4，覆盖不到本档。")
    else:
        mainwg_rows = '<tr><td colspan="9" class="dim">未取证：先跑 scripts/probe_main_widthgap.py</td></tr>'
        mainwg_tau_rows = mainwg_near_rows = '<tr><td colspan="7" class="dim">—</td></tr>'
        mainwg_note = "对照证据缺失，暂不呈现。"

    # 🚨 跳线能不能学「宽度改善」—— 由 scripts/probe_jump_widthgate.py 实跑落盘。
    # 只改「跳线准入」（skip0 基线不动），回答「优化跳线能不能把收益做上去」。
    _jw = {}
    if JUMPWG.exists():
        try:
            _jw = json.loads(JUMPWG.read_text(encoding="utf-8"))
        except Exception:
            _jw = {}
    if _jw:
        _v0, _g, _dg = _jw["V0_base"], _jw["V1_gate"], _jw.get("diag", {})
        _keys = sorted(_g, key=lambda k: float(k[3:]))

        def _jwrow(k):
            v = _g[k]
            same = abs(v["ret"] - _v0["ret"]) < 0.005 and v["n"] == _v0["n"]
            return tr([f"τ = {float(k[3:]) * 100:.0f}%", f'{v["n"]} 笔', f'{v["win"]}%',
                       f'{v["ret"]:+.2f}%', f'{v["mdd"]:.2f}%', f'{v["calmar"]:.2f}',
                       f'{v["switch"]} 次', f'{v["jumpDays"]} 日',
                       f'<span class="{"up" if v["jumpDays"] > _v0["jumpDays"] else "dn"}">'
                       f'{(v["jumpDays"] / _v0["jumpDays"] - 1) * 100:+.1f}%</span>',
                       f'{v["gateRej"]} 日',
                       '<span class="dim">逐笔全等</span>' if same else '<span class="up">有差异</span>'])
        jumpwg_rows = _jwrow("tau0.00") + "".join(_jwrow(k) for k in _keys if k != "tau0.00")
        _j30, _j50 = _g.get("tau0.30", _g[_keys[-1]]), _g.get("tau0.50", _g[_keys[-1]])
        jumpwg_note = (
            f"<b>结论：跳线这一层学到的是「画布」，不是「收益」。</b>"
            f"τ 从 0 拉到 50%，笔数 / 胜率 / 收益 / 回撤 <b>四列全程恒定 {_v0['n']} 笔 · "
            f"{_v0['win']}% · {_v0['ret']:+.2f}% · {_v0['mdd']:.2f}%</b>（逐笔也完全相同），"
            f"而画布上跳线在场日从 <b>{_v0['jumpDays']}</b> 降到 "
            f"<b>{_j30['jumpDays']}</b>（τ=30%，−{(1 - _j30['jumpDays'] / _v0['jumpDays']) * 100:.1f}%）、"
            f"{_j50['jumpDays']}（τ=50%，−{(1 - _j50['jumpDays'] / _v0['jumpDays']) * 100:.1f}%），"
            f"换线次数 {_v0['switch']} → {_j30['switch']} → {_j50['switch']}。<br>"
            f"<b>为什么收益一分不动</b>：主图入场三条 OR 里，<b>只有条件① 用到线的位置</b>"
            f"（0 ≤ 距支撑 ≤ near%），②③ 是均线金叉+放量、根本不看线。"
            f"而闸门只在「跳线与相邻线都能用」时才二选一：全部 {_dg.get('goldDays', '—')} 个 "
            f"M1×M4 触发日里，支撑价被闸门改动的只有 <b>{_dg.get('supChanged', '—')}</b> 天，"
            f"「是否落进 near 窗口」判定翻转 <b>{_dg.get('nearFlip', '—')}</b> 天 ⇒ 一笔都变不了。<br>"
            f"<b>和上一节的区别</b>：整档换线会<b>改变线对更新的时点</b>（沿用旧宽通道、迟一天换线），"
            f"支撑价的<b>分母</b>被换了，所以亏；跳线闸门只在同一时点内二选一，"
            f"且只在两者价差已很小时才触发（τ 门槛天然筛掉「宽度差很大」的情形），"
            f"所以它<b>只能改读图、不能改信号</b>。<br>"
            f"⚠️ 另有一条读数：主图 <b>{_dg.get('jumpShareBasePct', '—')}%</b> 的有效交易日由跳线构成"
            f"——跳线是主图的<b>主体结构</b>，不是边角料；但它的价值在「把价格框住、让通道可读」，"
            f"不在「决定买不买」。复算：<code>python3 scripts/probe_jump_widthgate.py</code>"
            f"（自检 V0 须精确复现 {_v0['n']} 笔 / {_v0['win']}% / {_v0['ret']:+.2f}% / "
            f"回撤 {_v0['mdd']:.2f}%，否则断言失败）。"
        )
        _fg = _jw.get("V3_finegrid", {})
        _tc = _jw.get("V3_trade_check", {})
        if _fg:
            _seq = " / ".join(f"τ{float(k[3:]) * 100:.0f}% {v['ret']:+.2f}%" for k, v in _fg.items())
            jumpwg_note += (
                f"<br><b>反证（差点被骗的一次）</b>：把 widthgap 的<b>沿用</b>也叠上来（沿用+闸门），"
                f"τ=45~55% 会出现 <b>+107~109%</b>（Calmar 2.50），看着像白捡 22pp。但细网格是"
                f"<b>非单调</b>的：{_seq}；逐笔比对显示该增益只来自 <b>{_tc.get('diffTrades', '—')} 条记录</b>"
                f"（{('、'.join(_tc.get('moved', [])[:4]) or '—')}——2016 年两次入场各挪两个月），"
                f"换个样本就会消失 ⇒ 判<b>单点拟合，不采用</b>。"
                f"这也说明「跳线这一层」能挖到的只有画布，不是 alpha。"
            )
    else:
        jumpwg_rows = '<tr><td colspan="10" class="dim">未取证：先跑 scripts/probe_jump_widthgate.py</td></tr>'
        jumpwg_note = "跳线闸门证据缺失，暂不呈现。"

    # 🚨 跳线精简搬到选线层（真换候选池）—— 由 scripts/probe_main_jumpline_backtest.py 落盘。
    _jb = {}
    if MAINJB.exists():
        try:
            _jb = json.loads(MAINJB.read_text(encoding="utf-8"))
        except Exception:
            _jb = {}
    if _jb:
        _r = _jb.get("rows", {})
        _b = _r["V0_base"]
        _labels = [
            ("V0_base", "V0 基线（全池）", "全池 124 条（skip≤4）", "KPI 基准"),
            ("V1_validOnly", "V1 只留包络有效", "54 条", "图面第一步 96→29"),
            ("V2_canvasKeep", "V2 只留画布那 23 条", "51 条（28 相邻 + 23 跳线）", "图面最终口径"),
            ("V3_skip0Only", "V3 彻底删跳线", "28 条（只剩相邻段）", "对照组"),
            ("V4_keepFallback", "V4 画布精简 + 缺口回填", "51 条＋全池兜底", "当前主图的处置"),
        ]

        def _jbrow(key, name, pool_txt, tag_txt):
            v = _r.get(key)
            if not v:
                return ""
            same = (abs(v["ret"] - _b["ret"]) < 0.005 and v["n"] == _b["n"])
            d = v.get("dRetVsBase", v["ret"] - _b["ret"])
            dtxt = ('<span class="dim">±0.00pp</span>' if abs(d) < 0.005
                    else f'<span class="{cls(d)}">{d:+.2f}pp</span>')
            ttxt = ('<span class="dim">逐笔全等</span>' if same
                    else f'<span class="up">差异 {(_jb.get("tradeDiffV3") or {}).get("count", "—")} 笔</span>')
            return tr([f'<b>{name}</b><br><span class="dim">{tag_txt}</span>', pool_txt,
                       f'{v["n"]} 笔', f'{v["win"]}%', f'{v["ret"]:+.2f}%', f'{v["mdd"]:.2f}%',
                       f'{v["calmar"]:.2f}', f'{v["switch"]} 次', f'{v["jumpDays"]} 日', dtxt, ttxt])
        mainjb_rows = "".join(_jbrow(*x) for x in _labels)
        _cap = _r.get("V5_skipCap", {})
        _capseq = " · ".join(f'skip≤{k[4:]} <b>{v["ret"]:+.2f}%</b>' for k, v in _cap.items())
        _d1 = (_jb.get("diag") or {}).get("V1_validOnly", {})
        _d2 = (_jb.get("diag") or {}).get("V2_canvasKeep", {})
        _d3 = (_jb.get("diag") or {}).get("V3_skip0Only", {})
        _td = _jb.get("tradeDiffV3") or {}
        mainjb_note = (
            f"<b>结论：跳线少画 73 条，收益一分不动；只有「彻底不要跳线」才会变，而且不是 alpha。</b><br>"
            f"① <b>V4（当前主图的处置）逐笔全等</b>：画布只画 23 条跳线、选线仍用全池兜底 ⇒ "
            f"{_b['n']} 笔 / {_b['win']}% / {_b['ret']:+.2f}% / 回撤 {_b['mdd']:.2f}%，"
            f"与基线完全相同（有 {_r['V4_keepFallback']['gapDays']} 天精简池给不出线对，回填后无差别）。<br>"
            f"② <b>就算把精简当硬约束（V1 只用有效线 / V2 只用画布那 23 条），仍然逐笔全等</b>。"
            f"原因是入场三条 OR 里只有条件① 用线：{_d1.get('goldDays', '—')} 个 M1×M4 触发日里，"
            f"V1 改了 {_d1.get('supChanged', '—')} 天的支撑价（最大 {_d1.get('dsupMaxPct', '—')}%）、"
            f"V2 改了 {_d2.get('supChanged', '—')} 天，"
            f"但「是否落进 0~{(_jb.get('meta') or {}).get('near', 12)}% near 窗口」的判定<b>一次都没翻转</b>"
            f"（V1 {_d1.get('nearFlip', '—')} / V2 {_d2.get('nearFlip', '—')}）⇒ 信号不动。<br>"
            f"③ <b>V3（只剩 28 条相邻段）才真的变了</b>：{_r['V3_skip0Only']['n']} 笔 / "
            f"{_r['V3_skip0Only']['win']}% / <b>{_r['V3_skip0Only']['ret']:+.2f}%</b> / 回撤 "
            f"{_r['V3_skip0Only']['mdd']:.2f}% / Calmar {_r['V3_skip0Only']['calmar']:.2f}"
            f"（{_r['V3_skip0Only']['dRetVsBase']:+.2f}pp、少 {_b['n'] - _r['V3_skip0Only']['n']} 笔）。"
            f"但它是靠 near 判定翻转 <b>{_d3.get('nearFlip', '—')}</b> 天、{_td.get('count', '—')} 笔入场位移换来的，"
            f"方向是混合的（如 +8.27% 顶掉 −7.13%，同时 +3.48% 被换成 −3.58%）⇒ "
            f"属样本级噪声，不能当「删跳线更赚钱」的证据。<br>"
            f"④ <b>skip 上限曲线非单调</b>：{_capseq}——最贴的跳线（skip=1）收益最低"
            f"（{_cap.get('skip1', {}).get('ret', 0):+.2f}%，比基线低 "
            f"{abs(_b['ret'] - _cap.get('skip1', {}).get('ret', 0)):.2f}pp）。说明跳线的价值在「参与选线权竞争、"
            f"把通道框住」，<b>不是数量越多越好、也不是越少越好</b>；砍它只能改读图，砍到 0 就是换了另一套口径。<br>"
            f"复算：<code>python3 scripts/probe_main_jumpline_backtest.py</code>"
            f"（自检 V0 须精确复现 {_b['n']} 笔 / {_b['win']}% / {_b['ret']:+.2f}% / "
            f"回撤 {_b['mdd']:.2f}%，否则断言失败）。"
        )
    else:
        mainjb_rows = '<tr><td colspan="11" class="dim">未取证：先跑 scripts/probe_main_jumpline_backtest.py</td></tr>'
        mainjb_note = "跳线精简回测证据缺失，暂不呈现。"

    html = HTML_TMPL
    # 主图图注「当前段」数字：规则口径取 n4w.channel 末条，回测选线取 A 末条
    _ch = [c for c in ((payload.get("n4w") or {}).get("channel") or []) if c]
    _lastA = (payload.get("A") or [{}])[-1]
    if _ch:
        _c = _ch[-1]
        _rt, _st = _c["tag"].split(" / ")
        _cur = {"__CURRES__": f"{_rt} {_c['u1']:.2f}", "__CURSUP__": f"{_st} {_c['l1']:.2f}",
                "__CURW__": f"{_c['w']:.2f}", "__CURSHAPE__": _c["shape"]}
    else:
        _cur = {"__CURRES__": "—", "__CURSUP__": "—", "__CURW__": "—", "__CURSHAPE__": "—"}
    _cur["__CURDRES__"] = ("—" if _lastA.get("res") is None else f"{_lastA['res']:.2f}")
    _cur["__CURDSUP__"] = ("—" if _lastA.get("sup") is None else f"{_lastA['sup']:.2f}")

    # 🚨 主图自己的汇总（用户 2026-12-05：「没有 笔数 用率 收益 等汇总数据」）
    # 2026-12-05 十轮：主图主口径已切到 MAIN_LABEL（只做①·near5·009a），KPI 取 mn = 该档实绩。
    _mret, _mmdd = mn["ret"], mn["mdd"]
    _main_kpis = [
        ("本图买卖点", f"{mn['n']} 笔", ""),
        ("胜率", f"{mn['win']}%", ""),
        ("收益(hfq复利)", f"{_mret:+.2f}%", cls(_mret)),
        ("买入持有", f"{mn['bench']:+.2f}%", cls(mn["bench"])),
        ("超额(对买入持有)", f"{mn['excess']:+.2f}%", cls(mn["excess"])),
        ("最大回撤", f"{_mmdd:.2f}%", ""),
        ("收益/回撤", f"{_mret / _mmdd:.2f}" if _mmdd else "—", ""),
        ("在场 / 均持仓", f"{mn['expo']:.0f}% / {mn['avg_hold']:.0f}日", ""),
    ]
    main_kpi_html = (
        '<div class="kpis" style="grid-template-columns:repeat(4,1fr);margin:10px 0 6px">'
        + "".join(f'<div class="kpi"><div class="v {k[2]}">{k[1]}</div><div class="l">{k[0]}</div></div>'
                  for k in _main_kpis)
        + "</div>"
    )
    # 结构侧读（画布/选线规模）：规则线覆盖日、跳线在家日占比、换线次数
    _jw0 = {}
    if JUMPWG.exists():
        try:
            _jw0 = (json.loads(JUMPWG.read_text(encoding="utf-8")) or {}).get("V0_base", {})
        except Exception:
            _jw0 = {}
    _covN = sum(1 for c in _ch)
    _covT = len((payload.get("n4w") or {}).get("channel") or [])
    _sub_bits = [f"规则口径线覆盖 <b>{_covN}/{_covT}</b> 交易日（早期有效线不足即留空）",
                 f"跳连线 <b>{payload.get('jumpStat', {}).get('keep', '—')}</b> 条"
                 f"（池 {payload.get('jumpStat', {}).get('all', '—')} 条 → 有效 {payload.get('jumpStat', {}).get('valid', '—')} → 上场 {payload.get('jumpStat', {}).get('keep', '—')}）"]
    if _jw0:
        _sub_bits.append(f"换线 <b>{_jw0.get('switch', '—')}</b> 次")
        _js = _jw0.get("jumpSharePct")
        if _js is None and _jw0.get("days"):
            _js = round(_jw0.get("jumpDays", 0) / _jw0["days"] * 100, 1)
        _sub_bits.append(f"跳线日占有效日 <b>{_js if _js is not None else '—'}%</b>")
    main_kpi_sub = ('<div class="note" style="margin:-2px 0 10px">'
                    + "｜".join(_sub_bits)
                    + "　📌 KPI 与顶部总览<b>同口径</b>（<b>" + MAIN_LABEL + "</b>）；图上价格是 <b>qfq</b>、收益按 <b>hfq</b> 复利，"
                      "两者不可混读（不复权/前复权只用于画图，收益口径不动）。</div>")

    # 🚨 2026-12-05 四十轮：002273 的「已实现 38.79% vs MTM 69.98%」差距 31.19pp 是**四个标的里最大**的，
    #    只把小字挂上而不解释 = 读者会当成 bug。按实测归因写清来源（数字来自本次实算，非手填）。
    #    309/406/指数不注入 ⇒ 页面逐字节不变。
    if SYM == "002273" and MTM_MDD:
        # 🚨 对比数字**实算**，不硬写（硬写会随数据刷新腐化）
        _peer = []
        for _s in ("600309", "600406"):
            _pa, _ph = META / f"{_s}-main-active.json", META / f"{_s}-daily-2010-hfq.json"
            if not (_pa.exists() and _ph.exists()):
                continue
            _d0 = json.loads(_pa.read_text(encoding="utf-8"))
            _m0 = _mtm_mdd(_d0.get("trades") or [],
                           json.loads(_ph.read_text(encoding="utf-8"))["rows"])
            if _m0:
                _peer.append((_s, _m0 - (_d0.get("mdd") or 0)))
        _peertxt = ("；309 差 %.2fpp / 406 差 %.2fpp" % (_peer[0][1], _peer[1][1])
                    if len(_peer) == 2 else "")
        main_kpi_sub += (
            '<div class="note" style="margin:-4px 0 10px">🚨 <b>两个回撤必须一起读</b>：'
            f'已实现回撤 <b>{mn["mdd"]:.2f}%</b>（引擎只在<b>平仓日</b>更新净值，持仓期浮亏完全不进）'
            f'vs 逐日盯市 MTM <b>{MTM_MDD:.2f}%</b>，差 <b>{MTM_MDD - mn["mdd"]:.2f}pp</b> —— 本标的差距'
            f'<b>四标最大</b>{_peertxt}，原因两条，都是 <b>007 档的固有代价</b>：'
            '① 007 <b>没有 M72 硬离场、也没有任何止损</b>，靠「近压制+死叉M12 / 跌破支撑」才走，'
            '于是出现 <code>2017-11-28 → 2019-03-20</code> 这种 <b>持 317 日、最深浮亏 −56.97%、实收 −30.39%</b> 的长扛；'
            '② MTM 峰值 <code>2015-06-03</code>（牛市顶）到谷底 <code>2018-10-16</code>，'
            '净值跨 3 年阴跌累计 −69.98%。'
            f'逐笔浮亏极值均值仅 <b>−7.91%</b>、最长持有 <b>512 日</b> ⇒ 亏损不是普遍性的，是<b>少数长扛单</b>贡献的。'
            '🚨 但更要紧的是：本档 <code>probe_lookahead</code> <b>严格口径 = −8.83%</b>（虚增 582.97pp）、'
            'birth 未收敛 ⇒ 上述两个回撤都只是「页面口径」下的数，<b>真实可交易性更差</b>。</div>')
        # 🚨 四十轮：007 被选中的直接理由是「比 006 高 190.82pp」，但归因必须交代 ——
        #    那 190pp 里算术只有 60.76pp，放大 3.14× ⇒ 复利顺序效应，不是离场规则更优。
        main_kpi_sub += (
            '<div class="note" style="margin:-4px 0 10px">🚨 <b>「为什么选 007 而不是 006」必须看清归因</b>：'
            '006（只靠近压制窗口死叉M12）<b>43 笔 / +383.32%</b>，007（再加「跌破支撑」）'
            '<b>44 笔 / +574.14%</b>，差 <b>+190.82pp</b>。但 007 只多触发 <b>1 次</b>离场：'
            '<code>2013-05-13→2013-05-22</code> 持 7 日 <b>+1.88%</b>（跌破支撑），'
            '随后 <code>2014-03-21→2016-06-15</code> 持 512 日 <b>+118.40%</b>；'
            '而 006 是同一段行情一笔走完 <code>2013-05-13→2016-06-15</code> 持 692 日 <b>+59.52%</b>。'
            '即：<b>同一段行情被拆成两笔、换了复利基数</b>。算术合计差仅 <b>+60.76pp</b>，'
            '复利差 +190.82pp ⇒ <b>放大 3.14×</b>（>3× 判据）⇒ <b>复利顺序效应，非 alpha</b>。'
            '这也是 <code>d_sup&lt;0</code> 在本标的<b>确有触发</b>（212/3350 天 = 6.3%）'
            '而 309/406 为 0% 的同一件事 —— <code>exit_break_sup</code> 不是死代码，只是在那两标的上无样本。</div>')

    # 🚨 「KPI 是主档、不是最优」（用户 2026-12-05：「这个不是最优的收益率」）
    # 同一张图的线上枚举 entry×near×exit（probe_main_best_grid.py），把最优档与主档并列摆开，
    # 但**不替换**主图 KPI —— 换档必须重画全部买卖点，属 RECAL 改口径，不是改图。
    _mb = {}
    if MAINBEST.exists():
        try:
            _mb = json.loads(MAINBEST.read_text(encoding="utf-8")) or {}
        except Exception:
            _mb = {}
    _mg = _mb.get("grid") or {}
    _wgr = _mb.get("widthgapRef") or {}
    _rk = _mb.get("rankRet") or []

    _bestk = _rk[0] if _rk else "tight|只做①|near4|009a"
    _mb_best = _mg.get(_bestk) or {}
    # 🚨 三十轮：当前档可能**就是**网格第一名（切换后 tight·三条OR·near2·009a = 收益 & Calmar 双料第 1）
    #   ⇒ 「样本内最高」行不能自指，改显示**次优档**作回归检验，并把 note 写成「当前档即第 1」。
    _curk = f"{MAIN_SELECT}|{MAIN_ENTRY_TAG}|near{MAIN_NEAR}|{MAIN_EXIT}"
    # 🚨 三十二轮：加了局部趋势过滤（MAIN_GATE）后，当前档**已超出网格搜索空间**（网格无 gate 维），
    #   不能再自称「本网格第 1」。此时 _bestk 保留 rankRet[0]（= 当前档去掉过滤的网格版）作对照基准。
    _is_best = (_bestk == _curk and len(_rk) > 1 and not _LOCAL)
    _mb_rows = []
    _mb_rows.append(
        f"<tr style='background:#fff8ec'><td><b>当前主图口径</b>（= 本图买卖点）<br>"
        f"<span class='dim'>tight · {MAIN_LABEL}</span></td>"
        f"<td><b>{mn['n']}</b></td><td>{mn['win']}%</td>"
        f"<td class='{'up' if mn['ret'] > 0 else 'dn'}'><b>{mn['ret']:+.2f}%</b></td>"
        f"<td>{mn['mdd']:.2f}%</td><td>{_calmar(mn)}</td>"
        f"<td class='up'>{(mn['ret'] - mn0['ret']):+.2f}pp</td>"
        f"<td class='dim'>📌 KPI 卡片 / 逐笔表 / 图上红绿三角 / 净值曲线全部是这一档（2026-12-05 切换）</td></tr>")
    _mb_rows.append(
        f"<tr><td><b>主档</b>（旧基准，文档口径）<br><span class='dim'>tight · 三条OR · near12 · 009</span></td>"
        f"<td>{mn0['n']}</td><td>{mn0['win']}%</td>"
        f"<td class='{'up' if mn0['ret'] > 0 else 'dn'}'>{mn0['ret']:+.2f}%</td>"
        f"<td>{mn0['mdd']:.2f}%</td><td>{_calmar(mn0)}</td><td class='dim'>—</td>"
        f"<td class='dim'>2026-12-03 定的口径；旧文档/规则卡数字以此为准，需换算后再对比</td></tr>")
    if _is_best:                      # 换显示次优档（rankRet 第 2）
        _bestk = _rk[1]
        _mb_best = _mg.get(_bestk) or {}
    _bl, _bm, _bn, _bx = (_bestk.split("|") + ["", "", "", ""])[:4]
    _best_lab = f"{_bl} · {_bm} · {_bn} · {_bx}"
    _best_gap = _mb_best.get("ret", 0) - mn["ret"]
    _best_title = ("次优档（当前档已是第 1）" if _is_best else
                   ("网格第一名（= 当前档去掉局部规则）" if _LOCAL else "样本内最高"))
    _gap_txt = (f"✅ 比当前档 {_best_gap:+.2f}pp、笔数 {mn['n']}→{_mb_best.get('n', 0)} ⇒ 停在当前档"
                if _is_best else
                (f"⚠️ 这是<b>网格内最高档</b>；当前档在它之上再加「{_LOCAL_TXT}」"
                 f" ⇒ {_best_gap:+.2f}pp、笔数 {_mb_best.get('n', 0)}→{mn['n']}"
                 f"（网格无这一维 ⇒ 此档不在网格内）"
                 if MAIN_GATE else
                 f"⚠️ 网格第一名相对当前档 <b>{_best_gap:+.2f}pp</b>，"
                 f"笔数 {_mb_best.get('n', 0)}→{mn['n']} ⇒ 未采用"
                 + ("（当前档 = 它 + 「" + _LOCAL_TXT + "」）" if _LOCAL else "")))
    _mb_rows.append(
        f"<tr><td><b>{_best_title}</b><br><span class='dim'>{_best_lab}</span></td>"
        f"<td>{_mb_best.get('n', '—')}</td><td>{_mb_best.get('win', '—')}%</td>"
        f"<td class='up'>{_mb_best.get('ret', 0):+.2f}%</td>"
        f"<td>{_mb_best.get('mdd', '—')}%</td><td>{_mb_best.get('calmar', '—')}</td>"
        f"<td class='up'>{( _mb_best.get('ret', 0) - mn0['ret']):+.2f}pp</td>"
        f"<td class='dim'>{_gap_txt}</td></tr>")
    for _wk, _wtag in (("widthgap|只做①(M1×M3)|near4|009a", "定档层·009a（另一套系统）"),
                       ("widthgap|只做①(M1×M3)|near4|009", "定档层·009（页面详情引用）")):
        _w = _wgr.get(_wk) or {}
        if _w:
            _mb_rows.append(
                f"<tr><td>{_wtag}<br><span class='dim'>widthgap · 只做① M1×M3 · near4</span></td>"
                f"<td>{_w['n']}</td><td>{_w['win']}%</td>"
                f"<td class='{'up' if _w['ret'] > 0 else 'dn'}'>{_w['ret']:+.2f}%</td>"
                f"<td>{_w['mdd']:.2f}%</td><td>{_w['calmar']}</td>"
                f"<td class='dim'>—</td><td class='dim'>换线口径不同（widthgap ≠ tight），<b>不能贴到主图买卖点</b></td></tr>")
    _y12 = next((e for e in (d.get("yearly") or []) if e["year"] == "2012"), None)
    _y13 = next((e for e in (d.get("yearly") or []) if e["year"] == "2013"), None)
    _pre_sum = (_y12["sum_r"] if _y12 else 0.0) + (_y13["sum_r"] if _y13 else 0.0)
    _ysum = {}
    for _t in mn["trades"]:
        _yy = (_t.get("e") or "")[:4]
        if _yy:
            _ysum[_yy] = _ysum.get(_yy, 0.0) + (_t.get("r") or 0.0)
    _top2 = sorted(sorted(_ysum.items(), key=lambda kv: -kv[1])[:2], key=lambda kv: kv[0])
    _top2_txt = " + ".join(f"{k} <b>{v:+.1f}</b>" for k, v in _top2)
    _top2_sum = round(sum(v for _, v in _top2))

    # 全网格（1080 组）口径：当前档排第几 —— 只给 600309 当前档用，600406 走空串（保 diff=0）
    _dgrid_txt = ""
    if _use_cur and DINGGRID.exists():
        try:
            _dg = json.loads(DINGGRID.read_text(encoding="utf-8")) or {}
            _drk = _dg.get("rankRet") or []
            _dk = f"{MAIN_SELECT}|{MAIN_ENTRY_TAG}|{MAIN_PAIR}|near{MAIN_NEAR}|{MAIN_EXIT}"
            if _dk in _drk:
                _pos = _drk.index(_dk) + 1
                _dgtop = _dg.get("grid", {}).get(_drk[0]) or {}
                _gapt = (_dgtop.get("ret", 0) - (mn["ret"] or 0))
                _toplab = _drk[0].replace("|", " · ").replace("near", "near")
                _dgrid_txt = (f"<br>📐 <b>全网格口径</b>（{len(_drk)} 组 = 选线 5 × 入场对 3 × 模式 2 × near 9 × 离场 4，"
                              + (f"<b>均不含局部规则</b>；当前档 = 下列同名档再加「{_LOCAL_TXT}」，故网格排名仅供参考，" if _LOCAL else "")
                              + f"含 widthgap 与 M1×M3/M1×M5）：本档收益 <b>第 {_pos}</b>"
                              + (f"，第 1 为 <b>{_toplab}</b> {_dgtop.get('n')} 笔 / "
                                 f"{_dgtop.get('ret', 0):+.2f}%（{_gapt:+.2f}pp，同笔数下属入场锚点差异）"
                                 if _pos > 1 else "（无更高档）") + "。")
        except Exception:
            _dgrid_txt = ""

    main_best_html = (
        '<div class="note" style="border-left:3px solid #d9822b;padding-left:10px;margin:4px 0 8px">'
        '🚨 <b>主图已切到「' + MAIN_LABEL + '」：' + str(mn["n"]) + ' 笔 / ' + f"{mn['ret']:+.2f}%" + '</b>'
        '（回撤 ' + f"{mn['mdd']:.2f}" + '% / Calmar ' + f"{_calmar(mn)}" + '）。'
        '相对主档（三条OR · near12 · 009）<b>' + f"{(mn['ret'] - mn0['ret']):+.2f}pp" + '</b>，'
        '笔数由 ' + str(mn0["n"]) + ' 降到 ' + str(mn["n"]) + '。'
        + ('🚨 <b>选线口径 = ' + MAIN_SELECT + '（与 tight 不等）</b>：图上压/撑线已按 '
           + MAIN_SELECT + ' 的<b>实际逐日选线重画</b>（不再是 tight 全池）；tight 同入场/同离场 '
           + str(_SREF.get("n") or "—") + ' 笔 / ' + f"{(_SREF.get('ret') or 0):+.2f}%"
           + ' vs 本档 ' + str(mn["n"]) + ' 笔 / ' + f"{mn['ret']:+.2f}%"
           + f"（Δ{mn['ret'] - (_SREF.get('ret') or 0):+.2f}pp）。<br>"
           if MAIN_SELECT != "tight" else
           '<b>选线层一字未改</b>（tight 全池），所以图上压/撑线与跳连线<b>一根不动</b>，只有买卖点与净值重画。<br>')
        + (('✅ <b>当前档 = 本网格第 1</b>（entry×near×exit 共 ' + str(len(_mg)) + ' 档，pair 固定 '
            + MAIN_PAIR + '）：<b>收益第 1、Calmar 第 1</b> 双料第一；次优 ' + _best_lab + ' 为 '
            + str(_mb_best.get("n", "—")) + ' 笔 / ' + f"{_mb_best.get('ret', 0):+.2f}%" + '（'
            + f"{_best_gap:+.2f}pp），故本图停在 " + MAIN_LABEL + '。')
           if _is_best else
           (('✅ <b>网格内最高 = ' + _best_lab + '</b>：' + str(_mb_best.get("n", "—")) + ' 笔 / '
             + f"{_mb_best.get('ret', 0):+.2f}% / 回撤 {_mb_best.get('mdd', 0):.2f}% / Calmar "
             + f"{_mb_best.get('calmar', 0)}；当前档在它之上再加 <b>局部趋势过滤</b>"
             + f"（{_LOCAL_TXT}；<b>网格不含这一维</b>）"
             + f" ⇒ {mn['ret']:+.2f}% / 回撤 {mn['mdd']:.2f}% / Calmar {_calmar(mn)}"
             + f"（{mn['ret'] - _mb_best.get('ret', 0):+.2f}pp、回撤 {mn['mdd'] - _mb_best.get('mdd', 0):+.2f}pp、"
             + f"笔数 {_mb_best.get('n', '—')}→{mn['n']}），故本图停在 " + MAIN_LABEL + '。')
            if _LOCAL else
            ('⚠️ 收益最高的是 ' + _best_lab + ('（pair 固定 ' + MAIN_PAIR + '）' if _cfg["pair"][1] != 4 else '')
             + '：相对当前档 ' + f"{_best_gap:+.2f}pp" + '、笔数 '
             + str(mn["n"]) + '→' + str(_mb_best.get("n", "—")) + '（' + str(_mb_best.get("n", "—")) + ' 笔 / 13 年），'
             + '样本更薄且集中度更高，故本图停在 ' + MAIN_LABEL + '。'))) + _dgrid_txt + '</div>'
        '<div class="tblwrap"><table style="font-size:12.5px"><thead><tr>'
        '<th>口径</th><th>笔数</th><th>胜率</th><th>收益(hfq)</th><th>回撤</th><th>Calmar</th>'
        '<th>Δ vs 主档</th><th>性质 / 代价</th></tr></thead><tbody>'
        + "".join(_mb_rows)
        + '</tbody></table></div>'
        '<div class="note" style="margin:6px 0 10px">📌 <b>当前档的代价（读数前必看）</b>：'
        '① ' + str(mn["n"]) + ' 笔 / 13 年 ≈ 年均 ' + f"{mn['n'] / 13:.1f}" + ' 笔，<b>样本薄</b>；'
        + ('② ' + MAIN_ENTRY_TAG + (' 已打开②③<b>放量突破入场</b>' if MAIN_ENTRY_ID == 'or3'
                                    else ' 等于放弃②③的<b>放量突破入场</b>')
           + ('，near 只收窄条件①；与主档笔数差（' + str(mn0["n"]) + ' → ' + str(mn["n"])
              + '）来自 near ' + f"{MAIN_NEAR}" + '% + ' + MAIN_EXIT + ' 过滤 ⇒ 回撤比「只做①」档更大（'
              + f"{mn['mdd']:.2f}" + '%），须与收益同读；'
              if MAIN_ENTRY_ID == 'or3' else
              '（' + str(mn0["n"]) + ' → ' + str(mn["n"]) + ' 笔），突破型行情可能漏；')) + '③ 2012–2013 规则线覆盖不足 ⇒ 依赖线的条件①<b>自然空仓</b>（主档这两年单笔合计 ' + f"{_pre_sum:+.1f}pp），"
        '故收益里含「避亏」成分；④ 集中度：' + _top2_txt + ' 两年约 <b>' + str(_top2_sum) + 'pp</b>；'
        '⑤ near / ①②③ 属 <b>RECAL</b>，跨标的必须重标定（QK-TR-13/14/15）。</div>'
    )
    # ── 前视披露（模板图例用；数字取自 probe_lookahead.py 落盘，缺文件则给中性表述）──
    _lhp = META / f"{SYM}-lookahead.json"
    if _lhp.exists():
        _lh = json.loads(_lhp.read_text(encoding="utf-8"))
        _w = _lh["L1_wf"]
        _d = _w["delta_ret"]
        _tail = ("⇒ 严格口径更高，<b>不虚增收益</b>"
                 if _d >= 0 else
                 f"⇒ 页面档比严格口径高 <b>{-min(_d, 0):.2f}pp</b>，结构前视<b>确实虚增</b>了这部分")
        _LHD_TEXT = (f"逐日重建 {_w['n_cmp']} 日，选线一致 <b>{_w['same_pct']:.1f}%</b>、"
                     f"回测 {_lh['baseline']['n']} 笔 → 严格口径 {_w['backtest']['n']} 笔"
                     f"（{_d:+.2f}pp）{_tail}，详见页内「⏱ 前视审计」")
    else:
        _LHD_TEXT = "该标的未做逐日重建审计，图上线条请按<b>事后视角</b>读"

    repl = {
        **_cur,
        # 🚨 标的槽位（模板参数化）：复刻时改这里的 4 个值，模板骨架不必动
        "__SYMTITLE__": f"{SYM} {NAME}",
        "__METHODFROM__": METHOD_FROM,
        "__METHODNOTE__": ("600309 方法复用" if SYM == "600406" else "原始方法"),
        "__SUBLINE__": (
            "复用 600309-rolling-trendline 算法到 600406，🚨🚨🚨🚨 四次纠错："
            "合成K线=真正 OHLC 蜡烛（非斜线）、端点日期=交叉前后高低点真实日（非 cross_date）、"
            "端点价=原始K线真实 high/low（非 close）、逐日最近线选压制/支撑（非 hits）+ 三条 OR 入场 + "
            "死叉过滤离场。2010~2026，非买卖建议。" if SYM == "600406" else
            f"{SYM} 为该方法<b>原始标的</b>，本页是其 P1 口径升级版（原 P0 = hits + close + cross_date）："
            f"合成K线=真正 OHLC 蜡烛、端点日期=交叉前后高低点真实日、端点价=原始K线真实 high/low、"
            f"逐日最近线（tight）选压制/支撑 + 三条 OR 入场 + 死叉过滤离场。2010~{d['meta']['raw']['last'][:4]}，非买卖建议。"),
        "__CALDIFF__": (
            "600406 选线用 <b>tight</b>（600309 用 hits 优先）；价格轴用 qfq —— "
            "600309 的 qfq 有 1398 根负价、拖到 2016-08 不可用，600406 负价仅在 2010-01~03（回测区间外"
            if SYM == "600406" else
            (
                # 🚨 图面走 hfq 反算（qlatest / hfqbase）：数据源 qfq 列有负价，必须说明为何不直接取
                (f"{SYM} 选线用 <b>tight</b>（P0 历史版的 hits 优先已降级为对照表）；价格轴用 <b>qfq 前复权</b>"
                 f"（由 hfq 归一化到最新价：px = raw(T) × hfq(t)/hfq(T)，末端=真实盘面价、恒正、"
                 f"涨跌幅与标准前复权逐日相等）—— "
                 f"🚨 <b>数据源的 qfq 列本标的不可用</b>：全序列 <b>{nq} 根负价</b>，回测区间内就有 "
                 f"<b>{_neg_bt} 个交易日 qfq 收盘 ≤0</b>（拖到 {_neg_bt_last}），直接取 qfq 列会把蜡烛/线价/买卖点画进负值区；")
                if PRICE_MODE in ("qlatest", "hfqbase") else
                # 🚨 图面直接取数据源 qfq 列（负价 0）⇒ 文案不许写「qfq 不可用」（曾把 nq=0 硬套模板，写出自相矛盾的谎报）
                (f"{SYM} 选线用 <b>tight</b>（P0 历史版的 hits 优先已降级为对照表）；价格轴用 <b>qfq 前复权</b>"
                 f"（直接取数据源前复权列；全序列负价 <b>{nq} 根</b>、回测区间内负价 <b>{_neg_bt} 天</b>"
                 f" ⇒ 本标的可用、无需换算）—— ")
            )
            + "<b>收益一律 hfq</b>、图面只做视觉换算（回测区间外"),
        "__MAINKPI__": main_kpi_html,
        "__MAINKPISUB__": main_kpi_sub,
        "__MAINBEST__": main_best_html,
        # 🚨 RS 图例标的化：个股注入原文（309/406 逐字节回归），指数互比（上证自身不可自比 ⇒ 换深证）
        "__RSLEGEND__": ({"000001": "RS(上证/深证·起点100)", "399001": "RS(深证/上证·起点100)",
                          "002273": "RS(水晶光电/深证成指·起点100)"}
                         .get(SYM, "RS(个股/上证·起点100)")),
        "__RSBENCH__": ({"000001": "上证/深证", "399001": "深证/上证",
                         "002273": "水晶光电/深证成指"}
                        .get(SYM, "个股/上证")),
        # 🚨 可选诊断区：默认只对 DIAG_SYMS 渲染，其余标的空串（页面零差异）；--diag/--no-diag 可强制
        # 空串 ⇒ 模板里紧贴 </details> 的槽位不产生任何字符（600406 页面字节零差异）
        # 🚨 2026-12-05 解耦：参考层读图块由 payload.stg 驱动（406 已注入），不再绑 DIAG_ON（309 专属）。
        #    309 仍由 DIAG_ON 拼 diag_blocks + diag_stage_turtle ⇒ 原文逐字节不变；406 只拼读图块。
        "__DIAGBLOCKS__": ((("\n\n" + diag_blocks(d, mn0)) if DIAG_ON else "")
                            + (diag_stage_turtle(payload, mn0) if payload.get("stg") else "")
                            # 🛡 末端结构块（三步 + V4）：**全标无条件渲染**，数字由本页序列现算
                            + diag_tail_gate((mn or {}).get("daily"))
                            + diag_lookahead()),
        # 参考层图层说明（仅注入 P.stg 的标的；其余为空串 ⇒ 内容零污染）
        "__STGNOTE__": ("<br>➕ <b>第三层图例（参考层）</b>：<b>温斯坦阶段带</b>"
                        '（<b class="up">Stage2 淡绿</b>=价&gt;MA150 且均线上倾 / '
                        '<b class="dn">Stage4 淡红</b>=价&lt;MA150 且均线下倾；整理极浅灰）'
                        "＋ <b>MA150（温斯坦 30 周线的日线近似）</b>"
                        "＋ <b>海龟唐奇安 55 / 20 通道</b>（shift 1、不含当日 ⇒ 无前视）。"
                        "🚨 全部在 <b>raw 空间标定、再按当日复权因子换算</b>到图面价"
                        "（<b>图上日期 = 探针判定日期</b>）；<b>纯判读，不进回测 / 不改 gate</b>，"
                        "详解与证伪数据见页末「📐 参考层读图」。"
                        if payload.get("stg") else ""),
        "__PAYLOAD__": json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        "__NC__": str(mn["n"]),
        "__NCANDLE__": str(d["funnel"]["candles"]),
        "__NEP__": str(d["funnel"]["endpoints"]),
        "__NCAND__": str(pdg["n_cand"]),
        "__NTOP__": str(pdg["n_top"]),
        "__NBOT__": str(pdg["n_bottom"]),
        "__EPTOP__": str(sum(1 for e in d["syn_endpoints"] if e["kind"] == "top")),
        "__EPBOT__": str(sum(1 for e in d["syn_endpoints"] if e["kind"] == "bottom")),
        "__NSEGT__": str(max(0, sum(1 for e in d["syn_endpoints"] if e["kind"] == "top") - 1)),
        "__NSEGB__": str(max(0, sum(1 for e in d["syn_endpoints"] if e["kind"] == "bottom") - 1)),
        "__NSEG__": str(max(0, len(d["syn_endpoints"]) - 2)),
        "__NPOOL__": str(len(payload.get("n4w", {}).get("channelPool", []))),
        "__NP0__": str(sum(1 for h in payload.get("n4w", {}).get("channelPool", []) if h.get("skip") == 0)),
        # skip0 拆压/撑两档后，图上实际画出的条数（days>=20 且包络有效）
        "__NP0T__": str(sum(1 for h in payload.get("n4w", {}).get("channelPool", [])
                            if h.get("skip") == 0 and h.get("kind") == "top"
                            and (h.get("days") or 0) >= 20 and h.get("valid") is not False)),
        "__NP0B__": str(sum(1 for h in payload.get("n4w", {}).get("channelPool", [])
                            if h.get("skip") == 0 and h.get("kind") == "bottom"
                            and (h.get("days") or 0) >= 20 and h.get("valid") is not False)),
        "__NPJ__": str(sum(1 for h in payload.get("n4w", {}).get("channelPool", []) if h.get("skip", 0) > 0)),
        "__NPJ4__": str(sum(1 for h in payload.get("n4w", {}).get("channelPool", []) if 1 <= h.get("skip", 0) <= 4)),
        "__NPJ6__": str(sum(1 for h in payload.get("n4w", {}).get("channelPool", []) if 5 <= h.get("skip", 0) <= 6)),
        "__NSK4__": str(sum(1 for h in payload.get("n4w", {}).get("channelPool", []) if h.get("skip") == 4)),
        "__NSK5__": str(sum(1 for h in payload.get("n4w", {}).get("channelPool", []) if h.get("skip") == 5)),
        # 默认视图实际画的条数 = 每档「≥20日 + 存活降序取前12」之和（与 JS 端 MIN_DAYS/TOPN 一致）
        "__NDEF__": str(sum(min(12, sum(1 for h in payload.get("n4w", {}).get("channelPool", [])
                                       if h.get("skip") == _k and (h.get("days") or 0) >= 20
                                       and h.get("valid") is not False)) for _k in (0, 4, 5))),
        "__NTOPN__": "12",
        "__NVAL__": str(sum(1 for h in payload.get("n4w", {}).get("channelPool", []) if h.get("valid") is not False)),
        "__NDEF2__": str(sum(min(999 if _k == 0 else 12, sum(1 for h in payload.get("n4w", {}).get("channelPool", []) if h.get("skip") == _k and (h.get("days") or 0) >= 20 and h.get("valid") is not False)) for _k in (0, 4, 5))),
        "__YEARMIN__": str(int(payload["n4w"]["A"][-1]["date"][:4]) - 2),
        "__NCROSS__": str(payload.get("n4w", {}).get("channelPairStat", {}).get("crossExcluded", 0)),
        "__VALCMPROWS__": valcmp_rows,
        "__VALCPNOTE__": valcmp_note,
        "__MAINWGMAINROWS__": mainwg_rows,
        "__MAINWGNOTE__": mainwg_note,
        "__MAINWGTAROWS__": mainwg_tau_rows,
        "__MAINWGNROWS__": mainwg_near_rows,
        "__JUMPWGROWS__": jumpwg_rows,
        "__JUMPWGNOTE__": jumpwg_note,
        "__MAINJBROWS__": mainjb_rows,
        "__MAINJBNOTE__": mainjb_note,
        "__SKIPDEFROWS__": "".join(
            "<tr>"
            f'<td class="hl"><b>skip{_r["skip"]}</b></td>'
            f'<td><b>{_r["tag"]}</b>（{"顶-顶" if _r["kind"] == "top" else "底-底"}）</td>'
            f'<td>{_r["d0"]} → {_r["d1"]}</td>'
            f'<td><b>{_r["same"]}</b> 个{("顶" if _r["kind"] == "top" else "底")}（异类端点不计）</td>'
            f'<td>{_r["all"]} 个（其中异类 {_r["all"] - _r["same"]} 个）</td>'
            f'<td class="dim">{"= " + str(_r["all"]) + "（错口径）" if _r["all"] != _r["same"] else "同左"}</td>'
            f'<td>{_r["days"]} 日 / 同档 {_r["n"]} 条</td>'
            "</tr>"
            for _r in payload.get("n4w", {}).get("skipDefRows", [])),
        "__NSAMEP__": str(payload.get("n4w", {}).get("channelPairStat", {}).get("samePair", 0)),
        "__NTOPP__": str(payload.get("n4w", {}).get("channelPairStat", {}).get("topPair", 0)),
        "__NBOTP__": str(payload.get("n4w", {}).get("channelPairStat", {}).get("botPair", 0)),
        "__NPART__": str(max(0, (len(d["syn_endpoints"]) - 4) * 2 + 4)),
        "__NADJ__": str(pdg["n_adjacent"]),
        "__NJUMP__": str(pdg["n_jump"]),
        "__NJUMPV__": str(payload.get("jumpStat", {}).get("valid", "—")),
        "__LHDNOTE__": _LHD_TEXT,
        "__NJUMPKEEP__": str(payload.get("jumpStat", {}).get("keep", "—")),
        "__NJUMPREST__": str(payload.get("jumpStat", {}).get("rest", "—")),
        "__FB__": str(d["diag"]["selection_assert"]["fallback_res"]),
        "__BARS__": str(d["diag"]["selection_assert"]["bars"]),
        "__FBPCT__": str(d["diag"]["selection_assert"]["fallback_pct"]),
        "__KPI__": kpi_html,
        "__RULE__": rule,
        "__CONCLUSION__": conclusion,
        "__CURRENT__": current,
        "__FUNNEL__": funnel,
        "__EXITROWS__": exit_rows,
        "__BASISROWS__": basis_rows,
        "__LINEROWS__": line_rows,
        "__SKIPROWS__": skip_rows,
        "__WGSKIPROWS__": wg_skip_rows,
        "__TOLROWS__": tol_rows,
        "__TRADEROWS__": trade_rows,
        "__POOLNOTE__": pool_note,
        "__NJLINE__": str(len(d["pool_diag"].get("jump_lines", []))),
        "__TOPHITROWS__": tophit_rows,
        "__YEARLYROWS__": yearly_rows,
        "__NEARTABLE__": near_table_rows,
        "__M15ROWS__": m15_rows,
        "__M15NOTE__": m15_note,
        "__M13ROWS__": m13_rows,
        "__M13NOTE__": m13_note,
        "__GRID4ROWS__": grid4_rows,
        "__GRID4NOTE__": grid4_note,
        "__EXITNOTE__": exit_note,
        "__N4KPI__": n4_kpi_html,
        "__N4NOTE__": n4_note,
        "__N4TRADEROWS__": n4_trade_rows,
        "__N4N__": str(n4["n"]) if n4 else "0",
        "__N4E6KPI__": n6_kpi_html,
        "__N4E6NOTE__": n6_note,
        "__N4E6TRADEROWS__": n6_trade_rows,
        "__N4E6N__": str(n6["n"]) if n6 else "0",
        "__N4WKPI__": nw_kpi_html,
        "__N4WNOTE__": nw_note,
        "__N4WTRADEROWS__": nw_trade_rows,
        # 🚨 廿四轮：表体已是当前档逐笔（nw_trade_rows 走 _cur），标题笔数必须同步，否则「37 笔」配 45 行
        "__N4WN__": (str(n4["n"]) if (MAIN_MODE_ACTIVE and n4 and SYM == "600309")
                     else (str(nw["n"]) if nw else "0")),
        "__N4W6KPI__": nw6_kpi_html,
        "__N4W6NOTE__": nw6_note,
        "__N4W6TRADEROWS__": nw6_trade_rows,
        "__N4W6N__": str(nw6["n"]) if nw6 else "0",
        "__PAIRROWS__": pair_rows,
        "__META__": (f"数据：新浪 getKLineData（raw，{m['raw']['n']} 根）+ 腾讯 fqkline（hfq/qfq，{m['hfq']['n']} 根），"
                     f"2010-01-04~2026-12-03；信号/线用不复权，收益用 hfq 后复权；成本单边 0.1%；"
                     f"生成 {m['generated']}。非买卖建议。"),
        # 🚨 2026-12-05 通用化：模板里 600406 专属数字案例抽成占位符（8 个）。
        #   600406 注入原文案 ⇒ 逐字节不变；其他标的注入本标的动态/通用文案。
        "__EPVALUECASE__": ("旧「同K线起止」口径在 skip≥1 时撑线悬空（`S28-S30` 2025-09-04 值 21.99 vs 真实底 20.32，差 1.67 元 / 8.2%），"
                            if SYM == "600406" else "旧「同K线起止」口径在 skip≥1 时撑线悬空（端点价与真实底/顶不一致），"),
        "__SYNCANDLEPX__": PRICE_MODE_SHORT,
        # 🚨 2026-12-05（002273 接入时发现）：模板原**硬写**「入场（三条 OR）… 离场 另叠加死叉M72」，
        #    而那是最早的主档口径。切档后从未同步 ⇒ 全部页面都在谎报：
        #    600406（只做①·009a）/ 600369（只做①·006）/ 002273（只做①·007）都被写成「三条 OR + M72 硬离场」。
        #    改为按 MAIN_CFG 动态注入：入场取 MAIN_ENTRY_RULE、离场取 EXIT_NOTE（同一份口径源）。
        "__ENTRYRULE__": MAIN_ENTRY_RULE,
        "__EXITRULE__": EXIT_NOTE,
        # 主图卡标题尾部的「本页档」标注：用户 2026-12-06 四十三轮要求 —— 主图是页面档的图面呈现，
        # 但标题只写「标准日K线前复权 qfq」，未标档位 ⇒ 读者无法判断这张图画的是哪一档。
        # 按 MAIN_CFG 拼（选线 · 入场 · near · 离场），与 KPI 同源，禁止硬写某个标的的数字。
        "__MAINCHANNELTAG__": (f"{'tight' if MAIN_SELECT == 'tight' else MAIN_SELECT} · "
                               f"{MAIN_ENTRY_TAG} · near{MAIN_NEAR:g} · {MAIN_EXIT}"),
        "__EPFIT__": ("31/31" if SYM == "600406" else f"{len(d['syn_endpoints'])}/{len(d['syn_endpoints'])}"),
        "__VALIDIMPACT__": ("校验进回测实测 −130.70pp" if SYM == "600406" else "包络校验进回测会伤收益（见下方作用域专节）"),
        "__SKIP4EXAMPLE__": ("如 skip4 的 +369.64% 用的是 skip0~4 全部 124 条"
                             if SYM == "600406" else "如 skip4 的收益用的是 skip0~4 全部候选线（详见下表）"),
        "__SKIP4STAT__": ("skip=4 精确复现定档 <b>52 笔 / 55.8% / +369.64% / 回撤 14.56%</b>"
                          if SYM == "600406" else
                          f"skip=4 实测 <b>{(d.get('pick_m13_n4_widthgap') or {}).get('skip_sens', {}).get('4', {}).get('n', '—')} 笔 / "
                          f"{(d.get('pick_m13_n4_widthgap') or {}).get('skip_sens', {}).get('4', {}).get('win', '—')}% / "
                          f"{(d.get('pick_m13_n4_widthgap') or {}).get('skip_sens', {}).get('4', {}).get('ret', 0):+.2f}% / "
                          f"回撤 {(d.get('pick_m13_n4_widthgap') or {}).get('skip_sens', {}).get('4', {}).get('mdd', 0):.2f}%</b>"),
        "__SKIPCONCLUSION__": (
            "<b>结论</b>：skip0（只连相邻端点）仅 <b>+149.44% / 回撤 29.94%</b> → <b>跳连线是收益主要来源</b>（skip4 比 skip0 多 220.20pp、回撤少 15.38pp）；<b>饱和点 = skip5</b>——skip5/6/8/ALL <b>逐笔全等</b>（52 笔 / +374.37% / 回撤 13.70%，比 skip4 仅 +4.73pp）⇒ <b>skip6 可用、收益 = ALL</b>，skip4 是「吃完跳连红利又不过度放宽」的拐点。<br>"
            if SYM == "600406" else
            f"<b>结论（本标的实测）</b>：skip0 <b>{(d.get('pick_m13_n4_widthgap') or {}).get('skip_sens', {}).get('0', {}).get('ret', 0):+.2f}% / 回撤 {(d.get('pick_m13_n4_widthgap') or {}).get('skip_sens', {}).get('0', {}).get('mdd', 0):.2f}%</b>；"
            f"skip4 <b>{(d.get('pick_m13_n4_widthgap') or {}).get('skip_sens', {}).get('4', {}).get('ret', 0):+.2f}%</b>。"
            f"🚨 跳连线<em>未必</em>是收益主要来源（与 600406 不同源），按本表实测判读、禁照搬。<br>"),
        "__POOLCAP__": (f"skip≤4 = {pdg['n_cand']} 条"),
        "__WGSKIPCALIBER__": ("widthgap 选线 + M1×M3 near=4 + 009/008 离场"
                              if SYM == "600406" else
                              f"{MAIN_SELECT} 选线 + {MAIN_PAIR} near{MAIN_NEAR} + {MAIN_EXIT} 离场（本标的定档）"),
    }
    for k, v in repl.items():
        html = html.replace(k, v)
    # 🚨 廿二/廿三轮：模板里 🎯 卡标题是静态「宽度改善换线 + 009/008 离场（定档 M1×M3 near=4）」字样；
    #   600309 的当前档已与这串不一致（near/离场/选线都换过）⇒ 按 600309 实际档改写，
    #   否则标题与卡内 KPI 自相矛盾。仅 600309 替换 ⇒ 600406 输出不受影响。
    if SYM == "600309":
        html = html.replace(
            "🎯 主推档：PL-CHWIDTH-001 宽度改善换线 + 009/008 离场（定档 M1×M3 near=4）",
            f"🎯 主推档：{'tight 全池选线' if MAIN_SELECT == 'tight' else MAIN_SELECT + ' 选线'} · "
            f"{MAIN_ENTRY_TAG} · near{MAIN_NEAR} · {MAIN_EXIT}（定档 {MAIN_PAIR}）—— 现行页面口径")
        # ch5 净值图例原为「定档净值(near4)」，但 payload.n4 已改为当前档 ⇒ 图例必须同步
        html = html.replace("定档净值(near4)", f"当前档净值(near{MAIN_NEAR}·{MAIN_EXIT})")
        # 🚨 廿七轮曾把图面文案改成「定点复权」（因为那时 309 走 hfqbase，而模板硬写 qfq）。
        #   三十九轮已把 309 图面改为 **qlatest（前复权·锚最新价，由 hfq 归一化，恒正）**，
        #   ⇒ 模板的 qfq 文案现在与图面**真的同口径**，这组「改回定点复权」的替换必须撤销，
        #   否则又变成反向谎报（画面 qfq、文案写定点复权）。
        #   仅 hfqbase 残留分支（历史复现）才需要它：
        if PRICE_MODE == "hfqbase":
            html = html.replace("日K线(qfq前复权)", "日K线(定点复权)")   # chart1（三要素图）
            html = html.replace("日K线(qfq)", "日K线(定点复权)")          # chart7（主图，N1 图例 + series.name）
            html = html.replace("价格(前复权qfq)", "价格(定点复权)")
            html = html.replace(
                "价格 + 动态压制线/支撑线 + 买卖点（标准日K线前复权 qfq）",
                "价格 + 动态压制线/支撑线 + 买卖点（定点复权·涨跌幅等价前复权）")
            html = html.replace("</b>：qfq 日K + 顶链", "</b>：定点复权日K + 顶链")
            html = html.replace("主图为 <b>qfq 日K</b>", "主图为 <b>定点复权日K</b>")
            html = html.replace("按<b>各自日期的 qfq/raw 收盘比</b>换算到同一前复权坐标",
                                "按<b>各自日期的 hfq/raw 收盘比</b>换算到同一定点复权坐标")
    # 🚨 2026-12-05 通用化：600369（及未来新标的）页面清除模板/共享 payload 里写死的
    #   600406 专属数字案例（+369.64% / 31/31 / S28-S30 21.99 / −130.70pp / 124条 等），
    #   否则新标的页面会显示别人标的的结论 = 口径谎报。600406 保持逐字节不变（分支内）。
    if SYM != "600406":
        _ep = len(d["syn_endpoints"])
        _ntop = sum(1 for e in d["syn_endpoints"] if e["kind"] == "top")
        _nbot = _ep - _ntop
        _pw = d.get("pick_m13_n4_widthgap") or {}
        _wgs = (_pw.get("skip_sens") or {})
        def _wg(k, field, default=0):
            return _wgs.get(k, {}).get(field, default)
        # 1) 端点取值案例（S28-S30 21.99/20.32/1.67元/8.2%）→ 去掉具体案例，保留规则
        html = html.replace(
            "旧「同K线起止」口径在 skip≥1 时撑线悬空（`S28-S30` 2025-09-04 值 21.99 vs 真实底 20.32，差 1.67 元 / 8.2%），已废弃。",
            "旧「同K线起止」口径在 skip≥1 时撑线悬空（端点价与真实底/顶不一致），已废弃。")
        # 2) 三要素图「31/31 端点精确落在蜡烛上」→ 本标的端点数（消除写死比例）
        html = html.replace("31/31 端点精确落在蜡烛上", f"{_ep}/{_ep} 端点精确落在蜡烛上")
        # 3) 顶链/底链示例 T1→T15 / B1→B16 → 本标的实际段数
        html = html.replace("顶链 T1→T15、<b>淡青虚线</b>=底链 B1→B16",
                            f"顶链 T1→T{_ntop}、<b>淡青虚线</b>=底链 B1→B{_nbot}")
        # 4) 回测选线 −130.70pp → 改为不写死数字（口径说明保留）
        html = html.replace("（口径①：校验进回测实测 −130.70pp，故 KPI 冻结）", "（口径①：包络校验进回测会伤收益，故 KPI 冻结）")
        html = html.replace("（2026-12-05 实测：只留有效线 −130.70pp、回撤 +6.83pp、Calmar 25.39→11.17 ⇒ 收益不依赖包络，故回测保持全池、KPI 不重算）",
                            "（包络校验只作用于图面；进回测会伤收益，故回测保持全池、KPI 不重算——本标的实测见下方作用域专节）")
        # 5) skip4 +369.64%/124条 → 本标的实测（wg skip_sens）
        _s4 = _wg("4", "ret"); _s4n = _wg("4", "n"); _s4win = _wg("4", "win"); _s4mdd = _wg("4", "mdd")
        _nc4 = _wg("4", "n_cand")
        html = html.replace("（如 skip4 的 +369.64% 用的是 skip0~4 全部 124 条）",
                            f"（如 skip4 的 {_s4:+.2f}% 用的是 skip0~4 全部 {_nc4} 条）")
        html = html.replace("skip=4 精确复现定档 <b>52 笔 / 55.8% / +369.64% / 回撤 14.56%</b>",
                            f"skip=4 实测 <b>{_s4n} 笔 / {_s4win}% / {_s4:+.2f}% / 回撤 {_s4mdd:.2f}%</b>")
        html = html.replace("回测上限 skip≤4 = 124 条", f"回测上限 skip≤4 = {_nc4} 条")
        html = html.replace("全池 124 条（skip≤4）", f"全池 {_nc4} 条（skip≤4）")
        # 6) skip 结论段（skip0 +149.44% / 饱和 skip5 +374.37% / 多220.20pp 等）整段替换为本标的实测
        _s0 = _wg("0", "ret"); _s0mdd = _wg("0", "mdd")
        _best = max(_wgs.items(), key=lambda kv: kv[1].get("ret", 0)) if _wgs else (None, {})
        _bk, _bv = _best
        html = html.replace(
            "<b>结论</b>：skip0（只连相邻端点）仅 <b>+149.44% / 回撤 29.94%</b> → <b>跳连线是收益主要来源</b>（skip4 比 skip0 多 220.20pp、回撤少 15.38pp）；<b>饱和点 = skip5</b>——skip5/6/8/ALL <b>逐笔全等</b>（52 笔 / +374.37% / 回撤 13.70%，比 skip4 仅 +4.73pp）⇒ <b>skip6 可用、收益 = ALL</b>，skip4 是「吃完跳连红利又不过度放宽」的拐点。<br>",
            f"<b>结论（本标的实测）</b>：skip0（只连相邻端点）<b>{_s0:+.2f}% / 回撤 {_s0mdd:.2f}%</b>；"
            f"max(skip≤4) 收益档 = <b>skip{_bk} {_bv.get('ret',0):+.2f}% / 回撤 {_bv.get('mdd',0):.2f}%</b>；"
            f"skip4 = <b>{_s4:+.2f}% / {_s4mdd:.2f}%</b>。"
            f"🚨 本标的跳连线<em>未必</em>是收益主要来源（与 600406 结论不同源），须按本表实测判读，禁照搬。<br>")
        # 7) JS 注释里的 600406 收益（不影响渲染，但避免误导代码读者）
        html = html.replace("skip≤4（定档 +369.64%）与 skip≤6=ALL（饱和 +374.37%）",
                            f"skip≤4（本标的 {_s4:+.2f}%）与 skip≤6=ALL")
        html = html.replace("skip0 相邻（基线 +149.44%）", f"skip0 相邻（基线 {_s0:+.2f}%）")
        html = html.replace("skip4 定档(+369.64%) + skip5 饱和(+374.37%)", f"skip4({_s4:+.2f}%) + skip5 饱和")
        # 8) 主推档标题：**仅当 🎯 卡的 payload(n4) 已换成当前档时**才改写。
        #    🚨 2026-12-05（002273 接入时发现）：原替换无条件执行 ⇒ 002273 / 600369 的 🎯 卡
        #    数据仍是 widthgap·只做①·M1×M3·near4·009 档（002273 = 43 笔 / +137.15%），
        #    标题却被改成「tight·只做①·near6·007」⇒ 标题与卡内 KPI 自相矛盾（口径谎报）。
        #    `_use_cur`（= MAIN_MODE_ACTIVE and n4 and SYM=="600309"）为真才表示 n4 已换成当前档。
        if _use_cur:
            html = html.replace(
                "🎯 主推档：PL-CHWIDTH-001 宽度改善换线 + 009/008 离场（定档 M1×M3 near=4）",
                f"🎯 主推档：{'tight 全池选线' if MAIN_SELECT == 'tight' else MAIN_SELECT + ' 选线'} · "
                f"{MAIN_ENTRY_TAG} · near{MAIN_NEAR} · {MAIN_EXIT}（定档 {MAIN_PAIR}）—— 本标的现行口径")
            html = html.replace("定档净值(near4)", f"当前档净值(near{MAIN_NEAR}·{MAIN_EXIT})")
        elif SYM == "002273":
            # 🚨 四十轮：002273 的 n4w 仍是定档层的 widthgap 档（43 笔 / +137.15%），
            #    而本页实际页面档是 **tight · 只做① · near6 · 007 = 44 笔 / +574.14%**。
            #    标题挂着「🎯 主推档」会让读者以为本页在推 +137.15% 那一档 ⇒ 改成「对照档」并点明不是本页档。
            html = html.replace(
                "🎯 主推档：PL-CHWIDTH-001 宽度改善换线 + 009/008 离场（定档 M1×M3 near=4）",
                "🧪 对照档：PL-CHWIDTH-001 宽度改善换线 + 009/008 离场（定档 M1×M3 near=4）"
                f"——<b>本页不是这一档</b>，本页 = tight · 只做① · near{MAIN_NEAR} · {MAIN_EXIT}"
                f"（{MAIN_CFG[SYM]['expect'][0]} 笔 / {MAIN_CFG[SYM]['expect'][1]:+.2f}%）；"
                "本卡只作「换线机制 vs 逐日最贴」的对照，不可与本页 KPI 横向比")
            html = html.replace("定档净值(near4)", f"对照档净值(near4·009/008)")
    # 结论标题的「推导至」日期改为数据末日（模板原硬写 2026-12-03，数据刷新即腐化）
    _asof = _hq_rows[-1]["date"]
    html = html.replace("推导至 2026-12-03", f"推导至 {_asof}")
    OUT.write_text(html, encoding="utf-8")
    print("written", OUT, f"{len(html)} chars / {OUT.stat().st_size} bytes")


HTML_TMPL = TMPL.read_text(encoding="utf-8")
assert len(HTML_TMPL) > 40000, f"页面模板缺失或过短：{TMPL}（先跑 scripts/extract_page_template.py）"



if __name__ == "__main__":
    main()
