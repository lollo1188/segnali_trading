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
Costi: spread azioni Revolut (strategie_config.SPREAD["azioni"]) e, per il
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

Uso:
  python3 backtest_azioni.py scarica      # scarica i dati in cache_azioni/ (ripetibile)
  python3 backtest_azioni.py              # analisi sui dati scaricati
"""
import os
import pickle
import sys
import time as _time
import warnings

import pandas as pd
import yfinance as yf

import backtest as bt
from strategie_config import SPREAD, FINANZIAMENTO_ANNUO

warnings.filterwarnings("ignore")
CARTELLA = os.environ.get("CACHE_AZIONI", "cache_azioni")
SPREAD_AZ = SPREAD["azioni"]
LIQUIDITA_MIN = 20e6
GAP_UTILI = 0.04
R_MAX_PLAUSIBILE = 20
PREZZO_MIN = 1.0
TAGLIO_PULLBACK = pd.Timestamp("2016-01-01")


def titoli():
    d = pd.read_csv("data/cfd_revolut.csv")
    d = d[(d["categoria"] == "Azioni") & (d["yahoo_ok"] == "sì")]
    return sorted(set(d["ticker_yahoo"].dropna()))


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
        (f"trade {len(df)} su {df['ticker'].nunique()} azioni", len(df) >= 300),
        (f"PF {pf(r):.2f} · R medio {r.mean():+.3f}", pf(r) >= 1.2),
        (f"PF prima metà {pf(prima):.2f} ({len(prima)}) · seconda {pf(seconda):.2f} ({len(seconda)})",
         pf(prima) > 1 and pf(seconda) > 1),
        (f"PF con spread doppio {pf(df['r2']):.2f}", pf(df["r2"]) > 1.1),
        (f"azioni con R medio > 0: {quota:.0%} di {len(per_titolo)} (con ≥5 trade)", quota > 0.5),
    ]
    print(f"\n{nome}")
    for testo, ok in righe:
        print(f"  {'✅' if ok else '❌'} {testo}")
    print("  → " + ("PASSA tutti i criteri" if all(ok for _, ok in righe) else "NON passa"))


def info(df, nome):
    if df.empty:
        return
    print(f"  {nome}: {len(df)} trade su {df['ticker'].nunique()} azioni · PF {pf(df['r']):.2f} · "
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
    liquidi = {t for t, v in liq.items() if v >= LIQUIDITA_MIN}
    orb, pull = pd.DataFrame(orb), pd.DataFrame(pull)
    print(f"Azioni nell'elenco: {len(tutti)} · con dati a 15 minuti: {sum(v > 0 for v in liq.values())}"
          f" · liquide (≥ {LIQUIDITA_MIN / 1e6:.0f} M$ al giorno): {len(liquidi)}")
    print("Criteri fissati prima dei risultati: vedi l'intestazione di questo file.")

    if not orb.empty:
        date = sorted(orb["data"].unique())
        meta = date[len(date) // 2]
        giudizio(orb[orb["ticker"].isin(liquidi)], meta, "ORB AZIONI (liquide)")
        info(orb, "tutte le azioni")
        senza = orb[orb["gap"].abs() <= GAP_UTILI]
        info(senza[senza["ticker"].isin(liquidi)], f"liquide, senza giorni con gap > {GAP_UTILI:.0%}")
    if not pull.empty:
        giudizio(pull[pull["ticker"].isin(liquidi)], TAGLIO_PULLBACK, "RITRACCIAMENTO AZIONI (liquide)")
        info(pull, "tutte le azioni")
        recenti = pull[(pull["ticker"].isin(liquidi)) & (pull["data"] >= TAGLIO_PULLBACK)]
        info(recenti, "liquide, solo dal 2016")
    for nome, df in (("orb", orb), ("pullback", pull)):
        if not df.empty:
            df.to_csv(os.path.join(CARTELLA, f"trade_{nome}.csv"), index=False)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "scarica":
        scarica()
    else:
        analizza()
