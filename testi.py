"""TESTI — numeri e durate scritti all'italiana, uguali in tutti i messaggi del bot.

    numero(-0.4)        -> "0,40" con il segno solo se richiesto: numero(-0.4, segno=True) -> "−0,40"
    erre(1.99)          -> "+1,99 R"   (risultati in R: segno sempre, spazio prima di R)
    prezzo(7388.8)      -> "7.388,80"  (punto per le migliaia; prezzo(0.5, 4, togli_zeri=True) -> "0,5")
    dollari(-9.3)       -> "−9,30 $"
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


def prezzo(x: float, dec: int = 2, togli_zeri: bool = False) -> str:
    """Punto per le migliaia e virgola per i decimali: 7.388,80. togli_zeri: senza gli zeri
    finali (quantità: 0,5 e non 0,5000)."""
    testo = f"{x:,.{dec}f}"
    if togli_zeri and dec:
        testo = testo.rstrip("0").rstrip(".")
    return testo.replace(",", "X").replace(".", ",").replace("X", ".")


def dollari(x: float) -> str:
    """"+18,55 $" / "−9,30 $": guadagno o perdita in dollari, sempre col segno."""
    return ("−" if x < 0 else "+") + prezzo(abs(x)) + " $"


def numero_segnale(d: dict) -> str:
    """" #27": numero del segnale inviato su Telegram (vuoto se non ne ha, es. solo registro)."""
    n = d.get("numero")
    return f" #{n}" if n else ""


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
