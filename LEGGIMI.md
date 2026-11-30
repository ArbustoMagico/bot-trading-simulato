# Bot di trading simulato

Rifà l'esperimento del video **con soldi virtuali**: prezzi reali di Kraken, nessun account, nessun ordine vero.

## Comandi (PowerShell, dentro questa cartella)

| Cosa | Comando |
|---|---|
| Test sul passato (ultimi 7 / 30 / 120 giorni) | `python backtest.py` |
| Avvia il bot simulato (Ctrl+C per fermarlo) | `python paper_bot.py` |
| Un solo controllo | `python paper_bot.py --once` |
| Ricomincia da 100 EUR virtuali | `python paper_bot.py --reset` |

Apri `dashboard.html` nel browser: si aggiorna da sola ogni minuto.
Il bot funziona solo finché il PC è acceso e la finestra resta aperta; se lo chiudi, riparte da dove era rimasto.

## La strategia (dal video)

- Monete: ZEC, NEAR, SUI, DOT, HYPE (le più movimentate su Kraken). Una posizione alla volta, tutto il capitale.
- Per confrontare tutte le monete disponibili: `python confronta_monete.py`.
- Compra quando sono vere **3 condizioni su 3**: RSI sotto 32, incrocio rialzista MACD, volume oltre +25% rispetto alle 6 candele prima.
- Vende a **+8%** (take profit) o **-4%** (stop loss) sul capitale, con **leva 3x**.
- Commissioni stimate di Kraken incluse (0,40% per lato + costi della leva).

Tutto si cambia in `config.json` (per esempio `"leverage": 1` o `"min_conditions": 2`).

## Notifiche su Telegram (facoltative)

Copia `.env.example` come `.env` e segui le istruzioni dentro. Senza `.env` il bot funziona lo stesso.

## File creati dal bot

- `stato.json`: portafoglio virtuale e storico operazioni.
- `dashboard.html`: la pagina con i risultati.
