from datetime import datetime, timedelta

import pandas as pd
import pytest

import ritardi
import strategies as st

ROME = ritardi.ROME_TZ


@pytest.fixture(autouse=True)
def cartella(tmp_path, monkeypatch):
    monkeypatch.setenv("STATO_PATH", str(tmp_path / "stato.json"))


def test_misure_riepilogo_e_pulizia():
    ora = ROME.localize(datetime(2026, 12, 5, 10, 0))
    ritardi.aggiungi("GC=F", 10.3, ora - timedelta(days=40))       # troppo vecchia: scartata
    for m in (10.3, 11.0, 10.7):
        ritardi.aggiungi("GC=F", m, ora - timedelta(days=1))
    ritardi.aggiungi("^GSPC", 0.8, ora - timedelta(days=2))
    r = ritardi.riepilogo(7, ora)
    assert r["GC=F"]["n"] == 3 and r["GC=F"]["max"] == 11.0
    assert abs(r["GC=F"]["media"] - 10.67) < 0.01
    testo = ritardi.blocco_resoconto(7, ora)
    assert "GC=F 10,7 | 11,0 min (3)" in testo and "^GSPC 0,8 | 0,8 min (1)" in testo
    assert len(ritardi.stato.leggi_json(ritardi.percorso(), [])) == 4


def test_nessuna_misura_nessuna_riga():
    assert ritardi.blocco_resoconto(7) == ""


def test_misura_ritardo_dalla_candela_da_1_minuto(monkeypatch):
    """30/11/2026 alle 05:34:20: ultima candela da 1 minuto delle 05:24 → ~9,3 minuti."""
    idx = pd.date_range("2026-11-30 05:20", "2026-11-30 05:24", freq="1min", tz=ROME)
    df = pd.DataFrame({"Close": range(len(idx))}, index=idx)

    class FintoTicker:
        def __init__(self, t): pass
        def history(self, **k): return df
    monkeypatch.setattr(st.yf, "Ticker", FintoTicker)
    ora = ROME.localize(datetime(2026, 11, 30, 5, 34, 20))
    assert abs(st.misura_ritardo("GC=F", ora) - 9.33) < 0.01


def test_job_misura_solo_a_mercato_aperto(bot, monkeypatch):
    misure = []

    class R:
        @staticmethod
        def aggiungi(t, m, ora): misure.append(t)
    monkeypatch.setitem(bot, "ritardi", R)
    monkeypatch.setitem(bot, "misura_ritardo", lambda t, ora=None: 5.0)
    monkeypatch.setitem(bot, "tickers_in_uso", lambda: ["GC=F", "^GSPC"])
    # lunedì 30/11/2026 alle 05:50 italiane: oro aperto, Wall Street chiusa
    ora = ROME.localize(datetime(2026, 11, 30, 5, 50))

    class Orologio(datetime):
        @classmethod
        def now(cls, tz=None):
            return ora.astimezone(tz) if tz else ora
    monkeypatch.setitem(bot, "datetime", Orologio)
    bot["job_misura_ritardo"]()
    assert misure == ["GC=F"]
    # sabato: tutto chiuso
    ora = ROME.localize(datetime(2026, 12, 5, 12, 0))
    misure.clear()
    bot["job_misura_ritardo"]()
    assert misure == []


def test_tickers_in_uso_esclude_le_spente(bot, monkeypatch):
    monkeypatch.setitem(bot, "STRATEGIE_SPENTE", {"orb_ant", "pullback_avgo"})
    t = bot["tickers_in_uso"]()
    assert "ANT" not in t and "GC=F" in t and "^GSPC" in t


def test_oro_controllato_12_minuti_dopo_la_chiusura():
    """Yahoo pubblica l'oro con 10 minuti di ritardo: VWAP, London e Kumo Oro ai :12."""
    import os
    src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.py"),
               encoding="utf-8").read()
    assert 'QUARTI_ORO = "12,27,42,57"' in src
    assert '_aggiungi_job(job_vwap_gold, "vwap_gold", "cron", minute=QUARTI_ORO)' in src
    assert '_aggiungi_job(job_london_sweep, "london_sweep", "cron", minute=QUARTI_ORO)' in src
    assert '_aggiungi_job(job_kumo_gold_4h, "kumo_gold_4h", "cron", minute=12)' in src
