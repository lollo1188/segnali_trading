import os, sys, logging, threading, time as time_module
from http.server import HTTPServer, BaseHTTPRequestHandler
from datetime import datetime, time, timedelta
import pytz

# Log su stdout: Railway marca come "error" tutto ciò che arriva da stderr, e così
# anche i messaggi normali sembravano errori. Il livello resta nel testo ([INFO], [ERROR]).
logging.basicConfig(level=logging.INFO, stream=sys.stdout,
                    format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

ROME_TZ = pytz.timezone("Europe/Rome")
AVVIO = datetime.now(ROME_TZ)          # per il buongiorno: "bot attivo da ..."


# ── Health server ─────────────────────────────────────────────────────────────
# Risponde 503 se lo scheduler non dà segni di vita da più di MAX_SILENZIO_MIN minuti
# (battito aggiornato da un job ogni 5 minuti). Il ciclo principale, nello stesso caso,
# chiude il processo e Railway lo riavvia (restartPolicyType = "always").
ULTIMO_BATTITO = None
MAX_SILENZIO_MIN = 20


def scheduler_vivo() -> bool:
    if ULTIMO_BATTITO is None:          # appena avviato: il primo battito arriva a breve
        return True
    return (datetime.now(ROME_TZ) - ULTIMO_BATTITO) < timedelta(minutes=MAX_SILENZIO_MIN)


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        ok = scheduler_vivo()
        self.send_response(200 if ok else 503); self.end_headers()
        self.wfile.write(b"OK" if ok else b"SCHEDULER FERMO")

    def log_message(self, format, *args): pass


def run_health_server():
    port = int(os.environ.get("PORT", 8080))
    server = HTTPServer(("0.0.0.0", port), HealthHandler)
    logger.info(f"Health server su porta {port}")
    server.serve_forever()


def avvia_server_salute():
    """Avviato per primo da main(), prima di qualsiasi lavoro lungo."""
    threading.Thread(target=run_health_server, daemon=True).start()
    time_module.sleep(2)  # dai tempo al server di partire
    logger.info("Health server avviato")

# ── Moduli ────────────────────────────────────────────────────────────────────
# Essenziali: se uno non si importa il bot NON parte (errore e riavvio visibili su Railway,
# niente buongiorno). Prima continuava "a metà", per esempio senza filtro notizie.
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.events import EVENT_JOB_ERROR
from strategies import (
    check_vwap_reversal_gold, check_london_sweep_gold,
    check_orb_sp500, check_kumo_gold_4h, check_kumo_nasdaq_1h,
    check_orb_ant, check_orb_cat, check_orb_avgo, analizza_pullback,
    get_last_price, get_data, fmt, in_orario_et, ET_TZ, chiusura_intraday_et,
    ultimi_ingressi_azioni_et,
)
from notifier import send_telegram, send_startup_message, send_pullback, send_testo, send_foto, send_documento
from notifier import CHAT_ID, RISCHIO_DOLLARI, blocco_livelli, leggi_messaggi, imposta_menu, Conflitto, WebhookAttivo, NonRaggiungibile
import comandi
from testi import dollari, erre, numero, numero_segnale, prezzo as fmt_prezzo
from grafico import disegna_segnale
from news_filter import is_news_window, prossimo_sblocco, motivo_blocco, agenda_del_giorno
from avvisi import Avvisi
from strategie_config import (STRATEGIE, OMBRA_PREDEFINITE, NOME_STRUMENTO, giornaliere, FINESTRA_LONDON,
                              INIZIO_ORB_SP500_ET, INIZIO_ORB_AZIONI_ET, FINESTRA_KUMO_NASDAQ_ET, numero_da_env,
                              interruttore_da_env, LEVA_REVOLUT, COMMISSIONE, quantita_per_rischio, TICKER_ANT, TICKER_CAT, TICKER_AVGO)

# Facoltativi: senza, il bot manda comunque i segnali (memoria, registro, ritardi, buongiorno).
try:
    import stato
    _STATO = stato.carica()
    logger.info(f"Stato salvato in {stato.percorso()}"
                + ("" if stato.su_volume() else " — ⚠️ nessun volume /data: si perde a ogni deploy"))
except Exception as e:
    logger.error(f"Errore import stato: {e}")
    stato = None
    _STATO = {"last_signals": {}, "posizioni_pb": {}, "ultimo_pb": {}, "avvisi": {}}

try:
    import registro
    logger.info(f"Registro segnali in {registro.percorso()}")
except Exception as e:
    logger.error(f"Errore import registro: {e}")
    registro = None

try:
    import ritardi
except Exception as e:
    logger.error(f"Errore import ritardi: {e}")
    ritardi = None

try:
    import buongiorno
    CONTA_ERRORI = buongiorno.ContaErrori()
    logging.getLogger().addHandler(CONTA_ERRORI)
except Exception as e:
    logger.error(f"Errore import buongiorno: {e}")
    buongiorno = None
    CONTA_ERRORI = None


# ── Logica bot ────────────────────────────────────────────────────────────────
# Memoria del bot: caricata dal file di stato e salvata a ogni modifica.
last_signals: dict = _STATO["last_signals"]
memoria_avvisi: dict = _STATO.get("avvisi", {})   # avvisi già inviati (avvisi.py)


def salva_stato():
    if stato is not None:
        stato.salva(last_signals, posizioni_pb, ultimo_pb, memoria_avvisi)

# Dati di ogni strategia (strumento, nome, gruppo): strategie_config.py
SIGNAL_TICKER = {k: s.ticker for k, s in STRATEGIE.items()}   # prezzo attuale (slittamento)


# ── Interruttore strategie ────────────────────────────────────────────────────
# Per SPEGNERE strategie senza toccare il codice: su Railway → Variables aggiungi
#   STRATEGIE_SPENTE = orb_cat,orb_avgo
# Nomi validi: le chiavi di STRATEGIE in strategie_config.py
# Variabile assente o vuota = tutte attive. Per riaccenderle togli il nome dall'elenco
# (Railway riavvia il bot da solo).
NOMI_STRATEGIE = list(STRATEGIE)


def _leggi_elenco(variabile, validi=None):
    validi = set(validi or NOMI_STRATEGIE)
    grezzo = os.environ.get(variabile, "")
    nomi = {x.strip().lower() for x in grezzo.replace(";", ",").replace(" ", ",").split(",") if x.strip()}
    sconosciute = nomi - validi
    if sconosciute:
        logger.warning(f"{variabile}: nomi non riconosciuti (ignorati): {sorted(sconosciute)}. "
                       f"Nomi validi: {sorted(validi)}")
    return nomi & validi


def _leggi_spente():
    return _leggi_elenco("STRATEGIE_SPENTE")


# ── Modalità "solo registro" (ombra) ──────────────────────────────────────────
# Su Railway → Variables:  STRATEGIE_OMBRA = orb_cat,orb_avgo
# La strategia gira normalmente ma i segnali NON vengono inviati su Telegram: finiscono
# solo nel registro e nel resoconto del sabato ("solo registro"), così la misuri senza
# riceverla. Vince su STRATEGIE_SPENTE: puoi lasciarla anche tra le spente.
# Ritracciamento giornaliero (pullback_*) in ombra: nessun messaggio serale; quando la
# posizione teorica si chiude entra nel registro già conclusa.
# OMBRA_PREDEFINITE (strategie_config.py) sono in solo registro anche senza variabile.
STRATEGIE_OMBRA = _leggi_elenco("STRATEGIE_OMBRA") | (OMBRA_PREDEFINITE - _leggi_spente())
STRATEGIE_SPENTE = _leggi_spente() - STRATEGIE_OMBRA
if STRATEGIE_SPENTE:
    logger.info(f"Strategie SPENTE da STRATEGIE_SPENTE: {sorted(STRATEGIE_SPENTE)}")
if STRATEGIE_OMBRA:
    logger.info(f"Strategie SOLO REGISTRO da STRATEGIE_OMBRA: {sorted(STRATEGIE_OMBRA)}")


def should_send(name, direction, cooldown_h=4):
    now = datetime.now(ROME_TZ)
    if name not in last_signals: return True
    last = last_signals[name]
    hours = (now - last["timestamp"]).total_seconds() / 3600
    return not (last["direction"] == direction and hours < cooldown_h)


def register(name, direction):
    last_signals[name] = {"direction": direction, "timestamp": datetime.now(ROME_TZ)}
    salva_stato()


def _pianifica_ripetizione(name, fn, cooldown_h):
    """Se il controllo è stato saltato per una notizia, lo ripete subito dopo la
    fine del blocco (così la candela non va persa). Per blocchi lunghi (festivi,
    utili) non ripete."""
    try:
        fine = prossimo_sblocco(name)
        if fine is None: return
        if fine - datetime.now(ROME_TZ) > timedelta(hours=2): return
        scheduler.add_job(run_check, "date", run_date=fine + timedelta(minutes=1),
                          args=[name, fn, cooldown_h], id=f"retry_{name}",
                          replace_existing=True)
        logger.info(f"[{name}] Controllo ripetuto alle {fine + timedelta(minutes=1):%H:%M}")
    except Exception as e:
        logger.warning(f"[{name}] Ripetizione non pianificata: {type(e).__name__}")


# Errori consecutivi per strategia: al terzo di fila avviso su Telegram (una volta),
# e avviso di nuovo quando torna a funzionare.
ERRORI_DI_FILA = 3
errori_job: dict = {}
job_in_errore: set = set()


def _esito_job(name, errore=None):
    if errore is None:
        errori_job[name] = 0
        if name in job_in_errore:
            job_in_errore.discard(name)
            send_testo(f"✅ <b>{name}</b>: di nuovo funzionante")
        return
    errori_job[name] = errori_job.get(name, 0) + 1
    if errori_job[name] >= ERRORI_DI_FILA and name not in job_in_errore:
        job_in_errore.add(name)
        send_testo(f"🚨 <b>{name}</b>: {errori_job[name]} controlli di fila in errore.\n"
                   f"Ultimo errore: <code>{str(errore)[:200]}</code>\n"
                   f"I segnali di questa strategia potrebbero non arrivare: guarda i log su Railway.")


# ── Rischio totale delle posizioni teoriche aperte ───────────────────────────
# Su Railway → Variables (facoltative): RISCHIO_PER_TRADE (default 1.5, in % del capitale)
# e MAX_RISCHIO_TOTALE (default 4). Servono solo per il calcolo mostrato nel messaggio.
RISCHIO_PER_TRADE = numero_da_env("RISCHIO_PER_TRADE", 1.5)
MAX_RISCHIO_TOTALE = numero_da_env("MAX_RISCHIO_TOTALE", 4.0)
# Strumenti che si muovono insieme: due posizioni nella stessa direzione sullo stesso
# gruppo sono quasi la stessa scommessa.
GRUPPO = {k: s.gruppo for k, s in STRATEGIE.items()}
NOME_BREVE = {k: s.breve for k, s in STRATEGIE.items()}


def _fmt_pct(x):
    return numero(x, 1).replace(",0", "") + "%"


def blocco_rischio(name, direzione):
    """Righe per il messaggio: posizioni teoriche già aperte, rischio totale e concentrazione.
    Stringa vuota se non c'è nulla di aperto (o se il registro non è disponibile)."""
    try:
        aperte = []                                   # (strategia, direzione)
        if registro is not None:
            aperte += [(r["strategia"], r["direzione"]) for r in registro.aperti() if not r.get("ombra")]
        aperte += [(k, "LONG") for k in posizioni_pb if k != name and k not in STRATEGIE_OMBRA]
        if not aperte:
            return ""
        elenco = " · ".join(f"{NOME_BREVE.get(k, k)} {d}" for k, d in aperte)
        # Revolut non permette LONG e SHORT insieme sullo stesso strumento: vale il primo.
        ticker = SIGNAL_TICKER.get(name)
        opposti = [f"{NOME_BREVE.get(k, k)} {d}" for k, d in aperte
                   if ticker and SIGNAL_TICKER.get(k) == ticker and d != direzione]
        totale = (len(aperte) + 1) * RISCHIO_PER_TRADE
        oltre = totale > MAX_RISCHIO_TOTALE + 1e-9
        righe = [f"📂 <b>Già aperti (teorici):</b> {elenco}",
                 f"💼 Con questo: {len(aperte) + 1} posizioni ≈ {_fmt_pct(totale)} di rischio "
                 f"(limite {_fmt_pct(MAX_RISCHIO_TOTALE)})"
                 + (" — ⚠️ <b>oltre il limite</b>: salta il segnale o riduci la size" if oltre else "")]
        if opposti:
            righe.insert(0, f"⛔ <b>Segnale opposto</b> a {', '.join(opposti)}, ancora aperto sullo stesso "
                            f"strumento. Revolut non permette LONG e SHORT insieme: se segui già quello, "
                            f"<b>tienilo e salta questo</b> (non invertire a mano)")
        gruppo = GRUPPO.get(name)
        stessi = [NOME_BREVE.get(k, k) for k, d in aperte if GRUPPO.get(k) == gruppo and d == direzione]
        if gruppo and stessi:
            righe.append(f"🔗 Stessa direzione sull'{gruppo}: {', '.join(stessi)} → si muovono insieme, "
                         f"rischio concentrato")
        return "\n".join(righe) + "\n"
    except Exception as e:
        logger.warning(f"[{name}] Rischio totale non calcolato: {type(e).__name__}: {e}")
        return ""


# Grafico allegato ai segnali di entrata (grafico.py), dopo il messaggio di testo.
# Per toglierlo senza toccare il codice: su Railway → Variables, GRAFICO_SEGNALI = no
GRAFICO_SEGNALI = interruttore_da_env("GRAFICO_SEGNALI", True)


def invia_grafico(name, signal):
    """Manda l'immagine del segnale. Mai bloccante: un errore resta solo nel log."""
    if not GRAFICO_SEGNALI:
        return
    try:
        png = disegna_segnale(signal)
        if png is None:
            logger.info(f"[{name}] Grafico non disegnato: mancano candele o livelli")
        elif not send_foto(png):
            logger.warning(f"[{name}] Grafico non inviato")
    except Exception as e:
        logger.warning(f"[{name}] Grafico non disegnato: {type(e).__name__}: {e}")


def run_check(name, fn, cooldown_h=None):
    """cooldown_h: pausa tra segnali nella stessa direzione; di solito quella del catalogo."""
    if name in STRATEGIE_SPENTE:
        return
    if cooldown_h is None:
        cooldown_h = STRATEGIE[name].pausa_ore
    try:
        if is_news_window(name):
            logger.info(f"[{name}] Filtro notizie attivo: {motivo_blocco(name)}")
            _pianifica_ripetizione(name, fn, cooldown_h)
            return
        signal = fn()
        if signal and name in STRATEGIE_OMBRA:
            # Solo registro: niente Telegram, stessa pausa tra segnali del bot vero
            if should_send(name, signal["direzione"], cooldown_h):
                register(name, signal["direzione"])
                if registro is not None:
                    registro.registra(name, SIGNAL_TICKER.get(name, ""), signal, ombra=True)
                logger.info(f"[{name}] Segnale SOLO REGISTRO: {signal['direzione']} (non inviato)")
            _esito_job(name)
            return
        if signal and should_send(name, signal["direzione"], cooldown_h):
            # Prezzo attuale al momento dell'invio → il messaggio mostra lo slittamento.
            # Se non disponibile, il messaggio parte senza il blocco slittamento.
            try:
                px = get_last_price(SIGNAL_TICKER.get(name, ""))
                if px:
                    signal["prezzo_attuale"] = fmt(px)
            except Exception as e:
                logger.warning(f"[{name}] Prezzo attuale non disponibile: {type(e).__name__}")
            signal["rischio_aperti"] = blocco_rischio(name, signal["direzione"])
            signal["ticker"] = SIGNAL_TICKER.get(name, "")   # leva per il margine nel messaggio
            if registro is not None:
                signal["numero"] = registro.riserva_numero()  # #27 nel titolo, per /pl #27
            inviato = send_telegram(signal)
            if inviato:
                if type(inviato) is int:
                    signal["messaggio"] = inviato          # per rispondere a questo messaggio
                logger.info(f"[{name}] Segnale inviato: {signal['direzione']}")
                register(name, signal["direzione"])
                if registro is not None:
                    registro.registra(name, SIGNAL_TICKER.get(name, ""), signal)
                invia_grafico(name, signal)
            else:
                logger.error(f"[{name}] Invio Telegram fallito")
        _esito_job(name)
    except Exception as e:
        logger.error(f"[{name}] Errore: {e}")
        _esito_job(name, f"{type(e).__name__}: {e}")


def job_vwap_gold():
    logger.info("▶ VWAP Reversal Oro")
    run_check("vwap_gold", check_vwap_reversal_gold)


def job_london_sweep():
    now = datetime.now(ROME_TZ)
    if not (FINESTRA_LONDON[0] <= now.time() <= FINESTRA_LONDON[1]): return
    logger.info("▶ London Sweep Oro")
    run_check("london_sweep", check_london_sweep_gold)


# Strategie USA: finestre in ORA DI NEW YORK (seguono l'apertura di Wall Street
# anche nelle settimane con ora legale USA/Europa sfasata).
def job_orb_sp500():
    if not in_orario_et(INIZIO_ORB_SP500_ET, chiusura_intraday_et()): return   # 15:45–21:45 italiane (mezze sedute: fino alle 18:45)
    logger.info("▶ ORB S&P500")
    run_check("orb_sp500", check_orb_sp500)


def _job_orb_azione(name, label, fn):
    if not in_orario_et(INIZIO_ORB_AZIONI_ET, ultimi_ingressi_azioni_et()): return   # 16:00–20:30 italiane
    logger.info(f"▶ ORB {label}")
    run_check(name, fn)


def job_orb_ant():
    _job_orb_azione("orb_ant", "Anthropic PBC (ANT)", check_orb_ant)


def job_orb_cat():
    _job_orb_azione("orb_cat", "Caterpillar (CAT)", check_orb_cat)


def job_orb_avgo():
    _job_orb_azione("orb_avgo", "Broadcom (AVGO)", check_orb_avgo)


# ── Ritracciamento nel trend (giornaliero) ────────────────────────────────────
# name -> (ticker, nome mostrato). Controllo ogni sera dopo la chiusura USA.
PULLBACK = {k: (STRATEGIE[k].ticker, NOME_STRUMENTO[k]) for k in giornaliere()}
posizioni_pb: dict = _STATO["posizioni_pb"]   # posizione TEORICA per strategia (salvata su file)
ultimo_pb: dict = _STATO["ultimo_pb"]         # data dell'ultima candela già elaborata


def job_pullback(name):
    if name in STRATEGIE_SPENTE:
        return
    ticker, nome = PULLBACK[name]
    try:
        logger.info(f"▶ Ritracciamento {nome}")
        msg, pos, data = analizza_pullback(ticker, name, nome, posizioni_pb.get(name))
        if data is None:
            logger.info(f"[{name}] Candela giornaliera non ancora disponibile (si riprova)")
            return
        if ultimo_pb.get(name) == data:
            return                                   # già elaborata (secondo controllo serale)
        ultimo_pb[name] = data
        prima = posizioni_pb.get(name)
        if pos:
            posizioni_pb[name] = pos
        else:
            posizioni_pb.pop(name, None)
        salva_stato()
        if name in STRATEGIE_OMBRA:
            _chiudi_ombra_pb(name, ticker, msg, prima)
            return
        if msg and msg.get("tipo") == "ENTRATA":
            msg["rischio_aperti"] = blocco_rischio(name, "LONG")
        if msg and send_pullback(msg):
            logger.info(f"[{name}] Messaggio inviato: {msg['tipo']}")
        elif msg:
            logger.error(f"[{name}] Invio Telegram fallito")
    except Exception as e:
        logger.error(f"[{name}] Errore: {type(e).__name__}: {e}")


def _chiudi_ombra_pb(name, ticker, msg, prima):
    """Solo registro: nessun messaggio; a fine posizione teorica la salva nel registro."""
    if not msg:
        return
    logger.info(f"[{name}] Solo registro: {msg['tipo']} (non inviato)")
    if msg["tipo"] not in ("STOP", "USCITA", "TEMPO") or registro is None or not prima:
        return
    uscita = msg["stop"] if msg["tipo"] == "STOP" else msg["close"]
    ingresso = prima.get("entry_date") or msg["data"]
    registro.registra_chiuso(
        name, ticker, msg["entry"], msg["stop"], uscita, msg["tipo"],
        ROME_TZ.localize(datetime.combine(ingresso, time(15, 30))),
        ROME_TZ.localize(datetime.combine(msg["data"], time(22, 0))))




def job_kumo_gold_4h():
    logger.info("▶ Kumo Rider Oro 4H")
    run_check("kumo_gold_4h", check_kumo_gold_4h)


def job_kumo_nasdaq():
    # Gira ai :32 (le candele orarie del Nasdaq si chiudono alle :30 di New York).
    # Fino alle 15:35 ET così valuta anche la candela 14:30–15:30.
    if not in_orario_et(*FINESTRA_KUMO_NASDAQ_ET): return      # 15:30–21:35 italiane
    logger.info("▶ Kumo Rider Nasdaq 1H")
    run_check("kumo_nasdaq", check_kumo_nasdaq_1h)


# ── Registro segnali e resoconto settimanale ──────────────────────────────────
def job_valuta_registro(ora=None, solo_intraday=False):
    """Chiude le posizioni teoriche concluse e avvisa su Telegram dei segnali conclusi.
    solo_intraday: solo i segnali intraday inviati (controllo ogni 5 minuti)."""
    if registro is None:
        return
    try:
        ora = ora or datetime.now(ROME_TZ)
        filtro = registro.intraday_inviato if solo_intraday else None
        chiusi = registro.valuta(get_data, ora, filtro)
        if chiusi:
            logger.info(f"[registro] {len(chiusi)} posizioni teoriche chiuse")
        for rec in registro.da_avvisare(chiusi, ora):
            if send_testo(testo_segnale_concluso(rec, ora), rispondi_a=rec.get("messaggio")):
                logger.info(f"[registro] Segnale concluso: {rec['strategia']} {rec['esito']}")
    except Exception as e:
        logger.error(f"[registro] Errore valutazione: {type(e).__name__}: {e}")


def job_segnali_conclusi():
    job_valuta_registro(solo_intraday=True)


def _orario(t, ora):
    return f"{t:%H:%M}" if t.date() == ora.date() else f"{t:%d/%m %H:%M}"


def testo_segnale_concluso(rec, ora):
    """Messaggio quando la posizione teorica di un segnale inviato si chiude."""
    nome = f"<b>{NOME_BREVE.get(rec['strategia'], rec['strategia'])} {rec['direzione']}{numero_segnale(rec)}</b>"
    inviato = f"delle {_orario(rec['inviato'], ora)}"
    toccato, quando = rec.get("toccato"), ""
    if toccato is not None:
        fine = toccato + registro.durata_candela(rec["strategia"])
        quando = f"tra le {_orario(toccato, ora)} e le {fine:%H:%M}"
    esito = rec["esito"]
    r = f" · risultato teorico <b>{erre(rec['r'])}</b>" if rec.get("r") is not None else ""
    if esito == "STOP":
        righe = [f"🛑 {nome} {inviato}: <b>stop toccato</b> {quando}{r}"]
    elif esito == "TARGET":
        righe = [f"🎯 {nome} {inviato}: <b>target raggiunto</b> {quando}{r}"]
    elif esito == "NON ESEGUITO":
        righe = [f"⌛ {nome} {inviato}: <b>ordine limite non eseguito</b>",
                 "Se l'hai inserito su Revolut, cancellalo."]
    else:
        righe = [f"🔚 {nome} {inviato}: <b>chiusura</b> secondo le regole alle "
                 f"{_orario(rec['scadenza'], ora)}{r}"]
    q = quantita_per_rischio(RISCHIO_DOLLARI, (rec.get("entry") or 0) - (rec.get("sl") or 0))
    if esito != "NON ESEGUITO" and q and rec.get("uscita") is not None:
        d = 1 if rec["direzione"] == "LONG" else -1
        righe.append(f"Con {fmt_prezzo(q, 2)} unità (blocco 📦): <b>{dollari((rec['uscita'] - rec['entry']) * d * q)}</b> "
                     "lordi, senza spread")
    if esito != "NON ESEGUITO":
        righe.append("Segnale concluso: se non sei ancora entrato, non entrare più. "
                     "Se sei ancora dentro, per le regole la posizione è chiusa.")
    if rec.get("ticker", "").endswith("=F"):
        righe.append("<i>Oro: prezzi del future, su Revolut lo spot può differire di poco.</i>")
    return "\n".join(righe)


def testo_promemoria_chiusura(recs):
    righe = ["⏰ <b>Chiusura delle posizioni intraday</b>",
             "Secondo le regole queste posizioni sono ancora aperte: chiudile prima della fine "
             "della seduta, non tenerle di notte.", ""]
    for r in sorted(recs, key=lambda r: r["scadenza"]):
        righe.append(f"• <b>{NOME_BREVE.get(r['strategia'], r['strategia'])} {r['direzione']}{numero_segnale(r)}</b> "
                     f"entro le <b>{r['scadenza']:%H:%M}</b> — entry <code>{r['entry']:.2f}</code> · "
                     f"stop {r['sl']:.2f} · target {r['tp']:.2f}")
    righe += ["", "<i>Posizione teorica: se l'hai già chiusa o non l'hai aperta, ignora il messaggio.</i>"]
    return "\n".join(righe)


def job_promemoria_chiusura(ora=None):
    """Dieci minuti prima della chiusura forzata (21:45 italiane per l'oro, 15:45 di New York
    per gli ORB, prima nelle mezze sedute) ricorda le posizioni intraday ancora aperte."""
    if registro is None:
        return
    try:
        ora = ora or datetime.now(ROME_TZ)
        if not registro.da_chiudere(ora):
            return
        job_valuta_registro()                   # stop o target toccati nell'ultima mezz'ora
        recs = registro.da_chiudere(ora)
        # una sola posizione: in risposta al suo segnale; più posizioni: un messaggio a sé
        rispondi_a = recs[0].get("messaggio") if len(recs) == 1 else None
        if recs and send_testo(testo_promemoria_chiusura(recs), rispondi_a=rispondi_a):
            registro.segna_promemoria(recs, ora)
            logger.info(f"[registro] Promemoria di chiusura: {len(recs)} posizioni")
    except Exception as e:
        logger.error(f"[registro] Errore promemoria di chiusura: {type(e).__name__}: {e}")


PROMEMORIA_ESTRATTO = ("\n\n📤 <b>Estratti Revolut</b>: esporta in CSV il trading P&amp;L statement "
                       "e l'account statement della settimana e caricali in una sessione Claude "
                       "per il confronto con i segnali.")


def job_resoconto():
    if registro is None:
        return
    job_valuta_registro()
    try:
        extra = ritardi.blocco_resoconto(7) if ritardi is not None else ""
        if send_testo(registro.riepilogo(7, rischio=RISCHIO_DOLLARI) + extra + PROMEMORIA_ESTRATTO):
            logger.info("[registro] Resoconto settimanale inviato")
    except Exception as e:
        logger.error(f"[registro] Errore resoconto: {type(e).__name__}: {e}")
    invia_copia_dati()


# Copia di sicurezza settimanale (dopo il resoconto del sabato): i file del bot sul volume
# /data (registro dei segnali, stato, ritardi) in uno zip allegato in chat. Il registro non
# si può ricostruire: se il volume andasse perso, si ricarica da qui.
# Per toglierla senza toccare il codice: su Railway → Variables, COPIA_DATI = no
COPIA_DATI = interruttore_da_env("COPIA_DATI", True)
FILE_DA_COPIARE = ("registro.json", "stato.json", "ritardi.json")
DIDASCALIA_COPIA = ("💾 <b>Copia di sicurezza</b> dei dati del bot (registro dei segnali, stato, ritardi). "
                    "Lasciala in chat: serve solo se i dati su Railway andassero persi.")


def copia_dati():
    """Zip in memoria dei file del bot che esistono nella cartella dello stato; None se nessuno."""
    import io
    import zipfile
    buf, n = io.BytesIO(), 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for nome in FILE_DA_COPIARE:
            p = os.path.join(stato.cartella(), nome)
            if os.path.isfile(p):
                z.write(p, nome)
                n += 1
    return buf.getvalue() if n else None


def invia_copia_dati(ora=None):
    """Manda la copia in chat. Mai bloccante: un errore resta solo nel log."""
    if not COPIA_DATI:
        return
    try:
        dati = copia_dati()
        if dati is None:
            logger.info("[copia] Nessun file da copiare")
            return
        giorno = (ora or datetime.now(ROME_TZ)).strftime("%Y-%m-%d")
        if send_documento(f"dati_bot_{giorno}.zip", dati, DIDASCALIA_COPIA):
            logger.info(f"[copia] Copia dei dati inviata ({len(dati)} byte)")
        else:
            logger.warning("[copia] Copia dei dati non inviata")
    except Exception as e:
        logger.warning(f"[copia] Copia dei dati non riuscita: {type(e).__name__}: {e}")


# ── Avvisi (avvisi.py): dati Yahoo assenti o fermi, ritardo, calendario, utili ──
def tickers_in_uso():
    """Strumenti delle strategie attive o in solo registro (non quelle spente)."""
    return sorted({SIGNAL_TICKER[n] for n in NOMI_STRATEGIE
                   if n not in STRATEGIE_SPENTE and SIGNAL_TICKER.get(n)})


def titoli_con_utili():
    """{ticker: [strategie]} per le azioni delle strategie non spente (indici e future esclusi)."""
    per_titolo = {}
    for nome in NOMI_STRATEGIE:
        t = SIGNAL_TICKER.get(nome)
        if nome in STRATEGIE_SPENTE or not t or t.startswith("^") or t.endswith("=F"):
            continue
        per_titolo.setdefault(t, []).append(nome)
    return per_titolo


# Le funzioni passate come lambda si leggono al momento della chiamata (i test le sostituiscono).
AV = Avvisi(memoria_avvisi, invia=lambda t: send_testo(t), salva=lambda: salva_stato(),
            tickers_in_uso=lambda: tickers_in_uso(), titoli_con_utili=lambda: titoli_con_utili(),
            ritardi=ritardi)


# ── Comandi in chat (/stato, /posizioni, /resoconto, /agenda, /pl, /segnale, /aiuto)
# Un thread separato legge i messaggi della chat CHAT_ID e risponde (testi in comandi.py).
# Solo consultazione. Messaggi da altre chat: ignorati. Per spegnerlo senza toccare il codice:
# su Railway → Variables, COMANDI_TELEGRAM = no
COMANDI_TELEGRAM = interruttore_da_env("COMANDI_TELEGRAM", True)
MAX_ETA_COMANDO = timedelta(minutes=2)   # dopo un riavvio non risponde a comandi più vecchi


def _blocchi_notizie():
    blocchi = {}
    for k in NOMI_STRATEGIE:
        if k in STRATEGIE_SPENTE:
            continue
        motivo = motivo_blocco(k)
        if motivo:
            blocchi[k] = motivo
    return blocchi


def gestori_comandi():
    attive = [n for n in NOMI_STRATEGIE if n not in STRATEGIE_SPENTE and n not in STRATEGIE_OMBRA]
    return {
        "stato": lambda arg: comandi.testo_stato(
            datetime.now(ROME_TZ), AVVIO, ULTIMO_BATTITO, NOMI_STRATEGIE, NOME_BREVE,
            STRATEGIE_SPENTE, STRATEGIE_OMBRA, _blocchi_notizie()),
        "posizioni": lambda arg: comandi.testo_posizioni(
            datetime.now(ROME_TZ), registro.aperti() if registro is not None else [], posizioni_pb,
            giornaliere(), NOME_BREVE, STRATEGIE_SPENTE, get_last_price),
        "resoconto": lambda arg: (registro.riepilogo(comandi.giorni_resoconto(arg), rischio=RISCHIO_DOLLARI)
                                  if registro is not None else "Registro dei segnali non disponibile."),
        "agenda": lambda arg: comandi.testo_agenda(
            datetime.now(ROME_TZ).date(), lambda d: agenda_del_giorno(d, attive, NOME_BREVE)),
        "pl": lambda arg: comandi.testo_pl(
            arg, datetime.now(ROME_TZ),
            registro.inviati_tra(datetime.now(ROME_TZ) - timedelta(days=30), datetime.now(ROME_TZ))
            if registro is not None else [], NOME_BREVE, get_last_price, LEVA_REVOLUT,
            lambda t: COMMISSIONE["azioni"] if t in (TICKER_ANT, TICKER_CAT, TICKER_AVGO) else 0.0,
            RISCHIO_DOLLARI),
        "segnale": lambda arg: comandi.testo_segnale(
            arg, datetime.now(ROME_TZ),
            registro.inviati_tra(datetime.now(ROME_TZ) - timedelta(days=30), datetime.now(ROME_TZ))
            if registro is not None else [], NOME_BREVE, get_last_price, blocco_livelli),
        "aiuto": lambda arg: comandi.testo_aiuto(),
    }


LINGUE_MENU = {"", "it"}      # lingue in cui il menu "/" è già stato impostato (vedi imposta_menu)


def ciclo_comandi(offset=None, ora=None):
    """Un giro di ascolto: legge i messaggi nuovi e risponde a quelli della tua chat.
    Ritorna l'offset per il giro dopo. Conflitto e WebhookAttivo li gestisce ascolta_comandi."""
    for m in leggi_messaggi(offset):
        offset = m["update_id"] + 1
        if m["chat_id"] != str(CHAT_ID).strip():
            continue                                     # solo la chat del bot
        adesso = ora or datetime.now(ROME_TZ)
        if adesso - datetime.fromtimestamp(m["data"], ROME_TZ) > MAX_ETA_COMANDO:
            continue                                     # comando vecchio (bot spento in quel momento)
        lingua = m.get("lingua", "")
        if lingua and lingua not in LINGUE_MENU:            # menu anche nella lingua della tua app
            LINGUE_MENU.add(lingua)
            imposta_menu(comandi.COMANDI, CHAT_ID, lingue=(lingua,))
        risposta = comandi.rispondi(m["testo"], gestori_comandi(), logger)
        if risposta:
            send_testo(risposta, rispondi_a=getattr(risposta, "rispondi_a", None))
            logger.info(f"[comandi] Risposta a {comandi.interpreta(m['testo'])[0] or '?'}")
    return offset


# Connessione a Telegram interrotta: capita più volte al giorno e si risolve al tentativo
# dopo, quindi è solo un avviso (WARNING), non contato tra gli errori del buongiorno.
# Diventa un errore se fallisce RETE_KO_DI_FILA volte di fila (da 1 a 3 minuti circa).
RETE_KO_DI_FILA = 5


def ascolta_comandi(pausa=time_module.sleep):
    """Thread dei comandi: non si ferma mai per un errore (lo scrive nei log e riprova)."""
    if not imposta_menu(comandi.COMANDI, str(CHAT_ID).strip() or None):
        logger.warning("[comandi] Menu dei comandi non impostato (i comandi funzionano lo stesso)")
    offset = None
    rete_ko = 0
    while True:
        try:
            offset = ciclo_comandi(offset)
            if rete_ko >= RETE_KO_DI_FILA:
                logger.info("[comandi] Telegram di nuovo raggiungibile")
            rete_ko = 0
        except NonRaggiungibile as e:
            rete_ko += 1
            if rete_ko == RETE_KO_DI_FILA:
                logger.error(f"[comandi] {e}: {rete_ko} tentativi falliti di fila")
            else:
                logger.warning(f"[comandi] {e} (tentativo {rete_ko}), riprovo")
            pausa(10)
        except WebhookAttivo:
            logger.error("[comandi] Sul bot è attivo un webhook: Telegram non permette di leggere i "
                         "messaggi. Comandi in chat disattivati (il resto del bot funziona).")
            return
        except Conflitto:
            pausa(15)                                    # due copie del bot durante un deploy
        except Exception as e:
            logger.error(f"[comandi] {type(e).__name__}: {e}")
            pausa(10)


def avvia_comandi():
    if not COMANDI_TELEGRAM:
        logger.info("[comandi] Comandi in chat spenti (COMANDI_TELEGRAM)")
        return
    threading.Thread(target=ascolta_comandi, daemon=True).start()
    logger.info("[comandi] In ascolto dei comandi in chat")


def job_battito():
    global ULTIMO_BATTITO
    ULTIMO_BATTITO = datetime.now(ROME_TZ)


# ── Buongiorno: ogni giorno di mercato alle 07:50 ─────────────────────────────
# Se una mattina non arriva, il bot non sta girando.
def problemi_in_corso():
    """Righe dei problemi ancora aperti (strategie in errore, dati assenti o fermi)."""
    righe = [f"🚨 {NOME_BREVE.get(n, n)}: controlli in errore" for n in sorted(job_in_errore)]
    return righe + AV.problemi_dati()


def posizioni_aperte_righe(ora):
    righe = []
    if registro is not None:
        for r in registro.aperti(ora):
            if not r.get("ombra"):
                righe.append(f"{NOME_BREVE.get(r['strategia'], r['strategia'])} {r['direzione']} "
                             f"dal {r['inviato']:%d/%m} (entry {r['entry']:.2f}, stop {r['sl']:.2f}, "
                             f"target {r['tp']:.2f})")
    for k, v in posizioni_pb.items():
        if k in STRATEGIE_OMBRA:
            continue
        quando = v.get("entry_date")
        righe.append(f"{NOME_BREVE.get(k, k)} LONG" + (f" dal {quando:%d/%m}" if quando else ""))
    return righe


def testo_buongiorno(ora=None):
    ora = ora or datetime.now(ROME_TZ)
    attive = [n for n in NOMI_STRATEGIE if n not in STRATEGIE_SPENTE and n not in STRATEGIE_OMBRA]
    segnali = []
    if registro is not None:
        segnali = registro.inviati_tra(buongiorno.inizio_periodo(ora), ora)
    return buongiorno.testo(
        ora=ora, avvio=AVVIO, ultimo_battito=ULTIMO_BATTITO,
        agenda=agenda_del_giorno(ora.date(), attive, NOME_BREVE),
        attive=attive, ombra=sorted(STRATEGIE_OMBRA), segnali=segnali,
        aperte=posizioni_aperte_righe(ora), problemi=problemi_in_corso(),
        errori_log=CONTA_ERRORI.preleva() if CONTA_ERRORI is not None else 0, nomi=NOME_BREVE)


def job_buongiorno():
    if buongiorno is None:
        return
    job_valuta_registro()          # esiti dei segnali di ieri aggiornati
    try:
        if send_testo(testo_buongiorno()):
            logger.info("[buongiorno] Messaggio inviato")
        else:
            logger.error("[buongiorno] Invio Telegram fallito")
    except Exception as e:
        logger.error(f"[buongiorno] Errore: {type(e).__name__}: {e}")


# ── Orari dei controlli ───────────────────────────────────────────────────────
# Controlli 2 minuti dopo la chiusura di ogni candela da 15 minuti (:02, :17, :32, :47):
# il segnale arriva subito, non fino a 15 minuti dopo come con un intervallo libero.
# I 2 minuti lasciano a Yahoo il tempo di pubblicare la candela chiusa.
QUARTI = "2,17,32,47"
# Oro: Yahoo pubblica il future COMEX (GC=F) con 10 minuti di ritardo (dichiarato da Yahoo
# e misurato il 30/11/2026). Con il controllo a :02 la candela appena chiusa non c'è ancora
# e il bot valuterebbe quella prima: per l'oro si controlla 12 minuti dopo la chiusura.
QUARTI_ORO = "12,27,42,57"
# Ritracciamento giornaliero: dopo la chiusura USA, in ora di New York (16:10 e 16:40 ET,
# di solito 22:10 e 22:40 italiane). Due controlli: se Yahoo è in ritardo il secondo recupera.
CONTROLLI_GIORNALIERI = (("a", 16, 10), ("b", 16, 40))

# Strategia -> (job, orario cron). Il ritracciamento giornaliero è pianificato a parte.
JOB_STRATEGIE = {
    "vwap_gold": (job_vwap_gold, {"minute": QUARTI_ORO}),
    "london_sweep": (job_london_sweep, {"minute": QUARTI_ORO}),
    "orb_sp500": (job_orb_sp500, {"minute": QUARTI}),
    "orb_ant": (job_orb_ant, {"minute": QUARTI}),
    "orb_cat": (job_orb_cat, {"minute": QUARTI}),
    "orb_avgo": (job_orb_avgo, {"minute": QUARTI}),
    # Ogni ora ai :12: le candele 4H sono allineate in UTC, quindi in ora italiana si
    # chiudono a orari diversi tra ora solare e legale. Controllando ogni ora il segnale
    # arriva sempre ~12 minuti dopo la chiusura (10 di ritardo dei dati Yahoo dell'oro + 2;
    # la pausa di 12h evita doppioni).
    "kumo_gold_4h": (job_kumo_gold_4h, {"minute": 12}),
    # Le candele orarie del Nasdaq iniziano alle :30 di New York
    "kumo_nasdaq": (job_kumo_nasdaq, {"minute": 32}),
}

scheduler = None        # creato da main(); usato da _pianifica_ripetizione


def crea_scheduler():
    # misfire_grace_time: un job partito con qualche secondo di ritardo (thread occupati)
    # viene eseguito lo stesso invece di essere saltato; coalesce evita esecuzioni doppie.
    sch = BackgroundScheduler(timezone=ROME_TZ,
                              job_defaults={"misfire_grace_time": 120, "coalesce": True})
    sch.add_listener(lambda e: logger.error(f"Job error: {e.exception}"), EVENT_JOB_ERROR)
    for nome in NOMI_STRATEGIE:
        if nome in STRATEGIE_SPENTE:
            logger.info(f"[{nome}] SPENTA: job non avviato")
        elif nome in PULLBACK:
            for suf, ora, minuto in CONTROLLI_GIORNALIERI:
                sch.add_job(job_pullback, "cron", args=[nome], day_of_week="mon-fri", hour=ora,
                            minute=minuto, timezone=ET_TZ, id=f"{nome}_{suf}")
        else:
            funzione, orario = JOB_STRATEGIE[nome]
            sch.add_job(funzione, "cron", id=nome, **orario)
    # Registro, resoconto e avvisi
    sch.add_job(job_valuta_registro, "cron", minute="8,38", id="registro_valuta")
    sch.add_job(job_segnali_conclusi, "cron", day_of_week="mon-fri", hour="8-22",
                minute="2-59/5", id="segnali_conclusi")
    sch.add_job(job_resoconto, "cron", day_of_week="sat", hour=10, minute=7, id="resoconto")
    sch.add_job(job_promemoria_chiusura, "cron", day_of_week="mon-fri", hour="16-22", minute="*/5",
                id="promemoria_chiusura")
    sch.add_job(AV.job_salute_dati, "cron", minute="10,40", id="salute_dati")
    sch.add_job(AV.job_misura_ritardo, "cron", minute="20,50", id="misura_ritardo")
    sch.add_job(AV.job_calendario, "cron", hour=9, minute=5, id="calendario")
    sch.add_job(AV.job_utili, "cron", day_of_week="mon", hour=9, minute=15, id="utili")
    sch.add_job(job_buongiorno, "cron", day_of_week="mon-fri", hour=7, minute=50, id="buongiorno")
    sch.add_job(job_battito, "interval", minutes=5, id="battito", next_run_time=datetime.now(ROME_TZ))
    return sch


def nota_memoria():
    """Riga del messaggio di avvio sullo stato della memoria."""
    if stato is None:
        return "⚠️ Memoria su file non disponibile (vedi log)"
    if not stato.su_volume():
        return "⚠️ Nessun volume /data: la memoria si perde a ogni deploy"
    vere = {k: v for k, v in posizioni_pb.items() if k in PULLBACK and k not in STRATEGIE_OMBRA}
    if vere:
        return "💾 Posizioni teoriche ripristinate: " + ", ".join(
            f"{PULLBACK[k][1]} (ingresso {v['entry_date']:%d/%m})" for k, v in vere.items())
    return "💾 Memoria ripristinata"


# ── Main ──────────────────────────────────────────────────────────────────────
def main():
    global scheduler
    avvia_server_salute()
    logger.info("═══════════════════════════════════════")
    logger.info(f" TRADING BOT — {len(NOMI_STRATEGIE) - len(STRATEGIE_SPENTE) - len(STRATEGIE_OMBRA)}"
                f" strategie attive su {len(NOMI_STRATEGIE)}"
                + (f", {len(STRATEGIE_OMBRA)} solo registro" if STRATEGIE_OMBRA else ""))
    logger.info("═══════════════════════════════════════")

    scheduler = crea_scheduler()          # se fallisce il bot si ferma: Railway lo riavvia
    scheduler.start()
    logger.info("Scheduler avviato")

    try:
        if send_startup_message(sorted(STRATEGIE_SPENTE), nota_memoria(), sorted(STRATEGIE_OMBRA)):
            logger.info("Messaggio avvio inviato")
        else:
            logger.error("Messaggio avvio NON inviato (vedi errore Telegram sopra)")
    except Exception as e:
        logger.error(f"Errore startup message: {e}")
    AV.job_calendario()       # avviso subito se il calendario è già in scadenza
    avvia_comandi()

    logger.info("Bot in ascolto...")
    while True:
        try:
            time_module.sleep(60)
            if not scheduler_vivo():
                logger.error(f"Scheduler fermo da oltre {MAX_SILENZIO_MIN} minuti: riavvio il processo")
                try:
                    send_testo("🔄 <b>Bot bloccato</b>: lo scheduler non risponde, riavvio automatico in corso.")
                finally:
                    os._exit(1)       # Railway riavvia il servizio (restartPolicyType = "always")
        except Exception as e:
            logger.error(f"Loop error: {e}")
            time_module.sleep(10)


if __name__ == "__main__":
    main()
