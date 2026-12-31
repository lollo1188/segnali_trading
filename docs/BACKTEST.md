# 🔬 Backtest

```bash
python3 backtest.py bot           # VWAP Reversal, London Sweep, Kumo Oro 4H e Kumo Nasdaq 1H
python3 backtest.py orb           # ORB S&P500 (60 giorni)
python3 backtest.py azioni        # ORB su CAT e AVGO (60 giorni)
python3 backtest.py trend         # ritracciamento nel trend, S&P500 giornaliero (dal 1993)
python3 backtest.py trend_azioni  # stessa idea su CAT e AVGO
python3 backtest.py nuovi         # strategie del bot su altri CFD Revolut
python3 verifica_backtest.py      # controlla che bot e backtest diano gli stessi segnali
python3 backtest.py r_attesi      # R medio a trade per il resoconto del sabato (da copiare in strategie_config.R_ATTESO)
# strategie_config.R_STORICO (prova su molti anni, dati Dukascopy) non si ricalcola da solo: va aggiornato a mano
python3 backtest.py tp1           # metà al TP1 e stop a pareggio (come nei messaggi) contro solo stop e target
python3 backtest.py limite        # ordine limite al prezzo del segnale contro entrata a mercato (candele da 5 minuti)
python3 backtest_azioni.py scarica && python3 backtest_azioni.py   # ORB e ritracciamento su tutte le azioni dell'elenco Revolut
COSTI_X=2 python3 backtest.py orb # stress test: spread moltiplicati per 2

python3 backtest_sperimentale.py      # 4 strategie storiche, non nel bot (Surfista, Pendolo, Rompighiaccio, Barile Caldo)
python3 backtest_sperimentale.py orb  # varianti ORB non nel bot (Liquidity Grab, Initial Balance, Gap Fill, Regime)
```

Il backtest usa gli stessi indicatori e le stesse regole d'ingresso del bot (`strategies.py`), le stesse regole d'uscita del registro (`esiti.py`) e gli stessi costi, orari (oro e strategie USA) e pause tra segnali (`strategie_config.py`), con la stessa chiusura anticipata nelle mezze sedute (`news_filter.py`).

**Profit Factor (PF)** = profitti netti / perdite nette su tutti i trade, costi inclusi, compresi quelli chiusi a fine sessione senza toccare stop né target (colonna `Open`). Con meno di circa 100 trade il PF non è affidabile.

## Risultati

| Strategia | Dati | Risultato | Giudizio |
|---|---|---|---|
| Ritracciamento S&P 500 | giornaliero dal 1993 | PF ≈1,43 sia nello sviluppo (70%) sia nella verifica (30%), 506 trade | **la più solida** |
| Ritracciamento Nasdaq 100 | giornaliero dal 1985 | PF 1,27 sviluppo, 1,56 verifica, 505 trade, 1,22 con costi doppi (uscita alla chiusura); con l'uscita all'apertura del giorno dopo come il bot PF 1,13 su 609 trade | in solo registro; sovrapposto all'S&P 500 il 70% dei giorni (vedi "Controlli sulle strategie da seguire") |
| Ritracciamento AVGO | giornaliero dal 2010 | PF 0,98 su 262 trade con la commissione azioni (solo spread: 1,39 sviluppo, 1,77 verifica) | nessun vantaggio dopo i costi; prima sembrava merito del trend del titolo (vedi sotto) |
| Ritracciamento CAT | giornaliero | PF 0,90 sviluppo, 0,92 verifica | nessun vantaggio, non inclusa |
| ORB S&P500 | 60 giorni a 15 min | PF 1,40 su 59 trade, 1,22 con costi doppi | **non regge**: su 10 anni di Dukascopy PF 0,98 su 3.149 trade |
| ORB CAT / AVGO | 60 giorni a 15 min | PF 0,37 (42 trade) / 0,38 (49 trade) con la commissione azioni (solo spread: 1,25 / 1,30) | in perdita, in solo registro |
| VWAP Reversal Oro | 60 giorni | PF 1,71 su 10 trade | campione troppo piccolo; non testabile su più anni con dati gratuiti |
| London Sweep Oro | 60 giorni | PF 0,69 su 8 trade | in perdita; su 8 anni di oro spot PF 0,81 su 145 trade (vedi "Storia lunga con Dukascopy") |
| Kumo Rider Oro 4H | 2 anni | PF 2,29 su 11 trade (candele a orario fisso, 31/12/2026) | su 23 anni di oro spot PF 1,32 su 143 trade con commissione notturna (solo indicativo: 8 segnali su 15 in comune col future); incerta nell'ultimo decennio, non dimostrata |
| Kumo Rider Nasdaq 1H | 2 anni | 5 trade, tutti in perdita | in perdita; su 8 anni di CFD Nasdaq 100 PF 0,63 su 39 trade |
| ORB ANT | — | quotata dal 19/11/2026 | backtest impossibile |

Misure del 27/11/2026 (strategie del bot) e del 9/12/2026 (`nuovi`); le righe delle azioni sono state ricalcolate il 12/12/2026 con la commissione di trading (vedi "Costi usati"). I PF scritti in passato per le strategie sull'oro e sul Nasdaq (1.84, 1.55, 1.62, 1.51) non sono confermati.

- **AVGO** (con il solo spread; con la commissione azioni il vantaggio sparisce, PF 0,98): il rendimento era piccolo (circa +17% in 16 anni, ≈1% l'anno a rischio 1%, in mercato circa il 15% dei giorni). Funziona anche senza il filtro sulla media a 200 giorni: gran parte del vantaggio può dipendere dal trend eccezionale del titolo, scelto col senno di poi.
- **ORB:** circa due trade su tre chiudono a fine sessione senza toccare stop né target (37 su 59 per l'S&P 500).
- **Ritracciamento:** il backtest esce alla chiusura, il bot all'apertura del giorno dopo. La riga "Uscita apertura dopo (live)" di `backtest.py trend` mostra la differenza.

## Strategie del bot su altri CFD (`backtest.py nuovi`)

Strumenti e criteri sono stati fissati **prima** di vedere i risultati. Per passare servono:
- almeno 30 trade;
- PF ≥ 1,2;
- PF > 1 in entrambe le metà del periodo (per il ritracciamento: sviluppo 70% e verifica 30%);
- PF > 1,1 con costi doppi.

Passa solo il **Ritracciamento Nasdaq 100**. Non passano:
- ORB US 30: PF 1,04 su 43 trade;
- ORB Russell 2000: PF 1,36 su 65 trade, ma 0,96 nella prima metà. I volumi sono quelli di IWM, perché Yahoo non li dà per `^RUT`;
- Ritracciamento US 30 (PF 1,15 e 1,13) e Russell 2000 (0,90 e 1,07);
- VWAP Reversal su argento e platino, Kumo 4H su argento, platino, WTI, Brent e Treasury 10 anni: 6–17 trade ciascuno, troppo pochi.
- ORB Nasdaq 100 (prova a parte del 16/12/2026, stesse regole dell'ORB S&P500, 60 giorni dal 24/09 al 15/12): PF 1,17 su 56 trade, 0,90 nella prima metà e 1,69 nella seconda, 1,08 con costi doppi. **Scartato al 16/12, da ripetere con dati nuovi.** L'89% dei suoi segnali arriva lo stesso giorno e nella stessa direzione dell'ORB S&P500, quindi anche se passasse aggiungerebbe pochi segnali davvero diversi.

Da ripetere a metà marzo 2027, quando Yahoo avrà 60 giorni di dati nuovi: l'ORB Nasdaq 100 e le varianti più larghe del VWAP Oro (RSI 40/60 invece di 35/65, target ad almeno 1,2 volte il rischio invece di 1,5). Al 16/12 il VWAP più largo passava i criteri, ma con solo 1–3 trade in più in due mesi: troppo pochi per cambiare il bot.

## Storia lunga con Dukascopy (30–31/12/2026)

Yahoo dà 60 giorni a 15 minuti e 2 anni a 1 ora: troppo pochi trade per giudicare le strategie intraday. Per questo le strategie del bot sono state provate anche su anni di dati di Dukascopy Bank, gratuiti e senza conto.

**Fonte dei dati:** il repository GitHub **[Leo4815162342/dukascopy-node](https://github.com/Leo4815162342/dukascopy-node)**, una libreria Node.js open source che scarica lo storico di Dukascopy. Per ogni strumento sono stati scaricati bid e ask a 15 minuti, e il backtest usa il prezzo medio:

```
npx dukascopy-node -i xauusd -from 2003-05-05 -to 2026-12-30 -t m15 -p bid -v -f csv     # e -p ask
npx dukascopy-node -i usatechidxusd -from 2019-01-01 -to 2026-12-30 -t m15 -p bid -v -f csv
```

- **Strumenti usati:**
  - oro spot `xauusd` (dal 2003) e argento `xagusd`;
  - CFD sugli indici `usa500idxusd`, `usatechidxusd`, `usa30idxusd`, `ussc2000idxusd`;
  - Brent, WTI, gas naturale, gasolio e T-Bond;
  - ETF `spyususd`, `iwmususd`, `gldususd`, solo per i volumi;
  - 505 azioni USA dell'elenco Revolut (`*ususd`).
- **Proxy:** nelle sessioni cloud serve `NODE_USE_ENV_PROXY=1`, perché Node non usa da solo il proxy.
- **Script:** gli script di prova non sono nel repository. Usano le funzioni di `backtest.py` (`cattura_segnali` con i dati Dukascopy), quindi regole e costi sono quelli del bot.
- **Kumo Nasdaq:** solo la seduta 9:30–16:00 di New York, con candele orarie che iniziano alle :30 come `^NDX` di Yahoo.
- **Candele più lunghe:** a 1 ora e a 4 ore sono ricavate dalle candele a 15 minuti.

**Controlli fissati prima di vedere i risultati:**
- **Dati affidabili:** negli stessi mesi di Yahoo, almeno 2 segnali su 3 in comune (stessa direzione, entro 1 ora).
- **Strategia valida:** almeno 30 trade, PF ≥ 1,2, PF > 1 in entrambe le metà, PF > 1,1 con costi doppi.

**Limite importante: i volumi.** I volumi dei CFD di Dukascopy su indici e oro non sono quelli degli scambi veri, e le strategie che li usano (VWAP Oro, ORB con il filtro sul VWAP) danno segnali diversi.
- **Indici:** si usano i volumi dell'ETF corrispondente (SPY per l'S&P 500). Funziona: l'ORB S&P 500 ha 55 segnali su 58 in comune con Yahoo.
- **Azioni:** i volumi delle azioni di Dukascopy funzionano. L'ORB ha 39 segnali su 44 in comune con Yahoo per CAT e 42 su 47 per AVGO.
- **Oro:** i volumi dell'ETF GLD non funzionano (vedi sotto).

### Oro spot come riserva di Yahoo

Dopo il 30/12/2026 Yahoo non dava l'oro a 15 minuti chiedendo pochi giorni. La prova usa gli stessi 60 giorni del future. Criteri fissati prima: almeno 2 segnali su 3 in comune e R medio dello stesso segno, al massimo 0,3 R peggiore.

| | Future `GC=F` | Oro spot | In comune | Esito |
|---|---|---|---|---|
| VWAP Oro | 12 trade, PF 2,62, +0,60 R | 30 trade, PF 0,64, −0,23 R | 10 su 12 | **non passa**: 20 segnali in più che perdono (−0,41 R), per i volumi diversi |
| London Oro | 8 trade, PF 0,54, −0,36 R | 9 trade, PF 0,46, −0,44 R | 7 su 8 | passa, ma la strategia perde |

Nessuna riserva con lo spot: il bot resta su Yahoo, con il ripiego su 7 giorni (`strategies.get_data`).

### Strategie del bot su molti anni

| Strategia | Dati | Segnali in comune con Yahoo | Trade | PF | Metà 1 / 2 | Costi doppi | Esito |
|---|---|---|---|---|---|---|---|
| ORB S&P 500 | 2017–2026, volumi SPY | 55 su 58 | 3.149 | 0,98 | — | 0,81 | **non regge** (vedi sotto) |
| ORB Nasdaq 100 | 2019–2026 | 52 su 55 | 2.297 | 1,03 | — | — | non regge |
| ORB US 30 | 2019–2026 | 49 su 52 | 2.264 | 0,90 | — | — | non regge |
| ORB Russell 2000 | 2019–2026 | 48 su 62 | 2.113 | 0,96 | — | — | non regge |
| London Sweep Oro | 2019–2026 | 7 su 8 | 145 | 0,81 | 0,77 / 0,83 | 0,75 | **non regge**: perde in 6 anni su 8 |
| Kumo Rider Nasdaq 1H | 2019–2026 | 4 su 5 | 39 | 0,63 | 0,49 / 0,85 | 0,52 | **non regge**: perde in 5 anni su 8 |
| Kumo 1H S&P 500 | 2019–2026 | 7 su 8 | 44 | 0,80 | — | — | non regge |
| Kumo 1H US 30 | 2019–2026 | 10 su 12 | 50 | 0,82 | — | — | non regge |
| Kumo 1H Russell 2000 | 2017–2026, prima del 2019 volumi IWM | 34 su 44 tra IWM e CFD | 62 | 0,99 | — | — | **non regge**: PF 1,25 sul 2019–2026, ma 0,51 sul 2017–2018 |
| Momentum intraday S&P 500 (ultima mezz'ora nella direzione della prima) | 2012–2026 | — | 3.547 | 0,75 | — | — | non regge: PF 0,95 già senza costi |
| VWAP su materie prime | 2019–2026 | — | oltre 1.000 ciascuna | 0,76–0,97 | — | — | non regge |

- **Kumo 4H su altre materie prime** (2019–2026, candele a orario fisso, vedi sotto):
  - Brent: PF 0,38;
  - WTI: PF 1,16, ma 0,90 nella seconda metà;
  - gas naturale: PF 0,86;
  - gasolio: PF 1,04;
  - T-Bond: PF 0,65.
  - Argento 2010–2026: PF 0,93 su 111 trade.
  - Nessuna regge.
- **ORB su tutte le azioni** (505 azioni dell'elenco Revolut, 2023–2026, 370.569 trade):
  - con la commissione azioni: PF 0,23, −0,58 R a trade, 0,21 / 0,26 nelle due metà, nessuna azione in guadagno;
  - senza costi: PF 0,99, con 242 azioni su 505 positive.
  - La commissione costa in media 0,57 R a trade. **Non regge.**

### ORB S&P 500: perché il backtest a 60 giorni sembrava buono

Sugli stessi 3.149 trade (2017–2026):

| | PF | R medio a trade |
|---|---|---|
| Senza costi | 1,13 | +0,06 |
| Con i costi Revolut | 0,98 | −0,01 |
| Solo long / solo short, con i costi | 1,02 / 0,95 | +0,01 / −0,03 |

- **Costi:** un piccolo vantaggio c'è, ma i costi (circa 0,07 R a trade, per gli stop stretti) lo annullano.
- **Anno per anno:** nessun anno supera PF 1,21, e cinque anni su dieci sono sotto 1.
- **Finestre di 60 giorni**, come il backtest del bot, su 506 finestre:
  - il 55% è in perdita;
  - un risultato di +0,16 R o meglio, come il backtest Yahoo di dicembre 2026, esce nel 12% dei casi.

### Kumo Oro 4H: 23 anni, commissione notturna e candele a 4 ore

Fino al 31/12/2026 l'inizio delle candele a 4 ore dipendeva dalla stagione del primo giorno dei dati, per l'ora legale. Spostarlo di un'ora cambiava il risultato del Kumo Oro 2003–2026 da PF 1,12 a 1,29. Dalla PR #57 le candele iniziano sempre alle 00, 04, 08… UTC, una griglia scelta prima di vedere i risultati.

Oro spot 2003–2026, candele a orario fisso:
- **Commissione notturna:** 6,8% annuo, contata a ogni passaggio delle 23:00. Nel caso prudente è applicata anche agli short.
- **Durata dei trade:** in media 1,1 notti; più di metà dei trade si chiude in giornata. Costo medio della notturna: 0,035 R.

| | Trade | PF | R medio | Metà 1 / 2 | Costi doppi |
|---|---|---|---|---|---|
| Senza commissione notturna | 143 | 1,39 | +0,23 | 1,43 / 1,35 | — |
| Con commissione notturna (prudente) | 143 | **1,32** | +0,20 | 1,38 / 1,27 | 1,19 |
| Solo 2003–2009, con commissione notturna | 38 | 1,34 | +0,21 | — | — |

**Robustezza:** stesse regole sulle 4 griglie possibili delle candele a 4 ore. La griglia del bot resta quella delle 00 UTC; la prova non serve a sceglierne un'altra.

| Inizio candele | Trade | PF (notturna prudente) | Metà 1 / 2 | Costi doppi |
|---|---|---|---|---|
| **00 UTC (bot)** | 143 | 1,32 | 1,38 / 1,27 | 1,19 |
| 01 UTC | 125 | 1,33 | 1,82 / 0,99 | 1,20 |
| 02 UTC | 133 | 1,12 | 1,39 / 0,93 | 0,97 |
| 03 UTC | 133 | 1,24 | 1,59 / 0,97 | 1,12 |

- **Su tutto il periodo:** positivo con ogni griglia, in media circa +0,16 R a trade.
- **Nell'ultimo decennio** (seconda metà): sopra 1 solo con la griglia del bot; con le altre è in pari. Il vantaggio è chiaro fino al 2015 circa, poi incerto.
- **Verifica statistica:** i 143 trade sono stati ricampionati 20.000 volte. Con la griglia del bot la media viene zero o negativa nel 5,7% dei casi; con le altre griglie tra il 6% e il 27%. Il vantaggio **non è dimostrato**: per dimostrarlo servirebbero diverse centinaia di trade, cioè decenni a 6 trade l'anno.
- **Argento** con le stesse regole e la stessa griglia: PF 0,93 su 111 trade. Non conferma l'oro.
- **Spot e future:** negli stessi 2 anni di Yahoo (fino a dicembre 2026) il future `GC=F` dà 15 trade, PF 3,70, +0,97 R, e lo spot 13 trade, PF 2,99, +0,82 R. Il risultato è simile, ma i segnali in comune sono 8 su 15, sotto la soglia di 2 su 3. Con candele a 4 ore e segnali rari, piccole differenze di prezzo spostano il segnale di una candela o di un giorno. Per il bot, che usa il future, la prova su 23 anni è quindi **solo indicativa**.

### VWAP Oro con i volumi di GLD

Prezzi dell'oro spot con i volumi dell'ETF GLD, confrontati con Yahoo negli stessi 60 giorni.
- **Esito:** solo 1 segnale su 12 in comune, sotto la soglia di 2 su 3, quindi nessun backtest lungo.
- **Perché:** GLD si scambia solo nell'orario di Wall Street, mentre molti segnali veri arrivano tra le 8:00 e le 10:00 italiane.
- **Conclusione:** con dati gratuiti il VWAP Oro non si può testare su più anni.

## Controlli sulle strategie da seguire (31/12/2026)

### Ritracciamento per periodo

Dati giornalieri di Yahoo. Uscita all'apertura del giorno dopo, come il bot; spread e commissione notturna inclusi.

| Periodo | S&P 500 (dal 1993) | Nasdaq 100 (dal 1985) |
|---|---|---|
| Tutto | PF 1,42, +0,06 R, 506 trade | PF 1,13, +0,02 R, 609 trade |
| 1985–1994 | 0,59 (18 trade) | 0,44 e 0,87 |
| 1995–2009 | 1,52–1,77 | 1,11–1,83 |
| 2010–2014 | 1,19 | 1,54 |
| 2015–2019 | 1,37 | 0,83 |
| 2020–2024 | 1,77 | 2,48 |
| 2025–2026 | 0,99 (35 trade) | 1,01 (34 trade) |
| Ultimi 10 anni | 1,49 | 1,64 |
| Anni in perdita | 12 su 32 | 19 su 41 |

- **S&P 500:** positivo in quasi ogni periodo di 5 anni, senza indebolirsi negli ultimi anni.
- **Nasdaq 100:** più irregolare, con periodi lunghi in perdita. Con l'uscita all'apertura del giorno dopo è più debole che con l'uscita alla chiusura (PF 1,27 e 1,56 nella tabella "Risultati").

### Perdite di fila e calo massimo

Esempio con 1 R = 40 $. "Caso brutto" = 1 su 20 rimescolando l'ordine dei trade 5.000 volte.

| Strategia | Trade l'anno | Vinti | Peggior serie storica | Calo massimo storico | Calo nel caso brutto |
|---|---|---|---|---|---|
| Ritracciamento S&P 500 | 15 | 70% | 5 perdite di fila | 3,9 R (156 $) | 8,8 R (353 $) |
| Ritracciamento Nasdaq 100 | 15 | 65% | 6 | 13,3 R (534 $) | 14,0 R (560 $) |
| Kumo Oro 4H | 6 | 43% | 6 (rimescolati: fino a 12) | 9,0 R (360 $) | 17,9 R (716 $) |

### Sovrapposizioni (dal 2003)

- **Ritracciamento S&P 500 e Nasdaq 100:** in posizione insieme il 70% dei giorni. Sui trade aperti insieme danno lo stesso esito il 78% delle volte (correlazione 0,69): tenerli tutti e due è quasi raddoppiare il rischio sullo stesso trade.
- **Ritracciamento S&P 500 e Kumo Oro:** insieme solo il 5% dei giorni dell'S&P 500, quindi quasi indipendenti.
- **Insieme:**
  - S&P 500 + Kumo Oro: PF 1,37, calo massimo 9,3 R;
  - aggiungendo il Nasdaq 100: PF 1,36, calo massimo 12,3 R.

### Quadro finale

| Strategia | Giudizio |
|---|---|
| Ritracciamento S&P 500 | vantaggio confermato su decenni: la strategia principale |
| Kumo Oro 4H | positiva su 23 anni di oro spot con ogni griglia (indicativo per il future), ma incerta nell'ultimo decennio e non dimostrata: rischio ridotto (per esempio la metà) |
| Ritracciamento Nasdaq 100 | più debole del previsto e sovrapposta all'S&P 500: solo registro |
| VWAP Oro | non testabile su più anni: da giudicare con il registro |
| ORB S&P 500, London Oro, Kumo Nasdaq | non reggono su molti anni |
| ORB e ritracciamento azioni | i costi annullano il vantaggio |

Quali strategie sono attive dipende dalle variabili su Railway (`STRATEGIE_SPENTE`, `STRATEGIE_OMBRA`), non da questo documento.

## Tutte le azioni dell'elenco Revolut (`backtest_azioni.py`)

> ⚠️ Risultati calcolati con il solo spread (0,04%), prima di scoprire la commissione di trading dello 0,25% a esecuzione (vedi "Costi usati"): con i costi reali sono tutti peggiori. Nessuna conclusione cambia, perché già nessuna strategia passava.

Una strategia provata su una o due azioni scelte perché conosciute (AVGO, CAT) rischia di premiare il titolo e non la strategia. `backtest_azioni.py` applica le regole del bot a **tutte le 3.312 azioni** dell'elenco CFD Revolut e giudica l'insieme, con criteri fissati prima dei risultati (nell'intestazione dello script). Contano le 1.745 azioni liquide (almeno 20 milioni $ scambiati al giorno). Al 11/12/2026:

| Strategia | Trade | PF | R medio a trade | PF metà 1 / 2 | Spread doppio | Azioni positive | Esito |
|---|---|---|---|---|---|---|---|
| ORB azioni (60 giorni, 15 min) | 81.685 | 0,94 | −0,02 | 0,85 / 1,05 | 0,86 | 44% | non passa |
| Ritracciamento azioni (tutta la storia) | 485.205 | 1,07 | +0,01 | 1,06 / 1,07 (prima e dal 2016) | 1,03 | 64% | non passa |

- **ORB:** sulle azioni in generale perde un po' dopo i costi. Il pareggio di CAT e AVGO è in linea: oscillazioni casuali attorno allo zero.
- **Ritracciamento:** un vantaggio c'è ed è stabile nel tempo, ma è troppo piccolo (+0,01R a trade, contro +0,06R sull'indice S&P 500). Ed è sovrastimato: l'elenco contiene solo le società quotate oggi, quelle fallite mancano. Il +0,06R di AVGO è tra i risultati migliori del gruppo, scelto col senno di poi.
- **Due strategie dagli studi** (`python3 backtest_azioni.py studi`), regole fissate prima dei risultati:

  | Strategia | Trade | PF | R medio a trade | PF prima / dal 2016 | Esito |
  |---|---|---|---|---|---|
  | Deriva dopo gli utili (±5% con volume triplo, 20 giorni, long e short) | 58.242 | 1,00 | 0,00 | 0,99 / 1,01 | non passa |
  | — solo long | 31.051 | 1,22 | +0,07 | | |
  | — solo short | 27.191 | 0,75 | −0,09 | | |
  | Massimi a 52 settimane (long, 20 giorni) | 60.286 | 1,15 | +0,06 | 1,21 / 1,08 | non passa |
  | **Riferimento: acquisto in date qualsiasi** (stesso stop, 20 giorni, stessi costi) | 486.710 | 1,14 | **+0,055** | 1,14 / 1,14 | |

  Il riferimento spiega quasi tutto: comprare un'azione dell'elenco in un giorno qualsiasi e tenerla 20 giorni rende già +0,055R, per la salita del mercato e perché l'elenco contiene solo le società sopravvissute. I massimi a 52 settimane fanno +0,005R in più (e dal 2016 peggio del caso), la deriva dopo gli utili circa +0,02R sui long e circa −0,03R sugli short. **Nessuna delle strategie provate sulle azioni batte l'acquisto a caso.**
- **ETF dell'elenco** (`python3 backtest_azioni.py etf` e `etf studi`): 278 ETF liquidi, esclusi a priori quelli a leva o inversi e quelli quasi fermi (monetari, obbligazionari brevi). Nessuna strategia passa:

  | Strategia | Trade | PF | R medio | PF prima / seconda metà | Spread doppio |
  |---|---|---|---|---|---|
  | ORB (60 giorni) | 15.704 | 1,06 | +0,03 | 0,71 / 1,55 | 0,86 |
  | Ritracciamento | 61.665 | 1,11 | +0,02 | 1,15 / 1,08 | 1,04 |
  | Deriva dopo un giorno forte (gli ETF non hanno utili) | 1.242 | 0,81 | −0,08 | 0,68 / 0,91 | 0,81 |
  | Massimi a 52 settimane | 7.796 | 1,13 | +0,05 | 0,98 / 1,24 | 1,10 |
  | Riferimento: acquisto a caso, 20 giorni | 55.336 | 1,01 | +0,004 (+0,03 dal 2016) | | |

  I massimi a 52 settimane battono l'acquisto a caso (+0,05 contro +0,004), ma solo dal 2016: prima perdevano. L'ORB è positivo solo nel secondo mese. Molti ETF seguono lo stesso indice, quindi i trade non sono indipendenti.
- Dati: Yahoo ha alcune candele sbagliate e prezzi aggiustati quasi a zero nei dati vecchi; esclusi i trade con |R| > 20 o ingresso sotto 1 $ (131 su 808.000).

## Bot e backtest coincidono

`python3 verifica_backtest.py` riesegue le funzioni del bot su ogni controllo storico e le confronta con il backtest. Usa gli stessi orari dello scheduler, gli stessi dati che Yahoo dava in quel momento e le stesse pause tra segnali. Il controllo gira da solo ogni sabato su GitHub (scheda Actions, "Verifica bot e backtest"): se qualcosa non coincide fallisce e GitHub ti manda una mail. Si può anche lanciare a mano con "Run workflow".

Al 31/12/2026 i segnali e i prezzi coincidono per tutte le strategie verificate. I conteggi cambiano di settimana in settimana, perché Yahoo dà solo gli ultimi 60 giorni a 15 minuti: fa fede il controllo automatico del sabato.

| Strategia | Segnali uguali |
|---|---|
| VWAP Reversal | 12/12 |
| London Sweep | 8/8 |
| Kumo Oro | 12/12 |
| Kumo Nasdaq | 5/5 |
| ORB S&P500 | 56/56 |
| ORB CAT (solo registro) | 42/42 |
| ORB AVGO (solo registro) | 44/44 |
| Ritracciamento S&P500 | 152/152 eventi in 4 anni |

## Costi usati

- **Spread** andata e ritorno, in % del valore della posizione:

  | Strumento | Spread | Fonte |
  |---|---|---|
  | S&P 500 | ≈0,019% | schermata d'ordine |
  | Azioni ed ETF | ≈0,039% **+ commissione 0,25% a esecuzione = 0,54%** | KID Revolut del 28/04/2026; commissione dall'estratto conto (08–12/2026) |
  | Materie prime | ≈0,038% | KID Revolut del 28/04/2026 |
  | Indici | ≈0,004% (nei backtest prudenzialmente 0,02%) | KID Revolut del 28/04/2026 |
  | Oro (XAU:CFD) | ≈0,008% | schermata d'ordine |

- **Commissione di trading:** solo sui CFD su azioni ed ETF, 0,25% del valore a ogni esecuzione (tra 0,23% e 0,27% su 49 titoli), quindi 0,5% andata e ritorno. Non compare nella dichiarazione P&L, solo nell'estratto conto. Fino al 12/12/2026 i backtest delle azioni usavano solo lo spread (0,04%): i risultati sulle azioni calcolati prima di quella data sono **ottimisti**. Con la commissione, sugli stessi dati: ORB CAT PF 0,37 (42 trade), ORB AVGO PF 0,38 (49 trade), Ritracciamento AVGO PF 0,98 (262 trade, prima 1,44).
- **Commissione notturna long:**
  - in generale: valore × (tasso base ≈3,8% + mark-up 3%) / 365, cioè ≈6,8% annuo, usata nei backtest giornalieri;
  - oro: ≈0,015% al giorno (≈5,3% annuo), con margine 5%;
  - **quando:** il KID non indica l'orario. Nell'estratto conto (agosto–dicembre 2026, 63 addebiti) 53 compaiono tra le 17:40 e le 18:10 di New York, cioè di solito 23:40–00:10 italiane (un'ora prima nelle settimane con l'ora legale sfasata): Revolut segue la chiusura della giornata di New York, probabilmente il rollover delle 17:00 (23:00 italiane), orario non confermato. Gli addebiti del venerdì sono in media 2–3 volte più grandi: probabilmente includono il weekend. Gli altri 10 sono di giorno, senza ordini vicini: conguagli;
  - quindi le intraday chiuse entro le 21:45 italiane, come dicono i messaggi, non la pagano. Il registro la conta per ogni giorno di calendario in posizione (quindi solo Kumo e Ritracciamento), il backtest solo per il Ritracciamento (vedi "Limiti").

Spread e tassi variano per orario e strumento: ricontrollali nell'app.

## TP1: conviene chiudere metà prima?

`python3 backtest.py tp1` confronta, sugli stessi segnali, "solo stop e target" con "metà al TP1 (1,5R) e stop a pareggio sul resto". Al 10/12/2026, su circa 60 giorni:

| Strategia | Solo stop e target | Con TP1 | Trade |
|---|---|---|---|
| ORB S&P500 | +0,17 R a trade | +0,18 R a trade | 60 |
| ORB CAT | +0,04 R | +0,04 R | 41 |
| ORB AVGO | +0,02 R | +0,01 R | 48 |
| London Sweep (metà al target, trailing $4) | −0,12 R | +0,07 R | 7 |

Per l'ORB la differenza è rumore: 38 trade su 60 si chiudono a fine giornata senza toccare né stop né target, quindi il TP1 entra in gioco di rado. Su Revolut take profit e stop loss chiudono tutta la posizione, e la metà al TP1 andrebbe chiusa a mano. Per questo dal 10/12/2026 i messaggi dell'ORB indicano solo stop e target, e dall'11/12/2026 anche quelli del London Sweep: su 7 trade la differenza è rumore, e chiudere metà e spostare lo stop mobile andrebbe fatto a mano.

## Ordine limite o a mercato?

Su Revolut take profit e stop loss si impostano solo dopo l'esecuzione dell'ordine. `python3 backtest.py limite` prende i segnali del backtest e simula cosa succede dopo con candele da 5 minuti, da quando puoi davvero inserire l'ordine: 5 minuti dopo la chiusura della candela per l'ORB, 15 minuti per l'oro (i dati dell'oro arrivano con circa 10 minuti di ritardo). La sessione finisce alle 15:45 ET per l'ORB (12:45 nelle mezze sedute, come il bot, dal 16/12/2026) e alle 21:45 italiane per l'oro. Al 11/12/2026, in R a segnale, spread incluso:

| Strategia | Prezzo del segnale (teorico) | A mercato | Limite 15 min | Limite 1 ora | Limite fino a chiusura | Segnali |
|---|---|---|---|---|---|---|
| ORB S&P500 | +0,19 | **+0,17** | +0,03 | +0,05 | +0,10 | 60 |
| ORB CAT | +0,05 | 0,00 | +0,03 | −0,03 | −0,02 | 41 |
| ORB AVGO | +0,02 | −0,01 | −0,02 | −0,03 | −0,01 | 48 |
| VWAP Oro | +0,53 | **−0,07** | +0,20 | **+0,60** | +0,50 | 11 |

- **ORB:** entra a mercato. Il limite viene eseguito soprattutto quando il breakout fallisce e il prezzo torna indietro, quindi peggiora il risultato.
- **VWAP Oro:** con 15 minuti di ritardo l'entrata a mercato perde quasi tutto il vantaggio; un limite al prezzo del segnale valido circa un'ora lo conserva. Su 11 segnali però è solo un'indicazione.
- Dall'11/12/2026 il messaggio del VWAP Oro indica un ordine limite valido 1 ora, e il registro conta solo i trade eseguiti. Per questo in `R_ATTESO` il VWAP Oro usa la riga "limite 1h": +0,73 R a trade su 9 eseguiti (11 segnali). `python3 backtest.py r_attesi` lo calcola già così.

## Limiti

- Yahoo dà solo circa 60 giorni di dati a 15 minuti: le strategie intraday si testano su poche decine di trade. Per questo c'è la prova su molti anni di Dukascopy (vedi "Storia lunga con Dukascopy"); il VWAP Oro non si può testare così.
- Nessun backtest include il filtro notizie.
- Non sono simulati:
  - il TP1 al 50% e il trailing del London Sweep (solo nel confronto `backtest.py tp1`);
  - la commissione notturna nel Kumo, che esce comunque dopo circa 10 giorni (simulata solo nella prova Dukascopy del Kumo Oro: costa in media 0,035 R a trade).
- Se nella stessa candela si toccano stop e target, conta lo stop.
- **ORB BASE** (`backtest.py orb`) riproduce il bot:
  - opening range alle 09:30 di New York;
  - candele valutate 09:45–15:15 ET;
  - al massimo un LONG e uno SHORT al giorno;
  - chiusura alle 15:45 ET (12:45 nelle mezze sedute).
- **ORB azioni** (`backtest.py azioni`) usa lo stesso codice dell'ORB BASE con i parametri del bot per le azioni:
  - OR fino a 3 × ATR;
  - stop massimo 3% (CAT) e 4% (AVGO);
  - candele valutate 09:45–14:00 ET;
  - spread delle azioni.

  Anche le varianti di `backtest_sperimentale.py` e il Surfista usano l'orario di New York. Rompighiaccio usa gli ultimi 60 giorni, il massimo che Yahoo dà a 15 minuti; esce alla chiusura della candela dopo l'ingresso, quindi i suoi trade risultano tutti "Open".
