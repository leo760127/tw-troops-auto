"""
1. 更新現有持股收盤價、9,3,3 KD、MACD、20MA乖離率、量比、PE/殖利率與「五燈號體檢」 -> portfolio-latest.json
2. 排除現有持股，合併「手動觀察 (watchlist.txt)」＋「同業相對PE海選（含金融/電子/航運/傳產/ETF）」-> 評分排行 Top 10 -> radar-latest.json
"""

import json
import os
import re
import statistics
import time
from datetime import datetime, timezone, timedelta
import urllib.request
import pandas as pd
import numpy as np
import yfinance as yf

TZ_TW = timezone(timedelta(hours=8))
NOW_STR = datetime.now(TZ_TW).strftime("%Y-%m-%d %H:%M")
TODAY_STR = datetime.now(TZ_TW).strftime("%Y-%m-%d")

# 避免 GitHub Actions 寫入 yfinance 時區快取造成 database is locked
YF_CACHE_DIR = "/tmp/yf_tz_cache"
os.makedirs(YF_CACHE_DIR, exist_ok=True)
try:
    yf.set_tz_cache_location(YF_CACHE_DIR)
except Exception:
    pass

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
TRAD_PREFIXES = ("11", "12", "13", "14", "15", "16", "17", "20", "21", "22", "25", "27", "29", "99")
PRESERVED_MANUAL_KEYS = ("manualUpdatedAt", "capital", "dividends", "snapshots", "trades")


def sector_group(code):
    c = str(code).strip().upper()
    if c.startswith("00"):
        return "ETF"
    if c.startswith("28"):
        return "FIN"
    if c.startswith("26"):
        return "SHIP"
    if c.startswith(TRAD_PREFIXES):
        return "TRAD"
    return "TECH_OTHER"


def peer_bucket(code, market):
    sg = sector_group(code)
    if sg == "ETF":
        return "ETF"
    if sg == "FIN":
        return f"FIN_{market}"
    if sg == "SHIP":
        return "SHIP"
    if sg == "TRAD":
        return f"TRAD_{market}"
    return f"TECH_{market}"


def compute_peer_median_pe(market_info):
    buckets = {}
    for code, it in market_info.items():
        if not code.isdigit() or str(code).startswith("00"):
            continue
        pe = it.get("pe")
        if pe is None or not (0 < pe < 200):
            continue
        b = peer_bucket(code, it.get("market", "TW"))
        buckets.setdefault(b, []).append(float(pe))
    medians = {}
    for b, vals in buckets.items():
        if len(vals) >= 4:
            medians[b] = statistics.median(vals)
    all_pe = [v for vals in buckets.values() for v in vals]
    medians["_ALL"] = statistics.median(all_pe) if all_pe else 18.0
    return medians


def fetch_json(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="ignore"))


def to_float(val, default=None):
    try:
        s = str(val).replace(",", "").strip()
        if not s or s in ("-", "--", "N/A", "nan", "None"):
            return default
        m = re.search(r"[-+]?\d+(?:\.\d+)?", s)
        return float(m.group(0)) if m else default
    except Exception:
        return default


def parse_tw_date(raw_val):
    if raw_val is None:
        return None
    s = str(raw_val).strip()
    if not s:
        return None
    m_iso = re.search(r"(20\d{2})[-/](\d{1,2})[-/](\d{1,2})", s)
    if m_iso:
        y, mo, d = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
        return f"{y:04d}-{mo:02d}-{d:02d}"
    digits = re.sub(r"\D", "", s)
    if len(digits) in (6, 7):
        roc_y = int(digits[:-4])
        mo = int(digits[-4:-2])
        d = int(digits[-2:])
        ad_y = roc_y + 1911
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{ad_y:04d}-{mo:02d}-{d:02d}"
    if len(digits) == 8:
        ad_y = int(digits[:4])
        mo = int(digits[4:6])
        d = int(digits[6:8])
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{ad_y:04d}-{mo:02d}-{d:02d}"
    return None


def extract_row_date(row):
    for key in ("Date", "日期", "TransDate", "TradeDate", "TradingDate"):
        if key in row and row[key]:
            parsed = parse_tw_date(row[key])
            if parsed:
                return parsed
    for v in row.values():
        parsed = parse_tw_date(v)
        if parsed:
            return parsed
    return None


def load_existing_portfolio_state(filepath="portfolio-latest.json"):
    if not os.path.exists(filepath):
        return {}, {}
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            preserved = {k: data[k] for k in PRESERVED_MANUAL_KEYS if k in data}
            prev_holdings = {}
            for item in (data.get("holdings") or []):
                if isinstance(item, dict) and item.get("code"):
                    prev_holdings[str(item["code"]).strip().upper()] = item
            return preserved, prev_holdings
    except Exception as e:
        print("Load existing portfolio-latest.json warning:", e)
    return {}, {}


def load_market_fundamentals():
    info = {}
    try:
        rows = fetch_json("https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL")
        for r in rows:
            code = str(r.get("Code", "")).strip().upper()
            if not code:
                continue
            close = to_float(r.get("ClosingPrice") or r.get("Close"))
            vol = to_float(r.get("TradeVolume"), 0)
            chg = to_float(r.get("Change"), 0)
            pct = (chg / (close - chg) * 100) if (close and chg is not None and (close - chg) > 0) else 0.0
            row_date = extract_row_date(r)
            info[code] = {
                "code": code,
                "name": str(r.get("Name", code)).strip(),
                "market": "TW",
                "close": close,
                "closeDate": row_date,
                "volLots": (vol or 0) / 1000.0,
                "chgPct": pct,
                "pe": None,
                "pb": None,
                "yieldRate": None,
            }
    except Exception as e:
        print("TWSE STOCK_DAY_ALL error:", e)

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

    try:
        rows = fetch_json("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes")
        for r in rows:
            code = str(r.get("SecuritiesCompanyCode") or r.get("Code") or "").strip().upper()
            if not code:
                continue
            close = to_float(r.get("Close") or r.get("ClosingPrice"))
            vol = to_float(r.get("TradingShares") or r.get("TradeVolume"), 0)
            chg = to_float(r.get("Change"), 0)
            pct = (chg / (close - chg) * 100) if (close and chg is not None and (close - chg) > 0) else 0.0
            row_date = extract_row_date(r)
            info[code] = {
                "code": code,
                "name": str(r.get("CompanyName") or r.get("Name") or code).strip(),
                "market": "TWO",
                "close": close,
                "closeDate": row_date,
                "volLots": (vol or 0) / 1000.0,
                "chgPct": pct,
                "pe": None,
                "pb": None,
                "yieldRate": None,
            }
    except Exception as e:
        print("TPEx close error:", e)

    try:
        rows = fetch_json("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_peratio_analysis")
        for r in rows:
            code = str(r.get("SecuritiesCompanyCode") or r.get("Code") or "").strip().upper()
            if code in info:
                info[code]["pe"] = to_float(r.get("PriceEarningRatio"))
                info[code]["pb"] = to_float(r.get("PriceBookRatio"))
                info[code]["yieldRate"] = to_float(r.get("YieldRatio"))
    except Exception as e:
        print("TPEx PE error:", e)

    return info


def get_df_last_date(df):
    if df is None or len(df) == 0:
        return None
    try:
        ts = pd.to_datetime(df.index[-1])
        if getattr(ts, "tzinfo", None) is not None:
            ts = ts.tz_convert(TZ_TW)
        return ts.strftime("%Y-%m-%d")
    except Exception:
        return None


def resolve_latest_price(official_close, official_date, yf_price, yf_date, fallback_cost=0.0):
    has_off = official_close is not None and float(official_close) > 0
    has_yf = yf_price is not None and float(yf_price) > 0

    if has_off and has_yf:
        if official_date and yf_date:
            if yf_date > official_date:
                return round(float(yf_price), 2), yf_date, "yfinance_newer_date"
            return round(float(official_close), 2), official_date, "official_close"
        return round(float(official_close), 2), (official_date or yf_date), "official_close"

    if has_off:
        return round(float(official_close), 2), official_date, "official_close_only"

    if has_yf:
        return round(float(yf_price), 2), yf_date, "yfinance_only"

    return round(float(fallback_cost or 0), 2), None, "fallback_cost"


def calc_indicators(df):
    if df is None or len(df) < 22:
        return None
    df = df.dropna(subset=["Close", "High", "Low"]).copy()
    if len(df) < 22:
        return None

    close = df["Close"].astype(float)
    high = df["High"].astype(float)
    low = df["Low"].astype(float)
    vol = df["Volume"].astype(float) if "Volume" in df.columns else pd.Series([0] * len(df))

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

    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    dif = ema12 - ema26
    dea = dif.ewm(span=9, adjust=False).mean()
    hist = dif - dea
    hist_now = float(hist.iloc[-1])
    hist_prev = float(hist.iloc[-2])

    ma20 = float(close.rolling(20).mean().iloc[-1])
    cur_price = float(close.iloc[-1])
    bias20 = ((cur_price - ma20) / ma20 * 100.0) if ma20 > 0 else 0.0

    vol5 = float(vol.tail(6).iloc[:-1].mean()) if len(vol) >= 6 else float(vol.mean())
    vol_now = float(vol.iloc[-1])
    vol_ratio = (vol_now / vol5) if vol5 > 0 else 1.0

    kd_golden = (k_prev1 <= d_prev1) and (k_now > d_now)
    kd_death = (k_prev1 >= d_prev1) and (k_now < d_now)
    return {
        "price": round(cur_price, 2),
        "lastDate": get_df_last_date(df),
        "kVal": round(k_now, 1),
        "dVal": round(d_now, 1),
        "kPrev": round(k_prev1, 1),
        "dPrev": round(d_prev1, 1),
        "kdGoldenCross": bool(kd_golden),
        "kdDeathCross": bool(kd_death),
        "macdHist": round(hist_now, 3),
        "macdPrev": round(hist_prev, 3),
        "macdHistDelta": round(hist_now - hist_prev, 3),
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
    asset = classify_asset(h["code"], h.get("group", ""))
    price = ind["price"]
    cost = h.get("avgCost", 0)
    is_profit = price > cost if cost > 0 else False
    k, d, bias = ind["kVal"], ind["dVal"], ind["bias20"]
    k_up = k > d
    kd_golden = bool(ind.get("kdGoldenCross", False))
    kd_death = bool(ind.get("kdDeathCross", False))
    macd_up = bool(ind.get("macdTurningUp", False))
    macd_hist = ind.get("macdHist", 0.0) or 0.0
    macd_delta = ind.get("macdHistDelta", 0.0) or 0.0
    macd_weak = (not macd_up) and (macd_hist <= 0 or macd_delta < 0)

    is_low_zone = k <= 20
    macd_recover = macd_up or (macd_delta > 0)
    touch_bottom_hint = is_low_zone and (macd_delta > 0)
    near_low_gc = is_low_zone and (not k_up) and ((d - k) <= 3.5) and macd_recover
    low_gc = is_low_zone and kd_golden and k_up

    if asset != "high_div" and is_profit:
        red_bias = 8.0 if asset == "market_etf" else (10.0 if asset == "active_etf" else 12.0)
        red_act = "調節30%轉現金" if asset == "market_etf" else ("調節40~50%轉現金" if asset == "active_etf" else "已翻正分批停利")
        if (k >= 85 and (kd_death or macd_weak or bias >= red_bias * 0.7)) or (bias >= red_bias and (kd_death or macd_weak)) or (k >= 80 and kd_death and macd_weak):
            return "red", "高檔賣點", red_act

    if low_gc:
        act = "分批加碼領息" if asset == "high_div" else "20下剛金叉確認"
        return "green", "低檔金叉", act

    blue_bias = -5.0 if asset == "high_div" else (-7.0 if asset == "market_etf" else (-8.0 if asset == "active_etf" else -10.0))
    pe_ok = (asset != "stock") or (pe is None or pe > 0)
    if (is_low_zone or bias <= blue_bias) and pe_ok and macd_recover:
        hint_prefix = "觸底觀察 · " if touch_bottom_hint else ""
        act = hint_prefix + ("左側小額試單" if asset == "stock" else "越跌越買撿便宜")
        return "blue", "超跌低買", act

    if k_up and k <= 60 and macd_up and (kd_golden or ind["volRatio"] >= 1.1):
        act = "分批加碼領息" if asset == "high_div" else ("金叉＋MACD翻揚可加碼" if kd_golden else "動能續強偏多")
        return "green", "升溫買點", act

    if (not k_up) and (kd_death or bias < -1.5) and macd_weak:
        prefix = "⚡ 準金叉觀察 · " if near_low_gc else ("觸底觀察 · " if touch_bottom_hint else "")
        act = prefix + ("不接刀" if near_low_gc else "先觀望不接刀")
        return "gray", "弱勢整理", act

    y_prefix = "⚡ 準金叉觀察 · " if near_low_gc else ("觸底觀察 · " if touch_bottom_hint else "")
    act = y_prefix + ("續抱領息" if asset == "high_div" else "觀察等雙確認")
    return "yellow", "價值打底", act


def score_radar_candidate(item, ind, peer_medians):
    score = 0
    reasons = []
    pe = item.get("pe")
    pb = item.get("pb")
    yld = item.get("yieldRate")
    code = str(item["code"]).upper()
    sg = sector_group(code)

    if sg == "ETF":
        score += 14
        if yld and yld >= 5.0:
            score += 10
            reasons.append(f"高息{yld:.1f}%")
    else:
        bucket = peer_bucket(code, item.get("market", "TW"))
        peer_pe = peer_medians.get(bucket) or peer_medians.get("_ALL", 18.0)
        if pe and pe > 0 and peer_pe > 0:
            rel_pe = pe / peer_pe
            if rel_pe <= 0.75:
                score += 22
                reasons.append(f"同業折價(PE {pe:.1f} vs {peer_pe:.1f})")
            elif rel_pe <= 1.05:
                score += 14
                reasons.append(f"同業合理(PE {pe:.1f} vs {peer_pe:.1f})")
            elif rel_pe <= 1.35:
                score += 6
                reasons.append(f"略高同業(PE {pe:.1f})")
            else:
                score -= 8
        elif pe is not None and pe <= 0:
            score -= 10

        if yld and yld >= 4.5:
            score += 5
            reasons.append(f"殖利率{yld:.1f}%")
        elif pb and 0 < pb <= 1.5:
            score += 5
            reasons.append(f"低PB({pb:.1f})")

    k, d = ind["kVal"], ind["dVal"]
    kd_golden = bool(ind.get("kdGoldenCross", False))
    kd_death = bool(ind.get("kdDeathCross", False))
    macd_up = bool(ind.get("macdTurningUp", False))
    macd_hist = ind.get("macdHist", 0.0) or 0.0

    if kd_golden and macd_up and k <= 20:
        score += 42
        reasons.append("低檔(≤20)金叉＋MACD雙確認")
    elif kd_golden and k <= 20:
        score += 28
        reasons.append("低檔(≤20)KD金叉")
    elif kd_golden and macd_up and k <= 35:
        score += 26
        reasons.append("中低檔金叉＋MACD雙確認")
    elif kd_golden and k <= 65:
        score += 10
        reasons.append("中檔金叉(留意反壓)")

    if macd_up and macd_hist > 0:
        score += 20
        reasons.append("MACD柱狀翻紅放大")
    elif macd_up:
        score += 16
        reasons.append("MACD柱狀向上翻揚")
    elif not macd_up and macd_hist < 0:
        score -= 18
        reasons.append("MACD柱狀轉弱")

    if k <= 20 and macd_up:
        score += 18
        reasons.append("KD≤20＋MACD翻揚")
    elif k <= 20:
        score += 8
        reasons.append("KD≤20低檔")
    elif k > d and k <= 50 and macd_up:
        score += 10
        reasons.append("K>D低檔偏多")

    if kd_death and k >= 75:
        score -= 25
        reasons.append("高檔死叉警戒")
    elif k >= 85:
        score -= 30
        reasons.append("KD≥85高檔熱區")

    bias = ind["bias20"]
    if -12 <= bias <= -5 and macd_up:
        score += 16
        reasons.append(f"月線超跌回升({bias:.1f}%)")
    elif -3 <= bias <= 4 and (kd_golden or macd_up):
        score += 12
        reasons.append("月線起漲區")
    elif bias > 10:
        score -= 20

    vr = ind["volRatio"]
    if 1.2 <= vr <= 2.5 and (kd_golden or macd_up):
        score += 10
        reasons.append(f"溫和出量({vr:.1f}x)")
    elif vr > 3.5:
        score -= 6

    score = max(0, min(100, int(round(score))))

    if k <= 20 and kd_golden and macd_up:
        light, label, act = "green", "低檔金叉", "20下金叉＋MACD雙確認"
    elif k <= 20 and macd_up:
        light, label, act = "blue", "超跌低買", "低檔超賣＋動能翻揚分批低接"
    elif kd_golden and macd_up and k <= 35:
        light, label, act = "green", "升溫買點", "中低檔雙確認可試單"
    else:
        light, label, act = "yellow", "價值打底", "等待低檔雙訊號共振"

    return score, light, label, act, " + ".join(reasons[:3]) or "同業相對評分候選"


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
    yf_tickers = [f"{c}.{'TWO' if m == 'TWO' else 'TW'}" for c, m in code_market_list]
    if not yf_tickers:
        return {}
    result = {}
    chunk_size = 30
    for i in range(0, len(yf_tickers), chunk_size):
        chunk = yf_tickers[i:i + chunk_size]
        for attempt in range(2):
            try:
                data = yf.download(
                    chunk,
                    period="1y",
                    interval="1d",
                    group_by="ticker",
                    auto_adjust=False,
                    progress=False,
                    threads=False,
                )
                if len(chunk) == 1:
                    t = chunk[0]
                    code = t.split(".")[0]
                    result[code] = data
                else:
                    for t in chunk:
                        code = t.split(".")[0]
                        if hasattr(data, "columns") and isinstance(data.columns, pd.MultiIndex):
                            if t in data.columns.get_level_values(0):
                                result[code] = data[t]
                break
            except Exception as e:
                print(f"yf.download chunk attempt {attempt + 1} error:", e)
                time.sleep(1.5)
    return result


def parse_roc_or_iso_date(raw_val):
    if raw_val is None:
        return None
    s = str(raw_val).strip()
    if not s:
        return None
    m_iso = re.search(r"(20\d{2})[-/](\d{1,2})[-/](\d{1,2})", s)
    if m_iso:
        y, mo, d = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
        return f"{y:04d}-{mo:02d}-{d:02d}"
    m_roc = re.search(r"(\d{2,3})[/.-](\d{1,2})[/.-](\d{1,2})", s)
    if m_roc:
        y = int(m_roc.group(1)) + 1911
        mo, d = int(m_roc.group(2)), int(m_roc.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}"
    digits = re.sub(r"\D", "", s)
    if len(digits) in (6, 7):
        y = int(digits[:-4]) + 1911
        mo, d = int(digits[-4:-2]), int(digits[-2:])
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}"
    if len(digits) == 8:
        y, mo, d = int(digits[:4]), int(digits[4:6]), int(digits[6:8])
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}"
    return None


def fetch_dividend_announcements(holdings_list):
    target_codes = {str(h["code"]).strip().upper(): h for h in holdings_list}
    announcements = []
    endpoints = [
        ("TWSE", "https://openapi.twse.com.tw/v1/exchangeReport/TWT48U_ALL"),
        ("TPEx", "https://www.tpex.org.tw/openapi/v1/tpex_ex_dividend_rights"),
        ("TPEx_ALT", "https://www.tpex.org.tw/openapi/v1/mops_ex_dividend_rights"),
    ]
    for src_name, url in endpoints:
        try:
            rows = fetch_json(url)
            if not isinstance(rows, list):
                continue
            for r in rows:
                code = str(
                    r.get("Code")
                    or r.get("SecuritiesCompanyCode")
                    or r.get("CompanyCode")
                    or ""
                ).strip().upper()
                if code not in target_codes:
                    continue
                ex_raw = (
                    r.get("Date") or r.get("ExDividendDate") or r.get("ExRightsDate")
                    or r.get("除權息日期") or r.get("除息日") or r.get("除權日")
                )
                pay_raw = (
                    r.get("PaymentDate") or r.get("DividendPaymentDate") or r.get("CashDividendPaymentDate")
                    or r.get("發放日") or r.get("股利發放日") or r.get("現金股利發放日")
                )
                cash_div = to_float(
                    r.get("CashDividend") or r.get("CashEarningsDistribution") or r.get("現金股利") or r.get("每股現金股利")
                )
                stock_div = to_float(
                    r.get("StockDividend") or r.get("BonusShares") or r.get("無償配股率") or r.get("每股無償配股")
                )
                event_type = str(r.get("EventType") or r.get("除權息") or ("除息" if (cash_div or 0) > 0 else "除權息")).strip()
                ex_date = parse_roc_or_iso_date(ex_raw)
                pay_date = parse_roc_or_iso_date(pay_raw)
                estimated_pay = False
                if not pay_date and ex_date and (cash_div or 0) > 0:
                    try:
                        ex_dt = datetime.strptime(ex_date, "%Y-%m-%d")
                        pay_date = (ex_dt + timedelta(days=25)).strftime("%Y-%m-%d")
                        estimated_pay = True
                    except Exception:
                        pass
                ref_date = pay_date or ex_date
                if ref_date and ref_date < (datetime.strptime(TODAY_STR, "%Y-%m-%d") - timedelta(days=30)).strftime("%Y-%m-%d"):
                    continue
                h_info = target_codes[code]
                announcements.append({
                    "id": f"AUTO_{code}_{ex_date or 'NA'}_{pay_date or 'NA'}",
                    "code": code,
                    "name": h_info["name"],
                    "group": h_info["group"],
                    "eventType": event_type,
                    "exDate": ex_date,
                    "payDate": pay_date,
                    "estimatedPayDate": estimated_pay,
                    "perShare": round(float(cash_div), 4) if cash_div is not None else 0.0,
                    "stockPerShare": round(float(stock_div), 4) if stock_div is not None else 0.0,
                    "source": src_name,
                    "updatedAt": NOW_STR,
                })
        except Exception as e:
            print(f"Dividend announcement fetch warning ({src_name}):", e)

    dedup = {}
    for item in announcements:
        key = (item["code"], item.get("exDate"), item.get("payDate"), item.get("perShare"), item.get("stockPerShare"))
        if key not in dedup:
            dedup[key] = item
    return sorted(dedup.values(), key=lambda x: (x.get("exDate") or "9999-99-99", x.get("payDate") or "9999-99-99", x["code"]))


def main():
    print(f"[{NOW_STR}] 開始執行台股三大部隊 v12.3 自動更新...")
    preserved_state, prev_holdings_map = load_existing_portfolio_state("portfolio-latest.json")
    market_info = load_market_fundamentals()
    peer_medians = compute_peer_median_pe(market_info)
    print(f"已載入全市場總表：{len(market_info)} 檔 | 同業 PE 中位數：{peer_medians}")

    h_pairs = [(h["code"], h["market"]) for h in HOLDINGS]
    h_hist = download_history_batch(h_pairs)

    out_holdings = []
    for h in HOLDINGS:
        code = h["code"]
        m_data = market_info.get(code, {})
        pe = m_data.get("pe")
        yld = m_data.get("yieldRate")
        official_close = m_data.get("close")
        official_date = m_data.get("closeDate")
        ind = calc_indicators(h_hist.get(code))

        prev_h = prev_holdings_map.get(code, {}) if isinstance(prev_holdings_map, dict) else {}
        kept_shares = int(prev_h["shares"]) if prev_h.get("shares") not in (None, "", 0) and float(prev_h.get("shares") or 0) > 0 else h.get("shares")
        kept_avg_cost = round(float(prev_h["avgCost"]), 2) if prev_h.get("avgCost") not in (None, "", 0) and float(prev_h.get("avgCost") or 0) > 0 else h.get("avgCost", 0)
        h_eval = {**h, "avgCost": kept_avg_cost}
        if kept_shares is not None:
            h_eval["shares"] = kept_shares

        if ind:
            resolved_price, price_date, price_src = resolve_latest_price(
                official_close=official_close,
                official_date=official_date,
                yf_price=ind["price"],
                yf_date=ind.get("lastDate"),
                fallback_cost=kept_avg_cost,
            )
            ind_for_eval = {**ind, "price": resolved_price}
            light, label, action = evaluate_holding_health(h_eval, ind_for_eval, pe)
            trend = "up" if ind["kVal"] > ind["dVal"] else ("down" if ind["kVal"] < ind["dVal"] else "flat")
            date_tag = f" ({price_date})" if price_date else ""
            entry = {
                "code": code,
                "name": h["name"],
                "group": h["group"],
                "currentPrice": resolved_price,
                "priceDate": price_date,
                "priceSource": price_src,
                "kVal": ind["kVal"],
                "dVal": ind["dVal"],
                "kPrev": ind["kPrev"],
                "dPrev": ind["dPrev"],
                "kdGoldenCross": ind["kdGoldenCross"],
                "kdDeathCross": ind["kdDeathCross"],
                "macdHist": ind["macdHist"],
                "macdPrev": ind["macdPrev"],
                "macdHistDelta": ind["macdHistDelta"],
                "macdTurningUp": ind["macdTurningUp"],
                "bias20": ind["bias20"],
                "volRatio": ind["volRatio"],
                "pe": pe,
                "yieldRate": yld,
                "trend": trend,
                "trendNote": f"{action}{date_tag}",
                "healthLight": light,
                "healthLabel": label,
                "healthAction": action,
                "synced": True,
            }
            if kept_shares is not None:
                entry["shares"] = kept_shares
            if kept_avg_cost is not None and kept_avg_cost > 0:
                entry["avgCost"] = kept_avg_cost
            out_holdings.append(entry)
        else:
            prev_h = prev_holdings_map.get(code, {})
            prev_price = to_float(prev_h.get("currentPrice"))
            prev_date = prev_h.get("priceDate")
            fallback_price, price_date, price_src = resolve_latest_price(
                official_close=official_close,
                official_date=official_date,
                yf_price=prev_price,
                yf_date=prev_date,
                fallback_cost=h.get("avgCost", 0),
            )
            date_tag = f" ({price_date})" if price_date else ""
            kept_k = to_float(prev_h.get("kVal"), 50.0)
            kept_d = to_float(prev_h.get("dVal"), 50.0)
            kept_k_prev = to_float(prev_h.get("kPrev"), kept_k)
            kept_d_prev = to_float(prev_h.get("dPrev"), kept_d)
            kept_macd_hist = to_float(prev_h.get("macdHist"), 0.0)
            kept_macd_prev = to_float(prev_h.get("macdPrev"), 0.0)
            kept_macd_delta = to_float(prev_h.get("macdHistDelta"), round(kept_macd_hist - kept_macd_prev, 3))
            kept_macd_up = bool(prev_h.get("macdTurningUp", False))
            kept_bias20 = to_float(prev_h.get("bias20"), 0.0)
            kept_vol_ratio = to_float(prev_h.get("volRatio"), 1.0)
            kept_trend = prev_h.get("trend") or "flat"
            kept_light = prev_h.get("healthLight") or "yellow"
            kept_label = prev_h.get("healthLabel") or "價值打底"
            kept_action = prev_h.get("healthAction") or "沿用官方收盤價"
            fallback_entry = {
                "code": code,
                "name": h["name"],
                "group": h["group"],
                "currentPrice": fallback_price,
                "priceDate": price_date,
                "priceSource": price_src,
                "kVal": kept_k,
                "dVal": kept_d,
                "kPrev": kept_k_prev,
                "dPrev": kept_d_prev,
                "kdGoldenCross": bool(prev_h.get("kdGoldenCross", False)),
                "kdDeathCross": bool(prev_h.get("kdDeathCross", False)),
                "macdHist": kept_macd_hist,
                "macdPrev": kept_macd_prev,
                "macdHistDelta": kept_macd_delta,
                "macdTurningUp": kept_macd_up,
                "bias20": kept_bias20,
                "volRatio": kept_vol_ratio,
                "pe": pe,
                "yieldRate": yld,
                "trend": kept_trend,
                "trendNote": f"沿用官方收盤價（保留前次KD）{date_tag}",
                "healthLight": kept_light,
                "healthLabel": kept_label,
                "healthAction": kept_action,
                "synced": bool(official_close is not None and float(official_close) > 0),
            }
            if kept_shares is not None:
                fallback_entry["shares"] = kept_shares
            if kept_avg_cost is not None and kept_avg_cost > 0:
                fallback_entry["avgCost"] = kept_avg_cost
            out_holdings.append(fallback_entry)

    auto_dividends = fetch_dividend_announcements(HOLDINGS)
    print(f"已查詢持股除權息公告：{len(auto_dividends)} 筆")

    portfolio_payload = {
        "updatedAt": NOW_STR,
        "marketDate": TODAY_STR,
        **preserved_state,
        "autoDividends": auto_dividends,
        "holdings": out_holdings,
    }
    with open("portfolio-latest.json", "w", encoding="utf-8") as f:
        json.dump(portfolio_payload, f, ensure_ascii=False, indent=2)
    print(f"已寫入 portfolio-latest.json（{len(out_holdings)} 檔，保留手動欄位：{list(preserved_state.keys())}）")

    watchlist = load_watchlist("watchlist.txt")

    # 跨大類分流候選：同業估值折價/合理、航運/傳產量能、電子/動能高量
    value_pool = []
    ship_trad_pool = []
    tech_momentum_pool = []

    for code, it in market_info.items():
        if not code.isdigit() and not code.startswith("00"):
            continue
        if len(code) > 6 or not it.get("close") or it["close"] < 10:
            continue
        if it["volLots"] < 600 or it["chgPct"] > 8.0:
            continue
        sg = sector_group(code)
        pe, pb, yld = it.get("pe"), it.get("pb"), it.get("yieldRate")
        bucket = peer_bucket(code, it.get("market", "TW"))
        peer_pe = peer_medians.get(bucket) or peer_medians.get("_ALL", 18.0)

        rel_ok = (pe is not None and 0 < pe <= peer_pe * 1.2)
        is_val = rel_ok or (yld is not None and yld >= 4.5) or (pb is not None and 0 < pb <= 1.6)
        if is_val:
            value_pool.append(it)
        if sg in ("SHIP", "TRAD") and it["volLots"] >= 1200:
            ship_trad_pool.append(it)
        elif sg == "TECH_OTHER" and it["volLots"] >= 2500:
            tech_momentum_pool.append(it)

    value_pool.sort(key=lambda x: x["volLots"], reverse=True)
    ship_trad_pool.sort(key=lambda x: x["volLots"], reverse=True)
    tech_momentum_pool.sort(key=lambda x: x["volLots"], reverse=True)

    scan_top = value_pool[:50] + ship_trad_pool[:30] + tech_momentum_pool[:30]

    held_codes = {str(h["code"]).strip().upper() for h in HOLDINGS}
    merged = {}
    for code in watchlist:
        if code in held_codes:
            continue
        m = market_info.get(code, {"code": code, "name": code, "market": "TW"})
        merged[code] = {**m, "source": "WATCHLIST"}
    for it in scan_top:
        if it["code"] not in merged and it["code"] not in held_codes:
            merged[it["code"]] = {**it, "source": "SCAN"}

    radar_pairs = [(c, v.get("market", "TW")) for c, v in merged.items()]
    print(f"進入第二關技術面評分標的共 {len(radar_pairs)} 檔（手動觀察 {len(watchlist)} 檔）")
    r_hist = download_history_batch(radar_pairs)

    scored_list = []
    for code, it in merged.items():
        ind = calc_indicators(r_hist.get(code))
        if not ind:
            continue
        score, light, label, act, reason = score_radar_candidate(it, ind, peer_medians)
        resolved_price, _, _ = resolve_latest_price(
            official_close=it.get("close"),
            official_date=it.get("closeDate"),
            yf_price=ind["price"],
            yf_date=ind.get("lastDate"),
            fallback_cost=ind["price"],
        )
        scored_list.append({
            "code": code,
            "name": it.get("name", code),
            "source": it["source"],
            "sector": sector_group(code),
            "price": resolved_price,
            "score": score,
            "light": light,
            "lightLabel": label,
            "action": act,
            "pe": it.get("pe"),
            "yieldRate": it.get("yieldRate"),
            "kVal": ind["kVal"],
            "dVal": ind["dVal"],
            "kdGoldenCross": ind["kdGoldenCross"],
            "macdTurningUp": ind["macdTurningUp"],
            "bias20": ind["bias20"],
            "volRatio": ind["volRatio"],
            "reason": reason,
        })

    # 嚴格只抓「低檔 (KD <= 20)」或「中低檔 (KD <= 35) 金叉＋MACD翻揚雙確認」，排除聯電這種 40~55 中軸假金叉
    strict_filtered = [
        x for x in scored_list
        if x["score"] >= 55 and (
            (x.get("kVal", 50) <= 20 and (x.get("kdGoldenCross") or x.get("macdTurningUp")))
            or (x.get("kVal", 50) <= 35 and x.get("kdGoldenCross") and x.get("macdTurningUp"))
        )
    ]
    strict_filtered.sort(key=lambda x: x["score"], reverse=True)

    # Top 10 跨大類分散上限（不足 10 檔再由高分候補遞補）
    sector_caps = {"FIN": 3, "SHIP": 3, "TRAD": 4, "ETF": 3, "TECH_OTHER": 6}
    sector_counts = {k: 0 for k in sector_caps}
    top10 = []
    overflow = []

    for row in strict_filtered:
        sg = row.get("sector") or sector_group(row["code"])
        cap = sector_caps.get(sg, 5)
        if sector_counts.get(sg, 0) >= cap:
            overflow.append(row)
            continue
        top10.append(row)
        sector_counts[sg] = sector_counts.get(sg, 0) + 1
        if len(top10) == 10:
            break

    for row in overflow:
        if len(top10) == 10:
            break
        top10.append(row)

    for idx, row in enumerate(top10, 1):
        row["rank"] = idx

    with open("radar-latest.json", "w", encoding="utf-8") as f:
        json.dump({"updatedAt": NOW_STR, "items": top10}, f, ensure_ascii=False, indent=2)
    print(f"已寫入 radar-latest.json（嚴格篩選 Top {len(top10)}，分佈：{sector_counts}）")


if __name__ == "__main__":
    main()
