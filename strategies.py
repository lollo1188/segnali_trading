"""
STRATEGIE DI TRADING
1. VWAP Reversal Oro 15min — intraday (backtest 60 giorni: PF 1,71 su 10 trade, campione troppo piccolo)
2. London Liquidity Sweep Oro — intraday (backtest 60 giorni: PF 0,69 su 8 trade)
3. ORB S&P500 15min — intraday (backtest 60 giorni: PF 1,40 su 59 trade, campione piccolo)
4. Kumo Rider Oro 4H — swing overnight OK (backtest 2 anni: PF 0,83 su 10 trade)
5. Kumo Rider Nasdaq 1H — swing overnight OK (backtest 2 anni: 5 trade, tutti in perdita)
6. ORB Anthropic PBC (ANT) 15min — intraday (SPERIMENTALE: storico troppo breve per un backtest)
7. ORB Caterpillar CAT 15min — intraday (non validata: usa backtest.py azioni)
8. ORB Broadcom AVGO 15min — intraday (non validata: usa backtest.py azioni)
9-10. Ritracciamento nel trend giornaliero S&P 500 e AVGO — solo long
     (backtest: S&P 500 PF ≈1,43, AVGO PF 1,39–1,77; vantaggio piccolo)

I PF scritti in passato per le strategie 1-5 (1.84, 1.55, 1.40, 1.62, 1.51) non
erano confermati da nessuno script del repository e sono stati tolti. Risultati
attuali: `python3 backtest.py bot` (1, 2, 4, 5) e `python3 backtest.py orb` (3).
`python3 verifica_backtest.py` controlla che il bot e il backtest diano gli stessi segnali.

Orari: le strategie USA (ORB, Kumo Nasdaq, ritracciamento) usano l'ORA DI NEW YORK,
così restano agganciate all'apertura di Wall Street anche nelle settimane in cui
l'ora legale USA ed europea non coincidono (marzo e fine ottobre/inizio novembre).
Le strategie sull'oro restano in ora italiana (sessione europea).
"""
import logging
from datetime import datetime, time, timedelta
from typing import Optional

import numpy as np
import pandas as pd
import yfinance as yf
import pytz

logger = logging.getLogger(__name__)

ROME_TZ = pytz.timezone("Europe/Rome")
ET_TZ = pytz.timezone("America/New_York")

from strategie_config import (  # noqa: E402,F401  (simboli usati anche da main.py)
    TICKER_GOLD, TICKER_SP500, TICKER_NASDAQ, TICKER_ANT, TICKER_CAT, TICKER_AVGO,
    FINESTRA_VWAP_ORO, RANGE_ASIATICO, FINESTRA_LONDON,
    APERTURA_USA_ET, ULTIMI_INGRESSI_AZIONI_ET,
    INIZIO_ORB_SP500_ET, INIZIO_ORB_AZIONI_ET, CANDELE_KUMO_NASDAQ_ET, MINUTI_CANDELA,
    interruttore_da_env)
from news_filter import chiusura_intraday_et as _chiusura_del_giorno  # noqa: E402


# ── Orari di New York (costanti in strategie_config.py) ───────────────────────
def chiusura_intraday_et(giorno=None) -> time:
    """Ora (New York) entro cui chiudere le intraday USA (default: oggi): 15:45, 12:45
    nelle mezze sedute. Calcolo in news_filter.chiusura_intraday_et."""
    return _chiusura_del_giorno(giorno or adesso_et().date())


def ultimi_ingressi_azioni_et(giorno=None) -> time:
    """Ultimo controllo per gli ORB su azioni: 14:30 ET, o prima nelle mezze sedute."""
    return min(ULTIMI_INGRESSI_AZIONI_ET, chiusura_intraday_et(giorno))


def adesso_et() -> datetime:
    return datetime.now(ET_TZ)


def adesso_it() -> datetime:
    return datetime.now(ROME_TZ)


def in_orario_et(inizio: time, fine: time, ora: Optional[datetime] = None) -> bool:
    """True se l'ora di New York (adesso, o `ora`) è tra inizio e fine compresi."""
    t = (ora.astimezone(ET_TZ) if ora else adesso_et()).time()
    return inizio <= t <= fine


def ora_it(t_et: time, giorno=None) -> str:
    """Ora di New York -> 'HH:MM' italiana per il giorno indicato (default oggi)."""
    d = giorno or adesso_et().date()
    return ET_TZ.localize(datetime.combine(d, t_et)).astimezone(ROME_TZ).strftime("%H:%M")


def vwap_giornaliero(df: pd.DataFrame, fuso=None, bande: bool = False):
    """VWAP che riparte ogni giorno, con il giorno contato nel fuso indicato: ET_TZ per gli
    indici USA (giorno di borsa di New York), ROME_TZ per l'oro. fuso=None: le date
    dell'indice così come sono. Con bande=True ritorna (vwap, banda +2σ, banda −2σ)."""
    giorni = (df.index if fuso is None else df.index.tz_convert(fuso)).date
    vw, su, giu = [], [], []
    for d in pd.unique(giorni):
        g = df[giorni == d]
        tp = (g["High"] + g["Low"] + g["Close"]) / 3
        v = (tp * g["Volume"]).cumsum() / g["Volume"].cumsum()
        vw.append(v)
        if bande:
            std = np.sqrt(((tp - v) ** 2 * g["Volume"]).cumsum() / g["Volume"].cumsum())
            su.append(v + 2 * std)
            giu.append(v - 2 * std)
    vwap = pd.concat(vw).reindex(df.index)
    if not bande:
        return vwap
    return vwap, pd.concat(su).reindex(df.index), pd.concat(giu).reindex(df.index)



# ── Download dati ─────────────────────────────────────────────────────────────
# Salute dei dati: per ogni strumento e intervallo ("GC=F · 15m"), download falliti di fila,
# ultimo download riuscito e chiusura dell'ultima candela intraday ricevuta. avvisi.py la
# controlla e avvisa su Telegram se Yahoo non risponde o se risponde con dati fermi.
# Per intervallo perché Yahoo può mancare un intervallo e non un altro (30/12/2026: oro a
# 15 minuti vuoto, a 1 ora regolare): un solo stato per strumento nascondeva il problema.
SALUTE_DATI: dict = {}


def chiave_salute(ticker: str, interval: str) -> str:
    return f"{ticker} · {interval}"


def ticker_di(chiave: str) -> str:
    """Il ticker da una chiave di SALUTE_DATI ("GC=F · 15m" -> "GC=F")."""
    return chiave.split(" · ")[0]


# Ripiego: il 30/12/2026 Yahoo ha restituito 0 candele dell'oro a 15 minuti chiedendo 1, 3 o 5
# giorni, ma dati regolari chiedendo 7 giorni. Con troppe poche candele su un periodo breve,
# il bot richiede 7 giorni e tiene solo le ultime sedute del periodo chiesto.
PERIODI_BREVI = {"1d": 1, "2d": 2, "3d": 3, "4d": 4, "5d": 5}
PERIODO_RIPIEGO = "7d"
MIN_CANDELE = 30
# solo intraday: fine dell'ultima candela, per gli avvisi sui dati fermi (avvisi.py)
_MINUTI_INTERVALLO = {k: m for k, m in MINUTI_CANDELA.items() if m < 1440}


def _segna_download(ticker: str, ok: bool, errore: str = "",
                    df: Optional[pd.DataFrame] = None, interval: str = "") -> None:
    s = SALUTE_DATI.setdefault(chiave_salute(ticker, interval),
                               {"fallimenti": 0, "ultimo_ok": None, "errore": "", "ultima_candela": None})
    if ok:
        s["fallimenti"] = 0
        s["ultimo_ok"] = datetime.now(ROME_TZ)
        if df is not None and len(df) and interval in _MINUTI_INTERVALLO:
            fine = (df.index[-1] + pd.Timedelta(minutes=_MINUTI_INTERVALLO[interval])).to_pydatetime()
            if s.get("ultima_candela") is None or fine > s["ultima_candela"]:
                s["ultima_candela"] = fine
    else:
        s["fallimenti"] += 1
        s["errore"] = errore


def ultime_sedute(df: pd.DataFrame, n: int) -> pd.DataFrame:
    """Le candele delle ultime n sedute (giorni di calendario nel fuso dei dati di Yahoo,
    come fa Yahoo con period="5d")."""
    giorni = sorted(set(df.index.date))[-n:]
    return df[pd.Index(df.index.date).isin(giorni)]


def _ripiego(ticker: str, period: str, interval: str) -> Optional[pd.DataFrame]:
    """Periodo breve con troppe poche candele: le stesse sedute prese da 7 giorni."""
    if period not in PERIODI_BREVI or interval not in _MINUTI_INTERVALLO:
        return None
    try:
        lungo = yf.Ticker(ticker).history(period=PERIODO_RIPIEGO, interval=interval, auto_adjust=True)
    except Exception as e:
        logger.warning(f"Ripiego {ticker} {interval}: {type(e).__name__}")
        return None
    if lungo is None or len(lungo) == 0:
        return None
    df = ultime_sedute(lungo, PERIODI_BREVI[period])
    if len(df) < MIN_CANDELE:
        return None
    logger.warning(f"[dati] {ticker} {interval}: Yahoo vuoto con {period}, uso le stesse sedute da "
                   f"{PERIODO_RIPIEGO} ({len(df)} candele)")
    return df


def get_data(ticker: str, period: str, interval: str) -> Optional[pd.DataFrame]:
    try:
        t = yf.Ticker(ticker)
        df = t.history(period=period, interval=interval, auto_adjust=True)
        if df is None or len(df) < MIN_CANDELE:
            df = _ripiego(ticker, period, interval)
        if df is None or len(df) < MIN_CANDELE:
            logger.warning(f"Dati insufficienti per {ticker}")
            _segna_download(ticker, False, "dati insufficienti", interval=interval)
            return None
        if df.index.tz is None:
            df.index = df.index.tz_localize("UTC")
        df.index = df.index.tz_convert(ROME_TZ)
        _segna_download(ticker, True, df=df, interval=interval)
        return df.dropna()
    except Exception as e:
        logger.error(f"Errore download {ticker}: {e}")
        _segna_download(ticker, False, f"{type(e).__name__}: {e}"[:200], interval=interval)
        return None


def misura_ritardo(ticker: str, ora: Optional[datetime] = None) -> Optional[float]:
    """Minuti di ritardo dei dati Yahoo: ora attuale − fine dell'ultima candela da 1 minuto.
    None se Yahoo non restituisce candele."""
    try:
        df = yf.Ticker(ticker).history(period="1d", interval="1m", auto_adjust=True)
    except Exception as e:
        logger.warning(f"Ritardo {ticker}: {type(e).__name__}")
        return None
    if df is None or len(df) == 0:
        return None
    ultima = df.index[-1]
    if ultima.tzinfo is None:
        ultima = ultima.tz_localize("UTC")
    fine = ultima + pd.Timedelta(minutes=1)
    ora = ora or datetime.now(ROME_TZ)
    return max(0.0, (pd.Timestamp(ora) - fine).total_seconds() / 60)


def get_last_price(ticker: str) -> Optional[float]:
    """Ultimo prezzo disponibile (candele da 1 minuto, poi 5), per misurare lo
    slittamento rispetto all'entry del segnale. None se non disponibile."""
    for interval in ("1m", "5m"):
        try:
            df = yf.Ticker(ticker).history(period="1d", interval=interval, auto_adjust=True)
            if df is not None and len(df) > 0:
                return float(df["Close"].dropna().iloc[-1])
        except Exception as e:
            logger.warning(f"Prezzo attuale {ticker} ({interval}): {type(e).__name__}")
    return None


# ── Indicatori ────────────────────────────────────────────────────────────────

def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False).mean()


def rsi(s: pd.Series, n: int = 14) -> pd.Series:
    d = s.diff()
    g = d.clip(lower=0).ewm(span=n, adjust=False).mean()
    l = (-d.clip(upper=0)).ewm(span=n, adjust=False).mean()
    return 100 - 100 / (1 + g / l.replace(0, np.nan))


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    h, l, c = df["High"], df["Low"], df["Close"]
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    return tr.ewm(span=n, adjust=False).mean()


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n).mean()


def ichimoku(df: pd.DataFrame, tenkan=9, kijun=26, senkou_b=52, disp=26):
    h, l = df["High"], df["Low"]
    t_sen = (h.rolling(tenkan).max() + l.rolling(tenkan).min()) / 2
    k_sen = (h.rolling(kijun).max() + l.rolling(kijun).min()) / 2
    s_a = ((t_sen + k_sen) / 2).shift(disp)
    s_b = ((h.rolling(senkou_b).max() + l.rolling(senkou_b).min()) / 2).shift(disp)
    chikou = df["Close"].shift(-disp)   # ⚠️ guarda nel futuro: non usarlo per i segnali
    return t_sen, k_sen, s_a, s_b, chikou


def resample_4h(df: pd.DataFrame) -> pd.DataFrame:
    """Candele da 4 ore su una griglia fissa in UTC (00, 04, 08... UTC, cioè 01, 05, 09... ora
    italiana d'inverno e 02, 06, 10... d'estate), nel fuso dell'indice ricevuto.
    Fino al 31/12/2026 la griglia partiva dalla mezzanotte italiana del primo giorno dei dati:
    con l'ora legale si spostava di un'ora a seconda della stagione di quel giorno, quindi
    due volte l'anno nel bot (che scarica 2 anni di candele orarie) e nei backtest a seconda
    della data d'inizio."""
    fuso = df.index.tz
    utc = df.tz_convert("UTC") if fuso is not None else df
    out = utc.resample("4h", origin="epoch").agg({
        "Open": "first", "High": "max",
        "Low": "min", "Close": "last", "Volume": "sum"
    }).dropna()
    return out.tz_convert(fuso) if fuso is not None else out


def fmt(value, decimals: int = 2) -> str:
    try:
        return f"{float(value):.{decimals}f}"
    except Exception:
        return str(value)


def chiusura_candela(ts, minutes: int) -> datetime:
    """Orario di chiusura della candela (per il registro dei segnali)."""
    return (ts + pd.Timedelta(minutes=minutes)).tz_convert(ROME_TZ).to_pydatetime()


def candele_segnale(df: pd.DataFrame, ts, n: int = 14) -> list:
    """Ultime n candele fino a quella del segnale (inclusa), come liste [apertura, massimo,
    minimo, chiusura]: servono al grafico allegato al messaggio (grafico.py)."""
    fino = df.loc[:ts].tail(n)
    return [[float(r["Open"]), float(r["High"]), float(r["Low"]), float(r["Close"])]
            for _, r in fino.iterrows()]


def candle_label(ts, minutes: int) -> str:
    """Orario CET della candela su cui si basa il segnale, es. '16:15–16:30 CET'.
    ts = timestamp di APERTURA della candela (curr.name), minutes = durata."""
    start = ts.tz_convert(ROME_TZ)
    end = start + pd.Timedelta(minutes=minutes)
    return f"{start:%H:%M}–{end:%H:%M} CET"


# ══════════════════════════════════════════════════════════════════════════════
# STRATEGIA 1 — VWAP REVERSAL ORO 15min (backtest: PF 1,71 su 10 trade, non dimostrata)
# Intraday — chiusura entro 21:45 CET
# Prezzo esteso oltre +2σ/−2σ VWAP + RSI estremo + candela di inversione
# ══════════════════════════════════════════════════════════════════════════════

def indicatori_vwap(df: pd.DataFrame) -> pd.DataFrame:
    """Indicatori del VWAP Reversal: RSI14, ATR14, VWAP del giorno (ora italiana) con bande ±2σ."""
    df = df.copy()
    df["rsi14"] = rsi(df["Close"], 14)
    df["atr14"] = atr(df, 14)
    df["vwap"], df["vb2u"], df["vb2d"] = vwap_giornaliero(df, ROME_TZ, bande=True)
    return df.dropna()


def regola_vwap(curr: pd.Series, prev: pd.Series) -> Optional[tuple]:
    """Regola d'ingresso del VWAP Reversal Oro, la stessa per bot e backtest.
    LONG: chiusura sotto la banda −2σ, RSI < 35, candela in rialzo rispetto alla precedente.
    SHORT: chiusura sopra la banda +2σ, RSI > 65, candela in ribasso.
    Stop a 1,2 ATR, target al VWAP; scartato se il target vale meno di 1,5 volte il rischio.
    Ritorna (lato, stop, target) oppure None."""
    entry, a = curr["Close"], curr["atr14"]
    if entry < curr["vb2d"] and curr["rsi14"] < 35 and curr["Close"] > prev["Close"]:
        lato = 1
    elif entry > curr["vb2u"] and curr["rsi14"] > 65 and curr["Close"] < prev["Close"]:
        lato = -1
    else:
        return None
    sl, tp = entry - lato * 1.2 * a, curr["vwap"]
    if (tp - entry) * lato < 1.5 * (entry - sl) * lato:
        return None
    return lato, sl, tp


def check_vwap_reversal_gold() -> Optional[dict]:
    df = get_data(TICKER_GOLD, period="5d", interval="15m")
    if df is None or len(df) < 40:
        return None
    df = indicatori_vwap(df)
    if len(df) < 3:
        return None

    # Usa [-2] = ultima candela CHIUSA, [-1] è ancora in formazione.
    last_cet = df.index[-2].tz_convert(ROME_TZ)
    if not (FINESTRA_VWAP_ORO[0] <= last_cet.time() <= FINESTRA_VWAP_ORO[1]):
        return None

    curr = df.iloc[-2]
    segnale = regola_vwap(curr, df.iloc[-3])
    if segnale is None:
        return None
    lato, sl, tp = segnale
    motivo = ("Prezzo sotto VWAP -2σ | RSI {:.0f} | Rimbalzo iniziato" if lato > 0
              else "Prezzo sopra VWAP +2σ | RSI {:.0f} | Inversione").format(curr["rsi14"])
    return {
        "strategia": f"{'🟡' if lato > 0 else '🔴'} VWAP REVERSAL ORO",
        "ordine": "limite",
        "asset": "Oro (future COMEX GC)",
        "prezzi_future": True,
        "timeframe": "15min",
        "direzione": "LONG" if lato > 0 else "SHORT",
        "entry": fmt(curr["Close"]),
        "sl": fmt(sl),
        "tp": fmt(tp),
        "rr": "~1.8:1",
        "candela": candle_label(curr.name, 15),
        "candela_fine": chiusura_candela(curr.name, 15),
        "candele": candele_segnale(df, curr.name),
        "note": f"{motivo} | Chiudi entro 21:45"
    }


# ══════════════════════════════════════════════════════════════════════════════
# STRATEGIA 2 — LONDON LIQUIDITY SWEEP ORO (backtest: PF 0,69 su 8 trade)
# Intraday — finestra 08:00-10:00 CET
# Falso breakdown del range asiatico 06:00-08:00 → entrata LONG
# ══════════════════════════════════════════════════════════════════════════════

def regola_london(curr: pd.Series, asia_low: float, asia_high: float,
                  pendenza_sma: float) -> Optional[tuple]:
    """Regola d'ingresso del London Sweep Oro (solo LONG), la stessa per bot e backtest.
    curr = candela chiusa; pendenza_sma = SMA20 di curr meno SMA20 di 3 candele prima.
    Sweep: minimo tra 2 e 5 $ sotto il minimo asiatico e chiusura di nuovo sopra; SMA20
    piatta o in discesa (≤ 0,5 $); stop 3 $ sotto il minimo della candela, target il
    massimo asiatico; rischio massimo 15 $. Ritorna (1, stop, target) oppure None."""
    if not (2.0 <= asia_low - curr["Low"] <= 5.0) or curr["Close"] <= asia_low:
        return None
    if pendenza_sma > 0.5:                      # SMA20 piatta o in discesa (trapped shorts)
        return None
    entry = curr["Close"]
    sl, tp = curr["Low"] - 3.0, asia_high
    risk = entry - sl
    if risk <= 0 or risk > 15:
        return None
    return 1, sl, tp


def check_london_sweep_gold() -> Optional[dict]:
    df = get_data(TICKER_GOLD, period="3d", interval="15m")
    if df is None or len(df) < 20:
        return None

    df["sma20"] = sma(df["Close"], 20)
    df["atr14"] = atr(df, 14)
    df = df.dropna()

    now_cet = adesso_it()
    if not (FINESTRA_LONDON[0] <= now_cet.time() <= FINESTRA_LONDON[1]):
        return None

    today = now_cet.date()
    today_df = df[df.index.date == today]

    # Range asiatico 06:00-08:00 CET
    asia = today_df[(today_df.index.time >= RANGE_ASIATICO[0]) &
                    (today_df.index.time < RANGE_ASIATICO[1])]
    if len(asia) < 3:
        return None

    asia_low = asia["Low"].min()
    asia_high = asia["High"].max()

    # Ultime 2 candele nella finestra operativa
    window = today_df[(today_df.index.time >= FINESTRA_LONDON[0]) &
                      (today_df.index.time <= now_cet.time())]
    if len(window) < 3:
        return None

    # Usa [-2] = ultima candela chiusa, [-1] è ancora in formazione
    curr = window.iloc[-2]
    segnale = regola_london(curr, asia_low, asia_high,
                            df["sma20"].iloc[-2] - df["sma20"].iloc[-5])
    if segnale is None:
        return None
    _, sl, tp = segnale
    entry = curr["Close"]
    return {
        "strategia": "🟡 LONDON SWEEP ORO",
        "asset": "Oro (future COMEX GC)",
        "prezzi_future": True,
        "timeframe": "15min",
        "direzione": "LONG",
        "entry": fmt(entry),
        "sl": fmt(sl),
        "tp": fmt(tp),
        "rr": f"1:{(tp-entry)/(entry-sl):.1f}",
        "candela": candle_label(curr.name, 15),
        "candela_fine": chiusura_candela(curr.name, 15),
        "candele": candele_segnale(df, curr.name),
        "note": f"Sweep ${asia_low - curr['Low']:.2f} sotto range asiatico | Reclaim"
    }


# ══════════════════════════════════════════════════════════════════════════════
# STRATEGIA 3 — ORB S&P500 15min (backtest 60 giorni: PF 1,40 su 59 trade, non dimostrata)
# Intraday — OR = prima candela 09:30 ET (15:30 italiane), ingressi 09:45-15:45 ET
# ══════════════════════════════════════════════════════════════════════════════

def regola_orb(curr, prev, or_high: float, or_low: float, *, atr_buf: float = 0.1,
               rsi_long: float = 52, rsi_short: float = 48, short_ok: bool = True,
               max_risk_pct: Optional[float] = None, rr: float = 2.5):
    """Regola d'ingresso dell'ORB, la stessa per bot e backtest.
    curr = candela chiusa, prev = quella prima (con atr14, rsi14, ema20, vwap).
    LONG: chiusura oltre OR high + atr_buf × ATR, sopra il VWAP, EMA20 crescente, RSI > rsi_long;
    stop al più lontano tra OR low e 2 ATR. SHORT speculare (solo se short_ok).
    Scarta stop nulli o più larghi di max_risk_pct del prezzo. Target a rr × rischio.
    Ritorna (lato, stop, target) oppure None."""
    entry, a = curr["Close"], curr["atr14"]
    if (entry > or_high + atr_buf * a and entry > curr["vwap"] and
            curr["ema20"] > prev["ema20"] and curr["rsi14"] > rsi_long):
        lato, sl = 1, max(or_low, entry - 2.0 * a)
    elif (short_ok and entry < or_low - atr_buf * a and entry < curr["vwap"] and
            curr["ema20"] < prev["ema20"] and curr["rsi14"] < rsi_short):
        lato, sl = -1, min(or_high, entry + 2.0 * a)
    else:
        return None
    risk = (entry - sl) * lato
    if risk <= 0 or (max_risk_pct is not None and risk / entry > max_risk_pct):
        return None
    return lato, sl, entry + lato * rr * risk


def _check_orb(ticker: str, nome: str, asset: str, *, inizio: time, fine, or_max_atr: float,
               short_ok: bool = True, max_risk_pct: Optional[float] = None,
               solo_dati_freschi: bool = False, nota_extra: str = "") -> Optional[dict]:
    """ORB 15 min comune a indice e azioni. OR = prima candela 09:30 ET.
    inizio/fine: finestra (ora di New York) in cui cercare ingressi; `fine(giorno)` ritorna l'ora.
    or_max_atr: salta il giorno se l'OR è più ampio di N × ATR medio del giorno.
    max_risk_pct: stop massimo in % del prezzo (None = nessun limite).
    solo_dati_freschi: la candela deve essere di oggi e chiusa da meno di 25 minuti."""
    df = get_data(ticker, period="5d", interval="15m")
    if df is None or len(df) < 40:
        return None

    df["atr14"] = atr(df, 14)
    df["rsi14"] = rsi(df["Close"], 14)
    df["ema20"] = ema(df["Close"], 20)

    # VWAP giornaliero (giorno di borsa USA)
    df["vwap"] = vwap_giornaliero(df, ET_TZ)
    df = df.dropna()
    if len(df) < 3:
        return None

    now_et = adesso_et()
    chiusura = chiusura_intraday_et(now_et.date())        # 15:45 ET, 12:45 nelle mezze sedute
    if not in_orario_et(inizio, fine(now_et.date()), now_et):
        return None

    # Usa [-2] = ultima candela chiusa, [-1] è ancora in formazione
    curr = df.iloc[-2]
    prev = df.iloc[-3]

    # Dati freschi: la candela deve essere di oggi e chiusa da poco.
    # Evita segnali su dati vecchi (festivi, mezze sedute, ritardi di Yahoo).
    if solo_dati_freschi:
        fine_candela = curr.name + pd.Timedelta(minutes=15)
        if (curr.name.tz_convert(ET_TZ).date() != now_et.date()
                or (now_et - fine_candela) > pd.Timedelta(minutes=25)):
            return None

    today_df = df[df.index.tz_convert(ET_TZ).date == now_et.date()]

    # Opening Range: prima candela 09:30 ET
    or_bar = today_df[today_df.index.tz_convert(ET_TZ).time == APERTURA_USA_ET]
    if len(or_bar) == 0:
        return None

    or_high = or_bar["High"].iloc[0]
    or_low = or_bar["Low"].iloc[0]

    # Salta se OR troppo ampio
    if or_high - or_low > or_max_atr * today_df["atr14"].mean():
        return None

    segnale = regola_orb(curr, prev, or_high, or_low, short_ok=short_ok, max_risk_pct=max_risk_pct)
    if segnale is None:
        return None
    lato, sl, tp2 = segnale
    entry = curr["Close"]
    motivo = (f"Breakout OR high {fmt(or_high)} | Sopra VWAP" if lato > 0
              else f"Breakout sotto OR low {fmt(or_low)} | Sotto VWAP")
    chiudi = ora_it(chiusura, now_et.date())
    extra = f"{nota_extra} | " if nota_extra else ""
    return {
        "strategia": f"{'🟢' if lato > 0 else '🔴'} {nome}",
        "asset": asset,
        "timeframe": "15min",
        "direzione": "LONG" if lato > 0 else "SHORT",
        "entry": fmt(entry),
        "sl": fmt(sl),
        "tp": fmt(tp2),
        "rr": "1:2.5",
        "candela": candle_label(curr.name, 15),
        "candela_fine": chiusura_candela(curr.name, 15),
        "candele": candele_segnale(df, curr.name),
        "chiudi_entro": chiudi,
        "note": f"{motivo} | {extra}Chiudi entro {chiudi}"
    }


def check_orb_sp500() -> Optional[dict]:
    return _check_orb(TICKER_SP500, "ORB S&P500", "S&P 500",
                      inizio=INIZIO_ORB_SP500_ET, fine=chiusura_intraday_et, or_max_atr=2.5)


# ══════════════════════════════════════════════════════════════════════════════
# STRATEGIA 4 — KUMO RIDER ORO 4H (backtest: PF 0,83 su 10 trade)
# Swing — overnight OK se segnale forte
# Ichimoku 9/26/52 + RSI 40-65
# ══════════════════════════════════════════════════════════════════════════════

def indicatori_kumo(df: pd.DataFrame) -> pd.DataFrame:
    """Colonne del Kumo Rider (Ichimoku 9/26/52, chikou, RSI14, ATR14), senza le righe incomplete.
    Usata dal bot e dal backtest (backtest._segnali_kumo): stesse regole per costruzione."""
    df = df.copy()
    df["t_sen"], df["k_sen"], df["s_a"], df["s_b"], _ = ichimoku(df)
    # Chikou (regola standard): chiusura attuale contro quella di 26 candele prima.
    # NON usare il chikou "spostato nel futuro" (Close.shift(-26)): per le candele
    # recenti è vuoto, dropna() le scarta e il bot valuterebbe una candela di 27
    # periodi fa (errore corretto il 27/11/2026).
    df["c_26"] = df["Close"].shift(26)
    df["rsi14"] = rsi(df["Close"], 14)
    df["atr14"] = atr(df, 14)
    return df.dropna()


def regola_kumo(curr: pd.Series, prev: pd.Series) -> Optional[tuple]:
    """Kumo Rider sulla candela chiusa curr (prev = quella prima): (direzione, stop, target)
    con direzione 1 = LONG e −1 = SHORT, oppure None.
    Incrocio Tenkan/Kijun + prezzo oltre la nuvola + RSI + chikou; stop = Kijun ∓ 0,3 ATR,
    target a 2R."""
    top, bot = max(curr["s_a"], curr["s_b"]), min(curr["s_a"], curr["s_b"])
    cross_up = prev["t_sen"] <= prev["k_sen"] and curr["t_sen"] > curr["k_sen"]
    cross_dn = prev["t_sen"] >= prev["k_sen"] and curr["t_sen"] < curr["k_sen"]
    entry, a = curr["Close"], curr["atr14"]
    if (cross_up and entry > top and 40 < curr["rsi14"] < 65 and entry > curr["c_26"]
            and curr["t_sen"] > curr["s_a"] and curr["t_sen"] > curr["s_b"]):
        sl = curr["k_sen"] - 0.3 * a
        return (1, sl, entry + 2.0 * (entry - sl)) if entry - sl > 0 else None
    if (cross_dn and entry < bot and 35 < curr["rsi14"] < 60 and entry < curr["c_26"]
            and curr["t_sen"] < curr["s_a"] and curr["t_sen"] < curr["s_b"]):
        sl = curr["k_sen"] + 0.3 * a
        return (-1, sl, entry - 2.0 * (sl - entry)) if sl - entry > 0 else None
    return None


def _check_kumo(df: Optional[pd.DataFrame], *, minuti: int, nome: str, simbolo_long: str,
                campi: dict, avviso_long: str = "≥ 1.5", orario=None) -> Optional[dict]:
    """Segnale Kumo Rider sull'ultima candela chiusa di df (candele da `minuti`).
    campi = asset, timeframe ed eventuali altri campi del messaggio;
    orario(ts) -> bool: candele valutabili (None = tutte)."""
    if df is None or len(df) < 60:
        return None
    df = indicatori_kumo(df)
    if len(df) < 4:
        return None
    # Usa [-2] = ultima candela chiusa, [-1] è ancora in formazione
    if orario and not orario(df.index[-2]):
        return None
    curr, prev = df.iloc[-2], df.iloc[-3]
    segnale = regola_kumo(curr, prev)
    if segnale is None:
        return None
    d, sl, tp = segnale
    rsi_txt = f"RSI {curr['rsi14']:.0f}"
    if d == 1:
        note = f"Tenkan cross Kijun | Sopra nuvola | {rsi_txt} | ⚠️ Overnight OK se R:R {avviso_long}"
    else:
        note = f"Tenkan cross Kijun al ribasso | Sotto nuvola | {rsi_txt} | ⚠️ Overnight OK se R:R ≥ 1.5"
    return {
        "strategia": f"{simbolo_long if d == 1 else '🔴'} {nome}",
        **campi,
        "direzione": "LONG" if d == 1 else "SHORT",
        "entry": fmt(curr["Close"]),
        "sl": fmt(sl),
        "tp": fmt(tp),
        "rr": "1:2",
        "candela": candle_label(curr.name, minuti),
        "candela_fine": chiusura_candela(curr.name, minuti),
        "candele": candele_segnale(df, curr.name),
        "note": note,
    }


def check_kumo_gold_4h() -> Optional[dict]:
    df_1h = get_data(TICKER_GOLD, period="2y", interval="1h")
    if df_1h is None or len(df_1h) < 100:
        return None
    return _check_kumo(resample_4h(df_1h), minuti=240, nome="KUMO RIDER ORO 4H", simbolo_long="🟡",
                       campi={"asset": "Oro (future COMEX GC)", "prezzi_future": True,
                              "timeframe": "4H (swing)"},
                       avviso_long="≥ 1.5 già raggiunto")


# ══════════════════════════════════════════════════════════════════════════════
# STRATEGIA 5 — KUMO RIDER NASDAQ 1H (backtest: 5 trade, tutti in perdita)
# Swing — overnight OK se segnale forte
# Ichimoku 9/26/52 + RSI 40-65 + filtro orario 09:30-15:00 ET (15:30-21:00 italiane)
# ══════════════════════════════════════════════════════════════════════════════

def check_kumo_nasdaq_1h() -> Optional[dict]:
    return _check_kumo(get_data(TICKER_NASDAQ, period="2y", interval="1h"), minuti=60,
                       nome="KUMO RIDER NASDAQ 1H", simbolo_long="🔵",
                       campi={"asset": "Nasdaq 100", "timeframe": "1H (swing)"},
                       orario=lambda ts: in_orario_et(*CANDELE_KUMO_NASDAQ_ET, ts))


# ══════════════════════════════════════════════════════════════════════════════
# STRATEGIE 6-8 — ORB SU AZIONI SINGOLE (ANT, CAT, AVGO) 15min
# Intraday — OR = prima candela 09:30 ET, ingressi 10:00-14:30 ET (16:00-20:30 italiane)
#
# Stessa logica dell'ORB S&P500, con adattamenti ai titoli singoli:
#  - OR più largo ammesso (3.0 × ATR invece di 2.5)
#  - stop massimo in % del prezzo (ANT 5%, AVGO 4%, CAT 3%) — valori arbitrari
#  - dati freschi: candela di oggi e chiusa da meno di 25 minuti
#
# ⚠️ Parametri NON validati.
#   ANT: quotata dal 19/11/2026, storico di poche sedute → backtest non significativo.
#   CAT, AVGO: puoi provare `python3 backtest.py azioni` (circa 60 giorni di dati).
# Giorni dei risultati trimestrali: bloccati in automatico SE la data è in
#   UTILI di news_filter.py (gap e volatilità anomali). Aggiorna il calendario.
# Short: ANT disattivato per default (CAT/AVGO attivi). Variabili Railway:
#   ANT_ABILITA_SHORT, CAT_ABILITA_SHORT, AVGO_ABILITA_SHORT  = 1/0 (anche sì/no, true/false)
# ══════════════════════════════════════════════════════════════════════════════

ANT_ABILITA_SHORT = interruttore_da_env("ANT_ABILITA_SHORT", False)
CAT_ABILITA_SHORT = interruttore_da_env("CAT_ABILITA_SHORT", True)
AVGO_ABILITA_SHORT = interruttore_da_env("AVGO_ABILITA_SHORT", True)


def _check_orb_azione(ticker: str, nome: str, asset: str, short_ok: bool,
                      max_risk_pct: float, nota_extra: str) -> Optional[dict]:
    return _check_orb(ticker, nome, asset, inizio=INIZIO_ORB_AZIONI_ET, fine=ultimi_ingressi_azioni_et,
                      or_max_atr=3.0, short_ok=short_ok, max_risk_pct=max_risk_pct,
                      solo_dati_freschi=True, nota_extra=nota_extra)


def check_orb_ant() -> Optional[dict]:
    return _check_orb_azione(
        TICKER_ANT, "ORB ANTHROPIC PBC (ANT)", "Anthropic PBC (ANT)", ANT_ABILITA_SHORT, 0.05,
        "⚠️ Titolo IPO recente: gap e volatilità elevati, strategia NON testata")


def check_orb_cat() -> Optional[dict]:
    return _check_orb_azione(
        TICKER_CAT, "ORB CATERPILLAR (CAT)", "Caterpillar (CAT)", CAT_ABILITA_SHORT, 0.03,
        "⚠️ Strategia non validata | giorni degli utili bloccati solo se in calendario")


def check_orb_avgo() -> Optional[dict]:
    return _check_orb_azione(
        TICKER_AVGO, "ORB BROADCOM (AVGO)", "Broadcom (AVGO)", AVGO_ABILITA_SHORT, 0.04,
        "⚠️ Strategia non validata | giorni degli utili bloccati solo se in calendario")


# ══════════════════════════════════════════════════════════════════════════════
# STRATEGIE 9-10 — RITRACCIAMENTO NEL TREND GIORNALIERO (S&P 500, AVGO)
# Segnale a fine seduta USA, ingresso all'APERTURA del giorno dopo. SOLO LONG.
#   Trend:   chiusura sopra la media a 200 giorni
#   Ingresso: RSI(2) < 10 alla chiusura
#   Uscita:  chiusura sopra la media a 5 giorni | stop = 3 × ATR(14) | max 10 giorni
# Stesse regole di `python3 backtest.py trend` / `trend_azioni`.
# ⚠️ Il bot NON conosce le tue posizioni: segue una posizione TEORICA dal segnale
#    e ti manda un promemoria serale. La posizione teorica è salvata su file (stato.py).
# ⚠️ Nel backtest l'uscita avviene alla chiusura; qui si esce all'apertura del
#    giorno dopo (riga "Uscita apertura dopo" del backtest).
# ══════════════════════════════════════════════════════════════════════════════

PB_RSI_SOGLIA = 10
PB_ATR_STOP = 3.0
PB_MAX_GIORNI = 10


def indicatori_pullback(df: pd.DataFrame) -> pd.DataFrame:
    """Indicatori giornalieri del Ritracciamento: medie a 200 e 5 giorni, RSI(2), ATR(14)."""
    df = df.copy()
    df["sma200"] = df["Close"].rolling(200).mean()
    df["sma5"] = df["Close"].rolling(5).mean()
    df["rsi2"] = rsi(df["Close"], 2)
    df["atr14"] = atr(df, 14)
    return df.dropna()


def ingresso_pullback(chiusura: float, sma200: float, rsi2: float, *,
                      rsi_soglia: float = PB_RSI_SOGLIA, filtro_trend: bool = True) -> bool:
    """Segnale d'ingresso alla chiusura: sopra la media a 200 giorni (se filtro_trend) e
    RSI(2) sotto la soglia. Ingresso all'apertura del giorno di borsa dopo."""
    return (chiusura > sma200 if filtro_trend else True) and rsi2 < rsi_soglia


def esito_pullback(apertura: float, minimo: float, chiusura: float, sma5: float, stop: float,
                   giorni: int, *, max_giorni: int = PB_MAX_GIORNI) -> Optional[tuple]:
    """Esito di una giornata con la posizione aperta (giorni = giornate dall'ingresso, compresa).
    In ordine: stop (in apertura se il gap lo supera, prezzo = apertura; altrimenti al livello
    dello stop), uscita sulla chiusura sopra la media a 5 giorni, uscita per tempo.
    Ritorna (motivo, prezzo) con motivo "stop" | "uscita" | "tempo", oppure None (mantieni)."""
    if apertura <= stop:
        return "stop", apertura
    if minimo <= stop:
        return "stop", stop
    if chiusura > sma5:
        return "uscita", chiusura
    if giorni >= max_giorni:
        return "tempo", chiusura
    return None


def analizza_pullback(ticker: str, chiave: str, nome: str, posizione: Optional[dict]):
    """Analizza l'ultima candela giornaliera chiusa.
    Ritorna (messaggio | None, posizione_aggiornata, data_candela | None).
    messaggio = dict per notifier.send_pullback; None se non c'è nulla da dire.
    data_candela = None se i dati non sono ancora aggiornati (si può riprovare)."""
    try:
        from news_filter import prossimo_giorno_usa, utili_il, eventi_del_giorno
    except Exception:
        def prossimo_giorno_usa(d):
            x = d + timedelta(days=1)
            while x.weekday() >= 5:
                x += timedelta(days=1)
            return x
        def utili_il(k, d): return False
        def eventi_del_giorno(d): return []

    df = get_data(ticker, period="2y", interval="1d")
    if df is None or len(df) < 230:
        return None, posizione, None

    now_et = datetime.now(ET_TZ)
    last_date = df.index[-1].date()
    # Candela di oggi, a borsa chiusa: altrimenti dati vecchi (festivo) o non ancora aggiornati
    if last_date != now_et.date() or now_et.time() < time(16, 5):
        return None, posizione, None

    df = indicatori_pullback(df)
    if len(df) < 3 or df.index[-1].date() != last_date:
        return None, posizione, None
    last = df.iloc[-1]

    # ── Posizione teorica aperta: stato e promemoria di uscita ───────────────
    if posizione:
        ed = posizione["entry_date"]
        if last_date < ed:                       # ingresso ancora da fare (domani)
            return None, posizione, last_date
        barre = df[[d.date() >= ed for d in df.index]]
        if len(barre) == 0:
            return None, posizione, last_date    # ingresso non ancora avvenuto
        if barre.index[0].date() != ed:
            # Il giorno d'ingresso previsto non c'è nei dati (borsa chiusa per una festività
            # non presente nel calendario): l'ingresso è il primo giorno di borsa successivo.
            # Prima la posizione teorica veniva scartata e i promemoria si fermavano.
            posizione = dict(posizione, entry_date=barre.index[0].date())
        entry = float(barre.iloc[0]["Open"])
        stop = entry - PB_ATR_STOP * posizione["atr"]
        for k in range(len(barre)):
            b = barre.iloc[k]
            giorno = barre.index[k].date()
            gg = k + 1
            esito = esito_pullback(b["Open"], b["Low"], b["Close"], b["sma5"], stop, gg)
            if esito:
                evento = esito[0].upper()
                msg = {"tipo": evento, "nome": nome, "ticker": ticker, "data": giorno,
                       "close": float(b["Close"]), "sma5": float(b["sma5"]),
                       "entry": entry, "stop": stop, "giorni": gg,
                       "recente": giorno == last_date}
                return msg, None, last_date
        b = barre.iloc[-1]
        msg = {"tipo": "MANTIENI", "nome": nome, "ticker": ticker, "data": last_date,
               "close": float(b["Close"]), "sma5": float(b["sma5"]),
               "entry": entry, "stop": stop, "giorni": len(barre)}
        return msg, posizione, last_date

    # ── Nessuna posizione: cerca il segnale di ingresso ─────────────────────
    if ingresso_pullback(last["Close"], last["sma200"], last["rsi2"]):
        domani = prossimo_giorno_usa(last_date)
        if utili_il(chiave, domani):
            msg = {"tipo": "SALTATO_UTILI", "nome": nome, "ticker": ticker,
                   "data": last_date, "ingresso": domani}
            return msg, None, last_date
        msg = {"tipo": "ENTRATA", "nome": nome, "ticker": ticker, "data": last_date,
               "ingresso": domani, "close": float(last["Close"]),
               "rsi2": float(last["rsi2"]), "sma200": float(last["sma200"]),
               "sma5": float(last["sma5"]), "atr": float(last["atr14"]),
               "stop_dist": PB_ATR_STOP * float(last["atr14"]),
               "eventi": eventi_del_giorno(domani)}
        pos = {"entry_date": domani, "atr": float(last["atr14"]), "signal_date": last_date}
        return msg, pos, last_date

    return None, None, last_date
