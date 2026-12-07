---
title: "乾坤九法核心概念索引"
aliases: []
tags: [kind:index, qk:concept, meta:navigation]
created: 2026-11-29
updated: 2026-11-29
status: published
type: index
layer: L2/L4
domain: qiankun
member: family
confidence: high
---

# 乾坤九法核心概念索引

> [!NOTE] 四篇概念只讲读法、不讲荐股；原文实证与口诀见 05-resources 原始资料。

| 概念 | 页面 | 一句话 |
|------|------|--------|
| 三要素 | [[wiki/06-invest/11-qiankun/01-concepts/three-factors\|three-factors]] | 价=市场气象、向=主力观点、量=信息成败 |
| 首根 K 线原理 | [[wiki/06-invest/11-qiankun/01-concepts/first-kline\|first-kline]] | 9:30–9:35 首根 5 分钟线是主力三天仓位布单的结果 |
| 九种格局 | [[wiki/06-invest/11-qiankun/01-concepts/nine-patterns\|nine-patterns]] | 开高/开平/开低 × 红/黑/十字 = 9 种开盘定势 |
| 做 T 原则 | [[wiki/06-invest/11-qiankun/01-concepts/do-t-rules\|do-t-rules]] | 10 条做 T 纪律与风险边界 |
| 大盘格局与仓位 | [[wiki/06-invest/11-qiankun/01-concepts/market-regime\|market-regime]] | 趋势→仓位对照（原表数据存疑，仅作记录模板） |
| **市场阶段定义** | [[wiki/06-invest/11-qiankun/01-concepts/market-stage\|market-stage]] | 上涨/下跌/震荡反弹/洗盘/整理 的可量化判据；**5/12/72 三线为主判据**（自建阈值，confidence: low） |
| **找高低点方法（通用）** | [[wiki/06-invest/11-qiankun/01-concepts/highlow-anchors\|highlow-anchors]] | 后续所有场景统一口径：缠论笔端点 + MA5×M72 交叉锚定 + 前后配对合成K线 + 高低点连线；参数锁定与自检清单 |
| **压制线/支撑线画法** | [[wiki/06-invest/11-qiankun/01-concepts/trendline-resistance-support\|trendline-resistance-support]] | A顶-C顶=压制线、A底-C底=支撑线；端点确认后滚动替换、按斜率延长；近支撑金叉入/近压制死叉出与距离口径 |
| **个股单日分析输出标准** | [[wiki/06-invest/11-qiankun/01-concepts/daily-analysis-standard\|daily-analysis-standard]] | PL-DAILY-001：固定六板块（九法开盘/关键价位排序/缠论结构/趋势线通道/双闸门/纪律边界）；九法四要素+T-1势门控、8类价位按高→低排序、并列不加权；**§三统一输出模板逐字段固化**（frontmatter standard/data_completeness、一眼区四列、今日核对清单、六板块字段表、数据缺口与生成链，锚点 s1-s6/data-gap）；`build_daily_analysis.py` 一条命令生成 |
| **滚动趋势线全流程标准** | [[wiki/06-invest/11-qiankun/01-concepts/rolling-trendline-pipeline\|rolling-trendline-pipeline]] | PL-TRENDROLL-001：三层参数模型（冻结/重标定/禁用）+ 8 阶段流水线 + 7 项验收；`run_trendline_pipeline.py` 一条命令复用到任意个股 |
| **通道宽度形态判据与换线陷阱** | [[wiki/06-invest/11-qiankun/01-concepts/channel-width-patterns\|channel-width-patterns]] | PL-CHWIDTH-001：形态判据 = 宽度导数 dW/dt=b_u−b_l（收敛<0/平行≈0/扩张>0，非斜率符号）；双口径绑定线对ID；顶点=条件外推非时间预测；**换线=观察区间更新事件非买卖信号**（600406 近30日换线17次、当前第6窄/1898）；不进 gate/不产指令 |
| **乾坤趋势线规则手册（权威入口）** | [[wiki/06-invest/11-qiankun/01-concepts/trendline-rulebook\|trendline-rulebook]] | PL-RULEBOOK-001：把已确定的概念逐条固化成规则卡（QK-TR-01~17，每条=编号/别名/一句话定义/锁定值/判据/验证/复用入口，与合成K线同范式）；覆盖 结构层(合成K线/端点/压撑线/顶底链/候选池)·判读层(双口径/三形态/顶点/换线)·选线层(tight/widthgap)·交易层(dsup/dres/三条OR/离场预设/near定档)·元规则(三层认知/复权)；⚠️定档级换标的须重标定。**本手册是唯一权威入口，其余页为演进底稿** |
| **乾坤九法规则手册（权威入口）** | [[wiki/06-invest/11-qiankun/01-concepts/jiufa-rulebook\|jiufa-rulebook]] | PL-RULEBOOK-003：把九法已确定概念固化为规则卡（QK-JF-01~12，每条=编号/一句话定义/锁定值/判据/验证/复用入口，与合成K线同范式）；覆盖 元规则(双闸门/时点铁律)·判读结构(首根/九宫格/四要素/势门控)·查表(18条判读/操作编号/市场阶段)·行为(四层框架)·参考层(三统计规则/证伪清单)；⚠️自建与⚑定档级须标"本库口径"、换标的须重标定。**本手册是唯一权威入口，其余页为演进底稿**；同级 [[wiki/06-invest/10-chan/01-concepts/chan-rulebook\|缠论规则手册 PL-RULEBOOK-002]] |
| **多空看盘四趋势（民间素材）** | [[wiki/06-invest/11-qiankun/01-concepts/market-trend-four-states\|market-trend-four-states]] | 四形态描述词典（强势上攻/弱势下跌/上涨回调/见底回升）+ 双向状态转移；原文未给判据，判据为本库借 market-stage 自建映射、未回测；配图 9 张已归档；仅形态描述，不构成买卖建议 |
| **买卖口诀与风险纪律（民间素材）** | [[wiki/06-invest/11-qiankun/01-concepts/buy-sell-discipline-maxims\|buy-sell-discipline-maxims]] | 五不买/四不卖/老股民原则逐条降格为「原文主张+可观测判据+本库态度」；主力叙事与预测宣称不采信，8%/5-10只等经验阈值标 low；与库内已验证结论冲突点单列 |
| **日内极值时间分布** | [[wiki/06-invest/11-qiankun/01-concepts/intraday-extreme-timing\|intraday-extreme-timing]] | 166 只×4358 日×48 桶一手复算：最高/最低价 09:35 首根各占 29.03%/30.13%（均匀基准 2.08%），最低价另有尾盘峰（15:00 8.77%）；开盘峰+尾盘峰=概率形状非「指定时刻」，半样本漂移大；描述器非预测器，禁反推「首根冲高=全天高点」 |
| **道氏理论三层框架（只收理论）** | [[wiki/06-invest/11-qiankun/01-concepts/dow-theory-framework\|dow-theory-framework]] | 三假设（趋势不可操纵/指数含全部信息/理论会错）+ 六定理（三走势/HH-LL 结构/三阶段/量价确认/相互验证/趋势延续）+ 三阶段实战转化的定性方向；🚨 素材声称的 R1–R8/432 信号/780 截面等实证数字**全库查无实据、不收**，库内既有判定「禁收/已覆盖」不变 |
| **威科夫详细规则（框架参考层）** | [[wiki/06-invest/11-qiankun/01-concepts/wyckoff-framework\|wyckoff-framework]] | 三大定律公理 + 吸筹/派发事件链（SC/AR/ST/Spring/Test/SOS/LPS 与镜像）+ A–E 事件驱动状态机 + 因果目标（1×H）+ 六条失效规则；🚨 民生证券 WSO 16.78%/WSS 25.04% **有真实研报出处但标转述、非本库**，中证1000 参数来自社区文章标存疑；库内唯一实证仍是 QK-TR-27（Spring 7/9、Upthrust 11/11）；素材方向预测与 TR-14「放量才是卖点」冲突，禁写 |

## 关联
- [[wiki/06-invest/11-qiankun/_index|乾坤九法域入口]] · [[wiki/06-invest/11-qiankun/00-principles|定位声明]]
