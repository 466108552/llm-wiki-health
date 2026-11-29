# -*- coding: utf-8 -*-
"""交易台账-复盘闭环.xlsx 生成器 (P0+P1)
只读原件不动；新建独立工作簿，落 01-portfolio (L5 个人事实域)。
"""
import sys
import subprocess
from datetime import date

try:
    import openpyxl
except ImportError:
    subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet", "openpyxl>=3.1.0"])
    import openpyxl

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.utils import get_column_letter

OUT = "/Users/mozw/Documents/githup/llm-wiki-health/kb-wiki/wiki/06-invest/01-portfolio/交易台账-复盘闭环.xlsx"
TODAY = date(2026, 11, 29)


def xl_color(css_hex: str) -> str:
    value = css_hex.removeprefix("#").upper()
    if len(value) != 6:
        raise ValueError(f"Expected #RRGGBB, got: {css_hex}")
    return "FF" + value


# 商务蓝配色
XL_PRIMARY = xl_color("#4472C4")     # 表头底
XL_PRIMARY_DARK = xl_color("#2F5597")  # 标题/强调底
XL_HEADER_FONT = xl_color("#FFFFFF")
XL_INPUT = xl_color("#D9E2F3")       # 输入浅底
XL_CALC = xl_color("#F2F2F2")        # 计算浅灰
XL_WARN_BG = xl_color("#FFC7CE")
XL_WARN_FT = xl_color("#9C0006")
XL_GOOD_BG = xl_color("#C6EFCE")
XL_GOOD_FT = xl_color("#006100")
# A股习惯：涨(盈利)红、跌(亏损)绿 —— 仅用于盈亏/收益率列
XL_UP_FT = xl_color("#9C0006")
XL_DOWN_FT = xl_color("#006100")
XL_BORDER = xl_color("#BFBFBF")
XL_NOTE = xl_color("#595959")

F_TITLE = Font(name="微软雅黑", size=14, bold=True, color=XL_HEADER_FONT)
F_SUB = Font(name="微软雅黑", size=9, color=XL_HEADER_FONT)
F_HEAD = Font(name="微软雅黑", size=10, bold=True, color=XL_HEADER_FONT)
F_BODY = Font(name="微软雅黑", size=10)
F_CALC = Font(name="微软雅黑", size=10, color=XL_NOTE)
F_KPI_NAME = Font(name="微软雅黑", size=10, bold=True, color=XL_HEADER_FONT)
F_KPI_VAL = Font(name="微软雅黑", size=16, bold=True, color=XL_PRIMARY_DARK)
F_NOTE = Font(name="微软雅黑", size=9, color=XL_NOTE)

FILL_TITLE = PatternFill("solid", fgColor=XL_PRIMARY_DARK)
FILL_HEAD = PatternFill("solid", fgColor=XL_PRIMARY)
FILL_INPUT = PatternFill("solid", fgColor=XL_INPUT)
FILL_CALC = PatternFill("solid", fgColor=XL_CALC)
FILL_WARN = PatternFill("solid", fgColor=XL_WARN_BG)
FILL_GOOD = PatternFill("solid", fgColor=XL_GOOD_BG)

AL_C = Alignment(horizontal="center", vertical="center", wrap_text=True)
AL_L = Alignment(horizontal="left", vertical="center", wrap_text=True)
AL_R = Alignment(horizontal="right", vertical="center")
THIN = Side(style="thin", color=XL_BORDER)
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

MONEY = '¥#,##0.00'
PCT = '0.00%'
NUM2 = '0.00'
DATE_FMT = 'yyyy-mm-dd'
INT = '#,##0'

wb = Workbook()
wb.properties.title = "交易台账-复盘闭环"
wb.properties.creator = "WorkBuddy"


def title_bar(ws, text, last_col, sub=None):
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=last_col)
    c = ws.cell(1, 1, text)
    c.font = F_TITLE
    c.fill = FILL_TITLE
    c.alignment = AL_C
    ws.row_dimensions[1].height = 28
    if sub:
        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=last_col)
        c2 = ws.cell(2, 1, sub)
        c2.font = F_SUB
        c2.fill = FILL_TITLE
        c2.alignment = AL_C
        ws.row_dimensions[2].height = 18


def set_header(ws, row, headers):
    for i, h in enumerate(headers, start=1):
        c = ws.cell(row, i, h)
        c.font = F_HEAD
        c.fill = FILL_HEAD
        c.alignment = AL_C
        c.border = BORDER


def style_row(ws, row, col_count, input_cols=None, calc_cols=None):
    input_cols = input_cols or set()
    calc_cols = calc_cols or set()
    for i in range(1, col_count + 1):
        c = ws.cell(row, i)
        c.font = F_BODY
        c.border = BORDER
        c.alignment = AL_C
        if i in input_cols:
            c.fill = FILL_INPUT
        elif i in calc_cols:
            c.fill = FILL_CALC
            c.font = F_CALC


def add_dv(ws, formula, cell_range, prompt):
    dv = DataValidation(type="list", formula1=formula, allow_blank=True)
    dv.error = "请从下拉列表选择"
    dv.errorTitle = "输入不合法"
    dv.prompt = prompt
    dv.promptTitle = "填写说明"
    ws.add_data_validation(dv)
    dv.add(cell_range)


# ============================================================
# Sheet: 参数与说明 (先建，其它 sheet 引用它)
# ============================================================
ws_p = wb.create_sheet("参数与说明")
set_header(ws_p, 1, ["参数/口径", "值", "单位", "数据时点", "说明"])
params = [
    ("账户初始资金", 100000, "¥(CNY)", TODAY, "用于收益率/最大回撤分母；请按实际修改(蓝底可填)"),
    ("沪深300基准收益率", 0.0, "%", TODAY, "同期基准收益，超额收益=账户收益率-此值；填小数如0.035"),
    ("单笔风险R", 0.015, "%", TODAY, "单笔最大可亏占账户比例，建议0.01~0.02"),
    ("单票仓位上限", 0.15, "%", TODAY, "组合约束：单票≤15%"),
    ("单行业仓位上限", 0.30, "%", TODAY, "组合约束：单行业≤30%"),
    ("回撤降档阈值", 0.10, "%", TODAY, "账户回撤>10%自动降一档(风险R减半)"),
    ("评分卡入选阈值", 7, "分", TODAY, "5维×2分满分10，≥7进候选"),
]
for r, (name, val, unit, tp, note) in enumerate(params, start=2):
    ws_p.cell(r, 1, name)
    ws_p.cell(r, 2, val)
    ws_p.cell(r, 3, unit)
    ws_p.cell(r, 4, tp)
    ws_p.cell(r, 5, note)
    style_row(ws_p, r, 5, input_cols={2})
    ws_p.cell(r, 1).font = F_HEAD
    ws_p.cell(r, 1).fill = FILL_HEAD
    ws_p.cell(r, 4).number_format = DATE_FMT
    ws_p.cell(r, 5).alignment = AL_L
    if unit == "%":
        ws_p.cell(r, 2).number_format = PCT
    elif unit.startswith("¥"):
        ws_p.cell(r, 2).number_format = MONEY
    else:
        ws_p.cell(r, 2).number_format = INT

# 说明区
note_start = 11
ws_p.cell(note_start, 1, "【口径与红线说明】").font = Font(name="微软雅黑", size=11, bold=True, color=XL_PRIMARY_DARK)
notes = [
    "1. 本工作簿为个人交易记录与复盘工具，所有价格/目标价均为本人决策记录，不构成任何投资建议(投资域红线 R1)。",
    "2. 数值三件套(R3)：所有金额单位为 ¥(CNY)、比率为%；数据时点以表中「买入/卖出日期」或参数页「数据时点」为准。",
    "3. 收益率色标遵循 A 股习惯：盈利/正收益=红字，亏损/负收益=绿字；通用状态(命中否决/达标)另用红底/绿底。",
    "4. 一票否决的 4 条判定项为待确认草案(商誉/应收占比>30%、非标审计、连亏两年或ST、6个月内大额解禁)，请按你的实际口径改。",
    "5. 评分卡 5 维的「2分标准」为可编辑草案，请按你的实际口径改写后使用。",
    "6. 台账预留 5 行录入区(第4~8行)；需扩展时复制第8行(含公式)向下填充，看板/KPI 统计范围已预留至第103行。",
    "7. 复盘看板 5 数口径：胜率=盈利笔数/已平仓笔数；盈亏比=平均盈利/平均亏损；期望R=平均R倍数；最大回撤=台账回撤最小值/账户资金；超额收益=账户收益率-沪深300收益率。",
    "8. 同业估值：EV/EBITDA 在净利润为负时显示「剔除」不排序；净负债/EBITDA 看杠杆；E/P 改为 E/P+增长率(成长股不再被误判低估)。",
    "9. 仓位预算：单笔仓位%=R%÷止损距离%，止损距离用 ATR(20)×2；再受单票15%/单行业30%上限与回撤降档约束。",
]
for i, t in enumerate(notes):
    r = note_start + 1 + i
    ws_p.merge_cells(start_row=r, start_column=1, end_row=r, end_column=5)
    c = ws_p.cell(r, 1, t)
    c.font = F_NOTE
    c.alignment = AL_L
    ws_p.row_dimensions[r].height = 30
for col, w in {"A": 22, "B": 16, "C": 12, "D": 14, "E": 60}.items():
    ws_p.column_dimensions[col].width = w
ws_p.freeze_panes = "A2"

# 参数别名(公式引用用)
P_FUND = "'参数与说明'!$B$2"
P_HS300 = "'参数与说明'!$B$3"
P_R = "'参数与说明'!$B$4"
P_STOCK_CAP = "'参数与说明'!$B$5"
P_IND_CAP = "'参数与说明'!$B$6"
P_DD_TRIGGER = "'参数与说明'!$B$7"
P_SCORE_TH = "'参数与说明'!$B$8"

# ============================================================
# Sheet: 交易台账
# ============================================================
ws_t = wb.create_sheet("交易台账")
LEDGER_HDRS = [
    "序号", "买入日期", "代码", "名称", "类型", "分析结论出处", "买入理由(一句话论点)", "触发信号",
    "买入价(¥)", "股数", "买入金额(¥)", "仓位%", "止损价(¥)", "目标价(¥)", "卖出日期", "卖出价(¥)",
    "卖出原因", "持有天数", "盈亏额(¥)", "盈亏%", "R倍数", "错因", "累计盈亏(¥)", "回撤(¥)", "备注",
]
set_header(ws_t, 3, LEDGER_HDRS)
DATA_START, DATA_RESERVE_END, DATA_STAT_END = 4, 8, 103
INPUT_COLS = {2, 3, 4, 5, 6, 7, 8, 9, 10, 13, 14, 15, 16, 17, 22, 25}
CALC_COLS = {1, 11, 12, 18, 19, 20, 21, 23, 24}
for r in range(DATA_START, DATA_RESERVE_END + 1):
    style_row(ws_t, r, len(LEDGER_HDRS), input_cols=INPUT_COLS, calc_cols=CALC_COLS)
    ws_t.cell(r, 1, f'=IF(B{r}="","",ROW()-3)')
    ws_t.cell(r, 11, f'=IF(OR(I{r}="",J{r}=""),"",I{r}*J{r})')
    ws_t.cell(r, 12, f'=IF(OR(K{r}="",{P_FUND}=0),"",K{r}/{P_FUND})')
    ws_t.cell(r, 18, f'=IF(OR(B{r}="",O{r}=""),"",O{r}-B{r})')
    ws_t.cell(r, 19, f'=IF(OR(P{r}="",I{r}="",J{r}=""),"",(P{r}-I{r})*J{r})')
    ws_t.cell(r, 20, f'=IF(OR(P{r}="",I{r}="",I{r}=0),"",(P{r}-I{r})/I{r})')
    ws_t.cell(r, 21, f'=IF(OR(P{r}="",I{r}="",M{r}="",I{r}-M{r}=0),"",(P{r}-I{r})/(I{r}-M{r}))')
    ws_t.cell(r, 23, f'=IF(S{r}="","",SUM($S${DATA_START}:S{r}))')
    ws_t.cell(r, 24, f'=IF(W{r}="","",W{r}-MAX($W${DATA_START}:W{r}))')
    for col in (2, 15):
        ws_t.cell(r, col).number_format = DATE_FMT
    for col in (9, 11, 13, 14, 16, 19, 23, 24):
        ws_t.cell(r, col).number_format = MONEY
    for col in (12, 20):
        ws_t.cell(r, col).number_format = PCT
    for col in (18, 21):
        ws_t.cell(r, col).number_format = NUM2
    ws_t.cell(r, 7).alignment = AL_L
    ws_t.cell(r, 8).alignment = AL_L
    ws_t.cell(r, 25).alignment = AL_L

add_dv(ws_t, '"价值,成长,周期"', f"E{DATA_START}:E{DATA_RESERVE_END}", "按分析结论选：价值/成长/周期")
add_dv(ws_t, '"止损,止盈,逻辑破坏,换股"', f"Q{DATA_START}:Q{DATA_RESERVE_END}", "卖出原因")
add_dv(ws_t, '"选股错,择时错,仓位错,纪律错,没错"', f"V{DATA_START}:V{DATA_RESERVE_END}", "错因归类")

# A股色标：盈亏额(19)/盈亏%(20)/R倍数(21) 正红负绿
for col in ("S", "T", "U"):
    rng = f"{col}{DATA_START}:{col}{DATA_STAT_END}"
    ws_t.conditional_formatting.add(rng, CellIsRule(operator="greaterThan", formula=["0"], font=Font(color=XL_UP_FT)))
    ws_t.conditional_formatting.add(rng, CellIsRule(operator="lessThan", formula=["0"], font=Font(color=XL_DOWN_FT)))

widths_t = {"A": 6, "B": 13, "C": 10, "D": 12, "E": 9, "F": 24, "G": 32, "H": 24, "I": 12, "J": 9,
            "K": 14, "L": 9, "M": 12, "N": 12, "O": 13, "P": 12, "Q": 12, "R": 10, "S": 14, "T": 10,
            "U": 10, "V": 11, "W": 14, "X": 13, "Y": 30}
for col, w in widths_t.items():
    ws_t.column_dimensions[col].width = w
ws_t.freeze_panes = "C4"
ws_t.auto_filter.ref = f"A3:Y{DATA_RESERVE_END}"
ws_t.row_dimensions[3].height = 32

# ============================================================
# Sheet: 复盘看板
# ============================================================
ws_d = wb.create_sheet("复盘看板", 0)
title_bar(ws_d, "交易复盘看板 · 月底 5 数", 10,
          sub=f"数据时点：{TODAY.isoformat()} ｜ 口径见「参数与说明」｜ 盈利红/亏损绿(A股习惯)")
kpi_names = ["胜率", "盈亏比", "期望R", "最大回撤", "超额收益 vs 沪深300"]
for idx, name in enumerate(kpi_names):
    c1 = idx * 2 + 1
    c2 = c1 + 1
    ws_d.merge_cells(start_row=4, start_column=c1, end_row=4, end_column=c2)
    ws_d.merge_cells(start_row=5, start_column=c1, end_row=5, end_column=c2)
    nc = ws_d.cell(4, c1, name)
    nc.font = F_KPI_NAME
    nc.fill = FILL_HEAD
    nc.alignment = AL_C
    vc = ws_d.cell(5, c1)
    vc.font = F_KPI_VAL
    vc.fill = FILL_CALC
    vc.alignment = AL_C
    vc.border = BORDER
ws_d.row_dimensions[4].height = 22
ws_d.row_dimensions[5].height = 34

# 辅助计算区 A8:B17
ws_d.cell(7, 1, "【辅助计算 · 数据来源：交易台账】").font = Font(name="微软雅黑", size=11, bold=True, color=XL_PRIMARY_DARK)
S = f"'交易台账'!$S${DATA_START}:$S${DATA_STAT_END}"
O = f"'交易台账'!$O${DATA_START}:$O${DATA_STAT_END}"
U = f"'交易台账'!$U${DATA_START}:$U${DATA_STAT_END}"
X = f"'交易台账'!$X${DATA_START}:$X${DATA_STAT_END}"
aux = [
    ("已平仓笔数", f"=COUNT({O})", INT),
    ("盈利笔数", f'=COUNTIF({S},">0")', INT),
    ("亏损笔数", f'=COUNTIF({S},"<0")', INT),
    ("平均盈利(¥)", f'=IF(B9=0,"",AVERAGEIF({S},">0"))', MONEY),
    ("平均亏损(¥)", f'=IF(B10=0,"",ABS(AVERAGEIF({S},"<0")))', MONEY),
    ("累计盈亏(¥)", f"=SUM({S})", MONEY),
    ("最大回撤额(¥)", f"=MIN({X})", MONEY),
    ("账户收益率", f'=IF(OR({P_FUND}=0,B13=""),"",B13/{P_FUND})', PCT),
    ("沪深300收益率", f"={P_HS300}", PCT),
    ("超额收益", '=IF(OR(B15="",B16=""),"",B15-B16)', PCT),
]
for i, (name, formula, fmt) in enumerate(aux, start=8):
    ws_d.cell(i, 1, name).font = F_HEAD
    ws_d.cell(i, 1).fill = FILL_HEAD
    ws_d.cell(i, 1).alignment = AL_L
    ws_d.cell(i, 2, formula).font = F_CALC
    ws_d.cell(i, 2).fill = FILL_CALC
    ws_d.cell(i, 2).number_format = fmt
    ws_d.cell(i, 2).alignment = AL_R
    for col in (1, 2):
        ws_d.cell(i, col).border = BORDER

# KPI 值
ws_d["A5"] = '=IF(B8=0,"",B9/B8)'
ws_d["A5"].number_format = PCT
ws_d["C5"] = '=IF(OR(B11="",B12="",B12=0),"",B11/B12)'
ws_d["C5"].number_format = NUM2
ws_d["E5"] = f'=IF(B8=0,"",AVERAGE({U}))'
ws_d["E5"].number_format = NUM2
ws_d["G5"] = f'=IF(OR(B14="",{P_FUND}=0),"",ABS(B14)/{P_FUND})'
ws_d["G5"].number_format = PCT
ws_d["I5"] = "=B17"
ws_d["I5"].number_format = PCT
# 盈亏类 KPI 正红负绿(A股习惯)；最大回撤单独按阈值着色(超阈值警示红)
for cell in ("A5", "C5", "E5", "I5"):
    ws_d.conditional_formatting.add(cell, CellIsRule(operator="greaterThan", formula=["0"], font=Font(color=XL_UP_FT, size=16, bold=True)))
    ws_d.conditional_formatting.add(cell, CellIsRule(operator="lessThan", formula=["0"], font=Font(color=XL_DOWN_FT, size=16, bold=True)))
ws_d.conditional_formatting.add("G5", CellIsRule(operator="greaterThan", formula=[f"{P_DD_TRIGGER}"], fill=FILL_WARN, font=Font(color=XL_WARN_FT, size=16, bold=True)))
ws_d.conditional_formatting.add("G5", CellIsRule(operator="lessThanOrEqual", formula=[f"{P_DD_TRIGGER}"], fill=FILL_GOOD, font=Font(color=XL_GOOD_FT, size=16, bold=True)))

ws_d.cell(20, 1, "【5 数怎么读】").font = Font(name="微软雅黑", size=11, bold=True, color=XL_PRIMARY_DARK)
reads = [
    "胜率 < 50% 且盈亏比 < 1.5 → 分析/择时系统性偏差，先停手复盘，不要加仓摊平。",
    "期望R ≤ 0 → 即使有胜率也在亏钱；检查止损距离与仓位是否失衡(止损过近被反复扫)。",
    "最大回撤 > 10% → 触发降档：单笔风险R减半；连续两月为负 → 暂停实盘。",
    "超额收益为负 → 折价研究未转化为超额，回到「同业估值」核对是否买在历史PE高分位。",
    "错因分布看「交易台账」V列：选股错多=分析体系问题；纪律错多=执行问题，分开整治。",
]
for i, t in enumerate(reads):
    r = 21 + i
    ws_d.merge_cells(start_row=r, start_column=1, end_row=r, end_column=10)
    c = ws_d.cell(r, 1, t)
    c.font = F_NOTE
    c.alignment = AL_L
    ws_d.row_dimensions[r].height = 22
for col in range(1, 11):
    ws_d.column_dimensions[get_column_letter(col)].width = 14
ws_d.column_dimensions["A"].width = 20
ws_d.freeze_panes = "A3"

# ============================================================
# Sheet: 一票否决
# ============================================================
ws_v = wb.create_sheet("一票否决")
set_header(ws_v, 1, ["序号", "否决项(草案)", "判定标准", "核验结果", "数据来源", "备注"])
VETO = [
    ("商誉/应收占比异常", "商誉占净资产>30% 或 应收账款占营收>50%", "待核"),
    ("非标审计意见", "保留/无法表示/否定意见", "待核"),
    ("连续两年亏损 / ST", "连续两个会计年度亏损，或被实施 ST/*ST", "待核"),
    ("6个月内大额解禁", "未来6个月存在大额限售解禁或重要股东减持公告", "待核"),
]
for r, (name, std, res) in enumerate(VETO, start=2):
    ws_v.cell(r, 1, r - 1)
    ws_v.cell(r, 2, name)
    ws_v.cell(r, 3, std)
    ws_v.cell(r, 4, res)
    style_row(ws_v, r, 6, input_cols={4, 5})
    ws_v.cell(r, 2).alignment = AL_L
    ws_v.cell(r, 3).alignment = AL_L
    ws_v.cell(r, 6).alignment = AL_L
add_dv(ws_v, '"是,否,待核"', "D2:D5", "命中填「是」即剔除；未核填「待核」")
ws_v.conditional_formatting.add("D2:D5", FormulaRule(formula=['D2="是"'], fill=FILL_WARN, font=Font(color=XL_WARN_FT)))
ws_v.conditional_formatting.add("D2:D5", FormulaRule(formula=['D2="否"'], fill=FILL_GOOD, font=Font(color=XL_GOOD_FT)))
ws_v.cell(7, 1, "命中数").font = F_HEAD
ws_v.cell(7, 1).fill = FILL_HEAD
ws_v.cell(7, 2, '=COUNTIF(D2:D5,"是")').fill = FILL_CALC
ws_v.cell(8, 1, "结论").font = F_HEAD
ws_v.cell(8, 1).fill = FILL_HEAD
ws_v.merge_cells("B8:F8")
ws_v.cell(8, 2, '=IF(B7>0,"❌ 一票否决，剔除","✅ 通过否决项，进入评分卡")')
ws_v.cell(8, 2).fill = FILL_CALC
ws_v.cell(8, 2).font = Font(name="微软雅黑", size=11, bold=True)
for col, w in {"A": 8, "B": 24, "C": 46, "D": 12, "E": 26, "F": 26}.items():
    ws_v.column_dimensions[col].width = w
ws_v.freeze_panes = "A2"

# ============================================================
# Sheet: 评分卡
# ============================================================
ws_s = wb.create_sheet("评分卡")
set_header(ws_s, 1, ["维度", "2分标准(可改)", "1分标准", "0分标准", "得分(0-2)", "得分依据", "结论出处"])
SCORE = [
    ("行业景气与地位", "行业景气上行且公司市占率前三/技术领先", "景气平稳，地位中游", "景气下行或边缘化"),
    ("财务质量(ROE)", "ROE≥15% 且连续3年稳定或上升", "ROE 8%~15%", "ROE<8% 或剧烈波动"),
    ("营收利润现金流同向", "三者同向增长且经营现金流≥净利润", "两项同向，一项背离", "背离或现金流持续为负"),
    ("估值位置", "自身历史PE分位<30% 且低于同业中位", "分位30%~60%", "分位>60% 或显著高于同业"),
    ("技术面与比价", "站上关键均线+量价配合+板块相对强度为正", "一项占优其余中性", "破位且板块相对强度为负"),
]
for r, (dim, s2, s1, s0) in enumerate(SCORE, start=2):
    ws_s.cell(r, 1, dim)
    ws_s.cell(r, 2, s2)
    ws_s.cell(r, 3, s1)
    ws_s.cell(r, 4, s0)
    ws_s.cell(r, 6, "")
    ws_s.cell(r, 7, "")
    style_row(ws_s, r, 7, input_cols={5, 6, 7})
    for col in (2, 3, 4, 6, 7):
        ws_s.cell(r, col).alignment = AL_L
add_dv(ws_s, '"0,1,2"', "E2:E6", "按2分/1分/0分标准打分")
ws_s.cell(8, 1, "总分").font = F_HEAD
ws_s.cell(8, 1).fill = FILL_HEAD
ws_s.cell(8, 2, "=SUM(E2:E6)").fill = FILL_CALC
ws_s.cell(8, 2).font = Font(name="微软雅黑", size=12, bold=True)
ws_s.cell(9, 1, "入选阈值").font = F_HEAD
ws_s.cell(9, 1).fill = FILL_HEAD
ws_s.cell(9, 2, f"={P_SCORE_TH}").fill = FILL_CALC
ws_s.cell(10, 1, "结论").font = F_HEAD
ws_s.cell(10, 1).fill = FILL_HEAD
ws_s.merge_cells("B10:G10")
ws_s.cell(10, 2, '=IF(COUNT(E2:E6)<5,"⚠ 评分未完成",IF(AND(B8>=B9,\'一票否决\'!B8="✅ 通过否决项，进入评分卡"),"✅ 进候选","❌ 不进候选"))')
ws_s.cell(10, 2).fill = FILL_CALC
ws_s.cell(10, 2).font = Font(name="微软雅黑", size=11, bold=True)
ws_s.conditional_formatting.add("B10", FormulaRule(formula=['ISNUMBER(SEARCH("进候选",B10))'], fill=FILL_GOOD, font=Font(color=XL_GOOD_FT)))
ws_s.cell(12, 1, "【页面底部结论 · 必填】").font = Font(name="微软雅黑", size=11, bold=True, color=XL_PRIMARY_DARK)
ws_s.cell(13, 1, "买入区间(¥)")
ws_s.cell(13, 2, "")
ws_s.cell(14, 1, "失效条件")
ws_s.cell(14, 2, "")
for r in (13, 14):
    ws_s.cell(r, 1).font = F_HEAD
    ws_s.cell(r, 1).fill = FILL_HEAD
    ws_s.merge_cells(start_row=r, start_column=2, end_row=r, end_column=7)
    ws_s.cell(r, 2).fill = FILL_INPUT
    ws_s.cell(r, 2).alignment = AL_L
    ws_s.row_dimensions[r].height = 26
for col, w in {"A": 22, "B": 38, "C": 28, "D": 28, "E": 12, "F": 30, "G": 24}.items():
    ws_s.column_dimensions[col].width = w
ws_s.freeze_panes = "A2"

# ============================================================
# Sheet: 同业估值
# ============================================================
ws_e = wb.create_sheet("同业估值")
set_header(ws_e, 1, ["同业组", "代码", "名称", "市值(亿¥)", "净债务(亿¥)", "EBITDA(亿¥)", "净利润(亿¥)",
                     "PE(TTM)", "历史PE分位", "EV/EBITDA", "净负债/EBITDA", "E/P", "增长率", "E/P+增长率", "备注"])
E_START, E_END = 2, 16
E_INPUT = {1, 2, 3, 4, 5, 6, 7, 8, 9, 13, 15}
for r in range(E_START, E_END + 1):
    style_row(ws_e, r, 15, input_cols=E_INPUT, calc_cols={10, 11, 12, 14})
    # EV/EBITDA：净利润为负 -> 剔除，不排序
    ws_e.cell(r, 10, f'=IF(OR(D{r}="",F{r}="",F{r}=0,G{r}=""),"",IF(G{r}<0,"剔除",(D{r}+E{r})/F{r}))')
    ws_e.cell(r, 11, f'=IF(OR(E{r}="",F{r}="",F{r}=0),"",E{r}/F{r})')
    ws_e.cell(r, 12, f'=IF(OR(D{r}="",D{r}=0,G{r}=""),"",G{r}/D{r})')
    ws_e.cell(r, 14, f'=IF(OR(L{r}="",M{r}=""),"",L{r}+M{r})')
    for col in (4, 5, 6, 7):
        ws_e.cell(r, col).number_format = '#,##0.00'
    for col in (9, 12, 13, 14):
        ws_e.cell(r, col).number_format = PCT
    for col in (10, 11):
        ws_e.cell(r, col).number_format = NUM2
    ws_e.cell(r, 15).alignment = AL_L
add_dv(ws_e, '"白酒,面板,航运,医药,其他"', f"A{E_START}:A{E_END}", "同业分组，跨行业横比无效")
ws_e.conditional_formatting.add(f"J{E_START}:J{E_END}", FormulaRule(formula=[f'J{E_START}="剔除"'], fill=FILL_WARN, font=Font(color=XL_WARN_FT)))
ws_e.conditional_formatting.add(f"I{E_START}:I{E_END}", CellIsRule(operator="greaterThan", formula=["0.6"], fill=FILL_WARN, font=Font(color=XL_WARN_FT)))
ws_e.cell(18, 1, "【FCF 三档情景绝对估值 · 概率加权 → 定价区间 → 打折买点】").font = Font(name="微软雅黑", size=11, bold=True, color=XL_PRIMARY_DARK)
set_header(ws_e, 19, ["情景", "概率", "FCF(亿¥)", "折现率", "永续增长", "企业价值(亿¥)", "说明"])
SCEN = [("悲观", 0.25, "", 0.10, 0.01), ("中性", 0.50, "", 0.10, 0.03), ("乐观", 0.25, "", 0.10, 0.05)]
for r, (name, prob, fcf, dr, g) in enumerate(SCEN, start=20):
    ws_e.cell(r, 1, name)
    ws_e.cell(r, 2, prob)
    ws_e.cell(r, 3, fcf)
    ws_e.cell(r, 4, dr)
    ws_e.cell(r, 5, g)
    ws_e.cell(r, 6, f'=IF(OR(C{r}="",C{r}<=0,D{r}="",D{r}<=E{r}),"",C{r}*(1+E{r})/(D{r}-E{r}))')
    ws_e.cell(r, 7, "")
    style_row(ws_e, r, 7, input_cols={2, 3, 4, 5, 7}, calc_cols={6})
    for col in (2, 4, 5):
        ws_e.cell(r, col).number_format = PCT
    for col in (3, 6):
        ws_e.cell(r, col).number_format = '#,##0.00'
    ws_e.cell(r, 7).alignment = AL_L
ws_e.cell(23, 1, "概率加权企业价值(亿¥)")
ws_e.cell(23, 1).font = F_HEAD
ws_e.cell(23, 1).fill = FILL_HEAD
ws_e.cell(23, 6, '=IF(COUNT(F20:F22)<3,"",SUMPRODUCT(B20:B22,F20:F22))')
ws_e.cell(23, 6).fill = FILL_CALC
ws_e.cell(23, 6).number_format = '#,##0.00'
ws_e.cell(24, 1, "6折买点(亿¥)")
ws_e.cell(24, 1).font = F_HEAD
ws_e.cell(24, 1).fill = FILL_HEAD
ws_e.cell(24, 6, '=IF(F23="","",F23*0.6)')
ws_e.cell(24, 6).fill = FILL_INPUT
ws_e.cell(24, 6).number_format = '#,##0.00'
ws_e.cell(25, 1, "7折买点(亿¥)")
ws_e.cell(25, 1).font = F_HEAD
ws_e.cell(25, 1).fill = FILL_HEAD
ws_e.cell(25, 6, '=IF(F23="","",F23*0.7)')
ws_e.cell(25, 6).fill = FILL_INPUT
ws_e.cell(25, 6).number_format = '#,##0.00'
for col, w in {"A": 14, "B": 10, "C": 12, "D": 14, "E": 14, "F": 14, "G": 16, "H": 11, "I": 13,
               "J": 13, "K": 16, "L": 10, "M": 10, "N": 14, "O": 30}.items():
    ws_e.column_dimensions[col].width = w
ws_e.freeze_panes = "D2"
ws_e.auto_filter.ref = f"A1:O{E_END}"

# ============================================================
# Sheet: 仓位预算
# ============================================================
ws_b = wb.create_sheet("仓位预算")
set_header(ws_b, 1, ["项目", "值", "单位", "口径/公式"])
BUDGET = [
    ("账户资金", f"={P_FUND}", "¥", "引用参数页"),
    ("单笔风险R", f"={P_R}", "%", "建议1%~2%"),
    ("买入价", 0, "¥", "填实际买入价"),
    ("止损价(固定)", 0, "¥", "填技术止损位"),
    ("ATR(20)", 0, "¥", "20日平均真实波幅"),
    ("止损价(ATR法)", '=IF(OR(B4="",B6="",B6=0),"",B4-2*B6)', "¥", "买入价 - ATR×2 (推荐)"),
    ("止损距离%", '=IF(OR(B4="",B7="",B4=0),"",(B4-B7)/B4)', "%", "(买入价-止损)/买入价"),
    ("理论仓位%", '=IF(OR(B3="",B8="",B8=0),"",B3/B8)', "%", "仓位=R%÷止损距离%；止损距离决定仓位"),
    ("单票上限", f"={P_STOCK_CAP}", "%", "组合约束"),
    ("单行业上限", f"={P_IND_CAP}", "%", "组合约束"),
    ("回撤降档阈值", f"={P_DD_TRIGGER}", "%", "账户回撤>此值降一档"),
    ("当前账户回撤", 0, "%", "填当前回撤(正数，如0.12=12%)"),
    ("调整后R%", '=IF(B13="","",IF(B13>B12,B3/2,B3))', "%", "回撤超阈值→R减半"),
    ("约束后仓位%", '=IF(OR(B9="",B10="",B11=""),"",MIN(B9,B10,B11))', "%", "min(理论仓位,单票上限,单行业上限)"),
    ("买入金额(¥)", '=IF(OR(B2="",B15=""),"",B2*B15)', "¥", "账户资金×约束后仓位"),
    ("买入股数(百股)", '=IF(OR(B16="",B4="",B4=0),"",ROUNDDOWN(B16/B4/100,0)*100)', "股", "向下取整到100股"),
    ("单笔最大亏损(¥)", '=IF(OR(B2="",B14=""),"",B2*B14)', "¥", "校验：应≈账户资金×R%"),
]
for r, (name, val, unit, desc) in enumerate(BUDGET, start=2):
    ws_b.cell(r, 1, name)
    ws_b.cell(r, 2, val)
    ws_b.cell(r, 3, unit)
    ws_b.cell(r, 4, desc)
    is_calc = str(val).startswith("=")
    style_row(ws_b, r, 4, input_cols={2} if not is_calc else set(), calc_cols={2} if is_calc else set())
    ws_b.cell(r, 1).font = F_HEAD
    ws_b.cell(r, 1).fill = FILL_HEAD
    ws_b.cell(r, 4).alignment = AL_L
    if unit == "%":
        ws_b.cell(r, 2).number_format = PCT
    elif unit.startswith("¥"):
        ws_b.cell(r, 2).number_format = MONEY
    else:
        ws_b.cell(r, 2).number_format = NUM2
ws_b.cell(20, 1, "【组合约束自检】").font = Font(name="微软雅黑", size=11, bold=True, color=XL_PRIMARY_DARK)
checks = [
    "单票≤15%、单行业≤30% 已在「约束后仓位%」用 MIN 硬约束。",
    "账户回撤>10% → 调整后R减半 → 仓位自动降档，与「不超过5只、8%止损」原则自洽。",
    "止损距离用 ATR(20)×2，不固定8%；波动大的票仓位自动变小，波动小的票仓位自动变大。",
    "校验：单笔最大亏损 ≈ 账户资金 × 调整后R%，若差异大说明仓位被上限截断。",
]
for i, t in enumerate(checks):
    r = 21 + i
    ws_b.merge_cells(start_row=r, start_column=1, end_row=r, end_column=4)
    c = ws_b.cell(r, 1, t)
    c.font = F_NOTE
    c.alignment = AL_L
    ws_b.row_dimensions[r].height = 24
for col, w in {"A": 22, "B": 18, "C": 10, "D": 56}.items():
    ws_b.column_dimensions[col].width = w
ws_b.freeze_panes = "A2"

# 删除默认 sheet
if "Sheet" in wb.sheetnames:
    del wb["Sheet"]

# 调整 sheet 顺序：看板在前
order = ["复盘看板", "交易台账", "一票否决", "评分卡", "同业估值", "仓位预算", "参数与说明"]
wb._sheets = [wb[n] for n in order]

wb.save(OUT)
print(f"SAVED: {OUT}")
print(f"SHEETS: {wb.sheetnames}")
