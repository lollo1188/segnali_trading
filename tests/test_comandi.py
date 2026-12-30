"""Comandi in chat: testi delle risposte (comandi.py), lettura dei messaggi (notifier) e
ascolto nel bot (main.ciclo_comandi / ascolta_comandi). Nessuna chiamata di rete."""
from datetime import date, datetime, timedelta

import pytz
import pytest

import comandi
import notifier

R = pytz.timezone("Europe/Rome")
ORA = R.localize(datetime(2026, 12, 15, 18, 40))
NOMI = {"vwap_gold": "VWAP Oro", "orb_sp500": "ORB S&amp;P500", "orb_cat": "ORB CAT",
        "orb_ant": "ORB Anthropic PBC", "pullback_sp500": "Ritracciamento S&amp;P500",
        "pullback_avgo": "Ritracciamento AVGO"}


# ── comandi.py ────────────────────────────────────────────────────────────────
def test_interpreta():
    assert comandi.interpreta("/Resoconto@MioBot 30") == ("resoconto", "30")
    assert comandi.interpreta("  /stato ") == ("stato", "")
    assert comandi.interpreta("ciao") == ("", "")
    assert comandi.interpreta("") == ("", "")


def test_giorni_resoconto():
    assert comandi.giorni_resoconto("30") == 30
    assert comandi.giorni_resoconto("") == 7
    assert comandi.giorni_resoconto("abc") == 7
    assert comandi.giorni_resoconto("0") == 7
    assert comandi.giorni_resoconto("9999") == 7
    assert comandi.giorni_resoconto("365") == 365


def test_aiuto_elenca_tutti_i_comandi():
    t = comandi.testo_aiuto()
    for c, _ in comandi.COMANDI:
        assert f"/{c} — " in t


def test_stato():
    avvio = ORA - timedelta(hours=11, minutes=25)
    t = comandi.testo_stato(ORA, avvio, ORA - timedelta(minutes=3), list(NOMI), NOMI,
                            spente={"orb_ant", "pullback_avgo"}, ombra={"orb_cat"},
                            blocchi={"vwap_gold": "CPI dicembre (08:30 ET)",
                                     "orb_sp500": "CPI dicembre (08:30 ET)"})
    assert "Attivo da 11 ore" in t and "ultimo controllo 18:37" in t
    assert "Segnali su Telegram (3):</b> VWAP Oro · ORB S&amp;P500 · Ritracciamento S&amp;P500" in t
    assert "Solo registro (1):</b> ORB CAT" in t
    assert "Spente (2):</b> ORB Anthropic PBC · Ritracciamento AVGO" in t
    assert "• CPI dicembre (08:30 ET): VWAP Oro · ORB S&amp;P500" in t
    t = comandi.testo_stato(ORA, ORA, None, list(NOMI), NOMI, set(), set(), {})
    assert "nessuno in corso" in t and "Solo registro" not in t and "Spente" not in t


def _rec(**k):
    r = {"strategia": "orb_sp500", "ticker": "^GSPC", "direzione": "SHORT", "entry": 6812.4,
         "sl": 6826.9, "tp": 6776.1, "inviato": ORA.replace(hour=16, minute=2),
         "scadenza": ORA.replace(hour=21, minute=45), "esito": None}
    r.update(k)
    return r


def test_posizioni():
    aperti = [_rec(), _rec(strategia="orb_cat", ticker="CAT", entry=612.3, sl=615.8, tp=603.55,
                           ombra=True, inviato=ORA.replace(hour=16, minute=17)),
              _rec(strategia="vwap_gold", ticker="GC=F", direzione="LONG", entry=4300, sl=4290,
                   tp=4320, ordine="limite", limite_fine=ORA + timedelta(minutes=20))]
    prezzi = {"^GSPC": 6801.2, "CAT": None}
    t = comandi.testo_posizioni(ORA, aperti, {"pullback_sp500": {"entry_date": date(2026, 12, 10)}},
                                ["pullback_sp500", "pullback_avgo"], NOMI, {"pullback_avgo"},
                                prezzi.get)
    assert "🔴 <b>ORB S&amp;P500 SHORT</b> · dalle 16:02" in t
    assert "entrata 6.812,40 · stop 6.826,90 · target 6.776,10" in t
    assert "ora 6.801,20 (+0,8 R)" in t
    assert "chiusura teorica entro le 21:45" in t
    assert "ORB CAT SHORT</b> 👻 <i>solo registro</i>" in t
    assert "ora 612" not in t                                       # prezzo non disponibile
    assert "ordine limite non ancora eseguito (valido fino alle 19:00)" in t
    assert "Ritracciamento S&amp;P500</b>: LONG dal 10/12" in t
    assert "AVGO" not in t                                         # strategia spenta


def test_posizioni_vuote_e_prezzo_in_errore():
    def rotto(ticker):
        raise RuntimeError("Yahoo giù")
    t = comandi.testo_posizioni(ORA, [], {"pullback_sp500": {"entry_date": date(2026, 12, 16)}},
                                ["pullback_sp500"], NOMI, set(), rotto)
    assert "Nessuna posizione intraday o swing aperta." in t
    assert "ingresso previsto il 16/12 all'apertura" in t
    t = comandi.testo_posizioni(ORA, [_rec()], {}, [], NOMI, set(), rotto)
    assert "entrata 6.812,40" in t and "ora " not in t


def test_agenda():
    agenda = {date(2026, 12, 18): ["⚠️ Evento: strategie bloccate 14:20–15:45"]}
    t = comandi.testo_agenda(date(2026, 12, 18), lambda d: agenda.get(d, []))
    assert "<b>Oggi, venerdì 18/12</b>\n⚠️ Evento" in t
    assert "<b>Domani, sabato 19/12</b>\nWeekend: Wall Street chiusa" in t
    t = comandi.testo_agenda(date(2026, 12, 15), lambda d: [])
    assert "Nessun evento particolare" in t


def test_rispondi():
    gestori = {"stato": lambda a: "STATO", "resoconto": lambda a: f"R{comandi.giorni_resoconto(a)}",
               "rotto": lambda a: 1 / 0, "lungo": lambda a: "x" * 5000}
    assert comandi.rispondi("/stato", gestori) == "STATO"
    assert comandi.rispondi("/resoconto 30", gestori) == "R30"
    assert comandi.rispondi("/boh", gestori) == comandi.testo_aiuto()
    assert comandi.rispondi("ciao", gestori) is None
    assert "non è riuscito" in comandi.rispondi("/rotto", gestori)
    assert len(comandi.rispondi("/lungo", gestori)) <= comandi.MAX_CARATTERI + 2


# ── notifier.leggi_messaggi ───────────────────────────────────────────────────
class _Risposta:
    def __init__(self, codice, json=None, testo=""):
        self.status_code, self._json, self.text = codice, json or {}, testo

    def json(self):
        return self._json


def test_leggi_messaggi(monkeypatch):
    monkeypatch.setattr(notifier, "TOKEN", "123:abc")
    chiamate = []
    risultato = {"result": [{"update_id": 7, "message": {"chat": {"id": 42}, "text": "/stato", "date": 100,
                                                         "from": {"language_code": "it-IT"}}},
                            {"update_id": 8, "edited_message": {}}]}
    monkeypatch.setattr(notifier.requests, "get",
                        lambda url, params, timeout: chiamate.append(params) or _Risposta(200, risultato))
    msgs = notifier.leggi_messaggi(offset=7)
    assert msgs[0] == {"update_id": 7, "chat_id": "42", "testo": "/stato", "data": 100, "lingua": "it"}
    assert msgs[1]["testo"] == "" and msgs[1]["lingua"] == "" and chiamate[0]["offset"] == 7 and chiamate[0]["timeout"] == 25

    monkeypatch.setattr(notifier.requests, "get", lambda *a, **k: _Risposta(409, testo="terminated by other getUpdates"))
    with pytest.raises(notifier.Conflitto):
        notifier.leggi_messaggi()
    monkeypatch.setattr(notifier.requests, "get",
                        lambda *a, **k: _Risposta(409, testo="can't use getUpdates method while webhook is active"))
    with pytest.raises(notifier.WebhookAttivo):
        notifier.leggi_messaggi()


def test_errori_temporanei_di_telegram(monkeypatch):
    """502/429 di notte: NonRaggiungibile (avviso e nuovo tentativo), non un errore del bot.
    Gli altri codici restano errori."""
    monkeypatch.setattr(notifier, "TOKEN", "123:abc")
    for codice in (429, 500, 502, 503, 504):
        monkeypatch.setattr(notifier.requests, "get", lambda *a, codice=codice, **k: _Risposta(codice))
        with pytest.raises(notifier.NonRaggiungibile, match=f"temporaneamente non disponibile \\(HTTP {codice}\\)"):
            notifier.leggi_messaggi()
    monkeypatch.setattr(notifier.requests, "get", lambda *a, **k: _Risposta(401))
    with pytest.raises(RuntimeError) as e:
        notifier.leggi_messaggi()
    assert not isinstance(e.value, notifier.NonRaggiungibile) and "HTTP 401" in str(e.value)


def test_errore_di_rete_senza_token_nel_messaggio(monkeypatch):
    monkeypatch.setattr(notifier, "TOKEN", "123:segreto")

    def giu(url, **k):
        raise notifier.requests.ConnectionError(f"impossibile raggiungere {url}")
    monkeypatch.setattr(notifier.requests, "get", giu)
    with pytest.raises(RuntimeError) as e:
        notifier.leggi_messaggi()
    assert "segreto" not in str(e.value)


# ── notifier.imposta_menu ─────────────────────────────────────────────────────
def test_imposta_menu_ovunque(monkeypatch):
    """Lo stesso elenco nell'elenco generale, nelle chat private e nella tua chat, senza lingua e in
    italiano; poi il pulsante del menu della chat torna sui comandi."""
    monkeypatch.setattr(notifier, "TOKEN", "123:abc")
    chiamate = []
    monkeypatch.setattr(notifier.requests, "post",
                        lambda url, json, timeout: chiamate.append((url.rsplit("/", 1)[1], json)) or _Risposta(200))
    assert notifier.imposta_menu(comandi.COMANDI, "42") is True
    menu = [(d["scope"]["type"], d.get("language_code", "")) for m, d in chiamate if m == "setMyCommands"]
    assert menu == [("default", ""), ("default", "it"), ("all_private_chats", ""), ("all_private_chats", "it"),
                    ("chat", ""), ("chat", "it")]
    elenco = [c["command"] for c in chiamate[0][1]["commands"]]
    assert elenco == [c for c, _ in comandi.COMANDI]
    assert all(d["commands"] == chiamate[0][1]["commands"] for m, d in chiamate if m == "setMyCommands")
    assert chiamate[4][1]["scope"] == {"type": "chat", "chat_id": "42"}
    assert chiamate[-1] == ("setChatMenuButton", {"chat_id": "42", "menu_button": {"type": "commands"}})


def test_imposta_menu_errori_nei_log_senza_token(monkeypatch, caplog):
    monkeypatch.setattr(notifier, "TOKEN", "123:segreto")

    def giu(url, **k):
        if "default" not in str(k["json"].get("scope")):
            raise notifier.requests.ConnectionError(f"impossibile raggiungere {url}")
        return _Risposta(200)
    monkeypatch.setattr(notifier.requests, "post", giu)
    assert notifier.imposta_menu(comandi.COMANDI, "42") is True       # l'elenco generale è a posto
    assert "segreto" not in caplog.text and "ConnectionError" in caplog.text
    monkeypatch.setattr(notifier.requests, "post", lambda *a, **k: _Risposta(400, testo="Bad Request"))
    assert notifier.imposta_menu(comandi.COMANDI) is False
    monkeypatch.setattr(notifier, "TOKEN", "")
    assert notifier.imposta_menu(comandi.COMANDI) is False


def test_lingua_breve():
    assert notifier.lingua_breve("it") == "it"
    assert notifier.lingua_breve("pt-BR") == "pt"
    assert notifier.lingua_breve(None) == "" and notifier.lingua_breve("1") == ""


# ── main: ascolto dei comandi ─────────────────────────────────────────────────
def _msg(uid, testo, chat="42", eta=timedelta(seconds=5)):
    return {"update_id": uid, "chat_id": chat, "testo": testo, "data": (ORA - eta).timestamp()}


def test_ciclo_comandi_solo_la_tua_chat_e_niente_comandi_vecchi(bot, monkeypatch):
    inviati = []
    monkeypatch.setitem(bot, "CHAT_ID", "42")
    monkeypatch.setitem(bot, "send_testo", lambda t, **k: inviati.append(t) or True)
    monkeypatch.setitem(bot, "leggi_messaggi", lambda offset: [
        _msg(10, "/aiuto"),
        _msg(11, "/aiuto", chat="999"),                           # altra chat: ignorata
        _msg(12, "/aiuto", eta=timedelta(minutes=30)),            # vecchio: ignorato
        _msg(13, "ciao"),                                         # non è un comando
    ])
    assert bot["ciclo_comandi"](None, ora=ORA) == 14
    assert inviati == [comandi.testo_aiuto()]


def test_gestori_rispondono_con_i_dati_del_bot(bot, monkeypatch):
    monkeypatch.setitem(bot, "get_last_price", lambda t: None)
    g = bot["gestori_comandi"]()
    assert set(g) == {c for c, _ in comandi.COMANDI}
    assert "Stato del bot" in g["stato"]("")
    assert "Posizioni teoriche aperte" in g["posizioni"]("")
    assert "Resoconto segnali — ultimi 30 giorni" in g["resoconto"]("30")
    assert "Agenda" in g["agenda"]("")


def test_ascolta_comandi_non_si_ferma(bot, monkeypatch):
    """Conflitto (deploy) ed errori: attende e riprova. Webhook attivo: si ferma con un errore nei log."""
    monkeypatch.setitem(bot, "imposta_menu", lambda c, chat=None: True)
    eventi = iter([bot["Conflitto"](), RuntimeError("rete"), bot["WebhookAttivo"]()])
    pause = []

    def ciclo(offset):
        raise next(eventi)
    monkeypatch.setitem(bot, "ciclo_comandi", ciclo)
    bot["ascolta_comandi"](pausa=pause.append)                     # ritorna al WebhookAttivo
    assert pause == [15, 10]


def test_interruttore(bot, monkeypatch):
    partiti = []
    monkeypatch.setitem(bot, "COMANDI_TELEGRAM", False)
    monkeypatch.setattr(bot["threading"], "Thread", lambda **k: partiti.append(k))
    bot["avvia_comandi"]()
    assert partiti == []


def test_invio_fallito_senza_token_nei_log(monkeypatch, caplog):
    """Anche l'invio dei messaggi (già esistente) non scrive il token nei log se Telegram è irraggiungibile."""
    monkeypatch.setattr(notifier, "TOKEN", "123:segreto")
    monkeypatch.setattr(notifier, "CHAT_ID", "42")
    monkeypatch.setattr(notifier, "API", "https://api.telegram.org/bot123:segreto/sendMessage")

    def giu(url, **k):
        raise notifier.requests.ConnectionError(f"impossibile raggiungere {url}")
    monkeypatch.setattr(notifier.requests, "post", giu)
    with caplog.at_level("ERROR"):
        assert notifier.send_testo("ciao") is False
    assert "ConnectionError" in caplog.text and "segreto" not in caplog.text


def test_menu_nella_lingua_della_tua_app(bot, monkeypatch):
    """Al primo messaggio in una lingua nuova il bot imposta il menu anche in quella lingua, una volta."""
    menu = []
    monkeypatch.setitem(bot, "CHAT_ID", "42")
    monkeypatch.setitem(bot, "LINGUE_MENU", {"", "it"})
    monkeypatch.setitem(bot, "send_testo", lambda t, **k: True)
    monkeypatch.setitem(bot, "imposta_menu", lambda c, chat, lingue: menu.append((chat, lingue)))
    messaggi = [dict(_msg(1, "/aiuto"), lingua="en"), dict(_msg(2, "/aiuto"), lingua="en"),
                dict(_msg(3, "/aiuto"), lingua="it"), dict(_msg(4, "/aiuto", chat="999"), lingua="de")]
    monkeypatch.setitem(bot, "leggi_messaggi", lambda offset: messaggi)
    bot["ciclo_comandi"](None, ora=ORA)
    assert menu == [("42", ("en",))]


def test_connessione_interrotta_solo_avviso(bot, monkeypatch, caplog):
    """Interruzioni brevi: WARNING, non contate dal buongiorno. Dal 5° tentativo fallito di fila:
    un solo ERROR, poi un messaggio quando Telegram torna raggiungibile."""
    import logging
    import buongiorno
    monkeypatch.setitem(bot, "imposta_menu", lambda c, chat=None: True)
    rete = bot["NonRaggiungibile"]("Telegram non raggiungibile (ConnectionError)")
    eventi = iter([rete] * 4 + [None] + [rete] * 6 + [None, bot["WebhookAttivo"]()])

    def ciclo(offset):
        e = next(eventi)
        if e is not None:
            raise e
        return offset
    monkeypatch.setitem(bot, "ciclo_comandi", ciclo)
    conta = buongiorno.ContaErrori()
    logging.getLogger().addHandler(conta)
    pause = []
    try:
        with caplog.at_level(logging.INFO):
            bot["ascolta_comandi"](pausa=pause.append)
    finally:
        logging.getLogger().removeHandler(conta)
    errori = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    assert errori[0] == "[comandi] Telegram non raggiungibile (ConnectionError): 5 tentativi falliti di fila"
    assert len(errori) == 2 and "webhook" in errori[1]                  # il secondo è quello del webhook
    avvisi = [r for r in caplog.records if r.levelno == logging.WARNING and "non raggiungibile" in r.getMessage()]
    assert len(avvisi) == 4 + 5
    assert sum("di nuovo raggiungibile" in r.getMessage() for r in caplog.records) == 1
    assert pause == [10] * 10
    assert conta.preleva() == 2                     # il buongiorno conta solo i 2 errori veri


# ── /pl ───────────────────────────────────────────────────────────────────────
def _segnali_pl():
    return [_rec(direzione="LONG", entry=7388.8, sl=7370.2, tp=7425.9, inviato=ORA.replace(hour=16, minute=17)),
            _rec(strategia="vwap_gold", ticker="GC=F", direzione="SHORT", entry=3670.6, sl=3699.6, tp=3612.5,
                 inviato=ORA - timedelta(days=3), esito="TARGET", uscita=3612.5),
            _rec(strategia="orb_cat", ticker="CAT", direzione="LONG", entry=588.0, sl=580.0, tp=604.0,
                 inviato=ORA - timedelta(hours=3)),
            _rec(strategia="orb_ant", ticker="ANT", inviato=ORA.replace(hour=17), ombra=True)]


def _pl(arg, prezzi=None):
    return comandi.testo_pl(arg, ORA, _segnali_pl(), NOMI, ({"^GSPC": 7395.0, "CAT": 590.0} if prezzi is None else prezzi).get,
                            {"^GSPC": 20, "GC=F": 20, "CAT": 5, "ANT": 5},
                            lambda t: 0.005 if t in ("CAT", "ANT") else 0.0)


def test_interpreta_pl():
    assert comandi.interpreta_pl("0,5") == (0.5, False, "", None)
    assert comandi.interpreta_pl("200$") == (200.0, True, "", None)
    assert comandi.interpreta_pl("$200 vwap") == (200.0, True, "vwap", None)
    assert comandi.interpreta_pl("200 $ cat") == (200.0, True, "cat", None)
    assert comandi.interpreta_pl("1.000,5 dollari") == (1000.5, True, "", None)
    assert comandi.interpreta_pl("0,5 ORB S&P") == (0.5, False, "orb s&p", None)
    for vuoto in ("", "abc", "#27"):
        assert comandi.interpreta_pl(vuoto)[0] is None                  # nessuna cifra
    for sbagliato in ("0", "-3", "1,2,3"):
        assert comandi.interpreta_pl(sbagliato)[0] == 0                 # cifra non valida
    assert comandi.interpreta_pl("0,5 #27") == (0.5, False, "", 27)
    assert comandi.interpreta_pl("#27 200$") == (200.0, True, "", 27)     # il numero non è l'importo


def test_pl_unita_e_margine():
    t = _pl("0,5")                       # l'ultimo inviato su Telegram (ANT è solo registro)
    assert "🟢 <b>ORB S&amp;P500 LONG</b> · inviato 16:17" in t
    assert "Quantità <b>0,5</b> · margine ≈ 185 $ (leva 20x)" in t
    assert "Allo stop: 7.370,20 → <b>−9,30 $</b>" in t
    assert "Al target: 7.425,90 → <b>+18,55 $</b>" in t
    assert "Ora: 7.395,00 → <b>+3,10 $</b> (+0,3 R)" in t
    assert "commissione" not in t
    t = _pl("200$")                      # 200 × 20 / 7388,8 = 0,541 → 0,54 per difetto
    assert "200,00 $ di margine ≈ <b>0,54 unità</b> (leva 20x)" in t and "−10,04 $" in t
    assert ("📦 <b>Su Revolut</b>\nQuantità <code>0.54</code>\nStop loss · Amount <code>10.04</code> $\n"
            "Take profit · Amount <code>20.03</code> $") in t
    t = _pl("4")                         # sotto i 100 $ con i centesimi, sopra arrotondato al dollaro
    assert "Stop loss · Amount <code>74.40</code> $" in t and "Take profit · Amount <code>148</code> $" in t


def test_pl_strategia_scelta_conclusa_e_commissione():
    t = _pl("0,5 vwap")
    assert "🔴 <b>VWAP Oro SHORT</b> · inviato 12/12 18:40" in t
    assert "Concluso · 🎯 target raggiunto: 3.612,50 → <b>+29,05 $</b>" in t and "Ora:" not in t
    assert "Su Revolut" not in t                         # concluso: niente da inserire
    t = _pl("2 cat")
    assert "ORB CAT LONG" in t and "Ora: 590,00 → <b>+4,00 $</b>" in t
    assert "commissione Revolut ≈ 5,88 $" in t           # 0,5% di 2 × 588
    assert "S&amp;P500" in _pl("1 orb s&p")
    assert "Nessun segnale per «kumo»" in _pl("1 kumo")
    assert "Ora:" not in _pl("1", prezzi={})             # prezzo non disponibile


def test_pl_senza_importo_e_ordine_limite():
    assert "<code>/pl 0,5</code>" in _pl("") and "<code>/pl 200$</code>" in _pl("0")
    assert "Nessun segnale per «ciao»" in _pl("ciao")
    seg = [_rec(strategia="vwap_gold", ticker="GC=F", direzione="LONG", entry=4300, sl=4290, tp=4320,
                ordine="limite")]
    t = comandi.testo_pl("1", ORA, seg, NOMI, lambda t: 4310, {"GC=F": 20}, lambda t: 0.0)
    assert "Ordine limite non ancora eseguito" in t and "Ora:" not in t
    seg[0].update(esito="NON ESEGUITO")
    t = comandi.testo_pl("1", ORA, seg, NOMI, lambda t: 4310, {}, lambda t: 0.0)
    assert "nessun guadagno né perdita" in t and "margine" not in t
    assert "Leva di questo strumento non nota" in comandi.testo_pl("100$", ORA, seg, NOMI, lambda t: None, {}, lambda t: 0.0)


def test_pl_per_numero():
    seg = _segnali_pl()
    seg[0]["numero"], seg[1]["numero"], seg[2]["numero"] = 12, 9, 11
    fai = lambda a: comandi.testo_pl(a, ORA, seg, NOMI, {"^GSPC": 7395.0}.get, {"^GSPC": 20, "GC=F": 20, "CAT": 5},
                                     lambda t: 0.0)
    assert "🔴 <b>VWAP Oro SHORT #9</b> · inviato 12/12 18:40" in fai("0,5 #9")
    assert "<b>ORB S&amp;P500 LONG #12</b>" in fai("0,5")                   # senza numero: l'ultimo
    assert fai("0,5 #99") == "Segnale #99 non trovato negli ultimi 30 giorni."
    assert "#" not in comandi.testo_posizioni(ORA, [_rec()], {}, [], NOMI, set(), {}.get).split("\n")[2]
    assert "<b>ORB S&amp;P500 SHORT #4</b>" in comandi.testo_posizioni(ORA, [_rec(numero=4)], {}, [], NOMI, set(), {}.get)


def test_pl_senza_cifra_usa_la_quantita_del_segnale():
    fai = lambda a, rischio: comandi.testo_pl(a, ORA, _segnali_pl(), NOMI, {"^GSPC": 7395.0}.get,
                                              {"^GSPC": 20, "GC=F": 20, "CAT": 5}, lambda t: 0.0, rischio)
    t = fai("", 40)                       # 40 / 18,6 punti = 2,15 unità, come nel blocco 📦
    assert "Quantità <b>2,15</b> (rischio 40 $) · margine ≈ 794 $ (leva 20x)" in t
    assert "Allo stop: 7.370,20 → <b>−39,99 $</b>" in t
    assert "VWAP Oro SHORT" in fai("vwap", 40) and "Quantità <b>1,38</b>" in fai("vwap", 40)
    assert "<code>/pl 0,5</code>" in fai("", 0)                          # senza RISCHIO_DOLLARI: l'aiuto


def _livelli_finti(s):
    return f"<pre>LIVELLI {s['entry']} {s['sl']} {s['tp']} future={s['prezzi_future']}</pre>\n"


def test_segnale_per_numero():
    seg = _segnali_pl()
    seg[0].update(numero=12, messaggio=812, scadenza=ORA.replace(hour=21, minute=45))
    seg[1].update(numero=9, chiuso=ORA - timedelta(days=3, hours=-2), r=1.95)
    seg[2].update(numero=11)
    fai = lambda a: comandi.testo_segnale(a, ORA, seg, NOMI, {"^GSPC": 7395.0}.get, _livelli_finti)
    t = fai("#12")
    assert t.startswith("🟢 <b>ORB S&amp;P500 LONG #12</b> · inviato 16:17")
    assert "LIVELLI 7388.8 7370.2 7425.9 future=False" in t
    assert "📍 Aperto · ora 7.395,00 (+0,3 R) · chiusura teorica entro le 21:45" in t
    assert t.rispondi_a == 812                           # in risposta al messaggio del segnale
    assert fai("") == fai("#12") and fai("12") == fai("#12")   # senza numero: l'ultimo
    t = fai("#9")
    assert "future=True" in t and "Concluso · 🎯 target raggiunto alle 12/12 20:40: 3.612,50 (+1,95 R)" in t
    assert "Oro: prezzi del future" in t and t.rispondi_a is None
    assert fai("#99") == "Segnale #99 non trovato negli ultimi 30 giorni."
    assert "<code>/segnale #27</code>" in fai("kumo")
    assert comandi.testo_segnale("", ORA, [], NOMI, {}.get, _livelli_finti) == "Nessun segnale negli ultimi 30 giorni."


def test_pl_e_risposta_lunga_mantengono_il_messaggio():
    seg = _segnali_pl(); seg[0]["messaggio"] = 812
    t = comandi.testo_pl("0,5", ORA, seg, NOMI, {}.get, {"^GSPC": 20}, lambda t: 0.0)
    assert t.rispondi_a == 812
    lunga = comandi.rispondi("/x", {"x": lambda a: comandi.Risposta("a" * 5000, 7)})
    assert len(lunga) < 4100 and lunga.rispondi_a == 7
