from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest

import registro

ROME, ET = registro.ROME_TZ, registro.ET_TZ
FINE = ROME.localize(datetime(2027, 3, 16, 15, 0))          # settimana sfasata


@pytest.fixture(autouse=True)
def registro_vuoto(tmp_path, monkeypatch):
    monkeypatch.setenv("STATO_PATH", str(tmp_path / "stato.json"))
    monkeypatch.setattr(registro, "_registro", None)


def _sig(direzione, entry, sl, tp, prezzo=None):
    return {"direzione": direzione, "entry": str(entry), "sl": str(sl), "tp": str(tp),
            "candela_fine": FINE, "prezzo_attuale": prezzo}


def _finto(ticker, period, interval):
    passo = 15 if interval == "15m" else 60
    idx = pd.date_range(FINE - timedelta(hours=2), periods=200, freq=f"{passo}min")
    if ticker == "^GSPC":
        c = np.minimum(100 + 0.2 * np.arange(len(idx)), 103.0)   # tocca il target
    elif ticker == "CAT":
        c = np.full(len(idx), 99.6)                              # piatto: chiusura forzata
    else:
        c = np.full(len(idx), 100.5)                             # swing ancora aperta
    return pd.DataFrame({"Open": c, "High": c + 0.05, "Low": c - 0.05, "Close": c, "Volume": 1}, index=idx)


def test_esiti_e_salvataggio():
    inviato = FINE + timedelta(minutes=2)
    registro.registra("orb_sp500", "^GSPC", _sig("LONG", 100, 99, 102.5, "100.20"), inviato)
    registro.registra("orb_cat", "CAT", _sig("SHORT", 100, 101, 97.5, "99.90"), inviato)
    registro.registra("kumo_nasdaq", "^NDX", _sig("LONG", 100, 98, 104), inviato)
    assert registro._tutti()[0]["scadenza"] == ROME.localize(datetime(2027, 3, 16, 20, 45))

    ora = ET.localize(datetime(2027, 3, 16, 16, 30)).astimezone(ROME)
    registro.valuta(_finto, ora)
    esiti = {r["strategia"]: (r["esito"], r["r"]) for r in registro._tutti()}
    assert esiti["orb_sp500"] == ("TARGET", pytest.approx(2.48, abs=0.01))
    # short da 100 chiuso a 99,6: +0,40 − costo azioni 0,54 (spread + commissione) = −0,14 R
    assert esiti["orb_cat"] == ("CHIUSURA", pytest.approx(-0.14, abs=0.01))
    assert esiti["kumo_nasdaq"] == (None, None)
    assert [r["strategia"] for r in registro.aperti(ora)] == ["kumo_nasdaq"]

    registro._registro = None                                     # ricarica dal file
    assert registro._tutti()[0]["esito"] == "TARGET"

    testo = registro.riepilogo(7, ora=ora + timedelta(days=1))
    assert "ORB S&amp;P500" in testo and "+2,48 R" in testo and "⏳ 1" in testo
    # confronto col backtest sugli stessi trade chiusi (R_ATTESO di strategie_config)
    r_cat = registro.R_ATTESO["orb_cat"][0]
    from testi import erre
    assert f"backtest {erre(r_cat)}" in testo
    assert "≈" not in testo and "💵" not in testo                 # senza RISCHIO_DOLLARI: solo R

    testo = registro.riepilogo(7, ora=ora + timedelta(days=1), rischio=40)
    r_sp = registro._tutti()[0]["r"]
    assert f"{erre(r_sp)} ≈ +{r_sp * 40:.2f} $".replace(".", ",") in testo
    tot = r_sp + registro._tutti()[1]["r"]
    assert f"💵 <b>Segnali inviati</b>: {erre(tot)} ≈ +{tot * 40:.2f} $ con 40 $ di rischio".replace(".", ",") in testo
    assert "I dollari sono R × il rischio per segnale" in testo


def test_stop_prima_del_target_nella_stessa_candela():
    registro.registra("orb_sp500", "^GSPC", _sig("LONG", 100, 99, 101), FINE)

    def candela_enorme(*a):
        idx = pd.date_range(FINE, periods=4, freq="15min")
        return pd.DataFrame({"Open": 100, "High": 102, "Low": 98, "Close": 100, "Volume": 1}, index=idx)
    registro.valuta(candela_enorme, FINE + timedelta(hours=1))
    assert registro._tutti()[0]["esito"] == "STOP"


def test_scadenza_nella_mezza_seduta():
    """24/12/2026: chiusura anticipata alle 13:00 ET → posizione teorica chiusa alle 12:45 ET (18:45 italiane)."""
    fine = ROME.localize(datetime(2026, 12, 24, 16, 30))
    registro.registra("orb_sp500", "^GSPC", {"direzione": "LONG", "entry": "100", "sl": "99", "tp": "102.5",
                                             "candela_fine": fine}, fine)
    assert registro._tutti()[0]["scadenza"] == ROME.localize(datetime(2026, 12, 24, 18, 45))


def _oro(prezzi, inizio):
    """Candele da 15 minuti dell'oro: (low, high, close) a partire da `inizio`."""
    idx = pd.date_range(inizio, periods=len(prezzi), freq="15min")
    return pd.DataFrame({"Open": [p[2] for p in prezzi], "High": [p[1] for p in prezzi],
                         "Low": [p[0] for p in prezzi], "Close": [p[2] for p in prezzi], "Volume": 1},
                        index=idx)


def _vwap_limite(direzione, entry, sl, tp):
    s = _sig(direzione, entry, sl, tp, str(entry + 3))
    s["ordine"] = "limite"
    return s


INVIO = FINE + timedelta(minutes=12)          # oro: 12 minuti dopo la chiusura della candela


def test_limite_eseguito_poi_target():
    registro.registra("vwap_gold", "GC=F", _vwap_limite("LONG", 100, 90, 120), INVIO)
    # candela 15:00 (prima dell'invio) ignorata; alle 15:30 torna a 100: eseguito; poi target
    df = _oro([(95, 105, 100), (102, 104, 103), (99.5, 104, 101), (101, 121, 120)], FINE)
    registro.valuta(lambda *a: df, FINE + timedelta(hours=2))
    rec = registro._tutti()[0]
    assert rec["esito"] == "TARGET" and rec["eseguito"] == FINE + timedelta(minutes=30)
    assert rec["r"] == pytest.approx(2.0 - registro._spread("vwap_gold") * 100 / 10, abs=0.001)


def test_limite_non_eseguito_se_tocca_prima_il_target_o_scade():
    registro.registra("vwap_gold", "GC=F", _vwap_limite("LONG", 100, 90, 120), INVIO)
    registro.registra("vwap_gold", "GC=F", _vwap_limite("SHORT", 200, 210, 180), INVIO)
    target = _oro([(101, 104, 103)] * 2 + [(110, 121, 120)] + [(95, 99, 96)] * 6, FINE)
    lontano = _oro([(190, 195, 193)] * 12, FINE)                 # lo short non torna mai a 200
    dati = {100: target, 200: lontano}
    ora = FINE + timedelta(minutes=45)
    for rec in registro._tutti():                                  # un df diverso per segnale
        registro._valuta_uno(rec, dati[int(rec["entry"])], ora)
    assert registro._tutti()[0]["esito"] == "NON ESEGUITO"
    assert registro._tutti()[1]["esito"] is None                   # limite ancora valido
    registro._valuta_uno(registro._tutti()[1], lontano, INVIO + timedelta(minutes=75))
    assert registro._tutti()[1]["esito"] == "NON ESEGUITO" and registro._tutti()[1]["r"] is None
    testo = registro.riepilogo(7, ora=FINE + timedelta(days=1))
    assert "<b>VWAP Reversal Oro</b>: 2 segnali | ✅ 0 ❌ 0 ⏭ 2 non eseguiti" in testo


def test_limite_stop_nella_candela_di_esecuzione():
    registro.registra("vwap_gold", "GC=F", _vwap_limite("LONG", 100, 90, 120), INVIO)
    df = _oro([(95, 105, 100), (89, 104, 95)], FINE)
    registro.valuta(lambda *a: df, FINE + timedelta(hours=1))
    rec = registro._tutti()[0]
    assert rec["esito"] == "STOP" and rec["r"] < -1


def test_da_chiudere_solo_intraday_inviate_e_una_volta():
    inviato = FINE + timedelta(minutes=2)
    registro.registra("orb_sp500", "^GSPC", _sig("LONG", 100, 99, 102.5), inviato)
    registro.registra("orb_cat", "CAT", _sig("LONG", 100, 99, 102.5), inviato, ombra=True)     # solo registro
    registro.registra("kumo_nasdaq", "^NDX", _sig("LONG", 100, 98, 104), inviato)             # swing
    limite = dict(_sig("SHORT", 3000, 3010, 2980), ordine="limite")
    registro.registra("vwap_gold", "GC=F", limite, inviato)                                     # non eseguito
    scad = registro._tutti()[0]["scadenza"]                     # 20:45 italiane (settimana sfasata)
    assert registro.da_chiudere(scad - timedelta(minutes=11)) == []
    assert [r["strategia"] for r in registro.da_chiudere(scad - timedelta(minutes=10))] == ["orb_sp500"]
    assert registro.da_chiudere(scad) == []                                                     # già scaduta
    registro._tutti()[3]["eseguito"] = inviato                                                   # limite eseguito
    ora = ROME.localize(datetime(2027, 3, 16, 21, 35))
    assert [r["strategia"] for r in registro.da_chiudere(ora)] == ["vwap_gold"]               # oro: 21:45
    recs = registro.da_chiudere(scad - timedelta(minutes=5))
    registro.segna_promemoria(recs, scad - timedelta(minutes=5))
    assert registro.da_chiudere(scad - timedelta(minutes=5)) == []                              # una sola volta
    registro._registro = None                                                                    # ricarica dal file
    assert registro._tutti()[0]["promemoria"] == scad - timedelta(minutes=5)


def test_da_chiudere_esclude_le_posizioni_gia_chiuse():
    registro.registra("orb_sp500", "^GSPC", _sig("LONG", 100, 99, 102.5), FINE + timedelta(minutes=2))
    scad = registro._tutti()[0]["scadenza"]
    registro._tutti()[0].update(esito="STOP", r=-1.0, chiuso=scad - timedelta(hours=1))
    assert registro.da_chiudere(scad - timedelta(minutes=10)) == []


def test_ora_del_tocco_e_da_avvisare():
    """Stop o target: si salva l'inizio della candela che li tocca. Avvisi solo per i segnali
    inviati, non per solo registro, chiusure già ricordate o esiti troppo vecchi."""
    inviato = FINE + timedelta(minutes=2)
    registro.registra("orb_sp500", "^GSPC", _sig("LONG", 100, 99, 102.5), inviato)
    registro.registra("orb_sp500", "^GSPC", _sig("LONG", 100, 99, 102.5), inviato, ombra=True)
    registro.registra("orb_cat", "CAT", _sig("SHORT", 100, 101, 97.5), inviato)
    ora = ET.localize(datetime(2027, 3, 16, 16, 30)).astimezone(ROME)
    chiusi = registro.valuta(_finto, ora)
    sp = registro._tutti()[0]
    assert sp["esito"] == "TARGET" and sp["toccato"] == FINE + timedelta(hours=1, minutes=15)   # massimo 102,5 alle 16:15
    assert len(chiusi) == 3
    registro._tutti()[2]["promemoria"] = ora - timedelta(minutes=20)              # CAT già ricordata
    assert [(r["strategia"], r["esito"]) for r in registro.da_avvisare(chiusi, ora)] == [("orb_sp500", "TARGET")]
    assert registro.da_avvisare(chiusi, sp["toccato"] + timedelta(hours=13)) == []   # troppo vecchio


def test_valuta_solo_intraday_inviati():
    inviato = FINE + timedelta(minutes=2)
    registro.registra("orb_sp500", "^GSPC", _sig("LONG", 100, 99, 102.5), inviato)
    registro.registra("orb_cat", "CAT", _sig("SHORT", 100, 101, 97.5), inviato, ombra=True)
    registro.registra("kumo_nasdaq", "^NDX", _sig("LONG", 100, 98, 99.9), inviato)
    scaricati = []
    def scarica(t, p, i):
        scaricati.append(t)
        return _finto(t, p, i)
    ora = ET.localize(datetime(2027, 3, 16, 16, 30)).astimezone(ROME)
    chiusi = registro.valuta(scarica, ora, registro.intraday_inviato)
    assert scaricati == ["^GSPC"] and [r["strategia"] for r in chiusi] == ["orb_sp500"]


def test_numeri_dei_segnali(tmp_path):
    """Ogni segnale inviato ha un numero progressivo; i solo registro no. I segnali salvati
    prima dei numeri li ricevono in ordine di invio; dopo un riavvio si riparte dal più alto."""
    for i, ombra in enumerate([False, True, False]):
        registro.registra("orb_sp500", "^GSPC", _sig("LONG", 100, 99, 102.5), FINE + timedelta(days=i), ombra=ombra)
    for r in registro._tutti():
        r.pop("numero", None)                       # come i record di prima della modifica
    registro._salva()
    registro._registro = None
    assert [r.get("numero") for r in registro._tutti()] == [1, None, 2]
    assert registro.riserva_numero() == 3            # riservato e non usato (invio fallito)
    registro.registra("orb_cat", "CAT", dict(_sig("SHORT", 100, 101, 97.5), numero=4), FINE + timedelta(days=5))
    registro.registra("orb_cat", "CAT", _sig("SHORT", 100, 101, 97.5), FINE + timedelta(days=6))
    assert [r.get("numero") for r in registro._tutti()] == [1, None, 2, 4, 5]
    registro._registro = None                        # riavvio: riparte dal più alto salvato
    assert registro.riserva_numero() == 6
