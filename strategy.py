"""La strategia del video: RSI in ipervenduto + incrocio rialzista MACD + volume in aumento.
Uscita: take profit / stop loss calcolati sul capitale (quindi con la leva il prezzo si muove meno)."""
import json
import math
from pathlib import Path

HERE = Path(__file__).parent
WARMUP = 35


def load_config():
    return json.loads((HERE / 'config.json').read_text(encoding='utf-8'))


def ema(values, n):
    k, out, e = 2 / (n + 1), [], None
    for v in values:
        e = v if e is None else v * k + e * (1 - k)
        out.append(e)
    return out


def rsi(closes, n=14):
    out = [None] * len(closes)
    if len(closes) <= n:
        return out
    gains = [max(closes[i] - closes[i - 1], 0) for i in range(1, len(closes))]
    losses = [max(closes[i - 1] - closes[i], 0) for i in range(1, len(closes))]
    ag, al = sum(gains[:n]) / n, sum(losses[:n]) / n

    def value(g, l):
        return 100.0 if l == 0 else 100 - 100 / (1 + g / l)

    out[n] = value(ag, al)
    for i in range(n + 1, len(closes)):
        ag = (ag * (n - 1) + gains[i - 1]) / n
        al = (al * (n - 1) + losses[i - 1]) / n
        out[i] = value(ag, al)
    return out


def indicators(candles):
    closes = [c['c'] for c in candles]
    macd = [a - b for a, b in zip(ema(closes, 12), ema(closes, 26))]
    return {'rsi': rsi(closes), 'macd': macd, 'signal': ema(macd, 9), 'vol': [c['v'] for c in candles]}


def entry_check(ind, i, p):
    """Controlla le tre condizioni d'ingresso sulla candela i (chiusa)."""
    if i < WARMUP:
        return {'ok': False, 'rsi': None, 'rsi_ok': False, 'cross_ok': False, 'vol_ok': False, 'vol_ratio': None}
    recent_rsi = [r for r in ind['rsi'][i - p['rsi_lookback'] + 1:i + 1] if r is not None]
    rsi_ok = bool(recent_rsi) and min(recent_rsi) < p['rsi_max']
    m, s = ind['macd'], ind['signal']
    cross_ok = any(m[j - 1] <= s[j - 1] and m[j] > s[j] for j in range(i - p['cross_lookback'] + 1, i + 1))
    avg_vol = sum(ind['vol'][i - 6:i]) / 6
    vol_ratio = ind['vol'][i] / avg_vol if avg_vol else 0
    vol_ok = vol_ratio > 1 + p['vol_boost']
    hits = rsi_ok + cross_ok + vol_ok
    return {'ok': hits >= p['min_conditions'], 'rsi': ind['rsi'][i], 'rsi_ok': rsi_ok,
            'cross_ok': cross_ok, 'vol_ok': vol_ok, 'vol_ratio': vol_ratio}


def exit_prices(entry, p):
    """Prezzi a cui scattano take profit e stop loss (soglie sul capitale, divise per la leva)."""
    lev = p['leverage']
    return entry * (1 + p['take_profit'] / lev), entry * (1 - p['stop_loss'] / lev)


def close_trade(capital, entry, exit_price, hours, p):
    """Capitale dopo la chiusura, commissioni Kraken incluse."""
    lev = p['leverage']
    notional = capital * lev
    fees = notional * p['taker_fee'] * 2
    if lev > 1:
        fees += notional * (p['margin_open_fee'] + p['rollover_fee_4h'] * math.ceil(max(hours, 0.01) / 4))
    pnl = notional * (exit_price / entry - 1) - fees
    return max(capital + pnl, 0.0), pnl, fees
