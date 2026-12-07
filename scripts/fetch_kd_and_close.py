import json
import yfinance as yf

HOLDINGS_BASE = [
    {"id": "00919", "code": "00919", "name": "群益台灣精選高息", "group": "核心地基", "shares": 25450, "avgCost": 23.64, "currentPrice": 23.70, "market": "TW", "kVal": 54.2, "dVal": 48.6, "trend": "up", "trendNote": "黃金交叉"},
    {"id": "009816", "code": "009816", "name": "凱基台灣TOP50", "group": "核心地基", "shares": 42125, "avgCost": 11.62, "currentPrice": 12.15, "market": "TW", "kVal": 61.5, "dVal": 55.1, "trend": "up", "trendNote": "沿5MA上攻"},
    {"id": "00878", "code": "00878", "name": "國泰永續高股息", "group": "核心地基", "shares": 6020, "avgCost": 21.01, "currentPrice": 22.35, "market": "TW", "kVal": 58.0, "dVal": 52.3, "trend": "up", "trendNote": "K>D偏多"},
    {"id": "0050", "code": "0050", "name": "元大台灣50", "group": "核心地基", "shares": 1199, "avgCost": 75.77, "currentPrice": 256.80, "market": "TW", "kVal": 64.8, "dVal": 59.0, "trend": "up", "trendNote": "多頭排列"},
    {"id": "00918", "code": "00918", "name": "大華優利高填息30", "group": "核心地基", "shares": 2931, "avgCost": 33.09, "currentPrice": 24.13, "market": "TW", "kVal": 42.1, "dVal": 45.8, "trend": "down", "trendNote": "K<D整理"},
    {"id": "00981A", "code": "00981A", "name": "主動統一台股增長", "group": "加速器", "shares": 24580, "avgCost": 21.43, "currentPrice": 18.25, "market": "TW", "kVal": 48.5, "dVal": 41.2, "trend": "up", "trendNote": "低檔翻揚"},
    {"id": "00982A", "code": "00982A", "name": "主動群益台灣強棒", "group": "加速器", "shares": 25863, "avgCost": 16.60, "currentPrice": 14.80, "market": "TW", "kVal": 44.0, "dVal": 39.5, "trend": "up", "trendNote": "築底回溫"},
    {"id": "00991A", "code": "00991A", "name": "主動復華未來50", "group": "加速器", "shares": 31319, "avgCost": 18.77, "currentPrice": 16.50, "market": "TW", "kVal": 46.2, "dVal": 42.0, "trend": "up", "trendNote": "K向上穿越D"},
    {"id": "00988A", "code": "00988A", "name": "主動統一全球創新", "group": "加速器", "shares": 27110, "avgCost": 13.89, "currentPrice": 11.65, "market": "TW", "kVal": 52.8, "dVal": 46.4, "trend": "up", "trendNote": "創新題材回溫"},
    {"id": "2313", "code": "2313", "name": "華通", "group": "突擊個股", "shares": 688, "avgCost": 244.28, "currentPrice": 217.00, "market": "TW", "kVal": 74.6, "dVal": 66.2, "trend": "up", "trendNote": "5MA強勢守穩"},
    {"id": "2449", "code": "2449", "name": "京元電子", "group": "突擊個股", "shares": 774, "avgCost": 284.40, "currentPrice": 201.00, "market": "TW", "kVal": 71.2, "dVal": 63.8, "trend": "up", "trendNote": "KD高檔鈍化"},
    {"id": "2406", "code": "2406", "name": "國碩", "group": "突擊個股", "shares": 4150, "avgCost": 43.76, "currentPrice": 24.50, "market": "TW", "kVal": 31.4, "dVal": 36.9, "trend": "down", "trendNote": "弱勢築底"},
    {"id": "6155", "code": "6155", "name": "鈞寶", "group": "突擊個股", "shares": 1945, "avgCost": 80.83, "currentPrice": 37.85, "market": "TW", "kVal": 28.5, "dVal": 34.1, "trend": "down", "trendNote": "K<D偏弱"},
    {"id": "6693", "code": "6693", "name": "廣閎科", "group": "突擊個股", "shares": 730, "avgCost": 233.79, "currentPrice": 100.50, "market": "TWO", "kVal": 35.2, "dVal": 38.0, "trend": "down", "trendNote": "均線下彎"},
    {"id": "5425", "code": "5425", "name": "台半", "group": "突擊個股", "shares": 590, "avgCost": 122.62, "currentPrice": 78.50, "market": "TWO", "kVal": 39.8, "dVal": 41.2, "trend": "down", "trendNote": "整理待轉強"},
    {"id": "6217", "code": "6217", "name": "中探針", "group": "突擊個股", "shares": 393, "avgCost": 226.95, "currentPrice": 112.00, "market": "TWO", "kVal": 43.5, "dVal": 40.1, "trend": "up", "trendNote": "低檔黃金交叉"},
    {"id": "3357", "code": "3357", "name": "臺慶科", "group": "突擊個股", "shares": 189, "avgCost": 283.77, "currentPrice": 145.00, "market": "TWO", "kVal": 36.0, "dVal": 39.4, "trend": "down", "trendNote": "量縮整理"},
    {"id": "2481", "code": "2481", "name": "強茂", "group": "突擊個股", "shares": 307, "avgCost": 194.49, "currentPrice": 82.00, "market": "TW", "kVal": 33.7, "dVal": 37.5, "trend": "down", "trendNote": "K值向下"},
    {"id": "8422", "code": "8422", "name": "可寧衛", "group": "突擊個股", "shares": 592, "avgCost": 30.79, "currentPrice": 21.50, "market": "TW", "kVal": 45.0, "dVal": 44.8, "trend": "flat", "trendNote": "橫盤均線糾結"},
    {"id": "6127", "code": "6127", "name": "九豪", "group": "突擊個股", "shares": 176, "avgCost": 69.10, "currentPrice": 36.50, "market": "TWO", "kVal": 29.8, "dVal": 35.2, "trend": "down", "trendNote": "弱勢整理"},
]

def calc_kd_933(df):
    if df is None or len(df) < 10:
        return None, None
    highs = df["High"].dropna()
    lows = df["Low"].dropna()
    closes = df["Close"].dropna()
    n = min(len(highs), len(lows), len(closes))
    if n < 10:
        return None, None
    highs = highs.iloc[-n:].tolist()
    lows = lows.iloc[-n:].tolist()
    closes = closes.iloc[-n:].tolist()

    k = 50.0
    d = 50.0
    for i in range(8, n):
        h9 = max(highs[i - 8:i + 1])
        l9 = min(lows[i - 8:i + 1])
        c = closes[i]
        rsv = 50.0 if h9 == l9 else ((c - l9) / (h9 - l9)) * 100.0
        k = (2.0 / 3.0) * k + (1.0 / 3.0) * rsv
        d = (2.0 / 3.0) * d + (1.0 / 3.0) * k
    return round(k, 1), round(d, 1)

result_holdings = []
for item in HOLDINGS_BASE:
    suffix = ".TWO" if item["market"] == "TWO" else ".TW"
    ticker = f"{item['code']}{suffix}"
    row = dict(item)
    row["synced"] = False
    try:
        hist = yf.Ticker(ticker).history(period="2mo")
        if hist is not None and not hist.empty:
            closes = hist["Close"].dropna()
            if not closes.empty:
                latest_close = round(float(closes.iloc[-1]), 2)
                row["currentPrice"] = latest_close
                row["synced"] = True
            k_val, d_val = calc_kd_933(hist)
            if k_val is not None and d_val is not None:
                row["kVal"] = k_val
                row["dVal"] = d_val
                if k_val > d_val:
                    row["trend"] = "up"
                    row["trendNote"] = "K>D偏多"
                elif k_val < d_val:
                    row["trend"] = "down"
                    row["trendNote"] = "K<D整理"
                else:
                    row["trend"] = "flat"
                    row["trendNote"] = "盤整觀察"
    except Exception:
        pass
    result_holdings.append(row)

with open("portfolio-latest.json", "w", encoding="utf-8") as f:
    json.dump({"holdings": result_holdings}, f, ensure_ascii=False, indent=2)
