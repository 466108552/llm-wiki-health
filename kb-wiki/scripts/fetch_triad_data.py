#!/usr/bin/env python3
"""万华化学(600309) × 大宗原料 三序列数据落盘。

数据边界（红线：不臆造）：
- 连续日线可自动取数：万华股价(sh600309)、WTI原油(CL)、布伦特(OIL)、NYMEX天然气(NG)
  来源：新浪财经历史K线接口；已与 westock MCP 周K交叉校验一致（2026-11-20=69.22、11-27=69.35）。
- 【2026-12-03 纠偏】此前误判"国内化工原料无连续序列"——实际新浪财经有
  InnerFuturesNewService.getDailyKLine 期货专用接口，纯苯(BZ0)/LPG(PG0)/纯碱(SA0,原盐下游)/
  乙二醇(EG0)/PX(PX0)/焦炭(J0)/动力煤(ZC0)均有连续日线。注意：ZC0 已于 2022-12-30 停止更新
  （动力煤期货实质限仓），故煤炭用 J0 焦炭连续合约代理；纯苯期货 2025-07 才上市，样本短。
- 直接期货可严格算相关；代理品种（SA0代原盐/EG0代乙烷/PX0代石脑油/J0代煤炭）只代表
  "产业链相关品种"，不等于现货本身，结论须写清代理口径，不做精确因果推断。
- 现货截面快照仍保留（RAW_SNAPSHOT），用于校验期货方向与现货位置是否一致。

用法：
  python3 scripts/fetch_triad_data.py            # 抓取连续序列
  python3 scripts/fetch_triad_data.py --offline   # 仅用已落盘快照
"""
import argparse
import json
import urllib.request
from datetime import date
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / "wiki/06-invest/04-meta/triad"
OUT.mkdir(parents=True, exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
      "Referer": "https://finance.sina.com.cn/"}

STOCK = {"code": "sh600309", "name": "万华化学", "scale": 1200, "src": "新浪财经 CN_MarketData.getKLineData(周线scale=1200,与westock周K校验一致)"}
FUTURES = {
    "CL":  {"name": "WTI原油", "unit": "美元/桶", "src": "新浪财经 GlobalFuturesService.getGlobalFuturesDailyKLine(日线)"},
    "OIL": {"name": "布伦特原油", "unit": "美元/桶", "src": "新浪财经 GlobalFuturesService(日线)"},
    "NG":  {"name": "NYMEX天然气", "unit": "美元/MMBtu", "src": "新浪财经 GlobalFuturesService(日线)"},
}

# 国内商品期货连续合约（新浪 InnerFuturesNewService.getDailyKLine 日线）
# mapping 说明: direct=该原料的直接期货; proxy=产业链代理品种(不等于现货本身)
CN_FUTURES = {
    "BZ0": {"name": "纯苯期货", "material": "纯苯", "mapping": "direct", "unit": "元/吨",
            "note": "大商所纯苯期货，2025-07上市，样本短（约1.4年）"},
    "PG0": {"name": "LPG期货", "material": "LPG", "mapping": "direct", "unit": "元/吨",
            "note": "大商所液化石油气连续合约，2020-03起"},
    "SA0": {"name": "纯碱期货", "material": "原盐", "mapping": "proxy", "unit": "元/吨",
            "note": "原盐下游（两碱之一）；原盐无期货，纯碱价格部分反映盐的终端需求"},
    "EG0": {"name": "乙二醇期货", "material": "乙烷", "mapping": "proxy", "unit": "元/吨",
            "note": "乙烷裂解制乙烯的下游产品；乙烷无国内期货，EG+NG共同代理"},
    "PX0": {"name": "PX期货", "material": "石脑油", "mapping": "proxy", "unit": "元/吨",
            "note": "石脑油重整/芳烃下游；石脑油无国内期货，PX+SC原油共同代理"},
    "J0":  {"name": "焦炭期货", "material": "煤炭", "mapping": "proxy", "unit": "元/吨",
            "note": "动力煤ZC0已于2022-12停更（限仓），用焦炭连续合约代理煤炭成本方向"},
    "ZC0": {"name": "动力煤期货(已停)", "material": "煤炭", "mapping": "direct_stale", "unit": "元/吨",
            "note": "2015-05至2022-12，仅作历史参照，不参与近期相关性"},
    "SC0": {"name": "SC原油期货", "material": "原油", "mapping": "direct", "unit": "元/桶",
            "note": "上海国际能源交易中心原油，石脑油上游代理之一"},
}

# 原料现货截面（截至 2026-12-02，来源：聚源数据大宗商品现货库；经 domain_search 2026-12-03 核实）
# 取各品种最主流的基准地区，口径写死，避免混比。
RAW_SNAPSHOT = {
    "asof": "2026-12-02",
    "source": "聚源数据(Gildata)大宗商品现货库，经domain_search检索核实 2026-12-03；区间统计字段为库内自带，非日线回算",
    "items": [
        {"name": "纯苯(华东)", "price": 7375, "unit": "元/吨", "m1": None, "y1": None, "ytd": -8.5, "hi52": 8060, "lo52": 7120,
         "note": "华东口径YTD为负是因2025末已涨过一轮；山东/华北/华南YTD+37~44%，口径基期不同，勿混比"},
        {"name": "纯苯(山东)", "price": 7783, "unit": "元/吨", "m1": -20.79, "y1": 48.62, "ytd": 48.64, "hi52": 11003, "lo52": 5132,
         "note": "地炼主产区，52周高点11003→现价7783，从高点回落约29%"},
        {"name": "石脑油(中国)", "price": 8284, "unit": "元/吨", "m1": -18.38, "y1": 22.69, "ytd": 21.47, "hi52": 10283, "lo52": 6712,
         "note": "海外韩国/日本YTD+54%明显高于国内，本年石脑油是海外领涨"},
        {"name": "LPG(江苏)", "price": 8200, "unit": "元/吨", "m1": -1.80, "y1": 5.13, "ytd": 72.63, "hi52": 8600, "lo52": 5200,
         "note": "民用气基准；北方地炼集中区(东营5910)与华南价差达2300元/吨，地区性极强"},
        {"name": "动力煤(环渤海5500K)", "price": 1016, "unit": "元/吨", "m1": 0.3, "y1": 22.71, "ytd": 47.46, "hi52": 1034, "lo52": 685,
         "note": "现价贴近52周高点(98.3%位置)，供给收缩驱动；万华口径5000K为另一热值，勿混比"},
        {"name": "原盐(山东)", "price": 194, "unit": "元/吨", "m1": -5.37, "y1": -11.82, "ytd": -20.82, "hi52": 245, "lo52": 194,
         "note": "处52周最低位，两碱需求偏弱，熊市尾部；对万华氯碱成本影响稳定且小"},
        {"name": "乙烷(中国到岸CFR)", "price": 4126.88, "unit": "元/吨", "m1": None, "y1": 9.41, "ytd": None, "hi52": None, "lo52": None,
         "note": "11月至23日均价(卓创)，环比-0.76%；乙烷无连续日序列，为离散月度口径。国内液化乙烷成交均价6614元/吨为另一口径"},
    ],
    "anchors_2026": {
        "source": "卓创/生意社/券商月报，经domain_search核实；离散锚点，非连续序列",
        "纯苯华东": [["2026-08-03", 7500], ["2026-09-09", 9460], ["2026-09-30", 10000], ["2026-10-26", 10554], ["2026-12-02", 7375]],
        "聚合MDI": [["2026-01-初", 14200], ["2026-04-初", 20700], ["2026-07-初", 15900], ["2026-10-下旬", 18200], ["2026-12-02", 17700]],
    },
}


def get_stock():
    u = (f"https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData"
         f"?symbol={STOCK['code']}&scale={STOCK['scale']}&ma=no&datalen=200")
    raw = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=15).read())
    return [{"date": x["day"], "close": float(x["close"])} for x in raw]


def get_future(sym):
    u = f"https://stock2.finance.sina.com.cn/futures/api/json_v2.php/GlobalFuturesService.getGlobalFuturesDailyKLine?symbol={sym}&_=1"
    raw = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=15).read())
    return [{"date": x["date"], "close": float(x["close"])} for x in raw]


def get_cn_future(sym):
    """新浪国内期货连续合约日线（jsonp 包裹，需剥壳）。"""
    import re
    u = (f"https://stock2.finance.sina.com.cn/futures/api/jsonp.php/var%20t=/"
         f"InnerFuturesNewService.getDailyKLine?symbol={sym}&_=1")
    txt = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=15).read().decode("utf-8", "ignore")
    m = re.search(r"\(\[(.*)\]\)", txt, re.S)
    if not m or not m.group(1).strip():
        return []
    raw = json.loads("[" + m.group(1) + "]")
    return [{"date": x["d"], "close": float(x["c"])} for x in raw]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true")
    args = ap.parse_args()
    meta = {"generated": date.today().isoformat(),
            "boundary": "股价+油气+国内期货连续合约可算相关；代理品种(PX0/EG0/SA0/J0)只代表产业链相关品种，不等于现货",
            "cn_futures_meta": CN_FUTURES}
    if not args.offline:
        print("抓取万华周K...", flush=True)
        meta["stock_weekly"] = get_stock()
        print(f"  {len(meta['stock_weekly'])} 周", flush=True)
        for sym, cfg in FUTURES.items():
            print(f"抓取 {cfg['name']} 日K...", flush=True)
            meta[f"{sym}_daily"] = get_future(sym)
            print(f"  {len(meta[f'{sym}_daily'])} 日", flush=True)
        for sym, cfg in CN_FUTURES.items():
            print(f"抓取 {cfg['name']}({cfg['material']}/{cfg['mapping']}) 日K...", flush=True)
            meta[f"{sym}_daily"] = get_cn_future(sym)
            print(f"  {len(meta[f'{sym}_daily'])} 日", flush=True)
        (OUT / "raw_series.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    (OUT / "raw_materials.json").write_text(json.dumps(RAW_SNAPSHOT, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"落盘: {OUT/'raw_materials.json'}")


if __name__ == "__main__":
    main()
