"""
BACKTEST SU TUTTE LE AZIONI DELL'ELENCO CFD REVOLUT (data/cfd_revolut.csv)

Perché: provare una strategia su una o due azioni scelte perché conosciute (AVGO, CAT)
rischia di premiare il titolo e non la strategia. Qui le stesse regole del bot girano
su TUTTE le azioni dell'elenco, e il giudizio è sull'insieme.

Strategie (regole identiche a backtest.py, quindi al bot):
 - ORB azioni (backtest_orb_azione): 15 minuti, ultimi ~60 giorni (limite di Yahoo),
   stop massimo 5% del prezzo, long e short;
 - Ritracciamento nel trend (_trades_pullback, uscita all'apertura dopo come il bot):
   giornaliero, tutta la storia disponibile, solo long.
Costi: spread + commissione di trading delle azioni Revolut (strategie_config.COSTI["azioni"],
0,54% andata+ritorno; fino al 12/12/2026 solo lo spread, 0,04%) e, per il
ritracciamento, commissione notturna. Risultato di ogni trade in R.

CRITERI, FISSATI PRIMA DI VEDERE I RISULTATI (11/12/2026), sull'insieme dei trade delle
azioni LIQUIDE (valore scambiato mediano ≥ 20 milioni $ al giorno negli ultimi 60 giorni;
sui titoli poco scambiati lo spread reale è molto più alto di quello stimato):
 1. almeno 300 trade in totale;
 2. PF ≥ 1,2;
 3. PF > 1 in entrambe le metà: ORB primo e secondo mese; ritracciamento prima e dal 2016;
 4. PF > 1,1 con spread doppio;
 5. più della metà delle azioni con almeno 5 trade ha R medio > 0.
Qualità dei dati (aggiunta dopo la prima esecuzione, uguale per tutti, prima di guardare i
risultati filtrati): Yahoo ha candele sbagliate e prezzi aggiustati quasi a zero nei dati
vecchi, che producevano trade da ±100.000R. Esclusi i trade con |R| > 20 (impossibili con
stop a 3×ATR e massimo 10 giorni; nell'ORB il massimo è +2,5R) e con ingresso sotto 1 $.
Informazioni in più, non criteri: tutte le azioni (anche poco liquide) e, per l'ORB,
senza i giorni con apertura oltre ±4% dalla chiusura precedente (approssima i giorni
degli utili, che il bot esclude ma che qui non sono noti).

⚠️ Distorsione di sopravvivenza: l'elenco contiene solo le società quotate OGGI. Quelle
fallite o tolte dal listino mancano, quindi il ritracciamento (solo long, anni di storia)
risulta più favorevole del vero. Sull'ORB (60 giorni) l'effetto è trascurabile.

STRATEGIE DAGLI STUDI (aggiunte l'11/12/2026, regole e criteri fissati prima dei risultati;
stessi 5 criteri, stesse azioni liquide, metà prima e dal 2016, solo dati giornalieri):
 A. Deriva dopo gli utili (post-earnings announcement drift, Bernard e Thomas 1989; versione
    col rendimento del giorno dell'annuncio, Brandt e altri 2008). Le date degli utili non
    sono note: giorno "evento" = variazione chiusura su chiusura ≥ +5% (long) o ≤ −5% (short)
    con volume ≥ 3 volte la media dei 50 giorni prima. Ingresso all'apertura del giorno dopo,
    uscita alla chiusura del 20° giorno, stop a 3×ATR(14) (come il ritracciamento).
 B. Massimi a 52 settimane (George e Hwang 2004). Chiusura al massimo delle ultime 252
    sedute (prima volta in 20 sedute). Solo long. Ingresso all'apertura del giorno dopo,
    uscita alla chiusura del 20° giorno, stop a 3×ATR(14). Nello studio si tiene 6 mesi:
    con la commissione notturna dei CFD (≈6,8% l'anno) qui 20 giorni; 60 giorni solo come
    informazione.
Riferimento (aggiunto dopo i primi risultati): acquisto in date qualsiasi con le stesse
regole; i long valgono qualcosa solo se fanno meglio di questo.
Una posizione per titolo alla volta. Costi: spread azioni a ingresso+uscita e commissione
notturna sui long; sugli short nessun costo né ricavo notturno (su Revolut ricevono circa
tasso base − 3%, quasi zero). La distorsione di sopravvivenza favorisce i long e
sfavorisce gli short.

ETF (aggiunti l'11/12/2026, regole fissate prima dei risultati): stesse strategie, criteri
e riferimento, sui CFD su ETF dell'elenco, con lo spread delle azioni. Esclusi a priori gli
ETF a leva o inversi (2X, 3X, Bull, Bear, Ultra...: su più giorni si discostano dall'indice
che seguono) e quelli quasi fermi, con ATR mediano sotto lo 0,5% del prezzo nell'ultimo
anno (monetari, obbligazionari brevi: lo spread supera il movimento). Molti ETF seguono lo
stesso indice (es. S&P 500): i loro trade non sono indipendenti, quindi il numero di trade e
la quota di ETF positivi sopravvalutano la solidità del risultato.

Uso:
  python3 backtest_azioni.py [etf] scarica   # scarica i dati in cache_azioni/ (ripetibile)
  python3 backtest_azioni.py [etf]           # ORB e ritracciamento
  python3 backtest_azioni.py [etf] studi     # deriva dopo gli utili e massimi a 52 settimane
"""
import os
import pickle
import sys
import time as _time
import warnings

import pandas as pd
import yfinance as yf

import backtest as bt
from strategie_config import COSTI, FINANZIAMENTO_ANNUO

warnings.filterwarnings("ignore")
CARTELLA = os.environ.get("CACHE_AZIONI", "cache_azioni")
SPREAD_AZ = COSTI["azioni"]      # spread + commissione
LIQUIDITA_MIN = 20e6
GAP_UTILI = 0.04
R_MAX_PLAUSIBILE = 20
PREZZO_MIN = 1.0
TAGLIO_PULLBACK = pd.Timestamp("2016-01-01")
CATEGORIA = "Azioni"                 # oppure "ETF" (python3 backtest_azioni.py etf ...)
LEVA = r"(?i)(?:\b[1-9](?:\.[0-9])?x\b|\bultra|leverag|inverse|\bbull\b|\bbear\b|\bshort\b)"
ATR_MIN_ETF = 0.005


def titoli():
    d = pd.read_csv("data/cfd_revolut.csv")
    d = d[(d["categoria"] == CATEGORIA) & (d["yahoo_ok"] == "sì")]
    if CATEGORIA == "ETF":
        nomi = d["nome"].fillna("") + " " + d["nome_yahoo"].fillna("")
        d = d[~nomi.str.contains(LEVA, regex=True)]
    return sorted(set(d["ticker_yahoo"].dropna()))


def _fermo(ticker):
    """ETF quasi fermo: ATR mediano dell'ultimo anno sotto ATR_MIN_ETF del prezzo."""
    if CATEGORIA != "ETF":
        return False
    d = _leggi(ticker, "1d")
    if d is None or len(d) < 30:
        return True
    a = (bt.atr_calc(d, 14) / d["Close"]).tail(252)
    return not a.median() >= ATR_MIN_ETF


def _liquidi(tutti, liq):
    return {t for t in tutti if liq[t] >= LIQUIDITA_MIN and not _fermo(t)}


def _csv(nome):
    return os.path.join(CARTELLA, f"trade_{'' if CATEGORIA == 'Azioni' else 'etf_'}{nome}.csv")


def _file(ticker, tipo):
    return os.path.join(CARTELLA, tipo, ticker.replace("/", "_") + ".pkl")


def scarica(lotto=80):
    """Scarica giornaliero (tutta la storia) e 15 minuti (60 giorni). Salta i già scaricati."""
    for tipo, period, interval in (("15m", "60d", "15m"), ("1d", "max", "1d")):
        os.makedirs(os.path.join(CARTELLA, tipo), exist_ok=True)
        mancanti = [t for t in titoli() if not os.path.exists(_file(t, tipo))]
        print(f"{tipo}: {len(mancanti)} titoli da scaricare")
        for i in range(0, len(mancanti), lotto):
            gruppo = mancanti[i:i + lotto]
            for tentativo in range(3):
                try:
                    df = yf.download(gruppo, period=period, interval=interval, group_by="ticker",
                                     auto_adjust=True, progress=False, threads=True)
                    break
                except Exception as e:
                    print(f"  errore ({e}), riprovo")
                    _time.sleep(20 * (tentativo + 1))
            else:
                continue
            for t in gruppo:
                try:
                    x = df[t] if len(gruppo) > 1 else df
                    x = x.dropna(how="all")
                except KeyError:
                    x = pd.DataFrame()
                with open(_file(t, tipo), "wb") as f:      # anche vuoto: non riscaricare
                    pickle.dump(x, f)
            print(f"  {min(i + lotto, len(mancanti))}/{len(mancanti)}")
            _time.sleep(2)


def _leggi(ticker, tipo):
    try:
        with open(_file(ticker, tipo), "rb") as f:
            df = pickle.load(f)
    except FileNotFoundError:
        return None
    if df is None or len(df) < 30 or not {"Open", "High", "Low", "Close"} <= set(df.columns):
        return None
    return df.dropna(subset=["Open", "High", "Low", "Close"])


def liquidita(df15):
    """Valore scambiato mediano al giorno, in $, dalle candele da 15 minuti."""
    if df15 is None or "Volume" not in df15:
        return 0.0
    v = (df15["Close"] * df15["Volume"])
    giorni = v.index.tz_convert(bt.ET_TZ).date if v.index.tz is not None else v.index.date
    return float(v.groupby(giorni).sum().median())


def trade_orb(ticker, df15):
    """R dei trade ORB (spread singolo e doppio), con data e gap d'apertura del giorno."""
    if df15 is None or "Volume" not in df15 or df15["Volume"].sum() == 0:
        return []
    catturati = {}
    get_orig, ris_orig = bt.get_data, bt._risultato
    bt.get_data = lambda *a, **k: df15.copy()
    bt._risultato = lambda signals, *a, **k: catturati.setdefault("s", signals)
    bt.print = lambda *a, **k: None
    try:
        bt.backtest_orb_azione(ticker, ticker)
    except Exception:
        return []
    finally:
        bt.get_data, bt._risultato = get_orig, ris_orig
        del bt.print
    idx = df15.index.tz_convert(bt.ET_TZ) if df15.index.tz is not None else df15.index.tz_localize("UTC").tz_convert(bt.ET_TZ)
    chiusure = df15["Close"].groupby(idx.date).last()
    aperture = df15["Open"].groupby(idx.date).first()
    gap = (aperture / chiusure.shift(1) - 1).to_dict()
    out = []
    for s in catturati.get("s", []):
        rischio = abs(s["entry"] - s["sl"])
        if rischio <= 0:
            continue
        lordo = (s["next_close"] - s["entry"]) * s["direction"] / rischio
        costo = s["entry"] * SPREAD_AZ / rischio
        g = s["ts"].tz_convert(bt.ET_TZ).date()
        out.append({"ticker": ticker, "data": g, "r": lordo - costo, "r2": lordo - 2 * costo,
                    "gap": gap.get(g)})
    return out


def trade_pullback(ticker, df1d):
    if df1d is None or len(df1d) < 260:
        return []
    d = df1d.copy()
    if getattr(d.index, "tz", None) is not None:
        d.index = d.index.tz_localize(None)
    trades = bt._trades_pullback(d, uscita_apertura_dopo=True)[0]
    out = []
    for t in trades:
        rischio = t["entry"] - t["stop"]
        if rischio <= 0:
            continue
        giorni = max((t["exit_date"] - t["entry_date"]).days, 0)
        finanz = t["entry"] * FINANZIAMENTO_ANNUO * giorni / 365
        spread = t["entry"] * SPREAD_AZ
        lordo = t["exit"] - t["entry"]
        r = (lordo - spread - finanz) / rischio
        if abs(r) > R_MAX_PLAUSIBILE or t["entry"] < PREZZO_MIN:     # dati sbagliati
            continue
        out.append({"ticker": ticker, "data": t["entry_date"], "r": r,
                    "r2": (lordo - 2 * spread - finanz) / rischio})
    return out


def _giornaliero(df1d):
    if df1d is None or len(df1d) < 300 or "Volume" not in df1d:
        return None
    d = df1d.copy()
    if getattr(d.index, "tz", None) is not None:
        d.index = d.index.tz_localize(None)
    d["atr"] = bt.atr_calc(d, 14)
    return d


def _esci(O, L, H, C, e, d, stop, giorni):
    """Uscita da e (ingresso all'apertura): stop (anche in gap) o chiusura del giorno `giorni`."""
    n = len(C)
    for j in range(e, n):
        if (O[j] - stop) * d <= 0:                       # apertura oltre lo stop
            return j, O[j]
        if ((L[j] if d == 1 else H[j]) - stop) * d <= 0:
            return j, stop
        if j - e + 1 >= giorni:
            return j, C[j]
    return None, None                                    # dati finiti: trade non concluso


def _trade_eventi(ticker, d, eventi, giorni):
    """eventi: lista di (indice del giorno del segnale, direzione). Una posizione alla volta."""
    O, L, H, C, A = (d[c].values for c in ("Open", "Low", "High", "Close", "atr"))
    date, out, libero = d.index, [], 0
    for i, dirz in eventi:
        e = i + 1
        if e < libero or e >= len(C) or not A[i] > 0:
            continue
        entry = O[e]
        stop = entry - dirz * 3 * A[i]
        j, uscita = _esci(O, L, H, C, e, dirz, stop, giorni)
        if j is None:
            break
        libero = j + 1
        rischio = abs(entry - stop)
        notti = (date[j] - date[e]).days
        finanz = entry * FINANZIAMENTO_ANNUO * notti / 365 if dirz == 1 else 0.0
        lordo = (uscita - entry) * dirz
        r = (lordo - entry * SPREAD_AZ - finanz) / rischio
        if abs(r) > R_MAX_PLAUSIBILE or entry < PREZZO_MIN:
            continue
        out.append({"ticker": ticker, "data": date[e], "dir": dirz, "r": r,
                    "r2": (lordo - 2 * entry * SPREAD_AZ - finanz) / rischio})
    return out


def trade_deriva_utili(ticker, d, giorni=20):
    if d is None:
        return []
    var = d["Close"].pct_change()
    vol_media = d["Volume"].shift(1).rolling(50).mean()
    forte = d["Volume"] >= 3 * vol_media
    su, giu = (var >= 0.05) & forte, (var <= -0.05) & forte
    pos = {k: n for n, k in enumerate(d.index)}
    eventi = sorted([(pos[k], 1) for k in d.index[su]] + [(pos[k], -1) for k in d.index[giu]])
    return _trade_eventi(ticker, d, eventi, giorni)


def trade_massimi_52(ticker, d, giorni=20):
    if d is None:
        return []
    massimo = d["Close"].shift(1).rolling(252).max()
    nuovo = d["Close"] >= massimo
    primo = nuovo & ~nuovo.shift(1).rolling(20, min_periods=1).max().fillna(0).astype(bool)
    pos = {k: n for n, k in enumerate(d.index)}
    return _trade_eventi(ticker, d, [(pos[k], 1) for k in d.index[primo]], giorni)


def trade_a_caso(ticker, d, giorni=20):
    """Riferimento: acquisto in date qualsiasi (ogni `giorni` sedute), stesse regole di uscita."""
    if d is None:
        return []
    return _trade_eventi(ticker, d, [(i, 1) for i in range(260, len(d) - 1, giorni)], giorni)


def studi():
    tutti = titoli()
    liquidi = sorted(_liquidi(tutti, {t: liquidita(_leggi(t, "15m")) for t in tutti}))
    deriva, massimi, massimi60, caso = [], [], [], []
    for i, t in enumerate(liquidi):
        d = _giornaliero(_leggi(t, "1d"))
        deriva += trade_deriva_utili(t, d)
        massimi += trade_massimi_52(t, d)
        massimi60 += trade_massimi_52(t, d, giorni=60)
        caso += trade_a_caso(t, d)
        if (i + 1) % 250 == 0:
            print(f"  {i + 1}/{len(liquidi)} azioni analizzate", file=sys.stderr)
    print(f"{CATEGORIA} liquidi: {len(liquidi)}. Criteri fissati prima dei risultati (intestazione del file).")
    deriva, massimi, massimi60 = pd.DataFrame(deriva), pd.DataFrame(massimi), pd.DataFrame(massimi60)
    caso = pd.DataFrame(caso)
    print("\nRIFERIMENTO: acquisto in date qualsiasi, stesso stop, 20 giorni, stessi costi.")
    print("Un long vale qualcosa solo se fa meglio di questo (salita del mercato e sopravvivenza).")
    info(caso, "acquisto a caso")
    if not caso.empty:
        info(caso[caso["data"] >= TAGLIO_PULLBACK], "acquisto a caso dal 2016")
    giudizio(deriva, TAGLIO_PULLBACK, "A. DERIVA DOPO GLI UTILI (long e short, 20 giorni)")
    if not deriva.empty:
        info(deriva[deriva["dir"] == 1], "solo long")
        info(deriva[deriva["dir"] == -1], "solo short")
        info(deriva[deriva["data"] >= TAGLIO_PULLBACK], "dal 2016")
    giudizio(massimi, TAGLIO_PULLBACK, "B. MASSIMI A 52 SETTIMANE (long, 20 giorni)")
    info(massimi60, "tenendo 60 giorni")
    if not massimi.empty:
        info(massimi[massimi["data"] >= TAGLIO_PULLBACK], "dal 2016")
    for nome, df in (("deriva", deriva), ("massimi", massimi)):
        if not df.empty:
            df.to_csv(_csv(nome), index=False)


def pf(r):
    g, p = r[r > 0].sum(), -r[r <= 0].sum()
    return g / p if p > 0 else float("inf")


def giudizio(df, meta, nome):
    if df.empty:
        print(f"{nome}: nessun trade"); return
    r = df["r"]
    prima, seconda = df[df["data"] < meta]["r"], df[df["data"] >= meta]["r"]
    per_titolo = df.groupby("ticker")["r"].agg(["mean", "size"])
    per_titolo = per_titolo[per_titolo["size"] >= 5]
    quota = (per_titolo["mean"] > 0).mean() if len(per_titolo) else 0
    righe = [
        (f"trade {len(df)} su {df['ticker'].nunique()} titoli", len(df) >= 300),
        (f"PF {pf(r):.2f} · R medio {r.mean():+.3f}", pf(r) >= 1.2),
        (f"PF prima metà {pf(prima):.2f} ({len(prima)}) · seconda {pf(seconda):.2f} ({len(seconda)})",
         pf(prima) > 1 and pf(seconda) > 1),
        (f"PF con spread doppio {pf(df['r2']):.2f}", pf(df["r2"]) > 1.1),
        (f"titoli con R medio > 0: {quota:.0%} di {len(per_titolo)} (con ≥5 trade)", quota > 0.5),
    ]
    print(f"\n{nome}")
    for testo, ok in righe:
        print(f"  {'✅' if ok else '❌'} {testo}")
    print("  → " + ("PASSA tutti i criteri" if all(ok for _, ok in righe) else "NON passa"))


def info(df, nome):
    if df.empty:
        return
    print(f"  {nome}: {len(df)} trade su {df['ticker'].nunique()} titoli · PF {pf(df['r']):.2f} · "
          f"R medio {df['r'].mean():+.3f}")


def analizza():
    tutti = titoli()
    orb, pull, liq = [], [], {}
    for i, t in enumerate(tutti):
        d15 = _leggi(t, "15m")
        liq[t] = liquidita(d15)
        orb += trade_orb(t, d15)
        pull += trade_pullback(t, _leggi(t, "1d"))
        if (i + 1) % 250 == 0:
            print(f"  {i + 1}/{len(tutti)} azioni analizzate", file=sys.stderr)
    liquidi = _liquidi(tutti, liq)
    orb, pull = pd.DataFrame(orb), pd.DataFrame(pull)
    print(f"{CATEGORIA} nell'elenco: {len(tutti)} · con dati a 15 minuti: {sum(v > 0 for v in liq.values())}"
          f" · liquide (≥ {LIQUIDITA_MIN / 1e6:.0f} M$ al giorno): {len(liquidi)}")
    print("Criteri fissati prima dei risultati: vedi l'intestazione di questo file.")

    if not orb.empty:
        date = sorted(orb["data"].unique())
        meta = date[len(date) // 2]
        giudizio(orb[orb["ticker"].isin(liquidi)], meta, f"ORB {CATEGORIA.upper()} (liquidi)")
        info(orb, "tutti")
        senza = orb[orb["gap"].abs() <= GAP_UTILI]
        info(senza[senza["ticker"].isin(liquidi)], f"liquide, senza giorni con gap > {GAP_UTILI:.0%}")
    if not pull.empty:
        giudizio(pull[pull["ticker"].isin(liquidi)], TAGLIO_PULLBACK, f"RITRACCIAMENTO {CATEGORIA.upper()} (liquidi)")
        info(pull, "tutti")
        recenti = pull[(pull["ticker"].isin(liquidi)) & (pull["data"] >= TAGLIO_PULLBACK)]
        info(recenti, "liquide, solo dal 2016")
    for nome, df in (("orb", orb), ("pullback", pull)):
        if not df.empty:
            df.to_csv(_csv(nome), index=False)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "etf":
        CATEGORIA = "ETF"
        sys.argv.pop(1)
    if len(sys.argv) > 1 and sys.argv[1] == "scarica":
        scarica()
    elif len(sys.argv) > 1 and sys.argv[1] == "studi":
        studi()
    else:
        analizza()
