"""Bot di trading SIMULATO: segue i prezzi reali di Kraken con un portafoglio virtuale.
Nessun ordine vero, nessun account, nessuna chiave dell'exchange.

Uso:
  python paper_bot.py           avvia il bot (Ctrl+C per fermarlo; riparte da dove era rimasto)
  python paper_bot.py --once    un solo controllo, poi esce
  python paper_bot.py --ascolta 600   per 600 secondi risponde subito ai comandi Telegram
                                      (e ripete il controllo prezzi ogni poll_seconds), poi esce
  python paper_bot.py --reset   ricomincia da 100 EUR virtuali

Notifiche Telegram (facoltative): copia .env.example in .env e inserisci token e chat id.
"""
import html
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

import comandi
import extra
import kraken
import previsioni
from strategy import close_trade, entry_check, exit_prices, indicators, load_config

HERE = Path(__file__).parent
STATE = HERE / 'stato.json'
DASHBOARD = HERE / 'dashboard.html'


def now():
    return int(time.time())


def fmt_t(t):
    return datetime.fromtimestamp(t).strftime('%d/%m %H:%M')


def log(msg):
    print(f'[{datetime.now():%d/%m %H:%M:%S}] {msg}', flush=True)


# ---------- Telegram (facoltativo) ----------

def read_env():
    """Legge .env (sul PC) oppure le variabili d'ambiente (su GitHub, dai Secrets)."""
    env = {k: v for k, v in os.environ.items() if k.startswith('TELEGRAM_') and v}
    f = HERE / '.env'
    if f.exists():
        for line in f.read_text(encoding='utf-8').splitlines():
            if '=' in line and not line.lstrip().startswith('#'):
                k, v = line.split('=', 1)
                env[k.strip()] = v.strip().strip('"')
    return env


def notify(text, keyboard=None):
    env = read_env()
    token, chat = env.get('TELEGRAM_BOT_TOKEN'), env.get('TELEGRAM_CHAT_ID')
    if not token or not chat:
        return
    fields = {'chat_id': chat, 'text': text[:4000]}
    if keyboard:
        fields['reply_markup'] = json.dumps(keyboard)
    data = urllib.parse.urlencode(fields).encode()
    try:
        urllib.request.urlopen(f'https://api.telegram.org/bot{token}/sendMessage', data=data, timeout=15).read()
    except OSError as exc:
        log(f'Telegram non raggiungibile ({type(exc).__name__}); continuo senza notifica.')


def send_file(data, filename, caption='', kind='photo', mime='image/png'):
    """Manda un file su Telegram: kind 'photo' (immagine) o 'document' (file da scaricare)."""
    env = read_env()
    token, chat = env.get('TELEGRAM_BOT_TOKEN'), env.get('TELEGRAM_CHAT_ID')
    if not token or not chat:
        return
    boundary = f'----bot{now()}'
    parts = []
    for k, v in (('chat_id', chat), ('caption', caption)):
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{kind}"; filename="{filename}"\r\n'
                 f'Content-Type: {mime}\r\n\r\n'.encode() + data + b'\r\n')
    parts.append(f'--{boundary}--\r\n'.encode())
    method = 'sendPhoto' if kind == 'photo' else 'sendDocument'
    req = urllib.request.Request(f'https://api.telegram.org/bot{token}/{method}', data=b''.join(parts),
                                 headers={'Content-Type': f'multipart/form-data; boundary={boundary}'})
    try:
        urllib.request.urlopen(req, timeout=60).read()
    except OSError as exc:
        log(f'Telegram non raggiungibile per il file ({type(exc).__name__}).')


def trading_time(p, at=None):
    """True tra trading_hours[0] e trading_hours[1] (ora italiana): solo allora compra e scrive di compra/vendi."""
    start, end = p.get('trading_hours', ['00:00', '24:00'])
    hhmm = (at or datetime.now()).strftime('%H:%M')
    return start <= hhmm < end


def notify_trade(s, p, text):
    """Messaggi di compra/vendi: subito se siamo nell'orario, altrimenti in coda fino al mattino."""
    if trading_time(p):
        notify('[SIMULAZIONE] ' + text)
    else:
        s.setdefault('coda', []).append(f'{datetime.now():%H:%M} {text}')


def flush_queue(s, p):
    if s.get('coda') and trading_time(p):
        notify('[SIMULAZIONE] Mentre dormivi:\n\n' + '\n\n'.join(s['coda']))
        s['coda'] = []


# ---------- stato ----------

def new_state(p):
    # 'capital' = soldi virtuali liberi; ogni posizione aperta ha il suo 'margin' (la quota investita)
    return {'start': now(), 'capital': p['capital'], 'start_capital': p['capital'],
            'btc_start': kraken.last_price('BTC'), 'positions': [], 'trades': [],
            'equity': [], 'last_seen': {}, 'checks': {}}


def migrate(s):
    """Stato della versione 'una posizione alla volta' -> lista di posizioni."""
    if 'positions' not in s:
        old = s.pop('position', None)
        s['positions'] = []
        if old:
            s['positions'].append(dict(old, margin=s['capital']))
            s['capital'] = 0.0
    s.pop('position', None)
    return s


def load_state(p, reset=False):
    if STATE.exists() and not reset:
        return migrate(json.loads(STATE.read_text(encoding='utf-8')))
    return new_state(p)


def save_state(s):
    tmp = STATE.with_suffix('.tmp')
    tmp.write_text(json.dumps(s, indent=1), encoding='utf-8')
    tmp.replace(STATE)


# ---------- logica ----------

def fp(x):
    return f'{x:,.4f}' if x < 1 else f'{x:,.2f}'


def find_position(s, asset):
    return next((x for x in s['positions'] if x['asset'] == asset), None)


def position_value(pos, p):
    return max(pos['margin'] * (1 + p['leverage'] * (pos['last_price'] / pos['entry'] - 1)), 0)


def open_position(s, p, asset, price, amount, manual=False):
    """Investe 'amount' EUR virtuali (presi dal capitale libero) su una moneta. Restituisce il messaggio."""
    amount = round(min(amount, s['capital']), 2)
    s['capital'] = round(s['capital'] - amount, 6)
    s['positions'].append(dict(asset=asset, t=now(), entry=price, last_price=price, margin=amount, manual=manual))
    tp, sl = exit_prices(price, p)
    msg = (f'COMPRA {asset}{" (manuale)" if manual else ""} a {fp(price)} EUR con {amount:.2f} EUR, '
           f'leva {p["leverage"]}x\nTake profit {fp(tp)} | Stop loss {fp(sl)}')
    log(msg.replace('\n', ' | '))
    return msg


def close_position(s, p, pos, price, why):
    """Chiude una posizione virtuale e restituisce il messaggio da inviare."""
    hours = (now() - pos['t']) / 3600
    back, pnl, fees = close_trade(pos['margin'], pos['entry'], price, hours, p)
    s['trades'].append(dict(asset=pos['asset'], t_in=pos['t'], t_out=now(), entry=pos['entry'], exit=price,
                            why=why, pnl=round(pnl, 4), fees=round(fees, 4), leverage=p['leverage'],
                            margin=pos['margin'], manual=bool(pos.get('manual'))))
    s['positions'].remove(pos)
    s['capital'] = round(s['capital'] + back, 6)
    pos['last_price'] = price
    msg = (f'VENDI {pos["asset"]} ({why}) a {fp(price)} EUR\n'
           f'Risultato: {pnl:+.2f} EUR (commissioni {fees:.2f})\nCapitale virtuale totale: {equity(s, p):.2f} EUR')
    log(msg.replace('\n', ' | '))
    return msg


def check_exits(s, p):
    for pos in list(s['positions']):
        price = kraken.last_price(pos['asset'])
        pos['last_price'] = price
        pos['max_price'] = max(pos.get('max_price', pos['entry']), price)
        tp, sl = exit_prices(pos['entry'], p)
        stop = extra.stop_level(pos, p)
        why = ('take profit' if price >= tp else
               'trailing stop' if price <= stop and stop > sl else 'stop loss' if price <= stop else None)
        if why:
            notify_trade(s, p, close_position(s, p, pos, price, why))


def auto_amount(s, p):
    """Il bot divide il capitale libero tra i posti ancora vuoti (max_positions)."""
    free_slots = p.get('max_positions', 1) - len(s['positions'])
    return s['capital'] / free_slots if free_slots > 0 else 0


def check_entries(s, p):
    s['checks'] = {a: c for a, c in s['checks'].items() if a in p['assets']}
    for asset in p['assets']:
        cs = kraken.candles(asset, p['interval_minutes'])
        i = len(cs) - 1
        res = entry_check(indicators(cs), i, p)
        s['checks'][asset] = dict(res, t=cs[i]['t'], price=cs[i]['c'])
        fresh = cs[i]['t'] > s['last_seen'].get(asset, 0)
        s['last_seen'][asset] = cs[i]['t']
        if not (fresh and res['ok']) or find_position(s, asset):
            continue
        amount = auto_amount(s, p)
        if s.get('pausa'):
            log(f'Segnale su {asset} ignorato: il bot e\' in pausa.')
        elif amount < 1:
            log(f'Segnale su {asset} ignorato: nessun capitale libero.')
        elif not trading_time(p):
            log(f'Segnale su {asset} ignorato: di notte il bot non compra.')
        else:
            notify_trade(s, p, open_position(s, p, asset, kraken.last_price(asset), amount))


def equity(s, p):
    return s['capital'] + sum(position_value(x, p) for x in s['positions'])


def step(s, p):
    flush_queue(s, p)
    try:
        comandi.process(s, p, sys.modules[__name__])
    except Exception as exc:  # Telegram irraggiungibile: riprovo al prossimo controllo
        log(f'Comandi Telegram non letti ({type(exc).__name__}: {exc}).')
    check_exits(s, p)
    check_entries(s, p)
    try:
        extra.every_check(s, p, sys.modules[__name__])
    except Exception as exc:  # avvisi e riassunto non devono mai bloccare il bot
        log(f'Avvisi non riusciti ({type(exc).__name__}: {exc}).')
    btc_now = kraken.last_price('BTC')
    s['equity'].append([now(), round(equity(s, p), 4), round(s['start_capital'] * btc_now / s['btc_start'], 4)])
    s['equity'] = s['equity'][-5000:]
    try:
        previsioni.update(s, p, notify, log)
    except Exception as exc:  # le previsioni non devono mai bloccare il bot
        log(f'Previsioni non riuscite ({type(exc).__name__}: {exc}).')
    save_state(s)
    write_dashboard(s, p)


# ---------- dashboard ----------

def svg_chart(points):
    if len(points) < 2:
        return '<p class="muted">Il grafico compare dopo qualche controllo.</p>'
    w, h, pad = 760, 240, 30
    ts = [x[0] for x in points]
    vals = [v for x in points for v in x[1:]]
    lo, hi = min(vals), max(vals)
    if hi - lo < 1:
        lo, hi = lo - 0.5, hi + 0.5
    def xy(t, v):
        x = pad + (t - ts[0]) / max(ts[-1] - ts[0], 1) * (w - 2 * pad)
        return f'{x:.1f},{h - pad - (v - lo) / (hi - lo) * (h - 2 * pad):.1f}'
    bot = ' '.join(xy(x[0], x[1]) for x in points)
    btc = ' '.join(xy(x[0], x[2]) for x in points)
    return (f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Andamento del capitale">'
            f'<text x="{pad}" y="16" class="axis">{hi:.2f} EUR</text>'
            f'<text x="{pad}" y="{h - 8}" class="axis">{lo:.2f} EUR</text>'
            f'<polyline points="{btc}" class="line-btc"/><polyline points="{bot}" class="line-bot"/></svg>')


def forecast_html(s):
    fs = s.get('previsioni', [])
    if not fs:
        return '<p class="muted">Le previsioni compaiono entro 2 ore.</p>'
    last_t = max(f['t'] for f in fs)
    fp = previsioni.fmt_price
    rows = ''.join(
        f'<tr><td>{f["asset"]}</td><td>{fp(f["price"])}</td>'
        f'<td class="{"ok" if f["trend"] == "rialzo" else "bad" if f["trend"] == "ribasso" else "muted"}">'
        f'{f["trend"]} ({abs(f["score"]) * 100:.0f}%)</td>'
        f'<td>{fp(f["r68"][0])} – {fp(f["r68"][1])}</td><td>{fp(f["r95"][0])} – {fp(f["r95"][1])}</td></tr>'
        for f in fs if f['t'] == last_t)
    card = previsioni.scorecard(fs)
    card_html = (f'<p>Pagella su {card["n"]} previsioni verificate: forchetta 68% presa '
                 f'<b>{card["in68"] * 100:.0f}%</b> (atteso 68%), forchetta 95% presa <b>{card["in95"] * 100:.0f}%</b> '
                 f'(atteso 95%), tendenza giusta <b>{card["trend"] * 100:.0f}%</b> (a caso ~33%).</p>'
                 if card else '<p class="muted">Pagella: la prima verifica arriva 24 ore dopo la prima previsione.</p>')
    return (f'<div class="muted">Fatte il {fmt_t(last_t)}, valide per 24 ore. Teoriche, non guidano il bot.</div>'
            f'<table><tr><th>Moneta</th><th>Prezzo EUR</th><th>Tendenza (fiducia)</th><th>Forchetta 68%</th>'
            f'<th>Forchetta 95%</th></tr>{rows}</table>{card_html}')


def write_dashboard(s, p):
    eq = equity(s, p)
    trades = s['trades']
    wins = sum(t['pnl'] > 0 for t in trades)
    btc_hold = s['equity'][-1][2] if s['equity'] else s['start_capital']
    pos_rows = ''.join(
        f'<tr><td>{x["asset"]}{" (tua)" if x.get("manual") else ""}</td><td>{fmt_t(x["t"])}</td>'
        f'<td>{x["margin"]:.2f}</td><td>{fp(x["entry"])}</td><td>{fp(x["last_price"])}</td>'
        f'<td class="{"ok" if position_value(x, p) >= x["margin"] else "bad"}">{position_value(x, p) - x["margin"]:+.2f}</td></tr>'
        for x in s['positions'])
    pos_html = (f'<div class="scroll"><table><tr><th>Moneta</th><th>Comprata</th><th>Investiti EUR</th><th>Prezzo in</th>'
                f'<th>Prezzo ora</th><th>EUR</th></tr>{pos_rows}</table></div>'
                f'<div class="muted">Capitale libero: {s["capital"]:.2f} EUR</div>'
                if s['positions'] else 'Nessuna posizione aperta: il bot aspetta un segnale.')
    yes = '<span class="ok">si</span>'
    no = '<span class="muted">no</span>'
    rows_checks = ''.join(
        f'<tr><td>{a}</td><td>{c["price"]:,.2f}</td><td>{(c["rsi"] or 0):.0f} {yes if c["rsi_ok"] else no}</td>'
        f'<td>{yes if c["cross_ok"] else no}</td><td>x{(c["vol_ratio"] or 0):.2f} {yes if c["vol_ok"] else no}</td></tr>'
        for a, c in s['checks'].items())
    rows_trades = ''.join(
        f'<tr><td>{fmt_t(t["t_in"])}</td><td>{fmt_t(t["t_out"])}</td>'
        f'<td>{t["asset"]}{" (tua)" if t.get("manual") else ""}</td>'
        f'<td>{t["entry"]:,.2f}</td><td>{t["exit"]:,.2f}</td><td>{html.escape(t["why"])}</td>'
        f'<td class="{"ok" if t["pnl"] > 0 else "bad"}">{t["pnl"]:+.2f}</td></tr>'
        for t in reversed(trades)) or '<tr><td colspan="7" class="muted">Ancora nessuna operazione.</td></tr>'
    page = f"""<!doctype html><html lang="it"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="refresh" content="60">
<title>Bot simulato</title><style>
:root{{--bg:#f6f5f2;--card:#fff;--fg:#1d1d1b;--muted:#77756f;--line:#e3e1dc;--ok:#1f7a4d;--bad:#b3261e;--bot:#3b5bdb;--btc:#c08a00}}
@media (prefers-color-scheme:dark){{:root{{--bg:#151514;--card:#1f1f1d;--fg:#ecebe7;--muted:#9a978f;--line:#33322f;--ok:#4cc38a;--bad:#ff6b5f;--bot:#7c9bff;--btc:#e0b034}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,Segoe UI,sans-serif}}
main{{max-width:860px;margin:0 auto;padding:24px 16px}}h1{{font-size:22px;margin:0 0 4px}}
.banner{{background:var(--card);border:1px solid var(--line);border-left:4px solid var(--btc);padding:8px 12px;border-radius:8px;margin:12px 0}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:16px 0}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px}}
.big{{font-size:22px;font-weight:600}}.muted{{color:var(--muted)}}.ok{{color:var(--ok)}}.bad{{color:var(--bad)}}
table{{width:100%;border-collapse:collapse;font-size:14px}}td,th{{padding:6px;border-bottom:1px solid var(--line);text-align:left}}
.scroll{{overflow-x:auto}}svg{{width:100%;height:auto}}.axis{{fill:var(--muted);font-size:11px}}
.line-bot{{fill:none;stroke:var(--bot);stroke-width:2.5}}.line-btc{{fill:none;stroke:var(--btc);stroke-width:2;stroke-dasharray:5 4}}
.key{{display:inline-block;width:14px;height:3px;vertical-align:middle;margin-right:4px}}
</style></head><body><main>
<h1>Bot di trading simulato</h1>
<div class="muted">Avviato il {fmt_t(s['start'])} · ultimo controllo {datetime.now():%d/%m %H:%M} · candele da {p['interval_minutes']} min · leva {p['leverage']}x · take profit {p['take_profit'] * 100:g}% · stop loss {p['stop_loss'] * 100:g}%</div>
<div class="banner">SIMULAZIONE: soldi virtuali, prezzi reali di Kraken. Nessun ordine vero.{' <b>Bot in PAUSA: non compra da solo.</b>' if s.get('pausa') else ''}</div>
<div class="grid">
<div class="card"><div class="muted">Capitale virtuale</div><div class="big">{eq:.2f} EUR</div></div>
<div class="card"><div class="muted">Risultato</div><div class="big {'ok' if eq >= s['start_capital'] else 'bad'}">{eq - s['start_capital']:+.2f} EUR</div></div>
<div class="card"><div class="muted">Se avessi tenuto BTC</div><div class="big">{btc_hold:.2f} EUR</div></div>
<div class="card"><div class="muted">Operazioni</div><div class="big">{len(trades)}</div><div class="muted">vincenti {wins}, perdenti {len(trades) - wins}</div></div>
</div>
<div class="card"><b>Andamento</b> <span class="muted"><span class="key" style="background:var(--bot)"></span>bot
<span class="key" style="background:var(--btc)"></span>tenere BTC</span>{svg_chart(s['equity'])}</div>
<div class="card" style="margin-top:10px"><b>Posizioni aperte</b><br>{pos_html}</div>
<div class="card scroll" style="margin-top:10px"><b>Condizioni d'ingresso (ultima candela chiusa)</b>
<table><tr><th>Moneta</th><th>Prezzo EUR</th><th>RSI &lt; {p['rsi_max']}</th><th>Incrocio MACD</th><th>Volume &gt; x{1 + p['vol_boost']:.2f}</th></tr>{rows_checks}</table>
<div class="muted">Il bot compra quando almeno {p['min_conditions']} condizioni su 3 sono vere.</div></div>
<div class="card scroll" style="margin-top:10px"><b>Previsioni teoriche a 24 ore</b>{forecast_html(s)}</div>
<div class="card scroll" style="margin-top:10px"><b>Storico operazioni</b>
<table><tr><th>Entrata</th><th>Uscita</th><th>Moneta</th><th>Prezzo in</th><th>Prezzo out</th><th>Motivo</th><th>EUR</th></tr>{rows_trades}</table></div>
</main></body></html>"""
    DASHBOARD.write_text(page, encoding='utf-8')


def listen(s, p, seconds):
    """Resta acceso 'seconds' secondi: risponde ai comandi appena arrivano e ricontrolla i prezzi a intervalli."""
    end = time.time() + seconds
    next_check = time.time() + max(p['poll_seconds'], 120)
    log(f'In ascolto dei comandi Telegram per {seconds} secondi.')
    while time.time() < end - 5:
        try:
            wait = min(25, end - time.time(), next_check - time.time())
            if wait > 1 and comandi.wait_for_message(s, sys.modules[__name__], wait):
                comandi.process(s, p, sys.modules[__name__])
                save_state(s)
                write_dashboard(s, p)
            if time.time() >= next_check:
                next_check = time.time() + max(p['poll_seconds'], 120)
                step(s, p)
                log(f'Controllo fatto. Capitale {equity(s, p):.2f} EUR')
        except Exception as exc:  # rete instabile: riprovo
            log(f'Errore temporaneo in ascolto ({type(exc).__name__}: {exc}).')
            time.sleep(5)


def main():
    p = load_config()
    reset = '--reset' in sys.argv
    s = load_state(p, reset)
    extra.apply_settings(s, p)
    if reset or not STATE.exists():
        save_state(s)
    log(f'Bot SIMULATO avviato. Capitale virtuale {equity(s, p):.2f} EUR. Dashboard: {DASHBOARD}')
    while True:
        try:
            step(s, p)
            open_assets = ', '.join(x['asset'] for x in s['positions'])
            log(f'Controllo fatto. Capitale {equity(s, p):.2f} EUR' + (f', aperte: {open_assets}' if open_assets else ''))
        except Exception as exc:  # rete instabile: riprova al giro dopo
            log(f'Errore temporaneo ({type(exc).__name__}: {exc}); riprovo tra poco.')
        if '--once' in sys.argv:
            break
        if '--ascolta' in sys.argv:
            listen(s, p, int(sys.argv[sys.argv.index('--ascolta') + 1]))
            break
        try:
            time.sleep(p['poll_seconds'])
        except KeyboardInterrupt:
            break
    log('Bot fermato. Lo stato e\' salvato: al prossimo avvio riparte da qui.')


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        log('Bot fermato.')
