"""Test sul passato: come sarebbe andata la strategia del video sui dati reali di Kraken.

Uso:  python backtest.py
Kraken fornisce le ultime ~720 candele: 15 min = ~7 giorni, 1 ora = ~30 giorni, 4 ore = ~120 giorni.
"""
from datetime import datetime

import kraken
from strategy import WARMUP, close_trade, entry_check, exit_prices, indicators, load_config


def simulate(data, p):
    """data: {asset: candele}. Una posizione alla volta, tutto il capitale, come nel video."""
    inds = {a: indicators(c) for a, c in data.items()}
    index = {a: {c['t']: i for i, c in enumerate(cs)} for a, cs in data.items()}
    times = sorted(set().union(*[set(ix) for ix in index.values()]))
    capital, pos, trades, peak, max_dd = p['capital'], None, [], p['capital'], 0.0
    for t in times:
        if pos:
            i = index[pos['asset']].get(t)
            if i is not None:
                c = data[pos['asset']][i]
                tp, sl = exit_prices(pos['entry'], p)
                exit_price = None
                if c['o'] <= sl:          # apertura gia' oltre lo stop (crollo notturno)
                    exit_price, why = c['o'], 'stop (gap)'
                elif c['l'] <= sl:        # se nella stessa candela tocca sia stop che target, assumo lo stop
                    exit_price, why = sl, 'stop loss'
                elif c['h'] >= tp:
                    exit_price, why = tp, 'take profit'
                if exit_price is not None:
                    hours = (t - pos['t']) / 3600 + p['interval_minutes'] / 60
                    new_cap, pnl, fees = close_trade(capital, pos['entry'], exit_price, hours, p)
                    trades.append(dict(asset=pos['asset'], t_in=pos['t'], t_out=t, entry=pos['entry'],
                                       exit=exit_price, why=why, pnl=pnl, fees=fees))
                    capital, pos = new_cap, None
                    peak = max(peak, capital)
                    max_dd = max(max_dd, 1 - capital / peak) if peak else max_dd
                    if capital <= 0:
                        break
            continue
        for a in p['assets']:
            i = index[a].get(t)
            if i is not None and i >= WARMUP and entry_check(inds[a], i, p)['ok']:
                pos = dict(asset=a, t=t, entry=data[a][i]['c'])
                break
    if pos:  # chiudo l'eventuale posizione aperta all'ultimo prezzo
        last = data[pos['asset']][-1]
        hours = (last['t'] - pos['t']) / 3600
        capital, pnl, fees = close_trade(capital, pos['entry'], last['c'], hours, p)
        trades.append(dict(asset=pos['asset'], t_in=pos['t'], t_out=last['t'], entry=pos['entry'],
                           exit=last['c'], why='fine test', pnl=pnl, fees=fees))
    return capital, trades, max_dd


def hold(cs, capital):
    return capital * cs[-1]['c'] / cs[WARMUP]['c']


def main():
    base = load_config()
    print('Test della strategia del video sui dati reali di Kraken (capitale iniziale 100 EUR)\n')
    for interval, label in [(15, 'candele 15 min'), (60, 'candele 1 ora'), (240, 'candele 4 ore')]:
        data = {a: kraken.candles(a, interval) for a in base['assets']}
        first = min(cs[WARMUP]['t'] for cs in data.values())
        last = max(cs[-1]['t'] for cs in data.values())
        days = (last - first) / 86400
        print(f'=== {label}: {days:.0f} giorni '
              f'({datetime.fromtimestamp(first):%d/%m/%Y} - {datetime.fromtimestamp(last):%d/%m/%Y}) ===')
        print(f'  Solo comprare e tenere:  SOL {hold(data["SOL"], 100):7.2f} EUR   '
              f'BTC {hold(data["BTC"], 100):7.2f} EUR')
        for cond, lev in [(3, 1), (3, 3), (2, 1), (2, 3)]:
            p = dict(base, interval_minutes=interval, min_conditions=cond, leverage=lev)
            cap, trades, dd = simulate(data, p)
            wins = sum(t['pnl'] > 0 for t in trades)
            fees = sum(t['fees'] for t in trades)
            wr = f'{100 * wins / len(trades):3.0f}%' if trades else '  - '
            print(f'  {cond} condizioni su 3, leva {lev}x: {cap:7.2f} EUR | {len(trades):3d} trade | '
                  f'vincenti {wr} | commissioni {fees:5.2f} EUR | calo massimo {100 * dd:4.1f}%')
        print()
    print('Nota: risultati passati, su un periodo breve. Non dicono nulla di sicuro sul futuro.')


if __name__ == '__main__':
    main()
