"""Comandi Telegram per il bot simulato: /compra MONETA, /vendi, /stato, /aiuto.

Il bot legge i messaggi a ogni controllo (su GitHub ogni 30 minuti), quindi la risposta puo' arrivare in ritardo.
Accetta comandi SOLO dalla chat salvata in TELEGRAM_CHAT_ID: chi scrive al bot da un'altra chat viene ignorato.
"""
import json
import urllib.parse
import urllib.request
from datetime import datetime

import kraken
from strategy import exit_prices

HELP = ('Comandi (soldi virtuali):\n'
        '/compra ZEC  - compra subito una moneta con tutto il capitale virtuale\n'
        '/vendi  - chiude subito l\'operazione aperta\n'
        '/stato  - capitale, operazione aperta e condizioni d\'ingresso\n'
        '/aiuto  - questo elenco\n\n'
        'Leggo i messaggi a ogni controllo (circa ogni 30 minuti): la risposta puo\' arrivare in ritardo '
        'e il prezzo e\' quello del momento in cui la leggo.')


def fetch_updates(token, offset):
    q = urllib.parse.urlencode({'offset': offset, 'timeout': 0, 'allowed_updates': json.dumps(['message'])})
    with urllib.request.urlopen(f'https://api.telegram.org/bot{token}/getUpdates?{q}', timeout=20) as resp:
        data = json.load(resp)
    return data.get('result', []) if data.get('ok') else []


def status(s, p, bot):
    pos = s['position']
    if pos:
        pos['last_price'] = kraken.last_price(pos['asset'])
    lines = [f'Capitale virtuale: {bot.equity(s, p):.2f} EUR (partito da {s["start_capital"]:.2f})']
    if pos:
        price = pos['last_price']
        tp, sl = exit_prices(pos['entry'], p)
        move = (price / pos['entry'] - 1) * p['leverage'] * 100
        lines.append(f'Aperta: {pos["asset"]}{" (manuale)" if pos.get("manual") else ""} comprata a '
                     f'{bot.fp(pos["entry"])}, ora {bot.fp(price)} ({move:+.1f}% sul capitale)\n'
                     f'Take profit {bot.fp(tp)} | Stop loss {bot.fp(sl)}')
    else:
        lines.append('Nessuna operazione aperta.')
    trades = s['trades']
    if trades:
        man = [t for t in trades if t.get('manual')]
        auto = [t for t in trades if not t.get('manual')]
        lines.append(f'Operazioni: {len(trades)} | del bot {sum(t["pnl"] for t in auto):+.2f} EUR | '
                     f'tue {sum(t["pnl"] for t in man):+.2f} EUR')
    for a, c in s.get('checks', {}).items():
        lines.append(f'{a}: {bot.fp(c["price"])} EUR, RSI {(c["rsi"] or 0):.0f}, '
                     f'MACD {"si" if c["cross_ok"] else "no"}, volume x{(c["vol_ratio"] or 0):.2f}')
    return '\n'.join(lines)


def handle(text, s, p, bot):
    parts = text.strip().split()
    cmd = parts[0].lower().split('@')[0] if parts else ''
    if cmd == '/compra':
        if len(parts) < 2:
            return 'Scrivi anche la moneta, per esempio: /compra ZEC\nMonete: ' + ', '.join(p['assets'])
        asset = parts[1].upper()
        if asset not in kraken.PAIRS:
            return f'Non conosco {asset}. Monete disponibili: ' + ', '.join(kraken.PAIRS)
        if s['position']:
            return f'C\'e\' gia\' un\'operazione aperta su {s["position"]["asset"]}: prima /vendi.'
        if s['capital'] <= 0:
            return 'Il capitale virtuale e\' finito. Per ricominciare serve un reset.'
        return bot.open_position(s, p, asset, kraken.last_price(asset), manual=True)
    if cmd == '/vendi':
        if not s['position']:
            return 'Non c\'e\' nessuna operazione aperta.'
        return bot.close_position(s, p, kraken.last_price(s['position']['asset']), 'vendita manuale')
    if cmd == '/stato':
        return status(s, p, bot)
    return HELP


def process(s, p, bot):
    """Legge i comandi arrivati dall'ultimo controllo ed esegue quelli della chat autorizzata."""
    env = bot.read_env()
    token, chat = env.get('TELEGRAM_BOT_TOKEN'), env.get('TELEGRAM_CHAT_ID')
    if not token or not chat:
        return
    updates = fetch_updates(token, s.get('tg_offset', 0))
    for u in updates:
        s['tg_offset'] = u['update_id'] + 1
        msg = u.get('message') or {}
        text = msg.get('text', '')
        if str(msg.get('chat', {}).get('id')) != str(chat) or not text.startswith('/'):
            continue
        sent = datetime.fromtimestamp(msg.get('date', 0))
        bot.log(f'Comando ricevuto: {text!r} (scritto alle {sent:%H:%M})')
        try:
            reply = handle(text, s, p, bot)
        except Exception as exc:
            reply = f'Non sono riuscito a eseguire il comando ({type(exc).__name__}). Riprova tra poco.'
        if text.split()[0].lower() in ('/compra', '/vendi') and reply.startswith(('COMPRA', 'VENDI')):
            reply = f'[SIMULAZIONE] {reply}\n(comando delle {sent:%H:%M}, eseguito alle {datetime.now():%H:%M})'
        bot.notify(reply)
