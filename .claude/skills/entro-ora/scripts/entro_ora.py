"""
Posso ancora entrare su questo segnale?

Rigioca la posizione teorica del segnale con le stesse regole del registro del bot
(registro._valuta_uno: stop, target, ordine limite, chiusura forzata) sulle candele Yahoo
già chiuse, guarda anche la candela in corso e, se il segnale è ancora valido, calcola
stop e target dal prezzo attuale, il nuovo rapporto rischio/guadagno e la quantità per
un rischio fisso.

Uso, dalla cartella del repository:
  python3 .claude/skills/entro-ora/scripts/entro_ora.py STRATEGIA DIREZIONE ENTRY STOP TARGET \
      --inviato "2026-12-18 09:27" [--prezzo 4321.5] [--rischio 60]

Oro (il messaggio dà solo le distanze dall'ingresso, prezzi del future):
  python3 .claude/skills/entro-ora/scripts/entro_ora.py london_sweep LONG auto -7.10 +17.75 \
      --distanze --inviato "2026-12-18 09:27"
  ENTRY "auto" = chiusura della candela del segnale (come fa il bot per l'oro);
  --distanze: STOP e TARGET sono le distanze con segno, come nel messaggio.

STRATEGIA è la chiave di strategie_config.STRATEGIE (es. orb_sp500, london_sweep, vwap_gold).
--inviato: ora italiana del messaggio (default: adesso). --prezzo: prezzo che vedi su Revolut
(default: ultimo prezzo Yahoo). --rischio: dollari da rischiare (per la quantità).
"""
import argparse
import html
import os
import sys
from datetime import datetime

import pandas as pd

sys.path.insert(0, os.getcwd())
import registro                     # noqa: E402
from esiti import esito_candela     # noqa: E402
from strategie_config import STRATEGIE  # noqa: E402
from strategies import get_data     # noqa: E402

ROME = registro.ROME_TZ
METÀ_STRADA = 0.5       # oltre metà strada verso il target il segnale non conviene più
RR_MINIMO = 1.0         # rapporto guadagno/rischio minimo entrando ora
MARGINE_MIN = 30        # minuti minimi prima della chiusura forzata


def main():
    p = argparse.ArgumentParser()
    p.add_argument("strategia", choices=sorted(STRATEGIE))
    p.add_argument("direzione", type=str.upper, choices=["LONG", "SHORT"])
    p.add_argument("entry", help='prezzo d\'ingresso, oppure "auto" (chiusura della candela del segnale)')
    p.add_argument("stop", type=float)
    p.add_argument("target", type=float)
    p.add_argument("--inviato", help='ora italiana del messaggio, "AAAA-MM-GG HH:MM"')
    p.add_argument("--prezzo", type=float, help="prezzo attuale su Revolut")
    p.add_argument("--rischio", type=float, help="dollari da rischiare")
    p.add_argument("--distanze", action="store_true", help="STOP e TARGET sono distanze dall'ingresso")
    a = p.parse_args()
    if a.entry.lower() == "auto" and not a.distanze:
        sys.exit('Con ENTRY "auto" servono le distanze: aggiungi --distanze.')

    s = STRATEGIE[a.strategia]
    if s.chiusura == "giornaliera":
        sys.exit("Ritracciamento: segue i messaggi serali MANTIENI / ESCI / STOP, non questa verifica.")
    ora = datetime.now(ROME)
    inviato = ROME.localize(datetime.strptime(a.inviato, "%Y-%m-%d %H:%M")) if a.inviato else ora
    passo = registro.durata_candela(a.strategia)
    df = get_data(s.ticker, "60d" if s.candele == "15m" else "3mo", s.candele)
    if df is None:
        sys.exit("Dati Yahoo non disponibili: riprova tra qualche minuto.")
    fini = df.index + passo
    fini = fini[fini <= inviato]
    if len(fini) == 0:
        sys.exit("Nessuna candela Yahoo prima dell'ora del messaggio: controlla --inviato.")
    fine = fini.max().to_pydatetime()                    # fine dell'ultima candela chiusa all'invio
    if a.entry.lower() == "auto":
        a.entry = round(float(df.loc[fine - passo, "Close"]), 2)
    else:
        a.entry = float(a.entry.replace(",", "."))
    if a.distanze:
        a.stop, a.target = round(a.entry + a.stop, 2), round(a.entry + a.target, 2)
    rec = {"strategia": a.strategia, "direzione": a.direzione, "entry": a.entry, "sl": a.stop,
           "tp": a.target, "candela_fine": fine, "inviato": inviato,
           "scadenza": registro._scadenza(a.strategia, fine), "esito": None}
    if a.strategia == "vwap_gold":                       # ordine limite valido 60 minuti
        rec.update(ordine="limite", limite_fine=inviato + pd.Timedelta(minutes=60))
    d = 1 if a.direzione == "LONG" else -1
    oro = s.ticker.endswith("=F")
    print(f"{html.unescape(s.breve)} {a.direzione} delle {inviato:%d/%m %H:%M} · entry {a.entry} · stop {a.stop} · target {a.target}")
    print(f"Ultimo dato Yahoo: candela delle {df.index[-1]:%d/%m %H:%M} ({s.ticker})")

    if registro._valuta_uno(rec, df, ora):
        quando = f" nella candela delle {rec['toccato']:%d/%m %H:%M}" if rec.get("toccato") else ""
        r = f" · risultato teorico {rec['r']:+.2f} R" if rec.get("r") is not None else ""
        print(f"\nESITO: NON ENTRARE · segnale concluso: {rec['esito']}{quando}{r}")
        return

    ultimo = float(df["Close"].iloc[-1])
    in_corso = df[df.index + passo > ora]                            # candela non ancora chiusa
    if len(in_corso) and esito_candela(float(in_corso["High"].max()), float(in_corso["Low"].min()), d,
                                       a.stop, a.target):
        print("\nESITO: NON ENTRARE · la candela in corso ha già toccato stop o target "
              "(da confermare alla sua chiusura)")
        return
    if rec.get("ordine") == "limite" and rec.get("eseguito") is None:
        print(f"\nOrdine limite non ancora eseguito: valido fino alle {rec['limite_fine']:%H:%M}.")
        print(f"ESITO: OK SOLO COME ORDINE LIMITE a {a.entry} (stop {a.stop}, target {a.target}), non a mercato.")
        return

    prezzo = a.prezzo if (a.prezzo is not None and not oro) else ultimo
    rischio_pt = (prezzo - a.stop) * d
    guadagno_pt = (a.target - prezzo) * d
    strada = (prezzo - a.entry) * d / abs(a.target - a.entry)
    minuti = (rec["scadenza"] - ora).total_seconds() / 60
    print(f"\nPrezzo usato: {prezzo:.2f}" + (" (future Yahoo: su Revolut usa le distanze)" if oro else ""))
    motivi = []
    if rischio_pt <= 0:
        motivi.append("il prezzo è già oltre lo stop")
    elif guadagno_pt <= 0:
        motivi.append("il prezzo è già oltre il target")
    else:
        rr = guadagno_pt / rischio_pt
        print(f"Stop   -{rischio_pt:.2f} ({rischio_pt / prezzo * 100:.2f}%) → {a.stop}")
        print(f"Target +{guadagno_pt:.2f} ({guadagno_pt / prezzo * 100:.2f}%) → {a.target}")
        print(f"Rapporto guadagno/rischio entrando ora: {rr:.2f} (segnale: "
              f"{abs(a.target - a.entry) / abs(a.entry - a.stop):.2f})")
        print(f"Strada già fatta verso il target: {strada * 100:.0f}%")
        if strada >= METÀ_STRADA:
            motivi.append(f"ha già fatto più di metà strada verso il target ({strada * 100:.0f}%)")
        if rr < RR_MINIMO:
            motivi.append(f"guadagno/rischio sotto {RR_MINIMO:.0f} ({rr:.2f})")
        if a.rischio:
            print(f"Quantità per rischiare {a.rischio:.0f} $: {a.rischio / rischio_pt:.2f} unità "
                  "(se 1 unità vale 1 $ per punto: verifica con Amount nella schermata dello stop)")
    if s.chiusura != "swing":
        print(f"Chiusura forzata alle {rec['scadenza']:%H:%M} (tra {minuti:.0f} minuti)")
        if minuti < MARGINE_MIN:
            motivi.append(f"mancano meno di {MARGINE_MIN} minuti alla chiusura forzata")
    if motivi:
        print("\nESITO: MEGLIO NON ENTRARE · " + "; ".join(motivi))
    else:
        print("\nESITO: PUOI ENTRARE con lo stop e il target del segnale (distanze sopra)")


if __name__ == "__main__":
    main()
