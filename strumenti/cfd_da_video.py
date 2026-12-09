"""
ELENCO DEI CFD REVOLUT DA UNA REGISTRAZIONE DELLO SCHERMO

Revolut non pubblica l'elenco dei CFD e non ha un'API per leggerlo. Questo script lo
ricava da video in cui si scorre una lista dell'app (azioni, ETF o un filtro misto):
 1. estrae 2 fotogrammi al secondo e ritaglia la colonna dei nomi (ffmpeg);
 2. legge il testo con l'OCR (Tesseract);
 3. ogni voce dell'app è "Nome" + "TICKER:CFD": unisce le letture di tutti i fotogrammi
    di tutti i video, tiene il ticker letto più spesso per ogni nome e scarta i doppioni;
 4. su Yahoo controlla che ogni ticker abbia dati (colonna yahoo_ok), ricava la categoria
    (azione o ETF) e corregge gli errori tipici dell'OCR (I letta come 1 o persa
    all'inizio: IYW -> YW).

Uso (serve ffmpeg e tesseract: apt-get install ffmpeg tesseract-ocr):
    python strumenti/cfd_da_video.py video1.mp4 video2.mp4 ... --uscita data/cfd_revolut.csv
    (--cache CARTELLA salva le letture OCR: rilanciando, i video già letti non si rileggono)

Le voci aggiunte a mano (materie prime, indici, obbligazioni: poche, da screenshot) sono
in MANUALI qui sotto e vengono sempre incluse.

⚠️ L'app mostra al massimo 1.000 voci per lista. Per averle tutte: filtro "1 day change"
   ≤ 0% e ≥ 0% (tutti gli strumenti), ognuno registrato due volte con ordinamento opposto
   ("1D Price Change" decrescente e crescente). Le voci di tutti i video vengono unite.
⚠️ Il video deve iniziare in cima alla lista e va scorso a velocità costante: ogni riga
   deve restare visibile in almeno 2 fotogrammi (mezzo secondo).
"""

import argparse
import collections
import csv
import difflib
import glob
import json
import logging
import os
import re
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, Iterable, List, Optional, Tuple

# Ritaglio della colonna dei nomi su un video 360x800 (proporzioni dell'app Android):
# x da 50 a 272, y da 60 a 750. Per video a risoluzione diversa si scala in proporzione.
RITAGLIO = (50 / 360, 60 / 800, 222 / 360, 690 / 800)

# Righe dell'intestazione e dei filtri (restano in cima mentre si scorre): non sono nomi
INTESTAZIONE = re.compile(r"percent|day chang|hr chang|Search assets|All filters|Underlying|"
                          r"Price Change|Only the first|^Save$", re.I)
ETICHETTA = re.compile(r"\s*[·•\-+.,]\s*[A-Z][a-z]")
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
    # CFD confermati in app ma mai comparsi nei video (salito quel giorno, lista ETF ≥ 0% non registrata)
    ("ETF", "iShares Silver Trust", "SLV", "SLV"),
]

# Ticker Revolut diversi da quelli di Yahoo (società rinominate o fuse)
YAHOO_DIVERSO = {"BGNE": "ONC", "ZI": "GTM", "SPLG": "SPYM", "BCH1": "BCH"}

# Correzioni verificate a mano per ticker letti male che però esistono su Yahoo (con un altro
# nome): (ticker letto, inizio del nome letto) -> ticker giusto
# (None = voce da scartare, nome illeggibile)
CORREZIONI_PER_NOME = {("AI", "American Integrity"): "AII", ("TEX", "VTEX"): "VTEX",
                       ("TRII", "Thomson Reuters"): "TRI", ("GII", "G-lll Apparel"): "GIII",
                       ("GNT", "Versigent"): "VGNT", ("ITEX", "Terex"): "TEX",
                       ("NTH", "Lantheus"): "LNTH", ("OCT", "Innovator Int Dev"): "IOCT",
                       ("WD", "Woodward"): "WWD", ("TCAL", "Tortoise"): "TCAI",
                       ("INUV", "Fund Inc"): None}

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
    return re.sub(r"\s+[‘’'\"]+$", "", " ".join(tok).replace("“", "").replace(" ~ ", " ").strip())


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
            # dopo il ticker può esserci un'etichetta: "NKE:CFD · Sportswear"
            if m and (m.end() >= len(riga) - 2 or ETICHETTA.match(riga[m.end():])):
                nome = pulisci_nome(" ".join(sopra))
                coppie.append((m.group(1), "" if "CFDs" in nome else nome))
                sopra = []
            elif "CFDs" in riga or INTESTAZIONE.search(riga):
                sopra = []
            else:
                sopra = (sopra + [riga])[-2:]                 # nomi su al massimo 2 righe
    return coppie


# Per ogni (ticker scelto, nome), gli altri ticker letti con quel nome (dal più frequente):
# se il più letto non esiste su Yahoo si provano questi (es. ORE letto più spesso di ORI)
ALTERNATIVE: Dict[Tuple[str, str], List[str]] = {}
# (ticker, nome) assegnati da voci_uniche per risolvere un conflitto: da confermare col nome di Yahoo
RIASSEGNATI: set = set()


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
        letture = [t for t, _ in per_nome[k].most_common()]
        t = letture[0]
        ALTERNATIVE[(t, nome_di[k])] = letture[1:]
        voci.append((t, nome_di[k], sum(per_nome[k].values())))
    noti = {t for t, _, _ in voci}
    # senza nome: solo la prima voce della lista, tagliata dall'intestazione (letta più volte)
    voci += [(t, "", c) for t, c in senza_nome.items() if t not in noti and c >= 4]
    return voci


def voci_uniche(voci: List[Tuple[str, str, int]]) -> List[Tuple[str, str]]:
    """Un ticker compare una volta sola: lo tiene il nome letto più spesso. Se lo stesso ticker
    è stato letto anche per un nome diverso (es. LI per Li Auto e, sbagliando, per Lennox
    International, che è LII), quel nome passa alla sua lettura successiva."""
    per_ticker: Dict[str, List[Tuple[str, int]]] = collections.defaultdict(list)
    for t, nome, n in voci:
        per_ticker[t].append((nome, n))
    usati = set(per_ticker)
    scelte = []
    for t, nomi in per_ticker.items():
        nomi.sort(key=lambda x: -x[1])
        primo = nomi[0][0]
        scelte.append((primo, t))
        for nome, _ in nomi[1:]:
            if somiglianza(pulisci_nome(nome), pulisci_nome(primo)) >= 0.6:
                continue                                  # stesso strumento, nome letto diverso
            altro = next((x for x in ALTERNATIVE.get((t, nome), []) + candidati_ocr(t) if x not in usati), None)
            if altro:
                usati.add(altro)
                ALTERNATIVE[(altro, nome)] = []
                RIASSEGNATI.add((altro, nome))
                scelte.append((nome, altro))
    return scelte


# ── 4. Controllo su Yahoo ─────────────────────────────────────────────────────
CATEGORIA_YAHOO = {"EQUITY": "Azioni", "ETF": "ETF"}
CACHE_YAHOO: Optional[str] = None        # file JSON con le risposte di Yahoo già ottenute (--cache)
_PAROLE_VUOTE = {"inc", "corp", "corporation", "ltd", "limited", "plc", "sa", "ag", "nv", "co",
                 "company", "holdings", "holding", "group", "the", "etf", "fund", "trust", "adr",
                 "de", "and", "class", "a", "shares", "sab", "cv", "lp", "llc", "se", "international"}


def somiglianza(a: str, b: str) -> float:
    """0–1: quanto due nomi si somigliano (parole in comune o lettere in sequenza)."""
    if not a or not b:
        return 0.0
    pa, pb = ({w for w in re.findall(r"[a-z0-9]+", x.lower()) if w not in _PAROLE_VUOTE} for x in (a, b))
    parole = len(pa & pb) / min(len(pa), len(pb)) if pa and pb else 0.0
    lettere = difflib.SequenceMatcher(None, re.sub(r"[^a-z0-9]", "", a.lower()),
                                      re.sub(r"[^a-z0-9]", "", b.lower())).ratio()
    return max(parole, lettere)


def _info_yahoo(tickers: List[str]) -> Dict[str, Optional[Tuple[str, str]]]:
    """Per ogni ticker (tipo di strumento, nome) secondo Yahoo, None se Yahoo non ha dati
    recenti. Ritenta gli errori (Yahoo limita le richieste troppo fitte)."""
    import yfinance as yf
    logging.getLogger("yfinance").setLevel(logging.CRITICAL)
    cache = {}
    if CACHE_YAHOO and os.path.exists(CACHE_YAHOO):
        cache = json.load(open(CACHE_YAHOO, encoding="utf-8"))

    def uno(t):
        for tentativo in range(3):
            try:
                k = yf.Ticker(t)
                if k.history(period="5d").empty:
                    return []                    # risposta certa: nessun dato (non si ritenta)
                m = k.history_metadata or {}
                return [m.get("instrumentType") or "?", m.get("longName") or m.get("shortName") or ""]
            except Exception:
                time.sleep(5 * (tentativo + 1))
        return None
    da_fare = [t for t in tickers if cache.get(t) is None]  # mai chiesti o senza risposta
    for giro in range(2):                       # secondo giro: chi non ha risposto, con calma
        with ThreadPoolExecutor(max_workers=4) as ex:
            for t, v in zip(da_fare, ex.map(uno, da_fare)):
                cache[t] = v
        da_fare = [t for t in da_fare if cache[t] is None]  # errori: si ritenta
        if da_fare and giro == 0:
            time.sleep(30)
    if CACHE_YAHOO:
        json.dump(cache, open(CACHE_YAHOO, "w", encoding="utf-8"))
    return {t: (tuple(cache[t]) if cache.get(t) else None) for t in tickers}


def candidati_ocr(t: str) -> List[str]:
    """Correzioni tipiche dell'OCR per un ticker senza dati: I persa all'inizio o letta come 1,
    I finale letta come L."""
    c = ["I" + t, t.replace("1", "I"), "I" + t.replace("1", "I")]
    if t.endswith("L"):
        c.append(t[:-1] + "I")
    return [x for x in dict.fromkeys(c) if x != t]


SOGLIA_NOME = 0.4


def collega_yahoo(voci: List[Tuple[str, str]]) -> List[dict]:
    """voci: (nome, ticker letto). Restituisce le righe del CSV con la categoria di Yahoo."""
    righe = []
    for nome, t in voci:
        if t in CORREZIONI_OCR:
            if CORREZIONI_OCR[t] is None:
                righe.append({"nome": nome, "ticker_revolut": t, "ticker_yahoo": ""})
                continue
            t = CORREZIONI_OCR[t]
        righe.append({"nome": nome, "ticker_revolut": t,
                      "ticker_yahoo": YAHOO_DIVERSO.get(t, t.replace(".", "-"))})
    info = _info_yahoo(sorted({r["ticker_yahoo"] for r in righe if r["ticker_yahoo"]}))
    # Ticker senza dati: prova le correzioni dell'OCR non già presenti nella lista,
    # accettandole solo se il nome di Yahoo somiglia a quello letto
    presenti = {r["ticker_revolut"] for r in righe}
    nomi_di: Dict[str, List[str]] = collections.defaultdict(list)
    for r in righe:
        nomi_di[r["ticker_revolut"]].append(r["nome"])
    mancanti = [r for r in righe if r["ticker_yahoo"] and not info.get(r["ticker_yahoo"])]
    def possibili(r):
        return ALTERNATIVE.get((r["ticker_revolut"], r["nome"]), []) + candidati_ocr(r["ticker_revolut"])
    prove = sorted({c for r in mancanti for c in possibili(r) if c not in presenti})
    # ticker presenti ma letti per un nome diverso da quello di Yahoo: si possono riassegnare
    contesi = {t for t in presenti if t in info and info[t] and all(
        somiglianza(n, info[t][1]) < SOGLIA_NOME for n in nomi_di[t])}
    prove = sorted(set(prove) | {c for r in mancanti for c in possibili(r) if c in contesi})
    info_prove = _info_yahoo(prove) if prove else {}
    doppioni = set()
    for r in mancanti:
        if any(somiglianza(pulisci_nome(r["nome"]), pulisci_nome(n)) >= 0.6
               for c in candidati_ocr(r["ticker_revolut"]) for n in nomi_di.get(c, [])):
            doppioni.add(id(r))                  # es. 1QV letto al posto di IQV, già in lista
            continue
        buoni = [c for c in possibili(r) if info_prove.get(c) and (c not in presenti or c in contesi)
                 and somiglianza(r["nome"], info_prove[c][1]) >= SOGLIA_NOME]
        if buoni:
            r["ticker_revolut"] = r["ticker_yahoo"] = buoni[0]
            presenti.add(buoni[0])
            info[buoni[0]] = info_prove[buoni[0]]
    corretti = []
    for r in righe:
        for (t, inizio), giusto in CORREZIONI_PER_NOME.items():
            if r["ticker_revolut"] == t and inizio in r["nome"]:
                if giusto is None:
                    r["scarta"] = True
                    continue
                r["ticker_revolut"] = r["ticker_yahoo"] = giusto
                corretti.append(giusto)
    if corretti:
        info.update(_info_yahoo(corretti))
    for r in righe:
        v = info.get(r["ticker_yahoo"]) if r["ticker_yahoo"] else None
        r["yahoo_ok"] = "sì" if v else "no"
        r["categoria"] = CATEGORIA_YAHOO.get(v[0], "Altro") if v else "Non verificato"
        r["nome_yahoo"] = v[1] if v else ""
        r["_somiglianza"] = somiglianza(r["nome"], r["nome_yahoo"]) if v else None
    # stesso nome letto con due ticker (es. VTEX e TEX, V persa): tiene quello col nome giusto
    migliore: Dict[str, float] = {}
    for r in righe:
        k = _chiave(r["nome"])
        if k and r["_somiglianza"] is not None:
            migliore[k] = max(migliore.get(k, 0.0), r["_somiglianza"])
    finali, visti = [], set()
    for r in righe:
        chiave = r["ticker_revolut"]
        sbagliato = (r["_somiglianza"] is not None and r["_somiglianza"] < SOGLIA_NOME
                     and migliore.get(_chiave(r["nome"]), 0) >= SOGLIA_NOME)
        if (r["ticker_revolut"], r["nome"]) in RIASSEGNATI and (r["_somiglianza"] or 0) < SOGLIA_NOME:
            sbagliato = True                     # conflitto risolto con un ticker che non torna
        # scarta: letture doppie, ticker già visti (correzioni), voci senza nome né dati Yahoo
        if r.get("scarta") or id(r) in doppioni or chiave in visti or sbagliato or (not r["nome"] and r["yahoo_ok"] == "no"):
            continue
        visti.add(chiave)
        del r["_somiglianza"]
        finali.append(r)
    # senza dati Yahoo ma con lo stesso nome di una voce verificata: ticker letto male, doppione
    verificati = [pulisci_nome(r["nome"]) for r in finali if r["yahoo_ok"] == "sì" and r["nome"]]
    return [r for r in finali if r["yahoo_ok"] == "sì"
            or not any(somiglianza(pulisci_nome(r["nome"]), n) >= 0.85 for n in verificati)]


def main(argv: Optional[List[str]] = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video", nargs="+", help="registrazioni dello schermo da leggere")
    ap.add_argument("--uscita", default="data/cfd_revolut.csv")
    ap.add_argument("--cache", help="cartella dove salvare (e riusare) le letture OCR")
    ap.add_argument("--fps", type=int, default=2,
                    help="fotogrammi al secondo da leggere (alza se nel video si scorre veloce)")
    a = ap.parse_args(argv)

    coppie = []
    for video in a.video:
        nome_cache = os.path.basename(video) + ("" if a.fps == 2 else f".{a.fps}fps") + ".json"
        cache = os.path.join(a.cache, nome_cache) if a.cache else None
        if cache and os.path.exists(cache):
            testi = json.load(open(cache, encoding="utf-8"))
        else:
            with tempfile.TemporaryDirectory() as tmp:
                testi = ocr_video(video, tmp, a.fps)
            if cache:
                os.makedirs(a.cache, exist_ok=True)
                json.dump(testi, open(cache, "w", encoding="utf-8"))
        nuove = coppie_da_testo(testi)
        print(f"{video}: {len(unisci(nuove))} voci")
        coppie += nuove
    global CACHE_YAHOO
    if a.cache:
        CACHE_YAHOO = os.path.join(a.cache, "yahoo.json")
    righe = collega_yahoo(voci_uniche(unisci(coppie)))
    manuali = {t for _, _, t, _ in MANUALI}
    righe = [r for r in righe if r["ticker_revolut"] not in manuali]
    righe += [{"categoria": c, "nome": n, "ticker_revolut": t, "ticker_yahoo": y, "nome_yahoo": "",
               "yahoo_ok": "sì" if y else "no"} for c, n, t, y in MANUALI]
    os.makedirs(os.path.dirname(a.uscita) or ".", exist_ok=True)
    with open(a.uscita, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["categoria", "nome", "ticker_revolut", "ticker_yahoo", "yahoo_ok",
                                           "nome_yahoo"])
        w.writeheader()
        w.writerows(sorted(righe, key=lambda r: (r["categoria"], r["ticker_revolut"])))
    print(f"{a.uscita}: {len(righe)} CFD, {sum(r['yahoo_ok'] == 'sì' for r in righe)} con dati Yahoo")


if __name__ == "__main__":
    main()
