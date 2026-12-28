# Risoluzione dei problemi

Prima di tutto lancia il controllo. Dice cosa manca e cosa fare, voce per voce.

```sh
cd plugin
python3 -m motore.configura --controlla
```

In Claude Code puoi scrivere «è tutto pronto?»: la skill `benvenuto` fa lo stesso controllo.

## Configurazione

### «agenzia.toml: …»

Il messaggio nomina la voce sbagliata. Rilancia la configurazione guidata e correggi quella voce. Le altre si
tengono con **Invio**. Il formato delle voci è nel [riferimento di agenzia.toml](agenzia-toml.md).

### «manca il PIT di Delera su questo computer»

Il PIT non è nella cassaforte di questo utente. Succede la prima volta, con un altro utente del computer o dopo un
cambio di computer. Rilancia `python3 -m motore.configura` e scrivi il PIT quando lo chiede.

### Delera rifiuta il PIT

Il PIT è scaduto, è stato rigenerato o non ha gli accessi giusti. Crea un PIT nuovo in Delera con gli accessi
elencati in [Installazione](installazione.md#prima-di-iniziare) e rilancia la configurazione.

## Installazione

### `git pull` si ferma con «divergent branches» o «unrelated histories»

Il repository è ripartito da una storia nuova. Non forzare: segui [Dalla 0.5.1](installazione.md#dalla-051).

### In Claude Code mancano gli strumenti di ricerca

Il server MCP non è partito. Di solito non trova Python.

1. Su Mac scrivi `echo $AGENTE_IMMOBILIARE_PYTHON` nel Terminale. Se la riga è vuota fai il punto 6 del
   [passo 1](installazione.md#1-installa-i-programmi) e apri un Terminale nuovo.
2. Su Windows scrivi `python --version`. Se non risponde, reinstalla Python con **Add python.exe to PATH**.
3. In Claude Code scrivi `/mcp`: dice se il server è collegato.

### Claude Code chiede di approvare il server `agente-immobiliare`

L'hai aperto dalla cartella `plugin/`. Rispondi no, chiudi e riaprilo dalla cartella `agente-immobiliare-v2.0` con
`claude --plugin-dir plugin`.

### «externally-managed-environment»

Il terminale usa il Python di Homebrew. Installa quello di [python.org](https://www.python.org/downloads/) e apri un
Terminale nuovo.

## Chrome e ponte

### «il ponte con Chrome non è installato su questo computer»

Dalla cartella `plugin/` lancia `python3 installa_ponte.py`.

### «Chrome non risponde»

1. Apri Google Chrome.
2. In `chrome://extensions` controlla che l'estensione `agente-immobiliare` sia accesa.
3. In **Dettagli** dell'estensione controlla che **Consenti script utente** sia acceso.
4. Rilancia `python3 installa_ponte.py`. Deve rispondere «Chrome risponde: tutto pronto.».

### «il ponte con Chrome ha un segreto diverso»

Chiudi e riapri Google Chrome.

## Portali

### CAPTCHA o «verifica antibot»

L'agente si ferma su quel portale e lascia la tab aperta. Risolvi il controllo nella tab, poi di' all'agente di
riprovare. L'agente non riprova da solo.

### Un portale risponde 403

Il portale ha cambiato la protezione. Se il portale è HTTP, può servire passarlo a Chrome: vedi
[Contribuire](contribuire.md#aggiungere-o-correggere-un-portale). Intanto l'agente cerca sugli altri portali.

### Zero risultati

Zero risultati è un risultato. L'agente propone quale vincolo allentare. Controlla che il comune abbia anche la
provincia: alcuni portali non trovano un comune che non è capoluogo senza provincia.

## Tavolare

### «nessun token salvato» o token scaduto

La persona di `[tavolare] persona_spid` deve rifare il login SPID sul sito del Tavolare, nel Chrome del computer
dell'agenzia. Il token vale 7 giorni. `python3 -m motore.portali.tavolare stato` dice fino a quando vale.

## Archivio

Il primo passo è `python3 -m motore.archivio stato`, dalla cartella `plugin/`: dice l'ultimo giro, gli errori e i file
segnalati.

### Un documento non si trova

1. Riprova con meno parole, o con il nome del file.
2. Guarda se è tra i file segnalati: solo nel cloud, con password, formato vecchio, in attesa di OCR.
3. Se è nuovo, lancia `python3 -m motore.archivio aggiorna`.

### «cartella non trovata» o «cartella di colpo vuota»

Il disco è staccato o la cartella è stata spostata. L'indice resta com'era. Collega il disco, oppure cambia la cartella con
la configurazione guidata.

### File «rovinati o illeggibili» o «letti solo in parte»

`python3 -m motore.archivio stato` dice il motivo. Se il file si apre, lancia
`python3 -m motore.archivio aggiorna --riprova`. Se il testo è troppo lungo, dividi il documento.
Un PDF «interrotto» di solito è una copia o uno scaricamento non finito: il testo rimasto si cerca, il resto no. Rimetti il
file completo e l'aggiornamento lo rilegge.

### «manca la libreria»

Dalla cartella `agente-immobiliare-v2.0` rilancia `python3 -m pip install -e .`, con lo stesso Python.

### «cartella non leggibile» su Mac

L'aggiornamento automatico non ha il permesso. In Impostazioni di Sistema > Privacy e sicurezza > **Accesso completo al
disco** aggiungi Python.

### L'aggiornamento automatico su Mac resta fermo al primo giro

Se il plugin o i documenti stanno in Scrivania, Documenti o Download, macOS può chiedere il permesso per Python e il giro
aspetta la risposta. Premi **Consenti**. In alternativa sposta il plugin fuori da quelle cartelle, o dai a Python
l'**Accesso completo al disco**.

### «OCR non disponibile»

Su macOS lancia `xcode-select --install`. Su Windows aggiungi la lingua italiana in Impostazioni > Data/ora e lingua >
Lingua. Le scansioni in attesa si leggono al prossimo aggiornamento.

### «l'indirizzo non vale più» per un calendario

Copia di nuovo l'indirizzo segreto in formato iCal e scrivilo nella configurazione guidata.

### «ha rifiutato l'accesso» per una casella

La password è cambiata, IMAP è spento, o Gmail vuole una password per le app. Prova la password nella posta sul web, poi lancia
`python3 -m motore.archivio password info@example.com` con il tuo indirizzo. Finché non la riscrivi l'aggiornamento non ci riprova,
per non far bloccare la casella.

### «il certificato non è valido» per una casella

Il nome del server è sbagliato, oppure il servizio ne usa uno condiviso: cerca nelle sue istruzioni il server IMAP esatto.

### «la casella è di colpo vuota»

La copia resta com'era. Se l'hai svuotata tu, lancia `togli-casella` e rimettila con la configurazione guidata.

### «l'indice è rovinato»

`python3 -m motore.archivio aggiorna --da-capo` lo rifà da zero. I documenti non si toccano, ma le scansioni ripassano in
OCR. La posta non si riscarica: si rilegge dalla sua copia.

## Bot Telegram

### Il bot non risponde

1. Controlla la voce «Bot: login di Claude» con `python3 -m motore.configura --controlla`. Se dice di rifare il
   login, lancia `claude auth login` sul computer del bot.
2. Riavvia il bot. Su macOS: `launchctl kickstart -k gui/$(id -u)/it.uppify.agente-immobiliare.bot`. Su Windows:
   `Stop-ScheduledTask AgenteImmobiliare-BotTelegram; Start-ScheduledTask AgenteImmobiliare-BotTelegram`.
3. Su macOS leggi `avvii.log` nella cartella del bot.

### «Il bot di … è fermo: sul suo computer Claude non ha più il login»

È l'avviso che manda il bot. Sul computer del bot lancia `claude auth login`, fuori dalla cartella del bot. Entro cinque
minuti riparte da solo e lo scrive su Telegram. L'avviso si ripete una volta al giorno, alle persone di `avvisi`.

### Il bot dice che un messaggio è troppo lungo o che il destinatario non si vede

Sul telefono la richiesta di conferma sta in un messaggio di Telegram. Fai accorciare il testo, oppure chiedi una bozza e
spediscila tu. Per le mail interne che chiedono conferma, aggiungi gli indirizzi a `interni` in `agenzia.toml`.

### «Da questa sessione il PIT di Delera non si legge»

Su Windows il bot avviato senza desktop usa una copia del PIT. Il messaggio dice se manca o se è di un PIT precedente. Non è
partito niente. Sul computer rilancia la configurazione guidata e rispondi sì all'avvio automatico del bot. Vedi
[Aggiornamento Windows](funzioni/bot-telegram.md#aggiornamento-windows).

### Il bot risponde due volte

Due sessioni usano lo stesso token. Succede se qualcuno lancia `claude` dalla cartella del bot o se il plugin
Telegram è acceso per tutte le sessioni. Chiudi le sessioni in più e rilancia la configurazione: la voce «Bot:
programmi» controlla il plugin.

### «Vietato dal bot Telegram: …»

È la guardia. Se il messaggio indica un'altra strada, il bot segue quella. Altrimenti l'azione va fatta dal computer, dalla
persona `responsabile` di `[telegram]`.

## Test

### I test degli annunci risultano saltati

Rigiocano i moduli finti in Chrome headless e si saltano se Chrome non c'è. Installa Google Chrome.
