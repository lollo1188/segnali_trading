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
