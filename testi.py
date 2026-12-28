"""TESTI — numeri e durate scritti all'italiana, uguali in tutti i messaggi del bot.

    numero(-0.4)        -> "0,40" con il segno solo se richiesto: numero(-0.4, segno=True) -> "−0,40"
    erre(1.99)          -> "+1,99 R"   (risultati in R: segno sempre, spazio prima di R)
    durata(da, a)       -> "3 giorni e 4 ore", "1 ora", "45 minuti"
Il meno è quello tipografico (−), più leggibile su Telegram del trattino.
"""
from datetime import datetime


def numero(x: float, dec: int = 2, segno: bool = False) -> str:
    """Virgola decimale; con segno=True anche il + per i positivi."""
    testo = f"{x:+.{dec}f}" if segno else f"{x:.{dec}f}"
    return testo.replace(".", ",").replace("-", "−")


def erre(x: float, dec: int = 2) -> str:
    """Risultato in R: "+1,99 R", "−1,05 R"."""
    return f"{numero(x, dec, segno=True)} R"


def durata(da: datetime, a: datetime) -> str:
    """Tempo trascorso, in parole: giorni e ore, oppure ore, oppure minuti."""
    sec = max(0, (a - da).total_seconds())
    giorni, ore, minuti = int(sec // 86400), int(sec % 86400 // 3600), int(sec // 60)
    if giorni:
        return (f"{giorni} giorn{'o' if giorni == 1 else 'i'}"
                + (f" e {ore} or{'a' if ore == 1 else 'e'}" if ore else ""))
    if ore:
        return f"{ore} or{'a' if ore == 1 else 'e'}"
    return f"{minuti} minut{'o' if minuti == 1 else 'i'}"
