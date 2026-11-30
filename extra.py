"""Funzioni in piu' del bot simulato (tutto con soldi virtuali):
riassunto serale, avvisi di prezzo, movimenti forti, storico, grafico, pagella,
impostazioni e pausa da Telegram, pulsanti.
"""
import io
from datetime import datetime, time as dtime

import kraken
import previsioni

# ---------- impostazioni modificabili da Telegram ----------

# nome nel comando -> (chiave in config, minimo, massimo, unita' come la scrive l'utente)
SETTINGS = {
    'take': ('take_profit', 1, 50, '%'),
    'stop': ('stop_loss', 1, 50, '%'),
    'movimento': ('movimento_forte', 1, 50, '%'),
}
DEFAULTS = {'movimento_forte': 0.05}


def apply_settings(s, p):
    """Le impostazioni scelte da Telegram (salvate nello stato) vincono su config.json."""
    for k, v in DEFAULTS.items():
        p.setdefault(k, v)
    p.update(s.get('impostazioni', {}))


def cmd_imposta(args, s, p):
    current = (f'Impostazioni attuali:\n'
               f'take profit {p["take_profit"] * 100:g}% | stop loss {p["stop_loss"] * 100:g}% '
               f'(sul capitale, leva {p["leverage"]}x)\n'
               f'avviso movimento forte: {p["movimento_forte"] * 100:g}% in un\'ora\n\n'
               f'Per cambiarle: /imposta take 10, /imposta stop 5, /imposta movimento 3')
    if len(args) != 2 or args[0].lower() not in SETTINGS:
        return current
    key, lo, hi, _ = SETTINGS[args[0].lower()]
    try:
        val = float(args[1].replace(',', '.').rstrip('%'))
    except ValueError:
        return f'Non capisco "{args[1]}": scrivi un numero, per esempio /imposta {args[0].lower()} 5'
    if not lo <= val <= hi:
        return f'Scegli un numero tra {lo} e {hi}.'
    s.setdefault('impostazioni', {})[key] = val / 100
    p[key] = val / 100
    extra = ''
    if key in ('take_profit', 'stop_loss') and s['positions']:
        extra = '\nVale anche per le posizioni gia\' aperte.'
    return f'Fatto: {args[0].lower()} ora e\' {val:g}%.{extra}'


def cmd_pausa(s, on):
    s['pausa'] = on
    if on:
        return ('Pausa attivata: il bot non compra piu\' da solo.\n'
                'Stop loss e take profit continuano a funzionare, e tu puoi sempre usare /compra e /vendi.\n'
                'Per ripartire: /riprendi')
    return 'Ripartito: il bot torna a comprare da solo quando trova un segnale.'


# ---------- storico, pagella ----------

def cmd_storico(args, s, bot):
    trades = s['trades']
    if not trades:
        return 'Ancora nessuna operazione chiusa.'
    n = 10
    if args and args[0].isdigit():
        n = max(1, min(int(args[0]), 30))
    lines = [f'Ultime {min(n, len(trades))} operazioni chiuse:']
    for t in reversed(trades[-n:]):
        lines.append(f'{datetime.fromtimestamp(t["t_out"]):%d/%m %H:%M} {t["asset"]}{" (tua)" if t.get("manual") else ""}: '
                     f'{bot.fp(t["entry"])} -> {bot.fp(t["exit"])} ({t["why"]}) {t["pnl"]:+.2f} EUR')
    tot = sum(t['pnl'] for t in trades)
    wins = sum(t['pnl'] > 0 for t in trades)
    lines.append(f'\nTotale {len(trades)} operazioni: {tot:+.2f} EUR, vincenti {wins}, perdenti {len(trades) - wins}')
    return '\n'.join(lines)


def cmd_pagella(s):
    fs = s.get('previsioni', [])
    card = previsioni.scorecard(fs)
    if not card:
        return ('Pagella: nessuna previsione ancora verificata.\n'
                'Ogni previsione si controlla 24 ore dopo, quindi i primi voti arrivano il giorno dopo la prima.')
    lines = [f'Pagella delle previsioni teoriche ({card["n"]} verificate):',
             f'forchetta 68% presa {card["in68"] * 100:.0f}% (dovrebbe essere ~68%)',
             f'forchetta 95% presa {card["in95"] * 100:.0f}% (dovrebbe essere ~95%)',
             f'tendenza giusta {card["trend"] * 100:.0f}% (tirando a caso ~33%)', '', 'Per moneta:']
    for a in sorted({f['asset'] for f in fs if f.get('result')}):
        c = previsioni.scorecard([f for f in fs if f['asset'] == a])
        lines.append(f'{a}: tendenza giusta {c["trend"] * 100:.0f}%, forchetta 68% {c["in68"] * 100:.0f}% ({c["n"]} prev.)')
    if card['n'] < 50:
        lines.append('\nCon meno di 50 previsioni i numeri cambiano ancora molto: aspetta qualche settimana.')
    return '\n'.join(lines)


# ---------- grafico ----------

def chart_png(s):
    """Immagine PNG del capitale (bot) contro 'tenere BTC'. None se matplotlib non c'e' o mancano i dati."""
    pts = s.get('equity', [])
    if len(pts) < 2:
        return None
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.dates as mdates
        import matplotlib.pyplot as plt
    except ImportError:
        return None
    ts = [datetime.fromtimestamp(x[0]) for x in pts]
    fig, ax = plt.subplots(figsize=(8, 4.2), dpi=120)
    ax.plot(ts, [x[1] for x in pts], color='#3b5bdb', lw=2, label='bot (capitale virtuale)')
    ax.plot(ts, [x[2] for x in pts], color='#c08a00', lw=1.5, ls='--', label='se avessi tenuto BTC')
    ax.axhline(s['start_capital'], color='#999', lw=0.8, ls=':')
    ax.set_ylabel('EUR')
    ax.xaxis.set_major_formatter(mdates.DateFormatter('%d/%m\n%H:%M'))
    ax.grid(alpha=0.25)
    ax.legend(loc='best', frameon=False)
    for side in ('top', 'right'):
        ax.spines[side].set_visible(False)
    ax.set_title(f'Bot simulato: {pts[-1][1]:.2f} EUR (partito da {s["start_capital"]:.2f})', fontsize=11)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format='png')
    plt.close(fig)
    return buf.getvalue()


def cmd_grafico(s):
    png = chart_png(s)
    if png is None:
        return 'Il grafico non e\' ancora disponibile (servono un po\' di dati, oppure manca matplotlib sul PC).'
    return {'photo': png, 'caption': '[SIMULAZIONE] Andamento del capitale virtuale'}


# ---------- avvisi di prezzo ----------

def cmd_avvisami(args, s, bot):
    if len(args) != 2:
        return 'Scrivi moneta e prezzo, per esempio: /avvisami ZEC 750\nPer vederli: /avvisi'
    asset = args[0].upper()
    if asset not in kraken.PAIRS:
        return f'Non conosco {asset}. Monete disponibili: ' + ', '.join(kraken.PAIRS)
    try:
        target = float(args[1].replace(',', '.'))
    except ValueError:
        return f'Non capisco il prezzo "{args[1]}". Esempio: /avvisami {asset} 750'
    now_price = kraken.last_price(asset)
    if target == now_price:
        return f'{asset} e\' gia\' a {bot.fp(now_price)} EUR.'
    up = target > now_price
    s.setdefault('avvisi', []).append(dict(asset=asset, price=target, up=up))
    return (f'Ok: ti avviso quando {asset} {"sale a" if up else "scende a"} {bot.fp(target)} EUR '
            f'(ora e\' a {bot.fp(now_price)}). Controllo ogni 2 minuti.')


def cmd_avvisi(args, s, bot):
    al = s.get('avvisi', [])
    if args and args[0].lower() in ('cancella', 'togli', 'via'):
        s['avvisi'] = []
        return f'Cancellati {len(al)} avvisi.' if al else 'Non avevi avvisi.'
    if not al:
        return 'Nessun avviso attivo. Per crearne uno: /avvisami ZEC 750'
    lines = ['Avvisi attivi:'] + [f'{a["asset"]} {"sopra" if a["up"] else "sotto"} {bot.fp(a["price"])} EUR' for a in al]
    return '\n'.join(lines + ['', 'Per cancellarli tutti: /avvisi cancella'])


def check_alerts(s, prices, bot):
    left = []
    for a in s.get('avvisi', []):
        price = prices.get(a['asset'])
        if price is None:
            try:
                price = prices[a['asset']] = kraken.last_price(a['asset'])
            except Exception:
                left.append(a)
                continue
        if (a['up'] and price >= a['price']) or (not a['up'] and price <= a['price']):
            bot.notify(f'AVVISO: {a["asset"]} e\' {"salita" if a["up"] else "scesa"} a {bot.fp(price)} EUR '
                       f'(soglia {bot.fp(a["price"])}).')
            bot.log(f'Avviso scattato: {a["asset"]} a {price}')
        else:
            left.append(a)
    s['avvisi'] = left


# ---------- movimenti forti ----------

def check_moves(s, p, prices, bot):
    """Avvisa se una moneta si e' mossa piu' di movimento_forte nell'ultima ora (max un avviso ogni 3 ore per moneta)."""
    t = int(datetime.now().timestamp())
    hist = s.setdefault('storia_prezzi', {})
    last_alert = s.setdefault('ultimo_movimento', {})
    for asset in p['assets']:
        price = prices.get(asset)
        if price is None:
            continue
        h = [x for x in hist.get(asset, []) if t - x[0] <= 75 * 60] + [[t, price]]
        hist[asset] = h
        old = [x for x in h if 55 * 60 <= t - x[0] <= 75 * 60]
        if not old or t - last_alert.get(asset, 0) < 3 * 3600:
            continue
        change = price / old[0][1] - 1
        if abs(change) >= p['movimento_forte']:
            last_alert[asset] = t
            bot.notify(f'MOVIMENTO FORTE: {asset} {"+" if change > 0 else ""}{change * 100:.1f}% nell\'ultima ora '
                       f'({bot.fp(old[0][1])} -> {bot.fp(price)} EUR).')
            bot.log(f'Movimento forte {asset} {change * 100:+.1f}%')
    for asset in list(hist):
        if asset not in p['assets']:
            del hist[asset]


# ---------- riassunto serale ----------

def daily_summary(s, p, bot):
    now = datetime.now()
    if now.time() < dtime(23, 30) or s.get('riassunto_del') == f'{now:%Y-%m-%d}':
        return
    s['riassunto_del'] = f'{now:%Y-%m-%d}'
    midnight = int(datetime.combine(now.date(), dtime(0, 0)).timestamp())
    eq_now = bot.equity(s, p)
    today_pts = [x for x in s['equity'] if x[0] >= midnight]
    eq_start = today_pts[0][1] if today_pts else eq_now
    closed = [t for t in s['trades'] if t['t_out'] >= midnight]
    opened = [x for x in s['positions'] if x['t'] >= midnight]
    lines = [f'[SIMULAZIONE] Riassunto di oggi {now:%d/%m}',
             f'Capitale virtuale: {eq_now:.2f} EUR ({eq_now - eq_start:+.2f} oggi, '
             f'{eq_now - s["start_capital"]:+.2f} dall\'inizio)']
    if closed:
        lines.append(f'Operazioni chiuse oggi: {len(closed)}, risultato {sum(t["pnl"] for t in closed):+.2f} EUR')
        lines += [f'  {t["asset"]} ({t["why"]}) {t["pnl"]:+.2f} EUR' for t in closed]
    else:
        lines.append('Nessuna operazione chiusa oggi.')
    if opened:
        lines.append('Aperte oggi: ' + ', '.join(x['asset'] for x in opened))
    if s['positions']:
        lines.append('Ancora aperte: ' + ', '.join(
            f'{x["asset"]} {bot.position_value(x, p) - x["margin"]:+.2f}' for x in s['positions']))
    if s.get('pausa'):
        lines.append('Il bot e\' in pausa (non compra da solo). /riprendi per farlo ripartire.')
    bot.notify('\n'.join(lines))
    bot.log('Riassunto serale inviato.')


def every_check(s, p, bot):
    """Chiamata a ogni controllo: prezzi di tutte le monete, avvisi, movimenti, riassunto."""
    prices = {}
    for asset in p['assets']:
        try:
            prices[asset] = kraken.last_price(asset)
        except Exception:
            pass
    check_alerts(s, prices, bot)
    check_moves(s, p, prices, bot)
    daily_summary(s, p, bot)


# ---------- pulsanti (tastiera di Telegram) ----------

def main_keyboard():
    return {'keyboard': [['/stato', '/storico'], ['/grafico', '/pagella'], ['/compra', '/vendi'],
                         ['/avvisi', '/imposta'], ['/pausa', '/riprendi', '/aiuto']],
            'resize_keyboard': True, 'is_persistent': True}


def buy_keyboard(p):
    coins = [f'/compra {a}' for a in p['assets']]
    return {'keyboard': [coins[i:i + 3] for i in range(0, len(coins), 3)] + [['/compra tutte', '/menu']],
            'resize_keyboard': True}


def sell_keyboard(s):
    coins = [f'/vendi {x["asset"]}' for x in s['positions']]
    return {'keyboard': [coins[i:i + 3] for i in range(0, len(coins), 3)] + [['/vendi tutte', '/menu']],
            'resize_keyboard': True}
