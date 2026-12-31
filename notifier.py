"""NOTIFIER — Invio messaggi Telegram"""

import os, re, html, logging, requests
from datetime import timedelta
from datetime import datetime
import pytz

from testi import erre, numero_segnale, prezzo as fmt_prezzo
from strategie_config import (STRATEGIE, R_ATTESO, R_STORICO, NON_TESTABILI_SU_ANNI, INIZIO_BACKTEST_GIORNALIERO, APERTURA_USA_ET, margine, quantita_per_rischio,
                              CHIUSURA_INTRADAY_ORO, numero_da_env)

logger       = logging.getLogger(__name__)
ROME_TZ      = pytz.timezone("Europe/Rome")
ET_TZ        = pytz.timezone("America/New_York")
TOKEN        = os.environ.get("TELEGRAM_TOKEN", "")
CHAT_ID      = os.environ.get("CHAT_ID", "")
API          = f"https://api.telegram.org/bot{TOKEN}/sendMessage"


def _rischio_dollari() -> float:
    """RISCHIO_DOLLARI (Railway): dollari da rischiare per segnale, per la riga della quantità.
    Su Revolut 1 unità di CFD vale 1 $ per punto: quantità = rischio / distanza dello stop.
    Assente, vuota, non valida o negativa = nessuna riga."""
    return max(numero_da_env("RISCHIO_DOLLARI", 0.0), 0.0)


RISCHIO_DOLLARI = _rischio_dollari()

def _solo_testo(text: str) -> str:
    """Il messaggio senza formattazione HTML (per il secondo tentativo)."""
    return html.unescape(re.sub(r"<[^>]+>", "", text))


def _id_messaggio(r):
    """message_id del messaggio appena inviato, o True se la risposta non lo contiene."""
    try:
        mid = r.json()["result"]["message_id"]
        return mid if type(mid) is int and mid > 0 else True
    except Exception:
        return True


def _send(text: str, rispondi_a=None):
    """Invia il testo. rispondi_a: message_id di un messaggio a cui rispondere (es. il segnale
    di entrata); se nel frattempo è stato cancellato, il messaggio parte lo stesso.
    Restituisce il message_id inviato (o True se Telegram non lo dice), False se fallisce."""
    if not TOKEN or not CHAT_ID:
        logger.error("TELEGRAM_TOKEN o CHAT_ID mancanti")
        return False
    extra = ({"reply_parameters": {"message_id": rispondi_a, "allow_sending_without_reply": True}}
             if type(rispondi_a) is int else {})
    try:
        r = requests.post(API, json={"chat_id": CHAT_ID, "text": text, "parse_mode": "HTML", **extra}, timeout=10)
        if r.status_code == 400 and "entities" in r.text:
            # formattazione rifiutata da Telegram: meglio un messaggio semplice che nessun messaggio
            logger.error(f"Telegram ha rifiutato l'HTML ({r.text[:200]}): invio senza formattazione")
            r = requests.post(API, json={"chat_id": CHAT_ID, "text": _solo_testo(text), **extra}, timeout=10)
        if r.status_code != 200:
            logger.error(f"Telegram HTTP {r.status_code}: {r.text[:300]}")
            return False
        return _id_messaggio(r)
    except Exception as e:
        # solo il tipo: il testo delle eccezioni di requests contiene l'URL con il token
        logger.error(f"Telegram error: {type(e).__name__}"); return False

def _invia_file(metodo: str, campo: str, file: tuple, dati: dict, etichetta: str, timeout: int) -> bool:
    """Un file in chat (sendPhoto, sendDocument). file = (nome, contenuto, tipo MIME).
    Nei log solo il tipo di errore: il testo delle eccezioni di requests contiene l'URL col token."""
    if not TOKEN or not CHAT_ID:
        logger.error("TELEGRAM_TOKEN o CHAT_ID mancanti")
        return False
    try:
        r = requests.post(API.replace("/sendMessage", f"/{metodo}"), data={"chat_id": CHAT_ID, **dati},
                          files={campo: file}, timeout=timeout)
        if r.status_code != 200:
            logger.error(f"Telegram {etichetta} HTTP {r.status_code}: {r.text[:300]}")
            return False
        return True
    except Exception as e:
        logger.error(f"Telegram {etichetta}: {type(e).__name__}"); return False


def send_foto(png: bytes) -> bool:
    """Immagine senza didascalia (il grafico del segnale, dopo il messaggio di testo)."""
    return _invia_file("sendPhoto", "photo", ("segnale.png", png, "image/png"), {}, "foto", 20)


def send_documento(nome: str, dati: bytes, didascalia: str = "") -> bool:
    """File allegato in chat (la copia settimanale dei dati del bot). Didascalia in HTML."""
    return _invia_file("sendDocument", "document", (nome, dati, "application/zip"),
                       {"caption": didascalia, "parse_mode": "HTML"}, "documento", 30)


def send_testo(text: str, rispondi_a=None):
    """Messaggio libero (avvisi, resoconti). Testo già in HTML di Telegram.
    rispondi_a: message_id del messaggio a cui rispondere (vedi _send)."""
    return _send(text, rispondi_a)


# ── Comandi in chat: lettura dei messaggi (getUpdates) ───────────────────────
# Nei log solo il tipo di errore: il testo delle eccezioni di requests contiene l'URL,
# e quindi il token del bot.
class Conflitto(Exception):
    """Un'altra copia del bot sta leggendo i messaggi (succede per pochi secondi durante un deploy)."""


class NonRaggiungibile(RuntimeError):
    """Connessione a Telegram interrotta o non riuscita: di solito dura pochi secondi."""


# Risposte di Telegram che indicano un problema passeggero dal suo lato: troppe richieste (429)
# o server non disponibile (500, 502, 503, 504).
HTTP_TEMPORANEI = {429, 500, 502, 503, 504}


class WebhookAttivo(Exception):
    """Sul bot è impostato un webhook: Telegram non permette getUpdates finché resta attivo."""


def leggi_messaggi(offset=None, attesa: int = 25) -> list:
    """Messaggi nuovi ricevuti dal bot: [{update_id, chat_id, testo, data, lingua}] (data = secondi
    UNIX, lingua = lingua dell'app di chi scrive, due lettere o "").
    La richiesta resta aperta fino a `attesa` secondi se non arriva nulla (long polling).
    Con offset = ultimo update_id + 1 Telegram considera letti i messaggi precedenti."""
    if not TOKEN:
        raise RuntimeError("TELEGRAM_TOKEN mancante")
    params = {"timeout": attesa, "allowed_updates": '["message"]'}
    if offset is not None:
        params["offset"] = offset
    try:
        r = requests.get(f"https://api.telegram.org/bot{TOKEN}/getUpdates", params=params,
                         timeout=attesa + 10)
    except requests.RequestException as e:
        raise NonRaggiungibile(f"Telegram non raggiungibile ({type(e).__name__})") from None
    if r.status_code == 409:
        if "webhook" in r.text.lower():
            raise WebhookAttivo()
        raise Conflitto()
    if r.status_code in HTTP_TEMPORANEI:
        # Telegram sovraccarico o in manutenzione (succede di notte): come una rete interrotta,
        # un avviso e si riprova; diventa errore solo se continua (vedi main.ascolta_comandi)
        raise NonRaggiungibile(f"Telegram temporaneamente non disponibile (HTTP {r.status_code})")
    if r.status_code != 200:
        raise RuntimeError(f"Telegram getUpdates HTTP {r.status_code}")
    messaggi = []
    for u in r.json().get("result", []):
        m = u.get("message") or {}
        messaggi.append({"update_id": u.get("update_id", 0),
                         "chat_id": str((m.get("chat") or {}).get("id", "")),
                         "testo": m.get("text") or "", "data": m.get("date", 0),
                         "lingua": lingua_breve((m.get("from") or {}).get("language_code"))})
    return messaggi


def _chiama(metodo: str, dati: dict) -> bool:
    """Una chiamata all'API di Telegram; True se riuscita. Nei log mai l'URL (contiene il token)."""
    try:
        r = requests.post(f"https://api.telegram.org/bot{TOKEN}/{metodo}", json=dati, timeout=10)
        if r.status_code != 200:
            logger.error(f"Telegram {metodo} HTTP {r.status_code}: {r.text[:200]}")
            return False
        return True
    except requests.RequestException as e:
        logger.error(f"Telegram {metodo}: {type(e).__name__}")
        return False


def lingua_breve(codice) -> str:
    """'it', 'pt-br' → 'it', 'pt': Telegram accetta per il menu solo codici di due lettere."""
    codice = (codice or "").strip().lower()[:2]
    return codice if len(codice) == 2 and codice.isalpha() else ""


def imposta_menu(comandi, chat_id=None, lingue=("", "it")) -> bool:
    """Elenco dei comandi nel menu "/" di Telegram (setMyCommands). comandi: [(nome, descrizione)].
    Telegram mostra in chat l'elenco più specifico che trova (la chat prima delle chat private,
    prima dell'elenco generale; una lingua prima di "nessuna lingua"): per non lasciare in vista
    un vecchio elenco impostato altrove, scrive lo stesso elenco in ognuno di questi posti, per
    ogni lingua di `lingue` ("" = tutte), e rimette il pulsante del menu della chat sui comandi.
    True se l'elenco generale è stato impostato; gli altri errori finiscono solo nei log."""
    if not TOKEN:
        return False
    elenco = [{"command": c, "description": d} for c, d in comandi]
    ambiti = [{"type": "default"}, {"type": "all_private_chats"}]
    if chat_id:
        ambiti.append({"type": "chat", "chat_id": chat_id})
    riuscite = []
    for ambito in ambiti:
        for lingua in lingue:
            dati = {"commands": elenco, "scope": ambito}
            if lingua:
                dati["language_code"] = lingua
            riuscite.append((ambito["type"], lingua, _chiama("setMyCommands", dati)))
    if chat_id:
        _chiama("setChatMenuButton", {"chat_id": chat_id, "menu_button": {"type": "commands"}})
    return any(ok for tipo, lingua, ok in riuscite if tipo == "default")


def _px(x: float) -> str:
    """Prezzo in evidenza: monospazio colorato nell'app, si copia con un tocco."""
    return f"<code>{x:.2f}</code>"


def _dist(x: float) -> str:
    """Distanza dall'ingresso, col segno, in evidenza come i prezzi."""
    return f"<code>{x:+.2f}</code>"


def _perc(distanza: float, base: float) -> str:
    """Distanza in % del prezzo, per l'opzione "Distance" di stop e take profit su Revolut:
    vale uguale da qualunque prezzo si entri. Punto decimale, come la scrive Revolut."""
    if not base:
        return ""
    return f" ({abs(distanza) / abs(base) * 100:.2f}%)"


def _quantita(distanza: float) -> str:
    """Unità da aprire per rischiare RISCHIO_DOLLARI con lo stop a `distanza` (1 $ per punto)."""
    q = quantita_per_rischio(RISCHIO_DOLLARI, distanza)
    return f"{q:.2f}" if q else ""


def _amount(x: float) -> str:
    """Cifra in dollari da scrivere nel campo Amount di Revolut: positiva, arrotondata al
    dollaro (lo scarto sulla distanza è di pochi centesimi di punto)."""
    return f"{abs(x):.0f}"


def _margine(quantita: str, prezzo, ticker: str) -> str:
    """" · margine ≈ 1.132 $ (leva 20x)": stima del margine che la quantità blocca su Revolut
    (quantità × prezzo ÷ leva). Vuoto se mancano prezzo o leva dello strumento."""
    stima = margine(quantita, prezzo, ticker)
    return f" · margine ≈ {fmt_prezzo(stima[0], 0)} $ (leva {stima[1]}x)" if stima else ""


def _blocco_revolut(stop_dist: float, target_dist=None, prezzo=None, ticker: str = "") -> str:
    """Cosa inserire su Revolut: quantità (rischio / distanza dello stop, 1 $ per punto) con
    il margine stimato, stop e take profit in Amount. Vuoto senza RISCHIO_DOLLARI."""
    q = _quantita(stop_dist)
    if not q:
        return ""
    righe = ["📦 <b>Su Revolut</b>",
             f"Quantità <code>{q}</code>{_margine(q, prezzo, ticker)}",
             f"Stop loss · Amount <code>{_amount(RISCHIO_DOLLARI)}</code> $"]
    if target_dist:
        righe.append(f"Take profit · Amount <code>{_amount(RISCHIO_DOLLARI * abs(target_dist) / abs(stop_dist))}</code> $")
    return "\n".join(righe) + "\n"


def _livelli(signal: dict):
    """(entry, sl, tp, is_long) dal segnale, o None se mancano dati."""
    try:
        entry, sl, tp = float(signal["entry"]), float(signal["sl"]), float(signal["tp"])
    except (KeyError, TypeError, ValueError):
        return None
    return entry, sl, tp, signal.get("direzione") == "LONG"


def _tabella_livelli(entry: float, sl: float, tp: float, future: bool) -> str:
    """Tabella a larghezza fissa (circa 35 caratteri, entra nello schermo del telefono):
    distanza dall'ingresso, percentuale per "Distance" e livello. Oro: senza livelli,
    perché il future di Yahoo non vale su Revolut."""
    def riga(nome, dist, perc, livello=""):
        return f"{nome:<8}{dist:>9}{perc:>8}{livello:>10}".rstrip()
    def pc(d):
        return f"{abs(d) / abs(entry) * 100:.2f}%" if entry else ""
    righe = [riga("", "Distanza", "%", "" if future else "Livello")]
    righe.append("Entra   al tuo prezzo" if future else riga("Entra", "—", "—", f"{entry:.2f}"))
    righe.append(riga("Stop", f"{sl - entry:+.2f}", pc(sl - entry), "" if future else f"{sl:.2f}"))
    righe.append(riga("Target", f"{tp - entry:+.2f}", pc(tp - entry), "" if future else f"{tp:.2f}"))
    return "<pre>" + html.escape("\n".join(righe)) + "</pre>\n"


def blocco_livelli(signal: dict) -> str:
    """Tabella di entrata, stop e target (distanza, percentuale, livello), poi il blocco
    "Su Revolut" con i numeri da inserire (quantità, stop e take profit in Amount)."""
    lv = _livelli(signal)
    if lv is None:
        return ""
    entry, sl, tp, _ = lv
    future = bool(signal.get("prezzi_future"))   # oro: i livelli del future su Revolut non valgono
    prezzo = _prezzo_attuale(signal) or entry
    revolut = _blocco_revolut(sl - entry, tp - entry, prezzo, signal.get("ticker", ""))
    return _tabella_livelli(entry, sl, tp, future) + (f"\n{revolut}" if revolut else "")


def _scaduto(px: float, sl: float, tp: float, is_long: bool) -> bool:
    return (px <= sl or px >= tp) if is_long else (px >= sl or px <= tp)


def _prezzo_attuale(signal: dict):
    try:
        return float(signal["prezzo_attuale"])
    except (KeyError, TypeError, ValueError):
        return None


def _ora(signal: dict, px: float, entry: float) -> str:
    """Prezzo attuale; per l'oro (future) solo lo scarto dall'ingresso del segnale."""
    if signal.get("prezzi_future"):
        return f"{_dist(px - entry)} dall'ingresso del segnale"
    return _px(px)


def _blocco_slittamento(signal: dict) -> str:
    """Prezzo al momento dell'invio rispetto all'entrata, in una o due righe.
    Serve 'prezzo_attuale' nel segnale; se manca, il blocco viene omesso."""
    lv = _livelli(signal)
    px = _prezzo_attuale(signal)
    if lv is None or px is None:
        return ""
    entry, sl, tp, is_long = lv
    rischio = abs(entry - sl)
    if rischio == 0:
        return ""
    slip = px - entry                          # + = prezzo salito
    adverso = slip if is_long else -slip       # + = entrata peggiore di quella del segnale
    perc = adverso / rischio * 100             # slittamento in % del rischio
    scaduto = _scaduto(px, sl, tp, is_long)
    rischio_ora = abs(px - sl)
    rr_ora = abs(tp - px) / rischio_ora if rischio_ora > 0 else 0.0
    if scaduto or rr_ora < 1.0:
        return (f"⛔ <b>NON ENTRARE</b>: prezzo ora {_ora(signal, px, entry)}, "
                + ("stop o target già superati" if scaduto else f"R:R entrando ora 1:{rr_ora:.1f}") + "\n")
    if perc > 25:
        icona, giudizio = "🔴", "forte, meglio aspettare"
    elif perc > 10:
        icona, giudizio = "🟡", "moderato"
    else:
        icona, giudizio = "🟢", "trascurabile"
    lato = "contro di te" if adverso > 0 else "a tuo favore"
    quanto = (f"{_dist(slip)} dall'ingresso del segnale ({abs(perc):.0f}%" if signal.get("prezzi_future")
              else f"{_px(px)} ({slip:+.2f}, {abs(perc):.0f}%")
    riga = (f"{icona} Ora {quanto} del rischio {lato}): "
            f"slittamento {giudizio} · R:R ora 1:{rr_ora:.1f}\n")
    if perc > 10 and not signal.get("prezzi_future"):   # livelli ricalcolati solo se servono davvero
        riga += (f"↪️ Entrando ora: stop {_px(px + sl - entry)}{_perc(sl - entry, px)} · "
                 f"target {_px(px + tp - entry)}{_perc(tp - entry, px)}\n")
    return riga


def _blocco_limite(signal: dict, adesso: datetime) -> str:
    """Ordine limite al prezzo del segnale invece dell'entrata a mercato (VWAP Oro: nel
    backtest a mercato si perde il vantaggio). Revolut accetta stop e target solo dopo
    l'esecuzione, quindi si danno come distanze dal prezzo eseguito."""
    lv = _livelli(signal)
    if lv is None:
        return ""
    entry, sl, tp, is_long = lv
    px = _prezzo_attuale(signal)
    if px is not None and _scaduto(px, sl, tp, is_long):
        return f"⛔ <b>NON ENTRARE</b>: prezzo ora {_ora(signal, px, entry)}, stop o target già superati\n"
    verbo, lato = ("compra", "sotto") if is_long else ("vendi", "sopra")
    dopo = (f"Appena eseguito imposta, dal prezzo di esecuzione: "
            f"<b>stop</b> {_dist(sl - entry)}{_perc(sl - entry, entry)} · "
            f"<b>target</b> {_dist(tp - entry)}{_perc(tp - entry, entry)}\n")
    if px is not None:
        scarto = (px - entry) if is_long else (entry - px)   # quanto il prezzo si è allontanato
        if scarto <= 0:
            return (f"🟢 Ora {_ora(signal, px, entry)}: prezzo pari o migliore, <b>entra a mercato</b>\n"
                    + dopo)
        quanto = f"{_px(scarto)} {lato} il prezzo che vedi ora su Revolut"
    else:
        quanto = "al prezzo dell'ingresso"
    valido = (adesso + timedelta(minutes=signal.get("limite_minuti", 60))).strftime("%H:%M")
    return (f"📌 <b>Ordine LIMITE</b>, non a mercato: {verbo} {quanto}, "
            f"valido fino alle <b>{valido}</b>. Se non viene eseguito, annullalo\n" + dopo)


def nome_strategia(signal: dict) -> str:
    """Nome della strategia senza l'emoji iniziale (titolo del messaggio e dell'immagine)."""
    nome = signal.get("strategia", "")
    if nome[:1] and not nome[:1].isalnum():
        nome = nome.split(" ", 1)[-1]
    return nome


def is_swing(signal: dict) -> bool:
    """Strategie swing (Kumo, timeframe 1H/4H): possono restare aperte la notte."""
    tf = signal.get("timeframe", "")
    return "4H" in tf or "1H" in tf


def testo_chiusura(signal: dict) -> str:
    """Quando chiudere: swing o "chiudi entro le HH:MM" (messaggio e immagine)."""
    if is_swing(signal):
        return "swing, può restare aperto la notte"
    return f"chiudi entro le {signal.get('chiudi_entro') or CHIUSURA_INTRADAY_ORO.strftime('%H:%M')}"


def _nota_breve(nota: str) -> str:
    """Toglie dalla nota della strategia ciò che il messaggio mostra già altrove."""
    parti = [p.strip() for p in (nota or "").split("|")]
    tieni = [p for p in parti if p and not p.startswith("Chiudi entro")]
    return " · ".join(tieni)


def send_telegram(signal: dict) -> bool:
    adesso = datetime.now(ROME_TZ)
    now = adesso.strftime("%d/%m %H:%M")
    lv = _livelli(signal)
    is_long = signal.get("direzione") == "LONG"
    tf = signal.get("timeframe", "")

    # Titolo: direzione ben visibile + nome della strategia (senza l'emoji iniziale)
    nome = nome_strategia(signal)
    direzione = "🟢 <b>LONG</b>" if is_long else "🔴 <b>SHORT</b>"
    sotto = " · ".join(x for x in (signal.get("asset", ""), tf.replace(" (swing)", ""),
                                  f"candela {signal['candela'].replace(' CET', '')}" if signal.get("candela") else "")
                       if x)

    # Riga di gestione sotto i livelli
    gestione = [f"R:R {signal['rr']}"] if signal.get("rr") else []
    gestione.append(testo_chiusura(signal))

    avviso_oro = ""
    if signal.get("prezzi_future") and lv is not None:
        avviso_oro = ("⚠️ <b>Oro: prezzi del future</b>, non di Revolut: usa <b>distanze</b>, "
                      "percentuali o Amount dal tuo prezzo d'ingresso\n")

    nota = _nota_breve(signal.get("note", ""))
    msg = (
        f"{direzione} · <b>{nome}</b>{numero_segnale(signal)}\n"
        f"{sotto}\n"
        f"\n{blocco_livelli(signal)}\n"
        f"{' · '.join(gestione)}\n"
        f"{avviso_oro}"
        f"\n"
        f"{_blocco_limite(signal, adesso) if signal.get('ordine') == 'limite' else _blocco_slittamento(signal)}"
        f"{signal.get('rischio_aperti', '')}"
        + (f"📝 {nota}\n" if nota else "")
        + f"<i>Rischio max 1,5% · prezzi Yahoo: confronta con Revolut · {now}</i>"
    )
    return _send(msg)

def _fmt_d(d):
    return d.strftime("%d/%m")


def _apertura_usa_it(d) -> str:
    """Ora italiana dell'apertura di Wall Street (09:30 ET) nel giorno d."""
    return ET_TZ.localize(datetime.combine(d, APERTURA_USA_ET)).astimezone(ROME_TZ).strftime("%H:%M")


def send_pullback(m: dict) -> bool:
    """Messaggi del ritracciamento giornaliero: entrata, mantieni, uscita, stop, utili."""
    nome = m["nome"]
    tipo = m["tipo"]
    if tipo == "ENTRATA":
        eventi = m.get("eventi") or []
        riga_ev = f"⚠️ Domani in calendario: {', '.join(eventi)}\n" if eventi else ""
        msg = (
            f"📉 <b>RITRACCIAMENTO NEL TREND — {nome}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"Segnale a fine seduta del {_fmt_d(m['data'])}\n"
            f"RSI(2) <b>{m['rsi2']:.1f}</b> (soglia 10) | chiusura <code>{m['close']:.2f}</code> "
            f"sopra la media a 200 giorni (<code>{m['sma200']:.2f}</code>)\n\n"
            f"➡️ <b>ENTRA LONG all'apertura USA del {_fmt_d(m['ingresso'])}</b> ({_apertura_usa_it(m['ingresso'])} italiane)\n"
            f"🛑 <b>STOP</b>  <code>-{m['stop_dist']:.2f}</code>{_perc(m['stop_dist'], m['close'])} dal prezzo d'ingresso (3×ATR). "
            f"Con ingresso a <code>{m['close']:.2f}</code> sarebbe ≈ <code>{m['close'] - m['stop_dist']:.2f}</code>\n"
            f"🎯 <b>USCITA</b>: quando la chiusura supera la media a 5 giorni (ora <code>{m['sma5']:.2f}</code>), "
            f"si vende all'apertura del giorno dopo. Massimo 10 giorni.\n"
            + (_blocco_revolut(m['stop_dist'], prezzo=m['close'], ticker=m.get('ticker', '')) or
               f"📏 Size = (capitale × % rischio) / <code>{m['stop_dist']:.2f}</code>\n") +
            f"{riga_ev}"
            f"{m.get('rischio_aperti', '')}"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"ℹ️ Strategia giornaliera, SOLO LONG, in prova (demo 4–8 settimane).\n"
            f"ℹ️ Il bot non conosce le tue posizioni: seguirà una posizione teorica (salvata anche dopo i riavvii) e ti avviserà ogni sera.\n"
            f"🕐 Inviato {datetime.now(ROME_TZ).strftime('%d/%m %H:%M')}"
        )
    elif tipo == "MANTIENI":
        msg = (
            f"📉 <b>{nome} — posizione teorica, giorno {m['giorni']} di 10</b>\n"
            f"<b>Ingresso</b> teorico <code>{m['entry']:.2f}</code> · <b>stop</b> teorico <code>{m['stop']:.2f}</code>\n"
            f"Chiusura {_fmt_d(m['data'])} <code>{m['close']:.2f}</code> ≤ media 5gg <code>{m['sma5']:.2f}</code> → <b>mantieni</b>\n"
            f"ℹ️ Se hai davvero aperto il CFD, tieni lo stop."
        )
    elif tipo in ("USCITA", "TEMPO"):
        perche = ("la chiusura ha superato la media a 5 giorni "
                  f"(<code>{m['close']:.2f}</code> > <code>{m['sma5']:.2f}</code>)") if tipo == "USCITA" \
                 else "sono passati 10 giorni"
        quando = "domani all'apertura USA" if m.get("recente", True) else "al più presto (l'evento è di un giorno fa)"
        msg = (
            f"✅ <b>{nome} — ESCI {quando}</b>\n"
            f"Chiusura {_fmt_d(m['data'])}: {perche}. Giorno {m['giorni']}.\n"
            f"<b>Ingresso</b> teorico <code>{m['entry']:.2f}</code>.\n"
            f"ℹ️ Posizione teorica chiusa: aspetta il prossimo segnale."
        )
    elif tipo == "STOP":
        msg = (
            f"🛑 <b>{nome} — stop teorico toccato</b>\n"
            f"Il {_fmt_d(m['data'])} il prezzo è sceso sotto <code>{m['stop']:.2f}</code> "
            f"(ingresso teorico <code>{m['entry']:.2f}</code>).\n"
            f"Se hai uno stop sul CFD dovrebbe essere già scattato: controlla l'app. "
            f"Posizione teorica chiusa."
        )
    elif tipo == "SALTATO_UTILI":
        msg = (
            f"⏭ <b>{nome}</b>: segnale del {_fmt_d(m['data'])} SALTATO\n"
            f"L'ingresso cadrebbe il {_fmt_d(m['ingresso'])}, giorno dei risultati trimestrali: "
            f"gap e volatilità anomali non coperti dallo stop."
        )
    else:
        return False
    return _send(msg)


def _riga_strategia(chiave: str) -> str:
    """Nome e descrizione, poi a capo i backtest: periodo recente di Yahoo (R_ATTESO) e prova su
    molti anni (R_STORICO); per le giornaliere un solo valore, già su decenni."""
    st = STRATEGIE[chiave]
    riga = f"• {st.nome}" + (f" · {st.descrizione}" if st.descrizione else "")
    parti = []
    if chiave in R_ATTESO:
        r, n = R_ATTESO[chiave]
        if chiave in INIZIO_BACKTEST_GIORNALIERO:
            parti.append(f"dal {INIZIO_BACKTEST_GIORNALIERO[chiave]} {erre(r)} a trade su {n}")
        else:
            parti.append(f"recente {erre(r)} a trade su {n}" + (" (pochi)" if n < 30 else ""))
    if chiave in R_STORICO:
        r, n, periodo, nota = R_STORICO[chiave]
        parti.append(f"{periodo} {erre(r)} su {n:,}".replace(f"{n:,}", f"{n:,}".replace(",", "."))
                     + (f" ({nota})" if nota else ""))
    elif chiave in NON_TESTABILI_SU_ANNI:
        parti.append("molti anni: non testabile")
    return riga + "\n   " + (" · ".join(parti) or "senza backtest")


def send_startup_message(spente=None, nota_stato="", ombra=None):
    """Elenco generato da strategie_config: attive con il risultato atteso dal backtest
    (R medio a trade al netto dei costi), poi solo registro e spente."""
    now = datetime.now(ROME_TZ).strftime("%d/%m/%Y %H:%M")
    spente, ombra = set(spente or []), set(ombra or [])
    attive = [k for k in STRATEGIE if k not in spente and k not in ombra]
    def nomi(chiavi):                      # nell'ordine del catalogo; chiavi ignote in coda
        return ", ".join([STRATEGIE[k].nome for k in STRATEGIE if k in chiavi]
                         + sorted(k for k in chiavi if k not in STRATEGIE))
    righe = ["🤖 <b>Trading Bot — Avviato</b>", "━━━━━━━━━━━━━━━━━━━━",
             f"<b>Strategie attive ({len(attive)}):</b>"]
    righe += [_riga_strategia(k) for k in attive] or ["nessuna"]
    if ombra:
        righe.append(f"👻 <b>Solo registro</b> (nessun segnale, solo nel resoconto): {nomi(ombra)}")
    if spente:
        righe.append(f"⏸ <b>Spente:</b> {nomi(spente)}")
    if nota_stato:
        righe.append(nota_stato)
    righe += ["━━━━━━━━━━━━━━━━━━━━",
              "ℹ️ Backtest: R medio a trade al netto dei costi. «recente» = ultimi 60 giorni di Yahoo "
              "(Kumo: 2 anni), «pochi» = meno di 30 trade; gli anni = prova su molti anni "
              "(docs/BACKTEST.md), il dato più affidabile",
              "⚠️ Max 1.5% per trade | Max 4% totale",
              f"🕐 {now}"]
    return _send("\n".join(righe))
