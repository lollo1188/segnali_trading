"""
BACKTEST — Simulazione storica delle strategie
Esegui con: python3 backtest.py bot      (VWAP Reversal, London Sweep, Kumo Oro e Nasdaq)
            python3 backtest.py orb      (ORB S&P500)
            python3 backtest.py azioni   (ORB su CAT e AVGO)
            python3 backtest.py r_attesi (R medio a trade, per il resoconto del sabato)
            python3 backtest.py tp1      (metà al TP1 e stop a pareggio contro solo stop e target)
            python3 backtest.py limite   (ordine limite al prezzo del segnale contro entrata a mercato)
            python3 backtest.py trend    (ritracciamento nel trend, S&P500 giornaliero)
            python3 backtest.py trend_azioni   (stessa idea su CAT e AVGO)
            python3 backtest.py nuovi    (strategie del bot su US 30, Russell, argento, platino, petrolio, Treasury)
Strategie e varianti che non sono nel bot: backtest_sperimentale.py.
Indicatori e costi sono gli stessi del bot (strategies.py, strategie_config.py).

VERSIONE CORRETTA:
 - PF = profitti netti / perdite nette su TUTTI i trade (anche quelli "OPEN",
   cioè chiusi a fine sessione senza toccare stop né target), costi inclusi.
 - Win rate = % di trade con P&L netto > 0.
 - Se non ci sono perdite il PF è "inf" (prima veniva diviso per 0.01).
 - Max drawdown calcolato includendo il capitale iniziale.
 - Nuova colonna "Open" con il numero di trade chiusi a fine sessione.
"""
import os
import warnings
warnings.filterwarnings("ignore")
import numpy as np
import pandas as pd
import yfinance as yf
from datetime import time

# Gli stessi indicatori del bot: se ne cambia uno, bot e backtest restano allineati.
from strategies import ROME_TZ, ET_TZ, ema, rsi, resample_4h, atr as atr_calc  # noqa: F401
from strategie_config import SPREAD, COSTI, FINANZIAMENTO_ANNUO

# Spread andata+ritorno in % del VALORE della posizione (fonti in strategie_config.py)
COSTS = {"SP500": SPREAD["indici"], "GOLD": SPREAD["oro"], "NASDAQ": SPREAD["indici"],
         "WTI": SPREAD["materie_prime"], "AZIONI": COSTI["azioni"]}   # azioni: spread + commissione
# Stress test dei costi: COSTI_X=2 python3 backtest.py orb   (moltiplica gli spread)
MOLTIPLICATORE_COSTI = float(os.environ.get("COSTI_X", "1") or 1)
CAPITAL = 1000.0
RISK_PCT = 0.01


# ── Helper ────────────────────────────────────────────────────────────────────
def get_data(ticker, period, interval):
    try:
        df = yf.download(ticker, period=period, interval=interval,
                         progress=False, auto_adjust=True)
        if df is None or len(df) < 30:
            print(f"  Dati insufficienti per {ticker}")
            return None
        df.columns = [c[0] if isinstance(c, tuple) else c for c in df.columns]
        return df.dropna()
    except Exception as e:
        print(f"  Errore {ticker}: {e}")
        return None


# ── Simulatore (CORRETTO) ─────────────────────────────────────────────────────
def simulate(signals_df, cost_pct, label):
    capital = CAPITAL
    trades = []
    for _, row in signals_df.iterrows():
        entry, sl, tp, d = row["entry"], row["sl"], row["tp"], row["direction"]
        dist_sl = abs(entry - sl)
        if dist_sl == 0:
            continue
        risk_eur = capital * RISK_PCT
        next_close = row.get("next_close", entry)

        if d == 1:
            hit_tp = next_close >= tp
            hit_sl = next_close <= sl
        else:
            hit_tp = next_close <= tp
            hit_sl = next_close >= sl

        if row.get("esatto") == True:  # noqa: E712 (bool di numpy o NaN se la colonna manca)
            # uscita già calcolata (es. metà al TP1 e metà dopo): prezzo medio di uscita
            pnl_pts = (next_close - entry) * d
            outcome = "WIN" if pnl_pts > 0 else "LOSS"
        elif hit_tp:
            pnl_pts = abs(tp - entry); outcome = "WIN"
        elif hit_sl:
            pnl_pts = -abs(entry - sl); outcome = "LOSS"
        else:
            pnl_pts = (next_close - entry) * d; outcome = "OPEN"

        size = risk_eur / dist_sl
        costo = size * entry * cost_pct * MOLTIPLICATORE_COSTI   # spread in % del valore posizione
        pnl_eur = pnl_pts * size - costo
        capital += pnl_eur
        trades.append({"dir": "LONG" if d == 1 else "SHORT", "outcome": outcome,
                       "pnl_eur": pnl_eur, "capital": capital, "r": pnl_eur / risk_eur})

    if not trades:
        return None

    df_t = pd.DataFrame(trades)

    # PF e win rate su TUTTI i trade, al netto dei costi
    winners = df_t["pnl_eur"] > 0
    gross_p = df_t.loc[winners, "pnl_eur"].sum()
    gross_l = abs(df_t.loc[~winners, "pnl_eur"].sum())
    pf = gross_p / gross_l if gross_l > 0 else float("inf")
    win_rate = winners.mean() * 100
    n_open = int((df_t["outcome"] == "OPEN").sum())

    # Drawdown: il picco parte dal capitale iniziale
    equity = pd.concat([pd.Series([CAPITAL]), df_t["capital"]], ignore_index=True)
    peak = equity.cummax()
    max_dd = ((equity - peak) / peak * 100).min()

    ret = (capital - CAPITAL) / CAPITAL * 100

    return {"label": label, "trades": len(df_t), "open": n_open,
            "win_rate": win_rate, "pf": pf, "max_dd": max_dd,
            "return": ret, "final_cap": capital, "r_medio": df_t["r"].mean()}


# ── ORB S&P500 — backtest parametrico ────────────────────────────────────────
def _risultato(signals, costo, label, dividi=False):
    """simulate() su tutti i segnali; con dividi=True anche sulla prima e sulla seconda metà
    del periodo (in ordine di tempo), per vedere se il risultato regge in entrambe."""
    df = pd.DataFrame(signals)
    if not dividi:
        return simulate(df, costo, label)
    df = df.sort_values("ts")
    meta = df["ts"].iloc[0] + (df["ts"].iloc[-1] - df["ts"].iloc[0]) / 2
    return [simulate(df, costo, label),
            simulate(df[df["ts"] < meta], costo, "  1ª metà"),
            simulate(df[df["ts"] >= meta], costo, "  2ª metà")]


def backtest_orb_sp500(label="ORB BASE", atr_buf=0.1, vol_mult=None, rsi_long=52, rsi_short=48,
                       ticker="^GSPC", costo=None, dividi=False, volume_da=None,
                       or_mult=2.5, max_risk_pct=None, permetti_short=True,
                       primo_controllo=time(9, 45), ultimo_controllo=None, simbolo="🟢",
                       gestione="semplice"):
    """ORB S&P500 con le stesse regole e gli stessi orari del bot (strategies.check_orb_sp500):
     - opening range = candela delle 09:30 di New York (non 15:30 italiane: corretto nelle
       settimane con ora legale sfasata);
     - candele valutate 09:45–15:15 ET: il bot controlla ai :02/:17/:32/:47 tra 09:45 e
       15:45 ET, l'ultimo controllo (15:32) legge la candela delle 15:15;
     - filtro ampiezza OR con l'ATR medio delle sole candele già disponibili (niente lookahead);
     - pausa come main.should_send: stessa direzione non riproposta per 8 ore, quindi può
       esserci un LONG e uno SHORT nello stesso giorno;
     - uscita: stop o target, altrimenti chiusura alle 15:45 ET (ora indicata nel messaggio).
    TP1 e break-even non simulati.
    Parametri per le azioni (strategies._check_orb_azione): or_mult (OR massimo in ATR),
    max_risk_pct (stop massimo in % del prezzo), permetti_short, primo_controllo e
    ultimo_controllo(giorno, chiusura) = finestra oraria ET dei controlli del bot.
    gestione="tp1": metà chiusa al TP1 (1,5R) e stop a pareggio sul resto, come nei messaggi."""
    print(f"⏳ Backtest {label}...")
    df = get_data(ticker, "60d", "15m")
    if df is None:
        return None
    if volume_da:          # indici senza volumi su Yahoo (^RUT): volumi dell'ETF sullo stesso indice
        vol = get_data(volume_da, "60d", "15m")
        if vol is None:
            return None
        df["Volume"] = vol["Volume"].reindex(df.index)
    if df.index.tz is None:
        df.index = df.index.tz_localize("UTC")
    df.index = df.index.tz_convert(ROME_TZ)

    df["ema20"] = ema(df["Close"], 20)
    df["rsi14"] = rsi(df["Close"], 14)
    df["atr14"] = atr_calc(df, 14)
    giorni_et = df.index.tz_convert(ET_TZ).date
    parts = []
    for d in pd.unique(giorni_et):                      # VWAP per giorno di borsa USA
        g = df[giorni_et == d]
        tp = (g["High"] + g["Low"] + g["Close"]) / 3
        parts.append((tp * g["Volume"]).cumsum() / g["Volume"].cumsum())
    df["vwap"] = pd.concat(parts).reindex(df.index)
    df = df.dropna()

    idx_et = df.index.tz_convert(ET_TZ)
    signals, ultimo = [], None
    for d in pd.unique(idx_et.date):
        day = df[idx_et.date == d]
        t_et = day.index.tz_convert(ET_TZ).time
        or_bar = day[t_et == time(9, 30)]
        if len(or_bar) == 0:
            continue
        or_high, or_low = or_bar["High"].iloc[0], or_bar["Low"].iloc[0]
        or_range = or_high - or_low

        # Chiusura intraday: 15:45 ET, o 15 minuti prima della chiusura nelle mezze sedute
        # (come il bot). Ultima candela valutata: 30 minuti prima (15:15, o 12:15).
        try:
            from news_filter import MEZZE_SEDUTE_USA
            mezza = MEZZE_SEDUTE_USA.get(d)
        except Exception:
            mezza = None
        chiusura = (pd.Timestamp.combine(d, mezza) - pd.Timedelta(minutes=15)).time() if mezza else time(15, 45)
        # Il bot controlla ai :02/:17/:32/:47 e legge la candela chiusa (iniziata 17 minuti
        # prima): valuta le candele il cui controllo cade nella sua finestra oraria.
        # ORB S&P500: candele 09:30–15:15 ET (12:15 nelle mezze sedute); quella delle 09:30
        # è l'opening range e non può dare segnale.
        limite = ultimo_controllo(d, chiusura) if ultimo_controllo else chiusura
        prima = (pd.Timestamp.combine(d, primo_controllo) - pd.Timedelta(minutes=17)).time()
        ultima = (pd.Timestamp.combine(d, limite) - pd.Timedelta(minutes=17)).floor("15min").time()
        for k in range(len(day) - 1):                  # serve la candela dopo (in formazione)
            if not (prima <= t_et[k] <= ultima):
                continue
            # il bot fa la media sulle candele di oggi disponibili, compresa quella in formazione
            atr_day = day["atr14"].iloc[:k + 2].mean()
            if or_range > or_mult * atr_day:
                continue
            curr = day.iloc[k]
            pos = df.index.get_loc(day.index[k])
            if pos < 1:
                continue
            prev = df.iloc[pos - 1]
            entry, a = curr["Close"], curr["atr14"]

            if vol_mult is not None:
                vol_avg = day["Volume"].iloc[:k + 1].tail(10).mean()
                if vol_avg > 0 and curr["Volume"] < vol_mult * vol_avg:
                    continue

            sig = None
            if (entry > or_high + atr_buf * a and entry > curr["vwap"] and
                    curr["ema20"] > prev["ema20"] and curr["rsi14"] > rsi_long):
                sl = max(or_low, entry - 2.0 * a)
                sig = {"direction": 1, "entry": entry, "sl": sl, "tp": entry + 2.5 * (entry - sl)}
            elif (permetti_short and entry < or_low - atr_buf * a and entry < curr["vwap"] and
                  curr["ema20"] < prev["ema20"] and curr["rsi14"] < rsi_short):
                sl = min(or_high, entry + 2.0 * a)
                sig = {"direction": -1, "entry": entry, "sl": sl, "tp": entry - 2.5 * (sl - entry)}
            if sig is not None:
                risk = abs(entry - sig["sl"])
                if risk <= 0 or (max_risk_pct is not None and risk / entry > max_risk_pct):
                    sig = None
            if sig is None:
                continue
            ts = day.index[k]
            if ultimo and ultimo[0] == sig["direction"] and ts - ultimo[1] < pd.Timedelta(hours=8):
                continue
            dopo = day.iloc[k + 1:]
            dopo = dopo[dopo.index.tz_convert(ET_TZ).time < chiusura]
            if gestione == "tp1":
                tp1 = entry + sig["direction"] * 1.5 * abs(entry - sig["sl"])
                uscita = _uscita_tp1(dopo, sig["direction"], entry, sig["sl"], sig["tp"], tp1)
                sig["esatto"] = True
            else:
                uscita = _forward_exit(dopo, sig["direction"], sig["sl"], sig["tp"])
            if uscita is None:
                continue
            ultimo = (sig["direction"], ts)
            sig["next_close"], sig["ts"] = uscita, ts
            signals.append(sig)

    if not signals:
        print(f"  Nessun segnale per {label}")
        return None
    return _risultato(signals, COSTS["SP500"] if costo is None else costo, f"{simbolo} {label}", dividi)


# ── Helper: simula forward fino a fine sessione ───────────────────────────────
def _forward_exit(future_df, direction, sl, tp):
    if len(future_df) == 0:
        return None
    for _, fc in future_df.iterrows():
        if direction == 1:
            if fc["Low"] <= sl: return sl
            if fc["High"] >= tp: return tp
        else:
            if fc["High"] >= sl: return sl
            if fc["Low"] <= tp: return tp
    return future_df.iloc[-1]["Close"]


# ── Ingresso: a mercato o con ordine limite al prezzo del segnale ─────────────
def _simula_ingresso(dopo, d, entry, sl, tp, ingresso):
    """dopo = candele da quando puoi inserire l'ordine fino a fine sessione.
    ingresso:
     - "apertura": a mercato all'apertura della prima candela. Stop e target spostati della
       stessa distanza (come dice il messaggio: usa le distanze dal tuo ingresso);
     - ("limite", n): ordine limite al prezzo del segnale, valido n candele (None = fino a
       fine sessione). Annullato se prima tocca il target. Stop e target si mettono dopo
       l'esecuzione (Revolut non li accetta sull'ordine in attesa): nella candela
       dell'esecuzione conta solo lo stop (prudente), il target dalla candela dopo.
    Ritorna (entrata, stop, target, prezzo di uscita) oppure None (nessun dato o non eseguito)."""
    if len(dopo) == 0:
        return None
    if ingresso == "apertura":
        px = dopo.iloc[0]["Open"]
        sl2, tp2 = sl + px - entry, tp + px - entry
        return px, sl2, tp2, _forward_exit(dopo, d, sl2, tp2)
    _, n = ingresso
    finestra = dopo if n is None else dopo.iloc[:n]
    for j in range(len(finestra)):
        c = finestra.iloc[j]
        contrario = c["Low"] if d == 1 else c["High"]          # il limite si esegue su un ritorno
        favorevole = c["High"] if d == 1 else c["Low"]
        if (contrario - entry) * d <= 0:
            px = c["Open"] if (c["Open"] - entry) * d < 0 else entry   # apertura oltre il limite: meglio
            if (contrario - sl) * d <= 0:
                return px, sl, tp, sl
            resto = dopo.iloc[j + 1:]
            uscita = _forward_exit(resto, d, sl, tp) if len(resto) else c["Close"]
            return px, sl, tp, uscita
        if (favorevole - tp) * d >= 0:                          # target raggiunto senza di te
            return None
    return None


# ── Uscita con TP1 (come suggerito nei messaggi del bot) ─────────────────────
def _uscita_tp1(future_df, direction, entry, sl, tp, tp1, trailing=None):
    """Metà posizione chiusa al TP1, poi sulla metà rimasta:
     - trailing None: stop spostato a pareggio (prezzo di entrata), target finale tp (ORB);
     - trailing = N: stop a N punti dal prezzo migliore raggiunto, nessun target (London Sweep).
    In ogni candela conta prima lo stop (prudente), poi TP1 e target. Il nuovo stop vale
    dalla candela dopo. Senza stop né target: chiusura all'ultima candela.
    Ritorna il prezzo MEDIO di uscita (None se non ci sono candele)."""
    if len(future_df) == 0:
        return None
    d = direction
    stop, resto, incassato, preso = sl, 1.0, 0.0, False
    for _, c in future_df.iterrows():
        favorevole = c["High"] if d == 1 else c["Low"]
        contrario = c["Low"] if d == 1 else c["High"]
        if (contrario - stop) * d <= 0:                       # stop (o pareggio/trailing) toccato
            return incassato + resto * stop
        if not preso and (favorevole - tp1) * d >= 0:          # TP1: chiude metà
            incassato, resto, preso = 0.5 * tp1, 0.5, True
            nuovo = entry if trailing is None else favorevole - d * trailing
            stop = nuovo if (nuovo - stop) * d > 0 else stop
            if trailing is None and (favorevole - tp) * d >= 0:
                return incassato + resto * tp
            continue
        if preso and trailing is None and (favorevole - tp) * d >= 0:
            return incassato + resto * tp
        if preso and trailing is not None:
            nuovo = favorevole - d * trailing
            if (nuovo - stop) * d > 0:
                stop = nuovo
    return incassato + resto * future_df.iloc[-1]["Close"]


# ── Output (CORRETTO) ─────────────────────────────────────────────────────────
def print_results(results):
    print("\n" + "═" * 72)
    print(f" RISULTATI BACKTEST — Capitale iniziale: €{CAPITAL:.0f}")
    print("═" * 72)
    print(f"{'Strategia':<28} {'Trade':>6} {'Open':>5} {'Win%':>6} {'PF':>6} "
          f"{'MaxDD':>7} {'Rend%':>7} {'Cap.€':>8}")
    print("─" * 72)
    for r in results:
        if r is None:
            continue
        print(f"{r['label']:<28} {r['trades']:>6} {r['open']:>5} {r['win_rate']:>5.1f}% "
              f"{r['pf']:>6.2f} {r['max_dd']:>6.1f}% {r['return']:>6.1f}% "
              f"{r['final_cap']:>8.0f}€")
    print("─" * 72)
    print("\nLegenda:")
    print(" PF = profitti netti / perdite nette su tutti i trade, costi inclusi")
    print(" Open = trade chiusi senza toccare stop né target (a fine sessione; nel backtest trend: uscita per tempo)")
    print(" MaxDD = drawdown massimo % dal capitale iniziale")
    print(" Rend% = rendimento totale sul periodo testato")
    print("\n⚠️ Con pochi trade (meno di ~100) il PF non è statisticamente affidabile.")
    print("⚠️ Costi: spread in % del valore della posizione (schermata/KID Revolut). Stress test: COSTI_X=2.")
    print("⚠️ Fai sempre paper trading prima del denaro reale.\n")


# ── ORB su azioni singole (stessa logica del bot live) ───────────────────────
# Per CAT e AVGO: stesse regole dell'ORB S&P500 con i parametri di
# strategies._check_orb_azione: OR fino a 3 × ATR, stop massimo in % del prezzo,
# controlli 10:00–14:30 ET (candele 09:45–14:00), spread azioni.
def backtest_orb_azione(ticker, label, max_risk_pct=0.05, permetti_short=True, gestione="semplice"):
    from strategies import ULTIMI_INGRESSI_AZIONI_ET
    return backtest_orb_sp500(
        label, ticker=ticker, costo=COSTS["AZIONI"], or_mult=3.0, max_risk_pct=max_risk_pct,
        permetti_short=permetti_short, primo_controllo=time(10, 0), simbolo="🏭", gestione=gestione,
        ultimo_controllo=lambda d, chiusura: min(ULTIMI_INGRESSI_AZIONI_ET, chiusura))


# ═════════════════════════════════════════════════════════════════════════════
# RITRACCIAMENTO NEL TREND — S&P500 GIORNALIERO (RSI a 2 giorni)
#
# Idea classica di "mean reversion nel trend": nei mercati rialzisti i cali brevi
# e violenti tendono a rientrare in pochi giorni.
#   Trend:    chiusura sopra la media a 200 giorni
#   Ingresso: RSI(2) < soglia (default 10) alla chiusura → compra all'APERTURA
#             del giorno dopo (nessun lookahead, c'è il rischio gap)
#   Uscita:   chiusura sopra la media a 5 giorni | stop = 3 × ATR(14) | max 10 giorni
#   Solo long. Rischio per trade = RISK_PCT del capitale (size dallo stop).
#
# ⚠️ Costi: vedi le costanti qui sotto (derivate dal KID Revolut dei CFD su indici).
# ⚠️ Non ho risultati reali: lancia `python3 backtest.py trend` e valuta tu.
# ═════════════════════════════════════════════════════════════════════════════
# Costi Revolut — fonti: schermata ordine CFD S&P 500 e KID CFD indici / azioni / materie prime (28/04/2026)
#  Spread andata+ritorno, % del valore della posizione (il KID lo conta una volta per apri+chiudi):
#   - S&P 500 (schermata): 0,27$ su 1.441,89$ di esposizione ≈ 0,0187%
#   - KID esempio: indici 0,0042% | azioni 0,0394% | materie prime 0,0375%
#  Commissione notturna LONG = posizione × (tasso base + mark-up Revolut 3%) / 365:
#   - S&P 500 (schermata): 0,27$ su 1.441,89$ al giorno ≈ 0,0187% ≈ 6,8% annuo → tasso base ≈ 3,8%
#   - Oro (schermata XAU:CFD): 0,26$ su 1.785,82$ al giorno ≈ 0,0146% ≈ 5,3% annuo (margine 5%)
#   - KID esempio: indici/azioni 0,0182% al giorno ≈ 6,64% | materie prime 0,0164% ≈ 6,0%
#   - Il weekend è coperto triplicando la commissione una volta a settimana: equivale ai giorni
#     di calendario, come calcolato qui. Gli short ricevono circa tasso base − 3% (non usato: solo long).
# ⚠️ Spread e tasso variano per strumento, orario e nel tempo: ri-controlla nell'app.
COSTO_SPREAD_PCT = COSTS["SP500"]                          # ≈0,02% andata e ritorno


def _trades_pullback(df, rsi_soglia=10, usa_filtro_trend=True, atr_stop=3.0, max_giorni=10,
                     uscita_apertura_dopo=False):
    d = df[["Open", "High", "Low", "Close"]].copy()
    d["sma200"] = d["Close"].rolling(200).mean()
    d["sma5"] = d["Close"].rolling(5).mean()
    d["rsi2"] = rsi(d["Close"], 2)
    d["atr"] = atr_calc(d, 14)
    d = d.dropna()

    O, L, C = d["Open"].values, d["Low"].values, d["Close"].values
    S5, S200, R2, A = d["sma5"].values, d["sma200"].values, d["rsi2"].values, d["atr"].values
    dates = d.index
    n = len(d)

    trades = []
    i = 0
    while i < n - 1:
        trend_ok = (C[i] > S200[i]) if usa_filtro_trend else True
        if trend_ok and R2[i] < rsi_soglia:
            e = i + 1                          # ingresso all'apertura del giorno dopo
            entry = O[e]
            stop = entry - atr_stop * A[i]
            exit_j, ex, motivo = None, None, None
            for j in range(e, n):
                if O[j] <= stop:               # gap sotto lo stop: esce all'apertura
                    ex, motivo = O[j], "stop"
                elif L[j] <= stop:             # stop toccato durante il giorno
                    ex, motivo = stop, "stop"
                elif C[j] > S5[j]:             # rientro: chiusura sopra la media a 5 giorni
                    ex, motivo = C[j], "uscita"
                elif (j - e + 1) >= max_giorni:
                    ex, motivo = C[j], "tempo"
                else:
                    continue
                exit_j = j
                break
            differita = False
            if exit_j is None:
                exit_j, ex, motivo = n - 1, C[n - 1], "fine dati"
            elif uscita_apertura_dopo and motivo in ("uscita", "tempo") and exit_j + 1 < n:
                # In live il segnale di uscita arriva a mercato chiuso: si esce all'apertura dopo
                exit_j, ex, differita = exit_j + 1, O[exit_j + 1], True
            trades.append({"entry_date": dates[e], "exit_date": dates[exit_j],
                           "entry": entry, "stop": stop, "exit": ex, "motivo": motivo,
                           "giorni": exit_j - e + 1, "signal_date": dates[i]})
            # Prossimo segnale: dal giorno dopo l'evento di uscita. Con l'uscita all'apertura
            # del giorno dopo, quel giorno stesso può già dare un nuovo segnale in chiusura
            # (come fa il bot).
            i = exit_j if differita else exit_j + 1
        else:
            i += 1
    return trades, dates[0], dates[-1], C[0], C[-1]


# Azioni singole in CFD: spread ≈ 0,0394% (KID azioni, esempio a 254$) + commissione di trading
# 0,25% a esecuzione (estratto conto Revolut): 0,54% andata+ritorno. Finanziamento come per gli indici.
COSTI_AZIONI = {"spread": COSTS["AZIONI"], "finanz": FINANZIAMENTO_ANNUO}


def _metriche_trades(trades, label, costo_spread=None, finanz=None):
    costo_spread = COSTO_SPREAD_PCT if costo_spread is None else costo_spread
    finanz = FINANZIAMENTO_ANNUO if finanz is None else finanz
    if not trades:
        return None
    capital = CAPITAL
    pnl_list, caps, giorni, r_list, stop_n, tempo_n = [], [], [], [], 0, 0
    for t in trades:
        dist = t["entry"] - t["stop"]
        if dist <= 0:
            continue
        size = capital * RISK_PCT / dist
        giorni_cal = max((t["exit_date"] - t["entry_date"]).days, 0)
        costo = size * t["entry"] * (costo_spread + finanz * giorni_cal / 365)
        pnl = (t["exit"] - t["entry"]) * size - costo
        r_list.append(pnl / (capital * RISK_PCT))
        capital += pnl
        pnl_list.append(pnl); caps.append(capital); giorni.append(t["giorni"])
        stop_n += t["motivo"] == "stop"
        tempo_n += t["motivo"] == "tempo"
    if not pnl_list:
        return None
    s = pd.Series(pnl_list)
    gross_p = s[s > 0].sum()
    gross_l = abs(s[s <= 0].sum())
    equity = pd.concat([pd.Series([CAPITAL]), pd.Series(caps)], ignore_index=True)
    peak = equity.cummax()
    return {"label": label, "trades": len(s), "open": int(tempo_n),
            "win_rate": (s > 0).mean() * 100,
            "pf": gross_p / gross_l if gross_l > 0 else float("inf"),
            "max_dd": ((equity - peak) / peak * 100).min(),
            "return": (capital - CAPITAL) / CAPITAL * 100, "final_cap": capital,
            "giorni_medi": sum(giorni) / len(giorni), "stop": int(stop_n),
            "r_medio": sum(r_list) / len(r_list)}


def backtest_pullback(ticker, nome, start="1993-01-01", costo_spread=None, finanz=None):
    """Ritracciamento nel trend su qualsiasi titolo/indice giornaliero."""
    print(f"⏳ Backtest RITRACCIAMENTO NEL TREND ({nome} giornaliero)...")
    df = get_data(ticker, "max", "1d")
    if df is None:
        return None
    if getattr(df.index, "tz", None) is not None:
        df.index = df.index.tz_localize(None)
    df = df[df.index >= start]

    trades, d0, d1, c0, c1 = _trades_pullback(df)
    if not trades:
        print("  Nessun trade")
        return None

    cs = COSTO_SPREAD_PCT if costo_spread is None else costo_spread
    fz = FINANZIAMENTO_ANNUO if finanz is None else finanz

    # Dati "da parte": primo 70% del periodo = sviluppo, ultimo 30% = verifica
    taglio = d0 + (d1 - d0) * 0.7
    ins = [t for t in trades if t["entry_date"] < taglio]
    oos = [t for t in trades if t["entry_date"] >= taglio]

    def M(tr, lab, k=1.0):
        return _metriche_trades(tr, lab, cs * k, fz * k)

    risultati = [
        M(ins, "Sviluppo (70%) RSI2<10"),
        M(oos, "VERIFICA (30%) RSI2<10"),
        M(_trades_pullback(df, rsi_soglia=5)[0], "Soglia 5 (tutto)"),
        M(_trades_pullback(df, rsi_soglia=15)[0], "Soglia 15 (tutto)"),
        M(_trades_pullback(df, usa_filtro_trend=False)[0], "Senza filtro SMA200"),
        M(trades, "Tutto, costi x2", 2.0),
        M(trades, "Tutto, costi x3", 3.0),
        M(_trades_pullback(df, uscita_apertura_dopo=True)[0], "Uscita apertura dopo (live)"),
    ]
    risultati = [r for r in risultati if r is not None]

    print(f"\n━━━━━━━━━━━━ {nome} ({ticker}) ━━━━━━━━━━━━")
    print_results(risultati)
    print(f"Periodo: {d0:%Y-%m-%d} → {d1:%Y-%m-%d}  |  Taglio sviluppo/verifica: {taglio:%Y-%m-%d}")
    print(f"Costi usati: spread {cs * 100:.3f}% a trade + finanziamento {fz * 100:.1f}% annuo (da schermata/KID Revolut: ri-controlla nell'app)")
    print(f"Buy & hold sullo stesso periodo: {(c1 / c0 - 1) * 100:+.0f}% (senza leva né costi)")
    for r in risultati:
        print(f" {r['label']:<28} giorni medi {r['giorni_medi']:.1f} | uscite per stop {r['stop']} | per tempo {r['open']}")
    print("\nCome leggere: conta la riga VERIFICA. Le righe soglia 5/15 e 'senza filtro' mostrano")
    print("se il risultato è stabile; le righe 'costi x2/x3' mostrano quanto regge se i costi")
    print("reali sono più alti del previsto. Se il PF scende sotto ~1.1 con costi x2, è fragile.")
    print("Rischio 1% per trade; i gap sui risultati trimestrali sono nei dati ma NON evitati.\n")
    return risultati


def backtest_pullback_sp500():
    return backtest_pullback("^GSPC", "S&P 500")


def backtest_pullback_azioni():
    return [
        backtest_pullback("CAT", "Caterpillar", costo_spread=COSTI_AZIONI["spread"], finanz=COSTI_AZIONI["finanz"]),
        backtest_pullback("AVGO", "Broadcom", costo_spread=COSTI_AZIONI["spread"], finanz=COSTI_AZIONI["finanz"]),
    ]


# ═════════════════════════════════════════════════════════════════════════════
# STRATEGIE DEL BOT 1, 2, 4, 5 — VWAP Reversal Oro, London Sweep Oro,
# Kumo Rider Oro 4H, Kumo Rider Nasdaq 1H
# Esegui con: python3 backtest.py bot
#
# Stesse regole di strategies.py, valutate candela per candela solo con i dati
# già chiusi (nessun lookahead). Uscita: stop o target toccati sulle candele
# successive; altrimenti chiusura forzata (intraday alle 21:45 italiane, swing
# dopo un numero massimo di candele) → colonna "Open".
# Pausa tra segnali nella stessa direzione come nel bot (4h VWAP, 12h London e
# Kumo Oro, 8h Kumo Nasdaq).
#
# Semplificazioni (vedi anche i limiti in docs/BACKTEST.md):
#  - prezzi del future COMEX (GC=F) per l'oro, come il bot;
#  - London Sweep: tutta la posizione a target o stop (il bot suggerisce TP1 al 50%
#    e trailing di $4, non simulati);
#  - Kumo: chikou = chiusura attuale > chiusura di 26 candele prima (regola
#    Ichimoku standard); swing senza commissione notturna;
#  - filtro notizie non applicato;
#  - se nella stessa candela si toccano stop e target, conta lo stop (prudente).
# ⚠️ Dati Yahoo: 15 minuti solo per ~60 giorni → VWAP e London Sweep hanno pochi trade.
# ═════════════════════════════════════════════════════════════════════════════
def _indice_roma(df):
    if df.index.tz is None:
        df.index = df.index.tz_localize("UTC")
    df.index = df.index.tz_convert(ROME_TZ)
    return df


def _pausa_ok(ultimi, direzione, ts, ore):
    """Pausa del bot: stessa direzione non riproposta prima di `ore` ore."""
    prec = ultimi.get(direzione)
    return prec is None or (ts - prec) >= pd.Timedelta(hours=ore)


def _uscita_intraday(df, i, direzione, sl, tp, fine=time(21, 45)):
    """Candele dopo la i-esima, fino alle 21:45 italiane dello stesso giorno."""
    giorno = df.index[i].date()
    dopo = df.iloc[i + 1:]
    dopo = dopo[(dopo.index.date == giorno) & (dopo.index.time < fine)]
    return _forward_exit(dopo, direzione, sl, tp)


def _uscita_swing(df, i, direzione, sl, tp, max_candele):
    return _forward_exit(df.iloc[i + 1:i + 1 + max_candele], direzione, sl, tp)


def backtest_vwap_reversal_oro(ticker="GC=F", label="🟡 VWAP REVERSAL ORO", costo=None, dividi=False):
    print(f"⏳ Backtest {label} (15min, ~60 giorni)...")
    df = get_data(ticker, "60d", "15m")
    if df is None:
        return None
    df = _indice_roma(df)
    df["rsi14"] = rsi(df["Close"], 14)
    df["atr14"] = atr_calc(df, 14)
    giorni = df.index.date
    vw, up, dn = [], [], []
    for d in pd.unique(giorni):
        g = df[giorni == d]
        tp_ = (g["High"] + g["Low"] + g["Close"]) / 3
        v = (tp_ * g["Volume"]).cumsum() / g["Volume"].cumsum()
        sd = np.sqrt(((tp_ - v) ** 2 * g["Volume"]).cumsum() / g["Volume"].cumsum())
        vw.append(v); up.append(v + 2 * sd); dn.append(v - 2 * sd)
    df["vwap"] = pd.concat(vw).reindex(df.index)
    df["vb2u"] = pd.concat(up).reindex(df.index)
    df["vb2d"] = pd.concat(dn).reindex(df.index)
    df = df.dropna()

    signals, ultimi = [], {}
    for i in range(1, len(df) - 1):
        curr, prev = df.iloc[i], df.iloc[i - 1]
        ts = df.index[i]
        if not (time(8, 0) <= ts.time() <= time(21, 15)):    # come il bot
            continue
        entry, a = curr["Close"], curr["atr14"]
        sig = None
        if entry < curr["vb2d"] and curr["rsi14"] < 35 and curr["Close"] > prev["Close"]:
            sl, tp = entry - 1.2 * a, curr["vwap"]
            if (tp - entry) >= 1.5 * (entry - sl):
                sig = (1, sl, tp)
        elif entry > curr["vb2u"] and curr["rsi14"] > 65 and curr["Close"] < prev["Close"]:
            sl, tp = entry + 1.2 * a, curr["vwap"]
            if (entry - tp) >= 1.5 * (sl - entry):
                sig = (-1, sl, tp)
        if sig is None or not _pausa_ok(ultimi, sig[0], ts, 4):
            continue
        uscita = _uscita_intraday(df, i, sig[0], sig[1], sig[2])
        if uscita is None:
            continue
        ultimi[sig[0]] = ts
        signals.append({"entry": entry, "sl": sig[1], "tp": sig[2], "direction": sig[0],
                        "next_close": uscita, "ts": ts})
    if not signals:
        print("  Nessun segnale")
        return None
    return _risultato(signals, COSTS["GOLD"] if costo is None else costo, label, dividi)


def backtest_london_sweep_oro(gestione="semplice", label="🟡 LONDON SWEEP ORO"):
    """gestione="tp1": metà chiusa al target (range asiatico) e trailing di $4 sul resto,
    usata solo nel confronto "python3 backtest.py tp1" (i messaggi indicano solo stop e target)."""
    print("⏳ Backtest LONDON SWEEP ORO (15min, ~60 giorni)...")
    df = get_data("GC=F", "60d", "15m")
    if df is None:
        return None
    df = _indice_roma(df)
    df["sma20"] = df["Close"].rolling(20).mean()
    df["atr14"] = atr_calc(df, 14)
    df = df.dropna()

    signals = []
    for d in sorted(set(df.index.date)):
        oggi = df[df.index.date == d]
        asia = oggi[(oggi.index.time >= time(6, 0)) & (oggi.index.time < time(8, 0))]
        if len(asia) < 3:
            continue
        asia_low, asia_high = asia["Low"].min(), asia["High"].max()
        # Il bot valuta le candele chiuse con inizio 08:15–09:30: controlla ogni 15 minuti
        # tra 08:00 e 10:00, la 08:00 non è mai l'ultima chiusa con 3 candele in finestra,
        # e la 09:45 si chiude dopo le 10:00, quando il controllo è già fuori finestra.
        for ts in oggi.index:
            if not (time(8, 15) <= ts.time() <= time(9, 30)):
                continue
            i = df.index.get_loc(ts)
            if i < 4:
                continue
            curr = df.iloc[i]
            depth = asia_low - curr["Low"]
            if not (2.0 <= depth <= 5.0) or curr["Close"] <= asia_low:
                continue
            if df["sma20"].iloc[i] - df["sma20"].iloc[i - 3] > 0.5:
                continue
            entry = curr["Close"]
            sl, tp = curr["Low"] - 3.0, asia_high
            risk = entry - sl
            if risk <= 0 or risk > 15:
                continue
            if gestione == "tp1":
                dopo = df.iloc[i + 1:]
                dopo = dopo[(dopo.index.date == ts.date()) & (dopo.index.time < time(21, 45))]
                uscita = _uscita_tp1(dopo, 1, entry, sl, tp, tp1=tp, trailing=4.0)
            else:
                uscita = _uscita_intraday(df, i, 1, sl, tp)
            if uscita is None:
                continue
            signals.append({"entry": entry, "sl": sl, "tp": tp, "direction": 1,
                            "next_close": uscita, "ts": ts, "esatto": gestione == "tp1"})
            break      # pausa 12h: al massimo un segnale al giorno
    if not signals:
        print("  Nessun segnale")
        return None
    return simulate(pd.DataFrame(signals), COSTS["GOLD"], label)


def _segnali_kumo(df, filtro_orario=None, pausa_ore=12, max_candele=60):
    """Kumo Rider: incrocio Tenkan/Kijun + prezzo oltre la nuvola + RSI + chikou.
    df già con indice italiano. filtro_orario(ts) -> bool sulle candele valutabili."""
    h, l, c = df["High"], df["Low"], df["Close"]
    df = df.copy()
    df["t_sen"] = (h.rolling(9).max() + l.rolling(9).min()) / 2
    df["k_sen"] = (h.rolling(26).max() + l.rolling(26).min()) / 2
    df["s_a"] = ((df["t_sen"] + df["k_sen"]) / 2).shift(26)
    df["s_b"] = ((h.rolling(52).max() + l.rolling(52).min()) / 2).shift(26)
    df["c_26"] = c.shift(26)              # chikou: chiusura di 26 candele prima
    df["rsi14"] = rsi(c, 14)
    df["atr14"] = atr_calc(df, 14)
    df = df.dropna()

    signals, ultimi = [], {}
    for i in range(1, len(df) - 1):
        curr, prev = df.iloc[i], df.iloc[i - 1]
        ts = df.index[i]
        if filtro_orario and not filtro_orario(ts):
            continue
        top, bot = max(curr["s_a"], curr["s_b"]), min(curr["s_a"], curr["s_b"])
        up = prev["t_sen"] <= prev["k_sen"] and curr["t_sen"] > curr["k_sen"]
        dn = prev["t_sen"] >= prev["k_sen"] and curr["t_sen"] < curr["k_sen"]
        entry, a = curr["Close"], curr["atr14"]
        sig = None
        if (up and entry > top and 40 < curr["rsi14"] < 65 and entry > curr["c_26"]
                and curr["t_sen"] > curr["s_a"] and curr["t_sen"] > curr["s_b"]):
            sl = curr["k_sen"] - 0.3 * a
            if entry - sl > 0:
                sig = (1, sl, entry + 2.0 * (entry - sl))
        elif (dn and entry < bot and 35 < curr["rsi14"] < 60 and entry < curr["c_26"]
                and curr["t_sen"] < curr["s_a"] and curr["t_sen"] < curr["s_b"]):
            sl = curr["k_sen"] + 0.3 * a
            if sl - entry > 0:
                sig = (-1, sl, entry - 2.0 * (sl - entry))
        if sig is None or not _pausa_ok(ultimi, sig[0], ts, pausa_ore):
            continue
        uscita = _uscita_swing(df, i, sig[0], sig[1], sig[2], max_candele)
        if uscita is None:
            continue
        ultimi[sig[0]] = ts
        signals.append({"entry": entry, "sl": sig[1], "tp": sig[2], "direction": sig[0],
                        "next_close": uscita, "ts": ts})
    return signals


def backtest_kumo_oro_4h(ticker="GC=F", label="🟡 KUMO RIDER ORO 4H", costo=None, dividi=False):
    print(f"⏳ Backtest {label} (~2 anni)...")
    df_1h = get_data(ticker, "2y", "1h")
    if df_1h is None:
        return None
    df = resample_4h(_indice_roma(df_1h))
    # uscita forzata dopo 60 candele 4H (~10 giorni di borsa)
    signals = _segnali_kumo(df, pausa_ore=12, max_candele=60)
    if not signals:
        print("  Nessun segnale")
        return None
    return _risultato(signals, COSTS["GOLD"] if costo is None else costo, label, dividi)


def backtest_kumo_nasdaq_1h():
    print("⏳ Backtest KUMO RIDER NASDAQ 1H (~2 anni)...")
    df = get_data("^NDX", "2y", "1h")
    if df is None:
        return None
    df = _indice_roma(df)

    def orario(ts):
        # Il bot controlla alle :32 di ogni ora fino alle 15:35 di New York, subito dopo la
        # chiusura delle candele orarie (:30): valuta le candele con inizio 09:30–14:30.
        t = ts.tz_convert(ET_TZ).time()
        return time(9, 30) <= t <= time(15, 0)
    # uscita forzata dopo 70 candele 1H (~10 sedute)
    signals = _segnali_kumo(df, filtro_orario=orario, pausa_ore=8, max_candele=70)
    if not signals:
        print("  Nessun segnale")
        return None
    return simulate(pd.DataFrame(signals), COSTS["NASDAQ"], "🔵 KUMO RIDER NASDAQ 1H")


# Strumenti nuovi (dall'elenco dei CFD Revolut), decisi PRIMA di vedere i risultati.
# Ogni strategia gira solo su strumenti simili a quello per cui è nata.
NUOVI_STRUMENTI = {
    "orb": [("^DJI", "US 30"), ("^RUT", "US Small Cap 2000")],      # ^RUT con i volumi di IWM
    "trend": [("^DJI", "US 30"), ("^RUT", "US Small Cap 2000"), ("^NDX", "Nasdaq 100")],
    "vwap": [("SI=F", "Argento"), ("PL=F", "Platino")],
    "kumo": [("SI=F", "Argento"), ("PL=F", "Platino"), ("CL=F", "Petrolio WTI"),
             ("BZ=F", "Petrolio Brent"), ("ZN=F", "Treasury 10 anni")],
}
# Criteri per passare in "solo registro": almeno 30 trade, PF ≥ 1,2 su tutto il periodo,
# PF > 1 in entrambe le metà (o nella verifica 30% per il trend) e PF > 1,1 con costi x2.
MIN_TRADE, MIN_PF = 30, 1.2


COSTO_NUOVI = {"^DJI": COSTS["SP500"], "^RUT": COSTS["SP500"], "^NDX": COSTS["NASDAQ"]}  # resto: 0,04%


def _esito(tutto, meta1, meta2, x2):
    """Promosso se rispetta tutti i criteri; altrimenti il primo motivo per cui non passa."""
    if tutto is None or tutto["trades"] < MIN_TRADE:
        return f"❌ pochi trade ({0 if tutto is None else tutto['trades']})"
    if tutto["pf"] < MIN_PF:
        return f"❌ PF {tutto['pf']:.2f}"
    if meta1 is None or meta2 is None or meta1["pf"] <= 1 or meta2["pf"] <= 1:
        return "❌ non regge in entrambe le metà"
    if x2 is None or x2["pf"] <= 1.1:
        return "❌ fragile con costi x2"
    return "✅ candidato al solo registro"


def backtest_nuovi_strumenti():
    """Strategie del bot sugli strumenti nuovi (python3 backtest.py nuovi)."""
    righe, esiti = [], []
    prove = ([("ORB", t, n, lambda t, n, c, d: backtest_orb_sp500(f"ORB {n}", ticker=t, costo=c, dividi=d,
                                                                   volume_da="IWM" if t == "^RUT" else None))
              for t, n in NUOVI_STRUMENTI["orb"]]
             + [("VWAP", t, n, lambda t, n, c, d: backtest_vwap_reversal_oro(t, f"VWAP {n}", c, d))
                for t, n in NUOVI_STRUMENTI["vwap"]]
             + [("KUMO 4H", t, n, lambda t, n, c, d: backtest_kumo_oro_4h(t, f"KUMO 4H {n}", c, d))
                for t, n in NUOVI_STRUMENTI["kumo"]])
    for nome, t, n, f in prove:
        costo = COSTO_NUOVI.get(t, COSTS["WTI"])
        r = f(t, n, costo, True)
        if not r:
            esiti.append((f"{nome} {n}", "❌ nessun segnale"))
            continue
        x2 = f(t, n, costo * 2, False)
        righe += [x for x in r if x is not None]
        esiti.append((f"{nome} {n}", _esito(*r, x2)))

    for t, n in NUOVI_STRUMENTI["trend"]:
        costo = COSTO_NUOVI.get(t, COSTS["WTI"])
        r = backtest_pullback(t, n, costo_spread=costo)
        if not r:
            esiti.append((f"TREND {n}", "❌ nessun trade"))
            continue
        per = {x["label"]: x for x in r}
        sv, ve = per.get("Sviluppo (70%) RSI2<10"), per.get("VERIFICA (30%) RSI2<10")
        tutto = {**sv, "trades": sv["trades"] + ve["trades"]} if sv and ve else None
        if tutto:
            tutto["pf"] = min(sv["pf"], ve["pf"])        # prudente: il peggiore dei due periodi
        esiti.append((f"TREND {n}", _esito(tutto, sv, ve, per.get("Tutto, costi x2"))))

    print_results(righe)
    print("━━━━━━━━━━━━ ESITO (criteri decisi prima dei risultati) ━━━━━━━━━━━━")
    print(f"Almeno {MIN_TRADE} trade, PF ≥ {MIN_PF}, PF > 1 in entrambe le metà del periodo")
    print("(per il trend: sviluppo 70% e verifica 30%), PF > 1,1 con costi x2.\n")
    for nome, e in esiti:
        print(f" {nome:<28} {e}")
    return esiti


# ═════════════════════════════════════════════════════════════════════════════
# ORDINE LIMITE — conviene entrare con un limite al prezzo del segnale?
# Esegui con: python3 backtest.py limite
# Prende i segnali del backtest normale e simula cosa succede DOPO con candele da 5 minuti
# (Yahoo le dà per 60 giorni), da quando puoi inserire l'ordine:
#  - ORB: messaggio 2 minuti dopo la chiusura della candela → ordine dalle +5 minuti;
#  - VWAP oro: messaggio 12 minuti dopo (ritardo dei dati dell'oro) → ordine dalle +15 minuti.
# Confronta: prezzo del segnale (teorico, come il backtest), a mercato in quel momento, oppure ordine limite al prezzo del segnale valido
# 15 minuti, 30 minuti, 1 ora o fino a fine sessione. Stop e target dopo l'esecuzione.
# Risultati in R al netto dello spread; i segnali non eseguiti valgono 0.
# ═════════════════════════════════════════════════════════════════════════════
def _segnali_di(fn):
    """Segnali (ts, direzione, entry, sl, tp) che fn() passa a simulate()."""
    global simulate
    presi, orig = {}, simulate

    def cattura(sdf, cost, label):
        presi["df"] = sdf
        return orig(sdf, cost, label)
    simulate = cattura
    try:
        fn()
    finally:
        simulate = orig
    sdf = presi.get("df")
    return [] if sdf is None else list(sdf[["ts", "direction", "entry", "sl", "tp"]].itertuples(index=False))


MODI_LIMITE = [("mercato", "apertura"), ("limite 15m", ("limite", 3)), ("limite 30m", ("limite", 6)),
               ("limite 1h", ("limite", 12)), ("limite sessione", ("limite", None))]
# nome, backtest, ticker, costo, minuti di attesa, fine sessione (ora italiana o ET)
STRATEGIE_LIMITE = {
    "ORB S&P500": (backtest_orb_sp500, "^GSPC", COSTS["SP500"], 5, ("et", time(15, 45))),
    "ORB CAT": (lambda: backtest_orb_azione("CAT", "ORB CAT", max_risk_pct=0.03), "CAT", COSTS["AZIONI"], 5,
                ("et", time(15, 45))),
    "ORB AVGO": (lambda: backtest_orb_azione("AVGO", "ORB AVGO", max_risk_pct=0.04), "AVGO", COSTS["AZIONI"], 5,
                 ("et", time(15, 45))),
    "VWAP ORO": (backtest_vwap_reversal_oro, "GC=F", COSTS["GOLD"], 15, ("it", time(21, 45))),
}


def _r_ingressi(nome, modi):
    """{modo: (lista degli R dei trade eseguiti, numero di segnali)} per la strategia `nome`
    di STRATEGIE_LIMITE, oppure None senza dati. Modo None = entrata teorica al segnale."""
    fn, ticker, costo, attesa, (fuso, fine) = STRATEGIE_LIMITE[nome]
    segnali = _segnali_di(fn)
    m5 = get_data(ticker, "60d", "5m")
    if not segnali or m5 is None:
        return None
    if m5.index.tz is None:
        m5.index = m5.index.tz_localize("UTC")
    tz = ET_TZ if fuso == "et" else ROME_TZ
    m5.index = m5.index.tz_convert(tz)
    base = []        # (d, entry, sl, tp, candele da quando si può inserire l'ordine, dalla chiusura)
    for ts, d, entry, sl, tp in segnali:
        chiusa = ts.tz_convert(tz) + pd.Timedelta(minutes=15)
        sessione = m5[(m5.index.date == chiusa.date()) & (m5.index.time < fine)]
        dopo = sessione[sessione.index >= chiusa + pd.Timedelta(minutes=attesa)]
        if len(dopo):
            base.append((d, entry, sl, tp, dopo, sessione[sessione.index >= chiusa]))
    risultati = {}
    for m, e in modi:
        rr = []
        for d, entry, sl, tp, dopo, da_chiusura in base:
            if e is None:          # teorico: entrata esatta alla chiusura della candela
                fatto = (entry, sl, tp, _forward_exit(da_chiusura, d, sl, tp))
            else:
                fatto = _simula_ingresso(dopo, d, entry, sl, tp, e)
            if fatto is None or fatto[3] is None:
                continue
            px, s2, _, uscita = fatto
            rischio = abs(px - s2)
            if rischio > 0:
                rr.append(((uscita - px) * d - px * costo * MOLTIPLICATORE_COSTI) / rischio)
        risultati[m] = (rr, len(base))
    return risultati


def confronto_limite():
    print(f"\n{'Strategia':<12} {'Ingresso':<16} {'Eseguiti':>9} {'PF':>6} {'R/trade':>8} {'R/segnale':>10}")
    for nome in STRATEGIE_LIMITE:
        risultati = _r_ingressi(nome, [("prezzo segnale", None)] + MODI_LIMITE)
        if risultati is None:
            print(f"{nome:<12} dati non disponibili")
            continue
        for m, (rr, n) in risultati.items():
            vinti = sum(r for r in rr if r > 0)
            persi = -sum(r for r in rr if r <= 0)
            pf = vinti / persi if persi > 0 else float("inf")
            media = sum(rr) / len(rr) if rr else 0
            per_segnale = sum(rr) / n if n else 0
            print(f"{nome:<12} {m:<16} {len(rr):>4}/{n:<4} {pf:>6.2f} {media:>+8.2f} {per_segnale:>+10.2f}")
    print("\nR/segnale = risultato medio per messaggio ricevuto (i segnali non eseguiti valgono 0).")
    print("Con candele da 5 minuti: se in una candela si toccano limite e stop, conta lo stop.")
    print("Il London Sweep non è incluso: troppo pochi segnali (7) per un confronto.")


# ═════════════════════════════════════════════════════════════════════════════
# TP1 — conviene chiudere metà al TP1? Esegui con: python3 backtest.py tp1
# Confronta, sugli stessi segnali, "solo stop e target" con la gestione dei messaggi:
#  - ORB: metà al TP1 (1,5R), stop a pareggio sul resto, target 2,5R;
#  - London Sweep: metà al target (range asiatico), trailing di $4 sul resto.
# Ogni metà paga metà spread (costo totale uguale). Stessi dati, stesse regole di ingresso.
# ═════════════════════════════════════════════════════════════════════════════
def confronto_tp1():
    coppie = [
        ("ORB S&P500", lambda g: backtest_orb_sp500(f"ORB S&P500 {g}", gestione=g, dividi=True)),
        ("ORB CAT", lambda g: backtest_orb_azione("CAT", f"ORB CAT {g}", max_risk_pct=0.03, gestione=g)),
        ("ORB AVGO", lambda g: backtest_orb_azione("AVGO", f"ORB AVGO {g}", max_risk_pct=0.04, gestione=g)),
        ("LONDON SWEEP", lambda g: backtest_london_sweep_oro(g, f"🟡 LONDON {g}")),
    ]
    risultati = []
    for _, f in coppie:
        for g in ("semplice", "tp1"):
            r = f(g)
            risultati += r if isinstance(r, list) else [r]
    print_results([r for r in risultati if r is not None])
    print("Righe 'semplice' = solo stop e target (come il backtest del bot). Righe 'tp1' = gestione")
    print("suggerita nei messaggi. Per l'ORB S&P500 anche le due metà del periodo.")
    print("R medio a trade:")
    for r in risultati:
        if r is not None:
            print(f"  {r['label']:<28} {r['r_medio']:+.2f} R")


# ═════════════════════════════════════════════════════════════════════════════
# R ATTESO A TRADE — per il confronto nel resoconto del sabato (registro.py)
# Esegui con: python3 backtest.py r_attesi   e copia il risultato in
# strategie_config.R_ATTESO. Risultato medio di un trade in R, al netto dei costi.
# ═════════════════════════════════════════════════════════════════════════════
def _r_pullback(ticker, start, costo_spread=None):
    df = get_data(ticker, "max", "1d")
    if df is None:
        return None
    if getattr(df.index, "tz", None) is not None:
        df.index = df.index.tz_localize(None)
    trades = _trades_pullback(df[df.index >= start], uscita_apertura_dopo=True)[0]
    return _metriche_trades(trades, ticker, costo_spread=costo_spread)


def _r_vwap_limite():
    """VWAP Oro con ordine limite valido 1 ora (come il messaggio): R medio dei soli trade
    eseguiti, come li conta il registro (i non eseguiti non hanno R)."""
    risultati = _r_ingressi("VWAP ORO", [("limite 1h", ("limite", 12))])
    if risultati is None or not risultati["limite 1h"][0]:
        return None
    rr = risultati["limite 1h"][0]
    return {"r_medio": sum(rr) / len(rr), "trades": len(rr)}


def r_attesi():
    from datetime import date
    calcoli = {
        "vwap_gold": _r_vwap_limite,
        "london_sweep": backtest_london_sweep_oro,
        "orb_sp500": backtest_orb_sp500,
        "kumo_gold_4h": backtest_kumo_oro_4h,
        "kumo_nasdaq": backtest_kumo_nasdaq_1h,
        "orb_cat": lambda: backtest_orb_azione("CAT", "ORB CAT", max_risk_pct=0.03),
        "orb_avgo": lambda: backtest_orb_azione("AVGO", "ORB AVGO", max_risk_pct=0.04),
        "pullback_sp500": lambda: _r_pullback("^GSPC", "1993-01-01"),
        "pullback_nasdaq": lambda: _r_pullback("^NDX", "1985-01-01"),
        "pullback_avgo": lambda: _r_pullback("AVGO", "2010-01-01", COSTI_AZIONI["spread"]),
    }
    righe = []
    for chiave, f in calcoli.items():
        r = f()
        if r is not None:
            righe.append(f'    "{chiave}": ({r["r_medio"]:.2f}, {r["trades"]}),')
    print(f"\n# python3 backtest.py r_attesi — {date.today():%d/%m/%Y}")
    print("R_ATTESO = {   # strategia: (R medio a trade al netto dei costi, trade nel backtest)")
    print("\n".join(righe))
    print("}")


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "orb":
        print("🔍 ORB S&P500 — 60 giorni dati (varianti: backtest_sperimentale.py orb)...\n")
        print_results([r for r in [backtest_orb_sp500("ORB BASE (attuale)")] if r is not None])
    elif len(sys.argv) > 1 and sys.argv[1] == "trend":
        backtest_pullback_sp500()
    elif len(sys.argv) > 1 and sys.argv[1] == "trend_azioni":
        backtest_pullback_azioni()
    elif len(sys.argv) > 1 and sys.argv[1] == "bot":
        print("🔍 Backtest delle strategie 1, 2, 4, 5 del bot...\n")
        results = [
            backtest_vwap_reversal_oro(),
            backtest_london_sweep_oro(),
            backtest_kumo_oro_4h(),
            backtest_kumo_nasdaq_1h(),
        ]
        print_results([r for r in results if r is not None])
    elif len(sys.argv) > 1 and sys.argv[1] == "nuovi":
        backtest_nuovi_strumenti()
    elif len(sys.argv) > 1 and sys.argv[1] == "azioni":
        print("🔍 Backtest ORB su azioni singole — circa 60 giorni di dati...\n")
        results = [
            backtest_orb_azione("CAT", "ORB CAT", max_risk_pct=0.03),
            backtest_orb_azione("AVGO", "ORB AVGO", max_risk_pct=0.04),
        ]
        print_results([r for r in results if r is not None])
    elif len(sys.argv) > 1 and sys.argv[1] == "limite":
        confronto_limite()
    elif len(sys.argv) > 1 and sys.argv[1] == "tp1":
        confronto_tp1()
    elif len(sys.argv) > 1 and sys.argv[1] == "r_attesi":
        r_attesi()
    else:
        print(__doc__)
