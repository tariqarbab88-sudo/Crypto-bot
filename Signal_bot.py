import os
import requests
import datetime as dt

COINS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT"]
HOSTS = ["https://data-api.binance.vision", "https://api.binance.com"]
TOKEN = os.getenv("TELEGRAM_TOKEN")
CHAT = os.getenv("TELEGRAM_CHAT_ID")


def klines(sym, interval="4h", limit=300):
    err = None
    for h in HOSTS:
        try:
            r = requests.get(f"{h}/api/v3/klines",
                             params={"symbol": sym, "interval": interval, "limit": limit},
                             timeout=20)
            r.raise_for_status()
            return r.json()[:-1]
        except Exception as e:
            err = e
    raise err


def ema(v, n):
    k = 2 / (n + 1)
    out = [v[0]]
    for x in v[1:]:
        out.append(x * k + out[-1] * (1 - k))
    return out


def rsi(c, n=14):
    g = l = 0
    for i in range(1, n + 1):
        d = c[i] - c[i - 1]
        g += max(d, 0)
        l += max(-d, 0)
    g /= n
    l /= n
    out = [None] * n
    out.append(100 if l == 0 else 100 - 100 / (1 + g / l))
    for i in range(n + 1, len(c)):
        d = c[i] - c[i - 1]
        g = (g * (n - 1) + max(d, 0)) / n
        l = (l * (n - 1) + max(-d, 0)) / n
        out.append(100 if l == 0 else 100 - 100 / (1 + g / l))
    return out


def atr(h, l, c, n=14):
    tr = [h[0] - l[0]] + [max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
                          for i in range(1, len(c))]
    a = sum(tr[:n]) / n
    out = [None] * (n - 1) + [a]
    for i in range(n, len(c)):
        a = (a * (n - 1) + tr[i]) / n
        out.append(a)
    return out


def fmt(x):
    return f"{x:,.2f}" if x >= 100 else f"{x:,.4f}"


def analyze(sym):
    k = klines(sym)
    h = [float(x[2]) for x in k]
    l = [float(x[3]) for x in k]
    c = [float(x[4]) for x in k]
    v = [float(x[5]) for x in k]

    e50, e200 = ema(c, 50), ema(c, 200)
    r = rsi(c)
    macd_line = [a - b for a, b in zip(ema(c, 12), ema(c, 26))]
    hist = [a - b for a, b in zip(macd_line, ema(macd_line, 9))]
    a = atr(h, l, c)
    vol_avg = sum(v[-21:-1]) / 20

    price, rs, at = c[-1], r[-1], a[-1]
    up = price > e50[-1] > e200[-1]
    down = price < e50[-1] < e200[-1]

    if up:
        checks = [hist[-1] > 0 and hist[-1] > hist[-2], 50 <= rs <= 68, v[-1] >= vol_avg]
        side = "LONG"
    elif down:
        checks = [hist[-1] < 0 and hist[-1] < hist[-2], 32 <= rs <= 50, v[-1] >= vol_avg]
        side = "SHORT"
    else:
        checks, side = [], None

    score = 1 + sum(checks) if side else 0
    info = {"sym": sym, "price": price, "rsi": rs,
            "trend": "UP" if up else "DOWN" if down else "SIDEWAYS", "signal": None}

    if side and score >= 3:
        d = 1 if side == "LONG" else -1
        info["signal"] = {
            "side": side, "score": score, "entry": price,
            "sl": price - d * 1.5 * at,
            "tp1": price + d * 2.25 * at,
            "tp2": price + d * 4.5 * at,
        }
    return info


def send(text):
    if not TOKEN or not CHAT:
        print(text)
        return
    requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                  data={"chat_id": CHAT, "text": text}, timeout=20)


def signal_text(i):
    s = i["signal"]
    return (f"{'🟢' if s['side'] == 'LONG' else '🔴'} {i['sym']} - {s['side']} (4H)\n"
            f"Strength: {s['score']}/4\n"
            f"Entry: {fmt(s['entry'])}\n"
            f"Stop-loss: {fmt(s['sl'])}\n"
            f"TP1: {fmt(s['tp1'])}\n"
            f"TP2: {fmt(s['tp2'])}\n"
            f"RSI: {i['rsi']:.0f}\n"
            f"Risk sirf 1-2% account ka. Yeh guaranteed nahi, sirf analysis hai.")


def main():
    results = []
    for sym in COINS:
        try:
            results.append(analyze(sym))
        except Exception as e:
            print(sym, "error:", e)

    for i in results:
        if i["signal"]:
            send(signal_text(i))

    now = dt.datetime.utcnow()
    daily = now.hour == 4 or os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch"
    if daily and results:
        lines = ["📊 Daily Summary (4H trend)"]
        for i in results:
            tag = i["signal"]["side"] if i["signal"] else "No setup"
            lines.append(f"{i['sym']}: {fmt(i['price'])} | {i['trend']} | RSI {i['rsi']:.0f} | {tag}")
        send("\n".join(lines))


if __name__ == "__main__":
    main()
