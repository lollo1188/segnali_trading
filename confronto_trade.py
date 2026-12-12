"""
CONFRONTO TRA I TUOI TRADE E I SEGNALI DEL BOT

Uso:  python3 confronto_trade.py estratto.csv [--conto estratto_conto.csv] [--tutti]
                                    [--csv confronto.csv] [--grafico confronto.png]
      --conto: l'estratto conto del conto trading (trading-account-statement_*.csv): aggiunge
      orari, tipo d'ordine di uscita (manuale, stop, limite) e commissioni di trading, e
      abbina i trade ai segnali anche per orario
      --csv: salva anche una riga per segnale e per trade fuori dai segnali, in CSV
      (separatore ";" e virgola decimale, si apre direttamente in Excel)
      --grafico: salva un PNG con il P&L cumulato per gruppo di trade e, per i segnali
      presi, R reale contro R teorico (serve matplotlib: requirements-dev.txt)
      (l'estratto è la "dichiarazione P&L" di Revolut in CSV: trading-pnl-statement_*.csv)

Per ogni segnale del periodo dice:
 - se l'hai preso (trade sullo stesso strumento, stessa direzione, stesso giorno);
 - a che prezzo sei entrato rispetto al segnale (solo indici e azioni: l'oro del bot è
   il future COMEX, su Revolut è spot, i prezzi non sono confrontabili);
 - il risultato reale in R (rischio = distanza ingresso-stop del segnale) e quello
   teorico se avessi lasciato lavorare stop e target del segnale;
e alla fine riassume i trade fuori dai segnali.

⚠️ Limiti:
 - I segnali sono RICALCOLATI con le regole del backtest (backtest.py, identici al bot:
   vedi verifica_backtest.py), non letti dal registro su Railway. Con i dati di Yahoo le
   strategie da 15 minuti coprono solo gli ultimi ~60 giorni: i trade precedenti sono
   "fuori copertura", non "fuori segnali".
 - L'estratto ha solo le date, non gli orari: con più segnali nello stesso giorno e
   direzione l'abbinamento usa il prezzo (indici/azioni) o l'ordine (oro).
 - Il risultato reale usa i prezzi eseguiti (spread già dentro), senza commissioni
   notturne; quello teorico toglie spread e commissioni stimati (strategie_config.COSTI).
 - Le strategie in "ombra" (ORB CAT, ORB AVGO, Ritracciamento Nasdaq) non mandano
   messaggi: compaiono per completezza, segnate con (ombra).
"""
import csv
import sys
from collections import defaultdict
from datetime import date, timedelta

import pandas as pd

# Strategia → (simbolo Revolut, durata candela, costo, ombra)
SIMBOLI = {
    "orb_sp500": "SPX500:CFD", "kumo_nasdaq": "NDQ100:CFD", "pullback_sp500": "SPX500:CFD",
    "pullback_nasdaq": "NDQ100:CFD", "pullback_avgo": "AVGO:CFD",
    "vwap_gold": "XAU:CFD", "london_sweep": "XAU:CFD", "kumo_gold_4h": "XAU:CFD",
    "orb_cat": "CAT:CFD", "orb_avgo": "AVGO:CFD",
}
OMBRA = {"orb_cat", "orb_avgo", "pullback_nasdaq"}
ORO = {"XAU:CFD"}          # prezzi del bot (future) non confrontabili con Revolut (spot)
BASE_ORO_MAX = 45.0       # differenza massima plausibile future − spot, in $
ATTESA_MAX = {"kumo_gold_4h": pd.Timedelta(hours=24), "kumo_nasdaq": pd.Timedelta(hours=24),
              "pullback_sp500": pd.Timedelta(hours=24), "pullback_nasdaq": pd.Timedelta(hours=24),
              "pullback_avgo": pd.Timedelta(hours=24)}
ATTESA_PREDEFINITA = pd.Timedelta(hours=2)   # intraday: ingresso entro 2 ore dal segnale
GIORNI_TOLLERANZA = {"kumo_gold_4h": 1, "kumo_nasdaq": 1}   # swing: ingresso anche il giorno dopo


# ── Estratto Revolut ──────────────────────────────────────────────────────────
def _num(x):
    return float(x.replace(",", "")) if x not in ("", None) else 0.0


def leggi_estratto(percorso):
    """(trade chiusi, commissioni) dalla dichiarazione P&L di Revolut in CSV."""
    trade, commissioni, sezione, intestazione = [], [], None, None
    with open(percorso, newline="", encoding="utf-8-sig") as f:
        for riga in csv.reader(f):
            if not riga or not any(c.strip() for c in riga):
                continue
            primo = riga[0].strip()
            if primo in ("Close trades", "Other income & fees"):
                sezione, intestazione = primo, None
                continue
            if intestazione is None:
                intestazione = [c.strip() for c in riga]
                continue
            r = dict(zip(intestazione, (c.strip() for c in riga)))
            if sezione == "Close trades" and r.get("Symbol"):
                trade.append({
                    "aperto": date.fromisoformat(r["Date opened"][:10]),
                    "chiuso": date.fromisoformat(r["Date closed"][:10]),
                    "simbolo": r["Symbol"],
                    "nome": r.get("Security name", "").replace("&amp;", "&"),
                    "direzione": 1 if r["Direction"].lower().startswith("buy") else -1,
                    "quantita": _num(r["Quantity"]),
                    "apertura": _num(r["Open price"]),
                    "chiusura": _num(r["Close price"]),
                    "pnl": _num(r["Gross PnL"]),
                    "valuta": r.get("Currency", ""),
                })
            elif sezione == "Other income & fees" and r.get("Date"):
                commissioni.append({"data": date.fromisoformat(r["Date"][:10]),
                                    "descrizione": r.get("Description", ""),
                                    "simbolo": r.get("Symbol", ""), "importo": _num(r.get("Amount", "0"))})
    return trade, commissioni


# ── Estratto conto Revolut: orari, tipo d'ordine e commissioni ────────────────
TIPI_ORDINE = {"Trade - Market": "manuale", "Trade - Stop": "stop", "Trade - Limit": "limite"}


def _importo(x):
    """'USD 7,091.68' → 7091.68; '-' o vuoto → None."""
    x = (x or "").replace("$", "").replace(",", "").split()
    return float(x[-1]) if x and x[-1] != "-" else None


def leggi_conto(percorso):
    """(esecuzioni, commissioni di trading) dall'estratto conto del conto trading Revolut
    (trading-account-statement_*.csv). Orari in ora italiana."""
    esecuzioni, commissioni = [], []
    with open(percorso, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            tipo = r.get("Type", "")
            quando = pd.Timestamp(r["Date"]).tz_convert("Europe/Rome")
            if tipo in TIPI_ORDINE:
                esecuzioni.append({"quando": quando, "simbolo": r["Symbol"], "ordine": TIPI_ORDINE[tipo],
                                   "lato": 1 if r["Side"].lower() == "buy" else -1,
                                   "quantita": _importo(r["Quantity"]), "prezzo": _importo(r["Price"])})
            elif tipo == "Trading fee":
                commissioni.append({"quando": quando, "simbolo": r["Symbol"], "importo": _importo(r["Value"])})
    return esecuzioni, commissioni


def _trova(esecuzioni, usate, simbolo, lato, quantita, prezzo, giorno):
    """L'esecuzione con simbolo, lato, quantità e prezzo uguali (l'estratto conto arrotonda
    ai centesimi): prima lo stesso giorno (UTC),
    poi il giorno prima o dopo (per sicurezza sul fuso delle date dell'estratto P&L)."""
    for scarto in (0, 1):
        for i, e in enumerate(esecuzioni):
            if (i not in usate and e["simbolo"] == simbolo and e["lato"] == lato
                    and abs((e["giorno"] - giorno).days) == scarto
                    and e["quantita"] is not None and abs(e["quantita"] - quantita) < 1e-6
                    and e["prezzo"] is not None and abs(e["prezzo"] - prezzo) <= 0.0051 + 1e-6 * prezzo):
                usate.add(i)
                return e
    return None


def completa_con_conto(trade, esecuzioni, commissioni):
    """Aggiunge ai trade dell'estratto P&L: ora d'ingresso e d'uscita, tipo d'ordine di
    ingresso e uscita (manuale = a mercato, stop = stop loss, limite = take profit o
    ordine limite) e commissioni di trading. Restituisce quanti trade ha completato.
    Le date dell'estratto P&L sono in UTC, come quelle dell'estratto conto."""
    usate, fatti = set(), 0
    per_ora = defaultdict(float)
    for c in commissioni:
        per_ora[(c["simbolo"], c["quando"])] += c["importo"] or 0.0
    sotto = [dict(e, giorno=e["quando"].tz_convert("UTC").date()) for e in esecuzioni]
    contate = set()             # commissioni già assegnate (un'esecuzione può aprire più trade)

    def commissione(simbolo, quando):
        if (simbolo, quando) in contate:
            return 0.0
        contate.add((simbolo, quando))
        return per_ora.get((simbolo, quando), 0.0)

    for t in trade:
        chiude = _trova(sotto, usate, t["simbolo"], -t["direzione"], t["quantita"], t["chiusura"], t["chiuso"])
        if chiude is None:
            continue
        apre = _trova(sotto, usate, t["simbolo"], t["direzione"], t["quantita"], t["apertura"], t["aperto"])
        if apre is None:
            # Posizione aperta in un colpo e chiusa a pezzi, o mediata con più ingressi
            # (prezzo medio): l'ultima esecuzione d'ingresso dello stesso giorno, prima
            # della chiusura, a un prezzo entro l'1% del prezzo medio.
            simili = [e for e in sotto if e["simbolo"] == t["simbolo"] and e["lato"] == t["direzione"]
                      and e["giorno"] == t["aperto"] and e["quando"] <= chiude["quando"]
                      and e["prezzo"] is not None and abs(e["prezzo"] - t["apertura"]) <= 0.01 * t["apertura"]]
            if not simili:
                continue
            apre = simili[-1]
        fatti += 1
        t.update(ora_apertura=apre["quando"], ora_chiusura=chiude["quando"],
                 ordine_apertura=apre["ordine"], ordine_chiusura=chiude["ordine"],
                 commissioni=commissione(t["simbolo"], apre["quando"]) + commissione(t["simbolo"], chiude["quando"]))
    return fatti


# ── Segnali ricalcolati dal backtest ──────────────────────────────────────────
def _cattura(bt, fn):
    """Segnali (con prezzo d'uscita teorico) che fn() passa a backtest.simulate."""
    presi, orig = {}, bt.simulate

    def finto(df, *a, **k):
        presi.setdefault("df", df)
        return None
    bt.simulate = finto
    bt.print = lambda *a, **k: None
    try:
        fn()
    finally:
        bt.simulate = orig
        del bt.print
    df = presi.get("df")
    return [] if df is None else df.to_dict("records")


def segnali_dal_backtest():
    """Elenco di segnali: strategia, simbolo, quando (ora italiana di chiusura candela),
    direzione, entry, sl, tp, uscita (teorica), costo, copertura (primo giorno coperto)."""
    import backtest as bt
    from strategie_config import STRATEGIE
    intraday = {
        "orb_sp500": (bt.backtest_orb_sp500, 15),
        "vwap_gold": (bt.backtest_vwap_reversal_oro, 15),
        "london_sweep": (bt.backtest_london_sweep_oro, 15),
        "kumo_gold_4h": (bt.backtest_kumo_oro_4h, 240),
        "kumo_nasdaq": (bt.backtest_kumo_nasdaq_1h, 60),
        "orb_cat": (lambda: bt.backtest_orb_azione("CAT", "ORB CAT", max_risk_pct=0.03), 15),
        "orb_avgo": (lambda: bt.backtest_orb_azione("AVGO", "ORB AVGO", max_risk_pct=0.04), 15),
    }
    segnali, copertura = [], {}
    for nome, (fn, minuti) in intraday.items():
        righe = _cattura(bt, fn)
        for s in righe:
            quando = pd.Timestamp(s["ts"]).tz_convert(bt.ROME_TZ) + pd.Timedelta(minutes=minuti)
            segnali.append({"strategia": nome, "simbolo": SIMBOLI[nome], "quando": quando,
                            "direzione": int(s["direction"]), "entry": float(s["entry"]),
                            "sl": float(s["sl"]), "tp": float(s["tp"]), "uscita": float(s["next_close"]),
                            "costo": STRATEGIE[nome].spread})
        copertura[nome] = min((pd.Timestamp(s["ts"]).date() for s in righe), default=None)
    # Yahoo dà le candele da 15 minuti solo per ~60 giorni: per tutte le strategie a 15 minuti
    # vale il primo giorno con un segnale di una qualsiasi di esse (ORB CAT/AVGO ne danno quasi ogni giorno)
    quindici = [copertura[n] for n, (_, m) in intraday.items() if m == 15 and copertura[n]]
    for n, (_, m) in intraday.items():
        if m == 15 and quindici:
            copertura[n] = min(quindici)
    for nome, ticker in (("pullback_sp500", "^GSPC"), ("pullback_nasdaq", "^NDX"), ("pullback_avgo", "AVGO")):
        df = bt.get_data(ticker, "2y", "1d")
        if df is None:
            continue
        if getattr(df.index, "tz", None) is not None:
            df.index = df.index.tz_localize(None)
        for t in bt._trades_pullback(df, uscita_apertura_dopo=True)[0]:
            if t["motivo"] == "fine dati":
                continue          # ancora aperto: niente uscita teorica
            quando = pd.Timestamp(t["entry_date"]).tz_localize(bt.ET_TZ).replace(hour=9, minute=30).tz_convert(bt.ROME_TZ)
            segnali.append({"strategia": nome, "simbolo": SIMBOLI[nome], "quando": quando,
                            "direzione": 1, "entry": float(t["entry"]), "sl": float(t["stop"]),
                            "tp": None, "uscita": float(t["exit"]), "costo": STRATEGIE[nome].spread})
        copertura[nome] = df.index[0].date() + timedelta(days=300)   # serve la media a 200 giorni
    return segnali, copertura


# ── Abbinamento ───────────────────────────────────────────────────────────────
def _rischio(s):
    return abs(s["entry"] - s["sl"])


def r_teorico(s):
    """Risultato in R lasciando lavorare stop e target, al netto dello spread."""
    r = _rischio(s)
    return ((s["uscita"] - s["entry"]) * s["direzione"] - s["entry"] * s["costo"]) / r if r > 0 else 0.0


def abbina(segnali, trade):
    """Per ogni segnale (in ordine di tempo) il trade dell'estratto che lo segue, o None.
    Ogni trade si usa una volta sola. Indici e azioni: prezzo d'apertura entro 1 R
    dall'ingresso del segnale (il più vicino). Oro: giorno, direzione e prezzo compatibile
    con la differenza future − spot (0–45$)."""
    usati, esito = set(), []
    for s in sorted(segnali, key=lambda x: x["quando"]):
        giorno = s["quando"].date()
        tolleranza = GIORNI_TOLLERANZA.get(s["strategia"], 0)
        candidati = [(i, t) for i, t in enumerate(trade)
                     if i not in usati and t["simbolo"] == s["simbolo"] and t["direzione"] == s["direzione"]
                     and 0 <= (t["aperto"] - giorno).days <= tolleranza]
        # Con l'estratto conto ci sono gli orari: ingresso da 5 minuti prima del segnale
        # (candela appena chiusa) a ATTESA_MAX dopo
        attesa = ATTESA_MAX.get(s["strategia"], ATTESA_PREDEFINITA)
        candidati = [(i, t) for i, t in candidati if "ora_apertura" not in t
                     or s["quando"] - pd.Timedelta(minutes=5) <= t["ora_apertura"] <= s["quando"] + attesa]
        if s["simbolo"] in ORO:
            # future COMEX − spot Revolut: di solito tra 0 e ~45$ (contango). Fuori da lì
            # (più 1 R di tolleranza) il trade non può essere quel segnale.
            r = _rischio(s)
            candidati = [(i, t) for i, t in candidati
                         if -r - 5 <= s["entry"] - t["apertura"] <= BASE_ORO_MAX + r]
            candidati.sort(key=lambda it: abs(s["entry"] - it[1]["apertura"] - BASE_ORO_MAX / 2))
        else:
            candidati = [(i, t) for i, t in candidati if abs(t["apertura"] - s["entry"]) <= _rischio(s)]
            candidati.sort(key=lambda it: abs(it[1]["apertura"] - s["entry"]))
        con_ora = [c for c in candidati if "ora_apertura" in c[1]]
        if con_ora:      # con gli orari vince il trade più vicino al segnale
            candidati = sorted(con_ora, key=lambda it: it[1]["ora_apertura"] - s["quando"])
        scelto = candidati[0] if candidati else None
        if scelto:
            usati.add(scelto[0])
        esito.append((s, scelto[1] if scelto else None))
    fuori = [t for i, t in enumerate(trade) if i not in usati]
    return esito, fuori


def righe_confronto(esito):
    """Dati per riga: segnale, trade, R reale, R teorico, scarto d'ingresso in R."""
    righe = []
    for s, t in esito:
        r = _rischio(s)
        riga = {"segnale": s, "trade": t, "r_teorico": r_teorico(s), "r_reale": None, "scarto_ingresso": None}
        if t is not None and r > 0:
            riga["r_reale"] = (t["chiusura"] - t["apertura"]) * s["direzione"] / r
            if s["simbolo"] not in ORO:
                # positivo = sei entrato a un prezzo migliore del segnale
                riga["scarto_ingresso"] = (s["entry"] - t["apertura"]) * s["direzione"] / r
        righe.append(riga)
    return righe


# ── Resoconto ─────────────────────────────────────────────────────────────────
def copertura_simboli(copertura):
    """Primo giorno da cui i trade su un simbolo sono confrontabili con TUTTE le sue strategie."""
    per = {}
    for nome, giorno in copertura.items():
        if giorno and nome in SIMBOLI:
            per[SIMBOLI[nome]] = max(per.get(SIMBOLI[nome], giorno), giorno)
    return per


def _fmt_r(x):
    return "   –  " if x is None else f"{x:+6.2f}"


def resoconto(righe, fuori, trade, copertura, dal, al, tutti=False):
    out = []
    p = out.append
    righe = [r for r in righe if dal <= r["segnale"]["quando"].date() <= al]
    nascosti = 0
    p(f"CONFRONTO TRADE ↔ SEGNALI  ({dal:%d/%m/%Y} – {al:%d/%m/%Y})")
    p("")
    p(f"{'Data':<12}{'Strategia':<17}{'Dir':<6}{'Entry':>10}{'Tuo':>11}{'Δ ingr':>8}"
      f"{'R reale':>9}{'R teor':>8}{'Diff':>7}{'P&L':>10}  {'Ingr.':<6}{'Uscita':<15}")
    for r in righe:
        s, t = r["segnale"], r["trade"]
        if t is None and s["strategia"] in OMBRA and not tutti:
            nascosti += 1
            continue
        nome = (s["strategia"] + ("*" if s["strategia"] in OMBRA else ""))[:16]
        tuo = "non preso" if t is None else f"{t['apertura']:.2f}"
        pnl = "" if t is None else f"{t['pnl']:+.2f}"
        diff = None if r["r_reale"] is None else r["r_reale"] - r["r_teorico"]
        dx = "LONG" if s["direzione"] == 1 else "SHORT"
        ingr = "  n/d " if (t is not None and r["scarto_ingresso"] is None) else _fmt_r(r["scarto_ingresso"])
        ora_in = f"{t['ora_apertura']:%H:%M}" if t is not None and "ora_apertura" in t else ""
        uscita = (f"{t['ordine_chiusura']} {t['ora_chiusura']:%d/%m %H:%M}"
                  if t is not None and "ora_chiusura" in t else "")
        p(f"{s['quando']:%d/%m %H:%M}  {nome:<17}{dx:<6}{s['entry']:>10.2f}{tuo:>11}{ingr:>8}"
          f"{_fmt_r(r['r_reale']):>9}{_fmt_r(r['r_teorico']):>8}{_fmt_r(diff):>7}{pnl:>10}  {ora_in:<6}{uscita:<15}")
    p("")
    p("* = strategia in ombra (nessun messaggio Telegram)."
      + (f" Nascosti {nascosti} suoi segnali non presi (--tutti per vederli)." if nascosti else ""))
    p("Δ ingr = quanto meglio (+) o peggio (−) del segnale sei entrato, in R (oro: n/d, future vs spot).")
    p("R reale = (chiusura − apertura) / rischio del segnale. R teor = tenendo fino a stop/target/chiusura.")
    p("Diff = R reale − R teor: positivo se la tua gestione ha reso più delle regole del segnale.")
    con_orari = any("ora_apertura" in t for t in trade)
    if con_orari:
        p("Ingr./Uscita (dall'estratto conto, ora italiana): manuale = chiusa da te a mercato,")
        p("     stop = scattato lo stop loss, limite = take profit (o ordine limite).")
    p("Oro: abbinato per " + ("orario, " if con_orari else "giorno, ")
      + "direzione e prezzo compatibile (future − spot tra 0 e 45$): controlla a mano.")
    p("")

    p("RIEPILOGO PER STRATEGIA")
    p(f"{'Strategia':<18}{'Segnali':>8}{'Presi':>7}{'R reale':>9}{'R teor. presi':>14}{'R teor. tutti':>14}")
    per = defaultdict(list)
    for r in righe:
        per[r["segnale"]["strategia"]].append(r)
    for nome, rr in per.items():
        presi = [r for r in rr if r["trade"] is not None]
        p(f"{nome:<18}{len(rr):>8}{len(presi):>7}{sum(r['r_reale'] for r in presi):>+9.2f}"
          f"{sum(r['r_teorico'] for r in presi):>+14.2f}{sum(r['r_teorico'] for r in rr):>+14.2f}")
    p("R teor. presi = come sarebbero andati i segnali che hai preso, gestiti come da messaggio.")
    p("")

    p("COPERTURA DEI DATI (prima di queste date i segnali non sono ricalcolabili)")
    for nome, giorno in sorted(copertura.items()):
        if giorno:
            p(f"  {nome:<18} dal {giorno:%d/%m/%Y}")
    p("")

    p("TRADE FUORI DAI SEGNALI")
    da = copertura_simboli(copertura)
    prima = [t for t in fuori if t["simbolo"] in da and t["aperto"] < da[t["simbolo"]]]
    coperti = [t for t in fuori if t["simbolo"] in da and t["aperto"] >= da[t["simbolo"]]]
    altri = [t for t in fuori if t["simbolo"] not in da]
    for titolo, gruppo in (("su strumenti dei segnali, senza segnale", coperti),
                           ("su altri strumenti", altri)):
        tot = sum(t["pnl"] for t in gruppo)
        vinti = sum(t["pnl"] for t in gruppo if t["pnl"] > 0)
        persi = -sum(t["pnl"] for t in gruppo if t["pnl"] < 0)
        pf = f"{vinti / persi:.2f}" if persi > 0 else "–"
        p(f"  {titolo}: {len(gruppo)} trade, P&L {tot:+.2f}, PF {pf}")
        per_simbolo = defaultdict(list)
        for t in gruppo:
            per_simbolo[t["simbolo"]].append(t["pnl"])
        for simbolo, v in sorted(per_simbolo.items(), key=lambda kv: sum(kv[1])):
            p(f"     {simbolo:<14}{len(v):>4} trade  {sum(v):>+10.2f}")
    if prima:
        p(f"  su strumenti dei segnali ma prima della copertura dei dati: {len(prima)} trade, "
          f"P&L {sum(t['pnl'] for t in prima):+.2f} (non confrontabili)")
    presi = [r for r in righe if r["trade"] is not None]
    if any("ordine_chiusura" in r["trade"] for r in presi):
        p("")
        p("COME HAI CHIUSO I SEGNALI PRESI")
        per_uscita = defaultdict(list)
        for r in presi:
            per_uscita[r["trade"].get("ordine_chiusura", "sconosciuto")].append(r)
        for tipo, rr in sorted(per_uscita.items()):
            reale = sum(r["r_reale"] for r in rr)
            teor = sum(r["r_teorico"] for r in rr)
            p(f"  {tipo:<12}{len(rr):>3} trade   R reale {reale:+6.2f}   R teorico {teor:+6.2f}")
    if any("commissioni" in t for t in trade):
        p("")
        p("COMMISSIONI DI TRADING (estratto conto, non incluse nel P&L lordo)")
        gruppi = (("segnali presi", [r["trade"] for r in presi]),
                  ("strumenti dei segnali, senza segnale", coperti), ("altri strumenti", altri),
                  ("prima della copertura dei dati", prima))
        for nome, gruppo in gruppi:
            if gruppo:
                p(f"  {nome:<38}{sum(t.get('commissioni', 0.0) for t in gruppo):+10.2f}")
    p("")
    p(f"TOTALE: {len(righe)} segnali, {len(presi)} presi; P&L dei trade sui segnali "
      f"{sum(r['trade']['pnl'] for r in presi):+.2f}; trade nell'estratto {len(trade)}.")
    return "\n".join(out)


COLONNE_CSV = ["tipo", "data", "ora_segnale", "strumento", "strategia", "ombra", "direzione",
               "entry_segnale", "stop_segnale", "target_segnale", "uscita_teorica",
               "tuo_ingresso", "tua_uscita", "quantita", "chiusura", "pnl", "valuta",
               "delta_ingresso_R", "R_reale", "R_teorico", "differenza_R",
               "ora_ingresso", "ordine_ingresso", "ora_uscita", "ordine_uscita", "commissioni"]


def _dal_conto(t):
    """Colonne dall'estratto conto (vuote se il trade non vi è stato trovato)."""
    if not t or "ora_apertura" not in t:
        return {}
    return {"ora_ingresso": f"{t['ora_apertura']:%Y-%m-%d %H:%M}", "ordine_ingresso": t["ordine_apertura"],
            "ora_uscita": f"{t['ora_chiusura']:%Y-%m-%d %H:%M}", "ordine_uscita": t["ordine_chiusura"],
            "commissioni": t["commissioni"]}


def _cella(v):
    """Numeri con la virgola decimale: il CSV si apre direttamente in Excel italiano."""
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.4f}".rstrip("0").rstrip(".").replace(".", ",")
    return str(v)


def tabella(righe, fuori, copertura, dal, al, tutti=False):
    """Una riga (dict con le COLONNE_CSV) per segnale, preso o no, e una per ogni trade
    fuori dai segnali, in ordine di data."""
    da = copertura_simboli(copertura)
    dati = []
    for r in righe:
        s, t = r["segnale"], r["trade"]
        if not dal <= s["quando"].date() <= al:
            continue
        if t is None and s["strategia"] in OMBRA and not tutti:
            continue
        diff = None if r["r_reale"] is None else r["r_reale"] - r["r_teorico"]
        dati.append({
            "tipo": "segnale preso" if t else "segnale non preso",
            "data": (t["aperto"] if t else s["quando"].date()).isoformat(),
            "ora_segnale": f"{s['quando']:%H:%M}", "strumento": s["simbolo"], "strategia": s["strategia"],
            "ombra": "sì" if s["strategia"] in OMBRA else "no",
            "direzione": "LONG" if s["direzione"] == 1 else "SHORT",
            "entry_segnale": s["entry"], "stop_segnale": s["sl"], "target_segnale": s["tp"],
            "uscita_teorica": s["uscita"],
            "tuo_ingresso": t and t["apertura"], "tua_uscita": t and t["chiusura"],
            "quantita": t and t["quantita"], "chiusura": t and t["chiuso"].isoformat(),
            "pnl": t and t["pnl"], "valuta": t and t["valuta"],
            "delta_ingresso_R": r["scarto_ingresso"], "R_reale": r["r_reale"],
            "R_teorico": r["r_teorico"], "differenza_R": diff, **_dal_conto(t),
        })
    for t in fuori:
        if t["simbolo"] not in da:
            tipo = "fuori segnali (altro strumento)"
        elif t["aperto"] < da[t["simbolo"]]:
            tipo = "fuori segnali (prima della copertura dati)"
        else:
            tipo = "fuori segnali (strumento dei segnali)"
        dati.append({"tipo": tipo, "data": t["aperto"].isoformat(), "strumento": t["simbolo"],
                     "direzione": "LONG" if t["direzione"] == 1 else "SHORT",
                     "tuo_ingresso": t["apertura"], "tua_uscita": t["chiusura"],
                     "quantita": t.get("quantita"), "chiusura": t["chiuso"].isoformat() if t.get("chiuso") else None,
                     "pnl": t["pnl"], "valuta": t.get("valuta"), **_dal_conto(t)})
    dati.sort(key=lambda d: (d["data"], d.get("ora_segnale") or "~"))   # senza orario: in fondo al giorno
    return dati


def scrivi_csv(percorso, righe, fuori, copertura, dal, al, tutti=False):
    """Il contenuto di tabella() in CSV: separatore ";" e virgola decimale (Excel in italiano)."""
    dati = tabella(righe, fuori, copertura, dal, al, tutti)
    with open(percorso, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(COLONNE_CSV)
        for d in dati:
            w.writerow([_cella(d.get(c)) for c in COLONNE_CSV])
    return len(dati)


GRUPPI_GRAFICO = [   # (tipo nella tabella, nome nel grafico, colore)
    ("segnale preso", "Segnali presi", "#257de0"),
    ("fuori segnali (strumento dei segnali)", "Strumenti dei segnali\nsenza segnale", "#f47230"),
    ("fuori segnali (altro strumento)", "Altri strumenti", "#00b894"),
]


def disegna_grafico(percorso, dati, dal, al):
    """PNG con due pannelli: P&L cumulato per gruppo di trade e, per i segnali presi,
    R reale contro R teorico. Serve matplotlib (requirements-dev.txt)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt

    testo, testo2, griglia = "#191919", "#666666", "#e7e7e7"
    plt.rcParams.update({"font.size": 10, "text.color": testo, "axes.labelcolor": testo2,
                         "xtick.color": testo2, "ytick.color": testo2, "axes.edgecolor": griglia})
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(14, 7.2), gridspec_kw={"width_ratios": [1.25, 1]})
    fig.patch.set_facecolor("white")

    # 1. P&L cumulato per data di chiusura
    ultimo = None
    for tipo, nome, colore in GRUPPI_GRAFICO:
        trade = sorted((date.fromisoformat(d["chiusura"]), d["pnl"]) for d in dati
                       if d["tipo"] == tipo and d.get("chiusura") and d.get("pnl") is not None)
        if not trade:
            continue
        xs, ys, tot = [], [], 0.0
        for giorno, pnl in trade:
            tot += pnl
            xs.append(giorno)
            ys.append(tot)
        a1.step(xs, ys, where="post", color=colore, lw=2)
        ultimo = max(ultimo or xs[-1], xs[-1])
        soldi = f"{tot:+,.0f}".replace(",", ".")
        a1.annotate(f"{nome}\n{soldi} $ · {len(trade)} trade", (xs[-1], ys[-1]),
                    xytext=(8, 0), textcoords="offset points", va="center", fontsize=9)
    a1.axhline(0, color=testo2, lw=0.8)
    a1.set_title("P&L cumulato (lordo, $)", loc="left", fontsize=12, fontweight="bold")
    a1.xaxis.set_major_locator(mdates.MonthLocator())
    a1.xaxis.set_major_formatter(mdates.DateFormatter("%d/%m"))
    if ultimo:
        a1.set_xlim(right=ultimo + max(ultimo - dal, timedelta(days=7)) * 0.36)
        a1.set_xticks([x for x in a1.get_xticks() if mdates.num2date(x).date() <= ultimo])
    a1.grid(axis="y", color=griglia, lw=0.8)
    a1.set_axisbelow(True)
    for lato in ("top", "right"):
        a1.spines[lato].set_visible(False)

    # 2. Segnali presi: R reale (tua gestione) contro R teorico (stop/target)
    presi = [d for d in dati if d["tipo"] == "segnale preso"]
    y = list(range(len(presi)))[::-1]
    for yi, d in zip(y, presi):
        a2.plot([d["R_teorico"], d["R_reale"]], [yi, yi], color=griglia, lw=2, zorder=1)
        a2.scatter(d["R_teorico"], yi, s=60, facecolor="white", edgecolor=testo2, lw=1.5, zorder=2)
        a2.scatter(d["R_reale"], yi, s=60, color=GRUPPI_GRAFICO[0][2], edgecolor="white", lw=2, zorder=3)
    a2.set_yticks(y, [f"{d['data'][8:10]}/{d['data'][5:7]}  {d['strategia'].replace('_', ' ')}"
                      + (" (ombra)" if d["ombra"] == "sì" else "") for d in presi], fontsize=9)
    a2.axvline(0, color=testo2, lw=0.8)
    a2.set_xlabel("R (rischio = distanza ingresso–stop del segnale)")
    a2.set_title("Segnali presi: tu vs regole del segnale", loc="left", fontsize=12, fontweight="bold")
    a2.scatter([], [], s=60, color=GRUPPI_GRAFICO[0][2], label="R reale (tua gestione)")
    a2.scatter([], [], s=60, facecolor="white", edgecolor=testo2, lw=1.5, label="R teorico (stop/target)")
    a2.legend(loc="lower right", frameon=False, fontsize=9)
    a2.grid(axis="x", color=griglia, lw=0.8)
    a2.set_axisbelow(True)
    for lato in ("top", "right", "left"):
        a2.spines[lato].set_visible(False)
    a2.tick_params(axis="y", length=0)
    if not presi:
        a2.text(0.5, 0.5, "Nessun segnale preso", transform=a2.transAxes, ha="center", color=testo2)

    reale = sum(d["R_reale"] for d in presi)
    teorico = sum(d["R_teorico"] for d in presi)
    fig.text(0.01, 0.015, f"Segnali presi, totale: reale {reale:+.1f} R · teorico {teorico:+.1f} R. "
             "Oro: abbinamento approssimativo (solo date, future vs spot).", fontsize=9, color=testo2)
    fig.suptitle(f"I tuoi trade e i segnali del bot · {dal:%d/%m} – {al:%d/%m/%Y}", x=0.01, ha="left",
                 fontsize=14, fontweight="bold")
    fig.tight_layout(rect=(0, 0.04, 1, 0.95))
    fig.savefig(percorso, dpi=200)
    plt.close(fig)


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 1
    tutti = "--tutti" in argv
    argv = [a for a in argv if a != "--tutti"]
    uscite = {}
    for opzione, predefinito in (("--csv", "confronto_trade.csv"), ("--grafico", "confronto_trade.png"),
                                 ("--conto", None)):
        if opzione in argv:
            k = argv.index(opzione)
            valore = argv[k + 1] if k + 1 < len(argv) and not argv[k + 1].startswith("--") else None
            uscite[opzione] = valore or predefinito
            argv = argv[:k] + argv[k + (2 if valore else 1):]
    trade, _ = leggi_estratto(argv[1])
    if not trade:
        print("Nessun trade nell'estratto.")
        return 1
    if uscite.get("--conto"):
        esecuzioni, commissioni = leggi_conto(uscite["--conto"])
        n = completa_con_conto(trade, esecuzioni, commissioni)
        print(f"Estratto conto: orari e tipo d'ordine trovati per {n} trade su {len(trade)}.\n")
    dal = min(t["aperto"] for t in trade)
    al = max(t["aperto"] for t in trade)
    segnali, copertura = segnali_dal_backtest()
    segnali = [s for s in segnali if dal <= s["quando"].date() <= al + timedelta(days=1)]
    esito, fuori = abbina(segnali, trade)
    righe = righe_confronto(esito)
    print(resoconto(righe, fuori, trade, copertura, dal, al, tutti))
    if "--csv" in uscite:
        n = scrivi_csv(uscite["--csv"], righe, fuori, copertura, dal, al, tutti)
        print(f"\nCSV scritto: {uscite['--csv']} ({n} righe)")
    if "--grafico" in uscite:
        try:
            disegna_grafico(uscite["--grafico"], tabella(righe, fuori, copertura, dal, al, tutti), dal, al)
            print(f"Grafico salvato: {uscite['--grafico']}")
        except ImportError:
            print("Per il grafico serve matplotlib: pip install -r requirements-dev.txt")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
