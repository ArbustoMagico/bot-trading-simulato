"""Configura le notifiche Telegram.

1) Metti TELEGRAM_BOT_TOKEN nel file .env (il token che ti da' @BotFather).
2) Su Telegram apri il tuo bot e premi Avvia (o scrivigli un messaggio qualsiasi).
3) python telegram_setup.py  -> trova il tuo chat id, lo salva in .env e ti manda un messaggio di prova.
"""
import json
import urllib.error
import urllib.request
from pathlib import Path

ENV = Path(__file__).parent / '.env'


def read_env():
    if not ENV.exists():
        return {}
    env = {}
    for line in ENV.read_text(encoding='utf-8').splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            k, v = line.split('=', 1)
            env[k.strip()] = v.strip().strip('"')
    return env


def set_env(key, value):
    lines = ENV.read_text(encoding='utf-8').splitlines() if ENV.exists() else []
    for i, line in enumerate(lines):
        if line.split('=', 1)[0].strip() == key:
            lines[i] = f'{key}={value}'
            break
    else:
        lines.append(f'{key}={value}')
    ENV.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def call(token, method, **params):
    data = json.dumps(params).encode() if params else None
    req = urllib.request.Request(f'https://api.telegram.org/bot{token}/{method}', data=data,
                                 headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as exc:
        return json.loads(exc.read() or b'{}') or {'ok': False, 'description': f'HTTP {exc.code}'}


def main():
    token = read_env().get('TELEGRAM_BOT_TOKEN')
    if not token:
        raise SystemExit('Manca TELEGRAM_BOT_TOKEN nel file .env.')
    me = call(token, 'getMe')
    if not me.get('ok'):
        raise SystemExit(f'Token non valido: {me.get("description", "errore sconosciuto")}. Ricontrolla il token di @BotFather.')
    name = me['result']['username']
    print(f'Token valido: bot @{name}')
    updates = call(token, 'getUpdates').get('result', [])
    chats = [u[k]['chat'] for u in updates for k in ('message', 'my_chat_member') if k in u]
    if not chats:
        raise SystemExit(f'Nessun messaggio trovato. Apri https://t.me/{name} su Telegram, premi Avvia '
                         '(o scrivi "ciao") e rilancia questo comando.')
    chat = chats[-1]
    set_env('TELEGRAM_CHAT_ID', str(chat['id']))
    print(f'Chat trovata: {chat.get("first_name") or chat.get("title") or chat["id"]} (salvata in .env)')
    sent = call(token, 'sendMessage', chat_id=chat['id'],
                text='[SIMULAZIONE] Ciao! Il bot di trading simulato ti scrivera\' qui quando compra o vende.')
    print('Messaggio di prova inviato: controlla Telegram.' if sent.get('ok')
          else f'Invio non riuscito: {sent.get("description")}')


if __name__ == '__main__':
    main()
