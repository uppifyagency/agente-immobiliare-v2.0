# Configurazione guidata

<img src="../img/configura.svg" alt="Il terminale della configurazione guidata: domande, prove voce per voce, tabella finale" width="720">

Un comando nel terminale fa le domande, prova ogni voce e scrive `agenzia.toml`. Le domande le fa a una persona
dell'agenzia. In Claude Code la skill `configura` spiega cosa preparare e accompagna la persona.

```sh
cd plugin
python3 -m motore.configura
```

Su Windows: `py -m motore.configura`.

## Cosa chiedere in Claude Code

- «Configura l'agente.»
- «Ho un PIT nuovo di Delera.»
- «Aggiungi idealista ai portali degli annunci.»
- «Cambia l'ufficio tavolare.»
- «Aggiungi Luca al bot Telegram.»
- «Aggiungi una cartella all'archivio.»
- «Aggiungi la casella di posta dell'ufficio.»
- «È tutto pronto?» (la skill `benvenuto`)

## Cosa prova

| Voce | Prova | Se non va |
|---|---|---|
| Cartelle di lavoro e consegne | crea e scrive un file di prova | chiede un'altra cartella |
| Delera | legge la location con il PIT | richiede il PIT, 3 tentativi, poi si ferma |
| Mappa del CRM | legge utenti, pipeline, calendari, campi | la scrive in `delera-mappa.json` |
| Oggetto Immobile | campi degli annunci e collegamenti | chiede se crearli, solo la struttura |
| Ponte con Chrome | installa il ponte e lo interroga | dice cosa fare in `chrome://extensions` |
| Tavolare | token salvato e valido | dice chi deve fare il login SPID |
| Bot Telegram | Telegram riconosce il token | richiede il token, 3 tentativi, poi si ferma |
| Bot: regole e guardia | cartella del bot ed elenco degli ammessi | dice cosa aggiornare |
| Bot: programmi | Claude Code, Bun, plugin Telegram | installa il plugin, dice come installare il resto |
| Bot: avvio automatico | LaunchAgent su macOS, attività pianificata su Windows | lo installa se rispondi sì |
| Bot: login di Claude | login normale di claude.ai | dice di rifare `claude auth login` |
| Archivio: cartelle | le cartelle esistono | chiede un altro percorso |
| Archivio: calendari | scarica e legge ogni calendario | richiede l'indirizzo, 3 tentativi, poi lo lascia fuori |
| Archivio: posta | entra in ogni casella ed elenca le cartelle; `--controlla` guarda solo se la password c'è e non è stata rifiutata | richiede la password, 3 tentativi, poi lascia fuori la casella |
| Archivio: OCR | il motore del sistema c'è | dice cosa installare |
| Archivio: indice | esito dell'ultimo aggiornamento | riporta gli errori |
| Archivio: aggiornamento automatico | LaunchAgent su macOS, attività pianificata su Windows | lo installa se rispondi sì |

Alla fine stampa una tabella: voce, esito, dettaglio, cosa fare.

## I segreti

Il PIT di Delera, il token del bot, gli indirizzi segreti dei calendari e le password delle caselle si scrivono senza che compaiano sullo schermo. La configurazione li salva cifrati
per l'utente del computer: Portachiavi su macOS, DPAPI su Windows. Se accetti l'avvio automatico del bot su Windows, del PIT e del token Telegram salva anche
[una copia per il bot](../sicurezza.md#le-copie-per-il-bot-su-windows). Non li scrive in `agenzia.toml`. Vedi
[Sicurezza e dati](../sicurezza.md).

## Rilanciarla

La configurazione si può rilanciare quante volte serve. Ogni domanda propone il valore di prima: **Invio** lo tiene.

Quando la rilanci:

- tiene il PIT, il token, gli indirizzi dei calendari e le password delle caselle che funzionano;
- non ricrea l'oggetto Immobile;
- non riscrive il ponte e i file del bot uguali;
- non reinstalla plugin e avvio automatico già a posto.

Per cambiare una voce sola, rilanciala e premi Invio su tutte le altre. Per controllare senza cambiare nulla:

```sh
python3 -m motore.configura --controlla
```

## Stato

Riga 5 di [FUNZIONI.md](../../FUNZIONI.md), parziale. Dal vivo su Windows è provato solo il controllo dell'installazione. La
configurazione guidata è provata solo su Mac: test su schema, errori, scrittura e rilancio, e una prova dal vivo con una location di prova.
