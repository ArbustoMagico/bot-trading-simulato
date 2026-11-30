"""Previsioni TEORICHE a 24 ore, solo a scopo didattico: non guidano il trading e non sono consigli.

- Forchetta: dove dovrebbe stare il prezzo tra 24h, dalla volatilita' degli ultimi 7 giorni
  (68% = 1 deviazione standard, 95% = 1,96 deviazioni standard).
- Tendenza: rialzo / ribasso / laterale da medie mobili, slancio 24h, RSI e MACD.
- Pagella: dopo 24h confronta la previsione con il prezzo vero e tiene il conto.
"""
import math
import statistics
from datetime import datetime, timedelta

import kraken
from strategy import ema, indicators

HORIZON = 24 * 3600
SLOTS = (8, 20)          # orari dei messaggi (ora italiana)
LATERAL = 0.3            # movimento sotto 0,3 deviazioni standard = "laterale"


def clip(x):
    return max(-1.0, min(1.0, x))


def current_slot(now=None):
    """'2026-11-30 08' tra le 8 e le 20, '2026-11-30 20' dopo le 20 (e fino alle 8 del giorno dopo)."""
    now = now or datetime.now()
    if now.hour >= SLOTS[1]:
        return f'{now:%Y-%m-%d} {SLOTS[1]:02d}'
    if now.hour >= SLOTS[0]:
        return f'{now:%Y-%m-%d} {SLOTS[0]:02d}'
    return f'{now - timedelta(days=1):%Y-%m-%d} {SLOTS[1]:02d}'


def forecast(asset, cs, price, t):
    closes = [c['c'] for c in cs]
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(len(closes) - 168, len(closes))]
    sigma = statistics.stdev(rets) * math.sqrt(24)          # deviazione standard su 24 ore
    ind = indicators(cs)
    e20, e50 = ema(closes, 20)[-1], ema(closes, 50)[-1]
    parts = {
        'medie': clip((e20 / e50 - 1) / (sigma / 2)),
        'slancio': clip(math.log(closes[-1] / closes[-25]) / sigma),
        'rsi': clip((ind['rsi'][-1] - 50) / 25),
        'macd': clip((ind['macd'][-1] - ind['signal'][-1]) / (closes[-1] * sigma / 10)),
    }
    score = sum(parts.values()) / len(parts)
    trend = 'rialzo' if score > 0.25 else 'ribasso' if score < -0.25 else 'laterale'
    band = lambda k: (round(price * math.exp(-k * sigma), 6), round(price * math.exp(k * sigma), 6))
    return dict(asset=asset, t=t, due=t + HORIZON, price=price, sigma=round(sigma, 6),
                r68=band(1), r95=band(1.96), trend=trend, score=round(score, 3),
                parts={k: round(v, 2) for k, v in parts.items()}, result=None)


def evaluate(f, cs):
    """Prezzo all'ora di scadenza = apertura della candela oraria che contiene la scadenza."""
    hour = f['due'] // 3600 * 3600
    c = next((c for c in cs if c['t'] == hour), None)
    if c is None:
        return None
    actual = c['o']
    move = math.log(actual / f['price'])
    real = 'rialzo' if move > LATERAL * f['sigma'] else 'ribasso' if move < -LATERAL * f['sigma'] else 'laterale'
    return dict(actual=actual, move=round(move * 100, 2), real=real,
                in68=f['r68'][0] <= actual <= f['r68'][1], in95=f['r95'][0] <= actual <= f['r95'][1],
                trend_ok=real == f['trend'])


def scorecard(fs):
    done = [f['result'] for f in fs if f.get('result')]
    if not done:
        return None
    n = len(done)
    return dict(n=n, in68=sum(r['in68'] for r in done) / n, in95=sum(r['in95'] for r in done) / n,
                trend=sum(r['trend_ok'] for r in done) / n)


def fmt_price(x):
    return f'{x:,.4f}' if x < 1 else f'{x:,.2f}'


def message(new, checked, card):
    arrow = {'rialzo': 'SU', 'ribasso': 'GIU', 'laterale': '='}
    lines = ['[PREVISIONE TEORICA a 24h, non e\' un consiglio]', '']
    for f in new:
        lines.append(f'{f["asset"]}: ora {fmt_price(f["price"])} EUR | tendenza {f["trend"]} ({arrow[f["trend"]]}, '
                     f'fiducia {abs(f["score"]) * 100:.0f}%)')
        lines.append(f'   68%: {fmt_price(f["r68"][0])} - {fmt_price(f["r68"][1])}   '
                     f'95%: {fmt_price(f["r95"][0])} - {fmt_price(f["r95"][1])}')
    if checked:
        lines += ['', 'Verifica delle previsioni di 24h fa:']
        for f in checked:
            r = f['result']
            lines.append(f'{f["asset"]}: {r["move"]:+.1f}% ({r["real"]}) | forchetta 68% '
                         f'{"presa" if r["in68"] else "mancata"} | tendenza {"giusta" if r["trend_ok"] else "sbagliata"}')
    if card:
        lines += ['', f'Pagella su {card["n"]} previsioni: forchetta 68% presa {card["in68"] * 100:.0f}% '
                      f'(atteso 68%), forchetta 95% presa {card["in95"] * 100:.0f}% (atteso 95%), '
                      f'tendenza giusta {card["trend"] * 100:.0f}% (a caso sarebbe ~33%)']
    return '\n'.join(lines)


def update(s, p, notify, log):
    """Chiamata a ogni controllo del bot. Valuta le previsioni scadute e ne fa di nuove agli orari fissati."""
    fs = s.setdefault('previsioni', [])
    now_t = int(datetime.now().timestamp())
    slot = current_slot()
    pending = [f for f in fs if f['result'] is None and f['due'] <= now_t]
    if not pending and s.get('slot_previsioni') == slot:
        return
    cache = {}
    def cs(asset):
        if asset not in cache:
            cache[asset] = kraken.candles(asset, 60)
        return cache[asset]
    checked = []
    for f in pending:
        res = evaluate(f, cs(f['asset']))
        if res:
            f['result'] = res
            checked.append(f)
    new = []
    if s.get('slot_previsioni') != slot:
        for asset in p['assets']:
            new.append(forecast(asset, cs(asset), kraken.last_price(asset), now_t))
        fs.extend(new)
        s['slot_previsioni'] = slot
    s['previsioni'] = fs[-400:]
    if new:
        to_report = [f for f in fs if f['result'] and not f.get('reported')]
        msg = message(new, to_report, scorecard(fs))
        for f in to_report:
            f['reported'] = True
        log(msg.replace('\n', ' | '))
        notify(msg)
    elif checked:
        log(f'Verificate {len(checked)} previsioni scadute.')
