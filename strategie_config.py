"""
CATALOGO DELLE STRATEGIE — l'unico posto con i dati di ogni strategia

Per aggiungere una strategia:
 1. una riga in STRATEGIE (qui sotto);
 2. la funzione del segnale in strategies.py;
 3. il job e il suo orario in main.py (JOB_STRATEGIE).
Registro, rischio totale, buongiorno, misura dei ritardi e backtest leggono da qui:
nome, strumento, gruppo, costi e regola di chiusura teorica.
Un test (tests/test_config.py) controlla che ogni strategia abbia il suo job.
"""
import logging
import os
from dataclasses import dataclass
from datetime import time
from typing import Dict

# ── Strumenti (simboli Yahoo Finance) ─────────────────────────────────────────
TICKER_GOLD = "GC=F"   # future COMEX: su Revolut l'oro è SPOT, i prezzi differiscono (vedi notifier)
TICKER_SP500 = "^GSPC"
TICKER_NASDAQ = "^NDX"
TICKER_ANT = os.environ.get("TICKER_ANT", "ANT")     # Anthropic PBC, Nasdaq (da giovedì 19/11/2026)
TICKER_CAT = os.environ.get("TICKER_CAT", "CAT")     # Caterpillar, NYSE
TICKER_AVGO = os.environ.get("TICKER_AVGO", "AVGO")  # Broadcom, Nasdaq

def numero_da_env(nome: str, default: float) -> float:
    """Numero da una variabile di Railway; accetta anche la virgola ("1,5").
    Assente o vuota: default. Non valida: default, con un avviso nei log."""
    valore = os.environ.get(nome, "").strip().replace(",", ".")
    if not valore:
        return default
    try:
        return float(valore)
    except ValueError:
        logging.getLogger(__name__).warning(f"{nome} non valido: uso {default}")
        return default


SI = ("1", "sì", "si", "true", "on", "yes")
NO = ("0", "no", "false", "off")


def interruttore_da_env(nome: str, default: bool) -> bool:
    """Interruttore sì/no da una variabile di Railway: 1/0, sì/no, true/false, on/off
    (maiuscole e spazi non contano). Assente o vuota: default. Non valida: default, con un
    avviso nei log."""
    valore = os.environ.get(nome, "").strip().lower()
    if not valore:
        return default
    if valore in SI:
        return True
    if valore in NO:
        return False
    logging.getLogger(__name__).warning(f"{nome} non valido ({valore!r}): uso {'sì' if default else 'no'}")
    return default


# Leva dei CFD su Revolut (dagli estratti del conto): serve solo per stimare nel messaggio
# il margine che la quantità consigliata blocca (margine ≈ quantità × prezzo ÷ leva).
LEVA_REVOLUT = {TICKER_GOLD: 20, TICKER_SP500: 20, TICKER_NASDAQ: 20,
                TICKER_ANT: 5, TICKER_CAT: 5, TICKER_AVGO: 5}



def quantita_per_rischio(rischio: float, distanza: float):
    """Unità da aprire per perdere `rischio` dollari allo stop (1 unità = 1 $ per punto),
    arrotondate a 2 decimali come le accetta Revolut. None senza rischio o distanza."""
    if not rischio or rischio <= 0 or not distanza:
        return None
    return round(rischio / abs(distanza), 2)


def margine(quantita: float, prezzo, ticker: str, leve: Dict[str, int] = LEVA_REVOLUT):
    """Margine stimato che la quantità blocca su Revolut: (quantità × prezzo ÷ leva, leva).
    None se mancano la leva dello strumento o un prezzo valido."""
    leva = leve.get(ticker or "")
    try:
        prezzo, quantita = float(prezzo), float(quantita)
    except (TypeError, ValueError):
        return None
    if not leva or prezzo <= 0:
        return None
    return quantita * prezzo / leva, leva


# ── Orari dell'oro (ora italiana) ─────────────────────────────────────────────
# Usati da bot (strategies.py, main.py), backtest, registro e verifica: cambiali solo qui.
CHIUSURA_INTRADAY_ORO = time(21, 45)   # chiusura forzata delle intraday sull'oro
# VWAP Reversal: candele chiuse con inizio 08:00–21:15 (l'ultima si chiude alle 21:30,
# così il segnale arriva prima delle 21:45)
FINESTRA_VWAP_ORO = (time(8, 0), time(21, 15))
RANGE_ASIATICO = (time(6, 0), time(8, 0))    # London Sweep: range da rompere
FINESTRA_LONDON = (time(8, 0), time(10, 0))  # London Sweep: controlli del bot

# Orari delle strategie USA, in ora di New York (ET). Usati da bot (main.py, strategies.py),
# backtest.py e verifica_backtest.py. Nelle mezze sedute la chiusura è anticipata:
# vedi news_filter.chiusura_intraday_et.
APERTURA_USA_ET = time(9, 30)                # apertura di Wall Street; prima candela 15 min = opening range
CHIUSURA_USA_ET = time(16, 0)                # chiusura di Wall Street (mezze sedute: news_filter.MEZZE_SEDUTE_USA)
CHIUSURA_INTRADAY_ET = time(15, 45)          # chiudi le intraday 15 min prima della chiusura
ULTIMI_INGRESSI_AZIONI_ET = time(14, 30)     # ORB azioni: ultimo controllo
INIZIO_ORB_SP500_ET = time(9, 45)            # ORB S&P500: primo controllo
INIZIO_ORB_AZIONI_ET = time(10, 0)           # ORB azioni: primo controllo
FINESTRA_KUMO_NASDAQ_ET = (time(9, 30), time(15, 35))   # Kumo Nasdaq: controlli del bot (ai :32)
CANDELE_KUMO_NASDAQ_ET = (time(9, 30), time(15, 0))     # Kumo Nasdaq: inizio delle candele 1H valutate

# Durata in minuti delle candele Yahoo usate (Strategia.candele, intervalli di get_data)
MINUTI_CANDELA = {"1m": 1, "5m": 5, "15m": 15, "30m": 30, "1h": 60, "1d": 1440}

# ── Costi Revolut ─────────────────────────────────────────────────────────────
# Spread andata+ritorno in % del VALORE della posizione.
# Fonti: schermata ordine CFD S&P 500 (≈0,0187%) e KID Revolut del 28/04/2026:
# indici ≈0,0042% (prudenziale 0,02%), azioni ≈0,0394%, materie prime ≈0,0375%.
# Oro (schermata ordine XAU:CFD): spread 0,14$ su 1.785,82$ di esposizione ≈ 0,0078%
# (prudenziale 0,01%). Spread e tasso variano per orario e strumento: ricontrolla nell'app.
SPREAD = {"indici": 0.0002, "oro": 0.0001, "materie_prime": 0.0004, "azioni": 0.0004}
# Commissione di trading andata+ritorno, in % del valore: solo sui CFD su AZIONI ed ETF,
# 0,25% a ogni esecuzione (apertura e chiusura). Fonte: estratto conto Revolut 08–12/2026,
# 49 titoli, commissione tra 0,23% e 0,27% del valore di ogni ordine. Indici, oro e materie
# prime: nessuna commissione.
COMMISSIONE = {"azioni": 0.005}
# Costo totale andata+ritorno (spread + commissione): quello usato da bot, registro e backtest
COSTI = {k: v + COMMISSIONE.get(k, 0.0) for k, v in SPREAD.items()}
# Commissione notturna sulle posizioni LONG: tasso base (≈3,8%) + mark-up Revolut (3%)
TASSO_BASE_ANNUO = 0.038
MARKUP_REVOLUT = 0.03
FINANZIAMENTO_ANNUO = TASSO_BASE_ANNUO + MARKUP_REVOLUT        # ≈ 6,8% annuo


@dataclass(frozen=True)
class Strategia:
    nome: str            # nome completo (HTML: & → &amp;), nel registro e nel resoconto
    breve: str           # nome breve, nei messaggi (rischio totale, buongiorno)
    ticker: str          # strumento Yahoo: prezzo attuale, registro, misura del ritardo
    gruppo: str          # strumenti che si muovono insieme (rischio concentrato)
    spread: float        # costo andata+ritorno in % del valore (spread + commissione: COSTI)
    candele: str         # timeframe con cui il registro segue la posizione teorica
    chiusura: str        # chiusura forzata della posizione teorica:
                         #   "oro" 21:45 italiane · "usa" 15:45 New York · "swing" dopo
                         #   14 giorni · "giornaliera" regole del ritracciamento
    descrizione: str = ""  # timeframe e note brevi, nel messaggio di avvio
    pausa_ore: int = 0   # ore prima di riproporre un segnale nella stessa direzione
                         # (bot e backtest); 0 = strategia giornaliera, senza pausa


STRATEGIE: Dict[str, Strategia] = {
    "vwap_gold": Strategia("VWAP Reversal Oro", "VWAP Oro", TICKER_GOLD, "oro",
                           COSTI["oro"], "15m", "oro", "15min · ordine limite", pausa_ore=4),
    "london_sweep": Strategia("London Sweep Oro", "London Sweep", TICKER_GOLD, "oro",
                              COSTI["oro"], "15m", "oro", "15min · 08–10", pausa_ore=12),
    "orb_sp500": Strategia("ORB S&amp;P500", "ORB S&amp;P500", TICKER_SP500, "azionario USA",
                           COSTI["indici"], "15m", "usa", "15min", pausa_ore=8),
    "kumo_gold_4h": Strategia("Kumo Oro 4H", "Kumo Oro", TICKER_GOLD, "oro",
                              COSTI["oro"], "1h", "swing", "swing", pausa_ore=12),
    "kumo_nasdaq": Strategia("Kumo Nasdaq 1H", "Kumo Nasdaq", TICKER_NASDAQ, "azionario USA",
                             COSTI["indici"], "1h", "swing", "swing", pausa_ore=8),
    "orb_ant": Strategia("ORB Anthropic PBC", "ORB Anthropic PBC", TICKER_ANT, "azionario USA",
                         COSTI["azioni"], "15m", "usa", "15min", pausa_ore=8),
    "orb_cat": Strategia("ORB CAT", "ORB CAT", TICKER_CAT, "azionario USA",
                         COSTI["azioni"], "15m", "usa", "15min", pausa_ore=8),
    "orb_avgo": Strategia("ORB AVGO", "ORB AVGO", TICKER_AVGO, "azionario USA",
                          COSTI["azioni"], "15m", "usa", "15min", pausa_ore=8),
    "pullback_sp500": Strategia("Ritracciamento S&amp;P500", "Ritracciamento S&amp;P500", TICKER_SP500,
                                "azionario USA", COSTI["indici"], "1d", "giornaliera", "giornaliero, solo long"),
    "pullback_avgo": Strategia("Ritracciamento AVGO", "Ritracciamento AVGO", TICKER_AVGO,
                               "azionario USA", COSTI["azioni"], "1d", "giornaliera", "giornaliero, solo long"),
    "pullback_nasdaq": Strategia("Ritracciamento Nasdaq 100", "Ritracciamento Nasdaq", TICKER_NASDAQ,
                                 "azionario USA", COSTI["indici"], "1d", "giornaliera", "giornaliero, solo long"),
}

# Strategie in solo registro anche senza la variabile STRATEGIE_OMBRA.
# Per spegnerle del tutto: STRATEGIE_SPENTE; per riceverne i segnali: toglierle da qui.
OMBRA_PREDEFINITE = {"pullback_nasdaq"}      # dal 9/12/2026: unico candidato di backtest.py nuovi

# Risultato atteso dal backtest, per il confronto nel resoconto del sabato (registro.py).
# Per aggiornarlo: python3 backtest.py r_attesi  e incolla qui il risultato.
# Le strategie intraday hanno solo ~60 giorni di dati: con pochi trade il valore è indicativo.
# python3 backtest.py r_attesi — 10/12/2026
R_ATTESO = {   # strategia: (R medio a trade al netto dei costi, trade nel backtest)
    "vwap_gold": (0.73, 9),         # 11/12/2026: ordine limite 1h, solo trade eseguiti (come il registro)
    "london_sweep": (-0.12, 7),
    "orb_sp500": (0.16, 59),
    "kumo_gold_4h": (0.61, 11),        # 31/12/2026: candele 4H su griglia fissa UTC (resample_4h)
    "kumo_nasdaq": (-1.04, 5),
    "orb_cat": (-0.35, 42),         # 12/12/2026: con la commissione azioni (0,5% andata+ritorno)
    "orb_avgo": (-0.34, 49),        # 12/12/2026: idem
    "pullback_sp500": (0.06, 506),
    "pullback_nasdaq": (0.02, 609),
    "pullback_avgo": (-0.00, 262),  # 12/12/2026: idem (PF 0,98, prima 1,44)
}

# Backtest su molti anni (docs/BACKTEST.md, "Storia lunga con Dukascopy"), misurati il 30–31/12/2026
# con i dati Dukascopy: il bot non li ricalcola. Nel messaggio di avvio stanno accanto a R_ATTESO
# (periodo recente di Yahoo); nel resoconto del sabato sono il riferimento quando ci sono.
R_STORICO = {   # strategia: (R medio a trade al netto dei costi, trade, periodo, nota)
    "london_sweep": (-0.10, 145, "2019–2026", ""),
    "orb_sp500": (-0.01, 3149, "2017–2026", ""),
    "kumo_gold_4h": (0.20, 143, "2003–2026", "oro spot, indicativo"),   # con commissione notturna
    "kumo_nasdaq": (-0.30, 39, "2019–2026", ""),
}
NON_TESTABILI_SU_ANNI = {"vwap_gold"}      # servono i volumi veri, che Dukascopy non ha

# Strategie giornaliere: R_ATTESO è già un backtest su decenni, dall'anno indicato (backtest.r_attesi)
INIZIO_BACKTEST_GIORNALIERO = {"pullback_sp500": 1993, "pullback_nasdaq": 1985, "pullback_avgo": 2010}

# Nome mostrato nei messaggi del ritracciamento (ENTRATA, MANTIENI, ESCI...)
NOME_STRUMENTO = {"pullback_sp500": "S&P 500", "pullback_avgo": "Broadcom (AVGO)",
                  "pullback_nasdaq": "Nasdaq 100"}


def giornaliere():
    """Chiavi del ritracciamento giornaliero."""
    return [k for k, s in STRATEGIE.items() if s.chiusura == "giornaliera"]
