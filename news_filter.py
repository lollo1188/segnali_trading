"""
FILTRO ANTI-NEWS — versione 2

Blocca i controlli dei segnali nelle finestre ad alto rischio. Non usa API esterne:
si basa su un calendario che aggiorni a mano (sezione "CALENDARIO" qui sotto).

Cosa è cambiato rispetto alla versione 1:
 - Le finestre sono definite in ORA DI NEW YORK e convertite in ora italiana per
   ogni data: restano corrette anche nelle settimane con ora legale USA/Europa sfasata.
 - Le regole valgono per strategia: le strategie swing (Kumo) non sono toccate dalla
   finestra giornaliera, solo dagli eventi ad alto impatto.
 - Eventi (NFP, CPI, FOMC), festività, mezze sedute e utili sono date esplicite,
   non finestre fisse ogni mercoledì/venerdì/giorno.
 - Rimossa la regola "ogni mercoledì" (petrolio, strategia non più attiva), "ogni
   venerdì" e "lunedì fino alle 10:00" (bloccava London Sweep ogni lunedì).
 - prossimo_sblocco(): dice quando finisce il blocco, così il bot può RIPETERE il
   controllo saltato invece di perdere la candela.

⚠️ Il calendario va aggiornato a mano. Controlla le date su fonti ufficiali:
   BLS (bls.gov/schedule), Federal Reserve (federalreserve.gov), NYSE (nyse.com)
   e i comunicati delle società per gli utili.
"""

from datetime import datetime, date, time, timedelta
from typing import Optional, List, Tuple
import pytz

from strategie_config import APERTURA_USA_ET, CHIUSURA_USA_ET, CHIUSURA_INTRADAY_ET

ROME_TZ = pytz.timezone("Europe/Rome")
ET_TZ = pytz.timezone("America/New_York")

# ── Gruppi di strategie (nomi usati in main.py) ───────────────────────────────
STRATEGIE_SWING = {"kumo_gold_4h", "kumo_nasdaq"}
STRATEGIE_USA = {"orb_sp500", "orb_ant", "orb_cat", "orb_avgo", "kumo_nasdaq"}
STRATEGIE_ORO = {"vwap_gold", "london_sweep", "kumo_gold_4h"}

# ── Regola giornaliera ────────────────────────────────────────────────────────
# Molti dati USA escono alle 08:30 ET (14:30 italiane con orari allineati):
# jobless claims, PPI, vendite al dettaglio, PIL... Finestra stretta ogni giorno
# feriale, solo per le strategie intraday.
FINESTRA_DATI_ET = (time(8, 25), time(8, 50))

# ═════════════════════════════════════════════════════════════════════════════
# CALENDARIO — da aggiornare a mano
# ═════════════════════════════════════════════════════════════════════════════

# Eventi ad alto impatto: (data ET, inizio ET, fine ET, descrizione)
# Valgono per TUTTE le strategie (anche le swing).
# 08:30 ET: NFP e CPI. 14:00 ET: decisione FOMC (conferenza stampa 14:30 ET).
EVENTI_ALTO_IMPATTO = [
    # Fonti: BLS (Employment Situation e CPI 2027), Federal Reserve (calendario FOMC
    # rivisto il 12/11/2026: niente riunione di ottobre con decisione, quella di
    # dicembre anticipata al 16-17 novembre). Le date FOMC sono provvisorie finché
    # non vengono confermate alla riunione precedente.
    # Il 26-27/10/2027 la Fed si riunisce solo per discutere la strategia: nessuna decisione, nessun blocco.
    (date(2026, 12, 4),    time(8, 20),  time(9, 45),  "NFP novembre (08:30 ET)"),
    (date(2026, 12, 9),    time(13, 50), time(15, 15), "FOMC dicembre (decisione 14:00 ET)"),
    (date(2026, 12, 10),   time(8, 20),  time(9, 45),  "CPI novembre (08:30 ET)"),
    (date(2027, 1, 8),     time(8, 20),  time(9, 45),  "NFP dicembre (08:30 ET)"),
    (date(2027, 1, 13),    time(8, 20),  time(9, 45),  "CPI dicembre (08:30 ET)"),
    (date(2027, 1, 27),    time(13, 50), time(15, 15), "FOMC gennaio (decisione 14:00 ET)"),
    (date(2027, 2, 5),     time(8, 20),  time(9, 45),  "NFP gennaio (08:30 ET)"),
    (date(2027, 2, 11),    time(8, 20),  time(9, 45),  "CPI gennaio (08:30 ET)"),
    (date(2027, 3, 5),     time(8, 20),  time(9, 45),  "NFP febbraio (08:30 ET)"),
    (date(2027, 3, 10),    time(8, 20),  time(9, 45),  "CPI febbraio (08:30 ET)"),
    (date(2027, 3, 17),    time(13, 50), time(15, 15), "FOMC marzo (decisione 14:00 ET)"),
    (date(2027, 4, 2),     time(8, 20),  time(9, 45),  "NFP marzo (08:30 ET)"),
    (date(2027, 4, 13),    time(8, 20),  time(9, 45),  "CPI marzo (08:30 ET)"),
    (date(2027, 4, 28),    time(13, 50), time(15, 15), "FOMC aprile (decisione 14:00 ET)"),
    (date(2027, 5, 7),     time(8, 20),  time(9, 45),  "NFP aprile (08:30 ET)"),
    (date(2027, 5, 12),    time(8, 20),  time(9, 45),  "CPI aprile (08:30 ET)"),
    (date(2027, 6, 4),     time(8, 20),  time(9, 45),  "NFP maggio (08:30 ET)"),
    (date(2027, 6, 9),     time(13, 50), time(15, 15), "FOMC giugno (decisione 14:00 ET)"),
    (date(2027, 6, 10),    time(8, 20),  time(9, 45),  "CPI maggio (08:30 ET)"),
    (date(2027, 7, 2),     time(8, 20),  time(9, 45),  "NFP giugno (08:30 ET)"),
    (date(2027, 7, 14),    time(8, 20),  time(9, 45),  "CPI giugno (08:30 ET)"),
    (date(2027, 7, 28),    time(13, 50), time(15, 15), "FOMC luglio (decisione 14:00 ET)"),
    (date(2027, 8, 6),     time(8, 20),  time(9, 45),  "NFP luglio (08:30 ET)"),
    (date(2027, 8, 11),    time(8, 20),  time(9, 45),  "CPI luglio (08:30 ET)"),
    (date(2027, 9, 3),     time(8, 20),  time(9, 45),  "NFP agosto (08:30 ET)"),
    (date(2027, 9, 14),    time(8, 20),  time(9, 45),  "CPI agosto (08:30 ET)"),
    (date(2027, 9, 15),    time(13, 50), time(15, 15), "FOMC settembre (decisione 14:00 ET)"),
    (date(2027, 10, 8),    time(8, 20),  time(9, 45),  "NFP settembre (08:30 ET)"),
    (date(2027, 10, 14),   time(8, 20),  time(9, 45),  "CPI settembre (08:30 ET)"),
    (date(2027, 11, 5),    time(8, 20),  time(9, 45),  "NFP ottobre (08:30 ET)"),
    (date(2027, 11, 10),   time(8, 20),  time(9, 45),  "CPI ottobre (08:30 ET)"),
    (date(2027, 11, 17),   time(13, 50), time(15, 15), "FOMC novembre (decisione 14:00 ET)"),
    (date(2027, 12, 3),    time(8, 20),  time(9, 45),  "NFP novembre (08:30 ET)"),
    (date(2027, 12, 10),   time(8, 20),  time(9, 45),  "CPI novembre (08:30 ET)"),
    # TODO: aggiungi il calendario 2028 quando BLS e Fed lo pubblicano.
]

# Giorni in cui Wall Street è chiusa (fonte: NYSE). Blocca le strategie USA.
GIORNI_USA_CHIUSI = {
    date(2026, 11, 26),   # Thanksgiving
    date(2026, 12, 25),   # Natale
    date(2027, 1, 1),     # Capodanno
    date(2027, 1, 18),    # Martin Luther King Jr. Day
    date(2027, 2, 15),    # Presidents' Day
    date(2027, 3, 26),    # Venerdì Santo
    date(2027, 5, 31),    # Memorial Day
    date(2027, 6, 18),    # Juneteenth (il 19 è sabato)
    date(2027, 7, 5),     # Independence Day (il 4 è domenica)
    date(2027, 9, 6),     # Labor Day
    date(2027, 11, 25),   # Thanksgiving
    date(2027, 12, 24),   # Natale (il 25 è sabato)
    # Il 31/12/2027 la borsa è aperta (Capodanno 2028 cade di sabato e non si recupera).
}

# Mezze sedute: giorno -> ora di chiusura ET. Dopo quell'ora il bot non cerca segnali.
MEZZE_SEDUTE_USA = {
    date(2026, 11, 27): time(13, 0),   # giorno dopo Thanksgiving
    date(2026, 12, 24): time(13, 0),   # vigilia di Natale
    date(2027, 11, 26): time(13, 0),   # giorno dopo Thanksgiving (unica mezza seduta 2027)
}

def chiusura_intraday_et(giorno: date) -> time:
    """Ora (New York) entro cui chiudere le intraday USA il giorno `giorno`: 15 minuti prima
    della chiusura della borsa, cioè 15:45, o 12:45 nelle mezze sedute (chiusura alle 13:00)."""
    mezza = MEZZE_SEDUTE_USA.get(giorno)
    if mezza is None:
        return CHIUSURA_INTRADAY_ET
    return (datetime.combine(giorno, mezza) - timedelta(minutes=15)).time()


# Giorni in cui il mercato dell'oro è sostanzialmente chiuso. APPROSSIMAZIONE: verifica
# gli orari del tuo CFD su Revolut.
GIORNI_ORO_CHIUSI = {
    date(2026, 12, 25),
    date(2027, 1, 1),
}

# Utili trimestrali: strategia -> giorni da saltare (giorno della REAZIONE del titolo).
# Per risultati dopo la chiusura USA, inserisci il giorno SUCCESSIVO.
# Fonti: calendario di Revolut (dati EDI) e, ogni lunedì, il controllo automatico con
# Yahoo (main.job_utili), che avvisa su Telegram se le date non coincidono.
UTILI = {
    # Broadcom: risultati dopo la chiusura -> reazione il giorno dopo.
    #   mercoledì 9/12/2026 -> giovedì 10/12; mercoledì 3/3/2027 (Revolut/EDI, 10/12/2026) -> giovedì 4/3
    "orb_avgo": [date(2026, 12, 10), date(2027, 3, 4)],
    # Caterpillar: risultati prima dell'apertura USA -> reazione lo stesso giorno.
    #   Revolut/EDI: giovedì 28/1/2027; Yahoo (10/12/2026): martedì 2/2/2027. Data non ancora
    #   confermata da Caterpillar: bloccati entrambi. Togli quella sbagliata quando è ufficiale
    #   (investors.caterpillar.com).
    "orb_cat": [date(2027, 1, 28), date(2027, 2, 2)],
    # Anthropic PBC: conference call sui risultati il 1/6/2027 (data segnalata dall'utente il
    # 6/12/2026, non trovata in fonti ufficiali). Orario non noto: bloccati il 1/6 (risultati
    # prima dell'apertura) e il 2/6 (risultati dopo la chiusura). Confermare quando possibile.
    "orb_ant": [date(2027, 6, 1), date(2027, 6, 2)],
    # Ritracciamento giornaliero: si guarda il giorno in cui si ENTRA (apertura del giorno dopo il segnale).
    "pullback_avgo": [date(2026, 12, 10), date(2027, 3, 4)],
    "pullback_sp500": [],
}

# ═════════════════════════════════════════════════════════════════════════════
# LOGICA
# ═════════════════════════════════════════════════════════════════════════════

Finestra = Tuple[datetime, datetime, str]


def _et(d: date, t: time) -> datetime:
    """Data + ora di New York -> datetime con fuso italiano."""
    return ET_TZ.localize(datetime.combine(d, t)).astimezone(ROME_TZ)


def _finestre_del_giorno(strategia: Optional[str], d: date) -> List[Finestra]:
    """Finestre di blocco relative al giorno d (data di New York)."""
    f: List[Finestra] = []

    # 1) Finestra dati 08:30 ET — solo giorni feriali e solo strategie intraday
    if d.weekday() < 5 and strategia not in STRATEGIE_SWING:
        f.append((_et(d, FINESTRA_DATI_ET[0]), _et(d, FINESTRA_DATI_ET[1]), "dati USA 08:30 ET"))

    # 2) Eventi ad alto impatto — tutte le strategie
    for (dd, t1, t2, desc) in EVENTI_ALTO_IMPATTO:
        if dd == d:
            f.append((_et(d, t1), _et(d, t2), desc))

    # 3) Festività e mezze sedute USA
    if strategia in STRATEGIE_USA:
        if d in GIORNI_USA_CHIUSI:
            f.append((_et(d, time(0, 0)), _et(d, time(23, 59)), "Wall Street chiusa"))
        if d in MEZZE_SEDUTE_USA:
            f.append((_et(d, MEZZE_SEDUTE_USA[d]), _et(d, time(23, 59)), "mezza seduta: mercato USA chiuso"))

    # 4) Oro: giorni di mercato chiuso
    if strategia in STRATEGIE_ORO and d in GIORNI_ORO_CHIUSI:
        f.append((_et(d, time(0, 0)), _et(d, time(23, 59)), "mercato oro chiuso"))

    # 5) Utili del singolo titolo
    if strategia in UTILI and d in UTILI[strategia]:
        f.append((_et(d, time(0, 0)), _et(d, time(23, 59)), "giorno dei risultati trimestrali"))

    return f


def _blocchi_attivi(strategia: Optional[str], ora: Optional[datetime] = None) -> List[Finestra]:
    now = ora or datetime.now(ROME_TZ)
    attivi: List[Finestra] = []
    # La data di New York può differire da quella italiana: controlla i 3 giorni attorno
    for delta in (-1, 0, 1):
        d = now.date() + timedelta(days=delta)
        for (inizio, fine, motivo) in _finestre_del_giorno(strategia, d):
            if inizio <= now < fine:
                attivi.append((inizio, fine, motivo))
    return attivi


def is_news_window(strategia: Optional[str] = None, ora: Optional[datetime] = None) -> bool:
    """True se in questo momento la strategia deve saltare il controllo.
    Senza argomento si comporta come strategia intraday generica (solo finestre
    giornaliere ed eventi ad alto impatto)."""
    return len(_blocchi_attivi(strategia, ora)) > 0


def motivo_blocco(strategia: Optional[str] = None, ora: Optional[datetime] = None) -> Optional[str]:
    """Descrizione del blocco attivo (per i log), o None."""
    attivi = _blocchi_attivi(strategia, ora)
    return ", ".join(sorted({m for (_, _, m) in attivi})) if attivi else None


def prossimo_sblocco(strategia: Optional[str] = None, ora: Optional[datetime] = None) -> Optional[datetime]:
    """Quando finisce il blocco attivo (None se non c'è blocco).
    Se blocchi consecutivi si sovrappongono, restituisce la fine dell'ultimo."""
    now = ora or datetime.now(ROME_TZ)
    attivi = _blocchi_attivi(strategia, now)
    if not attivi:
        return None
    fine = max(f for (_, f, _) in attivi)
    for _ in range(5):                       # estendi se subito dopo ne inizia un altro
        successivi = _blocchi_attivi(strategia, fine)
        if not successivi:
            break
        nuova = max(f for (_, f, _) in successivi)
        if nuova <= fine:
            break
        fine = nuova
    return fine


# ── Funzioni per le strategie giornaliere (ritracciamento) ────────────────────
def prossimo_giorno_usa(d: date) -> date:
    """Primo giorno di borsa USA dopo d (salta weekend e chiusure in GIORNI_USA_CHIUSI)."""
    x = d + timedelta(days=1)
    while x.weekday() >= 5 or x in GIORNI_USA_CHIUSI:
        x += timedelta(days=1)
    return x


def utili_il(strategia: str, d: date) -> bool:
    """True se d è un giorno di risultati trimestrali per quella strategia."""
    return d in UTILI.get(strategia, [])


def eventi_del_giorno(d: date) -> List[str]:
    """Eventi ad alto impatto (NFP, CPI, FOMC...) in calendario per il giorno d (data USA)."""
    return [desc for (dd, _, _, desc) in EVENTI_ALTO_IMPATTO if dd == d]


def agenda_del_giorno(d: date, strategie=None, nomi=None) -> List[str]:
    """Righe per il messaggio del buongiorno: cosa succede il giorno d (data italiana),
    con gli orari in ora italiana. `strategie`: strategie attive (per gli utili),
    `nomi`: nome da mostrare per ogni strategia."""
    nomi = nomi or {}
    righe: List[str] = []
    for (dd, t1, t2, desc) in EVENTI_ALTO_IMPATTO:
        if dd == d:
            righe.append(f"⚠️ {desc}: strategie bloccate {_et(d, t1):%H:%M}–{_et(d, t2):%H:%M}")
    if d.weekday() < 5:
        if d in GIORNI_USA_CHIUSI:
            righe.append("🇺🇸 Wall Street chiusa (festività): niente strategie USA")
        elif d in MEZZE_SEDUTE_USA:
            righe.append(f"🇺🇸 Mezza seduta: Wall Street {_et(d, APERTURA_USA_ET):%H:%M}–"
                         f"{_et(d, MEZZE_SEDUTE_USA[d]):%H:%M}")
        else:
            righe.append(f"🇺🇸 Wall Street {_et(d, APERTURA_USA_ET):%H:%M}–{_et(d, CHIUSURA_USA_ET):%H:%M}")
    if d in GIORNI_ORO_CHIUSI:
        righe.append("🥇 Mercato dell'oro chiuso")
    for s in sorted(strategie or []):
        if d in UTILI.get(s, []):
            righe.append(f"📊 Risultati trimestrali: {nomi.get(s, s)} bloccata oggi")
    return righe


def confronta_utili(ticker: str, data_yahoo: Optional[date], strategie: List[str],
                    oggi: date) -> Optional[str]:
    """Confronta la prossima data degli utili di Yahoo con i giorni bloccati in UTILI per le
    strategie su quel titolo. Yahoo dà il giorno dei risultati: in UTILI c'è il giorno della
    reazione, lo stesso (prima dell'apertura) o il successivo (dopo la chiusura).
    Ritorna il testo dell'avviso, o None se tutto torna (o se Yahoo non ha una data)."""
    if data_yahoo is None or data_yahoo < oggi:
        return None
    reazione = {data_yahoo, prossimo_giorno_usa(data_yahoo)}
    # Solo i giorni futuri dello stesso trimestre (entro 45 giorni dalla data di Yahoo):
    # il giorno di reazione dei risultati appena usciti, o quelli del trimestre dopo, non contano.
    bloccati = sorted({d for s in strategie for d in UTILI.get(s, [])
                       if d > oggi and abs((d - data_yahoo).days) <= 45})
    if any(d in reazione for d in bloccati) and all(d in reazione for d in bloccati):
        return None
    testo = f"📅 <b>Utili {ticker}</b>: Yahoo indica i risultati il {data_yahoo:%d/%m/%Y}"
    if bloccati:
        testo += ", nel calendario del bot " + ("ci sono" if len(bloccati) > 1 else "c'è") + \
            " " + ", ".join(f"{d:%d/%m/%Y}" for d in bloccati) + "."
    else:
        testo += ", ma nel calendario del bot non c'è nessun giorno bloccato."
    testo += ("\nControlla la data sul calendario di Revolut o sul sito della società e aggiorna "
              "<code>UTILI</code> in <code>news_filter.py</code> (giorno di reazione: lo stesso se i "
              "risultati escono prima dell'apertura, il giorno dopo se escono dopo la chiusura). "
              "Yahoo a volte mostra date stimate.")
    return testo


def fine_calendario() -> date:
    """Ultima data coperta dal calendario (eventi ad alto impatto e chiusure USA).
    Dopo questa data il filtro non blocca più NFP, CPI, FOMC e festività."""
    return max(max(d for (d, _, _, _) in EVENTI_ALTO_IMPATTO), max(GIORNI_USA_CHIUSI))


# ── Orari di mercato (per l'avviso "dati fermi") ──────────────────────────────
# Approssimazioni: bastano a capire se Yahoo DOVREBBE dare candele nuove.
#  - "future" (oro e altri future CME, Globex): da domenica 18:00 a venerdì 17:00 di
#    New York, con una pausa ogni giorno 17:00–18:00 ET; chiuso nei GIORNI_ORO_CHIUSI.
#    Nelle festività USA si usa il calendario di Wall Street: chiuso tutto il giorno nei
#    GIORNI_USA_CHIUSI (es. Thanksgiving: Yahoo non ha dati sui future) e fino alla
#    chiusura anticipata nelle MEZZE_SEDUTE_USA (es. il giorno dopo: ultima candela 13:00 ET).
#  - "usa" (indici e azioni): lunedì–venerdì 09:30–16:00 ET, esclusi GIORNI_USA_CHIUSI,
#    e fino alla chiusura anticipata nelle MEZZE_SEDUTE_USA.
def mercato_aperto(tipo: str, t: datetime) -> bool:
    et = t.astimezone(ET_TZ)
    d, ora, wd = et.date(), et.time(), et.weekday()
    if tipo == "future":
        if d in GIORNI_ORO_CHIUSI or d in GIORNI_USA_CHIUSI or wd == 5:
            return False
        if d in MEZZE_SEDUTE_USA and ora >= MEZZE_SEDUTE_USA[d]:
            return False
        if wd == 6:
            return ora >= time(18, 0)
        if wd == 4:
            return ora < time(17, 0)
        return not (time(17, 0) <= ora < time(18, 0))
    if wd >= 5 or d in GIORNI_USA_CHIUSI:
        return False
    chiusura = MEZZE_SEDUTE_USA.get(d, CHIUSURA_USA_ET)
    return APERTURA_USA_ET <= ora < chiusura


def minuti_di_mercato(tipo: str, da: datetime, a: datetime, passo_min: int = 5) -> int:
    """Minuti di mercato aperto tra `da` e `a` (a passi di `passo_min` minuti)."""
    if a <= da:
        return 0
    passo = timedelta(minutes=passo_min)
    n, t = 0, da
    while t < a and n < 100_000:
        if mercato_aperto(tipo, t):
            n += passo_min
        t += passo
    return n
