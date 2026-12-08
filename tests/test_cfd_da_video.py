"""Lettura della lista CFD dai video: unione delle letture OCR (senza ffmpeg, tesseract e rete)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "strumenti"))

import cfd_da_video as c  # noqa: E402

FOTOGRAMMA_1 = """Shares CFDs
5) A2Z Cust2Mate Solutions
Corp
AZ:CFD
step Charter Communications
™ CHTR:CFD
> ASP Isotopes Inc
ASPICFD
"""
FOTOGRAMMA_2 = """™ CHTR:CFD
> ASP Isotopes Inc
ASPI:CFD
4 Willdan Group, Inc.
WLDN:CFD
"""
FOTOGRAMMA_3 = """> ASP Isotopes Inc
ASPI:CFD
4 Willdan Group, Inc.
WLDON:CFD
"""


def test_pulisci_nome():
    assert c.pulisci_nome("step Charter Communications") == "Charter Communications"
    assert c.pulisci_nome("> ASP Isotopes Inc") == "ASP Isotopes Inc"
    assert c.pulisci_nome("2) IQVIA Holdings") == "IQVIA Holdings"
    assert c.pulisci_nome("_ Centrais Eletricas Brasileiras S.A.") == "Centrais Eletricas Brasileiras S.A."
    assert c.pulisci_nome("T Rowe Price Growth Stock") == "T Rowe Price Growth Stock"
    assert c.pulisci_nome("ROL:‘CFD > Caris Life Sciences Inc") == "Caris Life Sciences Inc"


def test_unione_dei_fotogrammi():
    voci = c.unisci(c.coppie_da_testo([FOTOGRAMMA_1, FOTOGRAMMA_2, FOTOGRAMMA_3]))
    assert [(t, n) for t, n, _ in voci] == [
        ("AZ", "A2Z Cust2Mate Solutions Corp"),       # nome su due righe
        ("CHTR", "Charter Communications"),           # nel 2° fotogramma il nome è tagliato
        ("ASPI", "ASP Isotopes Inc"),                 # "ASPICFD" senza due punti, letto 3 volte
        ("WLDN", "Willdan Group, Inc."),              # lettura sbagliata WLDON in minoranza
    ]


def test_correzioni_ocr():
    assert "IYW" in c.candidati_ocr("YW")
    assert "IQV" in c.candidati_ocr("1QV")
    assert "AIPI" in c.candidati_ocr("AIPL")


def test_collega_yahoo_scarta_doppioni(monkeypatch):
    validi = {"IQV", "IYW", "WFRD", "AAPL"}
    monkeypatch.setattr(c, "_ha_dati", lambda ts: {t: t in validi for t in ts})
    righe = c.collega_yahoo([
        ("Azioni", "IQVIA Holdings", "IQV"),
        ("Azioni", "lQVIA Holdings", "1QV"),          # doppione letto male: scartato
        ("ETF", "iShares US Technology ETF", "YW"),   # I persa: corretto in IYW
        ("Azioni", "Weatherford International", "WFRD"),
        ("Azioni", "eaemeeiniiee", "WERD"),           # correzione nota -> WFRD già presente
        ("Azioni", "", "XC"),                         # senza nome e senza dati
        ("Azioni", "Apple", "AAPL"),
    ])
    assert [(r["categoria"], r["ticker_revolut"], r["yahoo_ok"]) for r in righe] == [
        ("Azioni", "IQV", "sì"), ("ETF", "IYW", "sì"), ("Azioni", "WFRD", "sì"), ("Azioni", "AAPL", "sì")]
