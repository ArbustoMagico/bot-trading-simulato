"""Prova la strategia del video su ogni moneta, una alla volta, sui dati reali di Kraken.

Uso:  python confronta_monete.py
Per ogni moneta: quanto si muove in un giorno, e come sarebbe andata la strategia
(candele da 1 ora = ~30 giorni, candele da 4 ore = ~120 giorni), senza leva per non confondere i risultati.
"""
import statistics

import kraken
from backtest import WARMUP, hold, simulate
from strategy import load_config


def daily_move(cs):
    """Escursione media giornaliera (massimo - minimo) in % su candele da 4 ore."""
    days = [cs[i:i + 6] for i in range(0, len(cs) - 5, 6)]
    return statistics.mean((max(c['h'] for c in d) / min(c['l'] for c in d) - 1) * 100 for d in days)


def main():
    base = load_config()
    print(f'{"Moneta":7s} {"Movimento":>9s} | {"Tenere 120g":>11s} | '
          f'{"1h, 3 cond.":>16s} | {"1h, 2 cond.":>16s} | {"4h, 2 cond.":>16s}')
    print(f'{"":7s} {"medio/g":>9s} | {"":>11s} | {"EUR (trade)":>16s} | {"EUR (trade)":>16s} | {"EUR (trade)":>16s}')
    print('-' * 90)
    for asset in kraken.PAIRS:
        try:
            c60, c240 = kraken.candles(asset, 60), kraken.candles(asset, 240)
        except Exception as exc:
            print(f'{asset:7s} dati non disponibili ({exc})')
            continue
        cells = []
        for cs, interval, cond in [(c60, 60, 3), (c60, 60, 2), (c240, 240, 2)]:
            p = dict(base, assets=[asset], interval_minutes=interval, min_conditions=cond, leverage=1)
            cap, trades, _ = simulate({asset: cs}, p)
            cells.append(f'{cap:7.2f} ({len(trades):3d})')
        print(f'{asset:7s} {daily_move(c240):8.1f}% | {hold(c240, 100):8.2f} EUR | ' + ' | '.join(f'{c:>16s}' for c in cells))
    print('\n100 EUR iniziali, senza leva, commissioni incluse. "Tenere" = comprare e non fare nulla.')
    print('Risultati passati su pochi mesi: non dicono nulla di sicuro sul futuro.')


if __name__ == '__main__':
    main()
