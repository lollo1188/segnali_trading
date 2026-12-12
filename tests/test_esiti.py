"""Regole comuni dell'esito teorico (esiti.py): le stesse per registro e backtest."""
import pandas as pd

import backtest as bt
from esiti import costo_in_r, esegui_limite, esito_candela


def test_esito_candela_long_e_short():
    assert esito_candela(105.0, 99.0, 1, 100.0, 110.0) == ("stop", 100.0)
    assert esito_candela(110.0, 101.0, 1, 100.0, 110.0) == ("target", 110.0)
    assert esito_candela(109.0, 101.0, 1, 100.0, 110.0) is None
    assert esito_candela(100.0, 95.0, -1, 100.0, 90.0) == ("stop", 100.0)
    assert esito_candela(99.0, 90.0, -1, 100.0, 90.0) == ("target", 90.0)


def test_esito_candela_stop_prima_del_target():
    assert esito_candela(111.0, 99.0, 1, 100.0, 110.0) == ("stop", 100.0)
    assert esito_candela(101.0, 89.0, -1, 100.0, 90.0) == ("stop", 100.0)


def test_esegui_limite():
    # long: entry 100, stop 98, target 104
    assert esegui_limite(101.0, 102.0, 100.5, 1, 100.0, 98.0, 104.0) is None            # in attesa
    assert esegui_limite(101.0, 102.0, 99.5, 1, 100.0, 98.0, 104.0) == ("eseguito", 100.0, False)
    assert esegui_limite(99.0, 99.5, 98.5, 1, 100.0, 98.0, 104.0) == ("eseguito", 99.0, False)  # apre oltre: meglio
    assert esegui_limite(101.0, 101.5, 97.5, 1, 100.0, 98.0, 104.0) == ("eseguito", 100.0, True)
    assert esegui_limite(101.0, 104.5, 100.5, 1, 100.0, 98.0, 104.0) == ("mancato", None, False)
    # short: entry 100, stop 102, target 96
    assert esegui_limite(99.0, 100.5, 98.0, -1, 100.0, 102.0, 96.0) == ("eseguito", 100.0, False)
    assert esegui_limite(99.0, 99.5, 95.5, -1, 100.0, 102.0, 96.0) == ("mancato", None, False)


def test_costo_in_r():
    assert costo_in_r(0.001, 2000.0, 10.0) == 0.2      # 0,1% di 2.000 = 2 = 0,2 R


def test_backtest_usa_le_stesse_regole():
    idx = pd.date_range("2026-12-01 10:00", periods=3, freq="15min", tz="Europe/Rome")
    df = pd.DataFrame({"Open": [101.0, 100.2, 102.0], "High": [101.5, 101.0, 104.5],
                       "Low": [100.5, 99.8, 101.5], "Close": [101.0, 100.5, 104.0]}, index=idx)
    # uscita: il target 104 è toccato nella terza candela
    assert bt._forward_exit(df, 1, 98.0, 104.0) == 104.0
    # limite a 100: eseguito nella seconda candela, poi target nella terza
    assert bt._simula_ingresso(df, 1, 100.0, 98.0, 104.0, ("limite", None)) == (100.0, 98.0, 104.0, 104.0)
