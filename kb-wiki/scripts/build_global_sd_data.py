#!/usr/bin/env python3
"""万华化学 全球化学制品(MDI/TDI/聚氨酯)供需平衡数据层。

数据分层（红线：不臆造连续月度序列）：
  L1 年度产能/需求/CR5 —— 研报口径，年度频率
  L2 月度出口 —— 中国海关口径，真实月度（聚合MDI 5/6/7月等）
  L3 库存/开工率 —— 截面点位（含分位），非连续序列
  L4 价格 —— 时点/区间点位，非连续月度
  L5 新增产能管线 —— 项目清单（企业/产能/投产时点）
  L6 万华自身量 —— 经营数据公告面板（季度累计差分，已在 operating_panel.json）

每条数据附 source + level + period。公开渠道拿不到的（全球月度产量/需求/库存连续序列）
明确标注需付费库（卓创/隆众/ICIS），不编造。

用法：python3 scripts/build_global_sd_data.py
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

OUT = Path("wiki/06-invest/04-meta/global-supply-demand")

SOURCES = {
    "gawin": "Gawin Research《万华化学：全球MDI寡头》2026-10-19（引买化塑研究院/西部证券/Chemical Market Analytics）",
    "jinlianchuang": "金联创《聚合MDI：中国出口量连续三个月超十万吨》2026（数据源：中国海关）",
    "mysteel": "我的钢铁网 Mysteel 纯MDI 2026年7月进出口数据分析报告 2026-08-24",
    "sgpjbg_1": "三个皮匠报告《中国聚氨酯市场分析》（引共研/GEP Research/中国聚氨酯工业协会，2026）",
    "sgpjgb_2": "三个皮匠报告《聚氨酯2026年走势图》（引国投证券聚氨酯深度/万华经营数据公告/百川盈孚，2026）",
    "sgpjgb_3": "三个皮匠报告《合成材料制造行业聚氨酯发展概况》（引GEP Research 2026-10-07/华鑫证券2026-02-27/国投证券2026-08-04）",
    "toutiao": "今日头条《全球巨头集体涨价！三井化学再扩产10万吨》2025-12（引三井化学公告）",
    "hzeyun": "慧正资讯《MDI市场60天》2026（引买化塑研究院）",
    "chem888": "化易天下《2026-10-12聚氨酯产业链重点资讯》（开工率/装置动态）",
    "huaan": "华安证券《化工20年三轮库存周期复盘》2026-09-09（库存分位）",
    "westock": "westock MCP 公告接口（万华经营数据公告，见 04-meta/triad/operating_panel.json）",
    "official": "万华化学 2025年报/2026半年报（上交所600309.SH）",
}


def build_capacity() -> dict:
    """L1 全球产能格局 + L5 新增产能管线。"""
    return {
        "meta": {"level": "L1年度 / L5项目清单", "unit": "万吨/年", "note": "多口径并存，逐条标源；CR5 86%~91% 区间而非定值"},
        "global_mdi_capacity_wt": {
            "2026_central": 1112, "2026_alt": 1155,
            "cr5_pct_range": [86, 91],
            "source": SOURCES["gawin"] + "；" + SOURCES["sgpjgb_3"],
        },
        "company_capacity_mdi": [
            {"company": "万华化学", "capacity": 450, "share_pct": 34, "note": "含福建技改；另一口径市占33%~41%", "source": SOURCES["gawin"]},
            {"company": "巴斯夫", "capacity": 210, "share_pct": 19, "note": "另一口径207", "source": SOURCES["sgpjgb_3"]},
            {"company": "科思创", "capacity": 177, "share_pct": 16, "source": SOURCES["gawin"]},
            {"company": "亨斯迈", "capacity": 137, "share_pct": 12, "source": SOURCES["gawin"]},
            {"company": "陶氏", "capacity": 111, "share_pct": 10, "source": SOURCES["gawin"]},
            {"company": "锦湖三井", "capacity": 61, "note": "2027扩至71", "source": SOURCES["toutiao"]},
            {"company": "日本东曹", "capacity": 47, "source": SOURCES["toutiao"]},
            {"company": "伊朗Karoon", "capacity": 4, "source": SOURCES["toutiao"]},
        ],
        "global_tdi_capacity_wt": {
            "2026": 368, "china_share_pct": 54.7,
            "detail": {"万华化学": 147, "巴斯夫": 92, "科思创": 67},
            "source": SOURCES["sgpjgb_3"],
        },
        "new_capacity_pipeline": [
            {"project": "万华·福建MDI技改", "capacity": 70, "timing": "2026Q2（已从80→150万吨）", "status": "已投产", "region": "中国", "source": SOURCES["official"]},
            {"project": "巴斯夫·美国盖斯马MDI", "capacity": 22, "timing": "2026Q3/Q4（38→60万吨）", "status": "投产中", "region": "美国", "source": SOURCES["gawin"]},
            {"project": "锦湖三井·韩国丽水MDI", "capacity": 10, "timing": "2027-05（61→71万吨）", "status": "在建", "region": "韩国", "source": SOURCES["toutiao"]},
            {"project": "科思创·上海MDI", "capacity": 66, "timing": "2030年前后（规划）", "status": "规划", "region": "中国", "source": SOURCES["gawin"]},
            {"project": "科思创·阿联酋MDI", "capacity": 66, "timing": "2030年前后（规划）", "status": "规划", "region": "阿联酋", "source": SOURCES["gawin"]},
        ],
        "new_capacity_2026_2028_total_wt": {
            "total": 112, "china_share_wt": 80,
            "note": "2026-2028新增112万吨，其中中国80万吨（万华福建占70）；2027-2029增量有限（锦湖10万吨）",
            "source": SOURCES["sgpjgb_2"] + "；" + SOURCES["chem888"],
        },
        "capacity_exit_europe": {
            "wt_range": [70, 110], "note": "巴斯夫/科思创/亨斯迈计划2026-2027关停欧洲70-110万吨；韩国OCI 2026-12-18永久终止TDI 5万吨",
            "source": SOURCES["huaan"] + "；" + SOURCES["chem888"],
        },
    }


def build_balance() -> dict:
    """L1 年度供需 + L2 月度出口 + L3 库存开工率。"""
    return {
        "meta": {
            "level": "L1年度 / L2月度出口 / L3截面",
            "boundary": "全球月度产量/需求/库存连续序列=卓创/隆众/ICIS付费数据，公开渠道无；"
                        "本表只放公开的年度口径 + 真实月度出口 + 库存截面，不臆造连续月度供需。",
        },
        "annual_supply_demand": {
            "global_mdi_demand_wt": [
                {"year": 2024, "demand": 730, "yoy_pct": 0, "source": SOURCES["gawin"]},
                {"year": 2025, "demand": 760, "yoy_pct": 4.1, "note": "E", "source": SOURCES["gawin"]},
                {"year": 2026, "demand": 780, "yoy_pct": 2.6, "note": "E；另一口径消费基数894万吨/902万吨(CAGR约5%)", "source": SOURCES["gawin"] + "；" + SOURCES["sgpjgb_2"]},
            ],
            "global_mdi_gap_wt": [
                {"year": 2026, "gap": 22}, {"year": 2027, "gap": 22}, {"year": 2028, "gap": 61},
            ],
            "gap_note": "供需缺口逐年扩大（2028达61万吨），口径为国投证券，与'供需缺口'定义需原始报告确认；来源=" + SOURCES["sgpjgb_2"],
            "downstream_mix": {"硬泡": 55, "CASE": 25, "note": "全球口径；国内聚合MDI：冰箱冰柜52%/建筑保温27%/汽车7%"},
        },
        "monthly_export_polymer_mdi": [
            {"month": "2026-05", "wt": 10.08, "yoy_pct": 49.01, "source": SOURCES["jinlianchuang"]},
            {"month": "2026-06", "wt": 10.9, "yoy_pct": 56.4, "source": SOURCES["jinlianchuang"]},
            {"month": "2026-07", "wt": 10.2, "yoy_pct": 59.16, "source": SOURCES["jinlianchuang"]},
        ],
        "export_cumulative": {
            "polymer_mdi_1_7_wt": 60.71, "polymer_mdi_1_7_yoy_pct": 27.41,
            "pure_mdi_1_7_wt": 7.31, "pure_mdi_1_7_yoy_pct": 0.07,
            "pure_mdi_2026_07_wt": 0.9133, "pure_mdi_2026_07_avg_usd_t": 2178.97,
            "region_mix_pct": {"亚洲": 36, "欧洲": 30, "非洲中东": 19, "南美": 9, "北美": 5},
            "note": "出口从美国转向荷兰/土耳其/比利时；北美占比降5pct",
            "source": SOURCES["jinlianchuang"] + "；" + SOURCES["mysteel"] + "；" + SOURCES["gawin"],
        },
        "inventory_snapshot": [
            {"date": "2026-09", "wt": 6.4, "percentile_pct": 13.6, "basis": "国内MDI库存/2020年以来分位", "source": SOURCES["huaan"]},
            {"date": "2026年初", "wt": 8.3, "basis": "MDI库存", "source": SOURCES["sgpjgb_3"]},
            {"date": "2026年中", "wt": 7.8, "basis": "MDI库存/历年同期低位", "source": SOURCES["sgpjgb_3"]},
            {"date": "2026-10", "basis": "社会库存整体低位/贸易商低价惜售", "source": SOURCES["chem888"]},
            {"date": "2026-10", "basis": "纯苯江苏港口库存5.3万吨(绝对低位)", "source": SOURCES["chem888"]},
        ],
        "utilization_snapshot": [
            {"date": "2026-10-12", "product": "纯MDI", "rate_pct": 62, "source": SOURCES["chem888"]},
            {"date": "2026-10-12", "product": "聚合MDI", "rate_pct": 62, "source": SOURCES["chem888"]},
            {"date": "2026-10-12", "product": "TDI(卓创口径)", "rate_pct": 76.18, "source": SOURCES["chem888"]},
            {"date": "2026-05", "product": "MDI行业", "rate_pct": 90, "note": "高负荷运行", "source": SOURCES["mysteel"]},
        ],
        "china_polyurethane_annual": {
            "2025_output_wt": 1470, "2025_output_yoy_pct": 7.6,
            "2025_consumption_wt": 1240, "2025_consumption_yoy_pct": 4.6,
            "2025_sales_ratio_pct": 84.4,
            "2026_capacity_wt": 4800, "2026_capacity_yoy_pct": 6.5,
            "note": "产销率<1=产能过剩，过剩部分靠出口消化",
            "source": SOURCES["sgpjbg_1"],
        },
    }


def build_price() -> dict:
    """L4 价格点位（非连续月度）。"""
    return {
        "meta": {"level": "L4时点/区间点位", "boundary": "公开只有时点与均价点位，连续日/月基准价需生意社会员或卓创/隆众付费；不臆造逐月序列"},
        "polymer_mdi_2026": [
            {"period": "年初", "price": 14000, "note": "另一口径13900", "source": SOURCES["gawin"]},
            {"period": "2026-04高点", "price": 20700, "source": SOURCES["gawin"]},
            {"period": "2026-05", "price": 18700, "note": "较年初+32%", "source": SOURCES["sgpjgb_2"]},
            {"period": "2026-07", "price": 17450, "source": SOURCES["gawin"]},
            {"period": "2026-08", "price": 17800, "note": "价差处2010年以来71%分位", "source": SOURCES["sgpjbg_1"]},
            {"period": "2026-10", "price": 18400, "note": "区间18300-18500", "source": SOURCES["gawin"]},
            {"period": "2026-12-02", "price": 18166.67, "note": "生意社参考价/90天+4.61%", "source": "生意社价格快讯 stock.100ppi.com/detail_chance-120821.html"},
        ],
        "pure_mdi_2026": [
            {"period": "2025-06", "price": 17000, "source": SOURCES["gawin"]},
            {"period": "2026-05", "price": 24200, "note": "较年初+34%", "source": SOURCES["sgpjgb_2"]},
            {"period": "2026H1均价", "price": 21600, "source": SOURCES["gawin"]},
            {"period": "2026Q2均价", "price": 22563, "note": "同比+30%/环比+19%", "source": SOURCES["gawin"]},
        ],
        "tdi_2026": [
            {"period": "2026-05", "price": 16500, "note": "较年初+14%", "source": SOURCES["sgpjgb_2"]},
            {"period": "2026年内高点", "price": 20650, "source": SOURCES["sgpjbg_1"]},
            {"period": "2026年内低点", "price": 14000, "source": SOURCES["sgpjbg_1"]},
        ],
        "spread_2026": {
            "mdi_avg_spread": 12300, "mdi_avg_spread_yoy_pct": 5, "mdi_peak_spread": 16000,
            "polymer_mdi_spread_08": 9552, "polymer_mdi_spread_pctile": 71,
            "pure_mdi_spread_08": 12827, "pure_mdi_spread_pctile": 73,
            "tdi_avg_spread": 11000, "tdi_avg_spread_yoy_pct": 26,
            "wh_fully_loaded_cost_2026Q2": 8895,
            "sensitivity": "MDI每涨1000元/吨→净利+25.7亿；TDI每涨1000元/吨→净利+9.6亿",
            "source": SOURCES["sgpjbg_1"] + "；" + SOURCES["sgpjgb_2"],
        },
        "business_price_quote_2026_12_03": {
            "note": "生意社MDI企业报价中心（plist-1-823-1），非基准价；只做当前报价参考",
            "url": "https://www.100ppi.com/mprice/plist-1-823-1.html",
        },
    }


def build_wanhua_volume() -> dict:
    """L6 万华自身量：引用经营数据公告面板（季度，非月度）。"""
    return {
        "meta": {"level": "L6季度（公告累计差分）", "boundary": "公司只按季度披露经营数据，无月度产量/销量；引用 operating_panel.json"},
        "source_file": "wiki/06-invest/04-meta/triad/operating_panel.json",
        "fetch_script": "scripts/fetch_wh_operating_panel.py",
        "note": "聚氨酯系列产量/销量（万吨）、纯MDI/聚合MDI/TDI均价、原料均价，16期公告差分出单季",
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    payload = {
        "meta": {
            "generated": date.today().isoformat(),
            "subject": "万华化学 全球化学制品(MDI/TDI/聚氨酯)每月产量/需求/库存/销量/价格 + 新增产能",
            "red_line": "全球月度产量/需求/库存连续序列属卓创/隆众/ICIS付费数据，公开渠道只有年度口径+真实月度出口+库存截面+价格点位；"
                        "本库严格分层标注，不臆造连续月度序列。",
            "levels": {
                "L1": "年度产能/需求/CR5（研报口径）",
                "L2": "月度出口（中国海关，真实月度）",
                "L3": "库存/开工率截面点位（含分位）",
                "L4": "价格时点/区间点位",
                "L5": "新增产能项目清单",
                "L6": "万华自身量（季度公告差分）",
            },
            "sources": SOURCES,
        },
        "capacity": build_capacity(),
        "balance": build_balance(),
        "price": build_price(),
        "wanhua_volume": build_wanhua_volume(),
    }
    p = OUT / "global-sd.json"
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"落盘 {p}  {p.stat().st_size} 字节")


if __name__ == "__main__":
    main()
