---
name: proponi-refactoring
description: Cerca nel codice del repository le occasioni di refactoring (logica duplicata, funzioni troppo lunghe, costanti ripetute, codice morto, import inutili) e le propone in ordine di valore e rischio, con il modo di verificare che il comportamento non cambi. Usala quando l'utente chiede "altro refactoring?", "c'è da sistemare il codice?", "ci sono duplicazioni?", "come semplifico questo file?", o vuole un parere sulla qualità del codice del repo, anche se non nomina la skill. Non modifica nulla senza conferma.
---

# Proporre un refactoring

Obiettivo: dire all'utente **cosa vale la pena sistemare, perché, quanto rischia e come si verifica**, senza toccare il codice finché non dice sì. L'utente scrive in italiano e non è uno sviluppatore: spiega con parole semplici, nomi di file e funzioni in `codice`.

## 1. Guarda il repository

1. `git fetch origin main` e lavora sull'ultimo `main` (o sul ramo indicato).
2. Elenca i file e le loro dimensioni (`wc -l` sui sorgenti) e leggi la documentazione di struttura (README, docs/) per capire il ruolo di ogni file.
3. Fai girare gli strumenti automatici e annota cosa trovano:
   - `python -m pyflakes` sui sorgenti: import e variabili inutilizzati;
   - le funzioni più lunghe (con `ast`: nome e numero di righe), le prime 10.
4. Cerca la **logica ripetuta**, che è il problema più costoso in questi progetti:
   - la stessa regola scritta due volte (es. nel bot e nel backtest, nello scanner e nel diario): basta che una copia cambi e i risultati non tornano più;
   - costanti con lo stesso valore in più file (costi, orari, soglie);
   - blocchi quasi uguali in funzioni sorelle (stesse righe con nomi diversi).
   Usa `grep` sui nomi delle colonne, sulle formule e sui numeri.
5. Controlla il codice morto: funzioni mai chiamate (`grep -rn "nome("`), rami per casi che non esistono più, file non importati da nessuno.

## 2. Scegli cosa proporre

Proponi solo ciò che porta un beneficio concreto. Per ogni candidato valuta:
- **valore**: evita errori futuri (regole duplicate) > semplifica le modifiche frequenti > estetica;
- **rischio**: quanto codice tocca, se cambia risultati di trading, se esistono test che lo coprono;
- **costo della verifica**: c'è un modo automatico per dimostrare che nulla cambia?

Scarta i refactoring "di gusto" (rinominare, spostare file) se non c'è un problema reale. Se non c'è niente che valga la pena, dillo: è una risposta valida.

## 3. Rispondi

Massimo 5 proposte, in ordine consigliato. Per ognuna:
- **cosa**: una frase, con `file:riga` delle copie o della funzione;
- **perché**: il problema concreto (es. "se cambi lo stop nel bot, il backtest continua a usare quello vecchio");
- **rischio** e **come lo verifichiamo** (vedi sotto);
- **dimensione**: piccola / media / grande.

Chiudi con la tua raccomandazione e una domanda: quali proposte fare. Non aprire PR senza un sì esplicito.

## 4. Se l'utente dice sì

1. Un ramo `claude/...` da `main`, una PR per gruppo di proposte approvate (non mescolare con PR già aperte se l'utente non lo chiede).
2. **Prima** della modifica salva un'istantanea del comportamento attuale (output di funzioni, backtest, segnali su dati salvati in cache), **dopo** rifalla e confronta: devono essere identiche. Se cambiano, fermati e spiega perché.
3. Aggiungi test per le funzioni nuove o condivise.
4. Esegui tutte le verifiche del repository (sezione sotto), aggiorna la documentazione che cita i nomi cambiati, poi apri la PR descrivendo cosa è cambiato e quali controlli sono passati.
5. Il merge lo fa l'utente.

## Verifiche di questo repository

- Test e controllo statico (come la CI): `python -m pytest -q tests` e `python -m pyflakes *.py tests/*.py`.
- Bot e backtest devono dare gli stessi segnali: `python3 verifica_backtest.py` (circa 5 minuti, scarica dati da Yahoo). Va lanciato a ogni refactoring che tocca `strategies.py`, `backtest.py`, `esiti.py` o `registro.py`.
- Istantanea prima/dopo: salva in una cartella temporanea (fuori dal repository) i dati Yahoo in cache e l'output delle funzioni toccate (backtest delle strategie, segnali del bot rigiocati candela per candela, esiti del registro), poi confronta con `pickle`/`pandas` dopo la modifica.
- Schema da seguire per la logica condivisa: regole in `strategies.py` (`regola_*`, `indicatori_*`), esiti teorici in `esiti.py`, catalogo e costi in `strategie_config.py`. Bot, backtest e registro devono importarle, non ricopiarle.
- Un refactoring non cambia regole, parametri o costi delle strategie. Non toccare le variabili su Railway (`STRATEGIE_SPENTE`, `STRATEGIE_OMBRA`).
- Dopo il merge, controlla che il deploy su Railway riparta senza errori.
