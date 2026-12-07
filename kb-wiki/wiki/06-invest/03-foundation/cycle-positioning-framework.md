---
title: "经济周期四阶段定位框架（周度）"
aliases: [周期定位, 美林时钟周度, 四阶段定位, cycle-positioning]
tags: [kind:concept, invest:method]
created: 2026-12-04
updated: 2026-12-04
status: published
type: concept
layer: L2/L4
domain: general
member: family
confidence: high
evidence_src: SRC-20261204-CYCLE-POS-001
---

# 经济周期四阶段定位框架（周度）

> [!NOTE] 用「增长 × 通胀」把宏观环境归到 复苏 / 繁荣 / 滞涨 / 衰退 四象限，每周自动化抓宏观快照判定一次。产出只到**风格池方向**，不点个股、不产买卖点、不改趋势线 gate（R1/R5/R6）。

## 一、定位与边界（先读）

| 项 | 约定 |
|---|---|
| 层级 | **宏观择时背景层**，与库内趋势线、缠论、开盘行为等微观结构层**物理隔离**，绩效不可互相挂靠 |
| 能做什么 | 回答"现在该在哪个风格池里找票、该给多大仓位上限"——导航层 |
| 不能做什么 | 不输出个股买卖点/目标价（R1）；不预测下一步（R5）；不当作 gate 或综合分权重（R6） |
| 与管理层关系 | 执行层=趋势线主档（用户 2026-12-04 定档）；本框架=参考层，**只定池子、不踩油门** |
| 判据来源 | 增长/通胀/库存/信贷/产能代理变量 = MCP `data_macro cn_core` 官方口径；阈值分档 = 自建（SELF-DEFINED） |

> [!warning] 「定位」≠「预测」。四阶段是**描述器**：解释当下处于什么环境，不等于能预测下一阶段何时到来。库内 [[wiki/06-invest/11-qiankun/01-concepts/opening-behavior-signal|开盘行为四层框架]] 与 [[wiki/06-invest/03-foundation/macro-liquidity-frameworks|P0 六条框架]] 已立同一纪律，本页沿用。

## 二、四阶段定义（增长 × 通胀）

| 阶段 | 增长 | 通胀 | 盈利 E | 估值 PE | 风格池方向 |
|------|:----:|:----:|:------:|:-------:|-----------|
| 复苏 | 高 | 低 | ↑ | ↑ | 进攻池：成长 / 可选消费 / 地产链（戴维斯双击） |
| 繁荣 | 高 | 高 | ↑ | ↓ | 周期池：资源 / 原材料 / 设备（盈利驱动） |
| 滞涨 | 低 | 高 | ↓ | ↓ | 防御池：必选消费 / 现金 / 上游资源（双杀） |
| 衰退 | 低 | 低 | ↓ | ↑ | 等待池：高股息 / 债券 / 成长洼地（估值修复） |

资产轮动（用户素材口径，照录参考）：复苏→商品/股票/房产；繁荣→商品/房产/艺术品；滞涨→商品（尤其原油）；衰退→债券/股票。

## 三、代理变量映射（cn_core 字段 → 五维）

MCP `data_macro` 的 `cn_core` 一次返回全部字段；`start/end` 参数无效（实测只返最新快照），故**靠每周快照累积序列**。

| 维度 | 代理变量（字段） | 高/低分界 |
|------|-----------------|----------|
| 增长 | `GDP_REAL_GDP_CUR_YOY` `VAD_IAV_CUM_YOY` `PMI_PMI_MANU` `CONSUMP_CONSUMP_CUR_YOY` `CONSUMP_CAR_CUM_YOY` `INV_REALESTATE_AMT_CUR_YOY` `INV_REALESTATE_NEW_CUM_YOY` | 各项 >0 记 +1；PMI 以 50 为界 |
| 通胀 | `PPI_PPI_YOY` `PPI_PPI_YOY_PRODUCE` `YTM_YIELD_10Y` | PPI>3% 记高通胀；10Y>2% 辅助确认 |
| 库存 | `PMI_MANU_PRODUCT_INVENTORY` `PMI_MANU_RAW_INVTRY` `INV_REALESTATE_FORSALE_YOY` | PMI 库存>50 为补库、<50 为去库 |
| 信贷 | `FINANCING_SR_SIZE_YOY` `FINANCING_SR_INC_YOY` `CURV_SCISSORS_M1_M2` `INV_RE_CAP_LOAN_CUM_YOY` | 存量同比>0 为扩张；增量同比<0 为边际收紧 |
| 产能 | `CAPU_CAPU` `CAPU_CAPU_CHG` | 利用率>75% 为紧、<70% 为过剩；CHG 为边际 |

## 四、判定规则（水平法 → 边际法）

**当前用水平法**（快照单点即可判）：
1. 增长分 = 增长维度各项符号加总；≥0 记「高增长」，<0 记「低增长」
2. 通胀分 = PPI 分档；>3% 记「高通胀」，否则「低通胀」
3. 二维交叉 → 四阶段；库存/信贷/产能作为**一致性校验**，不单独改阶段

**累积 ≥3 期后启用边际法**：看 PPI、地产投资、社融增量的**方向变化**判切换；连续 2–3 周同向才切换阶段，单周抖动不动手（专治时钟失灵）。

**冲突处理**：库存象限与增长×通胀结论矛盾 → 维持上周阶段不动，标 `存疑`。

## 五、产物与自动化

| 项 | 路径 |
|---|---|
| 首期快照 | [[wiki/06-invest/04-meta/cycle-position/snapshot-2026-12-04|snapshot-2026-12-04.json]] |
| 周度视图 | [[wiki/06-invest/13-market-views/cycle-position|cycle-position.md（滚动覆盖）]] |
| 生成脚本 | `scripts/build_cycle_position.py` |
| 自动化 | 每周一 09:15 抓快照 → 判阶段 → 重生成视图页 |

## 关联

- [[wiki/06-invest/03-foundation/macro-liquidity-frameworks|P0 六条框架]] · [[wiki/06-invest/04-meta/macro-yearly/macro-yearly.md|宏观年度面板]] · [[wiki/06-invest/13-market-views/market.md|市场水位窗口 §1.3 周期位置]] · [[wiki/06-invest/11-qiankun/01-concepts/market-regime|大盘格局与仓位对照]]
