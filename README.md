# 🤖 Trading Bot — segnali per i CFD Revolut

Il bot gira H24 su Railway e manda i segnali su Telegram. **Il segnale lo controlli tu e lo esegui a mano su Revolut**: il bot non apre, non segue e non chiude nessuna operazione.

Altri documenti:
- [docs/BACKTEST.md](docs/BACKTEST.md): risultati dei backtest, costi e limiti;
- [docs/CFD_REVOLUT.md](docs/CFD_REVOLUT.md): elenco dei 4.808 CFD disponibili su un conto italiano e come aggiornarlo.

---

## ⚙️ Strategie

| # | Nome (`chiave`) | Strumento | Candele | Segnali (ora italiana) | Backtest |
|---|---|---|---|---|---|
| 1 | VWAP Reversal (`vwap_gold`) | Oro | 15 min | 08:27–21:42 | PF 1,71 su 10 trade; con l'ordine limite 9 eseguiti su 11 segnali; non testabile su più anni |
| 2 | London Sweep (`london_sweep`) | Oro | 15 min | 08:42–09:57, solo long | PF 0,69 su 8 trade; oro spot 2019–2026: PF 0,81 su 145 trade |
| 3 | ORB S&P500 (`orb_sp500`) | S&P 500 | 15 min | 16:02–21:32 | PF 1,40 su 59 trade; 2017–2026: PF 0,98 su 3.149 trade |
| 4 | Kumo Rider Oro (`kumo_gold_4h`) | Oro | 4 ore, swing (candele 01, 05, 09… ora italiana d'inverno, 02, 06, 10… d'estate) | 12 min dopo ogni candela 4H | PF 2,29 su 11 trade (Yahoo, 2 anni); oro spot 2003–2026: PF 1,32 su 143 trade con costi prudenti, solo indicativo (`docs/BACKTEST.md`) |
| 5 | Kumo Rider Nasdaq (`kumo_nasdaq`) | Nasdaq 100 | 1 ora, swing | 16:32–21:32, ogni ora | 5 trade, tutti persi; 2019–2026: PF 0,63 su 39 trade |
| 6 | ORB Anthropic (`orb_ant`) | ANT | 15 min | 16:00–20:30 | impossibile |
| 7 | ORB Caterpillar (`orb_cat`) | CAT | 15 min | 16:00–20:30 | PF 0,37 su 42 trade con le commissioni |
| 8 | ORB Broadcom (`orb_avgo`) | AVGO | 15 min | 16:00–20:30 | PF 0,38 su 49 trade con le commissioni |
| 9 | Ritracciamento S&P500 (`pullback_sp500`) | S&P 500 | giornaliera | ~22:10 | **PF 1,43 su 506 trade dal 1993** |
| 10 | Ritracciamento Broadcom (`pullback_avgo`) | AVGO | giornaliera | ~22:10 | PF 0,98 su 262 trade con le commissioni (1,44 senza) |
| 11 | Ritracciamento Nasdaq (`pullback_nasdaq`) | Nasdaq 100 | giornaliera | 👻 solo registro | PF 1,27–1,56 su 505 trade uscendo alla chiusura; uscendo all'apertura come il bot PF 1,13 su 609 trade (`R_ATTESO`) |

La tabella elenca tutte le strategie del codice: quali sono accese, spente o in solo registro lo decidono le variabili su Railway (vedi [Variabili opzionali](#-installazione-su-railway)) e lo dice il messaggio di avvio.

**Backtest su molti anni.** Il ritracciamento usa decenni di dati giornalieri di Yahoo. Yahoo dà solo circa 60 giorni a 15 minuti, quindi le strategie intraday sono state provate anche su 8–23 anni di dati Dukascopy: a parte il Kumo Oro, nessuna regge. Il VWAP Oro non si può provare così. Dettagli in [docs/BACKTEST.md](docs/BACKTEST.md).

**ORB (3, 6, 7, 8): breakout della prima candela di Wall Street**
- La candela di riferimento è quella delle 09:30 di New York.
- Il segnale richiede anche conferma di VWAP, EMA20 e RSI.
- Al massimo un LONG e uno SHORT al giorno.
- Sulle azioni singole lo stop massimo è del 5% per ANT, 3% per CAT e 4% per AVGO; lo short è disattivato su ANT. Sono valori arbitrari, non ottimizzati.

**Ritracciamento (9, 10, 11): solo long, con il trend**
- Ingresso: chiusura sopra la media a 200 giorni e RSI(2) sotto 10. Si entra all'apertura del giorno dopo.
- Uscita, alla prima delle tre:
  - la chiusura supera la media a 5 giorni (esci all'apertura dopo);
  - stop a 3×ATR;
  - dopo 10 giorni.
- Il bot manda **ENTRATA**, poi ogni sera **MANTIENI / ESCI / STOP**. Segue una posizione *teorica*: se non hai aperto il CFD, ignora i promemoria.
- Il Nasdaq (11) è in solo registro: nessun messaggio, il trade compare solo nel resoconto del sabato. Si muove quasi sempre insieme all'S&P 500.
- **Azioni: Revolut applica una commissione dello 0,25% a ogni esecuzione** (apertura e chiusura: 0,5% andata e ritorno, oltre allo spread), visibile nell'estratto conto. Indici, oro e materie prime non la pagano. Con questo costo nessuna strategia sulle azioni guadagna nel backtest, nemmeno il Ritracciamento Broadcom (10).

**Regole comuni**
- Le strategie intraday (1, 2, 3, 6, 7, 8) vanno chiuse entro l'ora scritta nel messaggio. Il Kumo (4, 5) può restare aperto la notte.
- Dopo un segnale, la stessa strategia non ripropone la stessa direzione per 4–12 ore.
- Le strategie USA seguono l'**ora di New York**. Nelle settimane in cui l'ora legale USA ed europea è sfasata (marzo e fine ottobre) gli orari in tabella arrivano **un'ora prima**.
- Nelle mezze sedute (es. 24/12) gli ORB smettono alle 18:45.
- Nei weekend e nei festivi USA il bot è silenzioso.

---

## 💬 Leggere un segnale

```
🟢 LONG · ORB S&P500 #27
S&P 500 · 15min · candela 16:15–16:30

         Distanza       %   Livello
Entra           —       —   7277.96
Stop      -125.30   1.72%   7152.66
Target    +313.25   4.30%   7591.21

📦 Su Revolut
Quantità 0.32 · margine ≈ 117 $ (leva 20x)
Stop loss · Amount 40 $
Take profit · Amount 100 $

R:R 1:2.5 · chiudi entro le 21:45

🟡 Ora 7295.00 (+17.04, 14% del rischio contro di te): slittamento moderato · R:R ora 1:2.1
↪️ Entrando ora: stop 7169.70 (1.72%) · target 7608.25 (4.29%)
📝 Breakout OR high 7260.17 · Sopra VWAP
Rischio max 1,5% · prezzi Yahoo: confronta con Revolut · 23/11 16:32
```

- **Numero del segnale (#27):** progressivo, uno per ogni segnale inviato (non per quelli in solo registro né per il ritracciamento, che ha il suo messaggio giornaliero). Ricompare sul grafico allegato, nel promemoria di chiusura, nel messaggio "segnale concluso" e in `/posizioni`; il "segnale concluso", il promemoria di chiusura di una sola posizione, `/pl` e `/segnale` arrivano come **risposta al messaggio del segnale**, così Telegram mostra il segnale sopra e toccandolo ci torni (per i segnali inviati da questa versione in poi); con `/pl 0,5 #27` calcoli il guadagno o la perdita su quel segnale preciso.
- **Tabella dei livelli:** per entrata, stop e target la **distanza** dall'ingresso, la stessa distanza **in percentuale** e il **livello**. È in carattere a larghezza fissa perché le colonne restino allineate; toccandola Telegram copia tutto il blocco, quindi serve da guardare. I numeri da inserire su Revolut sono nel blocco 📦 sotto, dove un tocco copia il singolo numero.
- **Tutti i prezzi sono di Yahoo Finance**, non di Revolut. Su Revolut usa le **distanze** (−125.30, +313.25) applicate al tuo prezzo d'ingresso, oppure la **percentuale** (es. `(1.72%)`) con l'opzione **Distance** di stop e take profit: vale uguale da qualunque prezzo entri. Controlla che il "Price" mostrato da Revolut sia vicino al livello atteso.
  - Esempio: entri a 7280,00, quindi lo stop va a 7280,00 − 125,30 = 7154,70.
- **Oro:** il bot legge il future COMEX (`GC=F`), mentre Revolut usa lo spot (XAU). I prezzi differiscono di decine di dollari, quindi nella tabella dell'oro ci sono **solo distanze e percentuali** (niente livelli) dal tuo prezzo d'ingresso; il blocco 📦 in Amount vale uguale. Il prezzo Yahoo dell'oro è anche in ritardo di circa 10 minuti.
- **VWAP Oro: ordine limite.** Invece della tabella dello slittamento il messaggio dice di mettere un **ordine limite** (es. "compra 3.50 sotto il prezzo che vedi ora su Revolut"), valido 1 ora: se non viene eseguito, annullalo. Revolut accetta stop e target solo a ordine eseguito, quindi impostali subito dopo con le distanze indicate. Se il prezzo è già pari o migliore dell'ingresso, il messaggio dice di entrare a mercato. Nel backtest l'entrata a mercato annulla il vantaggio di questa strategia ([docs/BACKTEST.md](docs/BACKTEST.md)).
- **Riga "Ora": slittamento** rispetto all'entry, misurato al momento dell'invio.
  - Tra parentesi: di quanti punti si è spostato il prezzo e quanto vale in % del rischio (entry − stop). "Contro di te" = entreresti a un prezzo peggiore (più alto per un LONG, più basso per uno SHORT); "a tuo favore" = migliore.
  - **R:R ora**: rapporto rischio/rendimento entrando al prezzo attuale e tenendo **gli stessi livelli** di stop e target del segnale. Es. 1:3.1 = il target è 3,1 volte più lontano dello stop. Se invece metti stop e target alle distanze dal tuo ingresso, resta quello del segnale (1:2.5 per l'ORB).

  | Indicatore | Slittamento | Cosa fare |
  |---|---|---|
  | 🟢 | fino al 10% del rischio | entra normalmente |
  | 🟡 | 10–25% del rischio | valuta i livelli in "Entrando ora" |
  | 🔴 | oltre il 25% | meglio aspettare |
  | ⛔ | stop o target già superati, o R:R sotto 1 | non entrare |

- **"Entrando ora"** riporta stop e target alle stesse distanze, partendo dal prezzo attuale. Compare solo se lo slittamento è contro di te per più del 10% del rischio.
- **📦 Su Revolut** (solo se su Railway c'è `RISCHIO_DOLLARI`): i tre numeri da inserire.
  - **Quantità**: quante unità aprire perché lo stop costi la cifra scelta. Su Revolut 1 unità di CFD vale 1 $ per punto (verificato su tutti gli strumenti usati), quindi quantità = rischio ÷ distanza dello stop: 40 ÷ 125,30 = 0,32.
  - **Margine**: stima di quanto quella quantità blocca sul conto, quantità × prezzo ÷ leva (0,32 × 7295 ÷ 20 ≈ 117 $), con il prezzo al momento dell'invio. Leve di Revolut: 20x oro e indici, 5x azioni. Se supera il margine che hai libero non riesci ad aprirla: apri meno unità **lasciando lo stop alla distanza del segnale** (rischi meno della cifra scelta) oppure salta il segnale. È una stima: la cifra precisa la mostra Revolut nella schermata dell'ordine.
  - **Stop loss · Amount**: la cifra di rischio. Con quella quantità, Revolut mette lo stop proprio alla distanza del segnale.
  - **Take profit · Amount**: rischio × distanza del target ÷ distanza dello stop (40 × 313,25 ÷ 125,30 = 100), arrotondato al dollaro.
  - Vale da qualunque prezzo entri, anche più tardi con "Entrando ora" e per l'oro. Controllo: il "Price" che Revolut mostra per lo stop deve essere vicino al livello della tabella (per l'oro non serve, i prezzi sono diversi). Non usare Amount con una quantità più grande di quella indicata: lo stop finirebbe troppo vicino.
- **📝 Motivo del segnale.** ORB: "Breakout OR high" = la candela ha chiuso sopra il massimo della prima candela di Wall Street (09:30–09:45 di New York, 15:30–15:45 italiane di solito), "Sopra VWAP" = il prezzo è sopra la media della giornata pesata per i volumi (per lo SHORT: sotto il minimo e sotto il VWAP). VWAP Oro: prezzo oltre 2 deviazioni standard dal VWAP, RSI e inizio del rimbalzo.
- **Riga finale:** "Rischio max 1,5%" = non rischiare più dell'1,5% del capitale su questo segnale (vedi la quantità qui sotto); "prezzi Yahoo: confronta con Revolut" = i livelli sono di Yahoo, su Revolut possono differire di qualche punto; infine data e ora di invio (di solito 2 minuti dopo la chiusura della candela).
- **Già aperti / rischio totale:** se ci sono altre posizioni teoriche aperte, il messaggio lo dice. Avvisa quando il rischio supera il limite (`MAX_RISCHIO_TOTALE`, default 4%) e quando le posizioni nello stesso gruppo vanno nella stessa direzione. I gruppi sono oro e azionario USA.
- **⛔ Segnale opposto:** se arriva un segnale contrario a una posizione teorica ancora aperta **sullo stesso strumento** (es. Kumo Oro SHORT aperto e arriva London Sweep LONG, entrambi sull'oro), il messaggio lo dice in testa al blocco "Già aperti". Revolut non permette LONG e SHORT insieme sullo stesso strumento: se segui già il primo, tienilo e salta il nuovo, senza invertire a mano. Le due strategie sono state provate ciascuna per conto suo, e chiudere il primo a metà strada cambia il suo risultato.

**Come eseguire su Revolut**
1. Controlla lo slittamento.
2. Apri il CFD con la **quantità** del blocco 📦, poi imposta **stop loss** e **take profit** con l'opzione **Amount** e le cifre indicate.
3. Senza `RISCHIO_DOLLARI` calcola la quantità: `quantità = rischio in $ / |entry − stop|`, e usa distanza o percentuale della tabella.
   - Esempio: 40 $ di rischio con stop a 125,30 punti danno 0,32 unità.

La cifra di rischio la decidi tu (di solito 0,5–1% del conto) e la scrivi in `RISCHIO_DOLLARI` su Railway: il bot non conosce il tuo capitale. Regole: stop sempre impostato all'apertura; dopo 3 stop di fila, basta per la giornata; prima prova in demo.

---

## 📬 Messaggi automatici

| Quando | Messaggio |
|---|---|
| Con ogni segnale di entrata | **Grafico del segnale**, subito dopo il messaggio di testo: ultime 14 candele con la zona rossa del rischio e quella verde del target, distanze grandi a destra con sotto la percentuale e il livello (per l'oro distanza e percentuale), in fondo come usare i prezzi su Revolut. Non per i segnali in solo registro. Se il disegno fallisce, il testo è già arrivato |
| Lun–ven 07:50 | **Buongiorno**: da quanto gira il bot, agenda del giorno (notizie, orari di Wall Street, utili), segnali di ieri con l'esito, posizioni teoriche aperte, errori. **Se non arriva, il bot è fermo**: controlla Railway |
| Lun–ven, 10 minuti prima della chiusura intraday | **Promemoria di chiusura**: ORB, VWAP e London Oro ancora aperti secondo le regole (niente stop né target toccati), da chiudere entro l'ora indicata: di solito 21:45, 20:45 nelle settimane con l'ora legale sfasata, prima nelle mezze sedute. Solo per i segnali inviati, non per quelli in solo registro né per gli ordini limite non eseguiti |
| Quando la posizione teorica di un segnale inviato si chiude | **Segnale concluso**: 🛑 stop toccato o 🎯 target raggiunto, con la candela in cui è successo (es. "tra le 10:30 e le 10:45") e il risultato teorico in R, più quanto vale in dollari con la quantità del blocco 📦 (lordo, senza spread; solo con `RISCHIO_DOLLARI`); ⌛ ordine limite non eseguito (da cancellare su Revolut); 🔚 chiusura secondo le regole (Kumo dopo 14 giorni, intraday solo se il promemoria di chiusura non è partito). Se non sei ancora entrato, non entrare più. ORB, VWAP e London Oro sono controllati lun–ven ogni 5 minuti dalle 8 alle 22 (arriva 2–7 minuti dopo la fine della candela), il Kumo ogni 30 minuti. Per l'oro i livelli sono del future. Non per i segnali in solo registro né per il Ritracciamento, che ha già i suoi messaggi serali |
| Sabato 10:07 | **Resoconto**: per ogni strategia, segnali, vinti/persi, R totale (con `RISCHIO_DOLLARI` anche in dollari, e il totale dei segnali inviati: "+2,48 R ≈ +124,00 $"), PF, R atteso dal backtest sugli stessi trade (dalla prova su molti anni quando c'è, accanto al periodo recente: "atteso −0,08 R (2017–2026) · recente +1,28 R"), ordini limite non eseguiti (VWAP Oro), slittamento e ritardo medio; ritardo dei dati Yahoo per strumento. In fondo, il promemoria di esportare da Revolut i due estratti CSV della settimana (trading P&L e account statement) per il confronto con i segnali. Subito dopo, la **copia di sicurezza** dei dati del bot: uno zip allegato in chat (`dati_bot_AAAA-MM-GG.zip`) con il registro dei segnali, lo stato e i ritardi. Lasciala in chat: il registro non si può ricostruire, e se il volume su Railway andasse perso si ricarica da lì |
| Quando serve | **Avvisi**: strategia in errore per 3 controlli di fila; Yahoo senza dati da 45 minuti o con dati fermi da 2 ore di mercato aperto, controllati per strumento e intervallo (es. `GC=F · 15m`: l'oro a 1 ora che funziona non nasconde quello a 15 minuti fermo). Se Yahoo restituisce troppe poche candele chiedendo pochi giorni (successo il 30/12/2026 per i future), il bot le prende da 7 giorni, tiene le stesse sedute e lo scrive nei log; calendario notizie in scadenza entro 60 giorni; date degli utili diverse da Yahoo (controllo del lunedì alle 09:15). Arriva anche un messaggio quando il problema si risolve |
| A ogni avvio | Strategie attive con il risultato atteso dal backtest, su due righe: il periodo recente di Yahoo (`R_ATTESO`) e la prova su molti anni (`R_STORICO`, per esempio "ORB S&P500 · 15min / recente +0,16 R a trade su 59 · 2017–2026 −0,01 R su 3.149"); poi spente e in solo registro, stato della memoria |

Se lo scheduler resta fermo per 20 minuti, il bot si riavvia da solo e il controllo di salute di Railway risponde `503`.

**Registro (`registro.py`):** ogni segnale inviato viene seguito sulle candele successive con le stesse regole del backtest (`esiti.py`, comune ai due):
- stop o target;
- altrimenti chiusura forzata a fine giornata per le intraday, dopo 14 giorni per il Kumo.

Per i segnali inviati, quando la posizione teorica si chiude arriva il messaggio **Segnale concluso** (vedi [Messaggi automatici](#-messaggi-automatici)).

L'esito è in **R** (multipli del rischio), al netto di spread e commissione. È teorico: non sa se hai aperto il CFD. Con meno di circa 30 segnali per strategia non trarre conclusioni.

**Solo registro (👻):** la strategia gira ma non manda segnali. Finisce solo nel registro e nel resoconto e non conta nel rischio totale. Serve a misurarla prima di accenderla.

---

## ⌨️ Comandi in chat

Scrivi al bot uno di questi comandi (c'è anche il menu "/" di Telegram) e risponde in pochi secondi:

| Comando | Risposta |
|---|---|
| `/stato` | da quanto è attivo e ultimo controllo, strategie attive, in solo registro e spente, blocchi per notizie in corso |
| `/posizioni` | posizioni teoriche aperte del registro (entrata, stop, target, prezzo attuale in R, chiusura teorica) e ritracciamenti in corso |
| `/resoconto` | il resoconto del sabato sugli ultimi 7 giorni; `/resoconto 30` per 30 giorni (da 1 a 365) |
| `/agenda` | agenda di oggi e domani: orari di Wall Street, notizie e utili che bloccano le strategie |
| `/segnale` | rivede un segnale passato: `/segnale #27` (senza numero: l'ultimo inviato, negli ultimi 30 giorni). Tabella dei livelli e blocco 📦 come nel messaggio di entrata, poi lo stato: aperto (prezzo ora in R e chiusura teorica), ordine limite in attesa, o concluso (esito, ora, uscita e R). Arriva come risposta al messaggio originale: toccando il riquadro sopra ci torni |
| `/pl` | guadagno o perdita teorici sull'ultimo segnale inviato con la quantità che scrivi: `/pl 0,5` (unità, come in Amount su Revolut) o `/pl 200$` (dollari di margine, convertiti in unità con la leva, per difetto). Mostra il risultato allo stop, al target e ora (o all'uscita, se il segnale è concluso), in dollari: 1 unità = 1 $ per punto. Se il segnale è ancora aperto aggiunge il blocco 📦 "Su Revolut" con quantità, stop loss e take profit in Amount, come nei messaggi di entrata (con i centesimi sotto i 100 $). Senza cifra (`/pl`, `/pl #27`) usa la quantità del blocco 📦, calcolata da `RISCHIO_DOLLARI`. Per un segnale preciso aggiungi il suo numero: `/pl 0,5 #27`; per l'ultimo di una strategia il nome: `/pl 0,5 kumo`, `/pl 2 cat` (ultimi 30 giorni). Prezzi Yahoo, senza spread; per le azioni indica a parte la commissione dello 0,5% andata e ritorno |
| `/aiuto` | l'elenco dei comandi (anche per un comando sconosciuto) |

- **Solo consultazione:** nessun comando cambia strategie, segnali o impostazioni.
- **Solo la tua chat:** risponde ai messaggi della chat `CHAT_ID`; gli altri sono ignorati.
- Dopo un riavvio non risponde ai comandi scritti più di 2 minuti prima.
- L'ascolto gira a parte (`main.ascolta_comandi`): se Telegram non risponde, segnali e controlli continuano.
- Le brevi interruzioni della connessione con Telegram (capitano più volte al giorno), comprese le risposte "server non disponibile" o "troppe richieste" (HTTP 429, 500, 502, 503, 504, frequenti di notte), finiscono nei log solo come avviso e il bot riprova dopo 10 secondi; diventano un errore, contato nel buongiorno, dopo 5 tentativi falliti di fila.
- **Menu "/":** all'avvio il bot scrive i 7 comandi nell'elenco generale, in quello delle chat private e in quello della tua chat, senza lingua e in italiano, e rimette il pulsante del menu della chat sui comandi. Al primo messaggio da un'app in un'altra lingua lo scrive anche in quella. Così nessun vecchio elenco (es. impostato a mano con BotFather per una lingua) resta in vista al posto di quello giusto. Dopo un deploy, se il menu non si aggiorna, chiudi e riapri la chat.
- Se sul bot è impostato un webhook, Telegram non permette di leggere i messaggi: il bot lo scrive nei log e i comandi restano spenti.

---

## 🛡️ Filtro notizie (`news_filter.py`)

Il bot salta i controlli nei momenti a rischio, usando **date scritte a mano** in `news_filter.py`:

| Regola | Chi riguarda |
|---|---|
| Dati USA delle 08:30 di New York (≈14:25–14:50 italiane), ogni giorno feriale | strategie intraday |
| NFP, CPI, FOMC nelle date in elenco | tutte |
| Wall Street chiusa o mezza seduta | ORB, Kumo Nasdaq |
| Oro chiuso (Natale, Capodanno) | strategie sull'oro |
| Giorno dei risultati trimestrali (`UTILI`) | ORB e ritracciamento sul titolo |

- Se un blocco finisce entro 2 ore, il controllo saltato viene ripetuto subito dopo.
- **Calendario inserito:**
  - NFP e CPI fino a dicembre 2027;
  - FOMC 2026–2027;
  - chiusure NYSE 2026–2027;
  - utili di AVGO (10/12/2026 e 4/3/2027), CAT (28/1 e 2/2/2027, finché la data non è confermata) e ANT (1/6/2027, da confermare).
- **Da fare:**
  - aggiornare gli utili a ogni trimestre: le date sono nel calendario di Revolut (dati EDI). Ogni lunedì il bot le confronta con Yahoo e avvisa se non coincidono;
  - aggiungere il 2028 (il bot avvisa 60 giorni prima della scadenza).
- Non copre ISM, discorsi della Fed, PCE e le notizie impreviste.
- Se manca una data, il bot non blocca nulla.

---

## 🚀 Installazione su Railway

1. **Deploy from GitHub repo** con questo repository: Railway si aggiorna da solo a ogni modifica su `main`.
2. **Variables**: `TELEGRAM_TOKEN` (da BotFather) e `CHAT_ID` (il tuo ID Telegram).
3. **Volume** montato su `/data`. Serve a conservare tra un deploy e l'altro:
   - le pause tra segnali;
   - le posizioni teoriche;
   - il registro;
   - gli avvisi.

   Il messaggio di avvio deve dire "💾 Memoria ripristinata". Per un percorso diverso usa `STATO_PATH`.
4. Dopo circa 30 secondi arriva "🤖 Trading Bot — Avviato". Se non arriva, guarda i **Logs**.

Il bot usa circa 720 ore al mese: verifica che il piano Railway le copra.

**Variabili opzionali**

| Variabile | Effetto |
|---|---|
| `STRATEGIE_SPENTE` | strategie da spegnere, con le chiavi della tabella separate da virgole (es. `orb_cat,orb_avgo`) |
| `STRATEGIE_OMBRA` | strategie in solo registro; vince su `STRATEGIE_SPENTE`. `pullback_nasdaq` è in solo registro anche senza variabile: per riceverne i segnali va tolto da `OMBRA_PREDEFINITE` in `strategie_config.py` |
| `GRAFICO_SEGNALI` | `no` per non ricevere il grafico dopo i segnali (default: inviato) |
| `COPIA_DATI` | `no` per non ricevere il sabato lo zip con la copia dei dati del bot (default: inviato) |
| `COMANDI_TELEGRAM` | `no` per spegnere i comandi in chat (default: attivi) |
| `RISCHIO_DOLLARI` | dollari da rischiare per segnale: se c'è, i messaggi di entrata mostrano il blocco 📦 "Su Revolut" con quantità (e margine stimato), stop loss e take profit in Amount (es. `40`; default: nessun blocco). La stessa quantità vale per `/pl` senza cifra, per i dollari del messaggio "segnale concluso" e per quelli del resoconto |
| `RISCHIO_PER_TRADE`, `MAX_RISCHIO_TOTALE` | % usate per il blocco "Già aperti" (default 1,5 e 4). Tutti i numeri accettano anche la virgola (`1,5`) |
| `ANT_ABILITA_SHORT`, `CAT_ABILITA_SHORT`, `AVGO_ABILITA_SHORT` | `1` o `0` (default: ANT 0, CAT e AVGO 1) |
| `TICKER_ANT`, `TICKER_CAT`, `TICKER_AVGO` | simbolo Yahoo, se diverso da quello predefinito |

Gli interruttori sì/no accettano `1`/`0`, `sì`/`no`, `true`/`false`, `on`/`off` (maiuscole e spazi non contano); vuoti valgono come il default. Con un valore diverso il bot usa il default e lo scrive nei log come avviso.

Railway riavvia il bot da solo quando cambi una variabile.

---

## 🗂 Struttura del codice

| File | Contenuto |
|---|---|
| `strategie_config.py` | **catalogo delle strategie**: strumento, nomi, gruppo, costi, regola di chiusura teorica, pausa tra segnali; costi Revolut, leve, stima del margine (`margine`) e quantità per rischio (`quantita_per_rischio`); orari dell'oro (finestre VWAP e London, chiusura delle 21:45) e delle strategie USA in ora di New York (apertura e chiusura di Wall Street, inizio degli ORB, finestra del Kumo Nasdaq, chiusura delle 15:45); durata delle candele |
| `strategies.py` | indicatori, regole e funzioni dei segnali (le regole sono le stesse usate dal backtest); download da Yahoo con ripiego su 7 giorni e salute dei dati per strumento e intervallo |
| `esiti.py` | esito teorico di un segnale (stop/target, ordine limite, costo in R): comune a registro e backtest |
| `main.py` | job e orari dei controlli, invio, applica la pausa tra segnali del catalogo; `main()` avvia il bot |
| `avvisi.py` | avvisi su Telegram: dati Yahoo assenti o fermi, ritardo dei dati, calendario in scadenza, date degli utili |
| `notifier.py` · `news_filter.py` | messaggi Telegram e lettura dei comandi · calendario notizie e orari di mercato (anche la chiusura anticipata delle intraday nelle mezze sedute) |
| `grafico.py` | immagine allegata ai segnali di entrata, con il numero del segnale (matplotlib, caricato solo al primo segnale) |
| `comandi.py` | risposte ai comandi in chat (`/stato`, `/posizioni`, `/resoconto`, `/agenda`, `/pl`, `/segnale`, `/aiuto`) |
| `testi.py` | numeri, prezzi, dollari e durate all'italiana, uguali in tutti i messaggi (`−1,05 R`, `7.388,80`, `−9,30 $`, `3 giorni e 4 ore`, numero del segnale ` #27`) |
| `registro.py` · `stato.py` · `ritardi.py` · `buongiorno.py` | esiti teorici e numeri dei segnali (`riserva_numero`) · memoria su file · ritardo dei dati · messaggio delle 07:50 |
| `backtest.py` · `backtest_sperimentale.py` · `verifica_backtest.py` | backtest del bot · strategie non nel bot · confronto bot/backtest |
| `backtest_azioni.py` | ORB e ritracciamento su tutte le azioni dell'elenco CFD Revolut, con la commissione delle azioni |

**Aggiungere una strategia:**
1. aggiungi una riga in `STRATEGIE` (`strategie_config.py`);
2. scrivi la funzione del segnale in `strategies.py`;
3. aggiungi il job in `JOB_STRATEGIE` (`main.py`).

Un test controlla che ogni strategia del catalogo abbia il suo job.

## 🧪 Test

```bash
pip install -r requirements-dev.txt
python -m pytest -q tests      # offline, dati simulati, pochi secondi
```

Partono anche su GitHub a ogni pull request: se compare la ❌ rossa, non unire la PR.

---

## 🧱 Limiti

- **Dati Yahoo, non Revolut.**
  - Prezzi e spread del CFD sono diversi: confronta sempre con l'app.
  - Per l'oro il ritardo è di 10 minuti, quindi i controlli girano 12 minuti dopo la chiusura della candela.
  - Gli altri strumenti si controllano 2 minuti dopo; il ritardo reale è misurato nel resoconto.
- **Posizioni solo teoriche.** Il bot non sa cosa hai aperto davvero. Il promemoria di chiusura (10 minuti prima) e il messaggio "segnale concluso" valgono per le posizioni teoriche: se hai già chiuso, o sei entrato a un prezzo o con uno stop diversi, regolati con quello che hai su Revolut. "Segnale concluso" usa i prezzi Yahoo (per l'oro il future, non lo spot di Revolut) e arriva qualche minuto dopo il tocco.
- **Calendario a mano.**
  - Festivi e notizie mancanti non vengono bloccati.
  - Senza date aggiornate, le strategie diverse dagli ORB su azioni possono leggere candele vecchie: ignora quei segnali.
- **Strategie correlate.** ANT, AVGO e Nasdaq si muovono spesso insieme, così come S&P 500 e Nasdaq. Più segnali nella stessa direzione sono quasi la stessa scommessa.
- **Token Telegram.** Non compare nei log, ma attenzione a non copiarlo in giro dentro un messaggio d'errore.

---

*Non costituisce consulenza finanziaria. Il trading con leva comporta rischio di perdita del capitale.*
