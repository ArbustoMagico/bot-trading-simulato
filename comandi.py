"""Comandi Telegram per il bot simulato: /compra, /vendi, /stato, /aiuto.

Su GitHub il bot resta in ascolto e risponde in pochi secondi (con --ascolta).
Accetta comandi SOLO dalla chat salvata in TELEGRAM_CHAT_ID: chi scrive al bot da un'altra chat viene ignorato.
"""
import json
import time
import urllib.parse
import urllib.request
from datetime import datetime

import extra
import kraken
from strategy import exit_prices

HELP = ('Comandi (soldi virtuali). Puoi anche usare i pulsanti qui sotto.\n\n'
        'COMPRARE E VENDERE\n'
        '/compra  - scegli la moneta con i pulsanti\n'
        '/compra tutte  - divide il capitale libero su tutte le monete\n'
        '/compra ZEC NEAR  - divide il capitale libero tra le monete scritte\n'
        '/compra ZEC 20  - investe 20 EUR su ZEC\n'
        '/vendi  - scegli cosa vendere con i pulsanti\n'
        '/vendi ZEC  - chiude ZEC;  /vendi tutte  - chiude tutto\n'
        '/aggiungi ZEC 20  - mette altri 20 EUR su ZEC;  /aggiungi tutte 20  - 20 EUR su ogni posizione\n\n'
        'INFORMAZIONI\n'
        '/stato  - capitale, posizioni aperte e condizioni d\'ingresso\n'
        '/storico  - ultime operazioni chiuse (/storico 20 per vederne 20)\n'
        '/grafico  - immagine dell\'andamento del capitale\n'
        '/pagella  - quante previsioni teoriche ha azzeccato\n'        '/bilancio  - come stai andando: tue operazioni, del bot, portafogli ombra, Bitcoin\n'
        '/prezzo  - prezzi di tutte le monete;  /prezzo ZEC  - dettagli di una\n'
        '/perche  - perche\' il bot compra o non compra, moneta per moneta\n'
        '/mercato  - le monete salite e scese di piu\' in 24 ore (arriva anche ogni mattina alle 8)\n'
        '/esporta  - file Excel con tutte le operazioni\n\n'
        'PROVE SUL PASSATO\n'
        '/backtest  - la strategia negli ultimi 30 giorni\n'
        '/backtest 14 stop 5 take 10 leva 1 condizioni 2  - con altre regole\n\n'
        'AVVISI\n'
        '/avvisami ZEC 750  - ti scrivo quando ZEC arriva a 750 EUR\n'
        '/avvisi  - avvisi attivi;  /avvisi cancella  - li toglie\n'
        'Movimenti forti: ti scrivo da solo se una moneta si muove molto in un\'ora.\n'
        'Alle 23:30 ti mando il riassunto della giornata, la domenica anche quello della settimana.\n\n'
        'IMPOSTAZIONI\n'
        '/imposta  - vedi e cambia take profit, stop loss, trailing stop, soglia movimento\n'
        '/deposita 100  - aggiunge 100 EUR virtuali al capitale\n'
        '/monete  - monete seguite;  /monete aggiungi SOL  /monete togli DOT\n'
        '/pausa  - il bot smette di comprare da solo;  /riprendi  - riparte\n'        'Riserva: il bot lascia sempre libero il 20% (/imposta riserva). Limite: se in un giorno perdi il 10% '
        'il bot va in pausa da solo (/imposta perdita).\n'
        '/menu  - mostra i pulsanti;  /aiuto  - questo elenco\n\n'
        'Di solito rispondo in pochi secondi; a volte (mentre riparto) serve circa un minuto. '
        'Il prezzo e\' quello del momento in cui leggo il comando.')


def fetch_updates(token, offset, wait=0):
    """wait > 0: Telegram tiene aperta la richiesta fino a 'wait' secondi e risponde appena arriva un messaggio."""
    q = urllib.parse.urlencode({'offset': offset, 'timeout': wait, 'allowed_updates': json.dumps(['message'])})
    with urllib.request.urlopen(f'https://api.telegram.org/bot{token}/getUpdates?{q}', timeout=wait + 20) as resp:
        data = json.load(resp)
    return data.get('result', []) if data.get('ok') else []


def wait_for_message(s, bot, seconds):
    """Resta in ascolto fino a 'seconds' secondi; True se e' arrivato almeno un messaggio (non ancora letto)."""
    env = bot.read_env()
    token, chat = env.get('TELEGRAM_BOT_TOKEN'), env.get('TELEGRAM_CHAT_ID')
    if not token or not chat:
        time.sleep(seconds)  # niente Telegram: aspetto e basta
        return False
    return bool(fetch_updates(token, s.get('tg_offset', 0), wait=max(1, int(seconds))))


def status(s, p, bot):
    for x in s['positions']:
        x['last_price'] = kraken.last_price(x['asset'])
    lines = [f'Capitale virtuale: {bot.equity(s, p):.2f} EUR (partito da {s["start_capital"]:.2f}), '
             f'di cui liberi {s["capital"]:.2f}']
    for x in s['positions']:
        tp, _ = exit_prices(x['entry'], p)
        sl = extra.stop_level(x, p)
        gain = bot.position_value(x, p) - x['margin']
        lines.append(f'{x["asset"]}{" (tua)" if x.get("manual") else ""}: {x["margin"]:.2f} EUR a {bot.fp(x["entry"])}, '
                     f'ora {bot.fp(x["last_price"])} ({gain:+.2f} EUR) | TP {bot.fp(tp)} | SL {bot.fp(sl)}')
    if not s['positions']:
        lines.append('Nessuna posizione aperta.')
    if s.get('pausa'):
        lines.append('PAUSA: il bot non compra da solo (/riprendi per farlo ripartire).')
    trades = s['trades']
    if trades:
        man = [t for t in trades if t.get('manual')]
        auto = [t for t in trades if not t.get('manual')]
        lines.append(f'Operazioni chiuse: {len(trades)} | del bot {sum(t["pnl"] for t in auto):+.2f} EUR | '
                     f'tue {sum(t["pnl"] for t in man):+.2f} EUR')
    for a, c in s.get('checks', {}).items():
        lines.append(f'{a}: {bot.fp(c["price"])} EUR, RSI {(c["rsi"] or 0):.0f}, '
                     f'MACD {"si" if c["cross_ok"] else "no"}, volume x{(c["vol_ratio"] or 0):.2f}')
    return '\n'.join(lines)


def parse_targets(args, p):
    """Restituisce (monete, importo per moneta o None, errore)."""
    amount = None
    if args and args[-1].replace(',', '.').replace('.', '', 1).isdigit():
        amount = float(args[-1].replace(',', '.'))
        args = args[:-1]
    if not args:
        return [], amount, 'Scrivi anche la moneta, per esempio: /compra ZEC oppure /compra tutte'
    if len(args) == 1 and args[0].lower() in ('tutte', 'tutto', 'all'):
        return list(p['assets']), amount, None
    assets = [a.upper().strip(',') for a in args]
    unknown = [a for a in assets if a not in kraken.PAIRS]
    if unknown:
        return [], amount, f'Non conosco {", ".join(unknown)}. Monete disponibili: ' + ', '.join(kraken.PAIRS)
    return list(dict.fromkeys(assets)), amount, None


def buy(args, s, p, bot):
    assets, amount, err = parse_targets(args, p)
    if err:
        return [err]
    held = [a for a in assets if bot.find_position(s, a)]
    todo = [a for a in assets if a not in held]
    out = [f'{a}: ce l\'hai gia\'.' for a in held]
    if not todo:
        return out
    if amount:
        each = amount
    elif len(todo) == 1:  # una sola moneta: solo la sua quota (capitale libero diviso i posti ancora vuoti)
        each = bot.auto_amount(s, p)
    else:
        each = extra.usable(s, p, bot) / len(todo)
    if not amount and each < 1 and s['capital'] >= 1:
        return out + [f'Non compro: i {s["capital"]:.2f} EUR liberi sono la riserva '
                      f'({p.get("riserva", 0) * 100:g}% del capitale). Puoi scrivere la cifra (es. /compra ZEC 20), '
                      f'oppure cambiare la riserva con /imposta riserva 10.']
    if each * len(todo) > s['capital'] + 0.01:
        return out + [f'Non bastano i soldi: liberi {s["capital"]:.2f} EUR, servirebbero {each * len(todo):.2f}.']
    if each < 1:
        return out + [f'Capitale libero troppo basso ({s["capital"]:.2f} EUR). Prima /vendi qualcosa.']
    for a in todo:
        out.append(bot.open_position(s, p, a, kraken.last_price(a), each, manual=True))
    return out


def sell(args, s, p, bot):
    if not s['positions']:
        return ['Non c\'e\' nessuna posizione aperta.']
    if len(args) == 1 and args[0].lower() in ('tutte', 'tutto', 'all'):
        targets = list(s['positions'])
    else:
        names = [a.upper().strip(',') for a in args]
        targets = [x for x in s['positions'] if x['asset'] in names]
        missing = [n for n in names if not bot.find_position(s, n)]
        if missing and not targets:
            return [f'Non hai {", ".join(missing)} aperte. Aperte: ' + ', '.join(x['asset'] for x in s['positions'])]
    return [bot.close_position(s, p, x, kraken.last_price(x['asset']), 'vendita manuale') for x in targets]


def handle(text, s, p, bot):
    """Restituisce (risposte, tastiera). Una risposta e' un testo oppure {'photo': png, 'caption': ...}."""
    parts = text.strip().split()
    cmd = parts[0].lower().split('@')[0] if parts else ''
    args = parts[1:]
    menu = extra.main_keyboard()
    if cmd == '/compra':
        if not args:
            return ['Cosa compro? Tocca un pulsante (oppure scrivi per esempio /compra ZEC 20).'], extra.buy_keyboard(p)
        return buy(args, s, p, bot), menu
    if cmd == '/vendi':
        if not args:
            if not s['positions']:
                return ['Non c\'e\' nessuna posizione aperta.'], menu
            return ['Cosa vendo? Tocca un pulsante.'], extra.sell_keyboard(s)
        return sell(args, s, p, bot), menu
    if cmd == '/stato':
        return [status(s, p, bot)], menu
    if cmd == '/storico':
        return [extra.cmd_storico(args, s, bot)], menu
    if cmd == '/grafico':
        return [extra.cmd_grafico(s)], menu
    if cmd == '/pagella':
        return [extra.cmd_pagella(s)], menu
    if cmd == '/avvisami':
        return [extra.cmd_avvisami(args, s, bot)], menu
    if cmd == '/avvisi':
        return [extra.cmd_avvisi(args, s, bot)], menu
    if cmd == '/imposta':
        return [extra.cmd_imposta(args, s, p)], menu
    if cmd == '/pausa':
        return [extra.cmd_pausa(s, True)], menu
    if cmd == '/riprendi':
        return [extra.cmd_pausa(s, False)], menu
    if cmd == '/prezzo':
        return [extra.cmd_prezzo(args, s, p, bot)], menu
    if cmd in ('/perche', '/perché', '/perchè'):
        return [extra.cmd_perche(s, p, bot)], menu
    if cmd == '/mercato':
        return [extra.cmd_mercato(bot)], menu
    if cmd == '/backtest':
        return [extra.cmd_backtest(args, s, p)], menu
    if cmd == '/aggiungi':
        if not args and s['positions']:
            return [extra.cmd_aggiungi(args, s, p, bot)], extra.add_keyboard(s)
        return [extra.cmd_aggiungi(args, s, p, bot)], menu
    if cmd == '/bilancio':
        return [extra.cmd_bilancio(s, p, bot)], menu
    if cmd == '/deposita':
        return [extra.cmd_deposita(args, s, bot)], menu
    if cmd == '/monete':
        return [extra.cmd_monete(args, s, p)], menu
    if cmd == '/esporta':
        return [extra.cmd_esporta(s, p, bot)], menu
    if cmd in ('/menu', '/start'):
        return ['Ecco i pulsanti. Tocca /aiuto per l\'elenco completo dei comandi.'], menu
    return [HELP], menu


def process(s, p, bot):
    """Legge i comandi arrivati dall'ultimo controllo ed esegue quelli della chat autorizzata."""
    env = bot.read_env()
    token, chat = env.get('TELEGRAM_BOT_TOKEN'), env.get('TELEGRAM_CHAT_ID')
    if not token or not chat:
        return
    for u in fetch_updates(token, s.get('tg_offset', 0)):
        s['tg_offset'] = u['update_id'] + 1
        msg = u.get('message') or {}
        text = msg.get('text', '')
        if str(msg.get('chat', {}).get('id')) != str(chat) or not text.startswith('/'):
            continue
        sent = datetime.fromtimestamp(msg.get('date', 0))
        bot.log(f'Comando ricevuto: {text!r} (scritto alle {sent:%H:%M})')
        try:
            replies, keyboard = handle(text, s, p, bot)
        except Exception as exc:
            replies, keyboard = [f'Non sono riuscito a eseguire il comando ({type(exc).__name__}). Riprova tra poco.'], None
        for r in replies:
            if isinstance(r, dict) and 'photo' in r:
                bot.send_file(r['photo'], 'grafico.png', r.get('caption', ''))
            elif isinstance(r, dict):
                bot.send_file(r['document'], r['filename'], r.get('caption', ''), kind='document',
                              mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        replies = [r for r in replies if isinstance(r, str)]
        if not replies:
            continue
        body = '\n\n'.join(replies)
        if any(r.startswith(('COMPRA', 'VENDI', 'AGGIUNTI')) for r in replies):
            body = (f'[SIMULAZIONE] {body}\n\n(comando delle {sent:%H:%M}, eseguito alle {datetime.now():%H:%M}; '
                    f'capitale totale {bot.equity(s, p):.2f} EUR, liberi {s["capital"]:.2f})')
        bot.notify(body, keyboard)
