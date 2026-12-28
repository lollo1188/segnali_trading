"""
RITARDO DEI DATI YAHOO — misurato dal vivo

Ogni 30 minuti, a mercato aperto, il bot scarica l'ultima candela da 1 minuto di ogni
strumento usato e registra di quanti minuti è in ritardo rispetto all'ora attuale
(ora attuale − fine dell'ultima candela da 1 minuto). Le misure finiscono in
ritardi.json, accanto al file di stato (su Railway il volume /data), e nel resoconto
del sabato.

Serve a sapere se i controlli delle strategie leggono davvero la candela appena chiusa:
per esempio l'oro (GC=F) su Yahoo è ritardato di ~10 minuti.

⚠️ Se in un minuto non ci sono scambi la candela da 1 minuto manca: la misura può
   risultare più alta di 1-2 minuti (conta di più la media del massimo).
"""

import logging
import os
import threading
from datetime import datetime, timedelta
from typing import Dict, List, Optional

import pytz

import stato
from testi import numero

logger = logging.getLogger(__name__)
ROME_TZ = pytz.timezone("Europe/Rome")
GIORNI_CONSERVATI = 30
_lock = threading.Lock()


def percorso() -> str:
    return os.path.join(stato.cartella(), "ritardi.json")


def aggiungi(ticker: str, minuti: float, ora: Optional[datetime] = None) -> None:
    """Salva una misura e scarta quelle più vecchie di GIORNI_CONSERVATI."""
    ora = ora or datetime.now(ROME_TZ)
    with _lock:
        misure = list(stato.leggi_json(percorso(), []))
        misure.append({"ticker": ticker, "ora": ora, "minuti": round(float(minuti), 1)})
        limite = ora - timedelta(days=GIORNI_CONSERVATI)
        misure = [m for m in misure if m["ora"] >= limite]
        stato.scrivi_json(percorso(), misure)


def riepilogo(giorni: int = 7, ora: Optional[datetime] = None) -> Dict[str, dict]:
    """Per ticker: numero di misure, media e massimo degli ultimi `giorni` giorni."""
    ora = ora or datetime.now(ROME_TZ)
    dal = ora - timedelta(days=giorni)
    per_ticker: Dict[str, List[float]] = {}
    for m in stato.leggi_json(percorso(), []):
        if m["ora"] >= dal:
            per_ticker.setdefault(m["ticker"], []).append(m["minuti"])
    return {t: {"n": len(v), "media": sum(v) / len(v), "max": max(v)}
            for t, v in sorted(per_ticker.items())}


def _num(x: float) -> str:
    return numero(x, 1)


def blocco_resoconto(giorni: int = 7, ora: Optional[datetime] = None) -> str:
    """Riga per il resoconto del sabato ('' se non ci sono misure)."""
    r = riepilogo(giorni, ora)
    if not r:
        return ""
    parti = [f"{t} {_num(v['media'])} | {_num(v['max'])} min ({v['n']})" for t, v in r.items()]
    return ("\n⏱ <b>Ritardo dati Yahoo</b> (media | massimo, n. misure): " + " · ".join(parti) + "\n"
            "ℹ️ Il bot legge una candela appena chiusa solo se il ritardo è minore del margine "
            "dei controlli: 12 minuti per l'oro, 2 per gli altri strumenti.")
