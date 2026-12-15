"""
COMANDI IN CHAT — le risposte del bot ai comandi Telegram

Il bot ascolta la chat di CHAT_ID (main.ascolta_comandi) e risponde con i testi preparati qui.
Comandi di sola lettura: nessuno cambia strategie, segnali o impostazioni.
Le funzioni ricevono i dati già pronti (niente rete né variabili globali), così si testano da sole.
"""
from datetime import date, datetime, timedelta
from typing import Callable, Dict, Iterable, List, Optional, Tuple

# Comando -> descrizione (anche nel menu "/" di Telegram, impostato all'avvio)
COMANDI: List[Tuple[str, str]] = [
    ("stato", "il bot funziona? quali strategie sono attive"),
    ("posizioni", "posizioni teoriche aperte"),
    ("resoconto", "risultati degli ultimi 7 giorni (/resoconto 30 per 30 giorni)"),
    ("agenda", "eventi di oggi e domani che bloccano le strategie"),
    ("aiuto", "questo elenco"),
]
GIORNI_RESOCONTO = 7          # /resoconto senza numero
MAX_GIORNI_RESOCONTO = 365
MAX_CARATTERI = 4000          # Telegram accetta messaggi fino a 4096 caratteri
LINEA = "━━━━━━━━━━━━━━━━━━━━"
GIORNI_SETTIMANA = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]


def interpreta(testo: str) -> Tuple[str, str]:
    """'/Resoconto@nomebot 30' -> ('resoconto', '30'). Testo senza '/' -> ('', '')."""
    parti = (testo or "").strip().split(maxsplit=1)
    if not parti or not parti[0].startswith("/"):
        return "", ""
    comando = parti[0][1:].split("@")[0].lower()
    return comando, (parti[1].strip() if len(parti) > 1 else "")


def giorni_resoconto(argomento: str) -> int:
    """Numero di giorni per /resoconto: da 1 a 365; altrimenti 7."""
    try:
        n = int(argomento)
    except (TypeError, ValueError):
        return GIORNI_RESOCONTO
    return n if 1 <= n <= MAX_GIORNI_RESOCONTO else GIORNI_RESOCONTO


def testo_aiuto() -> str:
    return "\n".join(["<b>Comandi disponibili:</b>"]
                     + [f"/{c} — {d}" for c, d in COMANDI]
                     + ["", "ℹ️ Solo consultazione: i comandi non cambiano nulla nel bot."])


def durata(da: datetime, a: datetime) -> str:
    sec = max(0, int((a - da).total_seconds()))
    giorni, ore, minuti = sec // 86400, sec % 86400 // 3600, sec % 3600 // 60
    if giorni:
        return f"{giorni} g {ore} h"
    if ore:
        return f"{ore} h {minuti} min"
    return f"{minuti} min"


def testo_stato(ora: datetime, avvio: datetime, ultimo_battito: Optional[datetime],
                strategie: Iterable[str], nomi: Dict[str, str], spente: Iterable[str],
                ombra: Iterable[str], blocchi: Dict[str, str]) -> str:
    """blocchi: strategia -> motivo del blocco per notizie in corso."""
    strategie, spente, ombra = list(strategie), set(spente), set(ombra)
    attive = [k for k in strategie if k not in spente and k not in ombra]
    nome = lambda ks: " · ".join(nomi.get(k, k) for k in ks)          # noqa: E731
    battito = f" · ultimo controllo {ultimo_battito:%H:%M}" if ultimo_battito else ""
    righe = [f"🤖 <b>Stato del bot — {ora:%d/%m %H:%M}</b>", LINEA,
             f"✅ Attivo da {durata(avvio, ora)} (riavvio {avvio:%d/%m %H:%M}){battito}", "",
             f"📡 <b>Segnali su Telegram ({len(attive)}):</b> {nome(attive) or 'nessuna'}"]
    if ombra:
        k_ombra = [k for k in strategie if k in ombra]
        righe.append(f"👻 <b>Solo registro ({len(k_ombra)}):</b> {nome(k_ombra)}")
    if spente:
        k_spente = [k for k in strategie if k in spente]
        righe.append(f"⛔ <b>Spente ({len(k_spente)}):</b> {nome(k_spente)}")
    righe.append("")
    if blocchi:
        per_motivo: Dict[str, List[str]] = {}
        for k, motivo in blocchi.items():
            per_motivo.setdefault(motivo, []).append(k)
        righe.append("🛑 <b>Blocchi per notizie in corso:</b>")
        righe += [f"• {motivo}: {nome(ks)}" for motivo, ks in per_motivo.items()]
    else:
        righe.append("🛑 Blocchi per notizie: nessuno in corso")
    return "\n".join(righe)


def _prezzo(x: float) -> str:
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _quando(t: datetime, ora: datetime) -> str:
    return f"{t:%H:%M}" if t.date() == ora.date() else f"{t:%d/%m %H:%M}"


def _riga_posizione(r: dict, ora: datetime, nomi: Dict[str, str],
                    prezzo: Callable[[str], Optional[float]]) -> List[str]:
    long = r["direzione"] == "LONG"
    titolo = (f"{'🟢' if long else '🔴'} <b>{nomi.get(r['strategia'], r['strategia'])} {r['direzione']}</b>"
              + (" 👻 <i>solo registro</i>" if r.get("ombra") else "")
              + f" · dalle {_quando(r['inviato'], ora)}")
    livelli = f"   entrata {_prezzo(r['entry'])} · stop {_prezzo(r['sl'])} · target {_prezzo(r['tp'])}"
    righe = [titolo, livelli]
    if r.get("ordine") == "limite" and not r.get("eseguito"):
        fine = r.get("limite_fine")
        righe.append("   ⏳ ordine limite non ancora eseguito"
                     + (f" (valido fino alle {_quando(fine, ora)})" if fine and fine > ora else ""))
    else:
        try:
            px = prezzo(r.get("ticker", ""))
        except Exception:
            px = None
        rischio = abs(r["entry"] - r["sl"])
        if px and rischio > 0:
            erre = (px - r["entry"]) * (1 if long else -1) / rischio
            erre_txt = f"{erre:+.1f}".replace(".", ",")
            righe.append(f"   ora {_prezzo(px)} ({erre_txt}R)")
    scad = r.get("scadenza")
    if scad:
        righe.append(f"   chiusura teorica entro le {_quando(scad, ora)}")
    return righe


def testo_posizioni(ora: datetime, aperti: List[dict], posizioni_pb: Dict[str, dict],
                    giornaliere: Iterable[str], nomi: Dict[str, str], spente: Iterable[str],
                    prezzo: Callable[[str], Optional[float]]) -> str:
    """aperti: registro.aperti(); posizioni_pb: posizioni teoriche del ritracciamento;
    prezzo(ticker): prezzo attuale o None."""
    spente = set(spente)
    righe = [f"📂 <b>Posizioni teoriche aperte — {ora:%d/%m %H:%M}</b>", LINEA]
    for r in sorted(aperti, key=lambda r: r["inviato"]):
        righe += _riga_posizione(r, ora, nomi, prezzo) + [""]
    if not aperti:
        righe += ["Nessuna posizione intraday o swing aperta.", ""]
    for k in giornaliere:
        if k in spente:
            continue
        pos = posizioni_pb.get(k)
        if not pos:
            righe.append(f"📈 {nomi.get(k, k)}: nessuna posizione")
            continue
        ingresso = pos.get("entry_date")
        if isinstance(ingresso, date) and ingresso > ora.date():
            righe.append(f"📈 <b>{nomi.get(k, k)}</b>: ingresso previsto il {ingresso:%d/%m} all'apertura")
        else:
            righe.append(f"📈 <b>{nomi.get(k, k)}</b>: LONG"
                         + (f" dal {ingresso:%d/%m}" if isinstance(ingresso, date) else ""))
    righe += [LINEA, "ℹ️ Posizioni TEORICHE del registro, non quelle sul tuo conto Revolut."]
    return "\n".join(righe)


def testo_agenda(oggi: date, agenda: Callable[[date], List[str]]) -> str:
    """agenda(giorno): righe dell'agenda (news_filter.agenda_del_giorno con le strategie attive)."""
    righe = ["📅 <b>Agenda</b>", LINEA]
    for etichetta, d in (("Oggi", oggi), ("Domani", oggi + timedelta(days=1))):
        righe.append(f"<b>{etichetta}, {GIORNI_SETTIMANA[d.weekday()]} {d:%d/%m}</b>")
        eventi = agenda(d)
        if eventi:
            righe += eventi
        elif d.weekday() >= 5:
            righe.append("Weekend: Wall Street chiusa")
        else:
            righe.append("Nessun evento particolare")
        righe.append("")
    return "\n".join(righe).rstrip()


def rispondi(testo: str, gestori: Dict[str, Callable[[str], str]], log=None) -> Optional[str]:
    """Risposta a un messaggio. gestori: comando -> funzione(argomento) -> testo HTML.
    None se il messaggio non è un comando (non si risponde). Comando sconosciuto -> /aiuto.
    Un errore in un comando dà un messaggio di scuse, mai un'eccezione."""
    comando, argomento = interpreta(testo)
    if not comando:
        return None
    gestore = gestori.get(comando)
    if gestore is None:
        return testo_aiuto()
    try:
        risposta = gestore(argomento)
    except Exception as e:
        if log is not None:
            log.error(f"[comandi] /{comando}: {type(e).__name__}: {e}")
        return f"⚠️ /{comando} non è riuscito, riprova tra poco."
    if len(risposta) > MAX_CARATTERI:
        risposta = risposta[:MAX_CARATTERI] + "\n…"
    return risposta
