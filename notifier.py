"""NOTIFIER — Invio messaggi Telegram"""

import os, logging, requests
from datetime import datetime, time
import pytz

logger       = logging.getLogger(__name__)
ROME_TZ      = pytz.timezone("Europe/Rome")
ET_TZ        = pytz.timezone("America/New_York")
TOKEN        = os.environ.get("TELEGRAM_TOKEN", "")
CHAT_ID      = os.environ.get("CHAT_ID", "")
API          = f"https://api.telegram.org/bot{TOKEN}/sendMessage"

def _send(text: str) -> bool:
    if not TOKEN or not CHAT_ID:
        logger.error("TELEGRAM_TOKEN o CHAT_ID mancanti")
        return False
    try:
        r = requests.post(API, json={"chat_id": CHAT_ID, "text": text, "parse_mode": "HTML"}, timeout=10)
        if r.status_code != 200:
            logger.error(f"Telegram HTTP {r.status_code}: {r.text[:300]}")
            return False
        return True
    except Exception as e:
        logger.error(f"Telegram error: {e}"); return False

def send_testo(text: str) -> bool:
    """Messaggio libero (avvisi, resoconti). Testo già in HTML di Telegram."""
    return _send(text)


def _num(x: float) -> str:
    return f"{x:.2f}"


def _livelli(signal: dict):
    """(entry, sl, tp1 | None, tp, is_long) dal segnale, o None se mancano dati."""
    try:
        entry, sl, tp = float(signal["entry"]), float(signal["sl"]), float(signal["tp"])
    except (KeyError, TypeError, ValueError):
        return None
    tp1 = None
    try:
        if signal.get("tp1"):
            tp1 = float(signal["tp1"])
    except (TypeError, ValueError):
        pass
    return entry, sl, tp1, tp, signal.get("direzione") == "LONG"


def _blocco_livelli(signal: dict) -> str:
    """Riquadro con entrata, stop e target ben allineati: livello e distanza dall'entrata."""
    lv = _livelli(signal)
    if lv is None:
        return ""
    entry, sl, tp1, tp, _ = lv
    righe = [f"▶️ ENTRA   {_num(entry):>10}",
             f"🛑 STOP    {_num(sl):>10}  {sl - entry:+.2f}"]
    if tp1 is not None:
        righe.append(f"🎯 TP1     {_num(tp1):>10}  {tp1 - entry:+.2f}")
    righe.append(f"✅ TARGET  {_num(tp):>10}  {tp - entry:+.2f}")
    return "<pre>" + "\n".join(righe) + "</pre>\n"


def _blocco_slittamento(signal: dict) -> str:
    """Prezzo al momento dell'invio rispetto all'entrata, in una o due righe.
    Serve 'prezzo_attuale' nel segnale; se manca, il blocco viene omesso."""
    lv = _livelli(signal)
    try:
        px = float(signal["prezzo_attuale"])
    except (KeyError, TypeError, ValueError):
        return ""
    if lv is None:
        return ""
    entry, sl, tp1, tp, is_long = lv
    rischio = abs(entry - sl)
    if rischio == 0:
        return ""
    slip = px - entry                          # + = prezzo salito
    adverso = slip if is_long else -slip       # + = entrata peggiore di quella del segnale
    perc = adverso / rischio * 100             # slittamento in % del rischio
    scaduto = (px <= sl or px >= tp) if is_long else (px >= sl or px <= tp)
    rischio_ora = abs(px - sl)
    rr_ora = abs(tp - px) / rischio_ora if rischio_ora > 0 else 0.0
    if scaduto or rr_ora < 1.0:
        return (f"⛔ <b>NON ENTRARE</b>: prezzo ora <code>{_num(px)}</code>, "
                + ("stop o target già superati" if scaduto else f"R:R entrando ora 1:{rr_ora:.1f}") + "\n")
    if perc > 25:
        icona, giudizio = "🔴", "forte, meglio aspettare"
    elif perc > 10:
        icona, giudizio = "🟡", "moderato"
    else:
        icona, giudizio = "🟢", "trascurabile"
    lato = "contro di te" if adverso > 0 else "a tuo favore"
    riga = (f"{icona} Ora <code>{_num(px)}</code> ({slip:+.2f}, {abs(perc):.0f}% del rischio {lato}): "
            f"slittamento {giudizio} · R:R ora 1:{rr_ora:.1f}\n")
    if perc > 10:                              # livelli ricalcolati solo se servono davvero
        nuovi = [f"stop <code>{_num(px + sl - entry)}</code>"]
        if tp1 is not None:
            nuovi.append(f"TP1 <code>{_num(px + tp1 - entry)}</code>")
        nuovi.append(f"target <code>{_num(px + tp - entry)}</code>")
        riga += f"↪️ Entrando ora: {' · '.join(nuovi)}\n"
    return riga


def _nota_breve(nota: str) -> str:
    """Toglie dalla nota della strategia ciò che il messaggio mostra già altrove."""
    parti = [p.strip() for p in (nota or "").split("|")]
    tieni = [p for p in parti if p and not p.startswith(("TP1 ", "Chiudi entro"))]
    return " · ".join(tieni)


def send_telegram(signal: dict) -> bool:
    now = datetime.now(ROME_TZ).strftime("%d/%m %H:%M")
    lv = _livelli(signal)
    is_long = signal.get("direzione") == "LONG"
    tf = signal.get("timeframe", "")
    swing = "4H" in tf or "1H" in tf

    # Titolo: direzione ben visibile + nome della strategia (senza l'emoji iniziale)
    nome = signal.get("strategia", "")
    if nome[:1] and not nome[:1].isalnum():
        nome = nome.split(" ", 1)[-1]
    direzione = "🟢 <b>LONG</b>" if is_long else "🔴 <b>SHORT</b>"
    sotto = " · ".join(x for x in (signal.get("asset", ""), tf.replace(" (swing)", ""),
                                  f"candela {signal['candela'].replace(' CET', '')}" if signal.get("candela") else "")
                       if x)

    # Riga di gestione sotto i livelli
    gestione = [f"R:R {signal['rr']}"] if signal.get("rr") else []
    if signal.get("tp1"):
        gestione.append("a TP1 stop a pareggio")
    gestione.append("swing, può restare aperto la notte" if swing
                    else f"chiudi entro le {signal.get('chiudi_entro', '21:45')}")

    avviso_oro = ""
    if signal.get("prezzi_future") and lv is not None:
        entry, sl, _, tp, _ = lv
        avviso_oro = (f"⚠️ <b>Oro: prezzi del future</b>, non di Revolut. Usa le distanze dal tuo "
                      f"ingresso: stop {sl - entry:+.2f} · target {tp - entry:+.2f}\n")

    nota = _nota_breve(signal.get("note", ""))
    msg = (
        f"{direzione} · <b>{nome}</b>\n"
        f"{sotto}\n"
        f"{_blocco_livelli(signal)}"
        f"{' · '.join(gestione)}\n"
        f"{avviso_oro}"
        f"\n"
        f"{_blocco_slittamento(signal)}"
        f"{signal.get('rischio_aperti', '')}"
        + (f"📝 {nota}\n" if nota else "")
        + f"<i>Rischio max 1,5% · prezzi Yahoo: confronta con Revolut · {now}</i>"
    )
    return _send(msg)

def _fmt_d(d):
    return d.strftime("%d/%m")


def _apertura_usa_it(d) -> str:
    """Ora italiana dell'apertura di Wall Street (09:30 ET) nel giorno d."""
    return ET_TZ.localize(datetime.combine(d, time(9, 30))).astimezone(ROME_TZ).strftime("%H:%M")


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
            f"🛑 Stop: prezzo d'ingresso − <code>{m['stop_dist']:.2f}</code> (3×ATR). "
            f"Con ingresso a {m['close']:.2f} sarebbe ≈ <code>{m['close'] - m['stop_dist']:.2f}</code>\n"
            f"🎯 Uscita: quando la chiusura supera la media a 5 giorni (ora <code>{m['sma5']:.2f}</code>), "
            f"si vende all'apertura del giorno dopo. Massimo 10 giorni.\n"
            f"📏 Size = (capitale × % rischio) / {m['stop_dist']:.2f}\n"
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
            f"Ingresso teorico <code>{m['entry']:.2f}</code> | stop teorico <code>{m['stop']:.2f}</code>\n"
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
            f"Ingresso teorico <code>{m['entry']:.2f}</code>.\n"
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


def send_startup_message(spente=None, nota_stato="", ombra=None):
    now = datetime.now(ROME_TZ).strftime("%d/%m/%Y %H:%M")
    riga_spente = f"⏸ <b>Spente:</b> {', '.join(spente)}\n" if spente else ""
    riga_spente += (f"👻 <b>Solo registro</b> (nessun segnale, solo nel resoconto): {', '.join(ombra)}\n"
                    if ombra else "")
    riga_stato = f"{nota_stato}\n" if nota_stato else ""
    msg = (
        f"🤖 <b>Trading Bot — Avviato</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>Strategie attive:</b>\n"
        f"1️⃣ VWAP Reversal Oro 15min (backtest: non dimostrata)\n"
        f"2️⃣ London Sweep Oro 08-10 (backtest: in perdita)\n"
        f"3️⃣ ORB S&amp;P500 15min (backtest: positivo ma su 60 giorni)\n"
        f"4️⃣ Kumo Rider Oro 4H swing (backtest: in perdita)\n"
        f"5️⃣ Kumo Rider Nasdaq 1H swing (backtest: in perdita)\n"
        f"6️⃣ ORB Anthropic PBC (ANT) 15min (sperimentale, senza backtest)\n"
        f"7️⃣ ORB Caterpillar CAT 15min (non validata)\n"
        f"8️⃣ ORB Broadcom AVGO 15min (non validata)\n"
        f"9️⃣ Ritracciamento S&amp;P500 giornaliero (solo long, demo)\n"
        f"🔟 Ritracciamento Broadcom AVGO giornaliero (solo long, demo)\n"
        f"{riga_spente}"
        f"{riga_stato}"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"⚠️ Max 1.5% per trade | Max 4% totale\n"
        f"📅 Controlla ForexFactory ogni mattina\n"
        f"🕐 {now}"
    )
    return _send(msg)

