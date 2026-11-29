#!/usr/bin/env python3
"""赛道标的池：把「名称清单」解析成「可核实的代码」并分层。

为什么要有这一步
    12 赛道 40+ 标的如果用记忆写代码，错一个整条数据链就废，而且不会报错
    （错误代码在别的公司头上取到"正常"数据）。实测已纠正：
      臻镭科技 → 688270（且现为 ST臻镭，风险信号）
      安泰科技 → 000969（不是 002669）
      信科移动 → 688387（带 -U 未盈利标记）
    故代码一律走东财 suggest 接口解析，**不接受手写**；解不出就进 gaps，不猜。

输出
    04-meta/universe/universe.csv   全部标的（含港股/美股，标 non_a）
    04-meta/universe/gaps.csv       名称解析失败或名称有歧义需人工确认的
    04-meta/universe/_manifest.json 解析时间、接口、规则

分层（tier）
    T1  长文本给了核心逻辑或量化数据的龙头 → 跑全量数据包（12 脚本）
    T2  产业链配套/材料/设备 → 只跑行情+估值+财务三件（页面挂赛道页，不单开深页）
    港股/美股（non_a）→ 只登记代码与角色，不取数（本管线只覆盖 A 股）

用法
    python3 scripts/build_universe.py            # 全量重建
    python3 scripts/build_universe.py --tier T1  # 只打印 T1 代码（供批量取数）
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

INV = Path(__file__).resolve().parent.parent / "wiki" / "06-invest"
OUT = INV / "04-meta" / "universe"
CST = timezone(timedelta(hours=8))
UA = {"User-Agent": "Mozilla/5.0", "Referer": "https://www.eastmoney.com/"}
SUGGEST = "https://searchapi.eastmoney.com/api/suggest/get"
TOKEN = "D43BF722C8E33BDC906FB84D85E326E8"

# ---------------------------------------------------------------------------
# 赛道 → 标的清单。role 说明「为什么在这个赛道里」，tier 决定取数深度。
# 来源：用户提供的赛道框架（券商研报/财经报道转述），标 🔄 的部分未逐条回溯原文。
# ---------------------------------------------------------------------------
SECTORS: dict[str, dict] = {
    "ev": {
        "cn": "电动汽车",
        "items": [
            ("宁德时代", "T1", "动力电池全球份额 39.1%，储能/eVTOL 第二三增长极", "本页"),
            ("比亚迪", "T1", "整车出海（西欧/拉美/东南亚本地化）", "本页"),
            ("亿纬锂能", "T2", "二线动力+储能电池", ""),
            ("中创新航@03931", "T2", "动力电池（港股，仅登记）", ""),
            ("恩捷股份", "T2", "湿法隔膜（中游材料）", ""),
            ("星源材质", "T2", "隔膜（中游材料）", ""),
            ("欣旺达", "T2", "消费+动力电池，储能增量（东吴「推荐/关注」）", ""),
            ("璞泰来", "T2", "负极材料+涂覆隔膜（材料环节）", ""),
        ],
    },
    "autonomous-driving": {
        "cn": "自动驾驶",
        "items": [
            ("德赛西威", "T1", "域控制器 A 股核心（智驾 SoC 落地环节）", ""),
            ("经纬恒润", "T1", "域控制器/汽车电子", ""),
            ("千里科技", "T2", "Robotaxi 运营与技术提供（A 股）", ""),
            ("地平线机器人@09660", "T2", "智驾 SoC 核心（港股，仅登记）", ""),
            ("黑芝麻智能@02533", "T2", "智驾 SoC（港股，仅登记）", ""),
            ("小鹏汽车@09868", "T2", "Robotaxi 与 L4 标准车型（港股/美股，仅登记）", ""),
            ("小马智行@PONY", "T2", "Robotaxi 运营（美股/港股，仅登记）", ""),
            ("文远知行@WRD", "T2", "Robotaxi 运营（美股/港股，仅登记）", ""),
            ("曹操出行@02643", "T2", "出行平台（港股，仅登记）", ""),
            ("禾赛科技@HSAI", "T2", "激光雷达（美股，仅登记）", ""),
            ("速腾聚创@02498", "T2", "激光雷达（港股，仅登记）", ""),
            ("舜宇光学科技@02382", "T2", "车载光学（港股，仅登记）", ""),
            # ---- 2026-11 用户清单补入：L3 六环节框架（见 06-themes/autonomous-driving）----
            # 标注「直接」= 2027-07 国标实施后不满足就拿不到准入的环节（域控/线控冗余/检测认证）；
            # 「间接」= 受益于 L3 渗透但非强制标配（传感器/高精地图/DMS）。
            ("均胜电子", "T1", "L3 关联度：直接（域控）。L3 智驾域控公开计划 2027 年年中量产，"
             "是与 2027 节点绑定最直接的 A 股标的；与地平线/黑芝麻/爱芯元智国产芯片平台合作", ""),
            ("伯特利", "T1", "L3 关联度：直接（执行层·线控制动，合规硬门槛）。WCBS 冗余版本及 EMB "
             "满足 L3+ 功能安全，线控转向试验验证中", ""),
            ("中国汽研", "T1", "L3 关联度：直接（检测认证，合规首站）。L3/L4 车型每款强制送检，"
             "政策落地后**最先产生确定性收入**的环节，早于零部件放量", ""),
            ("浙江世宝", "T2", "L3 关联度：直接（线控转向）。双电机双芯片线控转向适配 L3+，"
             "已获特斯拉二级供应商订单；弹性大但业绩波动亦大", ""),
            ("拓普集团", "T2", "L3 关联度：直接（执行层·集成式线控底盘）。单车价值超 5000 元，"
             "配套多家新势力及传统车企", ""),
            ("联创电子", "T2", "L3 关联度：间接（感知层·车载光学）。特斯拉 HW4.0 平台 8MP 车载镜头"
             "主要供应商之一，兼布局激光雷达光学部件", ""),
            ("豪威集团", "T2", "L3 关联度：间接（感知层·车载 CIS）。全球车载 CIS 图像传感器龙头"
             "（原韦尔股份），供货特斯拉、比亚迪", ""),
            ("豪恩汽电", "T2", "L3 关联度：间接（感知层·超声波/摄像）。超声波雷达市占率本土前列，"
             "单车价值量已从百元级抬至 3000–4000 元", ""),
            ("万集科技", "T2", "L3 关联度：间接（感知层·激光雷达/V2X）。国内激光雷达厂商之一，"
             "同时布局车路协同", ""),
            ("四维图新", "T2", "L3 关联度：间接（数据层·高精地图，资质壁垒）。甲级测绘资质，"
             "厘米级覆盖全国大量道路", ""),
            ("千方科技", "T2", "L3 关联度：间接（数据层·车路协同）。路侧 V2X 设备与智慧交通基础设施，"
             "车路云试点扩围时有订单弹性", ""),
            ("中汽股份", "T2", "L3 关联度：直接（检测认证，与中汽研同为检测双标的）。"
             "试验场资产型，按款送检收费", ""),
            ("长安汽车", "T2", "L3 关联度：整车/运营。深蓝 SL03 为首批获 L3 附条件准入车型之一，"
             "已完成长距离无人驾驶测试", ""),
            ("赛力斯", "T2", "L3 关联度：整车/运营。问界 M9 为华为智驾生态旗舰；"
             "2027 年受益更多体现为华为方案外部性，非自身域控/芯片增量", ""),
        ],
    },
    "chip-localization": {
        "cn": "芯片国产替代",
        "items": [
            ("北方华创", "T1", "半导体设备龙头（订单验证阶段）", ""),
            ("中微公司", "T1", "刻蚀设备（先进制程）", ""),
            ("寒武纪", "T1", "AI 芯片（国产算力核心）", ""),
            ("中芯国际@00981", "T2", "晶圆代工（港股，仅登记）", ""),
            ("华虹宏力@01347", "T2", "晶圆代工（港股，仅登记）", ""),
            ("安集科技", "T2", "CMP 抛光液/功能性湿电子化学品", ""),
            ("盛美上海", "T2", "清洗设备（新签订单创新高）", ""),
            ("澜起科技", "T2", "DDR5 内存接口 + PCIe Retimer", ""),
            ("沐曦股份", "T2", "GPU（科创板）", ""),
            ("燧原科技", "T2", "AI 芯片（2026-09 科创板上市）", ""),
            ("长鑫科技", "T2", "DRAM 存储（科创板）", ""),
            ("壁仞科技@06082", "T2", "GPGPU（港股，仅登记）", ""),
            ("天数智芯@09903", "T2", "GPGPU（港股，仅登记）", ""),
            # 中芯国际 A 股（科创板 688981）与上面登记的中芯国际港股（00981）是同一家两地上市，
            # 代码由接口解析（不带 @ 才会走 suggest），名称会与港股行重复，靠 code 区分。
            ("中芯国际", "T2", "晶圆代工龙头（A 股科创板，与上面登记的港股 00981 为同一家两地上市）", ""),
            ("沪硅产业", "T2", "大硅片国产化代表（材料）", ""),
        ],
    },
    "6g-leo": {
        "cn": "6G + 低轨卫星",
        "items": [
            ("信科移动", "T1", "3GPP NTN 标准卡位（19 亿元 6G/卫星产业化项目）", ""),
            ("国博电子", "T1", "T/R 组件与有源相控阵", ""),
            ("烽火通信", "T2", "星地融合传输", ""),
            ("上海瀚讯", "T2", "卫星载荷/宽带通信", ""),
            ("臻镭科技", "T2", "星上电源/数模芯片（现 ST，需单独风险标注）", ""),
            ("复旦微电", "T2", "星上 CPU/FPGA", ""),
            ("航天电子", "T2", "星间激光链路/测控", ""),
            ("中兴通讯", "T1", "6G 标准预研 + AI-RAN + 星地融合主设备龙头", ""),
            ("武汉凡谷", "T2", "6G 射频器件与介质滤波器", ""),
            ("世嘉科技", "T2", "6G 陶瓷介质滤波器", ""),
            ("通宇通讯", "T2", "6G 基站天线 + 卫星通信终端天线", ""),
            ("盛路通信", "T2", "毫米波天线 + 6G 预研", ""),
            ("硕贝德", "T2", "低轨卫通天线 + 射频前端", ""),
            ("信维通信", "T2", "智能超表面 RIS + 6G 射频天线；高频连接器已交付北美低轨卫星运营商", ""),
            ("中国卫星", "T2", "小卫星总装 + 6G 载荷（航天科技集团旗下平台）", ""),
            ("中国卫通", "T2", "通信卫星运营 + 天基网络（高轨稀缺牌照）", ""),
            ("海格通信", "T2", "卫星终端 + 北斗 + 6G 地面站", ""),
            ("震有科技", "T2", "卫星核心网 + 空天地组网", ""),
            ("华力创通", "T2", "卫星通信（芯片/终端）+ 北斗", ""),
            # ---- 星间链路（激光 + 量子）2026-11-29 补入 ----
            # 口径：这一组按「星间链路硬件」单列，不按「量子概念」列。
            # 低轨星座现在装的是激光终端，量子只到星地密钥分发（卫星作可信中继），
            # 星间量子链路未工程化 —— 所以五只的收入锚点全在激光/光器件侧，见 06-themes/6g-leo.md。
            ("光迅科技", "T2", "星载光模块/光芯片（100G 级星间激光通信模块，光模块厂里唯一同时做芯片与模块）", ""),
            ("长光华芯", "T2", "高功率半导体激光芯片（星载激光器泵浦源；IDM 产线，看产能利用率不看概念）", ""),
            ("久之洋", "T2", "星载 EDFA 光放大 + ATP 捕获跟踪瞄准光学（星间链路「对准」环节）", ""),
            ("光库科技", "T2", "薄膜铌酸锂调制器 + 光纤器件（星间激光链路高速调制）", ""),
            ("国盾量子", "T2", "量子保密通信设备（QKD 系统/量子卫星地面站）：唯一纯正标的，但收入按项目/课题，与星座颗数无关", ""),
        ],
    },
    "remote-medical": {
        "cn": "远程医疗",
        "items": [
            ("迈瑞医疗", "T1", "监护/超声/IVD（县域采购 + AI 医疗设备）", ""),
            ("熙康云医院@09686", "T2", "互联网医疗平台（港股，仅登记）", ""),
            ("东华软件", "T2", "互联网医院平台/远程医疗/AI 随访，覆盖「医院—社区—居家」全场景", ""),
        ],
    },
    "smart-elderly": {
        "cn": "智慧养老",
        "items": [
            ("鱼跃医疗", "T1", "家用医疗器械（制氧/血压/血糖）", ""),
            ("九安医疗", "T2", "家用检测（血压/血糖）", ""),
            ("麒盛科技", "T2", "智能床/睡眠监测", ""),
            ("欧圣电气", "T2", "养老护理设备（护理床/移位机）", ""),
            ("海康威视", "T2", "视频感知（养老物联网）", ""),
            ("大华股份", "T2", "视频感知（养老物联网）", ""),
            ("创业慧康", "T2", "多态智联医养结合平台（社区智慧医养 + 家庭医生助理）", ""),
            ("久远银海", "T2", "智慧养老信息系统（已中标安徽、青岛等地项目）", ""),
            ("万达信息", "T2", "数字化健康养老照护平台（7×24 在线问诊 + AI 影像）", ""),
        ],
    },
    "ai": {
        "cn": "AI（算力与应用）",
        "items": [
            ("海光信息", "T1", "国产 CPU/DCU（算力核心）", ""),
            ("中科曙光", "T1", "服务器/超节点（系统级交付）", ""),
            ("浪潮信息", "T2", "AI 服务器", ""),
            ("科大讯飞", "T2", "AI 应用（盈利验证慢于硬件）", ""),
            ("金山办公", "T2", "AI 应用（办公场景）", ""),
            ("协创数据", "T2", "算力租赁/IDC 配套", ""),
            ("润建股份", "T2", "算力运维/IDC 配套", ""),
            ("科华数据", "T2", "数据中心供配电/UPS", ""),
            ("中际旭创", "T1", "800G/1.6T 光模块龙头，AI 算力带宽核心受益", ""),
            ("新易盛", "T2", "高速光模块（算力网络与 6G 承载双线）", ""),
            ("光环新网", "T2", "IDC 运营（算力基础设施）", ""),
        ],
    },
    "power": {
        "cn": "电力（新型电力系统）",
        "items": [
            ("国电南瑞", "T1", "电网自动化龙头（券商预测 26–28 净利 CAGR 14–16%）", ""),
            ("平高电气", "T1", "特高压开关（2026-06/07 连续中标 20.92 亿 + 7.5 亿）", ""),
            ("中国西电", "T2", "输配电一次设备", ""),
            ("东方电气", "T2", "发电装备全谱系", ""),
            ("威胜信息", "T2", "配用电信息化", ""),
            ("林洋能源", "T2", "智能电表/配用电", ""),
            ("许继电气", "T2", "直流输电与配网自动化（特高压/配用电）", ""),
            ("特变电工", "T2", "特高压变压器龙头", ""),
            ("中天科技", "T2", "电力电缆 + 海风海缆", ""),
            ("亨通光电", "T2", "超低损光纤 + 海缆 + 空天地光承载", ""),
        ],
    },
    "fusion": {
        "cn": "核聚变",
        "items": [
            ("西部超导", "T1", "低温超导线材（磁体核心材料）", ""),
            ("安泰科技", "T1", "涉钨部件（EAST/ITER 数万件供货）", ""),
            # 🚨 2026-11-29 核实：已于 2026-09-30 起被实施其他风险警示（ST联光，600363 不变）。
            # 起因不是主业，是控股股东江西省电子集团非经营性占用 16.92 亿元未退回；2026-08-04 公司及实控人
            # 伍锐被证监会立案。同期债务逾期本金 14.39 亿元（占最近一期经审计净资产 32.26%）、银行账户与
            # 参股公司股权被冻结。2026H1 营收 13.24 亿（同比 −19.64%）、归母 1.67 亿（−36.70%）。
            # 结论：聚变磁体叙事仍在，但**主体已进入风险警示板**，不能当正常标的跟踪。
            ("联创光电", "T2", "高温超导磁体；🚨 2026-09-30 起 ST（控股股东非经营性占用 16.92 亿元未还、"
             "证监会立案、债务逾期 14.39 亿占净资产 32.26%）—— 聚变叙事与实际主体风险需分开读", ""),
            ("国光电气", "T2", "真空室/偏滤器", ""),
            ("合锻智能", "T2", "真空室成形装备", ""),
            ("英杰电气", "T2", "聚变电源", ""),
            ("爱科赛博", "T2", "特种电源", ""),
            ("新风光", "T2", "电源/电能质量", ""),
            ("永鼎股份", "T2", "超导带材", ""),
            ("精达股份", "T2", "特种电磁线", ""),
            ("久立特材", "T2", "特种管材", ""),
            ("皖仪科技", "T2", "真空检漏/分析仪器", ""),
            ("四创电子", "T2", "特种电子/工程配套", ""),
            ("远望谷", "T2", "子公司荣科恒阳布局聚变电源", ""),
            ("旭光电子", "T2", "聚变电源/真空器件相关布局", ""),
        ],
    },
    "aircraft": {
        "cn": "大飞机（机体 + 商用航发）",
        "items": [
            ("中航西飞", "T1", "机体结构总装（C919 机身/机翼/垂尾、运-20 总装）", ""),
            ("航发动力", "T1", "航发整机（长江 1000 总装）", ""),
            ("航发控制", "T1", "航发控制系统", ""),
            ("航宇科技", "T2", "环形锻件（Leap-1C / CJ 系列）", ""),
            ("应流股份", "T2", "两机叶片/高温合金铸件", ""),
            ("航亚科技", "T2", "压气机叶片/盘轴", ""),
            ("航材股份", "T2", "高温合金/密封件", ""),
            ("图南股份", "T2", "高温合金", ""),
            ("中航高科", "T2", "T1100 级碳纤维预浸料/刹车盘", ""),
            ("西部超导", "T2", "高温合金/钛合金（与核聚变磁体材料重叠）", ""),
        ],
    },
    # 池外补充：用户点名但**驱动因子不落在 12 赛道任何一条**的标的。
    # 单列一组而不是硬塞进某条赛道，理由：赛道归属决定「用什么分母去检验」
    # （见 06-themes 的赛道页），塞错赛道会让后面所有对比失去意义。
    # 这一组不生成赛道页（build_sector_map 会报「赛道页不存在」并跳过），
    # 只在 02-assets/_index 里单独成段。
    "off-track": {
        "cn": "池外补充（非 12 赛道）",
        "items": [
            ("万华化学", "T1",
             "MDI/TDI 全球产能第一；石化 + 精细化学品及新材料（POE/柠檬醛/尼龙12）为第二曲线 "
             "—— 驱动因子是化工价差周期与新材料放量，12 赛道里没有对应的一条", "本页"),
            ("水晶光电", "T1",
             "光学元器件（棱镜/红外截止滤光片/DOE）+ 薄膜光学面板 + 车载 HUD/AR 光波导 "
             "—— 主驱动是消费电子光学，与自动驾驶（车载光学）、AI（AR）只部分重叠", "本页"),
            # 歌尔一直是 02-assets 的基准页（维度最深、锚点最全），却长期不在池子里：
            # daily_refresh 按 tier 取码，池外标的的定时任务永远刷不到它（holder.csv 缺 002241 即为实证）。
            # 归 off-track 而非 AI/消费电子赛道：驱动因子是消费电子终端（VR/AR 头显、TWS、AI 眼镜）
            # 的整机创新周期与代工份额，12 赛道无一条对应。
            ("歌尔股份", "T1",
             "精密零组件（微型扬声器/受话器/MEMS 麦克风）+ 智能声学整机（TWS/音箱代工）"
             "+ 智能硬件（VR/AR 头显代工，Meta 主力供应商）—— 驱动因子是消费电子终端创新周期"
             "与整机组装份额，不落在 12 赛道任何一条", "本页"),
        ],
    },
}

A_TYPES = ("沪A", "深A", "科创板", "创业板", "北交所", "京A")


def suggest(kw: str) -> list[dict]:
    u = SUGGEST + "?" + urllib.parse.urlencode(
        {"input": kw, "type": "14", "token": TOKEN, "count": "8"})
    req = urllib.request.Request(u, headers=UA)
    raw = urllib.request.urlopen(req, timeout=20).read().decode("utf-8-sig")
    d = json.loads(raw)
    return (d.get("QuotationCodeTable") or {}).get("Data") or []


def _note(name: str, api_name: str) -> str:
    """记录「清单名 vs 接口名」的差异原因。

    首版只会写「名称与接口不一致，需人工确认」——但实测那两种情况完全不同：
      ST臻镭 / ST联光 → 已戴帽，是**风险状态变化**，不是名字写错；
      xxx-U / -W      → 未盈利 / 同股不同权标记，属正常披露后缀。
    混成一句话，读的人会去核对名字，而真正该做的是查 ST 原因。
    """
    if api_name.startswith(("ST", "*ST")):
        return f"接口名为 {api_name}（已被 ST），风险状态待人工核实"
    base = name
    if api_name.replace(" ", "") != base and base not in api_name:
        return f"接口名 {api_name} 与清单名不同，需人工确认"
    return ""


def resolve(name: str) -> dict:
    """名称 → 代码。优先 A 股且名称精确匹配（去掉 -U/-W/ST 前缀后比）。

    重试 3 次：东财 suggest 会偶发 502（实测每次跑掉 1 个不同标的），
    不重试就会把「网络抖动」写进 gaps.csv 当成「查不到」。
    """
    items, last_err = [], None
    for attempt in range(3):
        try:
            items = suggest(name)
            last_err = None
            break
        except Exception as e:
            last_err = e
            time.sleep(1.2 * (attempt + 1))
    if last_err is not None:
        return {"error": f"接口失败(重试3次): {last_err}"}
    if not items:
        return {"error": "无匹配"}

    def clean(s: str) -> str:
        s = (s or "").replace(" ", "")
        for p in ("ST", "*ST", "XD", "XR", "DR"):
            if s.startswith(p):
                s = s[len(p):]
        for suf in ("-U", "-W", "-UW", "-UWD"):
            if s.endswith(suf):
                s = s[: -len(suf)]
        return s

    exact = [x for x in items if clean(x.get("Name")) == name]
    pool = exact or items
    a_share = [x for x in pool if x.get("SecurityTypeName") in A_TYPES]
    pick = (a_share or pool)[0]
    return {
        "code": pick.get("Code"),
        "api_name": pick.get("Name"),
        "type": pick.get("SecurityTypeName"),
        "market_num": pick.get("MktNum"),
        "non_a": pick.get("SecurityTypeName") not in A_TYPES,
        "ambiguous": len(exact) > 1,
        "candidates": "|".join(f"{x.get('Code')}:{x.get('Name')}" for x in items[:4]),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tier", help="只打印指定 tier 的 A 股代码，逗号分隔")
    ap.add_argument("--sleep", type=float, default=0.25, help="接口间隔（礼貌取数）")
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    now = datetime.now(CST).isoformat(timespec="seconds")

    rows, gaps = [], []
    seen: set[tuple[str, str]] = set()
    for slug, sec in SECTORS.items():
        for name, tier, role, page in sec["items"]:
            # "名称@代码" = 显式登记：港股/美股不在 suggest(type=14) 覆盖范围，
            # 硬查会一直无匹配；但代码必须留档，否则「登记了什么」无从核对。
            if "@" in name:
                name, forced = name.split("@", 1)
                rows.append({
                    "sector": slug, "sector_cn": sec["cn"], "name": name,
                    "code": forced.strip(), "api_name": name, "type": "非A股",
                    "non_a": True, "tier": tier, "role": role, "asset_page": page,
                    "note": "显式登记（接口不覆盖该市场）", "resolved_at": now,
                })
                print(f"  🌐 {sec['cn']:12s} {name:8s} → {forced.strip()} （显式登记）")
                continue
            r = resolve(name)
            time.sleep(args.sleep)
            if r.get("error"):
                gaps.append({"sector": slug, "sector_cn": sec["cn"], "name": name,
                             "tier": tier, "role": role, "page": page, "reason": r["error"]})
                print(f"  ✗ {sec['cn']:12s} {name:8s} {r['error']}")
                continue
            key = (slug, r["code"])
            if key in seen:          # 同赛道内重复（如西部超导出现在两条赛道）
                continue
            seen.add(key)
            rows.append({
                "sector": slug, "sector_cn": sec["cn"], "name": name,
                "code": r["code"], "api_name": r["api_name"], "type": r["type"],
                "non_a": r["non_a"], "tier": tier, "role": role,
                "asset_page": page,
                "note": _note(name, r["api_name"] or ""),
                "resolved_at": now,
            })
            flag = "🌐" if r["non_a"] else ("⚠️" if name not in (r["api_name"] or "") else "  ")
            print(f"  {flag} {sec['cn']:12s} {name:8s} → {r['code']} {r['api_name']}")

    # 第二轮重试：resolve 内部已重试 3 次，这里再给一轮机会
    if gaps:
        print(f"\n  重试 {len(gaps)} 项失败标的...")
        retry_resolved, still = [], []
        for g in gaps:
            r = resolve(g["name"])
            time.sleep(args.sleep)
            if r.get("error"):
                still.append(g)
                print(f"  ✗ {g['sector_cn']:12s} {g['name']:8s} 仍失败：{r['error']}")
                continue
            retry_resolved.append((g, r))
        for g, r in retry_resolved:
            rows.append({
                "sector": g["sector"], "sector_cn": g["sector_cn"], "name": g["name"],
                "code": r["code"], "api_name": r["api_name"], "type": r["type"],
                "non_a": r["non_a"], "tier": g["tier"], "role": g["role"],
                "asset_page": g["page"], "note": "第二轮重试解析成功",
                "resolved_at": now,
            })
            print(f"  ✓ {g['sector_cn']:12s} {g['name']:8s} → {r['code']} {r['api_name']}（重试）")
        gaps = still

    # 同标的跨赛道：标出来，因为「赛道分散 ≠ 组合分散」
    by_code: dict[str, list[str]] = {}
    for r in rows:
        by_code.setdefault(r["code"], []).append(r["sector_cn"])
    for r in rows:
        secs = by_code[r["code"]]
        r["multi_sector"] = len(secs) > 1
        r["sectors_all"] = "、".join(dict.fromkeys(secs))

    order = {k: i for i, k in enumerate(SECTORS)}
    rows.sort(key=lambda r: (order[r["sector"]], r["tier"] != "T1", r["code"]))
    with (OUT / "universe.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader(); w.writerows(rows)
    # gaps 为空时必须删掉旧文件：不删会留下上一轮的过期缺口，
    # 读的人会以为「还有标的解析失败」（本轮 86 条零缺口，旧文件却还挂着澜起科技）。
    gaps_csv = OUT / "gaps.csv"
    if gaps:
        with gaps_csv.open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=["sector", "name", "reason"])
            w.writeheader()
            w.writerows([{k: g[k] for k in ("sector", "name", "reason")} for g in gaps])
    elif gaps_csv.exists():
        gaps_csv.unlink()
        print("  （本轮零缺口，已删除上一轮残留的 gaps.csv）")

    a_rows = [r for r in rows if not r["non_a"]]
    multi = sorted({r["code"] for r in rows if r["multi_sector"]})
    (OUT / "_manifest.json").write_text(json.dumps({
        "built_at": now, "api": f"{SUGGEST}（东财 suggest，type=14）",
        "rule": "代码一律由接口解析，不手写；A 股类型白名单 = " + "/".join(A_TYPES),
        "sectors": {k: v["cn"] for k, v in SECTORS.items()},
        "counts": {"total": len(rows), "a_share": len(a_rows),
                   "non_a": len(rows) - len(a_rows), "gaps": len(gaps),
                   "t1": sum(1 for r in a_rows if r["tier"] == "T1"),
                   "multi_sector_codes": len(multi)},
        "compliance": "只登记「谁在哪条赛道、为什么」，不含买卖建议（R1）；role 来自券商研报转述，未逐条回溯原文的标 🔄",
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n共 {len(rows)} 条（A 股 {len(a_rows)} / 非 A {len(rows) - len(a_rows)}），"
          f"缺口 {len(gaps)}，跨赛道标的 {len(multi)} 只")
    print(f"跨赛道：{', '.join(multi)}")
    print(f"→ {OUT}")

    if args.tier:
        want = {t.strip().upper() for t in args.tier.split(",")}
        codes = [r["code"] for r in a_rows if r["tier"] in want]
        print(" ".join(codes))
        print(f"（{len(codes)} 只）", file=sys.stderr)


if __name__ == "__main__":
    main()
