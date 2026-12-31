"""Funzioni di main.py: avvisi, controllo di salute, rischio totale."""
import urllib.error
import urllib.request
from datetime import datetime, timedelta

import pytest

import avvisi as avm
import news_filter as nf


@pytest.fixture
def inviati(bot, monkeypatch):
    lista = []
    monkeypatch.setitem(bot, "send_testo", lambda t, **k: lista.append(t) or True)
    monkeypatch.setitem(bot, "send_documento", lambda *a: True)
    monkeypatch.setitem(bot, "salva_stato", lambda: None)
    monkeypatch.setitem(bot, "is_news_window", lambda *a, **k: False)
    return lista


def test_errori_di_fila_e_ripristino(bot, inviati):
    def rotta():
        raise RuntimeError("Yahoo ha cambiato formato")
    for _ in range(4):
        bot["run_check"]("orb_cat", rotta, 8)
    bot["run_check"]("orb_cat", lambda: None, 8)
    assert len(inviati) == 2 and "3 controlli di fila" in inviati[0] and "di nuovo funzionante" in inviati[1]


def test_dati_yahoo_assenti(bot, inviati):
    S = avm.SALUTE_DATI
    S.clear()
    S["GC=F"] = {"fallimenti": 5, "ultimo_ok": datetime.now(bot["ROME_TZ"]) - timedelta(hours=2), "errore": "timeout"}
    bot["AV"].job_salute_dati(); bot["AV"].job_salute_dati()
    S["GC=F"]["fallimenti"] = 0
    bot["AV"].job_salute_dati()
    assert len(inviati) == 2 and "non disponibili" in inviati[0] and "di nuovo disponibili" in inviati[1]
    S.clear()                                    # chiave strumento · intervallo
    S["GC=F · 15m"] = {"fallimenti": 3, "ultimo_ok": datetime.now(bot["ROME_TZ"]) - timedelta(hours=2), "errore": "x"}
    bot["AV"].job_salute_dati()
    assert "<code>GC=F · 15m</code>" in inviati[-1] and "non disponibili" in inviati[-1]


def test_calendario_in_scadenza(bot, inviati, monkeypatch):
    oggi = datetime.now(bot["ROME_TZ"]).date()
    bot["AV"].memoria.clear()
    monkeypatch.setattr(avm, "fine_calendario", lambda: oggi + timedelta(days=200))
    bot["AV"].job_calendario()
    assert inviati == []
    monkeypatch.setattr(avm, "fine_calendario", lambda: oggi + timedelta(days=30))
    bot["AV"].job_calendario(); bot["AV"].job_calendario()            # una sola volta a settimana
    assert len(inviati) == 1 and "tra 30 giorni" in inviati[0]


def test_controllo_di_salute(bot, monkeypatch):
    porta = __import__("os").environ["PORT"]

    def codice():
        try:
            return urllib.request.urlopen(f"http://127.0.0.1:{porta}/", timeout=5).status
        except urllib.error.HTTPError as e:
            return e.code
    bot["job_battito"]()
    assert codice() == 200
    bot["ULTIMO_BATTITO"] = datetime.now(bot["ROME_TZ"]) - timedelta(minutes=30)
    assert codice() == 503
    bot["job_battito"]()


def test_rischio_totale(bot, monkeypatch):
    class RegistroFinto:
        @staticmethod
        def aperti():
            return [{"strategia": "orb_sp500", "direzione": "LONG"},
                    {"strategia": "vwap_gold", "direzione": "SHORT"}]
    monkeypatch.setitem(bot, "registro", RegistroFinto)
    monkeypatch.setitem(bot, "posizioni_pb", {"pullback_sp500": {"entry_date": None}})
    testo = bot["blocco_rischio"]("kumo_nasdaq", "LONG")
    assert "ORB S&amp;P500 LONG" in testo and "Ritracciamento S&amp;P500 LONG" in testo
    assert "4 posizioni ≈ 6% di rischio" in testo and "oltre il limite" in testo
    assert "azionario USA: ORB S&amp;P500, Ritracciamento S&amp;P500" in testo   # non l'oro
    # il ritracciamento non conta sé stesso
    assert "Ritracciamento" not in bot["blocco_rischio"]("pullback_sp500", "LONG")


def test_avviso_segnale_opposto_stesso_strumento(bot, monkeypatch):
    """Kumo Oro SHORT aperto e arriva London LONG sull'oro: Revolut non permette le due
    posizioni insieme, il messaggio dice di tenere la prima. Stessa direzione o strumento
    diverso: nessun avviso."""
    class RegistroFinto:
        @staticmethod
        def aperti():
            return [{"strategia": "kumo_gold_4h", "direzione": "SHORT"}]
    monkeypatch.setitem(bot, "registro", RegistroFinto)
    monkeypatch.setitem(bot, "posizioni_pb", {})
    testo = bot["blocco_rischio"]("london_sweep", "LONG")
    assert testo.startswith("⛔ <b>Segnale opposto</b> a Kumo Oro SHORT, ancora aperto sullo stesso strumento")
    assert "tienilo e salta questo" in testo and "📂 <b>Già aperti (teorici):</b> Kumo Oro SHORT" in testo
    assert "Segnale opposto" not in bot["blocco_rischio"]("vwap_gold", "SHORT")
    assert "Segnale opposto" not in bot["blocco_rischio"]("orb_sp500", "LONG")
    # il ritracciamento (sempre LONG) conta come posizione aperta sul suo strumento
    monkeypatch.setitem(bot, "registro", None)
    monkeypatch.setitem(bot, "posizioni_pb", {"pullback_sp500": {"entry_date": None}})
    assert "Segnale opposto</b> a Ritracciamento S&amp;P500 LONG" in bot["blocco_rischio"]("orb_sp500", "SHORT")
    assert "Segnale opposto" not in bot["blocco_rischio"]("orb_sp500", "LONG")


def test_rischio_nessuna_posizione(bot, monkeypatch):
    class Vuoto:
        @staticmethod
        def aperti():
            return []
    monkeypatch.setitem(bot, "registro", Vuoto)
    monkeypatch.setitem(bot, "posizioni_pb", {})
    assert bot["blocco_rischio"]("orb_sp500", "LONG") == ""


def test_messaggio_mostra_il_rischio(bot, monkeypatch):
    import notifier
    testi = []
    monkeypatch.setattr(notifier, "_send", lambda t: testi.append(t) or True)
    sig = {"strategia": "🟢 ORB S&amp;P500", "asset": "S&amp;P 500", "timeframe": "15min", "direzione": "LONG",
           "entry": "100.00", "sl": "99.00", "tp": "102.50", "rr": "1:2.5",
           "rischio_aperti": "📂 <b>Già aperti (teorici):</b> Kumo Nasdaq LONG\n"}
    notifier.send_telegram(sig)
    assert "Già aperti" in testi[0]
    assert "🔴 <b>SHORT</b>" not in testi[0] and "🟢 <b>LONG</b> · <b>ORB S&amp;P500</b>" in testi[0]
    assert "Stop        -1.00   1.00%     99.00" in testi[0]
    assert "Target      +2.50   2.50%    102.50" in testi[0]


def test_messaggio_compatto(monkeypatch):
    """Livelli in un riquadro con le distanze, nota senza ripetizioni, avviso oro e slittamento."""
    import notifier
    testi = []
    monkeypatch.setattr(notifier, "_send", lambda t: testi.append(t) or True)
    notifier.send_telegram({"strategia": "🟢 ORB S&amp;P500", "asset": "S&amp;P 500", "timeframe": "15min",
                            "direzione": "LONG", "entry": "100.00", "sl": "98.00", "tp": "105.00",
                            "rr": "1:2.5", "chiudi_entro": "18:45", "prezzo_attuale": "100.60",
                            "note": "Breakout OR high 99.50 | Sopra VWAP | Chiudi entro 18:45"})
    t = testi[0]
    assert ("<pre>         Distanza       %   Livello\n"
            "Entra           —       —    100.00\n"
            "Stop        -2.00   2.00%     98.00\n"
            "Target      +5.00   5.00%    105.00</pre>") in t
    assert "TP1" not in t and "pareggio" not in t
    assert "R:R 1:2.5 · chiudi entro le 18:45" in t
    assert "📝 Breakout OR high 99.50 · Sopra VWAP\n" in t                 # chiusura non ripetuta
    assert "🔴 Ora <code>100.60</code>" in t and "30% del rischio contro di te" in t   # 0,60/2 = 30%: forte
    assert "↪️ Entrando ora: stop <code>98.60</code> (1.99%) · target <code>105.60</code> (4.97%)" in t
    notifier.send_telegram({"strategia": "🟡 VWAP REVERSAL ORO", "asset": "Oro (future COMEX GC)", "prezzi_future": True,
                            "timeframe": "15min", "direzione": "SHORT", "entry": "3650.00", "sl": "3661.60",
                            "tp": "3628.80", "rr": "~1.8:1", "prezzo_attuale": "3700.00", "note": ""})
    t = testi[1]
    assert "🔴 <b>SHORT</b>" in t and "usa <b>distanze</b>" in t
    assert ("<pre>         Distanza       %\nEntra   al tuo prezzo\n"
            "Stop       +11.60   0.32%\nTarget     -21.20   0.58%</pre>") in t
    assert "⛔ <b>NON ENTRARE</b>: prezzo ora <code>+50.00</code>" in t and "📝" not in t
    assert "3650.00" not in t and "3661.60" not in t and "3700.00" not in t   # nessun prezzo del future
    notifier.send_telegram({"strategia": "🟢 LONDON SWEEP ORO", "asset": "Oro (future COMEX GC)",
                            "prezzi_future": True, "timeframe": "15min", "direzione": "LONG",
                            "entry": "3650.00", "sl": "3640.00", "tp": "3670.00", "prezzo_attuale": "3652.00"})
    t = testi[2]
    assert "🟡 Ora <code>+2.00</code> dall'ingresso del segnale (20% del rischio contro di te)" in t
    assert "Entrando ora" not in t and "3650" not in t and "3652" not in t


def _vwap(direzione, entry, sl, tp, ora):
    return {"strategia": "🟡 VWAP REVERSAL ORO", "asset": "Oro (future COMEX GC)", "prezzi_future": True,
            "ordine": "limite", "timeframe": "15min", "direzione": direzione, "entry": entry, "sl": sl,
            "tp": tp, "rr": "~1.8:1", "prezzo_attuale": ora, "note": ""}


def test_vwap_oro_ordine_limite(monkeypatch):
    """VWAP Oro: ordine limite valido 1 ora invece dell'entrata a mercato."""
    import notifier
    testi = []
    monkeypatch.setattr(notifier, "_send", lambda t: testi.append(t) or True)
    notifier.send_telegram(_vwap("LONG", "3650.00", "3638.40", "3671.20", "3653.50"))
    t = testi[-1]
    assert "📌 <b>Ordine LIMITE</b>" in t and "compra <code>3.50</code> sotto il prezzo che vedi ora" in t
    assert "valido fino alle <b>" in t and "annullalo" in t
    assert "<b>stop</b> <code>-11.60</code> (0.32%) · <b>target</b> <code>+21.20</code> (0.58%)" in t
    assert "Entrando ora" not in t and "slittamento" not in t
    notifier.send_telegram(_vwap("SHORT", "3650.00", "3661.60", "3628.80", "3655.00"))
    assert "entra a mercato" in testi[-1] and "Ordine LIMITE" not in testi[-1] and "3655" not in testi[-1]
    notifier.send_telegram(_vwap("SHORT", "3650.00", "3661.60", "3628.80", "3645.00"))
    assert "vendi <code>5.00</code> sopra" in testi[-1]
    notifier.send_telegram(_vwap("LONG", "3650.00", "3638.40", "3671.20", "3672.00"))
    assert "⛔ <b>NON ENTRARE</b>" in testi[-1] and "Ordine LIMITE" not in testi[-1]


def test_html_rifiutato_si_invia_senza_formattazione(monkeypatch):
    import notifier

    class R:
        def __init__(self, code, text=""):
            self.status_code, self.text = code, text
    inviati = []

    def post(url, json, timeout):
        inviati.append(json)
        return R(400, "Bad Request: can't parse entities") if "parse_mode" in json else R(200)
    monkeypatch.setattr(notifier, "TOKEN", "x"); monkeypatch.setattr(notifier, "CHAT_ID", "1")
    monkeypatch.setattr(notifier.requests, "post", post)
    assert notifier._send("<b>STOP</b> <code>-2.00</code> S&amp;P")
    assert inviati[-1]["text"] == "STOP -2.00 S&P" and "parse_mode" not in inviati[-1]


def _fermo(bot, ticker, ultima, ora):
    avm.SALUTE_DATI.clear()
    avm.SALUTE_DATI[ticker] = {"fallimenti": 0, "ultimo_ok": ora - timedelta(minutes=5),
                                  "errore": "", "ultima_candela": ultima}


def test_dati_fermi_e_ripresa(bot, inviati, monkeypatch):
    """Lo scenario del 27/11/2026: Yahoo risponde ma l'oro è fermo a giovedì 05:45."""
    R = bot["ROME_TZ"]
    ora = R.localize(datetime(2026, 11, 27, 11, 40))
    ultima = R.localize(datetime(2026, 11, 26, 6, 0))            # chiusura candela 05:45–06:00

    class Orologio(datetime):
        @classmethod
        def now(cls, tz=None):
            return ora.astimezone(tz) if tz else ora
    monkeypatch.setattr(avm, "datetime", Orologio)
    bot["AV"].ticker_fermi.clear()
    _fermo(bot, "GC=F", ultima, ora)
    bot["AV"].job_salute_dati(); bot["AV"].job_salute_dati()           # un solo avviso
    assert len(inviati) == 1 and "Dati fermi" in inviati[0] and "giovedì 26/11 alle 06:00" in inviati[0]
    avm.SALUTE_DATI["GC=F"]["ultima_candela"] = ora - timedelta(minutes=10)
    bot["AV"].job_salute_dati()
    assert "di nuovo aggiornati" in inviati[-1] and len(inviati) == 2


def test_nessun_falso_allarme_nel_weekend(bot, inviati, monkeypatch):
    """Lunedì 01:00 italiane: l'oro ha riaperto domenica alle 18:00 ET (00:00 italiane),
    meno di 2 ore di mercato dall'ultima candela di venerdì → nessun avviso."""
    R = bot["ROME_TZ"]
    ora = R.localize(datetime(2026, 12, 7, 1, 0))
    ultima = R.localize(datetime(2026, 12, 4, 23, 0))            # venerdì 17:00 ET

    class Orologio(datetime):
        @classmethod
        def now(cls, tz=None):
            return ora.astimezone(tz) if tz else ora
    monkeypatch.setattr(avm, "datetime", Orologio)
    bot["AV"].ticker_fermi.clear()
    _fermo(bot, "GC=F", ultima, ora)
    bot["AV"].job_salute_dati()
    assert inviati == []


def test_nessun_avviso_per_strumenti_non_scaricati(bot, inviati):
    """Strategia spenta o fuori orario: il ticker non viene scaricato da tempo → nessun avviso."""
    R = bot["ROME_TZ"]
    ora = datetime.now(R)
    bot["AV"].ticker_fermi.clear()
    avm.SALUTE_DATI.clear()
    avm.SALUTE_DATI["^GSPC"] = {"fallimenti": 0, "ultimo_ok": ora - timedelta(hours=20),
                                   "errore": "", "ultima_candela": ora - timedelta(days=3)}
    bot["AV"].job_salute_dati()
    assert inviati == []


def test_solo_registro(bot, inviati, monkeypatch, tmp_path):
    """STRATEGIE_OMBRA: il segnale non va su Telegram, finisce nel registro come 'ombra',
    non conta nel rischio totale e nel resoconto è segnato 'solo registro'."""
    import registro
    monkeypatch.setenv("STATO_PATH", str(tmp_path / "stato.json"))
    monkeypatch.setattr(registro, "_registro", None)
    monkeypatch.setitem(bot, "registro", registro)
    monkeypatch.setitem(bot, "STRATEGIE_OMBRA", {"orb_cat"})
    monkeypatch.setitem(bot, "last_signals", {})
    telegram = []
    monkeypatch.setitem(bot, "send_telegram", lambda s: telegram.append(s) or True)
    R = bot["ROME_TZ"]
    fine = datetime.now(R).replace(second=0, microsecond=0)
    sig = {"direzione": "LONG", "entry": "100.00", "sl": "99.00", "tp": "102.50",
           "strategia": "🟢 ORB CAT", "asset": "CAT", "timeframe": "15min", "rr": "1:2.5",
           "candela_fine": fine}
    bot["run_check"]("orb_cat", lambda: dict(sig), 8)
    bot["run_check"]("orb_cat", lambda: dict(sig), 8)            # pausa: non registra due volte
    assert telegram == []
    recs = registro._tutti()
    assert len(recs) == 1 and recs[0]["strategia"] == "orb_cat" and recs[0]["ombra"] is True
    monkeypatch.setitem(bot, "posizioni_pb", {})
    assert bot["blocco_rischio"]("orb_sp500", "LONG") == ""     # l'ombra non è una posizione vera
    assert "ORB CAT 👻 <i>solo registro</i>" in registro.riepilogo(7)


def test_ombra_vince_su_spente(monkeypatch):
    """Una strategia sia in STRATEGIE_SPENTE sia in STRATEGIE_OMBRA gira in solo registro;
    il ritracciamento Nasdaq è in solo registro anche senza variabile."""
    monkeypatch.setenv("STRATEGIE_SPENTE", "orb_ant,orb_cat,orb_avgo,pullback_avgo")
    monkeypatch.setenv("STRATEGIE_OMBRA", "orb_cat,orb_avgo,pullback_avgo")
    ns = __import__("conftest").carica_main("main_test2")
    assert ns["STRATEGIE_OMBRA"] == {"orb_cat", "orb_avgo", "pullback_avgo", "pullback_nasdaq"}
    assert ns["STRATEGIE_SPENTE"] == {"orb_ant"}


@pytest.mark.parametrize("ora_controllo", [datetime(2026, 11, 27, 23, 10), datetime(2026, 11, 28, 20, 10)])
def test_nessun_falso_allarme_dopo_la_mezza_seduta(bot, inviati, monkeypatch, ora_controllo):
    """Weekend del 27-28/11/2026: oro fermo alle 19:00 di venerdì (chiusura anticipata
    dopo Thanksgiving), poi weekend. Prima arrivava 'Dati fermi': ora non deve arrivare."""
    R = bot["ROME_TZ"]
    ora = R.localize(ora_controllo)
    ultima = R.localize(datetime(2026, 11, 27, 19, 0))

    class Orologio(datetime):
        @classmethod
        def now(cls, tz=None):
            return ora.astimezone(tz) if tz else ora
    monkeypatch.setattr(avm, "datetime", Orologio)
    bot["AV"].ticker_fermi.clear()
    _fermo(bot, "GC=F", ultima, ora)
    bot["AV"].job_salute_dati()
    assert inviati == []


def test_avvisi_dati_non_ripetuti_dopo_un_riavvio(monkeypatch, tmp_path):
    """Un avviso già inviato è salvato nello stato: dopo un riavvio non viene rimandato."""
    import stato
    from datetime import date
    monkeypatch.setenv("STATO_PATH", str(tmp_path / "stato.json"))
    stato.salva({}, {}, {}, {"dati_fermi": ["GC=F"], "dati_assenti": ["CAT"], "calendario": date(2026, 11, 1)})
    ns = __import__("conftest").carica_main("main_riavvio")
    assert ns["AV"].ticker_fermi == {"GC=F"} and ns["AV"].ticker_in_errore == {"CAT"}
    inviati = []
    ns["send_testo"] = lambda t, **k: inviati.append(t) or True
    R = ns["ROME_TZ"]
    ora = datetime.now(R)
    avm.SALUTE_DATI.clear()
    avm.SALUTE_DATI["GC=F"] = {"fallimenti": 0, "ultimo_ok": ora, "errore": "",
                                 "ultima_candela": ora - timedelta(days=10)}
    monkeypatch.setattr(avm, "minuti_di_mercato", lambda *a, **k: 999)   # ancora fermo
    ns["AV"].job_salute_dati()
    assert inviati == []                                    # già avvisato prima del riavvio
    avm.SALUTE_DATI["GC=F"]["ultima_candela"] = ora
    monkeypatch.setattr(avm, "minuti_di_mercato", lambda *a, **k: 0)     # ripartito
    ns["AV"].job_salute_dati()
    assert len(inviati) == 1 and "di nuovo aggiornati" in inviati[0]
    assert stato.carica()["avvisi"]["dati_fermi"] == []


def test_ritracciamento_nasdaq_solo_registro(bot, monkeypatch, tmp_path):
    """In ombra: nessun messaggio, nessun rischio aperto, e a fine posizione il trade
    entra nel registro già chiuso (con spread e commissione notturna)."""
    from datetime import date
    import registro
    monkeypatch.setenv("STATO_PATH", str(tmp_path / "stato.json"))
    monkeypatch.setattr(registro, "_registro", None)
    monkeypatch.setitem(bot, "registro", registro)
    monkeypatch.setitem(bot, "salva_stato", lambda: None)
    assert "pullback_nasdaq" in bot["STRATEGIE_OMBRA"]
    inviati = []
    monkeypatch.setitem(bot, "send_pullback", lambda m: inviati.append(m) or True)
    pos = {"entry_date": date(2027, 3, 16), "atr": 100.0, "signal_date": date(2027, 3, 15)}
    risposte = [({"tipo": "ENTRATA", "data": date(2027, 3, 15)}, pos, date(2027, 3, 15)),
                ({"tipo": "USCITA", "data": date(2027, 3, 18), "entry": 20000.0, "stop": 19700.0,
                  "close": 20150.0}, None, date(2027, 3, 18))]
    monkeypatch.setitem(bot, "analizza_pullback", lambda *a: risposte.pop(0))
    pb = bot["posizioni_pb"]
    pb.pop("pullback_nasdaq", None)
    bot["ultimo_pb"].pop("pullback_nasdaq", None)
    bot["job_pullback"]("pullback_nasdaq")
    assert "pullback_nasdaq" in pb and inviati == []
    assert "Ritracciamento Nasdaq" not in bot["blocco_rischio"]("orb_sp500", "LONG")
    bot["job_pullback"]("pullback_nasdaq")
    assert "pullback_nasdaq" not in pb and inviati == []
    rec = [r for r in registro._tutti() if r["strategia"] == "pullback_nasdaq"][-1]
    assert rec["ombra"] and rec["esito"] == "USCITA"
    assert 0.45 < rec["r"] < 0.5          # +0,5R meno spread e 2 giorni di finanziamento
    assert "Ritracciamento Nasdaq 100 👻" in registro.riepilogo(7, rec["chiuso"])


def test_utili_confronto_con_yahoo(bot, inviati, monkeypatch):
    """Avviso una volta sola per differenza; nessun avviso se Yahoo coincide."""
    bot["AV"].memoria.clear()
    oggi = datetime.now(bot["ROME_TZ"]).date()
    yahoo = {}
    monkeypatch.setattr(avm, "data_utili_yahoo", lambda t: yahoo.get(t))
    monkeypatch.setitem(bot, "STRATEGIE_SPENTE", {"orb_ant", "pullback_avgo"})
    ok = oggi + timedelta(days=29)
    while ok.weekday() >= 4:                       # risultati lun-gio, reazione il giorno dopo
        ok -= timedelta(days=1)
    monkeypatch.setattr(nf, "UTILI", {
        "orb_avgo": [ok + timedelta(days=1)], "orb_cat": []})
    yahoo.update({"AVGO": ok, "CAT": oggi + timedelta(days=50)})
    bot["AV"].job_utili(); bot["AV"].job_utili()
    assert len(inviati) == 1 and "Utili CAT" in inviati[0] and "nessun giorno bloccato" in inviati[0]
    yahoo["CAT"] = None                            # Yahoo senza data: nessun avviso
    bot["AV"].job_utili()
    assert len(inviati) == 1


def test_confronta_utili():
    from datetime import date
    oggi = date(2026, 12, 10)
    # Caterpillar: bloccati 28/1 e 2/2, Yahoo dice 2/2 -> il 28/1 non torna
    t = nf.confronta_utili("CAT", date(2027, 2, 2), ["orb_cat"], oggi)
    assert t and "28/01/2027" in t and "02/02/2027" in t
    # Broadcom: risultati 3/3 dopo la chiusura, bloccato il 4/3 -> tutto ok
    # (il 10/12 di oggi è il trimestre appena chiuso e non conta)
    assert nf.confronta_utili("AVGO", date(2027, 3, 3), ["orb_avgo", "pullback_avgo"], oggi) is None
    # data passata o assente: nessun avviso
    assert nf.confronta_utili("AVGO", date(2026, 12, 9), ["orb_avgo"], oggi) is None
    assert nf.confronta_utili("AVGO", None, ["orb_avgo"], oggi) is None


def test_messaggio_di_avvio_dal_catalogo(monkeypatch):
    """Elenco generato da strategie_config: niente spente o solo registro tra le attive."""
    import notifier
    from strategie_config import STRATEGIE
    testi = []
    monkeypatch.setattr(notifier, "_send", lambda t: testi.append(t) or True)
    notifier.send_startup_message(["orb_ant", "pullback_avgo"], "", ["orb_cat"])
    t = testi[0]
    attive, resto = t.split("👻")
    assert f"<b>Strategie attive ({len(STRATEGIE) - 3}):</b>" in attive
    r, n = notifier.R_ATTESO["vwap_gold"]
    assert (f"• VWAP Reversal Oro · 15min · ordine limite\n   recente +{r:.2f} R a trade su {n} (pochi)"
            .replace(".", ",") + " · molti anni: non testabile") in attive
    r, n = notifier.R_ATTESO["orb_sp500"]
    assert (f"• ORB S&amp;P500 · 15min\n   recente {r:+.2f} R a trade su {n}".replace(".", ",")
            + " · 2017–2026 −0,01 R su 3.149") in attive
    assert "2003–2026 +0,20 R su 143 (oro spot, indicativo)" in attive
    r, n = notifier.R_ATTESO["pullback_sp500"]
    assert f"   dal 1993 {r:+.2f} R a trade su {n}".replace(".", ",") in attive
    assert "recente" not in attive.split("Ritracciamento S&amp;P500")[1]
    assert "Anthropic" not in attive and "ORB CAT" not in attive and "Ritracciamento AVGO" not in attive
    assert "Solo registro</b> (nessun segnale, solo nel resoconto): ORB CAT" in resto
    assert "⏸ <b>Spente:</b> ORB Anthropic PBC, Ritracciamento AVGO" in resto


def test_promemoria_chiusura(bot, inviati, monkeypatch, tmp_path):
    """Dieci minuti prima della chiusura forzata: un solo messaggio con le posizioni intraday
    ancora aperte; niente se nel frattempo il registro le ha chiuse."""
    import registro
    monkeypatch.setenv("STATO_PATH", str(tmp_path / "stato.json"))
    monkeypatch.setattr(registro, "_registro", None)
    monkeypatch.setitem(bot, "registro", registro)
    monkeypatch.setitem(bot, "get_data", lambda *a, **k: None)      # nessuna candela nuova
    R = bot["ROME_TZ"]
    fine = R.localize(datetime(2026, 12, 7, 17, 0))
    sig = {"direzione": "SHORT", "entry": "7227.80", "sl": "7265.63", "tp": "7133.22", "candela_fine": fine}
    registro.registra("orb_sp500", "^GSPC", sig, fine + timedelta(minutes=2))
    bot["job_promemoria_chiusura"](R.localize(datetime(2026, 12, 7, 21, 30)))
    assert inviati == []                                             # troppo presto
    bot["job_promemoria_chiusura"](R.localize(datetime(2026, 12, 7, 21, 35)))
    bot["job_promemoria_chiusura"](R.localize(datetime(2026, 12, 7, 21, 40)))
    assert len(inviati) == 1
    assert "ORB S&amp;P500 SHORT #1</b> entro le <b>21:45</b>" in inviati[0] and "<code>7227.80</code>" in inviati[0]
    # il giorno dopo: posizione chiusa dallo stop prima del promemoria → nessun messaggio
    fine2 = fine + timedelta(days=1)
    registro.registra("orb_sp500", "^GSPC", dict(sig, candela_fine=fine2), fine2 + timedelta(minutes=2))
    registro._tutti()[-1].update(esito="STOP", r=-1.0, chiuso=fine2 + timedelta(hours=1))
    bot["job_promemoria_chiusura"](R.localize(datetime(2026, 12, 8, 21, 35)))
    assert len(inviati) == 1


def test_promemoria_chiusura_pianificato(bot):
    sch = bot["crea_scheduler"]()
    job = sch.get_job("promemoria_chiusura")
    assert job is not None and "mon-fri" in str(job.trigger) and "*/5" in str(job.trigger)


def _segnale_orb_cat():
    return {"direzione": "LONG", "entry": "100.00", "sl": "99.00", "tp": "102.50",
            "strategia": "🟢 ORB CAT", "asset": "CAT", "timeframe": "15min", "rr": "1:2.5",
            "candela_fine": datetime.now(), "candele": [[99.5, 100.2, 99.4, 100.0]] * 14}


def test_grafico_dopo_il_testo(bot, inviati, monkeypatch, tmp_path):
    """Segnale inviato: prima il testo, poi l'immagine; un errore nel disegno non blocca nulla."""
    import registro
    monkeypatch.setenv("STATO_PATH", str(tmp_path / "stato.json"))
    monkeypatch.setattr(registro, "_registro", None)
    monkeypatch.setitem(bot, "registro", registro)
    monkeypatch.setitem(bot, "STRATEGIE_OMBRA", set())
    monkeypatch.setitem(bot, "STRATEGIE_SPENTE", set())
    monkeypatch.setitem(bot, "get_last_price", lambda t: None)
    ordine = []
    monkeypatch.setitem(bot, "send_telegram", lambda s: ordine.append("testo") or True)
    monkeypatch.setitem(bot, "send_foto", lambda png: ordine.append(png[:4]) or True)

    monkeypatch.setitem(bot, "last_signals", {})
    bot["run_check"]("orb_cat", _segnale_orb_cat, 8)
    assert ordine == ["testo", b"\x89PNG"]

    def rotto(_):
        raise RuntimeError("disegno")
    monkeypatch.setitem(bot, "disegna_segnale", rotto)
    monkeypatch.setitem(bot, "last_signals", {})
    ordine.clear()
    bot["run_check"]("orb_cat", _segnale_orb_cat, 8)
    assert ordine == ["testo"] and len(registro._tutti()) == 2

    monkeypatch.setitem(bot, "disegna_segnale", __import__("grafico").disegna_segnale)
    monkeypatch.setitem(bot, "GRAFICO_SEGNALI", False)
    monkeypatch.setitem(bot, "last_signals", {})
    ordine.clear()
    bot["run_check"]("orb_cat", _segnale_orb_cat, 8)
    assert ordine == ["testo"]


def test_distanze_in_percentuale():
    """Percentuale per l'opzione "Distance" di Revolut: col punto, 2 decimali, senza segno."""
    import notifier
    assert notifier._perc(-24, 7007) == " (0.34%)"
    assert notifier._perc(60, 7007) == " (0.86%)"
    assert notifier._perc(5, 0) == ""


def test_ritracciamento_stop_in_percentuale(monkeypatch):
    import notifier
    from datetime import date
    testi = []
    monkeypatch.setattr(notifier, "_send", lambda t: testi.append(t) or True)
    notifier.send_pullback({"nome": "S&amp;P 500", "tipo": "ENTRATA", "data": date(2027, 3, 15),
                            "ingresso": date(2027, 3, 16), "rsi2": 5.0, "close": 7000.0, "sma200": 6500.0,
                            "sma5": 7050.0, "stop_dist": 210.0})
    assert "<code>-210.00</code> (3.00%) dal prezzo d'ingresso" in testi[0]


def test_avviso_segnale_concluso(bot, inviati, monkeypatch, tmp_path):
    """Quando la posizione teorica di un segnale inviato tocca lo stop arriva un messaggio;
    una sola volta, e niente per i segnali solo registro."""
    import pandas as pd
    import registro
    monkeypatch.setenv("STATO_PATH", str(tmp_path / "stato.json"))
    monkeypatch.setattr(registro, "_registro", None)
    monkeypatch.setitem(bot, "registro", registro)
    R = bot["ROME_TZ"]
    fine = R.localize(datetime(2026, 12, 18, 9, 15))
    idx = pd.date_range(fine - timedelta(hours=8), periods=40, freq="15min")
    c = [3000.0] * 40
    df = pd.DataFrame({"Open": c, "High": c, "Low": c, "Close": c, "Volume": 1}, index=idx)
    df.loc[R.localize(datetime(2026, 12, 18, 10, 30)), "Low"] = 2990.0         # stop toccato
    monkeypatch.setitem(bot, "get_data", lambda *a, **k: df)
    sig = {"direzione": "LONG", "entry": "3000", "sl": "2992.9", "tp": "3017.75", "candela_fine": fine}
    registro.registra("london_sweep", "GC=F", sig, fine + timedelta(minutes=12))
    registro.registra("london_sweep", "GC=F", sig, fine + timedelta(minutes=13), ombra=True)
    ora = R.localize(datetime(2026, 12, 18, 10, 47))
    bot["job_valuta_registro"](ora, solo_intraday=True)
    bot["job_valuta_registro"](ora + timedelta(minutes=5), solo_intraday=True)
    assert len(inviati) == 1
    t = inviati[0]
    assert "🛑" in t and "London Sweep LONG #1</b> delle 09:27" in t and "stop toccato</b> tra le 10:30 e le 10:45" in t
    assert "−1,0" in t and " R</b>" in t and "non entrare più" in t and "future" in t


def test_testo_segnale_concluso_limite_e_chiusura(bot):
    R = bot["ROME_TZ"]
    ora = R.localize(datetime(2026, 12, 18, 15, 0))
    base = {"strategia": "vwap_gold", "ticker": "GC=F", "direzione": "SHORT",
            "inviato": ora - timedelta(hours=2), "scadenza": ora, "r": None}
    t = bot["testo_segnale_concluso"](dict(base, esito="NON ESEGUITO"), ora)
    assert "ordine limite non eseguito" in t and "cancellalo" in t and "non entrare più" not in t
    kumo = dict(base, strategia="kumo_nasdaq", ticker="^NDX", esito="CHIUSURA", r=0.4,
                inviato=ora - timedelta(days=14))
    t = bot["testo_segnale_concluso"](kumo, ora)
    assert "🔚" in t and "delle 04/12" in t and "+0,40 R" in t and "future" not in t
    assert "unità (blocco" not in t                         # senza entry, stop e uscita: niente dollari


def test_segnale_concluso_in_dollari(bot, monkeypatch):
    R = bot["ROME_TZ"]
    ora = R.localize(datetime(2026, 12, 18, 15, 0))
    rec = {"strategia": "orb_sp500", "ticker": "^GSPC", "direzione": "SHORT", "numero": 27,
           "entry": 7393.1, "sl": 7419.8, "tp": 7326.35, "uscita": 7419.8, "esito": "STOP", "r": -1.04,
           "inviato": ora - timedelta(hours=2), "scadenza": ora, "toccato": ora - timedelta(minutes=30)}
    monkeypatch.setitem(bot, "RISCHIO_DOLLARI", 40.0)
    t = bot["testo_segnale_concluso"](rec, ora)
    assert "<b>ORB S&amp;P500 SHORT #27</b>" in t
    assert "Con 1,50 unità (blocco 📦): <b>−40,05 $</b> lordi, senza spread" in t
    monkeypatch.setitem(bot, "RISCHIO_DOLLARI", 0.0)
    assert "unità (blocco" not in bot["testo_segnale_concluso"](rec, ora)


def test_segnali_conclusi_pianificato_e_promemoria_estratto(bot, inviati, monkeypatch):
    job = bot["crea_scheduler"]().get_job("segnali_conclusi")
    assert job is not None and "mon-fri" in str(job.trigger) and "2-59/5" in str(job.trigger)
    class Finto:
        def valuta(self, *a): return []
        def da_avvisare(self, *a): return []
        def riepilogo(self, giorni, **k): return "📊 resoconto"
    monkeypatch.setitem(bot, "registro", Finto())
    monkeypatch.setitem(bot, "ritardi", None)
    bot["job_resoconto"]()
    assert inviati[0].startswith("📊 resoconto") and "Estratti Revolut" in inviati[0]


def test_quantita_per_rischio_fisso(monkeypatch):
    """RISCHIO_DOLLARI: quantità = rischio / distanza dello stop (1 $ per punto su Revolut).
    Senza variabile nessuna riga; valori non validi ignorati."""
    import notifier
    monkeypatch.delenv("RISCHIO_DOLLARI", raising=False)
    assert notifier._rischio_dollari() == 0.0
    for valore, atteso in (("40", 40.0), ("40,5", 40.5), ("abc", 0.0), ("-10", 0.0), ("", 0.0)):
        monkeypatch.setenv("RISCHIO_DOLLARI", valore)
        assert notifier._rischio_dollari() == atteso
    monkeypatch.setattr(notifier, "RISCHIO_DOLLARI", 0.0)
    sig = {"direzione": "LONG", "entry": "6900", "sl": "6880", "tp": "6950"}
    assert "Su Revolut" not in notifier.blocco_livelli(sig)
    monkeypatch.setattr(notifier, "RISCHIO_DOLLARI", 40.0)
    t = notifier.blocco_livelli(sig)
    assert ("📦 <b>Su Revolut</b>\nQuantità <code>2.00</code>\n"
            "Stop loss · Amount <code>40</code> $\nTake profit · Amount <code>100</code> $\n") in t
    oro = {"direzione": "LONG", "entry": "4330", "sl": "4322.9", "tp": "4347.75", "prezzi_future": True}
    t = notifier.blocco_livelli(oro)
    assert "Quantità <code>5.63</code>" in t and "Take profit · Amount <code>100</code> $" in t
    # "Entrando ora" sposta stop e target della stessa distanza: la quantità resta quella
    tardi = dict(sig, direzione="SHORT", sl="6920", tp="6850", prezzo_attuale="6895")
    assert "Entrando ora: stop <code>6915.00</code>" in notifier._blocco_slittamento(tardi)


def test_margine_accanto_alla_quantita(monkeypatch):
    """Margine stimato = quantità × prezzo ÷ leva Revolut (20x oro e indici, 5x azioni),
    con il prezzo attuale se c'è. Senza ticker o leva nota: solo la quantità."""
    import notifier
    from strategie_config import LEVA_REVOLUT, TICKER_GOLD, TICKER_SP500, TICKER_CAT
    assert (LEVA_REVOLUT[TICKER_GOLD], LEVA_REVOLUT[TICKER_SP500], LEVA_REVOLUT[TICKER_CAT]) == (20, 20, 5)
    monkeypatch.setattr(notifier, "RISCHIO_DOLLARI", 40.0)
    sig = {"direzione": "LONG", "entry": "6900", "sl": "6880", "tp": "6950", "ticker": TICKER_SP500}
    assert "Quantità <code>2.00</code> · margine ≈ 690 $ (leva 20x)\n" in notifier.blocco_livelli(sig)
    sig["prezzo_attuale"] = "7000"
    assert "· margine ≈ 700 $ (leva 20x)" in notifier.blocco_livelli(sig)
    oro = {"direzione": "LONG", "entry": "4330", "sl": "4325", "tp": "4340", "ticker": TICKER_GOLD}
    assert "Quantità <code>8.00</code> · margine ≈ 1.732 $ (leva 20x)" in notifier.blocco_livelli(oro)
    cat = {"direzione": "SHORT", "entry": "600", "sl": "610", "tp": "580", "ticker": TICKER_CAT}
    assert "Quantità <code>4.00</code> · margine ≈ 480 $ (leva 5x)" in notifier.blocco_livelli(cat)
    del sig["ticker"]
    assert "Quantità <code>2.00</code>\n" in notifier.blocco_livelli(sig)


def test_quantita_nel_ritracciamento(monkeypatch):
    import notifier
    from datetime import date
    testi = []
    monkeypatch.setattr(notifier, "_send", lambda t: testi.append(t) or True)
    m = {"nome": "S&amp;P 500", "tipo": "ENTRATA", "data": date(2027, 3, 15), "ingresso": date(2027, 3, 16),
         "rsi2": 5.0, "close": 7000.0, "sma200": 6500.0, "sma5": 7050.0, "stop_dist": 200.0}
    monkeypatch.setattr(notifier, "RISCHIO_DOLLARI", 0.0)
    notifier.send_pullback(m)
    assert "Size = (capitale" in testi[0]
    monkeypatch.setattr(notifier, "RISCHIO_DOLLARI", 40.0)
    notifier.send_pullback(m)
    assert "Quantità <code>0.20</code>\nStop loss · Amount <code>40</code> $\n" in testi[1]
    notifier.send_pullback(dict(m, ticker="^GSPC"))
    assert "Quantità <code>0.20</code> · margine ≈ 70 $ (leva 20x)\n" in testi[2]
    assert "Take profit" not in testi[1] and "Size = (capitale" not in testi[1]


def test_chiusura_uguale_in_messaggio_e_immagine():
    """La riga "chiudi entro" / swing è la stessa nel messaggio e nella didascalia dell'immagine."""
    import notifier, grafico
    intraday = {"strategia": "🟢 ORB CAT", "timeframe": "15min", "chiudi_entro": "18:45", "rr": "1:2.5"}
    swing = {"strategia": "Kumo Oro 4H", "timeframe": "4H (swing)", "rr": "1:2"}
    assert notifier.testo_chiusura(intraday) == "chiudi entro le 18:45"
    assert notifier.testo_chiusura({"timeframe": "15min"}) == "chiudi entro le 21:45"
    assert notifier.testo_chiusura(swing) == "swing, può restare aperto la notte"
    assert notifier.nome_strategia(intraday) == "ORB CAT"
    for s in (intraday, swing):
        assert grafico.sottotitolo(s).endswith(notifier.testo_chiusura(s))


def test_copia_settimanale_dei_dati(bot, inviati, monkeypatch, tmp_path):
    """Sabato, dopo il resoconto: zip con registro, stato e ritardi allegato in chat.
    Mai bloccante; si spegne con COPIA_DATI=no; niente file = niente invio."""
    import io, zipfile, stato
    from datetime import datetime
    monkeypatch.setattr(stato, "cartella", lambda: str(tmp_path))
    docs = []
    monkeypatch.setitem(bot, "send_documento", lambda nome, dati, did: docs.append((nome, dati, did)) or True)
    ora = bot["ROME_TZ"].localize(datetime(2027, 1, 2, 10, 7))
    bot["invia_copia_dati"](ora)
    assert docs == []                                            # nessun file ancora
    (tmp_path / "registro.json").write_text("[1]")
    (tmp_path / "stato.json").write_text("{}")
    (tmp_path / "altro.txt").write_text("no")
    bot["invia_copia_dati"](ora)
    nome, dati, did = docs[0]
    assert nome == "dati_bot_2027-01-02.zip" and "Copia di sicurezza" in did
    z = zipfile.ZipFile(io.BytesIO(dati))
    assert sorted(z.namelist()) == ["registro.json", "stato.json"] and z.read("registro.json") == b"[1]"
    monkeypatch.setitem(bot, "COPIA_DATI", False)
    bot["invia_copia_dati"](ora)
    assert len(docs) == 1
    monkeypatch.setitem(bot, "COPIA_DATI", True)
    monkeypatch.setitem(bot, "send_documento", lambda *a: 1 / 0)    # errore: solo nel log
    bot["invia_copia_dati"](ora)


def test_resoconto_poi_copia(bot, inviati, monkeypatch):
    ordine = []
    class Finto:
        def valuta(self, *a): return []
        def da_avvisare(self, *a): return []
        def riepilogo(self, giorni, **k): return "📊 resoconto"
    monkeypatch.setitem(bot, "registro", Finto())
    monkeypatch.setitem(bot, "ritardi", None)
    monkeypatch.setitem(bot, "send_testo", lambda t, **k: ordine.append("testo") or True)
    monkeypatch.setitem(bot, "invia_copia_dati", lambda ora=None: ordine.append("copia"))
    bot["job_resoconto"]()
    assert ordine == ["testo", "copia"]


def test_risposta_al_messaggio_del_segnale(monkeypatch):
    """_send restituisce il message_id di Telegram; con rispondi_a il messaggio parte come
    risposta (anche se l'originale è stato cancellato)."""
    import notifier

    class R:
        status_code, text = 200, ""
        def json(self):
            return {"ok": True, "result": {"message_id": 812}}
    inviati = []
    monkeypatch.setattr(notifier, "TOKEN", "x"); monkeypatch.setattr(notifier, "CHAT_ID", "1")
    monkeypatch.setattr(notifier.requests, "post", lambda url, json, timeout: inviati.append(json) or R())
    assert notifier.send_testo("ciao") == 812 and "reply_parameters" not in inviati[-1]
    assert notifier.send_testo("esito", rispondi_a=812)
    assert inviati[-1]["reply_parameters"] == {"message_id": 812, "allow_sending_without_reply": True}
    notifier.send_testo("x", rispondi_a=True)            # non un id: messaggio normale
    assert "reply_parameters" not in inviati[-1]


def test_segnale_concluso_risponde_al_segnale(bot, monkeypatch, tmp_path):
    import registro
    monkeypatch.setenv("STATO_PATH", str(tmp_path / "stato.json"))
    monkeypatch.setattr(registro, "_registro", None)
    monkeypatch.setitem(bot, "registro", registro)
    R = bot["ROME_TZ"]
    fine = R.localize(datetime(2026, 12, 7, 17, 0))
    registro.registra("orb_sp500", "^GSPC", {"direzione": "SHORT", "entry": "7227.80", "sl": "7265.63",
                                            "tp": "7133.22", "candela_fine": fine, "messaggio": 812},
                      fine + timedelta(minutes=2))
    rec = registro._tutti()[-1]
    assert rec["messaggio"] == 812 and rec["numero"] == 1
    rec.update(esito="STOP", r=-1.0, uscita=7265.63, chiuso=fine + timedelta(hours=1), toccato=fine + timedelta(hours=1))
    risposte = []
    monkeypatch.setitem(bot, "send_testo", lambda t, rispondi_a=None: risposte.append(rispondi_a) or True)
    monkeypatch.setattr(registro, "valuta", lambda *a, **k: [rec])
    bot["job_valuta_registro"](ora=fine + timedelta(hours=1, minutes=5))
    assert risposte == [812]
