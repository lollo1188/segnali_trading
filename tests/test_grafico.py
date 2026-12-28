"""Immagine allegata ai segnali (grafico.py) e invio della foto (notifier.send_foto)."""
import pandas as pd

import grafico
import notifier
from strategies import candele_segnale

CANDELE = [[100 + i * 0.2, 100.6 + i * 0.2, 99.6 + i * 0.2, 100.3 + i * 0.2] for i in range(14)]


def _orb(**extra):
    sig = {"strategia": "🟢 ORB S&P500", "asset": "S&P 500", "timeframe": "15min",
           "direzione": "LONG", "entry": "102.90", "sl": "101.00", "tp": "107.65", "rr": "1:2.5",
           "candela": "16:45–17:00 CET", "chiudi_entro": "21:45", "candele": CANDELE}
    sig.update(extra)
    return sig


def test_disegna_png():
    png = grafico.disegna_segnale(_orb())
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) > 10_000


def test_disegna_oro_solo_distanze():
    sig = _orb(strategia="🟡 VWAP REVERSAL ORO", asset="Oro (future COMEX GC)", direzione="SHORT",
               entry="102.90", sl="104.20", tp="99.00", prezzi_future=True, ordine="limite")
    assert grafico.disegna_segnale(sig)[:4] == b"\x89PNG"


def test_niente_immagine_senza_candele_o_livelli():
    assert grafico.disegna_segnale(_orb(candele=[])) is None
    assert grafico.disegna_segnale(_orb(sl=None)) is None
    assert grafico.disegna_segnale(_orb(sl="102.90")) is None          # rischio zero


def test_sottotitolo():
    assert grafico.sottotitolo(_orb()) == "S&P 500 · candela delle 16:45 · R:R 1:2.5 · chiudi entro le 21:45"
    oro = _orb(asset="Oro (future COMEX GC)", ordine="limite", rr="1:3.0")
    assert grafico.sottotitolo(oro) == "Oro · candela delle 16:45 · R:R 1:3.0 · ordine limite valido 1 ora"
    kumo = _orb(timeframe="4H (swing)", rr="1:2")
    assert grafico.sottotitolo(kumo).endswith("swing, può restare aperto la notte")


def test_candele_segnale_fino_alla_candela_del_segnale():
    idx = pd.date_range("2026-12-11 15:30", periods=20, freq="15min", tz="Europe/Rome")
    df = pd.DataFrame({"Open": range(20), "High": range(1, 21), "Low": range(20), "Close": range(20)},
                      index=idx, dtype=float)
    c = candele_segnale(df, idx[-2])                     # [-1] è la candela in formazione
    assert len(c) == 14 and c[-1] == [18.0, 19.0, 18.0, 18.0] and c[0][0] == 5.0


def test_send_foto(monkeypatch):
    chiamate = []

    class Risposta:
        status_code = 200
        text = "ok"

    monkeypatch.setattr(notifier, "TOKEN", "t")
    monkeypatch.setattr(notifier, "CHAT_ID", "42")
    monkeypatch.setattr(notifier.requests, "post", lambda url, **k: chiamate.append((url, k)) or Risposta())
    assert notifier.send_foto(b"png") is True
    url, k = chiamate[0]
    assert url.endswith("/sendPhoto") and k["data"] == {"chat_id": "42"}
    assert k["files"]["photo"] == ("segnale.png", b"png", "image/png")


def _testi(monkeypatch, sig):
    """Testi scritti nell'immagine del segnale."""
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.axes import Axes
    scritti = []
    originale = Axes.text
    monkeypatch.setattr(Axes, "text", lambda self, x, y, s, *a, **k: scritti.append(s) or originale(self, x, y, s, *a, **k))
    assert grafico.disegna_segnale(sig) is not None
    return scritti


def test_percentuale_sotto_le_distanze(monkeypatch):
    """Sotto stop e target la distanza in % (opzione "Distance" di Revolut); per l'oro senza livello."""
    t = _testi(monkeypatch, _orb(entry="7007.00", sl="6983.00", tp="7067.00",
                                 candele=[[7000, 7008, 6995, 7005]] * 14))
    assert "0.34% · → 6983.00" in t and "0.86% · → 7067.00" in t
    t = _testi(monkeypatch, _orb(entry="4200.00", sl="4189.50", tp="4218.40", prezzi_future=True,
                                 candele=[[4195, 4202, 4190, 4199]] * 14))
    assert "0.25%" in t and "0.44%" in t and not any("4189.50" in s for s in t)
    assert "Distance" in grafico.PIEDE_YAHOO and "Distance" in grafico.PIEDE_FUTURE


def test_send_documento(monkeypatch):
    chiamate = []

    class Risposta:
        status_code = 200
        text = "ok"

    monkeypatch.setattr(notifier, "TOKEN", "t")
    monkeypatch.setattr(notifier, "CHAT_ID", "42")
    monkeypatch.setattr(notifier.requests, "post", lambda url, **k: chiamate.append((url, k)) or Risposta())
    assert notifier.send_documento("dati.zip", b"zip", "💾 copia") is True
    url, k = chiamate[0]
    assert url.endswith("/sendDocument") and k["data"]["caption"] == "💾 copia"
    assert k["files"]["document"] == ("dati.zip", b"zip", "application/zip")
