---
name: entro-ora
description: Dice all'utente se può ancora entrare su un segnale del bot Telegram segnali_trading ricevuto in ritardo o che sta per aprire su Revolut - se stop o target sono già stati toccati, se il prezzo ha già fatto troppa strada, il rapporto rischio/guadagno entrando ora, stop e target in distanza e percentuale da inserire su Revolut e la quantità per rischiare una cifra fissa. Usala quando l'utente incolla un messaggio di segnale, chiede "posso ancora entrare?", "è ancora valido?", "entro adesso?", "che quantità apro?", "dove metto lo stop?", o dice che ha visto il segnale tardi, anche se non nomina la skill.
---

# Posso ancora entrare su questo segnale?

L'utente fa trading in CFD su Revolut con i segnali del suo bot. Scrive in italiano e non è
uno sviluppatore: rispondi in italiano, in modo breve e pratico. La decisione resta sua:
dai l'esito delle regole, non consigli di investimento.

## 1. Raccogli i dati del segnale

Dal messaggio incollato (o chiedili se mancano):
- **strategia**: chiave di `strategie_config.STRATEGIE` (es. "ORB S&P500" → `orb_sp500`,
  "London Sweep Oro" → `london_sweep`, "VWAP Reversal Oro" → `vwap_gold`,
  "Kumo Nasdaq" → `kumo_nasdaq`, "Kumo Oro 4H" → `kumo_gold_4h`);
- **direzione** (🟢 LONG / 🔴 SHORT nel titolo);
- **entry, stop, target**: righe ▶️ ENTRA, 🛑 STOP, ✅ TARGET. Per l'**oro** il messaggio
  non dà i livelli ma solo le distanze dall'ingresso (es. `-7.10 (0.19%) dall'ingresso`):
  usa ENTRY `auto` e `--distanze` con le due distanze con il segno;
- **ora del messaggio**: in fondo, nella riga in corsivo (es. `· 18/12 09:27`), ora italiana;
- facoltativi: il **prezzo che vede su Revolut** (per l'oro non serve: Revolut usa lo spot,
  il bot il future di Yahoo, si ragiona in distanze) e la **cifra da rischiare** in dollari,
  se vuole la quantità. Non salvare la cifra nel repository (è pubblico).

Il Ritracciamento (giornaliero) non va verificato così: segue i messaggi serali
MANTIENI / ESCI / STOP.

## 2. Lancia lo script

Dalla cartella del repository (Yahoo dev'essere raggiungibile):

```bash
python3 .claude/skills/entro-ora/scripts/entro_ora.py STRATEGIA DIREZIONE ENTRY STOP TARGET \
    --inviato "AAAA-MM-GG HH:MM" [--prezzo P] [--rischio 60]
```

Oro, con le distanze del messaggio:

```bash
python3 .claude/skills/entro-ora/scripts/entro_ora.py london_sweep LONG auto -7.10 +17.75 \
    --distanze --inviato "2026-12-18 09:27" [--rischio 60]
```

ENTRY `auto` è la chiusura della candela del segnale, che è l'ingresso che usa il bot.

Lo script rigioca la posizione teorica con le **stesse regole del registro del bot**
(`registro._valuta_uno`: stop prima del target nella stessa candela, ordine limite del VWAP
valido 60 minuti, chiusura forzata 21:45 per l'oro e 15:45 di New York per gli USA, 14
giorni per il Kumo), guarda anche la candela non ancora chiusa e applica tre soglie:
- oltre **metà strada** verso il target: meglio non entrare;
- rapporto guadagno/rischio entrando ora **sotto 1**: meglio non entrare;
- meno di **30 minuti** alla chiusura forzata: meglio non entrare.

## 3. Rispondi

Parti dall'esito, in grassetto:
- **Non entrare**: il segnale è concluso (stop, target, ordine non eseguito, chiusura) o la
  candela in corso ha già toccato un livello. Di' quando.
- **Meglio non entrare**: valido ma non conviene più, con il motivo.
- **Solo ordine limite** (VWAP Oro non ancora eseguito): inserisci il limite al prezzo
  d'ingresso, con stop e target del segnale, entro l'ora indicata.
- **Puoi entrare**: stop e target del segnale, con distanza e **percentuale dal prezzo
  attuale** da inserire su Revolut in "Distance" (per l'oro solo distanze e percentuali),
  il rapporto guadagno/rischio di adesso e, se c'è la cifra, la **quantità**.

Sulla quantità ricorda che vale se 1 unità del CFD vale 1 $ per punto: prima di confermare
deve controllare **Amount** nella schermata dello stop, che deve mostrare circa la cifra
scelta. Se lo stop che userebbe è diverso da quello del segnale, il risultato in R cambia.

Limiti da dire quando contano: i dati Yahoo hanno qualche minuto di ritardo (10 per l'oro);
per l'oro e l'argento il bot usa il future, Revolut lo spot.
