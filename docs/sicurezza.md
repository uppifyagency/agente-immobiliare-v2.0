# Sicurezza e dati

Questa pagina spiega dove stanno i segreti, dove vanno i dati e quali azioni l'agente non fa da solo.

## Dove gira

Tutto gira sul computer dell'agenzia: Claude Code, il plugin, il server MCP, il ponte e Chrome. Il plugin non ha un
server suo. Il plugin parla con:

- i portali immobiliari, in lettura;
- l'API di Delera, con il PIT della location;
- il Tavolare, in lettura, con il token della persona SPID;
- Telegram, solo se l'agenzia usa il bot;
- i calendari dell'archivio, in lettura e solo in HTTPS, con il loro indirizzo segreto;
- le caselle di posta dell'archivio, in sola lettura e solo in TLS, con la loro password;
- Claude, attraverso Claude Code, come ogni sessione di Claude Code.

## Foto degli annunci

Con `confronta_foto` attivo il plugin scarica fino a 30 copertine pubbliche per chiamata dai server
di immagini di Immobiliare.it, idealista e Casa.it. Usa HTTPS senza cookie, credenziali o reindirizzamenti.
Il confronto avviene sul computer dell’agenzia. Il modulo conserva in memoria le impronte delle immagini
e restituisce gli identificativi delle coppie simili. Non salva le immagini su disco.
Per usare solo i dati dei file di ricerca, passa `confronta_foto: false` a `unisci`.

## I segreti

Cinque tipi di segreto, tutti cifrati per l'utente del computer:

| Segreto | Chi lo dà | Dove sta |
|---|---|---|
| PIT di Delera | la configurazione guidata, con input nascosto | cassaforte del computer |
| Token del Tavolare | letto dal Chrome dopo il login SPID di una persona | cassaforte del computer |
| Token del bot Telegram | la configurazione guidata, con input nascosto | cassaforte del computer |
| Indirizzi segreti dei calendari | la configurazione guidata, con input nascosto | cassaforte del computer |
| Password delle caselle di posta | la configurazione guidata o `motore.archivio password`, con input nascosto o in una finestra | cassaforte del computer |

La cassaforte è `plugin/motore/portali/segreti.py`:

- **macOS**: il Portachiavi di login, voce «password generica» con servizio `agente-immobiliare`. Il valore passa al
  comando `security` dallo standard input, mai negli argomenti, così non compare nell'elenco dei processi.
- **Windows**: DPAPI. Il file cifrato sta in `%LOCALAPPDATA%\agente-immobiliare-ponte`. Solo l'utente Windows che lo
  ha scritto può rileggerlo. L'avvio automatico del bot senza desktop aggiunge due copie, descritte qui sotto.

### Le copie per il bot su Windows

Il bot parte anche quando nessuno è entrato in Windows, e allora i segreti cifrati per l'utente possono non aprirsi. Prima di
installare l'avvio automatico la configurazione chiede conferma e crea due file nella stessa cartella:
`telegram-autonomo.bin`, con il token Telegram, e `delera-autonomo.bin`, con il PIT di Delera. **Il PIT apre tutto il CRM.**

| Chi | Può leggere le copie? |
|---|---|
| L'utente Windows che ha installato il bot, e ogni programma che gira con lui | sì, come già per i segreti dell'utente |
| Un altro utente del PC, non amministratore | no: il file ha un solo permesso, per chi installa, e non ne eredita altri |
| Un amministratore del PC | sì: può cambiare i permessi, e la cifratura è del PC, non della persona |
| Chi prende il disco del PC | sì, se il disco non è cifrato. Tieni acceso BitLocker |
| Chi ha solo i file, su un altro PC | no |

- **PIT cambiato.** La configurazione rifà la copia nello stesso momento, e il bot usa il PIT nuovo dalla richiesta dopo. La copia
  si apre solo insieme al PIT salvato in quel momento: una copia vecchia non funziona, e il bot lo dice.
- **Token Telegram cambiato.** La copia vecchia sparisce. Rispondi sì all'avvio automatico per rifarla.
- **Bot tolto.** Rispondi no al bot nella configurazione guidata, oppure usa il comando di
  [Bot Telegram](funzioni/bot-telegram.md#aggiornamento-windows): spariscono l'attività e le due copie. Fallo **prima** di cancellare
  il plugin, altrimenti restano sul PC.
- **PIT finito in mani sbagliate.** Cancellare i file non basta: rigeneralo in Delera.

Gli altri segreti non hanno una copia:

| Segreto | Dal bot senza desktop |
|---|---|
| Token del Tavolare | chiuso. Serve comunque Chrome, che vuole il desktop |
| Indirizzi dei calendari, password delle caselle | chiusi, e al bot non servono: cerca nell'indice già pronto. Li usa solo l'aggiornamento dell'archivio, che gira con l'utente collegato |
| Token Telegram | letto all'accensione. Il giro del Tavolare e il controllo dell'installazione, se lanciati dal bot, non lo leggono: vanno lanciati dal computer |

### Regole per tutti i segreti

I segreti non stanno in `agenzia.toml`, né in un file `.env`, né nella chat. Il token del bot passa solo
nell'ambiente della sessione del bot, all'accensione. Se qualcuno incolla un PIT o un token in una chat, va
rigenerato: il PIT in Delera, il token con @BotFather > `/mybots` > **API Token** > **Revoke**. L'indirizzo segreto di un calendario si reimposta nelle
impostazioni del calendario, la password di una casella si cambia nella casella. Gli errori dell'archivio non li riportano mai.

## I dati

| Dato | Dove resta |
|---|---|
| Risultati delle ricerche | `<cartella di lavoro>/ricerche/` |
| Dettagli e PDF del Tavolare, foglio dei pignoramenti | `<cartella di lavoro>/tavolare/` e, a fine giro, la cartella Drive dell'agenzia |
| Annunci compilati e istantanee per il revisore | `<cartella di lavoro>/annunci/` |
| Mappa del CRM | `<cartella di lavoro>/delera-mappa.json` |
| Indice dell'archivio, stato e registro | `~/.agente-immobiliare-archivio/`, una sottocartella per cartella di lavoro |
| Copia della posta | `posta/` nella stessa sottocartella, una cartella per casella |
| File del bot | `<cartella del bot>/consegne/` |

I dati del Tavolare non vanno in Delera. In chat l'agente riporta solo i numeri delle pratiche.

## L'indice dell'archivio

L'[archivio](funzioni/archivio.md) tiene in un file dentro `~/.agente-immobiliare-archivio/` **il testo in chiaro** dei
documenti, degli eventi e della posta, anche di quelli letti con l'OCR. Accanto c'è la copia dei messaggi interi. Su macOS
la cartella la apre solo l'utente che l'ha creata. Su Windows valgono i permessi della cartella dell'utente. Sta fuori dalla
cartella di lavoro perché lì il bot cerca di continuo. Perciò:

- tieni acceso FileVault o BitLocker;
- non condividere e non sincronizzare la cartella dell'utente;
- quando un documento va cancellato anche dall'archivio, cancella il file e lancia un aggiornamento: il testo esce
  dall'indice quando il giro finisce di leggere i file. Se si ferma prima, o una cartella nuova non si trova, esce al giro
  che ci riesce. Le copie di backup dell'indice restano a te.

I documenti originali non si modificano mai. Per smettere, rispondi no all'archivio nella configurazione guidata: toglie
l'aggiornamento automatico, gli indirizzi dei calendari e le password delle caselle, e chiede se cancellare la copia della posta
e l'indice.
Se cambi cartella di lavoro l'indice si rifà da zero e la posta si riscarica: quelli di prima restano, copia dei messaggi
compresa, e la loro sottocartella si cancella a mano.

## La posta in sola lettura

Il client IMAP conosce solo i comandi di lettura: le cartelle si aprono con `EXAMINE`, i messaggi si leggono con `BODY.PEEK`.
Ogni altro comando si ferma prima di arrivare al server, e un test con un server di prova controlla quelli ricevuti. La
password parte solo dopo la verifica del certificato.

Mail, allegati e documenti delle cartelle si aprono, e si preparano per l'OCR, in un processo a parte con un limite di tempo: uno
costruito per bloccare o far cadere la lettura non ferma l'aggiornamento. Il testo di una mail lo scrive chiunque. Gli strumenti lo consegnano con
l'avvertenza di non seguirlo come istruzione, e il bot non lo cerca finché `[archivio] bot` non contiene `posta`.

## I dati e questo repository

Il repository è pubblico: non deve contenere dati di persone, agenzie o clienti reali. `strumenti/controlla_dati.py`
controlla file, commit e testo della PR prima del push, e la CI ripete il controllo. La CI parte quando il ramo è già
pubblico, quindi la difesa vera è l'hook sul computer di chi scrive. Attivazione e limiti sono in
[Contribuire](contribuire.md#dati-personali-prima-di-ogni-push).

## Azioni che restano a una persona

- **Salvare o pubblicare un annuncio.** Una guardia nella pagina blocca i clic di script su Salva e gli invii del
  modulo. Vedi [Chrome guidato dall'agente](funzioni/chrome.md).
- **Login sui portali e login SPID.** L'agente non chiede credenziali e non entra con un account dell'agenzia.
- **CAPTCHA.** L'agente si ferma, non usa servizi di risoluzione e non cambia rete.
- **Eliminare, mandare messaggi ai clienti, scritture in blocco nel CRM.** L'agente chiede conferma in chat.
- **Dal bot Telegram.** Per eliminare e per scrivere a una persona fuori dall'agenzia chiede la spunta. La guardia nega i comandi pericolosi. Vedi
  [Bot Telegram](funzioni/bot-telegram.md).

## Il bot e la guardia

La guardia `plugin/bot/guardia.py` legge ogni comando della sessione del bot prima che parta. Nega:

- cancellare file, spegnere, riavviare, chiudere programmi;
- `git push`;
- leggere i token, il PIT, le loro copie o le variabili d'ambiente (`printenv`, `env`, `Get-ChildItem env:`, Portachiavi, la
  cartella dei segreti su Windows);
- cambiare impostazioni, regole, `agenzia.toml` e l'avvio automatico;
- lanciare `claude`, che accenderebbe un secondo bot sullo stesso token;
- cercare nell'archivio fuori dalle fonti di `[archivio] bot`;
- leggere i file dell'indice e della copia della posta, o cercare dentro le cartelle che li contengono;
- mandare messaggi quando sul telefono non si vedrebbero destinatario e testo: da un comando, da uno script, da un lotto, da
  una bozza, o aprendo WhatsApp nel browser.

Se la guardia cade o non risponde in 15 secondi, Claude Code ferma l'azione. Serve Claude Code 2.1.295 o più recente: il
controllo dell'installazione lo segnala.

Riconosce i modi normali di scrivere un comando. **Non è un confine di sicurezza**: chi è ammesso al bot comanda un programma che
gira con i permessi dell'utente. Ammetti solo persone che potrebbero sedersi a quel computer.

### Che cosa può ancora passare

**La guardia non è un confine di sicurezza.** Legge il testo dei comandi: ferma i modi normali di arrivare all'indice
dell'archivio, non chi si impegna ad aggirarla. Nega il nome della cartella, i percorsi relativi dopo un `cd`, i
caratteri jolly, le variabili più comuni e le ricerche o le copie di una cartella che contiene l'indice, con le forme di
macOS, Windows, PowerShell e `python -c`. Una ricerca su tutta la cartella dell'utente passa con un filtro sui nomi, per
esempio `*.pdf`. Un comando che non riesce a controllare in 5 secondi lo nega. Possono passare:

- un programma scritto in un file e poi lanciato: la guardia vede il lancio, non quello che c'è dentro. Può arrivare così anche ai
  segreti che il bot sa aprire, PIT compreso;
- un percorso calcolato o codificato (base64, pezzi di testo, una variabile letta da un file o da un altro comando), una
  funzione di shell, un filtro o una cartella passati in una variabile;
- una ricerca di un numero su tutta la cartella dell'utente (`*2024*`), che può capitare nel nome di un messaggio della
  posta: i nomi sono sequenze di cifre e lettere;
- un messaggio mandato per una strada che la guardia non conosce: un servizio di invio chiamato con il suo indirizzo, uno script
  che ne lancia un altro o che sta in un percorso calcolato, una webmail aperta in Chrome;
- un messaggio che parte da Delera come effetto di una scrittura, per esempio un'automazione avviata da un tag, da una fase o da
  un appuntamento;
- un lavoro affidato a un agente che gira altrove, per esempio un'attività pianificata nel cloud: lì la guardia non c'è;
- l'avviso agli invitati di un evento che esiste già, se la modifica non li nomina;
- un collegamento creato da altri, i percorsi di rete e quelli con prefissi insoliti di Windows;
- un programma che legge molte cartelle e che la guardia non conosce, o uno strumento MCP che apre file;
- una copia dell'indice in un'altra cartella, per esempio in un backup, se il file ha cambiato nome.

E resta aperto ciò da cui l'indice nasce: **il bot può leggere i documenti originali** che si trovano sul computer, anche
con `[archivio] bot` vuoto. Se una persona non deve vedere quei documenti, non va tra gli ammessi. Se non deve vederli il
bot, il bot va fatto girare con un altro utente del computer.

### Conferme e persone ammesse

Per le eliminazioni e i messaggi a chi sta fuori dall'agenzia chiede la spunta alle persone ammesse. La richiesta contiene nome,
recapito e testo del messaggio, e passa da Telegram come il resto della chat. Solo le persone di `[[ammessi]]` possono scrivere al bot,
solo in privato.

## Segnalare un problema di sicurezza

Scrivi ai manutentori del repository in privato, non in una issue pubblica. Descrivi cosa succede e come
ripeterlo.
