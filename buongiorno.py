"""
MESSAGGIO DEL BUONGIORNO — ogni giorno di mercato (lunedì–venerdì) alle 07:50

Serve prima di tutto a sapere che il bot è vivo: se una mattina il messaggio NON arriva,
qualcosa non va (servizio fermo su Railway, crediti finiti, deploy fallito...).

Contiene:
 - da quanto tempo il bot gira senza riavvii e l'ora dell'ultimo battito;
 - l'agenda del giorno (NFP, CPI, FOMC con l'orario di blocco, Wall Street, utili);
 - strategie attive e in solo registro;
 - i segnali del giorno di mercato precedente (il lunedì: da venerdì) con l'esito teorico;
 - le posizioni teoriche ancora aperte;
 - lo stato di salute: strategie in errore, dati Yahoo assenti o fermi, errori nei log.

Il testo è costruito da `testo()`, che riceve tutti i dati come argomenti (facile da testare).
"""

import logging
import threading
from datetime import datetime, time, timedelta
from typing import Dict, Iterable, List, Optional

import pytz

ROME_TZ = pytz.timezone("Europe/Rome")
GIORNI = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]
ESITI = {"TARGET": "🎯 target", "STOP": "🛑 stop", "CHIUSURA": "⏹ chiusura a fine periodo",
         "NESSUN DATO": "❔ nessun dato", "NON VALIDO": "❔ non valido",
         "NON ESEGUITO": "⏭ ordine limite non eseguito"}


class ContaErrori(logging.Handler):
    """Conta i messaggi di log di livello ERROR (per la riga di salute del buongiorno)."""

    def __init__(self):
        super().__init__(level=logging.ERROR)
        self._n = 0
        self._lock_n = threading.Lock()

    def emit(self, record):
        with self._lock_n:
            self._n += 1

    def preleva(self) -> int:
        """Restituisce il conteggio e lo azzera."""
        with self._lock_n:
            n, self._n = self._n, 0
            return n


def inizio_periodo(ora: datetime) -> datetime:
    """Mezzanotte (ora italiana) del giorno di mercato precedente (il lunedì: venerdì)."""
    giorno = ora.astimezone(ROME_TZ).date() - timedelta(days=1)
    while giorno.weekday() >= 5:
        giorno -= timedelta(days=1)
    return ROME_TZ.localize(datetime.combine(giorno, time(0, 0)))


def _durata(da: datetime, a: datetime) -> str:
    sec = max(0, (a - da).total_seconds())
    giorni, ore = int(sec // 86400), int(sec % 86400 // 3600)
    if giorni >= 1:
        return f"{giorni} giorn{'o' if giorni == 1 else 'i'}" + (f" e {ore} or{'a' if ore == 1 else 'e'}" if ore else "")
    if ore >= 1:
        return f"{ore} or{'a' if ore == 1 else 'e'}"
    return f"{int(sec // 60)} minuti"


def _r(x: float) -> str:
    return f"{x:+.2f}".replace(".", ",").replace("-", "−") + "R"


def _riga_segnale(r: dict, nomi: Dict[str, str]) -> str:
    nome = nomi.get(r["strategia"], r["strategia"])
    quando = r["inviato"]
    if r.get("esito") is None:
        esito = ("⏳ ordine limite in attesa" if r.get("ordine") == "limite" and r.get("eseguito") is None
                 else "⏳ ancora aperta")
    else:
        esito = ESITI.get(r["esito"], r["esito"])
        if r.get("r") is not None:
            esito += f" {_r(r['r'])}"
    return (("👻 " if r.get("ombra") else "") + f"{nome} {r['direzione']} "
            f"{GIORNI[quando.weekday()][:3]} {quando:%H:%M} → {esito}")


def testo(ora: datetime, avvio: datetime, ultimo_battito: Optional[datetime],
          agenda: List[str], attive: Iterable[str], ombra: Iterable[str],
          segnali: List[dict], aperte: List[str], problemi: List[str],
          errori_log: int, nomi: Dict[str, str]) -> str:
    """Testo HTML del messaggio. `segnali`: record del registro del periodo,
    `aperte`: righe già pronte delle posizioni teoriche aperte,
    `problemi`: righe già pronte dei problemi in corso."""
    righe = [f"☀️ <b>Buongiorno</b> · {GIORNI[ora.weekday()]} {ora:%d/%m}"]
    vivo = f"✅ Bot attivo da {_durata(avvio, ora)}"
    if ora - avvio < timedelta(hours=24):
        vivo += f" (riavviato {GIORNI[avvio.weekday()]} alle {avvio:%H:%M})"
    if ultimo_battito is not None:
        vivo += f" · ultimo controllo {ultimo_battito:%H:%M}"
    righe.append(vivo)

    righe += ["", "📅 <b>Oggi</b>"] + (agenda or ["Nessun evento in calendario"])

    attive, ombra = [nomi.get(n, n) for n in attive], [nomi.get(n, n) for n in ombra]
    righe += ["", "🎯 Attive: " + (" · ".join(attive) if attive else "nessuna")]
    if ombra:
        righe.append("👻 Solo registro: " + " · ".join(ombra))

    inizio = inizio_periodo(ora)
    titolo = "Ieri" if (ora.date() - inizio.date()).days == 1 else f"Da {GIORNI[inizio.weekday()]}"
    righe += ["", f"📒 <b>{titolo}</b>"]
    righe += [_riga_segnale(r, nomi) for r in sorted(segnali, key=lambda r: r["inviato"])] \
        or ["Nessun segnale"]

    if aperte:
        righe += ["", "📂 <b>Posizioni teoriche aperte</b>"] + aperte

    salute = list(problemi)
    if errori_log:
        salute.append(f"⚠️ {errori_log} errori nei log nelle ultime 24 ore: guarda Railway")
    righe += [""] + (["🔧 <b>Da controllare</b>"] + salute if salute
                     else ["🔧 Dati Yahoo regolari · nessun errore"])
    return "\n".join(righe)
