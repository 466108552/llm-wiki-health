---
title: "市场/行业/板块窗口索引"
aliases: [市场窗口, 板块窗口, market-views]
tags: [kind:index, invest:foundation, meta:navigation]
created: 2026-11-29
updated: 2026-11-29
status: published
type: index
layer: L5
domain: general
member: family
confidence: high
generated_by: scripts/build_market_views.py
---

# 市场/行业/板块窗口索引

> [!NOTE] **只读聚合视图**：自上而下看整体，用于判断个股投资空间。
> 刷新：`python3 scripts/build_market_views.py`。改数据请改权威页，勿手改本目录。
> 聚焦两个空间维度：市场水位+行业景气、板块位次+比价（R5 参考，不参与价值判断）。

## 1. 市场水位
- [[wiki/06-invest/13-market-views/market\|市场水位窗口]]（大盘环境 + 宏观指标 + 周期位置）
- [[wiki/06-invest/13-market-views/index-qiankun\|大盘指数 × 乾坤九法]]（上证 / 深证 × 价·向·量 + 势，脚本日更）
- 大盘指数 × **滚动趋势线自动页**（PL-TRENDROLL-001 复刻，指数已知边界：无主力行为假设、无复权）：[[wiki/06-invest/13-market-views/000001-rolling-trendline-auto\|上证指数]]（P1 只做① M1×M5 **near7 + 离场009a**：41笔/46.3%/+126.04%/回撤24.04%/超额+57.15pp）· [[wiki/06-invest/13-market-views/399001-rolling-trendline-auto\|深证成指]]（P1 只做① M1×M5 **near5 + 离场008**：76笔/46.1%/+154.57%/回撤24.63%/超额+127.67pp）；两指数 8 项断言全 PASS；均含第⑨板块「离场口径对照」；收益=hfq=价格指数点位不含股息、前后段胜率衰减均已标注；结构事实非买卖建议 R1/R5/R6
- **10 只「比万华化学更好」候选 × 滚动趋势线正式页**（PL-TRENDROLL-001 全链，2026-12-06 补；机器定档≠用户指定，🚨 10 只 birth 全未收敛、6 只 delta_ret −5~−157pp 含前视虚增、3 只 OOS 页面档 IN-SAMPLE，禁当可执行收益）：[[wiki/06-invest/13-market-views/000333-rolling-trendline\|美的]]（三条OR near12 009 +813%）· [[wiki/06-invest/13-market-views/000400-rolling-trendline\|许继]]（只做① near12 009a +179%）· [[wiki/06-invest/13-market-views/002594-rolling-trendline\|比亚迪]]（三条OR near12 008 +1238%）· [[wiki/06-invest/13-market-views/300007-rolling-trendline\|汉威]]（只做① near12 008 +305%）· [[wiki/06-invest/13-market-views/300433-rolling-trendline\|蓝思]]（三条OR near12 008 +248%）· [[wiki/06-invest/13-market-views/300760-rolling-trendline\|迈瑞]]（只做① near4 009 +7% 近零）· [[wiki/06-invest/13-market-views/688019-rolling-trendline\|安集]]（三条OR near8 008 +665%）· [[wiki/06-invest/13-market-views/688981-rolling-trendline\|中芯]]（只做① near8 009a +132%）· [[wiki/06-invest/13-market-views/002648-rolling-trendline\|卫星化学]]（只做① near12 006 +612%，次日开盘 −84.7pp）· [[wiki/06-invest/13-market-views/000792-rolling-trendline\|盐湖]]（只做① near10 009a +0.06% 近零）；档位由 `pick_main_config.py` 三判据机器选（邻域平台≤50pp/集中度≤55%/正收益），10 页 verify 全绿；结构事实非买卖建议 R1/R5/R6
- **质地 A 池 25 只 × 滚动趋势线正式页 + 定档回测汇总**（2026-12-06 全链补，用户「stock-quality-a-ranking 需要有机器定档/页面收益/回测」）：逐标定档/收益/回测汇总见 [[wiki/06-invest/13-market-views/stock-quality-a-ranking#4-机器定档--walk-forward-与页面对齐对照非本页比较口径\|A池排序 §4]]；全页主口径为 §3 样本内最高档；25 只出页 verify 全绿（多数 388/388），🚨 **301606 绿联科技 72 档全 0/负收益→无可用档不出页**；机器定档由 `pick_main_config.py` 三判据选（非用户指定），9 只 delta_ret<0 含前视虚增、18 只 birth 未收敛 ⇒ 收益只作同标结构对照，禁横比/禁收益预测 R1/R5/R6
- [[wiki/06-invest/13-market-views/index-daily-levels\|上证/深成 · 日操作关键价位排序地图]]（对标单股日操作价位地图：ZG/ZD 中枢上下沿 + M5/M12/M72 日线均线 + 压力线/支撑线 + 现价，8 类价位从高到低排序成阶梯；上证线段不足降级笔中枢、深成线段中枢，现价均在各自中枢下沿之外；结构定位非买卖建议 R1/R5/R6）
- [[wiki/06-invest/13-market-views/global-index-weekly-direction\|全球主要大盘指数周线方向排名]]（12 码可算 + 8 码缺口登记）
- [[wiki/06-invest/13-market-views/stock-weekly-direction\|个股与指数周线方向排名]]（169 只本地日K派生，脚本日更，方向参考）
- [[wiki/06-invest/13-market-views/stock-chan-jiufa\|知识库个股九法+缠论判读总览]]（全球同口径周线三维投票 + 日线次级结构；171 只判读/8 只新股未判读；15 分组明细见总览 §1，只判方向不荐股 R1/R5/R6）
- [[wiki/06-invest/13-market-views/stock-composite-rank\|知识库个股三榜并列排名]]（周线九法榜171 / 周线缠论榜171 / 十维基本面榜128 各自独立排序；主表三列并列 + 名次和参考序（非总分）；43 只十维未覆盖单列；扩展列含风格/PE3y分位/增速/PEG/财务风险/退市风险；一屏对比先看退市列排雷；内部相对排序非买卖建议 R1/R5/R6）
- [[wiki/06-invest/13-market-views/stock-delist-risk\|个股退市指标多维度筛查]]（2024 退市新规 D1–D10：财务组合/净资产/审计/面值/市值/股东/资金占用/内控/控制权/造假；分板块阈值；池内高0 中11（连亏）观察12 非A股13；未检≠通过，指标登记非退市判定 R1/R3/R6）
- [[wiki/06-invest/13-market-views/stock-worth-now\|个股「当下值得投资」排序（质地 × 价格 五档）]]（不造总分：硬否决剔人后按十维质地分位 × 3 年自历史估值分位切 T1–T5；171 只→可排 **84**/回避 **45**/十维未覆盖 42；叠加亏损与增速崩坏降级闸 + **V4 监管立案闸**（公司主体立案→回避；个人立案≤12 月→降一级；触发案例 920593 鼎智科技、600363 ST联光）+ **V5 法律风险闸**（公告标题机械分级：L1 回避 / L2 降级 / L3 标注；600487 亨通光电因重大诉讼出池）+ **V6 ST 风险警示闸**（`api_name` 精确前缀 ST/\*ST→回避，名称同步消除旧名掩盖；688270 ST臻镭、600363 ST联光）；技术面只显示不排序；横截面相对位置非收益预测 R1/R5/R6）
- [[wiki/06-invest/13-market-views/stock-legal-rank\|个股法律风险事件登记（公告标题机械分级）]]（从 132 只票公告提取：L1 回避 3 / L2 降级 8 / L3 标注 12；过滤问询函/尽调承诺函/最近五年汇总/解除冻结/原告诉讼/撤诉和解，欣旺达撤诉后降 L3；只登记公告事实、不判责任、不预判调查结论 R1/R3/R6）
- [[wiki/06-invest/13-market-views/stock-risk-overview\|个股风险维度总览（已接闸 · ST · 数据源缺口）]]（V1–V6 硬否决 + P1/P2 降级的命中统计；ST/\*ST 清单按 `api_name` 精确前缀识别，禁裸 grep（`EAST/ITER` 会误命中）；**资金占用 D7 不设硬闸**——events 732 条命中全是常规专项报告/制度、标题无金额不可机械判定，仅登记 `universe.role` 人工标注线索；显式列出 D7–D10、面值/市值、质押/担保等未收集维度；§5 用工收缩线索=年报「支付给职工的现金」代理变量（**非裁员认定**，131 只 S1 3/S2 3/S3 23），**薪酬现金下降视作走下坡路线索**：已进排序页「用工收缩」备注列（`W-` 前缀，S1/S2 标走下坡路、S3 温和下降），**只标注不进排序不硬否决** R1/R3/R6）
- [[wiki/06-invest/13-market-views/stock-quality-a-pool\|质地 A 池 · 全面详细分析（25 只）]]（十维分位 ≥75 的全部标的逐只摊平：十维矩阵 / 估值 1·3·5 年三窗 / 财务硬数据 / 单季趋势 / 备货订单 / 风险与时点标记；🚨 920593 鼎智科技因 2026-11-25 公司主体被立案，V4 硬否决出池；逐只回链已有标的页与单股窗口，不复制不新建估值模型 R1/R3/R5/R6）
- [[wiki/06-invest/13-market-views/stock-quality-a-ranking\|质地 A 池 · 投资价值排序（25 只）]]（把上面 25 只按「质地 × 价格」五档排出全局名次 1–25；零口径重算、直接消费 stock-worth-now/ranking.json，附十维序→投资序位移 ≥10 的 7 只，位移根因=档位差非独立加分；全页回测统一用样本内最高档（72 组收益冠军，事后择优含前视、笔数 2~113 差 56×，禁当收益预测 R1/R5/R6））
- [[wiki/06-invest/13-market-views/600309-trading-event-calendar\|万华化学做T事件联动提醒]]（价差驱动锚点 + 23季季节性 + 财报日历 + 20类事件→联动→方向票 + 全20条边界与权重说明 + 方向票速览9组 + 观察优先级5档 + 事件权重辨析（非计划>计划内/已定价贸易冲击低权/汇兑不进价差/库存只调权/新材料看分板块） + 原料核验台账 + 同行停产/检修/新厂投产/扩建供给台账 + 产品售价四层口径 + 国际价格传导链；事件映射观察提醒非买卖建议 R1/R5/R6；期货/现货价格未入库不臆造）
- [[wiki/06-invest/13-market-views/600309-full-chain-map\|万华化学全链条变量地图]]（十环节全景：原料采购/能源碳成本/生产制造/仓储物流/分板块定价/需求驱动/政策监管/公司策略/**双轨价格**/短中长期因果；**核心=化工品现货价(轨道A·价差) vs 万华股价(轨道B·估值×预期×情绪)分开** + 四种背离；复用事件页原料/供给台账 + 挂接库内锚点与分部毛利率；现货价涨≠股价涨、不臆造价格 R1/R5/R6）
- [[wiki/06-invest/13-market-views/600309-supply-chain-chokepoint\|万华化学上下游关系与卡脖子技术核查]]（**区分三种「卡」**：技术卡脖子——万华是破垄断方，MDI 第 4 国自主/POE 茂金属自研/柠檬醛全球第二/己二腈专利突破/乙烯三机与 PDH 压缩机已国产化，**主业不构成技术封锁**；资源卡脖子——纯苯为最主要原料外购、乙烷靠长协+船队但货源地集中；成本卡脖子——石化原料占成本 88.57%。真正软肋在**上游议价力**：前五供应商 13.51%→23.66%(2025) vs 客户 7.58%。一手/转述/弱源分层，代际与 POE 总产能口径冲突并存不混引 R1/R3/R6）
- [[wiki/06-invest/13-market-views/600309-material-price-linkage\|万华化学×原料价格联动规律]]（10品种连续序列：油价+纯苯BZ0/LPG PG0/纯碱SA0(盐代理)/乙二醇EG0(乙烷代理)/PX(石脑油代理)/焦炭J0(煤代理)/SC原油；周收益相关+分牛熊状态+领先滞后+分年度；核心=焦炭+0.300唯一显著、弱市同涨同跌多品种复现；代理≠现货、非买卖信号 R1/R5/R6）
- [[wiki/06-invest/13-market-views/600309-transmission-chain\|万华化学量-价-利润-股价传导链]]（原料价→制品价差→单吨毛利×销量(吨)→归母→股价逐级时滞；公告量价面板12季差分+财务单季+季末股价；核心=股价领先净利约2季(r0.73)、毛利率领先股价2季(r0.72)、纯苯→MDI价同步(r0.75)；2026净利大增但价差38.5%低位→非MDI价差驱动须看分板块；样本8-12季仅方向性 R1/R5/R6）
- [[wiki/06-invest/13-market-views/600309-global-supply-demand\|万华化学全球化学制品供需平衡]]（MDI/TDI/聚氨酯：全球产能1112万吨CR5 86-91%/万华450万吨34% + 新增产能管线2026-28共112万吨(中国80/万华70)+欧洲关停70-110万吨 + 年度需求730→780万吨/缺口22-22-61万吨 + **真实月度出口**(聚合MDI 5/6/7月10.08/10.9/10.2万吨同比+49~59%) + 库存6.4万吨13.6%分位 + 价格时点14000→20700→18167；🚨**全球月度产量/需求/库存连续序列属付费库、公开无，严格分层L1-L6不臆造** R1/R5/R6）
- [[wiki/06-invest/13-market-views/600309-fundamental-anchor\|万华化学基本面锚定：能否收窄股价区间]]（用户要"按基本面锚定做升级版"；84季长样本(2002Q1财务差分+2005Q3股价)🚨**证伪**：①12季"毛利率领先2季r0.722"在84季全变负相关(k=-3最强-0.727=股价反领先)、逐年r从+0.9翻到-0.95=伪相关；②6变量预测力|r|全<0.25、训练/验证多反号、逐年一致仅3-6/19；③条件σ季度区间宽72-190pp(季度σ25.67%)、方向不如always-up。根因=基本面已price in+季度σ放大。结论：守商品方向13周88%+波动率锚定；要窄区间只能按容错选宽度(13周±5%命中32%/±15%命中85%)，数学上做不到又窄又准 R1/R5/R6）
- [[wiki/06-invest/13-market-views/600309-price-model\|万华化学股价预测模型（2025基准→2026滚动修正）]]（含 §⑤「九法MA能否提升准确度/缩小区间」专项检验：4/13周是预测未来窗口、MA5/12是过去均线，数值近似但方向相反；实测均线状态方向率4周51%/13周74%均低于商品方向63%/88%，条件σ缩区间28.7→25.4pp但命中82.4→73.5%、调z后反更宽，共振13/13=100%是下跌年编码不可采信 → 不能用九法MA提升当前模型）（用户要"多维九法+缠论建可预测模型"；股价500周+9类大宗商品+2汇率统一降周，复用库内九法+缠论纯函数逐周打分(无前视)；区间=价×(1+商品状态漂移±zσ√N)，σ周3.99%/年化28.7%；🚨**分层结论：13周方向准确率88.2%(30/34)远超always-up26.5%=商品方向信号可用；13周区间命中82.4%略优于波动率基准79.4%但宽29pp；4周命中60.5%=基准持平、短期无预测力；全年区间[53,94]元过宽不可用**；诚实标注88%部分来自"2026下跌年"编码、商品+→股价跌反向关系4年方向一致但强度波动；改进须转基本面锚定(毛利率领先2季r0.722) R1/R5/R6）
- [[wiki/06-invest/13-market-views/600309-backtest-2024base\|万华化学2024基准→2025/2026逐周滚动修正模型]]（用户"用同样算法按2024推算2025/2026+按周参九法缠论期货汇率大盘调整"；🚨**跨两年样本外最严格检验**：基准前移2024末，新增4大盘维度共18维；静态2024基准13周方向仅49.4%（2023-24单边下跌学成永远看跌，证伪"88%普适性"=2026下跌年编码）；滚动每周重标定救回70.1%（2025 58%/2026 88%）跑赢alwaysUp 50.6%；但13周区间宽28pp合并命中55%、窄区间仍做不到；大盘方向48.3%与共振70.9%均无显著增量）
- [[wiki/06-invest/13-market-views/600309-production-sales-leadlag\|万华化学单季产销→股价领先滞后检验（公网补全Q4后重算）]]（用户问"单季产销和股价是不是领先一季到二季"；🚨**公网补全 37 期经营数据公告含 9 个年报Q4 + 新浪日线2000根，样本 9季→29季，结论反转**；答**否**：产销率各阶|r|≤0.16无稳定领先；产量/销量水平值 k=-2 r≈0.32-0.34 看似股价领先1-2季，但**逐年符号翻转(2022+0.27/2025-0.91/2026+0.87)+差分反号(-0.372)=跨年趋势伪相关**；股价锚点仍是毛利率拐点领先2季r0.722；🚨**此报告证伪上两条"销量vs股价剔极端-0.726稳健负相关"——那是9季小样本+2025极端期假象** R1/R5/R6）
- [[wiki/06-invest/13-market-views/600309-quarterly-capacity\|万华化学季度产能利用→股价传导]]（⚠️ 其"销量→股价剔极端 -0.629"结论已被上方公网补全29季报告证伪，仅保留作为9季小样本历史记录）（用户"跟踪不到月就采用季"：🚨无月度产能连续序列/万华无设计产能季度表，不硬造利用率分母，改公告面板**单季产量=累计差分(聚氨酯系列)**作产能释放代理+**产销率=销量/产量**作需求消化+做T台账§7装置事件按季归入；9单季2024Q1-26Q3；核心=**传导分两段方向相反**：产量→净利稳健正相关r0.662(产能爬坡136→180万吨真转利润)、但产量/销量→股价剔极端后-0.644/-0.629(市场不为放量买单)；根因=产销率→毛利率r-0.666(以量补价、放量靠降价压毛利)，股价跟毛利率拐点(领先2季r0.722)；全样本vs剔极端稳健性对比；非买卖信号 R1/R5/R6）
- [[wiki/06-invest/13-market-views/600309-capacity-transmission\|万华化学产能→股价传导]]（🚨**无"每月产能"连续序列、公开属付费库不臆造**；四类可得代理：阶梯事件(5投产)+年度缺口(22/22/61万吨)+季度销量(124→184万吨)+真实月度出口；核心=**扩产放量非股价利好**——销量vs股价全样本r-0.565、剔除2025极端点后更强r-0.726(稳健负相关)；真正锚点=毛利率领先股价2季(r0.722)、股价领先净利2季(r0.728)提前定价；价差vs股价剔除极端后-0.499→-0.039判伪相关不采信；两条路径=万华自身扩产量未必利好/全球扩产压价差利空欧洲关停利多；事件窗口+稳健性对比+传导链表；样本8-12季方向性 R1/R5/R6）
- [[wiki/06-invest/13-market-views/600309-fx-transmission\|万华化学汇率→收益→股价传导链]]（海外收入47.4%下四路径：账面汇兑/收入折算/成本折算/衍生对冲；ECB汇率1003日+东财F10财务拆解代理，锚点2025H1→2026H1恶化7.99亿≈8亿校验通过；核心=2025Q2起结构性对冲(比值0.29→0.85)、汇率→汇兑代理k2弱负相关(r-0.23)、汇率→股价r0.50为极端点伪相关(剔除后-0.03)不作规律；账面≠净敞口、样本12-17季方向性 R1/R5/R6）
- [[wiki/06-invest/13-market-views/600309-premarket-brief\|万华化学盘前结论（每日）]]（东财新闻+公告抓当日线索→按 E01–E20 边界加权→方向倾向/强度/驱动/证伪点；每日 08:20 链路 run_premarket.py；线索≠事件成立、非买卖建议 R1/R5/R6）
- [[wiki/06-invest/13-market-views/600309-monthly-holiday-calendar\|万华化学月度节假日拆分]]（12月×节假日×价格通道；2026 国务院放假安排已核实（春节9天等）；节前/节中/节后窗口 + 春节节后10天上涨约83%历史规律（非预测）+ 23季季节性基准；节假日影响开工/物流/备货/成交重心而非单向涨跌）

## 2. 行业 / 板块窗口
- [[wiki/06-invest/13-market-views/sector-weekly-direction\|申万414板块周线方向排名]]（低点周→当前周 红绿+量能，方向参考）
- [[wiki/06-invest/13-market-views/sector-chan-jiufa\|申万414板块九法+缠论判读总览]]（全球同口径三维投票；分层明细 [[wiki/06-invest/13-market-views/sector-chan-jiufa-sw1\|一级31]] / [[wiki/06-invest/13-market-views/sector-chan-jiufa-sw2\|二级124]] / [[wiki/06-invest/13-market-views/sector-chan-jiufa-sw3\|三级259]]）
| 赛道 | 行业窗口 | 景气锚点 | 板块标的 | 赛道权威页 |
|------|---------|---------|---------|-----------|
| 6G 与低轨卫星 | [[wiki/06-invest/13-market-views/sector-6g-leo\|窗口]] | 3 | 19 | [[wiki/06-invest/06-themes/6g-leo\|赛道页]] |
| 人工智能 | [[wiki/06-invest/13-market-views/sector-ai\|窗口]] | 3 | 7 | [[wiki/06-invest/06-themes/ai\|赛道页]] |
| 大飞机 | [[wiki/06-invest/13-market-views/sector-aircraft\|窗口]] | 3 | 8 | [[wiki/06-invest/06-themes/aircraft\|赛道页]] |
| 自动驾驶 | [[wiki/06-invest/13-market-views/sector-autonomous-driving\|窗口]] | 6 | 17 | [[wiki/06-invest/06-themes/autonomous-driving\|赛道页]] |
| 芯片国产化 | [[wiki/06-invest/13-market-views/sector-chip-localization\|窗口]] | 3 | 7 | [[wiki/06-invest/06-themes/chip-localization\|赛道页]] |
| 新能源车 | [[wiki/06-invest/13-market-views/sector-ev\|窗口]] | 3 | 5 | [[wiki/06-invest/06-themes/ev\|赛道页]] |
| 可控核聚变 | [[wiki/06-invest/13-market-views/sector-fusion\|窗口]] | 3 | 8 | [[wiki/06-invest/06-themes/fusion\|赛道页]] |
| 电力 | [[wiki/06-invest/13-market-views/sector-power\|窗口]] | 3 | 8 | [[wiki/06-invest/06-themes/power\|赛道页]] |
| 远程医疗 | [[wiki/06-invest/13-market-views/sector-remote-medical\|窗口]] | 3 | 2 | [[wiki/06-invest/06-themes/remote-medical\|赛道页]] |
| 机器人 | [[wiki/06-invest/13-market-views/sector-robot\|窗口]] | 3 | 21 | [[wiki/06-invest/06-themes/robot\|赛道页]] |
| 机器人·身体层（人形供应链） | [[wiki/06-invest/13-market-views/sector-robot-body\|窗口]] | 4 | 17 | [[wiki/06-invest/06-themes/robot-body\|赛道页]] |
| 机器人受益链 | [[wiki/06-invest/13-market-views/sector-robot-chain\|窗口]] | 3 | 5 | [[wiki/06-invest/06-themes/robot-chain\|赛道页]] |
| 机器人·规模层（本体装机） | [[wiki/06-invest/13-market-views/sector-robot-scale\|窗口]] | 4 | 2 | [[wiki/06-invest/06-themes/robot-scale\|赛道页]] |
| 智慧养老 | [[wiki/06-invest/13-market-views/sector-smart-elderly\|窗口]] | 3 | 6 | [[wiki/06-invest/06-themes/smart-elderly\|赛道页]] |

> 数据流：原件 `05-resources` → 抽取 `07-events` → 行业编译 `06-themes` → 窗口聚合 `13-market-views`。
> 窗口不新增判断层，比价维度按 R5 只作参考，不构成买卖结论。

### 个股单日分析（PL-DAILY-001 标准输出，`build_daily_analysis.py` 生成）
- [[wiki/06-invest/13-market-views/600309-daily-analysis\|万华化学 600309 · 单日分析（完整版）]]（六板块样板：①九法开盘 开平黑·量微增·收黑，命中"卖出"但 T-1 势门控 against → 不生成窗口；②8类价位阶梯 ZG70.78/压力71.75/MA72 71.08/MA5 69.25/现价68.96/MA12 68.89/撑68.85/ZD60.60，现价中枢内82%分位；③缠论9段 ④趋势通道宽4.21% ⑤双闸门并列 ⑥纪律边界）
- [[wiki/06-invest/13-market-views/002241-daily-analysis\|歌尔股份 002241 · 单日分析（降级版样例）]]（无 `daily-2010-raw` 长序列演示：中枢仍现算，**压力/支撑档标"未生成"不臆造**，④通道标"未生成"；验证标准在数据缺口下的降级分支）

#### 「比万华化学更好」B档收录 10 只（SRC-20261206-BETTERTHAN-001）
> [!NOTE] 入选只是**单维/双维超越基准，非全面超越**；每页末「相对 600309 基准」块按本页数据动态渲染、不合成总分、不产买点（R1/R5/R6.3）。五维全超越基准 = **0 只**。

| 候选 | 入选原因 | 页内相对基准要点 |
|---|---|---|
| [[wiki/06-invest/13-market-views/000333-daily-analysis\|美的集团 000333]] | B纯技术面 ∩ C风险调整（**唯一交集**） | 技术面超越（九法2/缠论1/名次和60 vs 171），但增速9.27% vs 万华70.99%、PE分位84.4 vs 0.7 ⇒ 基本面远不及 |
| [[wiki/06-invest/13-market-views/000400-daily-analysis\|许继电气 000400]] | B纯技术面 | 九法2/缠论1/名次和69；增速−33.35%、高风险 ⇒ 纯技术面入选 |
| [[wiki/06-invest/13-market-views/300007-daily-analysis\|汉威科技 300007]] | B纯技术面 | 九法2/缠论1/名次和142；笔中枢降级 |
| [[wiki/06-invest/13-market-views/300760-daily-analysis\|迈瑞医疗 300760]] | B纯技术面 | 九法2/缠论1/名次和27（技术名次最优）；低风险；笔中枢降级 |
| [[wiki/06-invest/13-market-views/688019-daily-analysis\|安集科技 688019]] | B纯技术面 | 增速+125.83%/PEG0.28 超越基准；高风险 |
| [[wiki/06-invest/13-market-views/002594-daily-analysis\|比亚迪 002594]] | C风险调整后 | ret24.93%/mdd11.77% 优于基准；增速−4.24% ⇒ 回测入选 |
| [[wiki/06-invest/13-market-views/300433-daily-analysis\|蓝思科技 300433]] | C风险调整后 | ret23.11%/mdd18.12%；增速−50.06% ⇒ 回测入选 |
| [[wiki/06-invest/13-market-views/688981-daily-analysis\|中芯国际 688981]] | C风险调整后 | ret80.06%/mdd18.94% 显著优于基准；风格 growth |
| [[wiki/06-invest/13-market-views/002648-daily-analysis\|卫星化学 002648]] | 全A双门槛核心 | PE7.64<11.01、增速+141%、Comp/Funm/Tec 超越，**RiskScore84.95<86.26 短板**；跨数据空间禁与库内横比 |
| [[wiki/06-invest/13-market-views/000792-daily-analysis\|盐湖股份 000792]] | 全A双门槛核心 | PE9.37<11.01、增速+90%、Comp/Funm 超越，**RiskScore83.14<86.26 短板**；强周期股非同类替代 |

## 关联
- [[wiki/06-invest/00-dashboard\|总览仪表盘]] · [[wiki/06-invest/12-stock-views/_index\|单股档案窗口]] · [[wiki/06-invest/06-themes/_index\|赛道域]]
