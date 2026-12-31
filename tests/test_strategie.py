"""ORB in una settimana con ora legale USA/Europa sfasata (16/3/2027)."""
from datetime import date, datetime, time, timedelta

import pandas as pd
import pytest

import strategies as st

ET, ROME = st.ET_TZ, st.ROME_TZ
OGGI = date(2027, 3, 16)


def _barre(giorno, n_rialzo, base=100.0):
    idx, righe, p = [], [], base
    t = ET.localize(datetime.combine(giorno, time(9, 30)))
    for k in range(26):
        o = p
        if k == 0:
            h, lo, c = base + 1, base, base + 0.5
        elif k <= 1:
            h, lo, c = o + 0.3, o - 0.3, o + 0.05
        elif k <= 1 + n_rialzo:
            c = o + 0.6; h, lo = c + 0.1, o - 0.1
        else:
            c = o + 0.02; h, lo = c + 0.2, o - 0.2
        righe.append((o, h, lo, c, 1000)); idx.append(t + timedelta(minutes=15 * k)); p = c
    return pd.DataFrame(righe, columns=["Open", "High", "Low", "Close", "Volume"],
                        index=pd.DatetimeIndex(idx).tz_convert(ROME))


@pytest.fixture
def dati_breakout(monkeypatch):
    df = pd.concat([_barre(date(2027, 3, 12), 0), _barre(date(2027, 3, 15), 0), _barre(OGGI, 6)])
    adesso = ET.localize(datetime.combine(OGGI, time(11, 2)))
    df = df[df.index <= adesso]
    monkeypatch.setattr(st, "get_data", lambda *a, **k: df.copy())
    monkeypatch.setattr(st, "adesso_et", lambda: adesso)
    return adesso


def test_opening_range_alle_0930_new_york():
    assert st.ora_it(time(9, 30), OGGI) == "14:30"          # non 15:30


def test_orb_sp500_settimana_sfasata(dati_breakout):
    sig = st.check_orb_sp500()
    assert sig and sig["direzione"] == "LONG"
    assert sig["chiudi_entro"] == "20:45"
    assert sig["candela_fine"] == ROME.localize(datetime(2027, 3, 16, 16, 0))


def test_orb_azioni_settimana_sfasata(dati_breakout):
    # regressione: un nome duplicato (fine_candela) faceva andare in errore questa funzione
    sig = st._check_orb_azione("CAT", "ORB CAT", "Caterpillar", True, 0.5, "test")
    assert sig and sig["direzione"] == "LONG" and "candela_fine" in sig


def test_orb_azioni_troppo_presto(dati_breakout, monkeypatch):
    monkeypatch.setattr(st, "adesso_et", lambda: ET.localize(datetime.combine(OGGI, time(9, 50))))
    assert st._check_orb_azione("CAT", "x", "x", True, 0.5, "") is None


def test_finestre_new_york():
    assert st.in_orario_et(time(9, 45), time(15, 45), ROME.localize(datetime(2027, 3, 16, 14, 45)))
    assert not st.in_orario_et(time(9, 45), time(15, 45), ROME.localize(datetime(2027, 3, 16, 21, 0)))


def test_tutti_i_segnali_hanno_la_chiusura_della_candela():
    import inspect
    codice = inspect.getsource(st)
    # un messaggio intraday per strategia: VWAP Oro, London, ORB e Kumo
    assert codice.count('"candela": candle_label') == codice.count('"candela_fine": chiusura_candela') == 4


def test_regola_vwap_long_short_e_rapporto():
    prev = {"Close": 100.0}
    giu = {"Close": 101.0, "atr14": 1.0, "vb2d": 102.0, "vb2u": 110.0, "vwap": 104.0, "rsi14": 30.0}
    assert st.regola_vwap(giu, prev) == (1, 101.0 - 1.2, 104.0)
    assert st.regola_vwap(dict(giu, vwap=102.5), prev) is None       # target < 1,5 × rischio
    assert st.regola_vwap(dict(giu, rsi14=40.0), prev) is None
    su = {"Close": 99.0, "atr14": 1.0, "vb2d": 90.0, "vb2u": 98.0, "vwap": 96.0, "rsi14": 70.0}
    assert st.regola_vwap(su, prev) == (-1, 99.0 + 1.2, 96.0)
    assert st.regola_vwap(su, {"Close": 98.0}) is None                # candela non in ribasso


def test_esito_pullback_ordine_delle_uscite():
    E = st.esito_pullback
    assert E(95.0, 94.0, 99.0, 98.0, 96.0, 1) == ("stop", 95.0)      # gap sotto lo stop: apertura
    assert E(97.0, 95.5, 99.0, 98.0, 96.0, 1) == ("stop", 96.0)      # stop toccato nel giorno
    assert E(97.0, 96.5, 99.0, 98.0, 96.0, 1) == ("uscita", 99.0)    # chiusura sopra la media a 5
    assert E(97.0, 96.5, 97.5, 98.0, 96.0, 10) == ("tempo", 97.5)
    assert E(97.0, 96.5, 97.5, 98.0, 96.0, 9) is None                # mantieni
    assert E(97.0, 96.5, 97.5, 98.0, 96.0, 5, max_giorni=5) == ("tempo", 97.5)


def test_ingresso_pullback():
    assert st.ingresso_pullback(101.0, 100.0, 5.0)
    assert not st.ingresso_pullback(99.0, 100.0, 5.0)                 # sotto la media a 200
    assert st.ingresso_pullback(99.0, 100.0, 5.0, filtro_trend=False)
    assert not st.ingresso_pullback(101.0, 100.0, 12.0)
    assert st.ingresso_pullback(101.0, 100.0, 12.0, rsi_soglia=15)


def test_vwap_giornaliero_riparte_nel_fuso_indicato():
    # 3 candele: 23:00 e 23:30 ora italiana del 1/12, 00:30 del 2/12 (a New York è ancora il 1/12)
    idx = pd.DatetimeIndex(["2026-12-01 22:00", "2026-12-01 22:30", "2026-12-01 23:30"], tz="UTC")
    df = pd.DataFrame({"High": [11.0, 21.0, 31.0], "Low": [9.0, 19.0, 29.0],
                       "Close": [10.0, 20.0, 30.0], "Volume": [1.0, 1.0, 2.0]}, index=idx)
    ny = st.vwap_giornaliero(df, st.ET_TZ)
    it = st.vwap_giornaliero(df, st.ROME_TZ)
    assert list(ny) == [10.0, 15.0, 22.5]                             # un solo giorno a New York
    assert list(it) == [10.0, 15.0, 30.0]                             # a mezzanotte italiana riparte
    v, su, giu = st.vwap_giornaliero(df, st.ROME_TZ, bande=True)
    # varianza con il VWAP progressivo: ((10−10)² + (20−15)²) / 2 = 12,5
    assert list(v) == list(it)
    assert su.iloc[1] == pytest.approx(15.0 + 2 * 12.5 ** 0.5) and giu.iloc[1] == pytest.approx(15.0 - 2 * 12.5 ** 0.5)
    assert su.iloc[2] == giu.iloc[2] == 30.0                          # prima candela del giorno: banda nulla


def test_regola_london_sweep():
    c = {"Low": 1997.0, "Close": 2001.0}                              # 3 $ sotto il minimo asiatico 2000
    assert st.regola_london(c, 2000.0, 2010.0, 0.0) == (1, 1994.0, 2010.0)
    assert st.regola_london(c, 2000.0, 2010.0, 0.6) is None           # SMA20 in salita
    assert st.regola_london(dict(c, Low=1999.0), 2000.0, 2010.0, 0.0) is None   # sweep < 2 $
    assert st.regola_london(dict(c, Close=1999.5), 2000.0, 2010.0, 0.0) is None # niente reclaim
    assert st.regola_london(dict(c, Low=1995.5, Close=2013.0), 2000.0, 2010.0, 0.0) is None  # rischio > 15 $


def test_regola_orb_long_short_e_rischio():
    prev = {"ema20": 100.0}
    su = {"Close": 103.0, "atr14": 1.0, "vwap": 101.0, "ema20": 101.0, "rsi14": 60.0}
    assert st.regola_orb(su, prev, 102.0, 100.0) == (1, 101.0, 103.0 + 2.5 * 2.0)
    assert st.regola_orb(su, prev, 102.0, 100.0, max_risk_pct=0.01) is None   # stop 1,9% > 1%
    giu = {"Close": 97.0, "atr14": 1.0, "vwap": 99.0, "ema20": 99.0, "rsi14": 40.0}
    assert st.regola_orb(giu, prev, 100.0, 98.0) == (-1, 99.0, 97.0 - 2.5 * 2.0)
    assert st.regola_orb(giu, prev, 100.0, 98.0, short_ok=False) is None
    assert st.regola_orb(su, prev, 102.95, 100.0) is None          # oltre l'OR di meno di 0,1 ATR


def test_kumo_valuta_l_ultima_candela_chiusa():
    """Regressione: il chikou spostato nel futuro faceva valutare una candela di 27 periodi fa.
    Gli indicatori del Kumo devono arrivare fino all'ultima candela dei dati."""
    import numpy as np
    idx = pd.date_range("2026-01-01", periods=120, freq="1h", tz="UTC")
    c = 100 + np.cumsum(np.random.default_rng(1).normal(0, 1, len(idx)))
    df = pd.DataFrame({"Open": c, "High": c + 1, "Low": c - 1, "Close": c, "Volume": 1}, index=idx)
    ind = st.indicatori_kumo(df)
    assert ind.index[-1] == idx[-1] and ind.index[0] == idx[51 + 26]
    assert (ind["c_26"] == df["Close"].shift(26).loc[ind.index]).all()


def test_ritracciamento_ingresso_in_giorno_festivo(monkeypatch):
    """Ingresso previsto in una festività non in calendario: la posizione non va persa."""
    import numpy as np
    giorni = pd.bdate_range(end="2026-07-06", periods=301)
    giorni = giorni[giorni != pd.Timestamp("2026-07-03")]
    c = 5000 + np.cumsum(np.random.default_rng(3).normal(1, 5, len(giorni)))
    idx = pd.DatetimeIndex([ET.localize(datetime.combine(d.date(), time(0, 0))) for d in giorni]).tz_convert(ROME)
    df = pd.DataFrame({"Open": c, "High": c + 5, "Low": c - 5, "Close": c, "Volume": 1}, index=idx)
    monkeypatch.setattr(st, "get_data", lambda *a, **k: df.copy())

    class Finto(datetime):
        @classmethod
        def now(cls, tz=None):
            return ET.localize(datetime(2026, 7, 6, 16, 10)).astimezone(tz)
    monkeypatch.setattr(st, "datetime", Finto)
    pos = {"entry_date": date(2026, 7, 3), "atr": 1000.0, "signal_date": date(2026, 7, 2)}
    msg, nuova, _ = st.analizza_pullback("^GSPC", "pullback_sp500", "S&P 500", pos)
    assert msg["tipo"] == "MANTIENI"
    assert nuova is not None and nuova["entry_date"] == date(2026, 7, 6)


# ── Mezze sedute (24/12/2026: Wall Street chiude alle 13:00 ET = 19:00 italiane) ──
VIGILIA = date(2026, 12, 24)


def test_chiusura_intraday_nelle_mezze_sedute():
    assert st.chiusura_intraday_et(VIGILIA) == time(12, 45)
    assert st.chiusura_intraday_et(date(2026, 12, 23)) == time(15, 45)
    assert st.ultimi_ingressi_azioni_et(VIGILIA) == time(12, 45)
    assert st.ultimi_ingressi_azioni_et(date(2026, 12, 23)) == time(14, 30)


@pytest.fixture
def breakout_vigilia(monkeypatch):
    df = pd.concat([_barre(date(2026, 12, 22), 0), _barre(date(2026, 12, 23), 0), _barre(VIGILIA, 6)])
    adesso = ET.localize(datetime.combine(VIGILIA, time(11, 2)))
    df = df[df.index <= adesso]
    monkeypatch.setattr(st, "get_data", lambda *a, **k: df.copy())
    monkeypatch.setattr(st, "adesso_et", lambda: adesso)
    return df


def test_orb_mezza_seduta_chiudi_entro_18_45(breakout_vigilia):
    sig = st.check_orb_sp500()
    assert sig and sig["chiudi_entro"] == "18:45" and "Chiudi entro 18:45" in sig["note"]
    sig2 = st._check_orb_azione("CAT", "ORB CAT", "Caterpillar", True, 0.5, "")
    assert sig2 and sig2["chiudi_entro"] == "18:45"


def test_orb_niente_segnali_dopo_la_chiusura_anticipata(breakout_vigilia, monkeypatch):
    monkeypatch.setattr(st, "adesso_et", lambda: ET.localize(datetime.combine(VIGILIA, time(13, 2))))
    assert st.check_orb_sp500() is None


def test_criteri_nuovi_strumenti():
    import backtest as b
    r = lambda n, pf: {"trades": n, "pf": pf}
    assert b._esito(r(40, 1.5), r(20, 1.3), r(20, 1.6), r(40, 1.3)).startswith("✅")
    assert "pochi trade" in b._esito(r(12, 3.0), r(6, 3), r(6, 3), r(12, 3))
    assert "PF" in b._esito(r(40, 1.1), r(20, 1.1), r(20, 1.1), r(40, 1.0))
    assert "metà" in b._esito(r(40, 1.4), r(20, 0.9), r(20, 1.8), r(40, 1.3))
    assert "costi x2" in b._esito(r(40, 1.3), r(20, 1.2), r(20, 1.4), r(40, 1.05))


# ── Download: ripiego su 7 giorni e salute per intervallo ─────────────────────
def _candele(giorni, per_giorno=40, tz="America/New_York"):
    idx = pd.DatetimeIndex([], tz=tz)
    for g in giorni:
        idx = idx.append(pd.date_range(pd.Timestamp(g, tz=tz) + pd.Timedelta(hours=1), periods=per_giorno, freq="15min"))
    c = pd.Series(range(len(idx)), index=idx, dtype=float) + 3600
    return pd.DataFrame({"Open": c, "High": c + 1, "Low": c - 1, "Close": c, "Volume": 1})


class _YahooFinto:
    """Come Yahoo il 30/12/2026: 0 candele chiedendo 3 o 5 giorni, regolari con 7."""
    def __init__(self, dati, rotti=("3d", "5d")):
        self.dati, self.rotti, self.richieste = dati, rotti, []

    def __call__(self, ticker):
        finto = self

        class T:
            def history(self, period, interval, auto_adjust=True):
                finto.richieste.append((ticker, period, interval))
                return finto.dati.iloc[0:0] if period in finto.rotti else finto.dati
        return T()


GIORNI = ["2026-12-22", "2026-12-23", "2026-12-24", "2026-12-28", "2026-12-29", "2026-12-30"]


def test_ultime_sedute():
    df = _candele(GIORNI)
    assert sorted(set(st.ultime_sedute(df, 3).index.date)) == [date(2026, 12, 28), date(2026, 12, 29), date(2026, 12, 30)]
    assert len(st.ultime_sedute(df, 10)) == len(df)


def test_ripiego_su_sette_giorni(monkeypatch):
    finto = _YahooFinto(_candele(GIORNI))
    monkeypatch.setattr(st.yf, "Ticker", finto)
    st.SALUTE_DATI.clear()
    df = st.get_data("GC=F", period="5d", interval="15m")
    assert finto.richieste == [("GC=F", "5d", "15m"), ("GC=F", "7d", "15m")]
    assert len(df) == 5 * 40 and min(df.index.date) == date(2026, 12, 23)
    assert st.SALUTE_DATI["GC=F · 15m"]["fallimenti"] == 0
    # periodo lungo o intervallo giornaliero: nessun ripiego
    finto.rotti = ("2y",)
    assert st.get_data("GC=F", period="2y", interval="1h") is None
    assert ("GC=F", "7d", "1h") not in finto.richieste


def test_salute_per_intervallo(monkeypatch):
    """Il Kumo (1 ora) che funziona non deve nascondere i download falliti a 15 minuti."""
    finto = _YahooFinto(_candele(GIORNI), rotti=("3d", "5d", "7d"))
    monkeypatch.setattr(st.yf, "Ticker", finto)
    st.SALUTE_DATI.clear()
    for _ in range(3):
        assert st.get_data("GC=F", period="5d", interval="15m") is None
        assert st.get_data("GC=F", period="2y", interval="1h") is not None
    assert st.SALUTE_DATI["GC=F · 15m"]["fallimenti"] == 3
    assert st.SALUTE_DATI["GC=F · 1h"]["fallimenti"] == 0
    assert st.ticker_di("GC=F · 15m") == "GC=F" and st.ticker_di("GC=F") == "GC=F"


def test_candele_4h_su_griglia_fissa():
    """L'inizio delle candele da 4 ore non dipende dalla stagione del primo dato (ora legale)."""
    def ore(inizio):
        idx = pd.date_range(inizio, periods=24 * 400, freq="1h", tz="UTC").tz_convert(st.ROME_TZ)
        df = pd.DataFrame({"Open": 1.0, "High": 1.0, "Low": 1.0, "Close": 1.0, "Volume": 1}, index=idx)
        return st.resample_4h(df)
    inverno, estate = ore("2025-01-06"), ore("2025-04-07")
    comuni = inverno.index.intersection(estate.index)
    assert len(comuni) > 1000 and len(comuni) == len(estate) - (estate.index > inverno.index[-1]).sum()
    assert set(comuni.tz_convert("UTC").hour) == {0, 4, 8, 12, 16, 20}
    luglio = inverno[inverno.index.month == 7].index[0]
    assert luglio.hour == 2 and luglio.utcoffset().total_seconds() == 7200     # 02:00 italiane d'estate
