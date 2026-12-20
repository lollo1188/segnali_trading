---
name: nuova-strategia
description: Mette alla prova una nuova strategia, un nuovo strumento o una variante di una strategia del bot segnali_trading (orari diversi, filtri più larghi, altro CFD) con un backtest onesto - criteri fissati prima di vedere i risultati, stesse regole e costi del bot, metà del periodo, costi doppi, sovrapposizione con le strategie esistenti - e dà un esito netto PASSA / NON PASSA con la riga da aggiungere in docs/BACKTEST.md. Usala quando l'utente chiede "fai il backtest di...", "proviamo X su Y", "e se allentassimo...", "conviene aggiungere...", "potrei avere più segnali con...", o vuole ripetere una prova già fatta, anche se non nomina la skill. Non modifica il bot senza conferma.
---

# Provare una nuova strategia o variante

L'utente scrive in italiano e non è uno sviluppatore: spiega con parole semplici,
risultati in tabelle piccole, esito chiaro. Il bot non si tocca: si misura e basta.

## 1. Prima dei risultati: ipotesi e criteri

Scrivi all'utente, **prima di lanciare qualsiasi backtest**, cosa provi e come giudicherai.
Non cambiare i criteri dopo aver visto i numeri.

- **Nuova strategia o nuovo strumento**: passa solo se ha
  - almeno 30 trade;
  - PF ≥ 1,2;
  - PF > 1 in entrambe le metà del periodo (per le giornaliere: sviluppo 70% e verifica 30%);
  - PF > 1,1 con costi doppi.
- **Variante di una strategia del bot** (filtro più largo, orario diverso...): passa solo se
  - dà più trade dell'attuale;
  - il totale in R non è peggiore;
  - i trade aggiunti guadagnano in media;
  - regge in entrambe le metà e con costi doppi.
- Varianti da provare: poche (al massimo 3–4) e decise prima. Provarne tante e tenere la
  migliore è sovra-adattamento.

## 2. Il backtest

1. Lavora sull'ultimo `main`. Script di prova in una cartella temporanea (scratchpad),
   **mai nel repository**; importano le funzioni del repository invece di ricopiarle:
   - regole d'ingresso e indicatori: `strategies.py` (`regola_*`, `indicatori_*`);
   - uscite (stop prima del target, ordine limite, costo in R): `esiti.py`;
   - costi, orari, pause tra segnali: `strategie_config.py` (`COSTI`, `SPREAD`,
     `FINANZIAMENTO_ANNUO`, orari dell'oro e `*_ET`);
   - le funzioni esistenti di `backtest.py` (`backtest_orb_sp500`, `backtest_vwap_reversal_oro`,
     `backtest_nuovi_strumenti`, `_metriche_trades`...) quando bastano parametri diversi.
2. Dati: Yahoo dà 60 giorni a 15 minuti e anni in giornaliero. Dillo: sulle intraday il
   giudizio è su pochi trade e cambia ogni settimana.
3. Costi doppi: `COSTI_X=2` o costo moltiplicato nello script.
4. Per uno strumento nuovo misura quanti segnali arrivano lo stesso giorno e nella stessa
   direzione di una strategia già nel bot (es. ORB Nasdaq contro ORB S&P500: 89% al
   16/12/2026). Se coincidono quasi sempre, aggiunge poco anche se passa.
5. Controlla in `docs/BACKTEST.md` se la prova è già stata fatta e confronta.

## 3. Rispondi

- Tabella: trade, PF, R medio a trade, prima e seconda metà, costi doppi.
- Esito per criterio (✅/❌) e **PASSA / NON PASSA**.
- Raccomandazione:
  - non passa: proponi la riga per `docs/BACKTEST.md` (cosa, periodo, numeri, "scartato al
    GG/MM") ed eventualmente quando ripeterla;
  - passa con campione piccolo: proponi la **modalità solo registro** (la strategia gira
    senza mandare segnali e finisce nel resoconto del sabato) prima di accenderla;
  - passa bene: proponi i passi per aggiungerla al bot (README, "Aggiungere una strategia").
- Chiedi cosa fare. Modifiche al bot, a `docs/BACKTEST.md` o alle variabili su Railway
  (`STRATEGIE_SPENTE`, `STRATEGIE_OMBRA`) solo con un sì esplicito, con una PR su un ramo
  `claude/...`; il merge lo fa l'utente.
