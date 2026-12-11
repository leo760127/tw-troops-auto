#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
台股三大部隊戰情室 v12.0 自動更新腳本
功能：
1. 更新現有持股收盤價、9,3,3 KD、MACD、20MA乖離率、量比、PE/殖利率與「五燈號體檢」 -> portfolio-latest.json
2. 合併「口袋名單 (watchlist.txt)」＋「全市場 1,800 檔基本面海選」-> 評分排行 Top 20 -> radar-latest.json
"""

import json
import os
from datetime import datetime, timezone, timedelta
import urllib.request
import pandas as pd
import numpy as np
import yfinance as yf

TZ_TW = timezone(timedelta(hours=8))
NOW_STR = datetime.now(TZ_TW).strftime("%Y-%m-%d %H:%M")

# 現有三大部隊基準持股（與前端同步）
HOLDINGS = [
    {"code": "00919", "name": "群益台灣精選高息", "group": "核心地基", "market": "TW", "avgCost": 23.64},
    {"code": "009816", "name": "凱基台灣TOP50", "group": "核心地基", "market": "TW", "avgCost": 11.62},
    {"code": "00878", "name": "國泰永續高股息", "group": "核心地基", "market": "TW", "avgCost": 21.01},
    {"code": "0050", "name": "元大台灣50", "group": "核心地基", "market": "TW", "avgCost": 75.77},
    {"code": "00918", "name": "大華優利高填息30", "group": "核心地基", "market": "TW", "avgCost": 33.09},
    {"code": "00981A", "name": "主動統一台股增長", "group": "加速器", "market": "TW", "avgCost": 21.43},
    {"code": "00982A", "name": "主動群益台灣強棒", "group": "加速器", "market": "TW", "avgCost": 16.60},
    {"code": "00991A", "name": "主動復華未來50", "group": "加速器", "market": "TW", "avgCost": 18.77},
    {"code": "00988A", "name": "主動統一全球創新", "group": "加速器", "market": "TW", "avgCost": 13.89},
    {"code": "2313", "name": "華通", "group": "突擊個股", "market": "TW", "avgCost": 244.28},
    {"code": "2449", "name": "京元電子", "group": "突擊個股", "market": "TW", "avgCost": 284.40},
    {"code": "2406", "name": "國碩", "group": "突擊個股", "market": "TW", "avgCost": 43.76},
    {"code": "6155", "name": "鈞寶", "group": "突擊個股", "market": "TW", "avgCost": 80.83},
    {"code": "6693", "name": "廣閎科", "group": "突擊個股", "market": "TWO", "avgCost": 233.79},
    {"code": "5425", "name": "台半", "group": "突擊個股", "market": "TWO", "avgCost": 122.62},
    {"code": "6217", "name": "中探針", "group": "突擊個股", "market": "TWO", "avgCost": 226.95},
    {"code": "3357", "name": "臺慶科", "group": "突擊個股", "market": "TWO", "avgCost": 283.77},
    {"code": "2481", "name": "強茂", "group": "突擊個股", "market": "TW", "avgCost": 194.49},
    {"code": "8422", "name": "可寧衛", "group": "突擊個股", "market": "TW", "avgCost": 30.79},
    {"code": "6127", "name": "九豪", "group": "突擊個股", "market": "TWO", "avgCost": 69.10},
]

HIGH_DIV_ETFS = {"00919", "00878", "00918", "0056", "00940", "00713", "00929"}
MARKET_ETFS = {"0050", "009816", "006208"}


def fetch_json(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="ignore"))


def to_float(val, default=None):
    try:
        s = str(val).replace(",", "").strip()
        if not s or s in ("-", "--", "N/A", "nan"):
            return default
        return float(s)
    except Exception:
        return default


def load_market_fundamentals():
    """抓取證交所與櫃買中心每日收盤與 PE / PB / 殖利率總表"""
    info = {}

    # 1. 上市收盤行情
    try:
        rows = fetch_json("https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL")
        for r in rows:
            code = str(r.get("Code", "")).strip().upper()
            if not code:
                continue
            close = to_float(r.get("ClosingPrice"))
            vol = to_float(r.get("TradeVolume"), 0)
            chg = to_float(r.get("Change"), 0)
            pct = (chg / (close - chg) * 100) if (close and close > chg and (close - chg) > 0) else 0.0
            info[code] = {
                "code": code,
                "name": str(r.get("Name", code)).strip(),
                "market": "TW",
                "close": close,
                "volLots": (vol or 0) / 1000.0,
                "chgPct": pct,
                "pe": None,
                "pb": None,
                "yieldRate": None,
            }
    except Exception as e:
        print("TWSE STOCK_DAY_ALL error:", e)

    # 2. 上市本益比/殖利率/淨值比
    try:
        rows = fetch_json("https://openapi.twse.com.tw/v1/exchangeReport/BWIBBU_ALL")
        for r in rows:
            code = str(r.get("Code", "")).strip().upper()
            if code in info:
                info[code]["pe"] = to_float(r.get("PEratio"))
                info[code]["pb"] = to_float(r.get("PBratio"))
                info[code]["yieldRate"] = to_float(r.get("DividendYield"))
    except Exception as e:
        print("TWSE BWIBBU_ALL error:", e)

    # 3. 上櫃收盤行情
    try:
        rows = fetch_json("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes")
        for r in rows:
            code = str(r.get("SecuritiesCompanyCode", "")).strip().upper()
            if not code:
                continue
            close = to_float(r.get("Close"))
            vol = to_float(r.get("TradingShares"), 0)
            chg = to_float(r.get("Change"), 0)
            pct = (chg / (close - chg) * 100) if (close and close > chg and (close - chg) > 0) else 0.0
            info[code] = {
                "code": code,
                "name": str(r.get("CompanyName", code)).strip(),
                "market": "TWO",
                "close": close,
                "volLots": (vol or 0) / 1000.0,
                "chgPct": pct,
                "pe": None,
                "pb": None,
                "yieldRate": None,
            }
    except Exception as e:
        print("TPEx close error:", e)

    # 4. 上櫃本益比/殖利率/淨值比
    try:
        rows = fetch_json("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_peratio_analysis")
        for r in rows:
            code = str(r.get("SecuritiesCompanyCode", "")).strip().upper()
            if code in info:
                info[code]["pe"] = to_float(r.get("PriceEarningRatio"))
                info[code]["pb"] = to_float(r.get("PriceBookRatio"))
                info[code]["yieldRate"] = to_float(r.get("YieldRatio"))
    except Exception as e:
        print("TPEx PE error:", e)

    return info


def calc_indicators(df):
    """計算 9,3,3 KD、MACD 柱狀圖、20MA 乖離率、5日量比"""
    if df is None or len(df) < 22:
        return None
    df = df.dropna(subset=["Close", "High", "Low"]).copy()
    if len(df) < 22:
        return None

    close = df["Close"].astype(float)
    high = df["High"].astype(float)
    low = df["Low"].astype(float)
    vol = df["Volume"].astype(float) if "Volume" in df.columns else pd.Series([0]*len(df))

    # 9,3,3 KD (元大投資先生標準遞迴)
    low9 = low.rolling(9).min()
    high9 = high.rolling(9).max()
    rsv = ((close - low9) / (high9 - low9).replace(0, np.nan) * 100).fillna(50.0)
    k_vals, d_vals = [], []
    k_prev, d_prev = 50.0, 50.0
    for r in rsv:
        k_cur = (2.0 / 3.0) * k_prev + (1.0 / 3.0) * float(r)
        d_cur = (2.0 / 3.0) * d_prev + (1.0 / 3.0) * k_cur
        k_vals.append(k_cur)
        d_vals.append(d_cur)
        k_prev, d_prev = k_cur, d_cur

    k_now, d_now = k_vals[-1], d_vals[-1]
    k_prev1, d_prev1 = k_vals[-2], d_vals[-2]

    # MACD (12, 26, 9)
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    dif = ema12 - ema26
    dea = dif.ewm(span=9, adjust=False).mean()
    hist = dif - dea
    hist_now = float(hist.iloc[-1])
    hist_prev = float(hist.iloc[-2])

    # 20MA 乖離率
    ma20 = float(close.rolling(20).mean().iloc[-1])
    cur_price = float(close.iloc[-1])
    bias20 = ((cur_price - ma20) / ma20 * 100.0) if ma20 > 0 else 0.0

    # 5日量比
    vol5 = float(vol.tail(6).iloc[:-1].mean()) if len(vol) >= 6 else float(vol.mean())
    vol_now = float(vol.iloc[-1])
    vol_ratio = (vol_now / vol5) if vol5 > 0 else 1.0

    return {
        "price": round(cur_price, 2),
        "kVal": round(k_now, 1),
        "dVal": round(d_now, 1),
        "kPrev": round(k_prev1, 1),
        "dPrev": round(d_prev1, 1),
        "macdHist": round(hist_now, 3),
        "macdTurningUp": (hist_now > hist_prev),
        "bias20": round(bias20, 2),
        "volRatio": round(vol_ratio, 2),
    }


def classify_asset(code, group=""):
    c = str(code).upper()
    if c in HIGH_DIV_ETFS:
        return "high_div"
    if c in MARKET_ETFS:
        return "market_etf"
    if c.startswith("00") and c.endswith("A"):
        return "active_etf"
    if c.startswith("00"):
        return "active_etf" if group == "加速器" else "market_etf"
    return "stock"


def evaluate_holding_health(h, ind, pe):
    """套用五燈號規則（高股息關閉紅燈；其餘翻正才亮紅燈）"""
    asset = classify_asset(h["code"], h.get("group", ""))
    price = ind["price"]
    cost = h.get("avgCost", 0)
    is_profit = price > cost if cost > 0 else False
    k, d, bias = ind["kVal"], ind["dVal"], ind["bias20"]
    k_up = k > d

    # 紅燈：高檔賣點（高股息關閉；其餘須已翻正）
    if asset != "high_div" and is_profit:
        red_bias = 8.0 if asset == "market_etf" else (10.0 if asset == "active_etf" else 12.0)
        red_act = "調節30%轉現金" if asset == "market_etf" else ("調節40~50%轉現金" if asset == "active_etf" else "已翻正分批停利")
        if (bias >= red_bias or k >= 80) and (k < d or k >= 85):
            return "red", "高檔賣點", red_act

    # 藍燈：超跌低買
    blue_bias = -5.0 if asset == "high_div" else (-7.0 if asset == "market_etf" else (-8.0 if asset == "active_etf" else -10.0))
    pe_ok = (asset != "stock") or (pe is None or pe > 0)
    if (bias <= blue_bias or k <= 20) and pe_ok:
        act = "左側小額試單" if asset == "stock" else "越跌越買撿便宜"
        return "blue", "超跌低買", act

    # 綠燈：升溫買點
    if k_up and k <= 55 and (ind["macdTurningUp"] or ind["volRatio"] >= 1.1):
        act = "分批加碼領息" if asset == "high_div" else "底部轉強可加碼"
        return "green", "升溫買點", act

    # 灰燈：弱勢整理
    if (not k_up) and bias < -1.5:
        return "gray", "弱勢整理", "先觀望不接刀"

    # 黃燈：價值打底
    return "yellow", "價值打底", ("續抱領息" if asset == "high_div" else "觀察等翻綠")


def score_radar_candidate(item, ind):
    """計算 0~100 分機會分數，決定雷達燈號與一句話原因"""
    score = 0
    reasons = []
    pe = item.get("pe")
    pb = item.get("pb")
    yld = item.get("yieldRate")
    is_etf = str(item["code"]).startswith("00")

    # 1. 基本面估值 (30分)
    if is_etf:
        score += 18
        if yld and yld >= 5.0:
            score += 12
            reasons.append(f"高息{yld:.1f}%")
    else:
        if pe and 0 < pe <= 15:
            score += 24
            reasons.append(f"低PE({pe:.1f})")
        elif pe and 15 < pe <= 22:
            score += 14
            reasons.append(f"PE合理({pe:.1f})")
        if yld and yld >= 4.5:
            score += 6
            reasons.append(f"殖利率{yld:.1f}%")
        elif pb and 0 < pb <= 1.5:
            score += 6
            reasons.append(f"低PB({pb:.1f})")

    # 2. KD / MACD 轉強 (35分)
    k, d = ind["kVal"], ind["dVal"]
    if k <= 22:
        score += 24
        reasons.append("KD超賣低檔")
    elif k > d and k <= 50:
        score += 25
        reasons.append("KD低檔金叉")
    elif k > d and k <= 65:
        score += 14
    if ind["macdTurningUp"]:
        score += 10
        reasons.append("MACD縮腳翻紅")

    # 3. 20MA 乖離位階 (20分)
    bias = ind["bias20"]
    if -12 <= bias <= -5:
        score += 18
        reasons.append(f"月線超跌({bias:.1f}%)")
    elif -2 <= bias <= 5:
        score += 20
        reasons.append("月線起漲區")
    elif 5 < bias <= 10:
        score += 8
    elif bias > 12:
        score -= 15

    # 4. 量能點火 (15分)
    vr = ind["volRatio"]
    if 1.2 <= vr <= 2.8:
        score += 15
        reasons.append(f"溫和出量({vr:.1f}x)")
    elif vr > 2.8:
        score += 8

    score = max(0, min(100, int(round(score))))

    # 決定買點燈號
    if bias <= -8 or k <= 20:
        light, label, act = "blue", "超跌低買", "左側分批撿便宜"
    elif k > d and k <= 55 and ind["macdTurningUp"]:
        light, label, act = "green", "升溫買點", "轉強可分批買進"
    else:
        light, label, act = "yellow", "價值打底", "放口袋等翻綠"

    return score, light, label, act, " + ".join(reasons[:3]) or "技術與估值綜合入選"


def load_watchlist(filepath="watchlist.txt"):
    codes = []
    if not os.path.exists(filepath):
        return codes
    with open(filepath, "r", encoding="utf-8") as f:
        for line in f:
            line = line.split("#")[0].strip().upper()
            if line:
                codes.append(line)
    return list(dict.fromkeys(codes))


def download_history_batch(code_market_list):
    """批次抓取近 3 個月日線資料"""
    yf_tickers = [f"{c}.{'TWO' if m == 'TWO' else 'TW'}" for c, m in code_market_list]
    if not yf_tickers:
        return {}
    result = {}
    chunk_size = 40
    for i in range(0, len(yf_tickers), chunk_size):
        chunk = yf_tickers[i:i + chunk_size]
        try:
            data = yf.download(chunk, period="3mo", interval="1d", group_by="ticker", progress=False, threads=True)
            if len(chunk) == 1:
                t = chunk[0]
                code = t.split(".")[0]
                result[code] = data
            else:
                for t in chunk:
                    code = t.split(".")[0]
                    if t in data.columns.get_level_values(0):
                        result[code] = data[t]
        except Exception as e:
            print("yf.download chunk error:", e)
    return result


def main():
    print(f"[{NOW_STR}] 開始執行台股三大部隊 v12.0 自動更新...")
    market_info = load_market_fundamentals()
    print(f"已載入全市場總表：{len(market_info)} 檔")

    # --- 任務 1：更新現有 20 檔持股 ---
    h_pairs = [(h["code"], h["market"]) for h in HOLDINGS]
    h_hist = download_history_batch(h_pairs)

    out_holdings = []
    for h in HOLDINGS:
        code = h["code"]
        m_data = market_info.get(code, {})
        ind = calc_indicators(h_hist.get(code))
        if ind:
            pe = m_data.get("pe")
            yld = m_data.get("yieldRate")
            light, label, action = evaluate_holding_health(h, ind, pe)
            trend = "up" if ind["kVal"] > ind["dVal"] else ("down" if ind["kVal"] < ind["dVal"] else "flat")
            out_holdings.append({
                "code": code,
                "name": h["name"],
                "group": h["group"],
                "currentPrice": ind["price"],
                "kVal": ind["kVal"],
                "dVal": ind["dVal"],
                "bias20": ind["bias20"],
                "volRatio": ind["volRatio"],
                "pe": pe,
                "yieldRate": yld,
                "trend": trend,
                "trendNote": action,
                "healthLight": light,
                "healthLabel": label,
                "healthAction": action,
                "synced": True,
            })

    with open("portfolio-latest.json", "w", encoding="utf-8") as f:
        json.dump({"updatedAt": NOW_STR, "holdings": out_holdings}, f, ensure_ascii=False, indent=2)
    print(f"已寫入 portfolio-latest.json（{len(out_holdings)} 檔）")

    # --- 任務 2：口袋名單 + 全市場海選 -> Top 20 機會雷達 ---
    watchlist = load_watchlist("watchlist.txt")
    watch_set = set(watchlist)

    # 第一關：全市場初篩（量 > 1000張、防追高 < 7%、基本面便宜）
    scan_candidates = []
    for code, it in market_info.items():
        if not code.isdigit() and not code.startswith("00"):
            continue
        if len(code) > 6 or not it.get("close") or it["close"] < 10:
            continue
        if it["volLots"] < 1000 or it["chgPct"] > 7.0:
            continue
        pe, pb, yld = it.get("pe"), it.get("pb"), it.get("yieldRate")
        is_val = (pe is not None and 0 < pe <= 22) or (yld is not None and yld >= 4.5) or (pb is not None and 0 < pb <= 1.6)
        if is_val:
            scan_candidates.append(it)

    # 依成交量取前 60 檔進入第二關技術面計算
    scan_candidates.sort(key=lambda x: x["volLots"], reverse=True)
    scan_top = scan_candidates[:60]

    # 合併去重（口袋名單優先保留標記）
    merged = {}
    for code in watchlist:
        m = market_info.get(code, {"code": code, "name": code, "market": "TW"})
        merged[code] = {**m, "source": "WATCHLIST"}
    for it in scan_top:
        if it["code"] not in merged:
            merged[it["code"]] = {**it, "source": "SCAN"}

    radar_pairs = [(c, v.get("market", "TW")) for c, v in merged.items()]
    print(f"進入第二關技術面評分標的共 {len(radar_pairs)} 檔（口袋 {len(watchlist)} 檔）")
    r_hist = download_history_batch(radar_pairs)

    scored_list = []
    for code, it in merged.items():
        ind = calc_indicators(r_hist.get(code))
        if not ind:
            continue
        score, light, label, act, reason = score_radar_candidate(it, ind)
        scored_list.append({
            "code": code,
            "name": it.get("name", code),
            "source": it["source"],
            "price": ind["price"],
            "score": score,
            "light": light,
            "lightLabel": label,
            "action": act,
            "pe": it.get("pe"),
            "yieldRate": it.get("yieldRate"),
            "kVal": ind["kVal"],
            "dVal": ind["dVal"],
            "bias20": ind["bias20"],
            "volRatio": ind["volRatio"],
            "reason": reason,
        })

    # 純總分排序取前 20 名
    scored_list.sort(key=lambda x: x["score"], reverse=True)
    top20 = scored_list[:20]
    for idx, row in enumerate(top20, 1):
        row["rank"] = idx

    with open("radar-latest.json", "w", encoding="utf-8") as f:
        json.dump({"updatedAt": NOW_STR, "items": top20}, f, ensure_ascii=False, indent=2)
    print(f"已寫入 radar-latest.json（Top {len(top20)}）")


if __name__ == "__main__":
    main()
