"""Messaggio del buongiorno: testo, periodo dei segnali, agenda del giorno, invio dal bot."""
import logging
from datetime import date, datetime, timedelta

import buongiorno
import registro
from news_filter import agenda_del_giorno

ROME = buongiorno.ROME_TZ
NOMI = {"orb_sp500": "ORB S&amp;P500", "vwap_gold": "VWAP Oro", "orb_cat": "ORB CAT",
        "orb_avgo": "ORB AVGO"}


def _ora(*a):
    return ROME.localize(datetime(*a))


def _testo(**kw):
    base = dict(ora=_ora(2026, 12, 9, 7, 50), avvio=_ora(2026, 12, 2, 23, 27),
                ultimo_battito=_ora(2026, 12, 9, 7, 47), agenda=[], attive=["vwap_gold", "orb_sp500"],
                ombra=["orb_cat"], segnali=[], aperte=[], problemi=[], errori_log=0, nomi=NOMI)
    base.update(kw)
    return buongiorno.testo(**base)


def test_periodo_ieri_e_lunedi_da_venerdi():
    assert buongiorno.inizio_periodo(_ora(2026, 12, 9, 7, 50)) == _ora(2026, 12, 8, 0, 0)
    assert buongiorno.inizio_periodo(_ora(2026, 12, 14, 7, 50)) == _ora(2026, 12, 11, 0, 0)   # lunedì
    assert "<b>Da venerdì</b>" in _testo(ora=_ora(2026, 12, 14, 7, 50))
    assert "<b>Ieri</b>" in _testo()


def test_testo_completo():
    segnali = [
        {"strategia": "vwap_gold", "direzione": "SHORT", "inviato": _ora(2026, 12, 8, 16, 12),
         "esito": "STOP", "r": -1.0},
        {"strategia": "orb_sp500", "direzione": "LONG", "inviato": _ora(2026, 12, 8, 15, 47),
         "esito": "TARGET", "r": 1.85},
        {"strategia": "orb_cat", "direzione": "LONG", "inviato": _ora(2026, 12, 8, 16, 2),
         "esito": None, "r": None, "ombra": True},
    ]
    t = _testo(segnali=segnali, agenda=["⚠️ FOMC dicembre: strategie bloccate 20:50–22:15"])
    assert "Bot attivo da 6 giorni e 8 ore" in t and "ultimo controllo 07:47" in t
    assert "riavviato" not in t
    assert "FOMC dicembre" in t
    assert "Attive: VWAP Oro · ORB S&amp;P500" in t and "Solo registro: ORB CAT" in t
    # in ordine di invio, con esito e R
    i1, i2 = t.index("ORB S&amp;P500 LONG mar 15:47 → 🎯 target +1,85 R"), t.index("VWAP Oro SHORT mar 16:12 → 🛑 stop −1,00 R")
    assert i1 < i2
    assert "👻 ORB CAT LONG mar 16:02 → ⏳ ancora aperta" in t
    assert "Dati Yahoo regolari · nessun errore" in t


def test_vuoto_riavvio_e_problemi():
    t = _testo(avvio=_ora(2026, 12, 9, 4, 12), problemi=["⏸ Dati fermi: <code>GC=F</code>"], errori_log=3)
    assert "Bot attivo da 3 ore (riavviato mercoledì alle 04:12)" in t
    assert "Nessun evento in calendario" in t and "Nessun segnale" in t
    assert "Da controllare" in t and "Dati fermi" in t and "3 errori nei log" in t
    assert "nessun errore" not in t


def test_agenda_del_giorno():
    fomc = agenda_del_giorno(date(2026, 12, 9), ["orb_sp500"], NOMI)
    assert fomc[0] == "⚠️ FOMC dicembre (decisione 14:00 ET): strategie bloccate 19:50–21:15"
    assert "🇺🇸 Wall Street 15:30–22:00" in fomc
    utili = agenda_del_giorno(date(2026, 12, 10), ["orb_avgo", "orb_sp500"], NOMI)
    assert "📊 Risultati trimestrali: ORB AVGO bloccata oggi" in utili
    assert agenda_del_giorno(date(2026, 12, 10), ["orb_sp500"], NOMI)[-1].startswith("🇺🇸")   # AVGO non attiva
    assert "Mezza seduta: Wall Street 15:30–19:00" in agenda_del_giorno(date(2026, 12, 24))[0]
    natale = agenda_del_giorno(date(2026, 12, 25))
    assert any("Wall Street chiusa" in r for r in natale) and any("oro chiuso" in r for r in natale)
    # settimana con ora legale USA già iniziata ed europea no: Wall Street apre alle 14:30
    assert "🇺🇸 Wall Street 14:30–21:00" in agenda_del_giorno(date(2027, 3, 16))


def test_conta_errori():
    c = buongiorno.ContaErrori()
    log = logging.getLogger("prova_buongiorno")
    log.addHandler(c)
    log.error("uno"); log.warning("non conta"); log.error("due")
    assert c.preleva() == 2 and c.preleva() == 0


def test_job_buongiorno_invia(bot, monkeypatch, tmp_path):
    monkeypatch.setenv("STATO_PATH", str(tmp_path / "stato.json"))
    monkeypatch.setattr(registro, "_registro", None)
    inviati = []
    monkeypatch.setitem(bot, "send_testo", lambda t, **k: inviati.append(t) or True)
    monkeypatch.setitem(bot, "job_valuta_registro", lambda: None)
    ieri = datetime.now(ROME) - timedelta(days=1)
    while ieri.weekday() >= 5:
        ieri -= timedelta(days=1)
    registro.registra("orb_sp500", "^GSPC", {"direzione": "LONG", "entry": "100", "sl": "99", "tp": "102",
                                             "candela_fine": ieri.replace(hour=15, minute=45)},
                      ieri.replace(hour=15, minute=47))
    bot["job_buongiorno"]()
    assert len(inviati) == 1
    t = inviati[0]
    assert t.startswith("☀️ <b>Buongiorno</b>") and "Bot attivo da" in t
    assert "ORB S&amp;P500 LONG" in t
