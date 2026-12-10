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
        assert s.spread in cfg.SPREAD.values(), nome
        assert s.ticker and s.gruppo and s.nome and s.breve, nome
    assert cfg.OMBRA_PREDEFINITE <= set(cfg.STRATEGIE)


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
    assert b.FINANZIAMENTO_ANNUO == cfg.FINANZIAMENTO_ANNUO


def test_r_atteso_solo_per_strategie_del_catalogo():
    from strategie_config import R_ATTESO, STRATEGIE
    assert set(R_ATTESO) <= set(STRATEGIE)
    assert all(isinstance(r, float) and n > 0 for r, n in R_ATTESO.values())
