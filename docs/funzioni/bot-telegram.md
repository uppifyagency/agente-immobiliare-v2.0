# Bot Telegram con conferma

<img src="../img/bot.svg" alt="Chat con il bot: una nota parte subito; per eliminare il bot chiede la spunta" width="720">

Il bot è una sessione di Claude Code sul computer dell'agenzia, collegata a un bot Telegram dell'agenzia. Le persone
ammesse gli scrivono dal telefono e lui lavora con lo stesso plugin, le stesse skill e lo stesso Chrome.

## Cosa chiedere

Le stesse cose che chiedi in Claude Code:

- «Scrivi una nota sulla scheda di Livia Esempio: preferisce essere chiamata dopo le 18.»
- «Cosa ho in agenda domani?»
- «Cerca un monolocale in affitto a Imola sotto i 550 euro.»
- «Mandami il foglio dei pignoramenti.»
- «Avvisa Livia Esempio che la visita è confermata per giovedì.»
- «Preparami il messaggio WhatsApp per Livia Esempio con l'indirizzo della visita.»

I file che il bot prepara vanno nella cartella `consegne` del bot. Da lì li manda come allegato o li carica su Drive.

## Cosa parte, cosa chiede, cosa nega

| Tipo di azione | Esempi | Cosa fa il bot |
|---|---|---|
| Normale | cercare, leggere e scrivere nel CRM, note, appuntamenti, file in `consegne` | parte subito |
| Eliminare | contatti, opportunità, file su Drive, mail, eventi, chiamate `DELETE` | chiede la spunta ✅ alle persone ammesse |
| Scrivere a una persona fuori dall'agenzia | SMS, WhatsApp e mail da Delera, mail dal connettore, inviti a un evento, condivisione di un file | chiede la spunta ✅, con destinatario e testo |
| Scrivere dentro l'agenzia | mail e inviti solo a indirizzi di `interni` e delle `[[caselle]]` | parte subito |
| Invio che sul telefono non si vedrebbe | bozze, inoltri, risposte senza il destinatario scritto, «rispondi a tutti», canali indicati con un codice, testi troppo lunghi, invii scritti in un comando, lotti con messaggi, automazioni, fatture | negato, con la strada giusta da seguire |
| Pericolosa | cancellare file, spegnere, chiudere programmi, `git push`, leggere il token, cambiare regole e impostazioni | negata dalla guardia |

Nell'[archivio](archivio.md#dal-bot-telegram) il bot cerca solo nelle fonti di `[archivio] bot`: di base in nessuna.

La guardia è `plugin/bot/guardia.py`. Claude Code la lancia prima di ogni comando del bot. Le cose negate le fa la
persona `responsabile` di `[telegram]`, dal computer.

## Scrivere a un cliente

Il bot non scrive ai clienti di sua iniziativa. Se glielo chiedi, cerca il contatto in Delera e usa lo strumento
`invia_messaggio`. Sul telefono delle persone ammesse arriva una richiesta: premi **See more** per leggere nome, recapito,
canale e testo, poi **Allow** o **Deny**. I due tasti ci sono anche prima di aprire i dettagli: leggi, poi scegli.

Prima di mandare, lo strumento rilegge la scheda in Delera. Se il nome o il recapito che hai letto non sono i suoi, non
parte niente. Un messaggio va a una persona sola.

Le mail passano dal connettore di posta. Quelle solo per indirizzi dell'agenzia partono subito: gli indirizzi sono in
[`interni`](../agenzia-toml.md#telegram) e nelle `[[caselle]]`. Basta un destinatario esterno e il bot chiede.

Di un file condiviso e di un evento già in calendario la richiesta mostra a chi vanno e il codice, non il contenuto: fatti dire
in chat di che cosa si tratta prima di premere **Allow**.

**Su Windows** il bot parte senza desktop, quindi usa una copia del PIT di Delera fatta per lui. Se la copia manca o è di un PIT
precedente, il bot lo dice e non manda niente: rifai l'[aggiornamento Windows](#aggiornamento-windows). Chi può leggere la copia è
scritto in [Sicurezza](../sicurezza.md#le-copie-per-il-bot-su-windows).

La richiesta arriva a tutte le persone ammesse e vale la prima risposta. È il comportamento del plugin Telegram ufficiale,
che il core usa senza modifiche.

## Link WhatsApp

Se chiedi un messaggio WhatsApp da mandare tu, il bot risponde con il testo e un link. Il link apre la chat della persona
con il testo già scritto: rileggi e premi invia dal tuo telefono. Il bot non sa se l'hai mandato e non lo dice.

Un numero senza prefisso vale solo se è un cellulare italiano. Se il numero è dubbio, il bot chiede quello giusto.

## Prepararlo

Serve:

1. Un bot Telegram: in Telegram scrivi a @BotFather, poi `/newbot`, poi scegli nome e username. Tieni il token.
2. Il numero Telegram di ogni persona ammessa: ognuno scrive a @userinfobot e legge la voce `Id`.
3. Sul computer: Claude Code 2.1.295 o più recente, con il login normale (`claude auth login`, non `claude setup-token`) e
   [Bun](https://bun.sh).

Poi rilancia la [configurazione guidata](configurazione.md) e rispondi sì alla domanda sul bot. La configurazione:

- prova il token con Telegram e lo salva cifrato, mai in `agenzia.toml` e mai in un file `.env`;
- scrive l'elenco delle persone ammesse, solo messaggi privati, niente gruppi;
- prepara la cartella del bot con regole, guardia, impostazioni e `consegne`;
- installa il plugin Telegram solo per la cartella del bot;
- fa la prima accensione nel terminale e installa l'avvio automatico.

Alla prima accensione Claude Code chiede «Ti fidi di questa cartella?». Rispondi sì, scrivi al bot da Telegram e,
quando risponde, chiudi con `/exit`.

## Avvio automatico

Prima di accendersi il bot controlla che Claude abbia il login. Se manca non parte, altrimenti leggerebbe i messaggi senza
poter rispondere. Scrive su Telegram alle persone di [`avvisi`](../agenzia-toml.md#telegram), una volta al giorno finché il
login manca. Rifai il login sul computer del bot con `claude auth login`: il bot riparte da solo entro cinque minuti e
avvisa. A bot acceso il controllo si ripete ogni dieci minuti: se Claude scopre solo allora che il login non vale più, i messaggi
arrivati nel frattempo possono restare senza risposta e vanno rimandati. Telegram tiene i messaggi in attesa al massimo 24 ore.

- macOS: il LaunchAgent `it.uppify.agente-immobiliare.bot` parte all'accesso e riparte quando la sessione si chiude.
- Windows, dalla 0.5.1. L'attività `AgenteImmobiliare-BotTelegram` parte all'accensione con l'account
  dell'installatore in modalità S4U, anche senza desktop o collegamento SSH. Il terminale virtuale
  controlla ogni 30 secondi che il processo Telegram appartenga alla sessione avviata. Dopo quattro
  assenze consecutive termina la sessione. Windows ritenta fino a tre volte a distanza di un minuto
  e ripete l'avvio ogni cinque minuti, ignorando i doppioni. Il controllo riguarda il processo,
  non la ricezione di messaggi. Chrome e SPID richiedono ancora un desktop.

### Aggiornamento Windows

Dalla radice del progetto esegui `py -m pip install -e .` per installare pywinpty e psutil.
Ferma il bot precedente e disabilita eventuali attività personalizzate per lo stesso canale.
Da `plugin/` rilancia `py -m motore.configura` con l'account del bot e i permessi per registrare
un'attività al boot. Accetta l'avvio automatico dopo aver letto [chi può leggere le copie](../sicurezza.md#le-copie-per-il-bot-su-windows).
La configurazione sostituisce l'attività del core con lo stesso nome. Aggiornare solo i file
lascia il vecchio trigger al login.

**Se il bot c'era già**, fai questi passi una volta, altrimenti dopo un riavvio del PC può non arrivare a Delera:

1. Rilancia `py -m motore.configura` da PowerShell aperto come amministratore, con l'account del bot.
2. Premi **Invio** su tutto e rispondi sì all'avvio automatico.
3. Riavvia il bot con il comando in fondo a questa sezione.

Nella tabella finale la voce «Bot: accesso a Delera» deve dire «pronta». Se cambi il PIT nella configurazione, la copia si rifà da
sola. Se cambi il token Telegram, rispondi di nuovo sì all'avvio automatico e riavvia il bot.

Controlla `Get-ScheduledTask AgenteImmobiliare-BotTelegram`, `Get-ScheduledTaskInfo AgenteImmobiliare-BotTelegram`
e `avvii.log` nella cartella del bot. Per rimuovere l'avvio e le copie dei segreti rispondi no
al bot nella configurazione guidata, oppure dalla cartella `plugin/` esegui `py -c "from motore.bot import togli_avvio; togli_avvio()"`.

Per riavviarlo su macOS:

```sh
launchctl kickstart -k gui/$(id -u)/it.uppify.agente-immobiliare.bot
```

Su Windows, in PowerShell: `Stop-ScheduledTask AgenteImmobiliare-BotTelegram; Start-ScheduledTask AgenteImmobiliare-BotTelegram`.
Senza il primo comando un bot già acceso resta com'è.

> [!WARNING]
> Non lanciare `claude` dalla cartella del bot, nemmeno `claude mcp list`. Accende un secondo bot sullo stesso token.

## Stato

Riga 8 di [FUNZIONI.md](../../FUNZIONI.md). La conferma ✅ dal telefono per eliminare è provata dal vivo
su Windows. Nel core: i casi della guardia, il divieto e la conferma dentro Claude Code vero con un canale finto, l'invio su
un Delera finto, i file generati, il controllo del login e il LaunchAgent su Mac. Non provati nel core: un messaggio vero da
Telegram, un messaggio vero a un cliente e la sessione del bot sotto launchd. Su Windows è provato che l'attività parte dopo un
riavvio e legge un Delera finto senza che nessuno entri, in un contenitore; non la sessione di Claude lanciata da lì.
