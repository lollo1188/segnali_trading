"""Catalogo delle strategie (strategie_config.py): ogni strategia è completa."""
import strategie_config as cfg


def test_ogni_strategia_ha_un_job(bot):
    jobs = {j.id for j in bot["crea_scheduler"]().get_jobs()}
    for nome in cfg.STRATEGIE:
        if nome in bot["STRATEGIE_SPENTE"]:
            continue
        if cfg.STRATEGIE[nome].chiusura == "giornaliera":
            assert {f"{nome}_a", f"{nome}_b"} <= jobs, nome
            assert nome in cfg.NOME_STRUMENTO, nome
        else:
            assert nome in jobs, nome
    assert set(bot["JOB_STRATEGIE"]) | set(cfg.giornaliere()) == set(cfg.STRATEGIE)


def test_dati_coerenti():
    for nome, s in cfg.STRATEGIE.items():
        assert s.chiusura in ("oro", "usa", "swing", "giornaliera"), nome
        assert s.candele in ("15m", "1h", "1d"), nome
        assert s.spread in cfg.COSTI.values(), nome
        assert s.ticker and s.gruppo and s.nome and s.breve, nome
    assert cfg.OMBRA_PREDEFINITE <= set(cfg.STRATEGIE)


def test_costi_azioni_con_commissione():
    """Azioni: spread + commissione di trading Revolut (0,25% a esecuzione); indici e oro senza."""
    assert cfg.COSTI["azioni"] == cfg.SPREAD["azioni"] + 0.005
    assert cfg.COSTI["indici"] == cfg.SPREAD["indici"] and cfg.COSTI["oro"] == cfg.SPREAD["oro"]
    for nome in ("orb_cat", "orb_avgo", "orb_ant", "pullback_avgo"):
        assert cfg.STRATEGIE[nome].spread == cfg.COSTI["azioni"], nome


def test_tutti_leggono_dal_catalogo(bot):
    import registro
    assert set(registro.NOMI) == set(cfg.STRATEGIE)
    assert set(bot["NOME_BREVE"]) == set(bot["GRUPPO"]) == set(bot["SIGNAL_TICKER"]) == set(cfg.STRATEGIE)
    assert set(bot["PULLBACK"]) == set(cfg.giornaliere())


def test_backtest_usa_indicatori_e_costi_del_bot():
    import backtest as b
    import strategies as st
    assert b.ema is st.ema and b.rsi is st.rsi and b.atr_calc is st.atr and b.resample_4h is st.resample_4h
    assert b.COSTS["GOLD"] == cfg.STRATEGIE["vwap_gold"].spread
    assert b.COSTS["SP500"] == cfg.STRATEGIE["orb_sp500"].spread
    assert b.COSTS["AZIONI"] == cfg.STRATEGIE["orb_cat"].spread
    assert b.FINANZIAMENTO_ANNUO == cfg.FINANZIAMENTO_ANNUO


def test_r_atteso_solo_per_strategie_del_catalogo():
    from strategie_config import R_ATTESO, STRATEGIE
    assert set(R_ATTESO) <= set(STRATEGIE)
    assert all(isinstance(r, float) and n > 0 for r, n in R_ATTESO.values())
    from strategie_config import R_STORICO, NON_TESTABILI_SU_ANNI, INIZIO_BACKTEST_GIORNALIERO
    assert set(R_STORICO) <= set(STRATEGIE) and not set(R_STORICO) & NON_TESTABILI_SU_ANNI
    assert all(isinstance(r, float) and n >= 30 and "–" in periodo for r, n, periodo, _ in R_STORICO.values())
    assert set(INIZIO_BACKTEST_GIORNALIERO) == {k for k, st in STRATEGIE.items() if st.candele == "1d"}


def test_uscita_tp1():
    """Metà al TP1 e pareggio (ORB), oppure trailing (London Sweep)."""
    import pandas as pd
    from backtest import _uscita_tp1

    def candele(*hl):
        return pd.DataFrame([{"High": h, "Low": lo, "Close": (h + lo) / 2} for h, lo in hl])
    # LONG: entry 100, stop 98, TP1 103, target 105
    assert _uscita_tp1(candele((101, 99), (105.5, 102)), 1, 100, 98, 105, 103) == 104      # TP1 + target
    assert _uscita_tp1(candele((103.5, 101), (102, 99.5)), 1, 100, 98, 105, 103) == 101.5  # TP1 poi pareggio
    assert _uscita_tp1(candele((102, 97)), 1, 100, 98, 105, 103) == 98                     # stop pieno
    # SHORT simmetrico: entry 100, stop 102, TP1 97, target 95
    assert _uscita_tp1(candele((99, 96.5), (100.5, 98)), -1, 100, 102, 95, 97) == 98.5
    # trailing $4: TP1 a 103 (metà), massimo 110, poi scende a 106 -> resto a 106
    r = _uscita_tp1(candele((103, 101), (110, 104), (109, 105.5)), 1, 100, 98, 103, 103, trailing=4.0)
    assert r == 0.5 * 103 + 0.5 * 106


def test_ingresso_con_ordine_limite():
    """Limite al prezzo del segnale: eseguito su un ritorno, annullato se arriva prima il target."""
    import pandas as pd
    from backtest import _simula_ingresso

    def candele(*ohlc):
        return pd.DataFrame([{"Open": o, "High": h, "Low": lo, "Close": c} for o, h, lo, c in ohlc])
    # LONG: entry 100, stop 98, target 105
    assert _simula_ingresso(candele((100.5, 101, 99.8, 100.2), (100.2, 105.5, 100, 105)),
                            1, 100, 98, 105, ("limite", 1)) == (100, 98, 105, 105)        # eseguito, poi target
    assert _simula_ingresso(candele((101, 105.2, 100.8, 105)), 1, 100, 98, 105, ("limite", None)) is None
    assert _simula_ingresso(candele((101, 102, 100.5, 101.5), (101.5, 102, 99.9, 100)),
                            1, 100, 98, 105, ("limite", 1)) is None                       # scaduto dopo 15 min
    assert _simula_ingresso(candele((100.5, 101, 97.5, 98)), 1, 100, 98, 105, ("limite", 2))[3] == 98   # stop
    # a mercato all'apertura della candela dopo: livelli spostati della stessa distanza
    assert _simula_ingresso(candele((101, 107, 100.5, 106)), 1, 100, 98, 105, "apertura") == (101, 99, 106, 106)


def test_cattura_segnali_ripristina_il_backtest():
    """backtest.cattura_segnali: raccoglie i segnali al posto di simulate, usa i dati dati
    e alla fine rimette tutto com'era."""
    import pandas as pd
    import backtest as b
    simulate, get_data = b.simulate, b.get_data
    dati = pd.DataFrame({"Close": [1.0]})
    with b.cattura_segnali(dati=dati, silenzioso=True) as segnali:
        assert b.get_data("X", "1d", "1m") is not dati and b.get_data("X", "1d", "1m").equals(dati)
        segnali_df = pd.DataFrame([{"ts": 1, "direction": 1, "entry": 10.0, "sl": 9.0, "tp": 12.0, "next_close": 11.0}])
        assert b.simulate(segnali_df, 0.0, "prova") is None
        b.simulate(segnali_df.iloc[:0], 0.0, "metà")          # le metà con dividi=True non contano
    assert segnali == [{"ts": 1, "direction": 1, "entry": 10.0, "sl": 9.0, "tp": 12.0, "next_close": 11.0}]
    assert b.simulate is simulate and b.get_data is get_data and "print" not in vars(b)


def test_pausa_tra_segnali():
    """Pausa tra due segnali nella stessa direzione: un solo valore per strategia, letto da
    bot (main.run_check), backtest e verifica_backtest. Le giornaliere non ne hanno."""
    pause = {k: s.pausa_ore for k, s in cfg.STRATEGIE.items()}
    assert pause["vwap_gold"] == 4
    assert pause["london_sweep"] == pause["kumo_gold_4h"] == 12
    for nome in ("orb_sp500", "orb_ant", "orb_cat", "orb_avgo", "kumo_nasdaq"):
        assert pause[nome] == 8, nome
    for nome in cfg.giornaliere():
        assert pause[nome] == 0, nome


def test_run_check_usa_la_pausa_del_catalogo(bot, monkeypatch):
    pause = []
    monkeypatch.setitem(bot, "STRATEGIE_SPENTE", set())
    monkeypatch.setitem(bot, "STRATEGIE_OMBRA", set())
    monkeypatch.setitem(bot, "is_news_window", lambda name: False)
    monkeypatch.setitem(bot, "should_send", lambda name, d, ore: pause.append((name, ore)) or False)
    for nome in ("vwap_gold", "london_sweep", "kumo_gold_4h", "orb_cat"):
        bot["run_check"](nome, lambda: {"direzione": "LONG"})
    assert pause == [("vwap_gold", 4), ("london_sweep", 12), ("kumo_gold_4h", 12), ("orb_cat", 8)]


def test_orari_oro():
    """Orari dell'oro in ora italiana, condivisi da bot, backtest e registro."""
    from datetime import time
    assert cfg.FINESTRA_VWAP_ORO == (time(8, 0), time(21, 15))
    assert cfg.FINESTRA_LONDON == (time(8, 0), time(10, 0))
    assert cfg.RANGE_ASIATICO == (time(6, 0), time(8, 0))
    assert cfg.CHIUSURA_INTRADAY_ORO == time(21, 45)
    import backtest
    import registro
    assert backtest._uscita_intraday.__defaults__ == (cfg.CHIUSURA_INTRADAY_ORO,)
    from datetime import datetime
    fine = registro.ROME_TZ.localize(datetime(2026, 12, 14, 10, 0))
    assert registro._scadenza("vwap_gold", fine).time() == cfg.CHIUSURA_INTRADAY_ORO


def test_orari_usa():
    """Orari delle strategie USA (ora di New York), condivisi da bot, backtest e verifica."""
    from datetime import time
    assert cfg.APERTURA_USA_ET == time(9, 30)
    assert cfg.CHIUSURA_INTRADAY_ET == time(15, 45)
    assert cfg.ULTIMI_INGRESSI_AZIONI_ET == time(14, 30)
    assert cfg.INIZIO_ORB_SP500_ET == time(9, 45)
    assert cfg.INIZIO_ORB_AZIONI_ET == time(10, 0)
    assert cfg.FINESTRA_KUMO_NASDAQ_ET == (time(9, 30), time(15, 35))
    assert cfg.CANDELE_KUMO_NASDAQ_ET == (time(9, 30), time(15, 0))


def test_chiusura_intraday_unica():
    """Una sola regola per la chiusura delle intraday USA: bot, backtest e registro."""
    from datetime import date, datetime, time
    import news_filter as nf
    import strategies as st
    import backtest
    import registro
    for giorno in nf.MEZZE_SEDUTE_USA:                 # mezze sedute: chiusura 13:00 → 12:45
        assert nf.chiusura_intraday_et(giorno) == time(12, 45)
    assert nf.chiusura_intraday_et(date(2026, 12, 23)) == cfg.CHIUSURA_INTRADAY_ET
    vigilia = date(2026, 12, 24)
    assert st.chiusura_intraday_et(vigilia) == time(12, 45)
    assert backtest._finestra_orb(vigilia, cfg.INIZIO_ORB_SP500_ET)[0] == time(12, 45)
    inizio = registro.ET_TZ.localize(datetime(2026, 12, 24, 10, 0))
    assert registro._scadenza("orb_sp500", inizio).strftime("%H:%M") == "18:45"   # ora italiana
    inizio = registro.ET_TZ.localize(datetime(2026, 12, 23, 10, 0))
    assert registro._scadenza("orb_sp500", inizio).strftime("%H:%M") == "21:45"


def test_ordine_limite_rispetta_le_mezze_sedute(monkeypatch):
    """Analisi `backtest.py limite`: nelle mezze sedute la sessione dell'ORB finisce alle 12:45 ET."""
    import pandas as pd
    import backtest
    et = "America/New_York"
    # segnale LONG sulla candela 12:00–12:15 ET della vigilia di Natale (mezza seduta)
    ts = pd.Timestamp("2026-12-24 12:00", tz=et)
    monkeypatch.setattr(backtest, "_segnali_di", lambda fn: [(ts, 1, 100.0, 99.0, 102.5)])
    indice = pd.date_range("2026-12-24 12:15", "2026-12-24 15:55", freq="5min", tz=et)
    m5 = pd.DataFrame({"Open": 100.0, "High": 100.2, "Low": 99.8, "Close": 100.0}, index=indice)
    m5.loc[m5.index >= pd.Timestamp("2026-12-24 13:30", tz=et), "High"] = 103.0   # target dopo le 12:45
    monkeypatch.setattr(backtest, "get_data", lambda *a, **k: m5.copy())
    rr, n = backtest._r_ingressi("ORB S&P500", [("prezzo segnale", None)])["prezzo segnale"]
    assert n == 1 and len(rr) == 1
    assert abs(rr[0]) < 0.1          # chiusa a pareggio alle 12:45, il target delle 13:30 non conta


def test_orari_wall_street_e_durata_candele():
    """Apertura e chiusura di Wall Street e durata delle candele in un posto solo."""
    from datetime import date, datetime, time
    import pandas as pd
    import pytz
    import news_filter as nf
    import registro
    import strategies
    from strategie_config import APERTURA_USA_ET, CHIUSURA_USA_ET, MINUTI_CANDELA
    assert (APERTURA_USA_ET, CHIUSURA_USA_ET) == (time(9, 30), time(16, 0))
    et = pytz.timezone("America/New_York")
    giorno = date(2026, 12, 15)
    assert not nf.mercato_aperto("usa", et.localize(datetime.combine(giorno, time(9, 29))))
    assert nf.mercato_aperto("usa", et.localize(datetime.combine(giorno, APERTURA_USA_ET)))
    assert not nf.mercato_aperto("usa", et.localize(datetime.combine(giorno, CHIUSURA_USA_ET)))
    assert "🇺🇸 Wall Street 15:30–22:00" in nf.agenda_del_giorno(giorno)
    assert registro.durata_candela("orb_sp500") == pd.Timedelta(minutes=15)
    assert registro.durata_candela("kumo_nasdaq") == pd.Timedelta(hours=1)
    assert registro.durata_candela("pullback_sp500") == pd.Timedelta(days=1)
    assert "1d" not in strategies._MINUTI_INTERVALLO            # solo intraday per gli avvisi
    assert all(strategies._MINUTI_INTERVALLO[k] == MINUTI_CANDELA[k] for k in strategies._MINUTI_INTERVALLO)


def test_numero_da_env_accetta_la_virgola(monkeypatch):
    """Variabili numeriche di Railway: "1,5" vale come "1.5"; assente, vuota o non valida → default."""
    from strategie_config import numero_da_env
    for valore, atteso in (("1,5", 1.5), ("2", 2.0), (" 4.5 ", 4.5), ("", 3.0), ("abc", 3.0)):
        monkeypatch.setenv("PROVA_NUMERO", valore)
        assert numero_da_env("PROVA_NUMERO", 3.0) == atteso
    monkeypatch.delenv("PROVA_NUMERO")
    assert numero_da_env("PROVA_NUMERO", 3.0) == 3.0
