"""Confronto tra i trade dell'estratto Revolut e i segnali (confronto_trade.py), senza rete."""
from datetime import date

import pandas as pd

import confronto_trade as ct

CSV = """Close trades,,,,,,,,,,,,
Date opened,Date closed,Symbol,Security name,Direction,Quantity,Leverage,Open price,Close price,Open value,Close value,Gross PnL,Currency
2026-12-10,2026-12-10,SPX500:CFD,US 500,Sell (Short),1,1:20,7144.21,7120,7144.21,7120,24.21,USD
2026-12-10,2026-12-10,SPX500:CFD,US 500,Buy (Long),1,1:20,7100,7110,7100,7110,10,USD
2026-12-11,2026-12-11,XAU:CFD,Gold,Sell (Short),1,1:20,3718.53,3720,3718.53,3720,-1.47,USD
2026-12-11,2026-12-11,XPD:CFD,Palladium,Buy (Long),1,1:20,1000,990,1000,990,-10,USD
2026-12-11,2026-12-11,CAT:CFD,Caterpillar &amp; Co,Buy (Long),"1,000",1:5,500,501,500,501,"1,000",USD
,,,,,,,,,,,,
Other income & fees,,,,,,,,,,,,
Date,Description,Symbol,Amount,Currency
2026-12-10,Overnight fee,SPX500:CFD,-0.5,USD
"""


def _segnale(strategia, quando, d, entry, sl, uscita, tp=None):
    return {"strategia": strategia, "simbolo": ct.SIMBOLI[strategia],
            "quando": pd.Timestamp(quando, tz="Europe/Rome"), "direzione": d, "entry": entry,
            "sl": sl, "tp": tp, "uscita": uscita, "costo": 0.0}


def test_legge_estratto(tmp_path):
    f = tmp_path / "estratto.csv"
    f.write_text(CSV)
    trade, comm = ct.leggi_estratto(f)
    assert len(trade) == 5 and len(comm) == 1
    assert trade[0]["direzione"] == -1 and trade[1]["direzione"] == 1
    assert trade[0]["aperto"] == date(2026, 12, 10) and trade[0]["pnl"] == 24.21
    assert trade[4]["nome"] == "Caterpillar & Co" and trade[4]["quantita"] == 1000
    assert comm[0]["importo"] == -0.5


def test_abbina_per_prezzo_direzione_e_giorno(tmp_path):
    f = tmp_path / "estratto.csv"
    f.write_text(CSV)
    trade, _ = ct.leggi_estratto(f)
    segnali = [
        _segnale("orb_sp500", "2026-12-10 16:30", -1, 7158.44, 7175.0, 7145.0),   # preso (short a 7144)
        _segnale("orb_sp500", "2026-12-10 20:00", 1, 7300.0, 7290.0, 7310.0),     # long troppo lontano
        _segnale("vwap_gold", "2026-12-11 09:30", -1, 3730.8, 3740.0, 3740.0),    # oro: future > spot
    ]
    esito, fuori = ct.abbina(segnali, trade)
    assert esito[0][1]["apertura"] == 7144.21
    assert esito[1][1] is None
    assert esito[2][1]["simbolo"] == "XAU:CFD"
    assert sorted(t["simbolo"] for t in fuori) == ["CAT:CFD", "SPX500:CFD", "XPD:CFD"]


def test_oro_con_prezzo_incompatibile_non_si_abbina():
    trade = [{"aperto": date(2026, 12, 11), "simbolo": "XAU:CFD", "direzione": 1,
              "apertura": 3800.0, "chiusura": 3810.0, "pnl": 10.0}]
    esito, fuori = ct.abbina([_segnale("vwap_gold", "2026-12-11 10:00", 1, 3700.0, 3690.0, 3710.0)], trade)
    assert esito[0][1] is None and len(fuori) == 1


def test_r_reale_teorico_e_scarto_d_ingresso():
    s = _segnale("orb_sp500", "2026-12-10 16:30", -1, 7160.0, 7170.0, 7135.0)
    t = {"aperto": date(2026, 12, 10), "simbolo": "SPX500:CFD", "direzione": -1,
         "apertura": 7162.0, "chiusura": 7150.0, "pnl": 12.0}
    r = ct.righe_confronto([(s, t)])[0]
    assert abs(r["r_teorico"] - 2.5) < 1e-9          # target a 2,5 R, costo 0
    assert abs(r["r_reale"] - 1.2) < 1e-9            # (7162 − 7150) / 10
    assert abs(r["scarto_ingresso"] - 0.2) < 1e-9    # short 2 punti più in alto: meglio
    testo = ct.resoconto([r], [], [t], {"orb_sp500": date(2026, 12, 1)}, date(2026, 12, 1), date(2026, 12, 31))
    assert "orb_sp500" in testo and "+12.00" in testo


def test_resoconto_nasconde_ombra_non_prese_e_separa_copertura():
    s = _segnale("orb_cat", "2026-12-10 16:30", 1, 500.0, 495.0, 505.0)
    vecchio = {"aperto": date(2026, 9, 1), "simbolo": "SPX500:CFD", "direzione": 1,
               "apertura": 7000.0, "chiusura": 7010.0, "pnl": 10.0}
    altro = {"aperto": date(2026, 12, 10), "simbolo": "XPD:CFD", "direzione": 1,
             "apertura": 1000.0, "chiusura": 990.0, "pnl": -10.0}
    righe = ct.righe_confronto([(s, None)])
    cop = {"orb_sp500": date(2026, 10, 1), "orb_cat": date(2026, 10, 1)}
    testo = ct.resoconto(righe, [vecchio, altro], [vecchio, altro], cop, date(2026, 8, 1), date(2026, 12, 31))
    assert "Nascosti 1" in testo
    assert "prima della copertura dei dati: 1 trade" in testo
    assert "su altri strumenti: 1 trade, P&L -10.00" in testo
    assert "orb_cat*" in ct.resoconto(righe, [], [], cop, date(2026, 8, 1), date(2026, 12, 31), tutti=True)


def test_scrive_csv(tmp_path):
    s = _segnale("orb_sp500", "2026-12-10 16:30", -1, 7160.0, 7170.0, 7135.0)
    t = {"aperto": date(2026, 12, 10), "chiuso": date(2026, 12, 10), "simbolo": "SPX500:CFD",
         "direzione": -1, "quantita": 1.0, "apertura": 7162.0, "chiusura": 7150.0, "pnl": 12.0, "valuta": "USD"}
    altro = dict(t, simbolo="XPD:CFD", pnl=-10.5)
    righe = ct.righe_confronto([(s, t)])
    f = tmp_path / "out.csv"
    n = ct.scrivi_csv(f, righe, [altro], {"orb_sp500": date(2026, 12, 1)}, date(2026, 12, 1), date(2026, 12, 31))
    testo = f.read_text(encoding="utf-8-sig").splitlines()
    assert n == 2 and testo[0].startswith("tipo;data;")
    assert testo[1].startswith("segnale preso;2026-12-10;16:30;SPX500:CFD;orb_sp500;no;SHORT;7160;")
    assert ";1,2;2,5;-1,3" in testo[1]          # R reale, R teorico, differenza
    assert testo[2].startswith("fuori segnali (altro strumento);2026-12-10;;XPD:CFD") and ";-10,5;" in testo[2]


def test_grafico(tmp_path):
    import pytest
    pytest.importorskip("matplotlib")
    s = _segnale("orb_sp500", "2026-12-10 16:30", -1, 7160.0, 7170.0, 7135.0)
    t = {"aperto": date(2026, 12, 10), "chiuso": date(2026, 12, 10), "simbolo": "SPX500:CFD",
         "direzione": -1, "quantita": 1.0, "apertura": 7162.0, "chiusura": 7150.0, "pnl": 12.0, "valuta": "USD"}
    altro = dict(t, simbolo="XPD:CFD", pnl=-10.5)
    dati = ct.tabella(ct.righe_confronto([(s, t)]), [altro], {"orb_sp500": date(2026, 12, 1)},
                      date(2026, 12, 1), date(2026, 12, 31))
    f = tmp_path / "grafico.png"
    ct.disegna_grafico(f, dati, date(2026, 12, 1), date(2026, 12, 31))
    assert f.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


CONTO = """Date,Symbol,Type,Side,Quantity,Price,Margin,Value
2026-12-10T15:33:49.567Z,SPX500:CFD,Trade - Market,Sell,1,USD 7144.21,$357.21,USD 7144.21
2026-12-10T20:59:04.265Z,SPX500:CFD,Trade - Limit,Buy,1,USD 7120.00,$356.00,USD 7120.00
2026-12-10T16:00:00.000Z,SPX500:CFD,Trade - Market,Buy,1,USD 7100.00,$355.00,USD 7100.00
2026-12-10T17:00:00.000Z,SPX500:CFD,Trade - Stop,Sell,1,USD 7110.00,$355.50,USD 7110.00
2026-12-11T09:07:36.991Z,XAU:CFD,Trade - Market,Sell,1,USD 3718.53,$185.93,USD 3718.53
2026-12-11T09:09:55.113Z,XAU:CFD,Trade - Stop,Buy,1,USD 3720.00,$186.00,USD 3720.00
2026-12-11T14:00:00.000Z,XPD:CFD,Trade - Market,Buy,1,USD 1000,$200,USD 1000
2026-12-11T14:00:00.000Z,XPD:CFD,Trading fee,-,-,-,-,USD -2.50
2026-12-11T15:00:00.000Z,XPD:CFD,Trade - Market,Sell,1,USD 990,$198,USD 990
2026-12-11T15:00:00.000Z,XPD:CFD,Trading fee,-,-,-,-,USD -2.48
2026-12-11T15:30:00.000Z,CAT:CFD,Trade - Market,Buy,1000,USD 500,$100000,"USD 500,000"
2026-12-11T15:45:00.000Z,CAT:CFD,Trade - Market,Sell,1000,USD 501,$100200,"USD 501,000"
"""


def test_estratto_conto_orari_ordini_e_commissioni(tmp_path):
    (tmp_path / "pnl.csv").write_text(CSV)
    (tmp_path / "conto.csv").write_text(CONTO)
    trade, _ = ct.leggi_estratto(tmp_path / "pnl.csv")
    esecuzioni, commissioni = ct.leggi_conto(tmp_path / "conto.csv")
    assert ct.completa_con_conto(trade, esecuzioni, commissioni) == 5
    short, long_, oro, pd_, cat = trade
    assert short["ordine_chiusura"] == "limite" and f"{short['ora_apertura']:%H:%M}" == "16:33"   # ora italiana
    assert long_["ordine_apertura"] == "manuale" and long_["ordine_chiusura"] == "stop"
    assert oro["ordine_chiusura"] == "stop"
    assert abs(pd_["commissioni"] + 4.98) < 1e-9 and cat["commissioni"] == 0.0


def test_con_gli_orari_si_abbina_il_trade_vicino_al_segnale(tmp_path):
    (tmp_path / "pnl.csv").write_text(CSV)
    (tmp_path / "conto.csv").write_text(CONTO)
    trade, _ = ct.leggi_estratto(tmp_path / "pnl.csv")
    ct.completa_con_conto(trade, *ct.leggi_conto(tmp_path / "conto.csv"))
    # segnale short alle 16:30: il trade delle 16:33 sì; lo stesso segnale alle 12:00 no (ingresso oltre 2 ore)
    vicino = _segnale("orb_sp500", "2026-12-10 16:30", -1, 7158.44, 7175.0, 7145.0)
    lontano = _segnale("orb_sp500", "2026-12-10 12:00", -1, 7158.44, 7175.0, 7145.0)
    assert ct.abbina([vicino], trade)[0][0][1]["ordine_chiusura"] == "limite"
    assert ct.abbina([lontano], trade)[0][0][1] is None
