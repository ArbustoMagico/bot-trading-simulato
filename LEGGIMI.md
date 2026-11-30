# Bot di trading simulato

Rifà l'esperimento del video **con soldi virtuali**: prezzi reali di Kraken, nessun account, nessun ordine vero.

## Dove gira

Su GitHub (progetto pubblico ArbustoMagico/bot-trading-simulato), sempre acceso, anche a PC spento.
Lo avvia cron-job.org ogni 2 minuti; ogni giro resta in ascolto ~10 minuti.
Dashboard dal telefono: https://arbustomagico.github.io/bot-trading-simulato/
Token Telegram e chat sono nei Secrets di GitHub, non nei file.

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

## Orari

- **Compra/vendi: tutto il giorno (24 ore su 24).** (prima era 6:50-23:30) Di notte il bot non apre nuove operazioni, ma se ne ha una aperta
  stop loss e take profit continuano a funzionare; il messaggio "Mentre dormivi" arriva al primo controllo dopo le 6:50.
- **Previsioni: ogni 2 ore, giorno e notte.**
- Si cambiano in `config.json`: `trading_hours` e `forecast_every_hours`.

## Comandi su Telegram

Scrivi al bot (sempre soldi virtuali):

- `/compra tutte` divide il capitale libero in parti uguali su tutte le monete
- `/compra ZEC NEAR` divide il capitale libero tra le monete scritte
- `/compra ZEC` una sola moneta: investe la sua quota (capitale libero diviso i posti ancora vuoti)
- `/compra ZEC 20` investe 20 EUR su ZEC
- `/vendi ZEC` chiude ZEC, `/vendi tutte` chiude tutto
- `/stato` capitale, posizioni aperte e condizioni d'ingresso

Si possono tenere fino a 5 monete insieme (`max_positions` in `config.json`). Anche il bot, quando trova un segnale,
investe la sua quota (capitale libero diviso i posti ancora vuoti) invece di tutto il capitale.
- `/aiuto` elenco dei comandi

Altri comandi: `/storico`, `/grafico`, `/pagella`, `/avvisami ZEC 750`, `/avvisi`, `/imposta` (take profit,
stop loss, soglia movimento), `/pausa` e `/riprendi` (acquisti automatici), `/menu` (pulsanti).
Ancora: `/prezzo` (o `/prezzo ZEC`), `/perche` (perché il bot compra o no), `/mercato` (salite/scese di più in 24h),
`/backtest` (es. `/backtest 14 stop 5 take 10 leva 1 condizioni 2`), `/monete aggiungi SOL` / `/monete togli DOT`,
`/esporta` (file Excel), `/imposta trailing 3` (trailing stop; `0` lo spegne).
In automatico: avviso se una moneta si muove più del 5% in un'ora, mercato alle 8:00, riassunto della giornata
alle 23:30, resoconto della settimana la domenica sera.

Su GitHub il bot resta in ascolto (cron-job.org lo avvia, ogni giro dura ~10 minuti) e risponde in pochi secondi;
il prezzo è quello del momento in cui legge il comando. Risponde solo alla tua chat. Le tue operazioni sono segnate come "(tua)" nella dashboard.

## Previsioni teoriche (ogni 2 ore)

Solo didattiche: non guidano il bot e non sono consigli. Per ogni moneta, a 24 ore:

- **Forchetta 68% e 95%**: dove dovrebbe stare il prezzo, calcolata da quanto si è mosso negli ultimi 7 giorni.
- **Tendenza**: rialzo / ribasso / laterale, da medie mobili, slancio delle ultime 24h, RSI e MACD.
- **Pagella**: dopo 24 ore il bot confronta ogni previsione con il prezzo vero.

Test sul passato (210 previsioni): forchetta 68% presa il 71% delle volte, 95% presa il 94%: ben calibrate.
Tendenza giusta il 35%, quasi come tirare a caso (33%): prevedere la direzione è molto difficile.

## Notifiche su Telegram (facoltative)

Copia `.env.example` come `.env` e segui le istruzioni dentro. Senza `.env` il bot funziona lo stesso.

## File creati dal bot

- `stato.json`: portafoglio virtuale e storico operazioni.
- `dashboard.html`: la pagina con i risultati.
