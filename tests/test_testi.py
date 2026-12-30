"""Numeri, durate e interruttori sì/no: uguali in tutti i messaggi e per tutte le variabili."""
from datetime import datetime, timedelta

from strategie_config import interruttore_da_env, margine, quantita_per_rischio
from testi import dollari, durata, erre, numero, numero_segnale, prezzo


def test_numero_e_erre():
    assert numero(1234.5) == "1234,50"
    assert numero(-0.4, segno=True) == "−0,40"
    assert numero(0.4, 1, segno=True) == "+0,4"
    assert erre(1.987) == "+1,99 R"
    assert erre(-1.05) == "−1,05 R"
    assert erre(0.84, 1) == "+0,8 R"


def test_durata():
    t0 = datetime(2026, 12, 22, 7, 50)
    casi = {timedelta(seconds=-5): "0 minuti", timedelta(minutes=1): "1 minuto", timedelta(minutes=45): "45 minuti",
            timedelta(hours=1, minutes=59): "1 ora", timedelta(hours=11, minutes=25): "11 ore",
            timedelta(days=1): "1 giorno", timedelta(days=1, hours=1): "1 giorno e 1 ora",
            timedelta(days=3, hours=4, minutes=5): "3 giorni e 4 ore"}
    for passato, atteso in casi.items():
        assert durata(t0, t0 + passato) == atteso, passato


def test_interruttore_da_env(monkeypatch, caplog):
    for valore, atteso in {"1": True, "Sì": True, " true ": True, "ON": True, "yes": True,
                           "0": False, "No": False, "false": False, "off": False}.items():
        monkeypatch.setenv("PROVA_X", valore)
        assert interruttore_da_env("PROVA_X", not atteso) is atteso, valore
    monkeypatch.setenv("PROVA_X", "")
    assert interruttore_da_env("PROVA_X", True) is True
    monkeypatch.delenv("PROVA_X")
    assert interruttore_da_env("PROVA_X", False) is False
    monkeypatch.setenv("PROVA_X", "forse")
    with caplog.at_level("WARNING"):
        assert interruttore_da_env("PROVA_X", True) is True
    assert "PROVA_X non valido" in caplog.text


def test_prezzo():
    assert prezzo(7388.8) == "7.388,80"
    assert prezzo(1234567.891, 0) == "1.234.568"
    assert prezzo(0.004) == "0,00"
    assert prezzo(0.5, 4, togli_zeri=True) == "0,5"
    assert prezzo(2, 4, togli_zeri=True) == "2"
    assert prezzo(1234.5, 4, togli_zeri=True) == "1.234,5"


def test_margine():
    assert margine(0.32, 7295, "^GSPC") == (0.32 * 7295 / 20, 20)
    assert margine("2", "588", "CAT") == (2 * 588 / 5, 5)
    assert margine(1, 100, "SCONOSCIUTO") is None
    assert margine(1, None, "^GSPC") is None and margine(1, 0, "^GSPC") is None
    assert margine(1, 100, "X", leve={"X": 10}) == (10.0, 10)


def test_numero_segnale():
    assert numero_segnale({"numero": 27}) == " #27"
    assert numero_segnale({}) == "" and numero_segnale({"numero": None}) == ""


def test_dollari_e_quantita_per_rischio():
    assert dollari(-9.3) == "−9,30 $" and dollari(1234.5) == "+1.234,50 $" and dollari(0) == "+0,00 $"
    assert quantita_per_rischio(40, 125.3) == 0.32 and quantita_per_rischio(40, -18.6) == 2.15
    assert quantita_per_rischio(0, 10) is None and quantita_per_rischio(40, 0) is None
