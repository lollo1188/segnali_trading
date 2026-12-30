"""
COMANDI IN CHAT — le risposte del bot ai comandi Telegram

Il bot ascolta la chat di CHAT_ID (main.ascolta_comandi) e risponde con i testi preparati qui.
Comandi di sola lettura: nessuno cambia strategie, segnali o impostazioni.
Le funzioni ricevono i dati già pronti (niente rete né variabili globali), così si testano da sole.
"""
import html
from datetime import date, datetime, timedelta
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from strategie_config import margine, quantita_per_rischio
from testi import dollari, durata, erre, numero_segnale, prezzo as fmt_prezzo

# Comando -> descrizione (anche nel menu "/" di Telegram, impostato all'avvio)
COMANDI: List[Tuple[str, str]] = [
    ("stato", "il bot funziona? quali strategie sono attive"),
    ("posizioni", "posizioni teoriche aperte"),
    ("resoconto", "risultati degli ultimi 7 giorni (/resoconto 30 per 30 giorni)"),
    ("agenda", "eventi di oggi e domani che bloccano le strategie"),
    ("pl", "guadagno o perdita su un segnale: /pl 0,5 (unità), /pl 200$ (margine), /pl 0,5 #27"),
    ("segnale", "rivedi un segnale con livelli e stato: /segnale #27 (senza numero: l'ultimo)"),
    ("aiuto", "questo elenco"),
]
GIORNI_RESOCONTO = 7          # /resoconto senza numero
MAX_GIORNI_RESOCONTO = 365
MAX_CARATTERI = 4000          # Telegram accetta messaggi fino a 4096 caratteri
LINEA = "━━━━━━━━━━━━━━━━━━━━"
GIORNI_SETTIMANA = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]


class Risposta(str):
    """Testo di risposta che va mandato come risposta a un messaggio (rispondi_a: message_id
    del segnale su Telegram), così Telegram mostra il segnale originale sopra."""
    def __new__(cls, testo: str, rispondi_a=None):
        s = super().__new__(cls, testo)
        s.rispondi_a = rispondi_a if type(rispondi_a) is int else None
        return s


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
    return fmt_prezzo(x)


def _quando(t: datetime, ora: datetime) -> str:
    return f"{t:%H:%M}" if t.date() == ora.date() else f"{t:%d/%m %H:%M}"


def _titolo(r: dict, nomi: Dict[str, str]) -> str:
    """"🔴 <b>ORB S&P500 SHORT #27</b>": direzione, strategia e numero del segnale."""
    return (f"{'🟢' if r['direzione'] == 'LONG' else '🔴'} "
            f"<b>{nomi.get(r['strategia'], r['strategia'])} {r['direzione']}{numero_segnale(r)}</b>")


def _in_attesa(r: dict) -> bool:
    """Ordine limite (VWAP Oro) non ancora eseguito."""
    return r.get("ordine") == "limite" and not r.get("eseguito")


def _limite(r: dict, ora: datetime) -> str:
    """"ordine limite non ancora eseguito (valido fino alle 17:30)"."""
    fine = r.get("limite_fine")
    return "ordine limite non ancora eseguito" + (f" (valido fino alle {_quando(fine, ora)})" if fine and fine > ora else "")


def _prezzo_ora(r: dict, prezzo: Callable[[str], Optional[float]]) -> Optional[float]:
    try:
        return prezzo(r.get("ticker", ""))
    except Exception:
        return None


def _r_a(r: dict, px: float) -> Optional[float]:
    """Risultato in R della posizione al prezzo px (None se lo stop coincide con l'entrata)."""
    rischio = abs(r["entry"] - r["sl"])
    return (px - r["entry"]) * (1 if r["direzione"] == "LONG" else -1) / rischio if rischio > 0 else None


def _riga_posizione(r: dict, ora: datetime, nomi: Dict[str, str],
                    prezzo: Callable[[str], Optional[float]]) -> List[str]:
    titolo = (_titolo(r, nomi)
              + (" 👻 <i>solo registro</i>" if r.get("ombra") else "")
              + f" · dalle {_quando(r['inviato'], ora)}")
    livelli = f"   entrata {_prezzo(r['entry'])} · stop {_prezzo(r['sl'])} · target {_prezzo(r['tp'])}"
    righe = [titolo, livelli]
    if _in_attesa(r):
        righe.append("   ⏳ " + _limite(r, ora))
    else:
        px = _prezzo_ora(r, prezzo)
        if px and _r_a(r, px) is not None:
            righe.append(f"   ora {_prezzo(px)} ({erre(_r_a(r, px), 1)})")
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


# ── /pl: guadagno o perdita sull'ultimo segnale con la quantità che scegli ──
ESITI_PL = {"TARGET": "🎯 target raggiunto", "STOP": "🛑 stop toccato",
            "CHIUSURA": "🔚 chiuso a fine periodo", "NESSUN DATO": "❔ nessun dato",
            "NON VALIDO": "❔ non valido"}
AIUTO_PL = ("Scrivi quanto investi (senza cifra: la quantità del blocco 📦 del segnale):\n"
            "• <code>/pl 0,5</code> — unità, come in Amount su Revolut\n"
            "• <code>/pl 200$</code> — dollari di margine bloccati sul conto\n"
            "Per un segnale preciso aggiungi il suo numero: <code>/pl 0,5 #27</code>\n"
            "Per l'ultimo di una strategia aggiungi il nome: <code>/pl 0,5 kumo</code>")


def interpreta_pl(argomento: str) -> Tuple[Optional[float], bool, str, Optional[int]]:
    """'/pl 200$ kumo' -> (200.0, True, 'kumo', None); '/pl 0,5 #27' -> (0.5, False, '', 27):
    importo, True se in dollari di margine, parole per scegliere la strategia, numero del
    segnale. Importo None se manca, 0 se non è un numero positivo (es. "0", "-3", "1,2,3")."""
    importo, dollari, parole, numero = None, False, [], None
    for parola in (argomento or "").split():
        p = parola.lower()
        if p.startswith("#") and p[1:].isdigit():
            numero = int(p[1:])
            continue
        if importo is None and any(c.isdigit() for c in p):
            dollari = "$" in p or p.endswith("usd")
            num = p.replace("$", "").replace("usd", "")
            num = num.replace(".", "").replace(",", ".") if "," in num and "." in num else num.replace(",", ".")
            try:
                importo = float(num)
            except ValueError:
                return 0.0, False, "", None
            continue
        if p in ("dollari", "usd", "$"):
            dollari = True
            continue
        parole.append(p)
    if importo is not None and not importo > 0:
        importo = 0.0
    return importo, dollari, " ".join(parole), numero


def _amount(x: float) -> str:
    """Cifra per il campo Amount di Revolut: con i centesimi sotto i 100 $ (lì un dollaro
    sposta lo stop in modo visibile), arrotondata al dollaro sopra."""
    x = abs(x)
    return f"{x:.2f}" if x < 100 else f"{x:.0f}"


def _unita(q: float) -> str:
    return fmt_prezzo(q, 4, togli_zeri=True)


def _margine(q: float, prezzo: float, ticker: str, leva: Dict[str, int]) -> str:
    stima = margine(q, prezzo, ticker, leva)
    return f" · margine ≈ {fmt_prezzo(stima[0], 0)} $ (leva {stima[1]}x)" if stima else ""


def testo_pl(argomento: str, ora: datetime, segnali: List[dict], nomi: Dict[str, str],
             prezzo: Callable[[str], Optional[float]], leva: Dict[str, int],
             commissione: Callable[[str], float], rischio: float = 0.0) -> str:
    """Guadagno o perdita teorici sull'ultimo segnale inviato (o su quello col numero scritto,
    o sull'ultimo della strategia nominata) con la quantità scritta: allo stop, al target e ora (o all'uscita, se concluso).
    Se il segnale è ancora aperto, anche il blocco "Su Revolut" con quantità, stop loss e take
    profit in Amount (come nei messaggi di entrata).
    segnali: record del registro inviati su Telegram; leva: ticker -> leva Revolut;
    commissione(ticker): costo andata e ritorno in frazione del valore (azioni 0,5%);
    rischio: RISCHIO_DOLLARI, per la quantità del blocco 📦 quando non è scritta una cifra."""
    importo, in_dollari, filtro, numero = interpreta_pl(argomento)
    if importo == 0:
        return AIUTO_PL
    scelti = [r for r in segnali if not r.get("ombra") and not r.get("giornaliero")]
    if numero is not None:
        scelti = [r for r in scelti if r.get("numero") == numero]
        if not scelti:
            return f"Segnale #{numero} non trovato negli ultimi 30 giorni."
    elif filtro:
        scelti = [r for r in scelti if all(w in (r["strategia"] + " " + html.unescape(nomi.get(r["strategia"], ""))
                                                 + " " + r.get("ticker", "")).lower() for w in filtro.split())]
    if not scelti:
        return f"Nessun segnale {'per «' + filtro + '» ' if filtro else ''}negli ultimi 30 giorni."
    r = max(scelti, key=lambda x: x["inviato"])
    d = 1 if r["direzione"] == "LONG" else -1
    entry, sl, tp, ticker = r["entry"], r["sl"], r["tp"], r.get("ticker", "")
    lv = leva.get(ticker)
    if importo is None:                            # nessuna cifra: la quantità del blocco 📦
        q = quantita_per_rischio(rischio, entry - sl)
        if not q:
            return AIUTO_PL
        riga_q = f"Quantità <b>{_unita(q)}</b> (rischio {fmt_prezzo(rischio, 0)} $)" + _margine(q, entry, ticker, leva)
    elif in_dollari:
        if not lv:
            return "Leva di questo strumento non nota: scrivi la quantità in unità, es. <code>/pl 0,5</code>."
        q = int(importo * lv / entry * 100) / 100      # per difetto: non supera il margine
        if q <= 0:
            return f"Con {_prezzo(importo)} $ di margine non si apre nemmeno 0,01 unità."
        riga_q = f"{_prezzo(importo)} $ di margine ≈ <b>{_unita(q)} unità</b> (leva {lv}x)"
    else:
        q = importo
        riga_q = f"Quantità <b>{_unita(q)}</b>" + _margine(q, entry, ticker, leva)
    pl = lambda px: (px - entry) * d * q                          # noqa: E731  1 unità = 1 $ a punto
    rischio = abs(entry - sl)
    righe = [_titolo(r, nomi) + f" · inviato {_quando(r['inviato'], ora)}", LINEA, riga_q,
             f"Entrata {_prezzo(entry)}", "",
             f"🛑 Allo stop: {_prezzo(sl)} → <b>{dollari(pl(sl))}</b>"]
    if tp:
        righe.append(f"🎯 Al target: {_prezzo(tp)} → <b>{dollari(pl(tp))}</b>")
    esito = r.get("esito")
    if esito == "NON ESEGUITO":
        righe.append("⏭ Ordine limite non eseguito: nessun guadagno né perdita.")
    elif esito:
        uscita = r.get("uscita")
        righe.append(f"Concluso · {ESITI_PL.get(esito, esito)}"
                     + (f": {_prezzo(uscita)} → <b>{dollari(pl(uscita))}</b>" if uscita else ""))
    elif _in_attesa(r):
        righe.append("⏳ Ordine limite non ancora eseguito.")
    else:
        px = _prezzo_ora(r, prezzo)
        if px:
            righe.append(f"📍 Ora: {_prezzo(px)} → <b>{dollari(pl(px))}</b>"
                         + (f" ({erre(_r_a(r, px), 1)})" if _r_a(r, px) is not None else ""))
    if not esito:                                  # ancora da aprire o aperto: i numeri per Revolut
        righe += ["", "📦 <b>Su Revolut</b>", f"Quantità <code>{q:.2f}</code>",
                  f"Stop loss · Amount <code>{_amount(pl(sl))}</code> $"]
        if tp:
            righe.append(f"Take profit · Amount <code>{_amount(pl(tp))}</code> $")
    costo = commissione(ticker) * q * entry
    righe += [LINEA, "ℹ️ Teorico, prezzi Yahoo: su Revolut possono differire di qualche punto. "
              + (f"Senza spread; commissione Revolut ≈ {_prezzo(costo)} $ in più (0,5% andata e ritorno)."
                 if costo > 0 else "Senza spread né costo notturno.")]
    return Risposta("\n".join(righe), r.get("messaggio"))


# ── /segnale: un segnale passato con livelli, blocco 📦 e stato ────────────────
def testo_segnale(argomento: str, ora: datetime, segnali: List[dict], nomi: Dict[str, str],
                  prezzo: Callable[[str], Optional[float]], livelli: Callable[[dict], str]) -> str:
    """'/segnale #27' (o '27'): il segnale con quel numero; senza numero l'ultimo inviato.
    livelli(segnale): tabella dei livelli e blocco "Su Revolut" come nel messaggio di entrata.
    La risposta va in risposta al messaggio originale, se il registro ne ha l'identificativo."""
    scelti = [r for r in segnali if not r.get("ombra") and not r.get("giornaliero")]
    testo = (argomento or "").strip().lstrip("#")
    if testo:
        if not testo.isdigit():
            return "Scrivi il numero del segnale: <code>/segnale #27</code> (senza numero: l'ultimo)."
        scelti = [r for r in scelti if r.get("numero") == int(testo)]
        if not scelti:
            return f"Segnale #{testo} non trovato negli ultimi 30 giorni."
    if not scelti:
        return "Nessun segnale negli ultimi 30 giorni."
    r = max(scelti, key=lambda x: x["inviato"])
    ticker = r.get("ticker", "")
    righe = [_titolo(r, nomi) + f" · inviato {_quando(r['inviato'], ora)}", LINEA,
             livelli({"entry": r["entry"], "sl": r["sl"], "tp": r["tp"], "direzione": r["direzione"],
                      "ticker": ticker, "prezzi_future": ticker.endswith("=F")}).rstrip(), ""]
    esito = r.get("esito")
    if esito == "NON ESEGUITO":
        righe.append("⏭ Concluso · ordine limite non eseguito")
    elif esito:
        quando = r.get("toccato") or r.get("chiuso")
        righe.append(f"Concluso · {ESITI_PL.get(esito, esito)}"
                     + (f" alle {_quando(quando, ora)}" if quando else "")
                     + (f": {_prezzo(r['uscita'])}" if r.get("uscita") else "")
                     + (f" ({erre(r['r'])})" if r.get("r") is not None else ""))
    elif _in_attesa(r):
        righe.append("⏳ " + _limite(r, ora).capitalize())
    else:
        px = _prezzo_ora(r, prezzo)
        stato = "📍 Aperto"
        if px and _r_a(r, px) is not None:
            stato += f" · ora {_prezzo(px)} ({erre(_r_a(r, px), 1)})"
        if r.get("scadenza"):
            stato += f" · chiusura teorica entro le {_quando(r['scadenza'], ora)}"
        righe.append(stato)
    if ticker.endswith("=F"):
        righe.append("<i>Oro: prezzi del future, su Revolut usa distanze e percentuali.</i>")
    return Risposta("\n".join(righe), r.get("messaggio"))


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
        risposta = Risposta(risposta[:MAX_CARATTERI] + "\n…", getattr(risposta, "rispondi_a", None))
    return risposta
