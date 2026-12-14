---
name: controlla-documenti
description: Controlla che i file Markdown del repository (README, docs/, changelog, runbook) dicano cose vere rispetto al codice attuale - comandi, nomi di file, variabili d'ambiente, orari, soglie, numeri dei backtest, tabelle - e propone le correzioni. Usala quando l'utente chiede "il README è aggiornato?", "i file md sono corretti?", "la documentazione corrisponde al codice?", dopo una serie di modifiche o prima di chiudere una PR, anche se non nomina la skill. Non modifica nulla senza conferma.
---

# Controllare la documentazione rispetto al codice

Obiettivo: trovare ciò che i file `.md` dicono e il codice smentisce, con la prova (`file:riga`), e proporre la correzione più piccola. L'utente scrive in italiano: rispondi in italiano, in modo semplice.

## 1. Raccogli

1. `git fetch origin main`; lavora sull'ultimo `main`, oppure sul ramo di una PR aperta se l'utente parla di quella.
2. `git ls-files '*.md'`, con la data dell'ultima modifica di ognuno (`git log -1 --format=%cs -- file`) e dei sorgenti: un documento più vecchio delle ultime modifiche al codice è il primo sospettato.
3. Leggi ogni file `.md` per intero (salta solo file di dati o licenze).

## 2. Verifica ogni affermazione controllabile

Per ogni tipo di affermazione, il modo di controllarla:

| Nel documento | Come verificarlo |
|---|---|
| Comandi (`python x.py opzione`) | il file esiste; l'opzione è gestita (`sys.argv`, `argparse`) |
| Nomi di file, funzioni, cartelle | esistono (`ls`, `grep -n "def nome"`); tabelle "struttura del codice" complete rispetto a `ls *.py` |
| Variabili d'ambiente | `grep -rn "environ"`: nome, valori accettati, default |
| Orari e frequenze | job pianificati (`add_job`, `cron`, workflow `.github/workflows`), fusi orari |
| Soglie e costanti (%, minuti, giorni) | la costante nel codice ha quel valore |
| Formato dei messaggi o degli output | la funzione che li costruisce produce quelle righe |
| Numeri di backtest e conteggi | stessi valori in tutti i documenti e nelle costanti che li riportano; se il dato dipende da una finestra mobile (es. 60 giorni di Yahoo) segnalalo come "cambia nel tempo" invece di "sbagliato" |
| Limiti e "da fare" | non descrivono come mancante qualcosa che ora esiste; date ormai passate |
| Link tra documenti | il file e l'ancora esistono |

Confronta anche i documenti tra loro: lo stesso numero non deve avere due valori in due file.

Rilancia script lenti o che scaricano dati (backtest, verifiche) solo se servono per aggiornare un numero e l'utente lo approva, dicendo quanto ci mettono.

## 3. Rispondi

Per ogni file:
- **aggiornato**: una riga con cosa hai controllato;
- **da correggere**: elenco numerato; per ognuno cosa dice il documento, cosa fa il codice (`file:riga`), la correzione proposta;
- **differenze minori o non verificabili**: numeri che cambiano col tempo, affermazioni che dipendono da impostazioni esterne (Railway, GitHub, app di Revolut).

Non elencare tutto ciò che è giusto riga per riga: basta il riassunto. Chiudi chiedendo dove applicare le correzioni (PR aperta o nuova).

## 4. Se l'utente dice sì

- Correzioni minime, nello stile e nella lingua del documento; non riscrivere sezioni che sono giuste.
- Non inventare numeri: se un valore va ricalcolato, rilancia lo script e riporta la data della misura.
- Esegui i test (alcuni repository hanno test che leggono la documentazione o i workflow), commit con un messaggio che elenca le correzioni, push, aggiorna la descrizione della PR. Il merge lo fa l'utente.

## Note su questo repository

- File: `README.md`, `docs/BACKTEST.md`, `docs/CFD_REVOLUT.md`.
- Dove guardare: strategie, costi e `R_ATTESO` in `strategie_config.py`; job e orari in `main.py` (`JOB_STRATEGIE`, `add_job`); soglie degli avvisi in `avvisi.py`; formato dei messaggi in `notifier.py`; calendario notizie, festivi e utili in `news_filter.py`; uscite teoriche in `registro.py` ed `esiti.py`.
- Quali strategie sono accese dipende dalle variabili su Railway, non dal codice: non segnalarlo come errore.
- I numeri dei backtest intraday usano gli ultimi 60 giorni di Yahoo e cambiano ogni settimana. Per aggiornarli: `python3 backtest.py r_attesi` e `python3 verifica_backtest.py` (lenti, chiedi prima).
- Dopo modifiche ai documenti: `python -m pytest -q tests`.
