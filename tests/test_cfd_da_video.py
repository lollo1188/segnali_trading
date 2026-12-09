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


def test_voci_uniche_tiene_il_nome_piu_letto():
    voci = [("IQV", "IQVIA Holdings", 9), ("IQV", "lQVIA Holdings", 2), ("AAPL", "Apple", 3)]
    assert c.voci_uniche(voci) == [("IQVIA Holdings", "IQV"), ("Apple", "AAPL")]


def test_collega_yahoo_categorie_e_doppioni(monkeypatch):
    tipi = {"IQV": ("EQUITY", "IQVIA Holdings Inc."), "IYW": ("ETF", "iShares U.S. Technology ETF"),
            "WFRD": ("EQUITY", "Weatherford International plc"), "AAPL": ("EQUITY", "Apple Inc."),
            "BUCK": ("MUTUALFUND", "Simplify Treasury Option Income ETF"),
            "IMA": ("EQUITY", "ImageneBio, Inc."), "MA": ("EQUITY", "Mastercard Incorporated"),
            "TEX": ("EQUITY", "Terex Corporation"), "VTEX": ("EQUITY", "VTEX")}
    monkeypatch.setattr(c, "_info_yahoo", lambda ts: {t: tipi.get(t) for t in ts})
    righe = c.collega_yahoo([
        ("IQVIA Holdings", "IQV"),
        ("lQVIA Holdings", "1QV"),            # doppione letto male: scartato
        ("iShares US Technology ETF", "YW"),  # I persa: corretto in IYW
        ("Weatherford International", "WFRD"),
        ("eaemeeiniiee", "WERD"),             # correzione nota -> WFRD già presente
        ("", "XC"),                           # senza nome e senza dati
        ("Apple", "AAPL"),
        ("Simplify Treasury Option", "BUCK"),
        ("Pure Storage", "PSTG"),             # nessun dato su Yahoo
        ("Mastercard", "MA"),
        ("VTEX", "VTEX"),
        ("VTEX", "TEX"),                      # V persa: Terex non c'entra, scartato
    ])
    assert [(r["categoria"], r["ticker_revolut"], r["yahoo_ok"]) for r in righe] == [
        ("Azioni", "IQV", "sì"), ("ETF", "IYW", "sì"), ("Azioni", "WFRD", "sì"), ("Azioni", "AAPL", "sì"),
        ("Altro", "BUCK", "sì"), ("Non verificato", "PSTG", "no"), ("Azioni", "MA", "sì"),
        ("Azioni", "VTEX", "sì")]


def test_correzione_ocr_solo_se_il_nome_torna(monkeypatch):
    # "ervice" non esiste; IERVICE neppure. "Mastercard" letto "A" -> IA esiste ma è un'altra società
    tipi = {"IA": ("EQUITY", "Altra Societa Inc.")}
    monkeypatch.setattr(c, "_info_yahoo", lambda ts: {t: tipi.get(t) for t in ts})
    righe = c.collega_yahoo([("Mastercard", "A")])
    assert [(r["ticker_revolut"], r["yahoo_ok"]) for r in righe] == [("A", "no")]


def test_somiglianza():
    assert c.somiglianza("Weatherford International", "Weatherford International plc") > 0.9
    assert c.somiglianza("Mastercard", "ImageneBio, Inc.") < c.SOGLIA_NOME


def test_stesso_ticker_per_due_nomi_diversi():
    # Lennox (LII) letto quasi sempre "LI", che però è Li Auto: Lennox passa alla lettura successiva
    coppie = [("LI", "Li Auto Inc")] * 8 + [("LI", "Lennox International")] * 5 + [("LII", "Lennox International")] * 2
    voci = c.voci_uniche(c.unisci(coppie))
    assert sorted(voci) == [("Lennox International", "LII"), ("Li Auto Inc", "LI")]


def test_ticker_con_etichetta():
    coppie = c.coppie_da_testo(["_ Nike\nNKE:CFD - Sportswear\nNatural Gas\nNGAS:CFD · Energy Products\n"])
    assert coppie == [("NKE", "Nike"), ("NGAS", "Natural Gas")]


def test_nome_senza_apice_finale():
    assert c.pulisci_nome("SPDR Gold Trust ‘") == "SPDR Gold Trust"
