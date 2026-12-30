"""
AVVISI SU TELEGRAM — problemi che il bot non può risolvere da solo

 - dati Yahoo assenti (download falliti di fila) o fermi (l'ultima candela non avanza
   a mercato aperto), con un messaggio anche quando tornano a posto;
 - ritardo dei dati Yahoo (misurato ogni 30 minuti, riportato nel resoconto del sabato);
 - calendario notizie in scadenza (news_filter.py);
 - date degli utili diverse da quelle di Yahoo (controllo del lunedì).

main.py crea un solo oggetto Avvisi e gli passa come mandare i messaggi e salvare lo stato.
Gli avvisi già inviati sono salvati nel file di stato (`memoria`), così un riavvio o un
deploy non li rimanda.
"""

import logging
from datetime import datetime, timedelta

import pytz

from news_filter import confronta_utili, fine_calendario, mercato_aperto, minuti_di_mercato
from strategies import SALUTE_DATI, misura_ritardo, ticker_di

logger = logging.getLogger(__name__)

ROME_TZ = pytz.timezone("Europe/Rome")

# Dati assenti: avviso dopo DATI_FALLITI_DI_FILA download falliti e DATI_SILENZIO_MIN minuti
# senza un download riuscito.
DATI_FALLITI_DI_FILA = 3
DATI_SILENZIO_MIN = 45
# Dati fermi: Yahoo risponde ma l'ultima candela non avanza. Avviso se, dalla chiusura
# dell'ultima candela ricevuta, il mercato è rimasto aperto per più di DATI_FERMI_MIN minuti.
DATI_FERMI_MIN = 120
GIORNI_AVVISO_CALENDARIO = 60


def tipo_mercato(ticker):
    """'future' per i future CME (oro: GC=F), 'usa' per indici e azioni USA."""
    return "future" if ticker.endswith("=F") else "usa"


def _descrivi_ora(t):
    oggi = datetime.now(ROME_TZ).date()
    giorni = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]
    t = t.astimezone(ROME_TZ)
    quando = "oggi" if t.date() == oggi else f"{giorni[t.weekday()]} {t:%d/%m}"
    return f"{quando} alle {t:%H:%M}"


def data_utili_yahoo(ticker):
    """Prossima data dei risultati trimestrali secondo Yahoo (None se non la dà)."""
    import yfinance as yf
    date_utili = (yf.Ticker(ticker).calendar or {}).get("Earnings Date") or []
    return min(date_utili) if date_utili else None


class Avvisi:
    """memoria: dizionario "avvisi" del file di stato.
    invia(testo) -> bool: manda un messaggio Telegram. salva(): salva lo stato.
    tickers_in_uso() -> strumenti delle strategie non spente (misura del ritardo).
    titoli_con_utili() -> {ticker: [strategie]} da confrontare con le date di Yahoo.
    ritardi: modulo ritardi.py (None se non disponibile)."""

    def __init__(self, memoria, invia, salva, tickers_in_uso, titoli_con_utili, ritardi=None):
        self.memoria = memoria
        self.invia = invia
        self.salva = salva
        self.tickers_in_uso = tickers_in_uso
        self.titoli_con_utili = titoli_con_utili
        self.ritardi = ritardi
        self.ticker_in_errore = set(memoria.get("dati_assenti") or [])
        self.ticker_fermi = set(memoria.get("dati_fermi") or [])

    def problemi_dati(self):
        """Righe per il buongiorno: dati assenti o fermi non ancora rientrati."""
        righe = [f"🚨 Dati Yahoo non disponibili: <code>{t}</code>" for t in sorted(self.ticker_in_errore)]
        righe += [f"⏸ Dati fermi: <code>{t}</code>" for t in sorted(self.ticker_fermi)]
        return righe

    def _ricorda_avvisi_dati(self):
        self.memoria["dati_fermi"] = sorted(self.ticker_fermi)
        self.memoria["dati_assenti"] = sorted(self.ticker_in_errore)
        self.salva()

    # ── Dati Yahoo assenti o fermi ────────────────────────────────────────────
    def job_salute_dati(self):
        """Avvisa se un ticker non scarica dati da un po', o se i dati sono fermi a mercato
        aperto (e quando tornano a posto)."""
        now = datetime.now(ROME_TZ)
        for ticker, s in list(SALUTE_DATI.items()):      # ticker = "GC=F · 15m" (strumento · intervallo)
            # ── dati fermi: solo se il ticker è stato scaricato di recente (strategia attiva)
            ultima = s.get("ultima_candela")
            recente = s.get("ultimo_ok") is not None and now - s["ultimo_ok"] < timedelta(minutes=45)
            if ultima is not None and recente:
                aperto_min = minuti_di_mercato(tipo_mercato(ticker_di(ticker)), ultima, now)
                ore = (now - ultima).total_seconds() / 3600
                if aperto_min > DATI_FERMI_MIN and ticker not in self.ticker_fermi:
                    self.ticker_fermi.add(ticker)
                    self._ricorda_avvisi_dati()
                    self.invia(f"⏸ <b>Dati fermi</b> per <code>{ticker}</code>: ultima candela chiusa "
                               f"{_descrivi_ora(ultima)} ({ore:.0f} ore fa), anche se il mercato dovrebbe "
                               f"essere aperto.\nYahoo risponde ma non aggiorna: le strategie su questo "
                               f"strumento non possono dare segnali. Può essere un orario festivo che il bot "
                               f"non conosce o un problema di Yahoo.")
                elif aperto_min <= DATI_FERMI_MIN and ticker in self.ticker_fermi:
                    self.ticker_fermi.discard(ticker)
                    self._ricorda_avvisi_dati()
                    self.invia(f"✅ Dati di nuovo aggiornati per <code>{ticker}</code>")
            # ── download falliti
            fermo = s["fallimenti"] >= DATI_FALLITI_DI_FILA and (
                s["ultimo_ok"] is None or now - s["ultimo_ok"] > timedelta(minutes=DATI_SILENZIO_MIN))
            if fermo and ticker not in self.ticker_in_errore:
                self.ticker_in_errore.add(ticker)
                self._ricorda_avvisi_dati()
                quando = f"dalle {s['ultimo_ok']:%H:%M}" if s["ultimo_ok"] else "dall'avvio"
                self.invia(f"🚨 <b>Dati Yahoo non disponibili</b> per <code>{ticker}</code> {quando} "
                           f"({s['fallimenti']} tentativi falliti).\nUltimo errore: <code>{s['errore']}</code>\n"
                           f"Le strategie su questo strumento non possono dare segnali.")
            elif s["fallimenti"] == 0 and ticker in self.ticker_in_errore:
                self.ticker_in_errore.discard(ticker)
                self._ricorda_avvisi_dati()
                self.invia(f"✅ Dati Yahoo di nuovo disponibili per <code>{ticker}</code>")

    # ── Ritardo dei dati Yahoo (misurato, nel resoconto del sabato) ───────────
    def job_misura_ritardo(self):
        """Ogni 30 minuti: per ogni strumento a mercato aperto (da almeno 20 minuti, per non
        misurare la riapertura) registra il ritardo dell'ultima candela da 1 minuto."""
        if self.ritardi is None:
            return
        now = datetime.now(ROME_TZ)
        for ticker in self.tickers_in_uso():
            tipo = tipo_mercato(ticker)
            if not (mercato_aperto(tipo, now) and mercato_aperto(tipo, now - timedelta(minutes=20))):
                continue
            try:
                minuti = misura_ritardo(ticker, now)
                if minuti is not None:
                    self.ritardi.aggiungi(ticker, minuti, now)
                    logger.info(f"[ritardo] {ticker}: {minuti:.1f} min")
            except Exception as e:
                logger.warning(f"[ritardo] {ticker}: {type(e).__name__}: {e}")

    # ── Calendario notizie in scadenza ────────────────────────────────────────
    def job_calendario(self):
        """Avvisa (al massimo una volta a settimana) quando il calendario notizie sta finendo."""
        try:
            fine = fine_calendario()
            if fine is None:
                return
            oggi = datetime.now(ROME_TZ).date()
            giorni = (fine - oggi).days
            if giorni > GIORNI_AVVISO_CALENDARIO:
                return
            ultimo = self.memoria.get("calendario")
            if ultimo is not None and (oggi - ultimo).days < 7:
                return
            testo = (f"📅 <b>Calendario notizie in scadenza</b>: copre fino al {fine:%d/%m/%Y} "
                     + (f"(tra {giorni} giorni)." if giorni >= 0 else f"(scaduto da {-giorni} giorni!)."))
            testo += ("\nAggiungi NFP, CPI, FOMC e chiusure di Wall Street in <code>news_filter.py</code>: "
                      "dopo quella data il filtro non blocca più le notizie.")
            if self.invia(testo):
                self.memoria["calendario"] = oggi
                self.salva()
        except Exception as e:
            logger.error(f"[calendario] Errore: {type(e).__name__}: {e}")

    # ── Date degli utili confrontate con Yahoo ────────────────────────────────
    def job_utili(self):
        """Ogni lunedì: confronta le date degli utili in news_filter.UTILI con Yahoo, per i
        titoli delle strategie non spente. Avvisa una volta per ogni differenza (di nuovo
        solo se cambia)."""
        oggi = datetime.now(ROME_TZ).date()
        gia = self.memoria.setdefault("utili", {})
        for ticker, nomi in sorted(self.titoli_con_utili().items()):
            try:
                testo = confronta_utili(ticker, data_utili_yahoo(ticker), nomi, oggi)
            except Exception as e:
                logger.warning(f"[utili] {ticker}: {type(e).__name__}: {e}")
                continue
            if testo is None:
                gia.pop(ticker, None)
            elif gia.get(ticker) != testo and self.invia(testo):
                gia[ticker] = testo
            logger.info(f"[utili] {ticker}: " + ("ok" if testo is None else "date diverse da Yahoo"))
        self.salva()
