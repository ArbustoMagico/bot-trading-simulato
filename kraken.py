"""Prezzi pubblici di Kraken (nessun account, nessuna chiave API)."""
import json
import time
import urllib.parse
import urllib.request

API = 'https://api.kraken.com/0/public'
PAIRS = {
    'SOL': 'SOLEUR', 'ETH': 'ETHEUR', 'BTC': 'XBTEUR',
    'XRP': 'XRPEUR', 'ZEC': 'ZECEUR', 'HYPE': 'HYPEEUR', 'LINK': 'LINKEUR', 'ADA': 'ADAEUR',
    'LTC': 'LTCEUR', 'NEAR': 'NEAREUR', 'BCH': 'BCHEUR', 'SUI': 'SUIEUR', 'TRX': 'TRXEUR',
    'AVAX': 'AVAXEUR', 'DOGE': 'XDGEUR', 'XLM': 'XLMEUR', 'DOT': 'DOTEUR',
}


def _get(path, **params):
    url = f'{API}/{path}?' + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={'User-Agent': 'paper-trading-sim/1.0'})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.load(resp)
            if data.get('error'):
                raise RuntimeError(', '.join(data['error']))
            return data['result']
        except (OSError, RuntimeError, ValueError):
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))


def candles(asset, interval):
    """Ultime ~720 candele CHIUSE (l'ultima, ancora in formazione, viene scartata)."""
    res = _get('OHLC', pair=PAIRS[asset], interval=interval)
    key = next(k for k in res if k != 'last')
    rows = [dict(t=int(r[0]), o=float(r[1]), h=float(r[2]), l=float(r[3]), c=float(r[4]), v=float(r[6]))
            for r in res[key]]
    return rows[:-1]


def last_price(asset):
    res = _get('Ticker', pair=PAIRS[asset])
    return float(next(iter(res.values()))['c'][0])
