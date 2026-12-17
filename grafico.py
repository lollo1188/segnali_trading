"""GRAFICO — immagine allegata ai segnali di entrata (dopo il messaggio di testo).

A sinistra le ultime candele fino a quella del segnale, con la zona rossa del rischio e
quella verde del target; a destra le distanze dall'ingresso scritte grandi, all'altezza
dei livelli, sotto la stessa distanza in % (opzione "Distance" di Revolut) e il livello;
in fondo, in evidenza, come usare i prezzi su Revolut.

matplotlib si carica solo al primo disegno (il bot senza segnali non usa memoria in più).
Il messaggio di testo parte sempre prima: se il disegno fallisce, il segnale è già arrivato.
"""
import io
import logging
from typing import Optional

logger = logging.getLogger(__name__)

SFONDO, TESTO, TENUE = "#17212b", "#e6edf3", "#7d8b99"
VERDE, ROSSO, BLU, GIALLO = "#2ecc71", "#ff5c5c", "#4ea8ff", "#ffd166"
FASCIA = "#24384a"

PIEDE_YAHOO = "Prezzi Yahoo: su Revolut usa livello, distanza o % (Distance)"
PIEDE_FUTURE = "Oro: distanza o % (Distance) dal tuo prezzo su Revolut"


def _nome(signal: dict) -> str:
    """Nome della strategia senza l'emoji iniziale (come nel titolo del messaggio)."""
    nome = signal.get("strategia", "")
    if nome[:1] and not nome[:1].isalnum():
        nome = nome.split(" ", 1)[-1]
    return nome


def sottotitolo(signal: dict) -> str:
    """Asset · candela · R:R · chiusura (o validità dell'ordine limite, o swing)."""
    parti = []
    asset = signal.get("asset", "")
    if asset:
        parti.append(asset.split(" (")[0])
    if signal.get("candela"):
        parti.append(f"candela delle {signal['candela'].split('–')[0].strip()}")
    if signal.get("rr"):
        parti.append(f"R:R {signal['rr']}")
    tf = signal.get("timeframe", "")
    if signal.get("ordine") == "limite":
        minuti = signal.get("limite_minuti", 60)
        parti.append("ordine limite valido 1 ora" if minuti == 60 else f"ordine limite valido {minuti} min")
    elif "4H" in tf or "1H" in tf:
        parti.append("swing, può restare aperto la notte")
    else:
        parti.append(f"chiudi entro le {signal.get('chiudi_entro', '21:45')}")
    return " · ".join(parti)


def _sparsi(ys, minimo):
    """Posizioni delle etichette: vicine al livello ma distanti almeno `minimo` tra loro."""
    ordine = sorted(range(len(ys)), key=lambda i: ys[i])
    pos = list(ys)
    for k in range(1, len(ordine)):
        a, b = ordine[k - 1], ordine[k]
        if pos[b] - pos[a] < minimo:
            pos[b] = pos[a] + minimo
    return pos


def disegna_segnale(signal: dict) -> Optional[bytes]:
    """PNG del segnale, o None se mancano livelli o candele."""
    try:
        entry, sl, tp = float(signal["entry"]), float(signal["sl"]), float(signal["tp"])
    except (KeyError, TypeError, ValueError):
        return None
    candele = signal.get("candele") or []
    if not candele or entry == sl:
        return None

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    is_long = signal.get("direzione") == "LONG"
    solo_distanze = bool(signal.get("prezzi_future"))
    base = entry if solo_distanze else 0.0

    def y(v):
        return v - base

    fig = plt.figure(figsize=(8, 4.5), dpi=150)
    try:
        fig.patch.set_facecolor(SFONDO)
        # titolo: direzione colorata + nome, sotto il riepilogo
        t = fig.text(0.04, 0.92, "LONG" if is_long else "SHORT", color=VERDE if is_long else ROSSO,
                     fontsize=20, fontweight="bold", va="center")
        fig.canvas.draw()
        bb = t.get_window_extent().transformed(fig.transFigure.inverted())
        fig.text(bb.x1 + 0.012, 0.92, f"· {_nome(signal)}", color=TESTO, fontsize=18,
                 fontweight="bold", va="center")
        fig.text(0.04, 0.845, sottotitolo(signal), color=TENUE, fontsize=11, va="center")

        # grafico semplice: candele + zone di rischio e target
        ax = fig.add_axes([0.03, 0.15, 0.5, 0.63])
        ax.set_facecolor(SFONDO)
        ax.axis("off")
        n = len(candele)
        fine = n + 3
        ax.add_patch(Rectangle((n - 0.5, min(y(entry), y(sl))), fine - n + 0.5, abs(entry - sl),
                               color=ROSSO, alpha=0.28, lw=0))
        ax.add_patch(Rectangle((n - 0.5, min(y(entry), y(tp))), fine - n + 0.5, abs(tp - entry),
                               color=VERDE, alpha=0.24, lw=0))
        for i, (o, h, lo, c) in enumerate(candele):
            col = VERDE if c >= o else ROSSO
            ax.plot([i, i], [y(lo), y(h)], color=col, lw=1.2)
            ax.add_patch(Rectangle((i - 0.35, min(y(o), y(c))), 0.7, max(abs(c - o), 1e-9),
                                   color=col, lw=0))
        for v, col in ((tp, VERDE), (entry, BLU), (sl, ROSSO)):
            ax.plot([n - 0.5, fine + 0.6], [y(v), y(v)], color=col, lw=2.5)
        ax.set_xlim(-1, fine + 0.6)
        basso = min(min(c[2] for c in candele), sl, tp)
        alto = max(max(c[1] for c in candele), sl, tp)
        margine = (alto - basso) * 0.04 or 1.0
        ax.set_ylim(y(basso) - margine, y(alto) + margine)
        altezza = ax.get_ylim()[1] - ax.get_ylim()[0]

        # colonna destra: distanze grandi all'altezza dei livelli (distanziate se vicine)
        col_dx = fig.add_axes([0.55, 0.15, 0.43, 0.63])
        col_dx.set_ylim(ax.get_ylim())
        col_dx.set_xlim(0, 1)
        col_dx.axis("off")
        righe = [(tp, VERDE, "TARGET"), (entry, BLU, "ENTRA"), (sl, ROSSO, "STOP")]
        pos = _sparsi([y(v) for v, _, _ in righe], altezza * 0.17)
        for (v, col, etichetta), p in zip(righe, pos):
            col_dx.plot([-0.02, 0.0], [y(v), p], color=col, lw=1)
            col_dx.text(0.02, p, etichetta, color=col, fontsize=13, fontweight="bold", va="center")
            if etichetta == "ENTRA":
                if solo_distanze:
                    col_dx.text(0.36, p, "al tuo prezzo", color=col, fontsize=13, fontweight="bold",
                                va="center")
                else:
                    col_dx.text(0.36, p, f"{entry:.2f}", color=col, fontsize=20, fontweight="bold",
                                va="center", family="monospace")
            else:
                col_dx.text(0.36, p, f"{v - entry:+.2f}", color=col, fontsize=22, fontweight="bold",
                            va="center", family="monospace")
                perc = f"{abs(v - entry) / entry * 100:.2f}%"     # per "Distance" su Revolut
                sotto = perc if solo_distanze else f"{perc} · → {v:.2f}"
                col_dx.text(0.36, p - altezza * 0.075, sotto, color=TENUE, fontsize=11,
                            va="center", family="monospace")

        # piede in evidenza: fascia chiara a tutta larghezza, testo giallo
        fig.patches.append(Rectangle((0, 0), 1, 0.1, transform=fig.transFigure, color=FASCIA,
                                     lw=0, zorder=0))
        fig.patches.append(Rectangle((0, 0), 0.012, 0.1, transform=fig.transFigure, color=GIALLO,
                                     lw=0, zorder=1))
        fig.text(0.04, 0.05, PIEDE_FUTURE if solo_distanze else PIEDE_YAHOO, color=GIALLO,
                 fontsize=13.5, fontweight="bold", va="center")

        buf = io.BytesIO()
        fig.savefig(buf, format="png", facecolor=SFONDO)
        return buf.getvalue()
    finally:
        plt.close(fig)
