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
import json
import subprocess
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

import comandi
import dashboard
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
    """Il bot divide il capitale libero (meno la riserva) tra i posti ancora vuoti (max_positions)."""
    free_slots = p.get('max_positions', 1) - len(s['positions'])
    return extra.usable(s, p, sys.modules[__name__]) / free_slots if free_slots > 0 else 0


def check_entries(s, p):
    s['checks'] = {a: c for a, c in s['checks'].items() if a in p['assets']}
    for asset in p['assets']:
        cs = kraken.candles(asset, p['interval_minutes'])
        i = len(cs) - 1
        res = entry_check(indicators(cs), i, p)
        s['checks'][asset] = dict(res, t=cs[i]['t'], price=cs[i]['c'], spark=[round(c['c'], 8) for c in cs[-48:]])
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

def write_dashboard(s, p):
    """Pagina per il telefono: vedi dashboard.py."""
    DASHBOARD.write_text(dashboard.render(s, p, sys.modules[__name__], extra), encoding='utf-8')


def remote_head():
    """Ultimo commit del progetto su GitHub (None se non si riesce a leggerlo)."""
    try:
        out = subprocess.run(['git', 'ls-remote', 'origin', 'refs/heads/main'], cwd=HERE, capture_output=True,
                             text=True, timeout=20).stdout.split()
        return out[0] if out else None
    except (OSError, subprocess.SubprocessError):
        return None


def listen(s, p, seconds):
    """Resta acceso 'seconds' secondi: risponde subito ai comandi, controlla stop/take ogni 30 secondi
    e fa il controllo completo (segnali, avvisi, previsioni, grafico) ogni 2 minuti."""
    end = time.time() + seconds
    full_every, fast_every = max(p['poll_seconds'], 120), 30
    next_full = time.time() + full_every
    next_fast = time.time() + fast_every
    log(f'In ascolto dei comandi Telegram per {seconds} secondi.')
    on_github = bool(os.environ.get('GITHUB_ACTIONS'))
    start_head = remote_head() if on_github else None
    next_code_check = time.time() + 30
    while time.time() < end - 5:
        if start_head and time.time() >= next_code_check:  # e' arrivata una versione nuova: chiudo il giro subito
            next_code_check = time.time() + 30
            head = remote_head()
            if head and head != start_head:
                log('Nuova versione del bot su GitHub: chiudo questo giro per far partire subito quella nuova.')
                break
        try:
            wait = min(25, end - time.time(), next_fast - time.time(), next_full - time.time(),
                       max(next_code_check - time.time(), 2) if start_head else 25)
            if wait > 1 and comandi.wait_for_message(s, sys.modules[__name__], wait):
                comandi.process(s, p, sys.modules[__name__])
                save_state(s)
                write_dashboard(s, p)
            if time.time() >= next_full:
                next_full = time.time() + full_every
                next_fast = time.time() + fast_every
                step(s, p)
                log(f'Controllo fatto. Capitale {equity(s, p):.2f} EUR')
            elif time.time() >= next_fast:
                next_fast = time.time() + fast_every
                before = len(s['trades'])
                check_exits(s, p)
                if len(s['trades']) != before:
                    save_state(s)
                    write_dashboard(s, p)
        except Exception as exc:  # rete instabile: riprovo
            log(f'Errore temporaneo in ascolto ({type(exc).__name__}: {exc}).')
            time.sleep(5)


def main():
    p = load_config()
    reset = '--reset' in sys.argv
    s = load_state(p, reset)
    extra.apply_settings(s, p)
    if not s.get('stop15_fatto'):  # richiesta: stop loss -15%
        s.setdefault('impostazioni', {})['stop_loss'] = 0.15
        p['stop_loss'] = 0.15
        s['stop15_fatto'] = True
        s['take24_stop12_fatto'] = True  # la richiesta precedente e' superata da questa
        save_state(s)
        log('Nuovo stop loss: -15%.')
        notify('[SIMULAZIONE] Nuovo stop loss: -15% sul capitale (leva 3x: circa -5% sul prezzo). '
               'Vale anche per le posizioni aperte. Take profit resta +24%.')
    if not s.get('take24_stop12_fatto'):  # richiesta: take profit +24%, stop loss -12%
        s.setdefault('impostazioni', {}).update(take_profit=0.24, stop_loss=0.12)
        p.update(take_profit=0.24, stop_loss=0.12)
        s['take24_stop12_fatto'] = True
        save_state(s)
        log('Nuove soglie: take profit +24%, stop loss -12%.')
        notify('[SIMULAZIONE] Nuove soglie: take profit +24%, stop loss -12% (sul capitale, leva 3x). '
               'Valgono anche per ZEC, SUI e DOT gia\' aperte. Per cambiarle: /imposta')
    if not s.get('deposito_500_fatto') and s.get('start_capital') == 100:  # richiesta: passare a 500 EUR virtuali
        extra.deposit(s, 400)
        s['deposito_500_fatto'] = True
        save_state(s)
        log('Aggiunti 400 EUR virtuali: capitale di partenza 500 EUR.')
        notify('[SIMULAZIONE] Aggiunti 400 EUR virtuali: ora il capitale di partenza e\' 500 EUR. '
               'Posizioni e storico restano come prima.')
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
