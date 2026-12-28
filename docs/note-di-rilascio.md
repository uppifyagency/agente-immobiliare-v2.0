# Note di rilascio

## Dopo la 0.6.0

**Su Windows il bot Telegram arriva a Delera anche dopo un riavvio, senza che nessuno entri nel PC.** Prima poteva rispondere che il
token di Delera non si legge. Se hai già il bot su Windows, rilancia una volta la configurazione guidata e rispondi sì all'avvio
automatico: [i passi](funzioni/bot-telegram.md#aggiornamento-windows). La configurazione salva sul PC una copia del PIT per il bot:
[chi può leggerla](sicurezza.md#le-copie-per-il-bot-su-windows).

L'avvio automatico si installa anche se lanci la configurazione da PowerShell 7: prima si fermava. Rispondere no al bot nella
configurazione ora toglie anche l'avvio automatico, su Windows e su Mac.

## 0.6.0

### Cosa c'è di nuovo

**L'agente cerca nei documenti dell'agenzia.** Scegli le cartelle e chiedi, per esempio, «In quali documenti si parla di
servitù di passaggio?». Legge PDF, scansioni, foto, Word, Excel, PowerPoint e file firmati. Le scansioni le legge il computer
stesso, senza servizi esterni. La risposta porta il percorso del file, la data e la frase trovata.
[Archivio](funzioni/archivio.md)

**Cerca nei calendari.** Basta l'indirizzo segreto iCal di ogni calendario. «Che visite avevamo la prima settimana di marzo?»

**Cerca nella posta, allegati compresi.** Funziona con le caselle che hanno IMAP e una password, Gmail compreso con una password
per le app. La posta si legge e basta: nella casella non cambia nulla e non parte nessuna mail. [Posta](funzioni/posta.md)

Archivio, calendari e posta sono **facoltativi e spenti**: si accendono con la configurazione guidata, uno alla volta. Il bot
Telegram non ci cerca finché non lo decidi tu.

**L'installazione su Mac è stata corretta.** Seguendo la guida di prima su un Mac nuovo, la ricerca non partiva. Ora la guida
dice quale Python usare e da quale cartella aprire Claude Code, e i messaggi riportano comandi che su Mac esistono. Anche la
configurazione del bot Telegram poteva fermarsi su un Mac nuovo dicendo che il token non andava bene: è corretta.

**Il bot Telegram chiede prima di scrivere a un cliente.** Sul telefono arrivano nome, recapito e testo, e il messaggio parte
solo con la spunta. Se preferisci scrivere tu, prepara un link WhatsApp con il testo pronto. Le mail interne partono subito se
scrivi gli indirizzi dell'agenzia in `interni`. Automazioni, fatture e lotti di messaggi non partono più dal bot: si mandano da
Delera. [Bot Telegram](funzioni/bot-telegram.md#scrivere-a-un-cliente)

**Se Claude perde il login, il bot si ferma e avvisa** su Telegram. Rifatto il login, riparte da solo.

### Come aggiornare dalla 0.5.1

Segui [Aggiornare](installazione.md#aggiornare). La tua configurazione resta com'è.

- Se usi il bot Telegram, aggiorna Claude Code almeno alla 2.1.295 (`claude update`), rilancia la configurazione guidata, premi **Invio** su tutto e riavvia il bot. Senza il bot non serve.
- Su Mac fai una volta il punto 6 del [passo 1](installazione.md#1-installa-i-programmi).
- Da ora apri Claude Code dalla cartella `agente-immobiliare-v2.0` con `claude --plugin-dir plugin`, non più da `plugin/`.
- Se vuoi l'archivio, rilancia la configurazione guidata e rispondi sì. Premi **Invio** su tutto il resto.

### Prima di accendere l'archivio

- Il testo di documenti e posta resta **in chiaro** sul computer: tieni acceso FileVault o BitLocker.
- Quello che l'agente trova lo legge Claude, come il resto della conversazione.
- Il primo aggiornamento può durare ore, se ci sono molte scansioni o molta posta. Intanto si può già cercare.

### Cosa non si può fare

- Microsoft 365, Outlook.com e Hotmail: le caselle non si possono collegare.
- Vecchi file `.doc` e `.xls`: si trovano per nome, non per contenuto.
- La posta cifrata non si legge.
- Dall'archivio non si risponde alle mail, non si spostano e non si cancellano.

### Cosa non è ancora provato

- **Windows**: archivio, calendari e posta sono provati con i test automatici, OCR compreso. La configurazione guidata
  dal vivo e l'installazione seguendo la guida sono provate solo su Mac.
- **L'aggiornamento a orario**: su Mac è provato che il sistema lancia l'aggiornamento, non che lo faccia all'ora scelta. Su Windows
  non è provato nessuno dei due.
- **Il bot che scrive a un cliente**: la conferma e l'invio sono provati su Mac con un canale e un Delera finti, mai con un messaggio
  vero.
- **Il bot che si ferma senza login**: è provato con un login simulato, non con uno davvero scaduto.
- **La finestra per scrivere la password di una casella**: non è provata con una persona che scrive, né su Windows né su Mac.
- **Servizi veri**: calendari e caselle sono provati con server di prova sullo stesso computer, non con Google o un altro fornitore.
- **Istruzioni ostili in mail e documenti**: Claude Opus 5.6 non le ha seguite in 24 prove su 24, con 8 testi inventati. È una prova,
  non una garanzia: le domande chiedevano solo di leggere, e un testo diverso o un altro modello possono dare un altro esito. Se l'agente propone un'azione dopo aver letto una
  mail, controllala.
- **Un Mac appena acceso**: l'installazione è provata da zero in una cartella utente nuova, su un Mac che aveva già Git, Python, Chrome
  e Claude Code.

Il dettaglio di ogni prova è in [FUNZIONI.md](../FUNZIONI.md).
