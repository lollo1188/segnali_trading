"""
ELENCO DEI CFD REVOLUT DA UNA REGISTRAZIONE DELLO SCHERMO

Revolut non pubblica l'elenco dei CFD e non ha un'API per leggerlo. Questo script lo
ricava da video in cui si scorre una lista dell'app (es. "Shares CFDs", "ETFs CFDs"):
 1. estrae 2 fotogrammi al secondo e ritaglia la colonna dei nomi (ffmpeg);
 2. legge il testo con l'OCR (Tesseract);
 3. ogni voce dell'app è "Nome" + "TICKER:CFD": unisce le letture di tutti i fotogrammi,
    tiene il ticker letto più spesso per ogni nome e scarta le letture sporche;
 4. controlla su Yahoo che ogni ticker abbia dati (colonna yahoo_ok) e corregge gli
    errori tipici dell'OCR (I letta come 1 o persa all'inizio: IYW -> YW).

Uso (serve ffmpeg e tesseract: apt-get install ffmpeg tesseract-ocr):
    python strumenti/cfd_da_video.py --categoria Azioni azioni.mp4 \
        --categoria ETF etf.mp4 --uscita data/cfd_revolut.csv

Le voci aggiunte a mano (materie prime, indici, obbligazioni: poche, da screenshot) sono
in MANUALI qui sotto e vengono sempre incluse.

⚠️ L'app mostra al massimo 1.000 voci per lista: per una lista più lunga registra due
   video con ordinamento opposto (es. "1D Price Change" decrescente e crescente) e passali
   entrambi con la stessa categoria: le voci vengono unite.
⚠️ Il video deve iniziare in cima alla lista e va scorso a velocità costante: ogni riga
   deve restare visibile in almeno 2 fotogrammi (mezzo secondo).
"""

import argparse
import collections
import csv
import glob
import logging
import os
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, Iterable, List, Optional, Tuple

# Ritaglio della colonna dei nomi su un video 360x800 (proporzioni dell'app Android):
# x da 50 a 272, y da 60 a 750. Per video a risoluzione diversa si scala in proporzione.
RITAGLIO = (50 / 360, 60 / 800, 222 / 360, 690 / 800)

TICKER = re.compile(r"([A-Z0-9][A-Z0-9.\-]{0,9})\s*:?\s*CFD\b")

# Strumenti con pochi CFD, trascritti dagli screenshot (8/12/2026).
# (categoria, nome Revolut, ticker Revolut, ticker Yahoo)
MANUALI = [
    ("Materie prime", "Natural Gas", "NGAS", "NG=F"),
    ("Materie prime", "Gasoline", "RB", "RB=F"),
    ("Materie prime", "Low Sulphur Gasoil", "LSGO", ""),          # non disponibile su Yahoo
    ("Materie prime", "Heating Oil", "HO", "HO=F"),
    ("Materie prime", "Crude Oil West Texas", "WTI.", "CL=F"),
    ("Materie prime", "Crude Oil Brent", "BRENT", "BZ=F"),
    ("Materie prime", "Lumber", "LUMB", "LBR=F"),
    ("Materie prime", "Gold", "XAU", "GC=F"),
    ("Materie prime", "Silver", "XAG", "SI=F"),
    ("Materie prime", "Platinum", "XPT", "PL=F"),
    ("Materie prime", "Palladium", "XPD", "PA=F"),
    ("Indici", "Nasdaq 100", "NDQ100", "^NDX"),
    ("Indici", "US 30", "US30", "^DJI"),
    ("Indici", "S&P 500", "SPX500", "^GSPC"),
    ("Indici", "US Small Cap 2000", "RUT", "^RUT"),
    ("Obbligazioni", "US T-Bond", "US", "ZB=F"),
    ("Obbligazioni", "US T-Note 10 YR", "US10YR", "ZN=F"),
]

# Ticker Revolut diversi da quelli di Yahoo (società rinominate o fuse)
YAHOO_DIVERSO = {"BGNE": "ONC", "ZI": "GTM", "SPLG": "SPYM", "BCH1": "BCH"}

# Correzioni verificate a mano di letture OCR sbagliate (lettura -> ticker giusto)
CORREZIONI_OCR = {"BAL": "BAI", "NWEL": "NWFL", "WERD": "WFRD", "MFIL": "MFI", "NUG": None}


# ── 1-2. Fotogrammi e OCR ─────────────────────────────────────────────────────
def _dimensioni(video: str) -> Tuple[int, int]:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height", "-of", "csv=p=0", video],
                         capture_output=True, text=True, check=True).stdout.strip()
    w, h = out.split(",")[:2]
    return int(w), int(h)


def ocr_video(video: str, cartella: str, fps: int = 2) -> List[str]:
    """Testo letto in ogni fotogramma, in ordine."""
    w, h = _dimensioni(video)
    x, y, cw, ch = (int(RITAGLIO[0] * w), int(RITAGLIO[1] * h), int(RITAGLIO[2] * w), int(RITAGLIO[3] * h))
    os.makedirs(cartella, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", video, "-vf",
                    f"fps={fps},crop={cw}:{ch}:{x}:{y},scale=888:-1:flags=lanczos,format=gray,negate",
                    os.path.join(cartella, "%05d.png")], check=True)
    immagini = sorted(glob.glob(os.path.join(cartella, "*.png")))
    env = dict(os.environ, OMP_THREAD_LIMIT="1")     # senza: i processi paralleli si bloccano a vicenda

    def leggi(p):
        return subprocess.run(["tesseract", p, "-", "--psm", "6"], capture_output=True,
                              text=True, env=env).stdout
    with ThreadPoolExecutor(max_workers=os.cpu_count() or 2) as ex:
        return list(ex.map(leggi, immagini))


# ── 3. Unione delle letture ───────────────────────────────────────────────────
def pulisci_nome(n: str) -> str:
    """Toglie i pezzi di logo letti dall'OCR prima del nome ('©', '>', '4', 'op'...)."""
    n = re.sub(r"^.*?:\s*[‘']?CFD\W*", "", n)
    tok = n.split()
    while tok and re.fullmatch(r"\d\)?|[\W_]+|[a-z]{1,4}|[A-Z]", tok[0]) \
            and not (tok[0] == "T" and len(tok) > 1 and tok[1] == "Rowe"):
        tok.pop(0)
    return " ".join(tok).replace("“", "").replace(" ~ ", " ").strip()


def _chiave(n: str) -> str:
    return re.sub(r"[^a-z0-9]", "", n.lower())


def coppie_da_testo(testi: Iterable[str]) -> List[Tuple[str, str]]:
    """(ticker, nome) per ogni voce letta in ogni fotogramma (con ripetizioni)."""
    coppie = []
    for testo in testi:
        sopra: List[str] = []
        for riga in (r.strip() for r in testo.splitlines()):
            if not riga:
                continue
            m = TICKER.search(riga)
            if m and m.end() >= len(riga) - 2:
                nome = pulisci_nome(" ".join(sopra))
                coppie.append((m.group(1), "" if "CFDs" in nome else nome))
                sopra = []
            elif "CFDs" in riga:
                sopra = []
            else:
                sopra = (sopra + [riga])[-2:]                 # nomi su al massimo 2 righe
    return coppie


def unisci(coppie: List[Tuple[str, str]]) -> List[Tuple[str, str, int]]:
    """Una voce per nome: (ticker più letto, nome, n. letture), nell'ordine dell'app.
    Le voci senza nome (es. tagliate in cima) restano solo se il ticker non c'è già."""
    per_nome: Dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    nome_di, ordine, senza_nome = {}, {}, collections.Counter()
    for i, (t, n) in enumerate(coppie):
        if not n:
            senza_nome[t] += 1
            continue
        k = _chiave(n)
        per_nome[k][t] += 1
        nome_di.setdefault(k, n)
        ordine.setdefault(k, i)
    voci = []
    for k in sorted(per_nome, key=ordine.get):
        t, _ = per_nome[k].most_common(1)[0]
        voci.append((t, nome_di[k], sum(per_nome[k].values())))
    noti = {t for t, _, _ in voci}
    # senza nome: solo la prima voce della lista, tagliata dall'intestazione (letta più volte)
    voci += [(t, "", c) for t, c in senza_nome.items() if t not in noti and c >= 4]
    return voci


# ── 4. Controllo su Yahoo ─────────────────────────────────────────────────────
def _ha_dati(tickers: List[str]) -> Dict[str, bool]:
    import yfinance as yf
    logging.getLogger("yfinance").setLevel(logging.CRITICAL)
    esito = {}
    for i in range(0, len(tickers), 200):
        blocco = tickers[i:i + 200]
        df = yf.download(blocco, period="5d", interval="1d", progress=False, group_by="ticker",
                         auto_adjust=True, threads=True)
        for t in blocco:
            try:
                esito[t] = bool(df[t]["Close"].dropna().shape[0]) if len(blocco) > 1 \
                    else bool(df["Close"].dropna().shape[0])
            except Exception:
                esito[t] = False
    return esito


def candidati_ocr(t: str) -> List[str]:
    """Correzioni tipiche dell'OCR per un ticker senza dati: I persa all'inizio o letta come 1,
    I finale letta come L."""
    c = ["I" + t, t.replace("1", "I"), "I" + t.replace("1", "I")]
    if t.endswith("L"):
        c.append(t[:-1] + "I")
    return [x for x in dict.fromkeys(c) if x != t]


def collega_yahoo(voci: List[Tuple[str, str, str]]) -> List[dict]:
    """voci: (categoria, nome, ticker letto). Restituisce le righe del CSV."""
    righe = []
    for cat, nome, t in voci:
        if t in CORREZIONI_OCR:
            if CORREZIONI_OCR[t] is None:
                righe.append({"categoria": cat, "nome": nome, "ticker_revolut": t, "ticker_yahoo": ""})
                continue
            t = CORREZIONI_OCR[t]
        righe.append({"categoria": cat, "nome": nome, "ticker_revolut": t,
                      "ticker_yahoo": YAHOO_DIVERSO.get(t, t.replace(".", "-"))})
    ok = _ha_dati(sorted({r["ticker_yahoo"] for r in righe if r["ticker_yahoo"]}))
    # Ticker senza dati: prova le correzioni dell'OCR non già presenti nella lista
    presenti = {r["ticker_revolut"] for r in righe}
    mancanti = [r for r in righe if r["ticker_yahoo"] and not ok.get(r["ticker_yahoo"])]
    prove = sorted({c for r in mancanti for c in candidati_ocr(r["ticker_revolut"]) if c not in presenti})
    ok_prove = _ha_dati(prove) if prove else {}
    doppioni = set()
    for r in mancanti:
        if any(c in presenti for c in candidati_ocr(r["ticker_revolut"])):
            doppioni.add(id(r))                  # es. 1QV letto al posto di IQV, già in lista
            continue
        buoni = [c for c in candidati_ocr(r["ticker_revolut"]) if ok_prove.get(c)]
        if buoni:
            r["ticker_revolut"] = r["ticker_yahoo"] = buoni[0]
            presenti.add(buoni[0])
            ok[buoni[0]] = True
    finali, visti = [], set()
    for r in righe:
        r["yahoo_ok"] = "sì" if r["ticker_yahoo"] and ok.get(r["ticker_yahoo"]) else "no"
        chiave = (r["categoria"], r["ticker_revolut"])
        # scarta: letture doppie, ticker già visti (correzioni), voci senza nome né dati Yahoo
        if id(r) in doppioni or chiave in visti or (not r["nome"] and r["yahoo_ok"] == "no"):
            continue
        visti.add(chiave)
        finali.append(r)
    return finali


def main(argv: Optional[List[str]] = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--categoria", nargs=2, action="append", metavar=("NOME", "VIDEO"), default=[],
                    help="categoria e video da leggere (ripetibile)")
    ap.add_argument("--uscita", default="data/cfd_revolut.csv")
    a = ap.parse_args(argv)

    voci, visti = [], set()
    for cat, video in a.categoria:
        with tempfile.TemporaryDirectory() as tmp:
            testi = ocr_video(video, tmp)
        for t, nome, _ in unisci(coppie_da_testo(testi)):
            if (cat, t) not in visti:
                visti.add((cat, t))
                voci.append((cat, nome, t))
        print(f"{video}: {sum(1 for v in voci if v[0] == cat)} voci in {cat}")
    righe = collega_yahoo(voci)
    righe += [{"categoria": c, "nome": n, "ticker_revolut": t, "ticker_yahoo": y, "yahoo_ok": "sì" if y else "no"}
              for c, n, t, y in MANUALI]
    os.makedirs(os.path.dirname(a.uscita) or ".", exist_ok=True)
    with open(a.uscita, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["categoria", "nome", "ticker_revolut", "ticker_yahoo", "yahoo_ok"])
        w.writeheader()
        w.writerows(sorted(righe, key=lambda r: (r["categoria"], r["ticker_revolut"])))
    print(f"{a.uscita}: {len(righe)} CFD, {sum(r['yahoo_ok'] == 'sì' for r in righe)} con dati Yahoo")


if __name__ == "__main__":
    main()
