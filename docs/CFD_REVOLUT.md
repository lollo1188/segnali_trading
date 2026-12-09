# 📋 Elenco dei CFD Revolut (`data/cfd_revolut.csv`)

> 🇮🇹 **È l'elenco di un conto Revolut italiano** (CFD di Revolut Securities Europe UAB). In altri paesi l'offerta può essere diversa.

**Aggiornamento dell'8–9/12/2026:**
- **4.808 CFD**, di cui 4.758 con dati Yahoo:

  | Categoria | CFD |
  |---|---|
  | Azioni | 3.312 |
  | ETF | 1.430 |
  | Materie prime | 11 |
  | Indici | 4 |
  | Obbligazioni | 2 |

- Gli unici indici sono US 30, US Small Cap 2000, S&P 500 e Nasdaq 100. Il rame non c'è.
- I 49 "Non verificato" sono titoli senza dati recenti su Yahoo (rinominati, acquisiti o tolti dal listino) e qualche nome rovinato dall'OCR.

| Colonna | Contenuto |
|---|---|
| `categoria` | Azioni, ETF, Altro, Materie prime, Indici, Obbligazioni, oppure Non verificato se Yahoo non ha dati |
| `nome`, `ticker_revolut` | come nell'app |
| `ticker_yahoo` | da usare nel bot, nel backtest e nello scanner |
| `yahoo_ok` | se Yahoo ha dati per quel ticker |
| `nome_yahoo` | nome ufficiale, utile per controllare |

## Come è costruito

Revolut non pubblica l'elenco e non ha un'API. Il file è ricavato dalle **registrazioni dello schermo** dell'app con `strumenti/cfd_da_video.py`:
1. Lo script estrae i fotogrammi e legge i nomi con l'OCR (Tesseract).
2. Unisce le letture di tutti i video.
3. Chiede a Yahoo, per ogni ticker, se ci sono dati, il tipo (azione o ETF) e il nome ufficiale.
4. Accetta un ticker solo se il nome di Yahoo somiglia a quello letto nell'app.

Materie prime, indici e obbligazioni sono trascritti dagli screenshot (`MANUALI` nello script). C'è anche SLV, confermato in app ma mai letto nei video.

## Come aggiornarlo

**Registrazione.** L'app mostra al massimo 1.000 voci per lista, quindi servono quattro liste:
- crea due filtri personalizzati, "1 day change" ≤ 0% e ≥ 0%;
- registra ciascun filtro **due volte**, con "1D Price Change" decrescente e crescente;
- controlla che "Underlying assets" includa sia azioni sia ETF, oppure registra le due categorie separatamente.

In un giorno qualsiasi ogni CFD sta in almeno una delle quattro liste.

**Come scorrere.** Parti dall'inizio della lista e scorri lentamente, a velocità costante, senza lanci veloci. Bastano video a 360p.

**Dove caricarli.** Usa un branch a parte, **mai `main`**: i video resterebbero per sempre nella storia del repository e ogni caricamento fa ripartire il bot.

**Comando** (serve `apt-get install ffmpeg tesseract-ocr`):

```bash
python strumenti/cfd_da_video.py video1.mp4 video2.mp4 video3.mp4 video4.mp4 \
    --uscita data/cfd_revolut.csv --cache cache_cfd --fps 6
```

- `--fps 6` legge 6 fotogrammi al secondo. Con 2, nei tratti scorsi velocemente, alcune righe si perdevano (per esempio AMD e SAP).
- `--cache` salva le letture OCR e le risposte di Yahoo, così se rilanci lo script non le rifà.
