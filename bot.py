import os
import time
import io
import requests
import pandas as pd
from datetime import datetime

# ===== Load config from environment =====
API_KEY    = os.getenv("ALPACA_API_KEY")
API_SECRET = os.getenv("ALPACA_API_SECRET")
SYMBOLS    = os.getenv("SYMBOLS", "spy.us").split(",")  # Default: SPY
QTY        = int(os.getenv("QTY", "10"))  # Default: 10 acciones
SLEEP_SECONDS = 60 * 60 * 24  # run once per day

BASE_ACCOUNT = "https://paper-api.alpaca.markets/v2/account"
BASE_ORDERS  = "https://paper-api.alpaca.markets/v2/orders"


def check_account():
    headers = {"APCA-API-KEY-ID": API_KEY, "APCA-API-SECRET-KEY": API_SECRET}
    r = requests.get(BASE_ACCOUNT, headers=headers, timeout=10)
    if r.status_code == 200:
        acc = r.json()
        print("✅ Alpaca account connected:", acc["account_number"], "Status:", acc["status"])
    else:
        print("❌ Error connecting to Alpaca:", r.status_code, r.text)
        raise SystemExit


def place_order(side, qty, symbol):
    headers = {
        "APCA-API-KEY-ID": API_KEY,
        "APCA-API-SECRET-KEY": API_SECRET,
        "Content-Type": "application/json"
    }
    # Alpaca quiere tickers sin .US
    alpaca_symbol = symbol.upper().replace(".US", "")
    body = {
        "symbol": alpaca_symbol,
        "qty": qty,
        "side": side,
        "type": "market",
        "time_in_force": "gtc"
    }
    r = requests.post(BASE_ORDERS, headers=headers, json=body, timeout=10)
    print(f"📤 Order sent -> {alpaca_symbol} {side.upper()} x{qty} | Status {r.status_code}")


def macd_signals(closes: pd.Series):
    ema12 = closes.ewm(span=12, adjust=False).mean()
    ema26 = closes.ewm(span=26, adjust=False).mean()
    macd  = ema12 - ema26
    signal = macd.ewm(span=9, adjust=False).mean()

    buy  = macd.iloc[-1] > signal.iloc[-1] and macd.iloc[-2] <= signal.iloc[-2]
    sell = macd.iloc[-1] < signal.iloc[-1] and macd.iloc[-2] >= signal.iloc[-2]
    return buy, sell, float(macd.iloc[-1]), float(signal.iloc[-1])


def get_closes_stooq(symbol: str, days: int = 200) -> pd.Series:
    """Daily closes via Stooq CSV (no key)."""
    url = f"https://stooq.com/q/d/l/?s={symbol}&i=d"
    r = requests.get(url, timeout=15)
    if r.status_code != 200 or not r.text or r.text.strip() == "404 Not Found":
        raise RuntimeError(f"Stooq error: {r.status_code} {r.text[:120]}")
    df = pd.read_csv(io.StringIO(r.text))
    if "Close" not in df.columns or df["Close"].isna().all():
        raise RuntimeError(f"Stooq returned no Close data for {symbol}")
    df["Date"] = pd.to_datetime(df["Date"])
    df.sort_values("Date", inplace=True)
    s = df["Close"].dropna()
    if len(s) > days:
        s = s[-days:]
    s.index = df.loc[s.index, "Date"]
    return s


if __name__ == "__main__":
    print("🚀 MACD Multi-Symbol Bot (Stooq + Alpaca) started.")
    check_account()

    while True:
        for sym in SYMBOLS:
            try:
                closes = get_closes_stooq(sym, days=200)
                if len(closes) < 35:
                    print(f"⚠️ Not enough data yet for {sym.upper()}")
                    continue

                buy, sell, macd_val, sig_val = macd_signals(closes)
                last_close = float(closes.iloc[-1])
                print(f"[{datetime.now()}] {sym.upper()} LastClose={last_close:.2f} "
                      f"MACD={macd_val:.4f} Signal={sig_val:.4f} Buy={buy} Sell={sell}")

                if buy:
                    place_order("buy", QTY, sym)
                elif sell:
                    place_order("sell", QTY, sym)

            except Exception as e:
                print(f"❌ Error with {sym}: {e}")

        time.sleep(SLEEP_SECONDS)
