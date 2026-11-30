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
    tr = p.get('trailing_stop', 0)
    current = (f'Impostazioni attuali:\n'
               f'take profit {p["take_profit"] * 100:g}% | stop loss {p["stop_loss"] * 100:g}% '
               f'(sul capitale, leva {p["leverage"]}x)\n'
               f'trailing stop: {f"{tr * 100:g}% sotto il massimo raggiunto" if tr else "spento"}\n'
               f'avviso movimento forte: {p["movimento_forte"] * 100:g}% in un\'ora\n\n'
               f'Per cambiarle: /imposta take 10, /imposta stop 5, /imposta movimento 3\n'
               f'Trailing stop: /imposta trailing 3 (lo stop sale insieme al prezzo), /imposta trailing 0 per spegnerlo')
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
    if key == 'trailing_stop':
        return ('Trailing stop spento.' if val == 0 else
                f'Trailing stop acceso: se il prezzo sale, lo stop lo segue e resta {val:g}% (sul capitale) '
                f'sotto il massimo raggiunto. Cosi\' una parte del guadagno resta protetta.')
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
    weekly_report(s, p, bot)
    morning_news(s, p, bot)


# ---------- pulsanti (tastiera di Telegram) ----------

def main_keyboard():
    return {'keyboard': [['/stato', '/storico', '/grafico'], ['/compra', '/vendi', '/aggiungi'],
                         ['/perche', '/prezzo', '/mercato'], ['/avvisi', '/backtest', '/pagella'],
                         ['/esporta', '/imposta', '/monete'], ['/pausa', '/riprendi', '/aiuto']],
            'resize_keyboard': True, 'is_persistent': True}


def buy_keyboard(p):
    coins = [f'/compra {a}' for a in p['assets']]
    return {'keyboard': [coins[i:i + 3] for i in range(0, len(coins), 3)] + [['/compra tutte', '/menu']],
            'resize_keyboard': True}


def sell_keyboard(s):
    coins = [f'/vendi {x["asset"]}' for x in s['positions']]
    return {'keyboard': [coins[i:i + 3] for i in range(0, len(coins), 3)] + [['/vendi tutte', '/menu']],
            'resize_keyboard': True}


# =====================================================================
# Seconda serie: prezzo, perche', mercato, backtest, trailing stop,
# monete, resoconto settimanale, esporta
# =====================================================================

def change_24h(asset):
    """(prezzo ora, variazione % sulle 24 ore, massimo 24h, minimo 24h)."""
    tk = kraken.ticker(asset)
    cs = kraken.candles(asset, 60)
    before = cs[-24]['c'] if len(cs) >= 24 else tk['open']
    return tk['last'], (tk['last'] / before - 1) * 100, tk['high'], tk['low']


def cmd_prezzo(args, s, p, bot):
    if not args:
        lines = ['Prezzi adesso (variazione 24 ore):']
        for a in p['assets']:
            try:
                last, ch, _, _ = change_24h(a)
                lines.append(f'{a}: {bot.fp(last)} EUR ({ch:+.1f}%)')
            except Exception:
                lines.append(f'{a}: non disponibile')
        return '\n'.join(lines + ['', 'Per i dettagli di una moneta: /prezzo ZEC'])
    asset = args[0].upper()
    if asset not in kraken.PAIRS:
        return f'Non conosco {asset}. Monete disponibili: ' + ', '.join(kraken.PAIRS)
    last, ch, hi, lo = change_24h(asset)
    pos = bot.find_position(s, asset)
    lines = [f'{asset}: {bot.fp(last)} EUR', f'24 ore: {ch:+.2f}%', f'massimo 24h {bot.fp(hi)} | minimo 24h {bot.fp(lo)}']
    if hi > lo:
        lines.append(f'Adesso e\' al {(last - lo) / (hi - lo) * 100:.0f}% tra il minimo e il massimo del giorno.')
    if pos:
        lines.append(f'Ce l\'hai: comprata a {bot.fp(pos["entry"])} ({(last / pos["entry"] - 1) * 100:+.2f}% sul prezzo).')
    return '\n'.join(lines)


def cmd_perche(s, p, bot):
    """Spiega in parole semplici perche' il bot (non) sta comprando."""
    lines = ['Perche\' il bot compra o non compra:']
    if s.get('pausa'):
        lines.append('- E\' in PAUSA: non compra da solo finche\' non scrivi /riprendi.')
    if not bot.trading_time(p):
        lines.append(f'- E\' fuori orario: compra solo tra le {p["trading_hours"][0]} e le {p["trading_hours"][1]}.')
    free = p.get('max_positions', 1) - len(s['positions'])
    if free <= 0:
        lines.append(f'- Ha gia\' {len(s["positions"])} posizioni aperte (il massimo): non c\'e\' posto per altre.')
    elif s['capital'] < 1:
        lines.append('- Non ha capitale libero.')
    lines.append(f'\nPer comprare servono {p["min_conditions"]} condizioni su 3 (ultima candela da '
                 f'{p["interval_minutes"]} minuti):')
    for a, c in s.get('checks', {}).items():
        if bot.find_position(s, a):
            lines.append(f'{a}: ce l\'hai gia\'.')
            continue
        ok = []
        miss = []
        rsi = c.get('rsi') or 0
        if c['rsi_ok']:
            ok.append(f'RSI {rsi:.0f}')
        else:
            miss.append(f'RSI {rsi:.0f} (serve sotto {p["rsi_max"]}: non e\' scesa abbastanza)')
        (ok if c['cross_ok'] else miss).append('incrocio MACD' + ('' if c['cross_ok'] else ' (manca il segnale di ripartenza)'))
        vr = c.get('vol_ratio') or 0
        (ok if c['vol_ok'] else miss).append(
            f'volume x{vr:.2f}' + ('' if c['vol_ok'] else f' (serve oltre x{1 + p["vol_boost"]:.2f})'))
        n = len(ok)
        verdict = 'COMPREREBBE' if n >= p['min_conditions'] else f'{n} su 3'
        lines.append(f'{a}: {verdict}. ' + (f'Ok: {", ".join(ok)}. ' if ok else '') +
                     (f'Manca: {"; ".join(miss)}.' if miss else ''))
    lines.append('\nIn pratica il bot aspetta una moneta che sia scesa molto (RSI basso), che stia ripartendo '
                 '(MACD) e con tanti scambi (volume). Succede di rado: e\' normale che stia fermo per giorni.')
    return '\n'.join(lines)


def market_movers():
    rows = []
    for a in kraken.PAIRS:
        try:
            last, ch, _, _ = change_24h(a)
            rows.append((a, last, ch))
        except Exception:
            pass
    rows.sort(key=lambda r: r[2], reverse=True)
    return rows


def cmd_mercato(bot):
    rows = market_movers()
    if not rows:
        return 'Non riesco a leggere i prezzi in questo momento. Riprova tra poco.'
    lines = ['Le monete di Kraken nelle ultime 24 ore:', '', 'Salite di piu\':']
    lines += [f'{a}: {ch:+.1f}% ({bot.fp(last)} EUR)' for a, last, ch in rows[:3]]
    lines += ['', 'Scese di piu\':']
    lines += [f'{a}: {ch:+.1f}% ({bot.fp(last)} EUR)' for a, last, ch in rows[::-1][:3]]
    up = sum(ch > 0 for _, _, ch in rows)
    btc = next((ch for a, _, ch in rows if a == 'BTC'), None)
    lines += ['', f'In salita {up} su {len(rows)}' + (f' | Bitcoin {btc:+.1f}%' if btc is not None else '')]
    return '\n'.join(lines)


def morning_news(s, p, bot):
    now = datetime.now()
    if not dtime(8, 0) <= now.time() < dtime(12, 0) or s.get('notizie_del') == f'{now:%Y-%m-%d}':
        return
    s['notizie_del'] = f'{now:%Y-%m-%d}'
    bot.notify('Buongiorno! ' + cmd_mercato(bot))
    bot.log('Notizie del mattino inviate.')


# ---------- backtest da Telegram ----------

BT_KEYS = {'stop': ('stop_loss', 0.01), 'take': ('take_profit', 0.01), 'leva': ('leverage', 1),
           'condizioni': ('min_conditions', 1)}


def cmd_backtest(args, s, p):
    import backtest
    from strategy import WARMUP
    days = 30
    q = dict(p)
    words = [a.lower() for a in args]
    if words and words[0].isdigit():
        days = max(2, min(int(words.pop(0)), 28))
    while len(words) >= 2:
        k, v = words.pop(0), words.pop(0)
        if k not in BT_KEYS:
            return f'Non conosco "{k}". Esempio: /backtest 30 stop 5 take 10 leva 1 condizioni 2'
        try:
            val = float(v.replace(',', '.').rstrip('%'))
        except ValueError:
            return f'Non capisco "{v}".'
        key, mul = BT_KEYS[k]
        q[key] = int(val) if mul == 1 else val * mul
    if not 1 <= q['min_conditions'] <= 3 or not 1 <= q['leverage'] <= 5:
        return 'Condizioni da 1 a 3, leva da 1 a 5.'
    q['interval_minutes'] = 60
    q['capital'] = 100
    data = {}
    for a in q['assets']:
        cs = kraken.candles(a, 60)
        data[a] = cs[-(days * 24 + WARMUP + 1):]
    cap, trades, dd = backtest.simulate(data, q)
    holds = {a: 100 * cs[-1]['c'] / cs[WARMUP]['c'] for a, cs in data.items()}
    wins = sum(t['pnl'] > 0 for t in trades)
    lines = [f'Test sul passato: ultimi {days} giorni, 100 EUR virtuali',
             f'Regole: stop {q["stop_loss"] * 100:g}%, take {q["take_profit"] * 100:g}%, leva {q["leverage"]}x, '
             f'{q["min_conditions"]} condizioni su 3, una moneta alla volta',
             '', f'Risultato: {cap:.2f} EUR ({cap - 100:+.2f})',
             f'Operazioni: {len(trades)}' + (f', vincenti {wins} ({wins * 100 / len(trades):.0f}%)' if trades else ''),
             f'Calo massimo: {dd * 100:.1f}%',
             '', 'Solo comprare e tenere ogni moneta:']
    lines += [f'{a}: {v:.2f} EUR' for a, v in holds.items()]
    for t in trades[-5:]:
        lines.append(f'  {datetime.fromtimestamp(t["t_in"]):%d/%m} {t["asset"]} {t["why"]} {t["pnl"]:+.2f}')
    lines += ['', 'Per provare altre regole: /backtest 30 stop 5 take 10 leva 1 condizioni 2',
              'Risultati passati su un periodo breve: non dicono niente di sicuro sul futuro.']
    return '\n'.join(lines)


# ---------- trailing stop ----------

SETTINGS['trailing'] = ('trailing_stop', 0, 50, '%')
DEFAULTS['trailing_stop'] = 0.0


def stop_level(pos, p):
    """Stop effettivo: quello fisso, alzato dal trailing stop se attivo (segue il prezzo massimo raggiunto)."""
    from strategy import exit_prices
    _, sl = exit_prices(pos['entry'], p)
    tr = p.get('trailing_stop', 0)
    if tr > 0:
        top = pos.get('max_price', pos['entry'])
        if top > pos['entry']:  # entra in gioco solo quando il prezzo e' salito sopra l'acquisto
            sl = max(sl, top * (1 - tr / p['leverage']))
    return sl


# ---------- monete ----------

def cmd_monete(args, s, p):
    words = [a.upper().strip(',') for a in args]
    if len(words) >= 2 and words[0] in ('AGGIUNGI', 'TOGLI', 'RIMUOVI'):
        assets = list(p['assets'])
        out = []
        for a in words[1:]:
            if a not in kraken.PAIRS:
                out.append(f'Non conosco {a}.')
            elif words[0] == 'AGGIUNGI':
                if a in assets:
                    out.append(f'{a} c\'e\' gia\'.')
                elif len(assets) >= 10:
                    out.append('Massimo 10 monete.')
                else:
                    assets.append(a)
                    out.append(f'Aggiunta {a}.')
            else:
                if a not in assets:
                    out.append(f'{a} non c\'era.')
                elif len(assets) <= 1:
                    out.append('Deve restare almeno una moneta.')
                else:
                    assets.remove(a)
                    out.append(f'Tolta {a}.' + (' La posizione aperta resta e viene chiusa con stop/take come sempre.'
                                                if any(x['asset'] == a for x in s['positions']) else ''))
        s.setdefault('impostazioni', {})['assets'] = assets
        p['assets'] = assets
        return '\n'.join(out + ['', 'Monete seguite: ' + ', '.join(assets)])
    others = [a for a in kraken.PAIRS if a not in p['assets']]
    return ('Monete seguite: ' + ', '.join(p['assets']) + '\nAltre disponibili: ' + ', '.join(others) +
            '\n\nEsempi: /monete aggiungi SOL   /monete togli DOT')


# ---------- resoconto settimanale ----------

def weekly_report(s, p, bot):
    now = datetime.now()
    week = f'{now:%G-%V}'
    if now.weekday() != 6 or now.time() < dtime(23, 35) or s.get('settimana_del') == week:
        return
    s['settimana_del'] = week
    t0 = int(now.timestamp()) - 7 * 86400
    eq = s['equity']
    pts = [x for x in eq if x[0] >= t0]
    eq_now = bot.equity(s, p)
    start = pts[0] if pts else [0, eq_now, eq_now]
    btc_now = eq[-1][2] if eq else s['start_capital']
    closed = [t for t in s['trades'] if t['t_out'] >= t0]
    bot_pnl = sum(t['pnl'] for t in closed if not t.get('manual'))
    my_pnl = sum(t['pnl'] for t in closed if t.get('manual'))
    lines = [f'[SIMULAZIONE] Resoconto della settimana',
             f'Capitale virtuale: {eq_now:.2f} EUR ({eq_now - start[1]:+.2f} in 7 giorni, '
             f'{(eq_now / start[1] - 1) * 100 if start[1] else 0:+.1f}%)',
             f'Se avessi tenuto Bitcoin: {(btc_now / start[2] - 1) * 100 if start[2] else 0:+.1f}% in 7 giorni',
             f'Operazioni chiuse: {len(closed)} (del bot {bot_pnl:+.2f} EUR, tue {my_pnl:+.2f} EUR)']
    if closed:
        best = max(closed, key=lambda t: t['pnl'])
        worst = min(closed, key=lambda t: t['pnl'])
        lines.append(f'Migliore: {best["asset"]} {best["pnl"]:+.2f} | peggiore: {worst["asset"]} {worst["pnl"]:+.2f}')
    card = previsioni.scorecard([f for f in s.get('previsioni', []) if f['t'] >= t0 - 86400])
    if card:
        lines.append(f'Previsioni della settimana: tendenza giusta {card["trend"] * 100:.0f}% su {card["n"]}')
    bot.notify('\n'.join(lines))
    bot.log('Resoconto settimanale inviato.')


# ---------- esporta in Excel ----------

def cmd_esporta(s, p, bot):
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font
    except ImportError:
        return 'Esportazione non disponibile qui (manca openpyxl).'
    wb = Workbook()
    ws = wb.active
    ws.title = 'Operazioni'
    ws.append(['Entrata', 'Uscita', 'Moneta', 'Di chi', 'Investiti EUR', 'Prezzo entrata', 'Prezzo uscita',
               'Motivo', 'Risultato EUR', 'Commissioni EUR', 'Leva'])
    for t in s['trades']:
        ws.append([datetime.fromtimestamp(t['t_in']), datetime.fromtimestamp(t['t_out']), t['asset'],
                   'tua' if t.get('manual') else 'bot', t.get('margin'), t['entry'], t['exit'], t['why'],
                   round(t['pnl'], 2), round(t['fees'], 2), t.get('leverage')])
    ws2 = wb.create_sheet('Posizioni aperte')
    ws2.append(['Moneta', 'Di chi', 'Comprata', 'Investiti EUR', 'Prezzo entrata', 'Prezzo ora', 'Risultato EUR'])
    for x in s['positions']:
        ws2.append([x['asset'], 'tua' if x.get('manual') else 'bot', datetime.fromtimestamp(x['t']), x['margin'],
                    x['entry'], x['last_price'], round(bot.position_value(x, p) - x['margin'], 2)])
    ws3 = wb.create_sheet('Capitale')
    ws3.append(['Quando', 'Capitale bot EUR', 'Se avessi tenuto BTC EUR'])
    for x in s['equity']:
        ws3.append([datetime.fromtimestamp(x[0]), x[1], x[2]])
    for sheet in wb.worksheets:
        for c in sheet[1]:
            c.font = Font(bold=True)
        for col in sheet.columns:
            sheet.column_dimensions[col[0].column_letter].width = 17
        for row in sheet.iter_rows(min_row=2):
            for c in row:
                if isinstance(c.value, datetime):
                    c.number_format = 'DD/MM/YYYY HH:MM'
    buf = io.BytesIO()
    wb.save(buf)
    return {'document': buf.getvalue(), 'filename': f'bot_simulato_{datetime.now():%Y%m%d}.xlsx',
            'caption': '[SIMULAZIONE] Tutte le operazioni, le posizioni aperte e l\'andamento del capitale'}


# ---------- aggiungere soldi virtuali ----------

def deposit(s, amount):
    """Aggiunge soldi virtuali al capitale libero. Lo storico del grafico viene adattato:
    linea del bot +amount, linea 'tenere BTC' come se si fosse partiti con il nuovo capitale."""
    old = s['start_capital']
    new = old + amount
    s['capital'] = round(s['capital'] + amount, 6)
    s['start_capital'] = new
    s['equity'] = [[t, round(v + amount, 4), round(b * new / old, 4)] for t, v, b in s['equity']]
    s.setdefault('depositi', []).append([int(datetime.now().timestamp()), amount])


def cmd_deposita(args, s, bot):
    if not args:
        return 'Scrivi quanti soldi virtuali aggiungere, per esempio: /deposita 100'
    try:
        amount = float(args[0].replace(',', '.'))
    except ValueError:
        return f'Non capisco "{args[0]}". Esempio: /deposita 100'
    if not 1 <= amount <= 100000:
        return 'Scegli una cifra tra 1 e 100000.'
    deposit(s, amount)
    return (f'Aggiunti {amount:.2f} EUR virtuali. Capitale libero {s["capital"]:.2f} EUR, '
            f'partenza ora {s["start_capital"]:.2f} EUR.')


# ---------- aggiungere soldi a una posizione aperta ----------

def add_to_position(s, p, pos, amount, price):
    """Aggiunge 'amount' EUR a una posizione: il prezzo d'acquisto diventa la media ponderata."""
    lev = p['leverage']
    units = pos['margin'] * lev / pos['entry'] + amount * lev / price
    pos['margin'] = round(pos['margin'] + amount, 6)
    pos['entry'] = pos['margin'] * lev / units
    pos['last_price'] = price
    s['capital'] = round(s['capital'] - amount, 6)


def cmd_aggiungi(args, s, p, bot):
    if not s['positions']:
        return 'Non hai posizioni aperte. Per comprare: /compra'
    if len(args) != 2:
        return ('Scrivi la moneta (o "tutte") e quanti EUR aggiungere:\n'
                '/aggiungi ZEC 20  - aggiunge 20 EUR a ZEC\n'
                '/aggiungi tutte 20  - aggiunge 20 EUR a ogni posizione aperta\n'
                f'Capitale libero: {s["capital"]:.2f} EUR')
    try:
        amount = float(args[1].replace(',', '.'))
    except ValueError:
        return f'Non capisco "{args[1]}". Esempio: /aggiungi ZEC 20'
    if amount < 1:
        return 'Aggiungi almeno 1 EUR.'
    if args[0].lower() in ('tutte', 'tutto', 'all'):
        targets = list(s['positions'])
    else:
        pos = bot.find_position(s, args[0].upper())
        if not pos:
            return f'Non hai {args[0].upper()} aperta. Aperte: ' + ', '.join(x['asset'] for x in s['positions'])
        targets = [pos]
    need = amount * len(targets)
    if need > s['capital'] + 0.01:
        return f'Non bastano i soldi: servono {need:.2f} EUR, liberi {s["capital"]:.2f}.'
    from strategy import exit_prices
    out = []
    for pos in targets:
        price = kraken.last_price(pos['asset'])
        add_to_position(s, p, pos, amount, price)
        tp, _ = exit_prices(pos['entry'], p)
        out.append(f'AGGIUNTI {amount:.2f} EUR a {pos["asset"]} a {bot.fp(price)} EUR. Ora {pos["margin"]:.2f} EUR, '
                   f'prezzo medio {bot.fp(pos["entry"])} | take {bot.fp(tp)} | stop {bot.fp(stop_level(pos, p))}')
        bot.log(out[-1])
    return '\n\n'.join(out) + f'\n\nCapitale libero: {s["capital"]:.2f} EUR'


def add_keyboard(s):
    rows = [[f'/aggiungi {x["asset"]} 10', f'/aggiungi {x["asset"]} 50'] for x in s['positions']]
    return {'keyboard': rows + [['/aggiungi tutte 10', '/aggiungi tutte 50'], ['/menu']], 'resize_keyboard': True}
