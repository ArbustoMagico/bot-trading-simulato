"""Pagina web della dashboard (pensata per il telefono). Solo HTML e CSS, niente JavaScript."""
import html
import json
from datetime import datetime

import kraken
import previsioni


def esc(x):
    return html.escape(str(x))


def fmt_t(t):
    return datetime.fromtimestamp(t).strftime('%d/%m %H:%M')


def signed(x, dec=2):
    return f'{x:+.{dec}f}'.replace('-', '−')


def cls(x):
    return 'up' if x > 0 else 'down' if x < 0 else 'flat'


# ---------- grafici SVG ----------

def spark(values, w=120, h=36, trend=None):
    if not values or len(values) < 2:
        return ''
    lo, hi = min(values), max(values)
    rng = hi - lo or 1
    pts = [(i / (len(values) - 1) * w, h - 3 - (v - lo) / rng * (h - 6)) for i, v in enumerate(values)]
    line = ' '.join(f'{x:.1f},{y:.1f}' for x, y in pts)
    area = f'0,{h} {line} {w},{h}'
    c = cls(values[-1] - values[0] if trend is None else trend)
    return (f'<svg class="spark {c}" viewBox="0 0 {w} {h}" preserveAspectRatio="none" aria-hidden="true">'
            f'<polygon points="{area}" class="area"/><polyline points="{line}"/></svg>')


def equity_svg(points, start_capital):
    if len(points) < 2:
        return '<p class="muted small">Il grafico compare dopo qualche controllo.</p>'
    if len(points) > 400:  # al massimo ~400 punti: grafico leggero anche sul telefono
        step = len(points) / 400
        points = [points[int(i * step)] for i in range(400)] + [points[-1]]
    w, h, top, bottom, left = 640, 220, 14, 26, 4
    ts = [x[0] for x in points]
    vals = [v for x in points for v in x[1:3]] + [start_capital]
    lo, hi = min(vals), max(vals)
    pad = max((hi - lo) * 0.08, 0.3)
    lo, hi = lo - pad, hi + pad
    t0, t1 = ts[0], max(ts[-1], ts[0] + 1)

    def xy(t, v):
        return (left + (t - t0) / (t1 - t0) * (w - 2 * left), top + (hi - v) / (hi - lo) * (h - top - bottom))

    def line(idx):
        return ' '.join('%.1f,%.1f' % xy(x[0], x[idx]) for x in points)

    bot = line(1)
    x_end, y_end = xy(points[-1][0], points[-1][1])
    _, y_base = xy(t0, start_capital)
    area = f'{left:.1f},{y_base:.1f} {bot} {x_end:.1f},{y_base:.1f}'
    span = t1 - t0
    fmt = '%H:%M' if span <= 36 * 3600 else '%d/%m'
    labels = ''.join(
        f'<text x="{xy(t, lo)[0]:.0f}" y="{h - 6}" text-anchor="{a}" class="axis">'
        f'{datetime.fromtimestamp(t).strftime(fmt)}</text>'
        for t, a in ((t0, 'start'), (t0 + span / 2, 'middle'), (t1, 'end')))
    geo = json.dumps(dict(w=w, h=h, top=top, bottom=bottom, left=left, t0=t0, t1=t1, lo=lo, hi=hi))
    pts = json.dumps([[x[0], round(x[1], 2), round(x[2], 2)] for x in points], separators=(',', ':'))
    return (f'<div class="chart" data-geo=\'{geo}\' data-pts=\'{pts}\'>'
            f'<svg viewBox="0 0 {w} {h}" class="equity" role="img" aria-label="Andamento del capitale">'
            f'<line x1="0" x2="{w}" y1="{y_base:.1f}" y2="{y_base:.1f}" class="base"/>'
            f'<text x="{w - 4}" y="{y_base - 5:.1f}" text-anchor="end" class="axis">partenza {start_capital:.0f} EUR</text>'
            f'<polygon points="{area}" class="eq-area"/>'
            f'<polyline points="{line(2)}" class="eq-btc"/><polyline points="{bot}" class="eq-bot"/>'
            f'<circle cx="{x_end:.1f}" cy="{y_end:.1f}" r="4" class="eq-dot"/>{labels}'
            f'<g class="hover" style="display:none"><line class="hv-line" y1="{top}" y2="{h - bottom}"/>'
            f'<circle class="hv-btc" r="4"/><circle class="hv-bot" r="5"/></g></svg>'
            f'<div class="tip" hidden></div></div>')


def equity_tabs(s):
    pts = s['equity']
    now_t = pts[-1][0] if pts else 0
    ranges = [('r24', '24 ore', 86400), ('r7', '7 giorni', 7 * 86400), ('rall', 'Tutto', None)]
    inputs, tabs, panels = '', '', ''
    for i, (rid, label, sec) in enumerate(ranges):
        sel = [x for x in pts if sec is None or x[0] >= now_t - sec]
        inputs += f'<input type="radio" name="range" id="{rid}"{" checked" if i == 0 else ""}>'
        tabs += f'<label for="{rid}">{label}</label>'
        if len(sel) >= 2:
            d = sel[-1][1] - sel[0][1]
            dbtc = sel[-1][2] - sel[0][2]
            note = (f'<div class="small muted">Nel periodo: bot <b class="{cls(d)}">{signed(d)} EUR</b> · '
                    f'tenere BTC <b class="{cls(dbtc)}">{signed(dbtc)} EUR</b></div>')
        else:
            note = ''
        panels += f'<div class="panel p-{rid}">{equity_svg(sel, s["start_capital"])}{note}</div>'
    return f'{inputs}<div class="tabs" role="tablist">{tabs}</div>{panels}'


# ---------- pezzi della pagina ----------

def coin_card(asset, s, p, bot, extra):
    c = s.get('checks', {}).get(asset, {})
    hist = s.get('storia_prezzi', {}).get(asset)
    price = hist[-1][1] if hist else c.get('price')
    pos = bot.find_position(s, asset)
    if pos:
        price = pos['last_price']
    closes = c.get('spark') or []
    ch24 = (price / closes[-25] - 1) * 100 if price and len(closes) >= 25 else None
    head = (f'<div class="coin-head"><div><div class="coin-name">{esc(asset)}</div>'
            f'<div class="coin-price"><span class="js-price">{bot.fp(price) if price else "–"}</span> <span class="unit">EUR</span></div></div>'
            f'<div class="coin-right">{spark(closes, trend=ch24)}'
            + (f'<span class="badge {cls(ch24)}">{signed(ch24, 1)}% 24h</span>' if ch24 is not None else '')
            + '</div></div>')
    body = ''
    if pos:
        from strategy import exit_prices
        tp, _ = exit_prices(pos['entry'], p)
        sl = extra.stop_level(pos, p)
        gain = bot.position_value(pos, p) - pos['margin']
        frac = max(0.0, min(1.0, (price - sl) / (tp - sl))) if tp > sl else 0.5
        entry_frac = max(0.0, min(1.0, (pos['entry'] - sl) / (tp - sl))) if tp > sl else 0.5
        who = 'tua' if pos.get('manual') else 'del bot'
        body = (f'<div class="pos"><div class="pos-row"><span>Posizione {who} · {pos["margin"]:.2f} EUR '
                f'a {bot.fp(pos["entry"])}</span><b class="js-gain {cls(gain)}">{signed(gain)} EUR</b></div>'
                f'<div class="bar" aria-label="Prezzo tra stop loss e take profit">'
                f'<div class="bar-fill" style="width:{frac * 100:.1f}%"></div>'
                f'<div class="bar-entry" style="left:{entry_frac * 100:.1f}%"></div>'
                f'<div class="bar-now js-bar" style="left:{frac * 100:.1f}%"></div></div>'
                f'<div class="bar-labels"><span>stop {bot.fp(sl)}</span><span>take {bot.fp(tp)}</span></div></div>')
    if c:
        dots = ''.join(f'<span class="dot {"on" if c.get(k) else ""}" title="{t}"></span>'
                       for k, t in (('rsi_ok', 'RSI'), ('cross_ok', 'MACD'), ('vol_ok', 'Volume')))
        n = sum(bool(c.get(k)) for k in ('rsi_ok', 'cross_ok', 'vol_ok'))
        body += (f'<div class="conds">{dots}<span class="small muted">{n} su 3 condizioni d\'acquisto · '
                 f'RSI {(c.get("rsi") or 0):.0f} · volume x{(c.get("vol_ratio") or 0):.2f}</span></div>')
    return f'<article class="card coin" data-asset="{esc(asset)}">{head}{body}</article>'


def forecasts(s):
    fs = s.get('previsioni', [])
    if not fs:
        return '<p class="muted small">Le previsioni compaiono entro 2 ore.</p>'
    last_t = max(f['t'] for f in fs)
    fp = previsioni.fmt_price
    arrow = {'rialzo': '↗', 'ribasso': '↘', 'laterale': '→'}
    kind = {'rialzo': 'up', 'ribasso': 'down', 'laterale': 'flat'}
    rows = ''.join(
        f'<div class="fc"><span class="fc-coin">{esc(f["asset"])}</span>'
        f'<span class="fc-trend {kind[f["trend"]]}">{arrow[f["trend"]]} {f["trend"]} '
        f'<small>{abs(f["score"]) * 100:.0f}%</small></span>'
        f'<span class="fc-range">{fp(f["r68"][0])} – {fp(f["r68"][1])}</span></div>'
        for f in fs if f['t'] == last_t)
    card = previsioni.scorecard(fs)
    score = (f'<p class="small">Pagella su {card["n"]}: tendenza giusta <b>{card["trend"] * 100:.0f}%</b> '
             f'(a caso ~33%), forchetta 68% presa <b>{card["in68"] * 100:.0f}%</b>.</p>' if card else
             '<p class="small muted">Pagella: i primi voti arrivano 24 ore dopo la prima previsione.</p>')
    return (f'<p class="small muted">Fatte il {fmt_t(last_t)} · dove dovrebbe stare il prezzo tra 24 ore '
            f'(forchetta 68%) · teoriche, non guidano il bot</p>{rows}{score}')


def history(s, bot):
    trades = s['trades']
    if not trades:
        return '<p class="muted small">Ancora nessuna operazione chiusa.</p>'
    items = ''.join(
        f'<li><div><b>{esc(t["asset"])}</b> <span class="muted small">{"tua" if t.get("manual") else "bot"} · '
        f'{esc(t["why"])}</span><div class="small muted">{fmt_t(t["t_in"])} → {fmt_t(t["t_out"])} · '
        f'{bot.fp(t["entry"])} → {bot.fp(t["exit"])}</div></div>'
        f'<b class="{cls(t["pnl"])}">{signed(t["pnl"])}</b></li>'
        for t in reversed(trades[-30:]))
    return f'<ul class="trades">{items}</ul>'


CSS = """
:root{--bg:#f5f4f0;--card:#fff;--fg:#1b1b19;--muted:#6f6d66;--line:#e4e2dc;--soft:#efeee9;
--up:#16794a;--down:#c0352b;--bot:#3656d6;--btc:#b98200;--accent:#3656d6}
@media (prefers-color-scheme:dark){:root{--bg:#121211;--card:#1c1c1a;--fg:#ecebe6;--muted:#9b988f;--line:#2e2d2a;
--soft:#252522;--up:#45c486;--down:#ff6d61;--bot:#7d98ff;--btc:#e5b43a;--accent:#7d98ff}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;
-webkit-text-size-adjust:100%}
main{max-width:760px;margin:0 auto;padding:16px 16px 40px}
h1{font-size:17px;margin:0;font-weight:650}h2{font-size:14px;margin:0 0 10px;font-weight:650;
text-transform:uppercase;letter-spacing:.04em;color:var(--muted)}
section{margin-top:22px}
.top{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap}
.chips{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px}
.chip{font-size:12px;padding:3px 9px;border-radius:99px;background:var(--soft);color:var(--muted);white-space:nowrap}
.chip.sim{background:color-mix(in srgb,var(--btc) 18%,transparent);color:var(--fg)}
.chip.warn{background:color-mix(in srgb,var(--down) 16%,transparent);color:var(--down)}
.chip.ok{background:color-mix(in srgb,var(--up) 15%,transparent);color:var(--up)}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px}
.hero{margin-top:14px}
.hero-label{font-size:13px;color:var(--muted)}
.hero-value{font-size:38px;font-weight:700;letter-spacing:-.02em;line-height:1.1;font-variant-numeric:tabular-nums}
.hero-value .unit{font-size:18px;font-weight:600;color:var(--muted)}
.hero-delta{font-size:16px;font-weight:600;margin-top:2px;font-variant-numeric:tabular-nums}
.stats{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-top:14px}
.stat{background:var(--soft);border-radius:10px;padding:8px 10px}
.stat .k{font-size:12px;color:var(--muted)}.stat .v{font-weight:650;font-variant-numeric:tabular-nums}
.up{color:var(--up)}.down{color:var(--down)}.flat{color:var(--muted)}.muted{color:var(--muted)}.small{font-size:13px}
input[name=range]{position:absolute;opacity:0;pointer-events:none}
.tabs{display:flex;gap:4px;background:var(--soft);padding:3px;border-radius:10px;margin-bottom:10px}
.tabs label{flex:1;text-align:center;padding:6px 0;border-radius:8px;font-size:13px;cursor:pointer;color:var(--muted)}
.panel{display:none}
#r24:checked~.tabs label[for=r24],#r7:checked~.tabs label[for=r7],#rall:checked~.tabs label[for=rall]
{background:var(--card);color:var(--fg);font-weight:600;box-shadow:0 1px 2px rgba(0,0,0,.08)}
#r24:checked~.p-r24,#r7:checked~.p-r7,#rall:checked~.p-rall{display:block}
.legend{display:flex;gap:14px;font-size:12px;color:var(--muted);margin-bottom:6px}
.key{display:inline-block;width:14px;height:3px;border-radius:2px;vertical-align:middle;margin-right:5px}
svg.equity{width:100%;height:auto;display:block}
.eq-bot{fill:none;stroke:var(--bot);stroke-width:2.5;stroke-linejoin:round}
.eq-area{fill:var(--bot);opacity:.08}.eq-dot{fill:var(--bot)}
.eq-btc{fill:none;stroke:var(--btc);stroke-width:1.8;stroke-dasharray:5 4}
.base{stroke:var(--line);stroke-width:1}.axis{fill:var(--muted);font-size:12px}
.coins{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:10px}
.coin-head{display:flex;justify-content:space-between;align-items:center;gap:10px}
.coin-name{font-weight:700;font-size:16px}
.coin-price{font-size:20px;font-weight:650;font-variant-numeric:tabular-nums}
.coin-price .unit{font-size:12px;color:var(--muted);font-weight:500}
.coin-right{display:flex;flex-direction:column;align-items:flex-end;gap:4px}
svg.spark{width:110px;height:34px;display:block}
.spark polyline{fill:none;stroke-width:1.8;stroke:currentColor;vector-effect:non-scaling-stroke}
.spark .area{fill:currentColor;opacity:.1;stroke:none}
.badge{font-size:12px;font-weight:600;padding:1px 7px;border-radius:99px;background:var(--soft);font-variant-numeric:tabular-nums}
.pos{margin-top:12px;padding-top:10px;border-top:1px solid var(--line)}
.pos-row{display:flex;justify-content:space-between;gap:8px;font-size:13px}
.bar{position:relative;height:8px;border-radius:99px;margin:10px 0 4px;
background:linear-gradient(90deg,color-mix(in srgb,var(--down) 30%,transparent),var(--soft) 45%,var(--soft) 55%,color-mix(in srgb,var(--up) 30%,transparent))}
.bar-fill{display:none}
.bar-entry{position:absolute;top:-3px;width:2px;height:14px;background:var(--muted);border-radius:1px}
.bar-now{position:absolute;top:50%;width:14px;height:14px;margin:-7px 0 0 -7px;border-radius:50%;
background:var(--fg);border:3px solid var(--card)}
.bar-labels{display:flex;justify-content:space-between;font-size:12px;color:var(--muted);font-variant-numeric:tabular-nums}
.conds{display:flex;align-items:center;gap:5px;margin-top:10px;flex-wrap:wrap}
.dot{width:9px;height:9px;border-radius:50%;background:var(--line)}.dot.on{background:var(--up)}
.conds .small{margin-left:4px}
.fc{display:grid;grid-template-columns:56px 1fr auto;gap:8px;align-items:center;padding:8px 0;border-bottom:1px solid var(--line);font-size:14px}
.fc:last-of-type{border-bottom:0}.fc-coin{font-weight:650}
.fc-trend small{color:var(--muted)}.fc-range{font-variant-numeric:tabular-nums;color:var(--muted);font-size:13px}
.cmp{display:flex;justify-content:space-between;align-items:center;gap:10px;padding:8px 0;border-bottom:1px solid var(--line)}
.cmp:last-of-type{border-bottom:0}.cmp b{font-variant-numeric:tabular-nums}
.chart{position:relative;touch-action:pan-y;-webkit-user-select:none;user-select:none;cursor:crosshair}
.hv-line{stroke:var(--muted);stroke-width:1;stroke-dasharray:3 3}
.hv-bot{fill:var(--bot);stroke:var(--card);stroke-width:2}.hv-btc{fill:var(--btc);stroke:var(--card);stroke-width:2}
.tip{position:absolute;top:0;pointer-events:none;background:var(--card);border:1px solid var(--line);border-radius:10px;
padding:6px 9px;font-size:12px;line-height:1.4;box-shadow:0 4px 14px rgba(0,0,0,.12);white-space:nowrap;font-variant-numeric:tabular-nums}
.tip b{font-size:13px}.tip .k{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:5px}
.coin{cursor:pointer;transition:border-color .15s}.coin:hover{border-color:var(--muted)}
.modal{position:fixed;inset:0;background:rgba(0,0,0,.45);display:flex;align-items:flex-end;justify-content:center;z-index:10}
.modal[hidden]{display:none}
.sheet{background:var(--card);width:100%;max-width:760px;max-height:92vh;overflow:auto;border-radius:18px 18px 0 0;padding:16px 16px 24px}
@media (min-width:700px){.modal{align-items:center}.sheet{border-radius:18px}}
.m-head{display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:12px}
#cm-close{border:0;background:var(--soft);color:var(--fg);width:36px;height:36px;border-radius:50%;font-size:16px;cursor:pointer}
.m-tabs button{flex:1;border:0;background:none;padding:6px 0;border-radius:8px;font:inherit;font-size:13px;color:var(--muted);cursor:pointer}
.m-tabs button.on{background:var(--card);color:var(--fg);font-weight:600;box-shadow:0 1px 2px rgba(0,0,0,.08)}
.m-line{fill:none;stroke-width:2.2;stroke-linejoin:round;stroke:currentColor}.m-area{fill:currentColor;opacity:.08;stroke:none}
.lvl{stroke-width:1;stroke-dasharray:4 4;stroke:currentColor;opacity:.7}.lvl-t{fill:currentColor}
.hv-dot{fill:var(--fg);stroke:var(--card);stroke-width:2}
#cm-stats{margin-top:12px}
.trades{list-style:none;margin:0;padding:0}
.trades li{display:flex;justify-content:space-between;align-items:center;gap:10px;padding:9px 0;border-bottom:1px solid var(--line)}
.trades li:last-child{border-bottom:0}
.trades b{font-variant-numeric:tabular-nums}
dl.settings{display:grid;grid-template-columns:1fr auto;gap:6px 12px;margin:0;font-size:14px}
dl.settings dt{color:var(--muted)}dl.settings dd{margin:0;font-weight:600;text-align:right}
footer{margin-top:24px;font-size:12px;color:var(--muted);text-align:center}
@media (max-width:420px){.hero-value{font-size:34px}.stats{grid-template-columns:repeat(3,1fr)}.stat{padding:7px 8px}}
"""


def comparison(s, p, bot, extra):
    sh = s.get('ombre', {})
    if not sh:
        return ''
    first = next(iter(sh.values()))
    t0 = first['start']
    eq_pts = [x for x in s['equity'] if x[0] >= t0]
    rows = []
    if eq_pts:
        mine0, btc0 = eq_pts[0][1], eq_pts[0][2]
        mine = bot.equity(s, p)
        rows.append(('Il tuo portafoglio', (mine / mine0 - 1) * 100 if mine0 else 0, 'le tue scelte + il bot'))
        rows.append(('Tenere Bitcoin', (eq_pts[-1][2] / btc0 - 1) * 100 if btc0 else 0, 'compri e non tocchi'))
    for key, x in sh.items():
        e = bot.equity(x, extra.shadow_params(p, key))
        rows.append((extra.SHADOWS[key][0], (e / x['start_capital'] - 1) * 100,
                     f'{len(x["trades"])} operazioni, {len(x["positions"])} aperte'))
    best = max(r[1] for r in rows)
    items = ''.join(
        f'<div class="cmp"><div><b>{esc(n)}</b><div class="small muted">{esc(d)}</div></div>'
        f'<b class="{cls(v)}">{signed(v, 1)}%{" ★" if v == best and len(rows) > 1 else ""}</b></div>' for n, v, d in rows)
    return (f'<section><h2>Confronto</h2><div class="card">{items}'
            f'<p class="small muted" style="margin:8px 0 0">Dal {fmt_t(t0)}. I portafogli ombra seguono solo i segnali '
            f'automatici del bot, con le stesse soglie: servono a capire se la strategia funziona da sola.</p></div></section>')


def live_js(s, p, assets, extra):
    """Il telefono chiede i prezzi a Kraken ogni 15 secondi e ricalcola guadagni e capitale.
    Le operazioni (compra/vendi) restano quelle dell'ultimo giro del bot."""
    from strategy import exit_prices
    data = {
        'lev': p['leverage'], 'capital': s['capital'], 'start': s['start_capital'],
        'pairs': {a: kraken.PAIRS[a] for a in assets if a in kraken.PAIRS},
        'pos': [dict(asset=x['asset'], margin=x['margin'], entry=x['entry'],
                     tp=exit_prices(x['entry'], p)[0], sl=extra.stop_level(x, p)) for x in s['positions']],
    }
    return '''
const D = %s;
const fp = x => x < 1 ? x.toFixed(4) : x.toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2});
const sg = x => (x >= 0 ? '+' : '\u2212') + Math.abs(x).toFixed(2);
const cl = x => x > 0 ? 'up' : x < 0 ? 'down' : 'flat';
async function price(pair) {
  const r = await fetch('https://api.kraken.com/0/public/Ticker?pair=' + pair, {cache: 'no-store'});
  const j = await r.json();
  return parseFloat(Object.values(j.result)[0].c[0]);
}
async function tick() {
  const prices = {};
  await Promise.all(Object.entries(D.pairs).map(async ([a, pair]) => {
    try { prices[a] = await price(pair); } catch (e) {}
  }));
  if (!Object.keys(prices).length) return;
  let eq = D.capital;
  for (const card of document.querySelectorAll('.coin')) {
    const a = card.dataset.asset, pr = prices[a];
    if (pr === undefined) continue;
    card.querySelector('.js-price').textContent = fp(pr);
    const pos = D.pos.find(x => x.asset === a);
    if (!pos) continue;
    const val = Math.max(pos.margin * (1 + D.lev * (pr / pos.entry - 1)), 0);
    const g = card.querySelector('.js-gain');
    g.textContent = sg(val - pos.margin) + ' EUR';
    g.className = 'js-gain ' + cl(val - pos.margin);
    const f = Math.min(1, Math.max(0, (pr - pos.sl) / (pos.tp - pos.sl)));
    card.querySelector('.js-bar').style.left = (f * 100).toFixed(1) + '%%';
  }
  for (const pos of D.pos) {
    const pr = prices[pos.asset];
    eq += pr === undefined ? pos.margin : Math.max(pos.margin * (1 + D.lev * (pr / pos.entry - 1)), 0);
  }
  const d = eq - D.start;
  document.getElementById('js-eq').textContent = eq.toFixed(2);
  const de = document.getElementById('js-delta');
  de.textContent = sg(d) + ' EUR (' + (d >= 0 ? '+' : '\u2212') + Math.abs(d / D.start * 100).toFixed(1) + '%%) dall’inizio';
  de.className = 'hero-delta ' + cl(d);
  document.getElementById('js-live').textContent =
    '\u25CF Prezzi in diretta da Kraken \u00B7 ' + new Date().toLocaleTimeString('it-IT');
}
tick();
setInterval(tick, 15000);

// grafico: dito o mouse sopra = data, ora e valori
const DAYS = ['dom', 'lun', 'mar', 'mer', 'gio', 'ven', 'sab'];
for (const ch of document.querySelectorAll('.chart[data-geo]')) {
  const g = JSON.parse(ch.dataset.geo), pts = JSON.parse(ch.dataset.pts);
  const svg = ch.querySelector('svg'), hv = ch.querySelector('.hover'), tip = ch.querySelector('.tip');
  const X = t => g.left + (t - g.t0) / (g.t1 - g.t0) * (g.w - 2 * g.left);
  const Y = v => g.top + (g.hi - v) / (g.hi - g.lo) * (g.h - g.top - g.bottom);
  const show = ev => {
    const r = svg.getBoundingClientRect();
    const vx = (ev.clientX - r.left) / r.width * g.w;
    const tt = g.t0 + (vx - g.left) / (g.w - 2 * g.left) * (g.t1 - g.t0);
    let best = pts[0];
    for (const p of pts) if (Math.abs(p[0] - tt) < Math.abs(best[0] - tt)) best = p;
    const x = X(best[0]);
    hv.style.display = '';
    hv.querySelector('.hv-line').setAttribute('x1', x); hv.querySelector('.hv-line').setAttribute('x2', x);
    const b = hv.querySelector('.hv-bot'); b.setAttribute('cx', x); b.setAttribute('cy', Y(best[1]));
    const c = hv.querySelector('.hv-btc'); c.setAttribute('cx', x); c.setAttribute('cy', Y(best[2]));
    const d = new Date(best[0] * 1000);
    const when = DAYS[d.getDay()] + ' ' + d.toLocaleDateString('it-IT', {day: '2-digit', month: '2-digit'}) +
                 ' ' + d.toLocaleTimeString('it-IT', {hour: '2-digit', minute: '2-digit'});
    const diff = best[1] - D.start;
    tip.innerHTML = '<div class="muted">' + when + '</div>' +
      '<div><span class="k" style="background:var(--bot)"></span><b>' + best[1].toFixed(2) + ' EUR</b> <span class="' +
      cl(diff) + '">' + sg(diff) + '</span></div>' +
      '<div class="muted"><span class="k" style="background:var(--btc)"></span>Bitcoin ' + best[2].toFixed(2) + ' EUR</div>';
    tip.hidden = false;
    const px = x / g.w * r.width, tw = tip.offsetWidth;
    const side = px > r.width / 2 ? px - tw - 12 : px + 12;   // di lato alla linea, cosi' il punto resta visibile
    tip.style.left = Math.min(Math.max(side, 0), r.width - tw) + 'px';
    tip.style.top = '0px';
  };
  const hide = () => { hv.style.display = 'none'; tip.hidden = true; };
  ch.addEventListener('pointermove', show);
  ch.addEventListener('pointerdown', show);
  ch.addEventListener('pointerleave', hide);
  ch.addEventListener('pointercancel', hide);
}
''' % json.dumps(data)


MODAL_JS = r'''
// ---------- grafico grande di una moneta (tocca la scheda) ----------
const M = {asset: null, cs: {}, hours: 24};
const modal = document.getElementById('cm');
function closeCoin() { modal.hidden = true; document.body.style.overflow = ''; }
async function openCoin(a) {
  M.asset = a; M.cs = {}; M.hours = 24;
  modal.hidden = false; document.body.style.overflow = 'hidden';
  document.getElementById('cm-name').textContent = a;
  document.getElementById('cm-price').textContent = '';
  document.getElementById('cm-chart').innerHTML = '<p class="muted small">Carico i dati da Kraken...</p>';
  document.getElementById('cm-stats').innerHTML = '';
  for (const b of document.querySelectorAll('.m-tabs button')) b.classList.toggle('on', +b.dataset.h === 24);
  await loadCandles(a, 15);
  drawCoin();
}
async function loadCandles(a, interval) {   // 15 minuti per 24 ore e 7 giorni, 1 ora per 30 giorni
  if (M.cs[interval]) return;
  try {
    const r = await fetch('https://api.kraken.com/0/public/OHLC?interval=' + interval + '&pair=' + D.pairs[a], {cache: 'no-store'});
    const j = await r.json();
    const rows = Object.entries(j.result).find(([k]) => k !== 'last')[1];
    const cs = rows.map(x => [x[0], parseFloat(x[2]), parseFloat(x[3]), parseFloat(x[4])]);  // t, max, min, chiusura
    try { cs[cs.length - 1][3] = await price(D.pairs[a]); } catch (e) {}
    if (M.asset === a) M.cs[interval] = cs;
  } catch (e) {
    document.getElementById('cm-chart').innerHTML = '<p class="muted small">Non riesco a leggere i dati da Kraken. Riprova tra poco.</p>';
  }
}
function drawCoin() {
  const interval = M.hours <= 168 ? 15 : 60;
  const all = M.cs[interval];
  if (!all || !all.length) return;
  const sel = all.slice(-(M.hours * 60 / interval) - 1);
  const pos = D.pos.find(x => x.asset === M.asset);
  const last = sel[sel.length - 1][3], first = sel[0][3];
  document.getElementById('cm-price').innerHTML = fp(last) + ' EUR <span class="' + cl(last - first) + '">' +
    (last >= first ? '+' : '−') + Math.abs((last / first - 1) * 100).toFixed(2) + '%</span>';
  const w = 640, h = 260, top = 16, bottom = 26, left = 4, right = 4;
  let lo = Math.min(...sel.map(c => c[3])), hi = Math.max(...sel.map(c => c[3]));
  if (pos) { lo = Math.min(lo, pos.sl, pos.entry); hi = Math.max(hi, pos.tp, pos.entry); }
  const pad = (hi - lo) * 0.06 || hi * 0.01; lo -= pad; hi += pad;
  const t0 = sel[0][0], t1 = sel[sel.length - 1][0];
  const X = t => left + (t - t0) / (t1 - t0 || 1) * (w - left - right);
  const Y = v => top + (hi - v) / (hi - lo) * (h - top - bottom);
  const line = sel.map(c => X(c[0]).toFixed(1) + ',' + Y(c[3]).toFixed(1)).join(' ');
  const kind = cl(last - first);
  let lines = '';
  if (pos) {
    for (const [v, k, label, side] of [[pos.tp, 'up', 'take', 'end'], [pos.entry, 'flat', 'acquisto', 'start'],
                                       [pos.sl, 'down', 'stop', 'end']]) {
      const tx = side === 'end' ? w - 4 : 4;   // "acquisto" a sinistra: non si sovrappone a take e stop
      lines += '<line class="lvl ' + k + '" x1="0" x2="' + w + '" y1="' + Y(v).toFixed(1) + '" y2="' + Y(v).toFixed(1) + '"/>' +
               '<text class="axis lvl-t ' + k + '" x="' + tx + '" y="' + (Y(v) - 4).toFixed(1) + '" text-anchor="' + side + '">' +
               label + ' ' + fp(v) + '</text>';
    }
  }
  const fmt = t => {
    const d = new Date(t * 1000);
    return M.hours <= 24 ? d.toLocaleTimeString('it-IT', {hour: '2-digit', minute: '2-digit'})
                         : d.toLocaleDateString('it-IT', {day: '2-digit', month: '2-digit'});
  };
  const labels = [[t0, 'start'], [(t0 + t1) / 2, 'middle'], [t1, 'end']].map(([t, a]) =>
    '<text class="axis" x="' + X(t).toFixed(0) + '" y="' + (h - 6) + '" text-anchor="' + a + '">' + fmt(t) + '</text>').join('');
  document.getElementById('cm-chart').innerHTML =
    '<svg viewBox="0 0 ' + w + ' ' + h + '" class="equity">' + lines +
    '<polygon class="m-area ' + kind + '" points="' + X(t0).toFixed(1) + ',' + (h - bottom) + ' ' + line + ' ' + X(t1).toFixed(1) + ',' + (h - bottom) + '"/>' +
    '<polyline class="m-line ' + kind + '" points="' + line + '"/>' + labels +
    '<g class="hover" style="display:none"><line class="hv-line" y1="' + top + '" y2="' + (h - bottom) + '"/><circle class="hv-dot" r="5"/></g></svg>' +
    '<div class="tip" hidden></div>';
  const box = document.getElementById('cm-chart');
  const svg = box.querySelector('svg'), hv = box.querySelector('.hover'), tip = box.querySelector('.tip');
  const show = ev => {
    const r = svg.getBoundingClientRect();
    const vx = (ev.clientX - r.left) / r.width * w;
    const tt = t0 + (vx - left) / (w - left - right) * (t1 - t0);
    let best = sel[0];
    for (const c of sel) if (Math.abs(c[0] - tt) < Math.abs(best[0] - tt)) best = c;
    const x = X(best[0]);
    hv.style.display = '';
    hv.querySelector('.hv-line').setAttribute('x1', x); hv.querySelector('.hv-line').setAttribute('x2', x);
    const dot = hv.querySelector('.hv-dot'); dot.setAttribute('cx', x); dot.setAttribute('cy', Y(best[3]));
    const d = new Date(best[0] * 1000);
    const ch = (best[3] / first - 1) * 100;
    let html = '<div class="muted">' + DAYS[d.getDay()] + ' ' + d.toLocaleDateString('it-IT', {day: '2-digit', month: '2-digit'}) +
      ' ' + d.toLocaleTimeString('it-IT', {hour: '2-digit', minute: '2-digit'}) + '</div><div><b>' + fp(best[3]) + ' EUR</b> <span class="' +
      cl(ch) + '">' + (ch >= 0 ? '+' : '−') + Math.abs(ch).toFixed(2) + '%</span></div>' +
      '<div class="muted">max ' + fp(best[1]) + ' · min ' + fp(best[2]) + '</div>';
    if (pos) {
      const g = Math.max(pos.margin * (1 + D.lev * (best[3] / pos.entry - 1)), 0) - pos.margin;
      html += '<div class="muted">la tua posizione: <span class="' + cl(g) + '">' + sg(g) + ' EUR</span></div>';
    }
    tip.innerHTML = html; tip.hidden = false;
    const px = x / w * r.width, tw = tip.offsetWidth;
    tip.style.left = Math.min(Math.max(px > r.width / 2 ? px - tw - 12 : px + 12, 0), r.width - tw) + 'px';
    tip.style.top = '0px';
  };
  const hide = () => { hv.style.display = 'none'; tip.hidden = true; };
  box.onpointermove = show; box.onpointerdown = show; box.onpointerleave = hide; box.onpointercancel = hide;
  const hiP = Math.max(...sel.map(c => c[1])), loP = Math.min(...sel.map(c => c[2]));
  let st = '<dt>Variazione</dt><dd class="' + cl(last - first) + '">' + (last >= first ? '+' : '−') +
    Math.abs((last / first - 1) * 100).toFixed(2) + '%</dd><dt>Massimo</dt><dd>' + fp(hiP) + '</dd><dt>Minimo</dt><dd>' + fp(loP) + '</dd>';
  if (pos) {
    const g = Math.max(pos.margin * (1 + D.lev * (last / pos.entry - 1)), 0) - pos.margin;
    st += '<dt>Investiti</dt><dd>' + pos.margin.toFixed(2) + ' EUR</dd><dt>Prezzo d’acquisto</dt><dd>' + fp(pos.entry) + '</dd>' +
          '<dt>Guadagno ora</dt><dd class="' + cl(g) + '">' + sg(g) + ' EUR</dd>' +
          '<dt>Al take profit</dt><dd class="up">+' + ((pos.tp / last - 1) * 100).toFixed(2) + '% (' + fp(pos.tp) + ')</dd>' +
          '<dt>Allo stop loss</dt><dd class="down">−' + ((1 - pos.sl / last) * 100).toFixed(2) + '% (' + fp(pos.sl) + ')</dd>';
  }
  document.getElementById('cm-stats').innerHTML = '<dl class="settings">' + st + '</dl>';
}
for (const card of document.querySelectorAll('.coin')) card.addEventListener('click', () => openCoin(card.dataset.asset));
for (const b of document.querySelectorAll('.m-tabs button')) b.addEventListener('click', async () => {
  M.hours = +b.dataset.h;
  for (const x of document.querySelectorAll('.m-tabs button')) x.classList.toggle('on', x === b);
  await loadCandles(M.asset, M.hours <= 168 ? 15 : 60);
  drawCoin();
});
document.getElementById('cm-close').addEventListener('click', closeCoin);
modal.addEventListener('click', e => { if (e.target === modal) closeCoin(); });
document.addEventListener('keydown', e => { if (e.key === 'Escape') closeCoin(); });
'''


def render(s, p, bot, extra):
    eq = bot.equity(s, p)
    start = s['start_capital']
    delta = eq - start
    btc = s['equity'][-1][2] if s['equity'] else start
    invested = sum(x['margin'] for x in s['positions'])
    trades = s['trades']
    wins = sum(t['pnl'] > 0 for t in trades)
    chips = ['<span class="chip sim">Simulazione · soldi virtuali</span>']
    chips.append('<span class="chip warn">In pausa: non compra da solo</span>' if s.get('pausa') else
                 '<span class="chip ok">Attivo</span>')
    if not bot.trading_time(p):
        chips.append(f'<span class="chip">Notte: compra dalle {p["trading_hours"][0]}</span>')
    chips.append(f'<span class="chip">Operazioni aggiornate {datetime.now():%d/%m %H:%M}</span>')
    assets = list(p['assets']) + [x['asset'] for x in s['positions'] if x['asset'] not in p['assets']]
    held = [a for a in assets if bot.find_position(s, a)]
    order = held + [a for a in assets if a not in held]
    cards = ''.join(coin_card(a, s, p, bot, extra) for a in order)
    tr = p.get('trailing_stop', 0)
    alerts = s.get('avvisi', [])
    alerts_html = ''.join(f'<dt>Avviso {esc(a["asset"])}</dt><dd>{"sopra" if a["up"] else "sotto"} '
                          f'{bot.fp(a["price"])}</dd>' for a in alerts)
    return f"""<!doctype html><html lang="it"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="refresh" content="120">
<meta name="theme-color" content="#3656d6"><title>Bot simulato</title><style>{CSS}</style></head><body><main>
<div class="top"><h1>Bot di trading simulato</h1></div>
<div class="chips">{''.join(chips)}</div>

<div class="card hero">
<div class="hero-label">Capitale virtuale</div>
<div class="hero-value"><span id="js-eq">{eq:.2f}</span> <span class="unit">EUR</span></div>
<div id="js-delta" class="hero-delta {cls(delta)}">{signed(delta)} EUR ({signed(delta / start * 100, 1)}%) dall'inizio</div>
<div class="small muted" id="js-live">Prezzi dell'ultimo controllo del bot</div>
<div class="stats">
<div class="stat"><div class="k">Libero</div><div class="v">{s['capital']:.2f}</div></div>
<div class="stat"><div class="k">Investito</div><div class="v">{invested:.2f}</div></div>
<div class="stat"><div class="k">Con BTC</div><div class="v {cls(btc - start)}">{btc:.2f}</div></div>
</div>
<p class="small muted" style="margin:10px 0 0">Operazioni chiuse: {len(trades)} · vincenti {wins} · perdenti {len(trades) - wins}
· partito il {fmt_t(s['start'])} con {start:.0f} EUR</p>
</div>

<section><h2>Andamento</h2><div class="card">
<div class="legend"><span><span class="key" style="background:var(--bot)"></span>bot</span>
<span><span class="key" style="background:var(--btc)"></span>se avessi tenuto Bitcoin</span></div>
{equity_tabs(s)}</div></section>

<section><h2>Monete</h2><div class="coins">{cards}</div>
<p class="small muted">Mini-grafico: ultime 48 ore. Barra: dove si trova il prezzo tra stop loss e take profit
(il trattino è il prezzo d'acquisto). Pallini verdi: condizioni d'acquisto vere (ne servono {p['min_conditions']}).
<b>Tocca una moneta per il grafico grande.</b></p></section>

{comparison(s, p, bot, extra)}

<section><h2>Previsioni a 24 ore</h2><div class="card">{forecasts(s)}</div></section>

<section><h2>Operazioni chiuse</h2><div class="card">{history(s, bot)}</div></section>

<section><h2>Impostazioni</h2><div class="card"><dl class="settings">
<dt>Take profit</dt><dd>+{p['take_profit'] * 100:g}%</dd>
<dt>Stop loss</dt><dd>−{p['stop_loss'] * 100:g}%</dd>
<dt>Trailing stop</dt><dd>{f"{tr * 100:g}%" if tr else "spento"}</dd>
<dt>Leva</dt><dd>{p['leverage']}x</dd>
<dt>Orario acquisti</dt><dd>{p['trading_hours'][0]}–{p['trading_hours'][1]}</dd>
<dt>Avviso movimento forte</dt><dd>{p.get('movimento_forte', 0.05) * 100:g}% in 1 ora</dd>
{alerts_html}</dl>
<p class="small muted" style="margin:10px 0 0">Percentuali sul capitale investito. Si cambiano da Telegram con /imposta.</p></div></section>

<footer>Prezzi reali di Kraken, operazioni simulate. Nessun ordine vero. La pagina si aggiorna da sola.</footer>
<div id="cm" class="modal" hidden><div class="sheet" role="dialog" aria-modal="true">
<div class="m-head"><div><div class="coin-name" id="cm-name"></div><div class="coin-price" id="cm-price"></div></div>
<button id="cm-close" aria-label="Chiudi">✕</button></div>
<div class="tabs m-tabs"><button data-h="24" class="on">24 ore</button><button data-h="168">7 giorni</button><button data-h="720">30 giorni</button></div>
<div class="chart" id="cm-chart"></div><div id="cm-stats"></div>
<p class="small muted" style="margin:8px 0 0">Prezzi reali da Kraken (ogni 15 minuti; ogni ora per 30 giorni). Dito o mouse sul grafico per vedere i valori.</p>
</div></div>
</main><script>{live_js(s, p, assets, extra)}{MODAL_JS}</script></body></html>"""
