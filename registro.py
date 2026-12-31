"""
REGISTRO DEI SEGNALI — misura dal vivo come vanno le strategie

Ogni segnale inviato su Telegram viene salvato in registro.json, nella stessa cartella
dello stato (su Railway il volume /data). Il bot poi controlla da solo, sulle candele
successive di Yahoo, come sarebbe finito, con le stesse regole del backtest:
 - stop o target toccati (se nella stessa candela si toccano entrambi conta lo stop);
 - altrimenti chiusura forzata: intraday all'ora di chiusura del messaggio
   (21:45 italiane per l'oro, 15:45 di New York per le strategie USA),
   swing (Kumo) dopo 14 giorni di calendario.
Il risultato è in R (multipli del rischio iniziale), al netto dello spread stimato.

Il resoconto settimanale riporta, per strategia: segnali, vinti/persi, PF in R,
R totale, R atteso dal backtest sugli stessi trade chiusi (strategie_config.R_STORICO se c'è, se no R_ATTESO),
slittamento medio al momento dell'invio e ritardo medio rispetto alla chiusura della candela.

Quando la posizione teorica di un segnale inviato si chiude (stop, target, ordine limite
non eseguito, chiusura), il bot lo scrive su Telegram (da_avvisare, testo in main.py):
chi non è ancora entrato sa che il segnale è finito. Gli intraday inviati sono controllati
ogni 5 minuti, il resto ogni 30.

⚠️ Esito TEORICO: il bot non sa se hai aperto il CFD né a che prezzo.
⚠️ Solo stop, target o chiusura, come il backtest e come dicono i messaggi.
⚠️ Ordine limite (VWAP Oro): conta solo se il prezzo torna all'ingresso entro la validità
   dell'ordine, sulle candele iniziate dopo l'invio. Se prima tocca il target, o se scade,
   il segnale è NON ESEGUITO (nessun R). Stesse regole di "python3 backtest.py limite".
⚠️ Ritracciamento giornaliero inviato su Telegram escluso: ha già i suoi promemoria serali.
   In modalità solo registro invece entra qui, già chiuso, quando la posizione teorica
   finisce (registra_chiuso).
"""

import logging
import os
import threading
from datetime import datetime, timedelta
from typing import Callable, List, Optional

import pandas as pd
import pytz

import stato
from testi import dollari, erre, numero
from esiti import esito_candela, esegui_limite, costo_in_r
from news_filter import chiusura_intraday_et
from strategie_config import (STRATEGIE, FINANZIAMENTO_ANNUO, SPREAD, R_ATTESO, R_STORICO, CHIUSURA_INTRADAY_ORO,
                              MINUTI_CANDELA)

logger = logging.getLogger(__name__)

ROME_TZ = pytz.timezone("Europe/Rome")
ET_TZ = pytz.timezone("America/New_York")

_lock = threading.RLock()

# Nome, spread e candele di ogni strategia: strategie_config.py
NOMI = {k: s.nome for k, s in STRATEGIE.items()}
SPREAD_PREDEFINITO = SPREAD["indici"]
GIORNI_SWING = 14


def _spread(name: str) -> float:
    s = STRATEGIE.get(name)
    return s.spread if s else SPREAD_PREDEFINITO


def _candele(name: str) -> str:
    s = STRATEGIE.get(name)
    return s.candele if s else "15m"


def durata_candela(name: str) -> pd.Timedelta:
    return pd.Timedelta(minutes=MINUTI_CANDELA[_candele(name)])


def intraday_inviato(r: dict) -> bool:
    """Segnale intraday (ORB, VWAP, London Oro) inviato su Telegram, non solo registro."""
    return (not r.get("ombra") and r["strategia"] in STRATEGIE
            and STRATEGIE[r["strategia"]].chiusura in ("usa", "oro"))


def percorso() -> str:
    return os.path.join(stato.cartella(), "registro.json")


_registro: Optional[List[dict]] = None


def _numerabile(r: dict) -> bool:
    """Segnale inviato su Telegram: ha un numero (#27) per /pl e i messaggi."""
    return not r.get("ombra") and not r.get("giornaliero")


def _tutti() -> List[dict]:
    global _registro, _ultimo_numero
    if _registro is None:
        _registro = list(stato.leggi_json(percorso(), []))
        # Segnali registrati prima dei numeri: li numera in ordine di invio, una volta sola
        senza = sorted((r for r in _registro if _numerabile(r) and not r.get("numero")),
                       key=lambda r: r["inviato"])
        if senza:
            primo = max((r.get("numero") or 0 for r in _registro), default=0)
            for i, r in enumerate(senza, primo + 1):
                r["numero"] = i
        _ultimo_numero = max((r.get("numero") or 0 for r in _registro), default=0)
    return _registro


_ultimo_numero = 0


def riserva_numero() -> int:
    """Prossimo numero di segnale (#1, #2…), assegnato prima dell'invio perché compaia nel
    messaggio. Mai lo stesso due volte, anche con due segnali nello stesso minuto; dopo un
    riavvio riparte dal più alto del registro."""
    global _ultimo_numero
    with _lock:
        _tutti()
        _ultimo_numero += 1
        return _ultimo_numero


def _salva() -> None:
    stato.scrivi_json(percorso(), _tutti())


def _scadenza(name: str, fine: datetime) -> datetime:
    """Quando la posizione teorica viene chiusa se non tocca stop né target."""
    tipo = STRATEGIE[name].chiusura if name in STRATEGIE else "swing"
    if tipo == "usa":
        d = fine.astimezone(ET_TZ).date()
        return ET_TZ.localize(datetime.combine(d, chiusura_intraday_et(d))).astimezone(ROME_TZ)
    if tipo == "oro":
        d = fine.astimezone(ROME_TZ).date()
        return ROME_TZ.localize(datetime.combine(d, CHIUSURA_INTRADAY_ORO))
    return fine + timedelta(days=GIORNI_SWING)


def registra(name: str, ticker: str, signal: dict, inviato: Optional[datetime] = None,
             ombra: bool = False) -> None:
    """Salva un segnale appena inviato (ombra=True: modalità solo registro, non inviato).
    Il numero è signal["numero"] (riservato prima dell'invio) o, se manca, uno nuovo."""
    global _ultimo_numero
    try:
        fine = signal.get("candela_fine")
        if fine is None:
            return
        inviato = inviato or datetime.now(ROME_TZ)
        prezzo_invio = signal.get("prezzo_attuale")
        rec = {
            "strategia": name, "ticker": ticker, "direzione": signal["direzione"],
            "entry": float(signal["entry"]), "sl": float(signal["sl"]), "tp": float(signal["tp"]),
            "candela_fine": fine, "inviato": inviato,
            "prezzo_invio": float(prezzo_invio) if prezzo_invio not in (None, "") else None,
            "scadenza": _scadenza(name, fine),
            "esito": None, "uscita": None, "r": None, "chiuso": None,
        }
        if signal.get("ordine") == "limite":
            rec["ordine"] = "limite"
            rec["limite_fine"] = inviato + timedelta(minutes=signal.get("limite_minuti", 60))
        with _lock:
            if ombra:
                rec["ombra"] = True
            else:
                rec["numero"] = signal.get("numero") or riserva_numero()
                if type(signal.get("messaggio")) is int:   # message_id del segnale su Telegram
                    rec["messaggio"] = signal["messaggio"]
                _ultimo_numero = max(_ultimo_numero, rec["numero"])
            _tutti().append(rec)
            _salva()
    except Exception as e:
        logger.error(f"[registro] {name}: segnale non registrato ({type(e).__name__}: {e})")


def registra_chiuso(name: str, ticker: str, entry: float, stop: float, uscita: float, esito: str,
                    entrata: datetime, chiuso: datetime, ombra: bool = True) -> None:
    """Salva una posizione giornaliera (ritracciamento) già conclusa: LONG, nessun target.
    R al netto di spread e commissione notturna per i giorni di calendario in posizione."""
    try:
        rischio = entry - stop
        if rischio <= 0:
            return
        giorni = max((chiuso.date() - entrata.date()).days, 0)
        costo = _spread(name) + FINANZIAMENTO_ANNUO * giorni / 365
        rec = {"strategia": name, "ticker": ticker, "direzione": "LONG",
               "entry": float(entry), "sl": float(stop), "tp": None,
               "candela_fine": entrata, "inviato": entrata, "prezzo_invio": None,
               "scadenza": chiuso, "giornaliero": True,
               "esito": esito, "uscita": float(uscita), "chiuso": chiuso,
               "r": round((uscita - entry) / rischio - costo_in_r(costo, entry, rischio), 3)}
        if ombra:
            rec["ombra"] = True
        with _lock:
            _tutti().append(rec)
            _salva()
    except Exception as e:
        logger.error(f"[registro] {name}: posizione non registrata ({type(e).__name__}: {e})")


def aperti(ora: Optional[datetime] = None) -> List[dict]:
    """Posizioni teoriche ancora aperte: non ancora chiuse dalla valutazione e non scadute.
    (Una posizione che ha appena toccato lo stop può risultare ancora aperta finché la
    valutazione periodica non la chiude: ogni 5 minuti per gli intraday inviati, ogni 30 per
    le altre.)"""
    ora = ora or datetime.now(ROME_TZ)
    with _lock:
        return [dict(r) for r in _tutti() if r.get("esito") is None and r["scadenza"] > ora]


def da_chiudere(ora: Optional[datetime] = None, anticipo: timedelta = timedelta(minutes=10)) -> List[dict]:
    """Posizioni intraday (ORB, VWAP e London Oro) da chiudere entro `anticipo`: inviate su
    Telegram (non solo registro), ancora aperte secondo le regole, ordine limite eseguito,
    chiusura forzata (scadenza) entro `anticipo` e promemoria non ancora mandato."""
    ora = ora or datetime.now(ROME_TZ)
    with _lock:
        return [dict(r) for r in _tutti()
                if r.get("esito") is None and not r.get("promemoria") and intraday_inviato(r)
                and (r.get("ordine") != "limite" or r.get("eseguito") is not None)
                and r["scadenza"] - anticipo <= ora < r["scadenza"]]


def segna_promemoria(recs: List[dict], ora: Optional[datetime] = None) -> None:
    """Segna come già ricordate le posizioni `recs` (copie da da_chiudere): un solo promemoria."""
    ora = ora or datetime.now(ROME_TZ)
    chiavi = {(r["strategia"], r["inviato"]) for r in recs}
    with _lock:
        for r in _tutti():
            if (r["strategia"], r["inviato"]) in chiavi:
                r["promemoria"] = ora
        _salva()


def inviati_tra(dal: datetime, al: datetime) -> List[dict]:
    """Segnali (anche solo registro) inviati tra `dal` (incluso) e `al` (escluso)."""
    with _lock:
        return [dict(r) for r in _tutti() if dal <= r["inviato"] < al]


def _valuta_uno(rec: dict, df: pd.DataFrame, ora: datetime) -> bool:
    """Aggiorna rec se la posizione teorica si è chiusa. True se chiusa ora."""
    d = 1 if rec["direzione"] == "LONG" else -1
    entry, sl, tp = rec["entry"], rec["sl"], rec["tp"]
    rischio = abs(entry - sl)
    if rischio <= 0:
        rec.update(esito="NON VALIDO", chiuso=ora)
        return True
    passo = durata_candela(rec["strategia"])
    inizio = rec["candela_fine"]
    if rec.get("ordine") == "limite":
        esito = _esegui_limite(rec, df, ora, passo, d)
        if esito is not None:
            return esito
        inizio = rec["eseguito"] + passo                 # il target conta dalla candela dopo
        entry = rec["entry"]
        rischio = abs(entry - sl) or rischio
    barre = df[(df.index >= inizio) & (df.index < rec["scadenza"])]
    # solo candele già chiuse
    barre = barre[barre.index + passo <= ora]
    uscita, esito = None, None
    for ts, b in barre.iterrows():
        toccato = esito_candela(b["High"], b["Low"], d, sl, tp)
        if toccato:
            esito, uscita = toccato[0].upper(), toccato[1]
            rec["toccato"] = ts.to_pydatetime()          # inizio della candela
            break
    if esito is None:
        if ora < rec["scadenza"] + passo:
            return False                                 # ancora aperta
        if len(barre) == 0 and rec.get("eseguito") is not None and rec["eseguito"] in df.index:
            barre = df.loc[[rec["eseguito"]]]            # eseguito nell'ultima candela utile
        if len(barre) == 0:
            rec.update(esito="NESSUN DATO", chiuso=ora)
            return True
        uscita, esito = float(barre["Close"].iloc[-1]), "CHIUSURA"
    costo_r = costo_in_r(_spread(rec["strategia"]), entry, rischio)
    rec.update(esito=esito, uscita=float(uscita), chiuso=ora,
               r=round((uscita - entry) * d / rischio - costo_r, 3))
    return True


def _esegui_limite(rec: dict, df: pd.DataFrame, ora: datetime, passo, d: int) -> Optional[bool]:
    """Ordine limite all'ingresso del segnale. None = eseguito (rec["eseguito"], rec["entry"]
    aggiornati): la valutazione prosegue con stop e target. True = chiuso ora (non eseguito
    o stop nella candela dell'esecuzione), False = ancora in attesa."""
    if rec.get("eseguito") is not None:
        return None
    entry, sl, tp = rec["entry"], rec["sl"], rec["tp"]
    finestra = df[(df.index >= rec["inviato"]) & (df.index < rec["limite_fine"])]
    finestra = finestra[finestra.index + passo <= ora]
    for ts, c in finestra.iterrows():
        limite = esegui_limite(c["Open"], c["High"], c["Low"], d, entry, sl, tp)
        if limite is None:
            continue
        stato_ordine, px, stop_subito = limite
        if stato_ordine == "mancato":                    # target raggiunto senza di te
            rec.update(esito="NON ESEGUITO", chiuso=ora)
            return True
        px = float(px)                                   # apertura oltre il limite: meglio
        rec.update(eseguito=ts.to_pydatetime(), entry=px)
        if stop_subito:                                  # stop nella candela dell'esecuzione
            rischio = abs(px - sl)
            costo_r = costo_in_r(_spread(rec["strategia"]), px, rischio) if rischio else 0.0
            rec.update(esito="STOP", uscita=float(sl), chiuso=ora, toccato=ts.to_pydatetime(),
                       r=round((sl - px) * d / rischio - costo_r, 3) if rischio else None)
            return True
        return None
    if ora >= rec["limite_fine"] + passo:                # ordine scaduto
        rec.update(esito="NON ESEGUITO", chiuso=ora)
        return True
    return False


def valuta(scarica: Callable[[str, str, str], Optional[pd.DataFrame]],
           ora: Optional[datetime] = None,
           filtro: Optional[Callable[[dict], bool]] = None) -> List[dict]:
    """Chiude le posizioni teoriche concluse (solo quelle per cui filtro(rec) è vero, se dato).
    `scarica(ticker, period, interval)` deve restituire candele con indice in ora italiana
    (es. strategies.get_data)."""
    ora = ora or datetime.now(ROME_TZ)
    chiusi, cache = [], {}
    with _lock:
        aperti = [r for r in _tutti() if r.get("esito") is None and r["candela_fine"] < ora
                  and (filtro is None or filtro(r))]
        for rec in aperti:
            iv = _candele(rec["strategia"])
            chiave = (rec["ticker"], iv)
            if chiave not in cache:
                cache[chiave] = scarica(rec["ticker"], "60d" if iv == "15m" else "3mo", iv)
            df = cache[chiave]
            if df is None:
                continue
            try:
                if _valuta_uno(rec, df, ora):
                    chiusi.append(rec)
            except Exception as e:
                logger.error(f"[registro] valutazione fallita: {type(e).__name__}: {e}")
        if chiusi:
            _salva()
    return chiusi


ESITI_DA_AVVISARE = ("STOP", "TARGET", "NON ESEGUITO", "CHIUSURA")
AVVISO_ENTRO = timedelta(hours=12)


def da_avvisare(chiusi: List[dict], ora: Optional[datetime] = None) -> List[dict]:
    """Tra le posizioni appena chiuse da valuta(), quelle da comunicare su Telegram:
    segnali inviati (non solo registro, non ritracciamento), chiusi da stop, target,
    ordine limite non eseguito o chiusura forzata. La chiusura forzata intraday è esclusa
    se è già partito il promemoria di chiusura. Niente avvisi vecchi (bot fermo a lungo)."""
    ora = ora or datetime.now(ROME_TZ)
    scelti = []
    for r in chiusi:
        if r.get("ombra") or r.get("giornaliero") or r.get("esito") not in ESITI_DA_AVVISARE:
            continue
        if r["esito"] == "CHIUSURA" and r.get("promemoria"):
            continue
        quando = r.get("toccato") or r.get("chiuso") or ora
        if ora - quando > AVVISO_ENTRO:
            continue
        scelti.append(dict(r))
    return scelti


def _statistiche(recs: List[dict]) -> dict:
    chiusi = [r for r in recs if r.get("r") is not None]
    vinti = [r["r"] for r in chiusi if r["r"] > 0]
    persi = [r["r"] for r in chiusi if r["r"] <= 0]
    pf = (sum(vinti) / abs(sum(persi))) if persi and sum(persi) != 0 else (float("inf") if vinti else None)
    slip = []
    for r in recs:
        if r.get("prezzo_invio") is not None and abs(r["entry"] - r["sl"]) > 0:
            d = 1 if r["direzione"] == "LONG" else -1
            slip.append((r["prezzo_invio"] - r["entry"]) * d / abs(r["entry"] - r["sl"]) * 100)
    ritardi = [(r["inviato"] - r["candela_fine"]).total_seconds() / 60 for r in recs
               if not r.get("giornaliero")]
    ombra = bool(recs) and all(r.get("ombra") for r in recs)
    return {"n": len(recs), "chiusi": len(chiusi), "aperti": sum(1 for r in recs if r.get("esito") is None),
            "non_eseguiti": sum(1 for r in recs if r.get("esito") == "NON ESEGUITO"),
            "vinti": len(vinti), "persi": len(persi), "r_tot": sum(vinti) + sum(persi), "pf": pf,
            "slip": sum(slip) / len(slip) if slip else None,
            "ritardo": sum(ritardi) / len(ritardi) if ritardi else None, "ombra": ombra}


def _in_dollari(r_tot: float, rischio: float) -> str:
    """" ≈ +160,00 $": R in dollari con la quantità del blocco 📦 (1 R = RISCHIO_DOLLARI)."""
    return f" ≈ {dollari(r_tot * rischio)}" if rischio > 0 else ""


def _riga(nome: str, s: dict, chiave: Optional[str] = None, rischio: float = 0.0) -> str:
    if s["n"] == 0:
        return ""
    if s.get("ombra"):
        nome += " 👻 <i>solo registro</i>"
    pf = "—" if s["pf"] is None else ("∞" if s["pf"] == float("inf") else numero(s['pf']))
    riga = (f"<b>{nome}</b>: {s['n']} segnali | ✅ {s['vinti']} ❌ {s['persi']}"
            + (f" ⏳ {s['aperti']}" if s["aperti"] else "")
            + (f" ⏭ {s['non_eseguiti']} non eseguiti" if s.get("non_eseguiti") else "")
            + f" | {erre(s['r_tot'])}"
            + ("" if s.get("ombra") else _in_dollari(s["r_tot"], rischio))
            + f" | PF {pf}")
    if chiave in R_STORICO and s["chiusi"]:          # riferimento: la prova su molti anni
        r_st, _, periodo, _ = R_STORICO[chiave]
        riga += f" | atteso {erre(r_st * s['chiusi'])} ({periodo})"
        if chiave in R_ATTESO:
            riga += f" · recente {erre(R_ATTESO[chiave][0] * s['chiusi'])}"
    elif chiave in R_ATTESO and s["chiusi"]:
        r_trade, n_bt = R_ATTESO[chiave]
        riga += f" | backtest {erre(r_trade * s['chiusi'])}"
        if n_bt < 30:
            riga += f" (su soli {n_bt} trade)"
    extra = []
    if s["slip"] is not None:
        extra.append(f"slittamento medio {s['slip']:.0f}% del rischio")
    if s["ritardo"] is not None:
        extra.append(f"inviato in media {s['ritardo']:.0f} min dopo la candela")
    return riga + ("\n   " + " · ".join(extra) if extra else "")


def riepilogo(giorni: int = 7, ora: Optional[datetime] = None, rischio: float = 0.0) -> str:
    """Testo HTML del resoconto: ultimi `giorni` giorni e totale da inizio registro.
    rischio: RISCHIO_DOLLARI; se c'è, accanto agli R dei segnali inviati quanto valgono in
    dollari con la quantità del blocco 📦, e il totale dei segnali inviati del periodo."""
    ora = ora or datetime.now(ROME_TZ)
    with _lock:
        tutti = list(_tutti())
    dal = ora - timedelta(days=giorni)
    settimana = [r for r in tutti if r["inviato"] >= dal]
    righe = [f"📒 <b>Resoconto segnali — ultimi {giorni} giorni</b>", "━━━━━━━━━━━━━━━━━━━━"]
    corpo = [_riga(NOMI.get(k, k), _statistiche([r for r in settimana if r["strategia"] == k]), k, rischio)
             for k in NOMI]
    corpo = [c for c in corpo if c]
    righe += corpo or ["Nessun segnale questa settimana."]
    inviati = [r["r"] for r in settimana if not r.get("ombra") and r.get("r") is not None]
    if inviati and rischio > 0:
        righe += ["", f"💵 <b>Segnali inviati</b>: {erre(sum(inviati))}{_in_dollari(sum(inviati), rischio)}"
                  f" con {numero(rischio, 0)} $ di rischio per segnale"]
    if tutti:
        inizio = min(r["inviato"] for r in tutti)
        righe += ["", f"📊 <b>Totale dal {inizio:%d/%m/%Y}</b>"]
        tot = [_riga(NOMI.get(k, k), _statistiche([r for r in tutti if r["strategia"] == k]), k, rischio)
               for k in NOMI]
        righe += [c for c in tot if c]
    righe += ["━━━━━━━━━━━━━━━━━━━━",
              "ℹ️ Esiti TEORICI con le regole del backtest (stop, target o chiusura forzata), "
              "in R al netto dello spread. «backtest» = quanto avrebbe reso in media lo stesso numero "
              "di trade nel backtest: se il risultato reale resta molto sotto per settimane, la strategia "
              "non si comporta come previsto. Con meno di ~30 segnali per strategia non trarre conclusioni."
              + (" I dollari sono R × il rischio per segnale (quantità del blocco 📦), con gli stessi "
                 "costi degli R; solo per i segnali inviati."
                 if rischio > 0 else "")]
    return "\n".join(righe)
