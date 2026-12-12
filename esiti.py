"""
ESITO TEORICO DI UN SEGNALE — regole comuni a registro (resoconto del sabato) e backtest.

 - esito_candela: stop o target toccati in una candela (lo stop conta per primo, prudente);
 - esegui_limite: ordine limite al prezzo del segnale su una candela (VWAP Oro);
 - costo_in_r: costo in % del prezzo espresso in R.
Così l'R del registro e l'R atteso dal backtest seguono per costruzione le stesse regole.
"""
from typing import Optional


def esito_candela(alto: float, basso: float, direzione: int, sl: float, tp: float) -> Optional[tuple]:
    """("stop", sl) | ("target", tp) | None. Se la candela tocca entrambi conta lo stop."""
    if direzione == 1:
        if basso <= sl:
            return "stop", sl
        if alto >= tp:
            return "target", tp
    else:
        if alto >= sl:
            return "stop", sl
        if basso <= tp:
            return "target", tp
    return None


def esegui_limite(apertura: float, alto: float, basso: float, direzione: int,
                  entry: float, sl: float, tp: float) -> Optional[tuple]:
    """Ordine limite all'entry, valutato su una candela.
     - ("eseguito", prezzo, stop_subito): il prezzo torna all'entry (il limite si esegue su un
       ritorno). Prezzo = apertura se apre già oltre il limite (meglio), altrimenti l'entry.
       stop_subito = la stessa candela tocca anche lo stop (prudente: il target conta solo
       dalla candela dopo, perché stop e target si mettono dopo l'esecuzione);
     - ("mancato", None, False): tocca prima il target, senza esecuzione;
     - None: ancora in attesa."""
    contrario = basso if direzione == 1 else alto
    favorevole = alto if direzione == 1 else basso
    if (contrario - entry) * direzione <= 0:
        prezzo = apertura if (apertura - entry) * direzione < 0 else entry
        return "eseguito", prezzo, (contrario - sl) * direzione <= 0
    if (favorevole - tp) * direzione >= 0:
        return "mancato", None, False
    return None


def costo_in_r(costo_pct: float, prezzo: float, rischio: float) -> float:
    """Costo in % del valore (spread, commissione, finanziamento) espresso in R."""
    return costo_pct * prezzo / rischio
