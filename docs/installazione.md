# Installare l'agente sul computer dell'agenzia

Questa guida porta da un computer vuoto a un agente pronto, con il CRM Delera collegato e Chrome guidato
dall'agente. Servono circa 30 minuti. Il bot Telegram è facoltativo e aggiunge 15 minuti. Anche archivio e posta sono
facoltativi: puoi rispondere no e aggiungerli dopo.

Alla fine scrivi «è tutto pronto?» in Claude Code e l'agente risponde con una tabella di voci pronte.

## Prima di iniziare

Prepara queste cose. La configurazione guidata le chiede una alla volta.

| Cosa | Dove si trova |
|---|---|
| Id della location Delera | Delera > Impostazioni > Profilo dell'attività > Location ID |
| PIT di Delera (Private Integration Token) | Delera > Impostazioni > Integrazioni private > Crea. Il PIT si vede una volta sola. |
| Le zone di lavoro | le città o le zone dell'agenzia, per esempio Bologna e Imola |
| I portali degli annunci | quelli che l'agenzia usa tra getrix, idealista e subito |
| Ufficio tavolare e persona SPID | solo per le agenzie del Friuli Venezia Giulia che usano il Tavolare |
| Cartelle dei documenti e indirizzi iCal dei calendari | solo per l'archivio: vedi [Archivio](funzioni/archivio.md#attivarlo) |
| Indirizzo, server IMAP e password delle caselle | solo per cercare nella posta: vedi [Posta](funzioni/posta.md) |
| Token del bot e numeri Telegram | solo per il bot: vedi [Bot Telegram](funzioni/bot-telegram.md) |

Accessi da dare al PIT: contatti, conversazioni e messaggi, opportunità, calendari ed eventi, utenti, location e
campi personalizzati, oggetti personalizzati (schema e record), collegamenti, workflow in lettura.

Non incollare mai il PIT o un token in una chat. Se succede, rigeneralo.

## 1. Installa i programmi

1. Installa [Google Chrome](https://www.google.com/chrome/).
2. Installa Git, che scarica il plugin. Su Mac apri il Terminale, scrivi `xcode-select --install` e premi **Installa**:
   lo stesso pacchetto serve all'archivio per leggere le scansioni. Su Windows installa
   [Git per Windows](https://git-scm.com/downloads/win) con le scelte proposte.
3. Installa Python 3.10 o più recente da [python.org](https://www.python.org/downloads/). Su Windows spunta
   **Add python.exe to PATH**.
4. Installa [Claude Code](https://claude.com/claude-code) e fai il login con `claude auth login`.
5. Chiudi il terminale, aprine uno nuovo e controlla le versioni:

   ```sh
   git --version
   python3 --version
   claude --version
   ```

   Su Windows scrivi `py --version` al posto di `python3 --version`. Se Python è più vecchio della 3.10, il terminale sta
   usando quello del sistema: ripeti il punto 3.
6. **Solo su Mac**, una volta sola, di' a Claude Code quale Python usare. Senza questa riga la ricerca sui portali e
   nell'archivio non parte, perché su Mac il comando `python` non esiste:

   ```sh
   echo 'export AGENTE_IMMOBILIARE_PYTHON=python3' >> ~/.zshrc
   ```

   Poi chiudi il Terminale e aprine uno nuovo.

## 2. Scarica il plugin

Un terminale nuovo si apre nella tua cartella utente: scaricalo lì. Su Mac non metterlo in Scrivania, Documenti o Download,
dove l'aggiornamento automatico dell'archivio può restare bloccato in attesa di un permesso.

```sh
git clone https://github.com/uppifyagency/agente-immobiliare-v2.0.git
cd agente-immobiliare-v2.0
python3 -m pip install -e .
```

L'ultimo comando installa le librerie che servono: openpyxl, Pillow, pypdfium2, python-dateutil, tzdata
su Windows e, su Python 3.10, tomli.

Su Windows usa `py -m pip install -e .`. In tutta la guida, su Windows, `python3` diventa `py`.

## 3. Lancia la configurazione guidata

Dalla cartella `plugin/`:

```sh
cd plugin
python3 -m motore.configura
```

La configurazione fa le domande, prova ogni voce e scrive `~/agente-immobiliare/agenzia.toml`. Il PIT si scrive
senza che compaia sullo schermo e va cifrato sul computer. Alla fine stampa una tabella: voce, esito,
dettaglio, cosa fare.

Cosa vedi la prima volta:

- **Delera**: «pronta», con il nome della location letto da Delera.
- **Oggetto Immobile**: se manca, la configurazione chiede se crearlo. Rispondi sì: crea solo la struttura, nessun
  dato.
- **Ponte con Chrome**: di solito «manca» la prima volta. Il passo 4 lo sistema.
- **Tavolare**: «manca» finché la persona SPID non fa il login. Vedi [Tavolare](funzioni/tavolare.md).
- **Archivio: indice**, se usi l'archivio: «manca» finché il primo aggiornamento non è partito. Parte da solo in sottofondo:
  ricontrolla dopo qualche minuto.

Alle domande su bot e archivio puoi rispondere no con **Invio**. Per aggiungerli dopo, rilancia lo stesso comando: ogni altra
domanda propone la risposta di prima. Cosa chiede l'archivio è spiegato in [Archivio](funzioni/archivio.md#attivarlo) e in
[Posta](funzioni/posta.md#attivarla).

Ogni voce si spiega nella pagina [Configurazione guidata](funzioni/configurazione.md).

## 4. Carica l'estensione in Chrome

Il ponte è già installato dal passo 3. L'estensione si carica a mano una volta sola.

1. In Chrome apri `chrome://extensions`.
2. Accendi **Modalità sviluppatore**, in alto a destra.
3. Fai clic su **Carica estensione non pacchettizzata**.
4. Scegli la cartella che la configurazione ha stampato:
   - macOS: `~/Library/Application Support/agente-immobiliare-ponte/estensione`. La cartella `Library` è nascosta: nella finestra
     di scelta premi **Cmd+Maiusc+G** e incolla il percorso.
   - Windows: `%LOCALAPPDATA%\agente-immobiliare-ponte\estensione`
5. Apri **Dettagli** dell'estensione `agente-immobiliare` e accendi **Consenti script utente**.
6. Controlla dalla cartella `plugin/`:

   ```sh
   python3 installa_ponte.py
   ```

   Il comando risponde «Chrome risponde: tutto pronto.».

## 5. Apri Claude Code con il plugin

Torna alla cartella principale, `agente-immobiliare-v2.0`, e apri Claude Code da lì:

```sh
cd ..
claude --plugin-dir plugin
```

Alla prima apertura rispondi sì a «Ti fidi di questa cartella?». Non aprirlo dalla cartella `plugin/`: Claude Code
troverebbe il server due volte e chiederebbe di approvare un doppione che non funziona.

Il plugin porta le skill e il server MCP `agente-immobiliare`. Il server usa il Python indicato in
`AGENTE_IMMOBILIARE_PYTHON`, altrimenti `python`: deve essere lo stesso con cui hai installato le librerie.

Le volte dopo, da un terminale nuovo:

```sh
cd agente-immobiliare-v2.0
claude --plugin-dir plugin
```

## 6. Controlla che sia tutto pronto

In Claude Code scrivi:

> È tutto pronto?

La skill `benvenuto` controlla ogni voce in sola lettura e risponde con una tabella. Per ogni voce che manca dice
una sola azione. Puoi lanciare lo stesso controllo dal terminale, dalla cartella `plugin/`:

```sh
python3 -m motore.configura --controlla
```

## Aggiornare

Se hai la 0.6.0 o una versione più recente, segui la prima procedura. Se hai la 0.5.1, o se `git pull` si ferma con «divergent
branches» o «unrelated histories», segui [Dalla 0.5.1](#dalla-051).

### Dalla 0.6.0 in poi

Chiudi Claude Code, apri Google Chrome, poi da un terminale nuovo:

```sh
cd agente-immobiliare-v2.0
git pull
python3 -m pip install -e .
cd plugin
python3 installa_ponte.py --ricarica
python3 -m motore.configura --controlla
```

`--ricarica` copia i file nuovi dell'estensione e Chrome li rilegge senza clic.

**Se usi il bot Telegram**, aggiorna anche la sua cartella, che contiene copie dei file del plugin: rilancia
`python3 -m motore.configura`, premi **Invio** su tutte le domande e poi
[riavvia il bot](funzioni/bot-telegram.md#avvio-automatico). Finché non lo fai, il controllo lo segna «manca».
Su Windows usa PowerShell aperto come amministratore: vedi [Aggiornamento Windows](funzioni/bot-telegram.md#aggiornamento-windows).

### Dalla 0.5.1

Il repository è ripartito da una storia nuova, quindi `git pull` non funziona: il plugin si scarica di nuovo. Il resto non si
rifà. `agenzia.toml`, le ricerche e le consegne stanno di solito in `~/agente-immobiliare`, i segreti nella cassaforte del
computer, l'estensione di Chrome in una cartella sua: nessuno di questi è nella cartella del plugin.

> [!WARNING]
> `agente-immobiliare` è la cartella con i dati dell'agenzia. Non rinominarla e non cancellarla. In questa procedura si tocca
> solo `agente-immobiliare-v2.0`.

1. Chiudi Claude Code e apri Google Chrome. Se usi il bot Telegram, fermalo:
   - macOS: `launchctl bootout gui/$(id -u)/it.uppify.agente-immobiliare.bot`
   - Windows, in PowerShell aperto come amministratore:
     `Disable-ScheduledTask AgenteImmobiliare-BotTelegram; Stop-ScheduledTask AgenteImmobiliare-BotTelegram`
2. Apri un terminale nuovo e metti da parte la cartella vecchia. Se non è nella tua cartella utente, prima entra con `cd` nella
   cartella che la contiene.

   ```sh
   mv agente-immobiliare-v2.0 agente-immobiliare-vecchio
   ```

   Su Windows: `ren agente-immobiliare-v2.0 agente-immobiliare-vecchio`. Se la cartella risulta in uso, riavvia il computer e riprova.
3. Nello stesso terminale scarica la versione nuova. Ha lo stesso nome e lo stesso posto di prima, così gli avvii automatici
   la trovano:

   ```sh
   git clone https://github.com/uppifyagency/agente-immobiliare-v2.0.git
   cd agente-immobiliare-v2.0
   python3 -m pip install -e .
   cd plugin
   python3 installa_ponte.py --ricarica
   python3 -m motore.configura --controlla
   ```

   La tabella finale deve dire «pronta» per le voci che lo erano già. Quelle del bot restano «manca» fino al punto 5.
4. Su Mac fai il punto 6 del [passo 1](#1-installa-i-programmi), se non l'hai già fatto.
5. Se usi il bot Telegram, aggiorna Claude Code con `claude update`. Poi apri un terminale nuovo nella cartella che contiene
   `agente-immobiliare-v2.0`, rilancia la configurazione e premi **Invio** su tutte le domande:

   ```sh
   cd agente-immobiliare-v2.0/plugin
   python3 -m motore.configura
   ```

   Su Windows apri PowerShell come amministratore e scrivi prima `cd ~`, che porta nella tua cartella utente: vedi
   [Aggiornamento Windows](funzioni/bot-telegram.md#aggiornamento-windows). Il bot riparte da solo, su Windows entro cinque minuti.
6. Da ora apri Claude Code dalla cartella `agente-immobiliare-v2.0`, non più da `plugin/`: vedi il
   [passo 5](#5-apri-claude-code-con-il-plugin). Poi scrivi «È tutto pronto?».
7. Quando tutto funziona, guarda se nella cartella vecchia hai lasciato file tuoi. Da un terminale nuovo, nella cartella che
   la contiene:

   ```sh
   git -C agente-immobiliare-vecchio status --short --ignored -- ":(exclude)*__pycache__*" ":(exclude)*.egg-info/"
   ```

   Se il comando non scrive niente, sposta `agente-immobiliare-vecchio` nel Cestino. Se elenca dei file, prima copia altrove
   quelli che ti servono.

Senza il bot non serve rilanciare la configurazione. Archivio e posta sono spenti finché non la rilanci e rispondi sì. Su Mac,
se vuoi l'archivio e il plugin sta in Scrivania, Documenti o Download, al punto 3 scaricalo nella cartella utente. In quel caso
rifai a mano la pianificazione del [giro del Tavolare](../plugin/skills/tavolare/references/giro.md#automazione), se la usi:
contiene il percorso vecchio.

Le novità sono nelle [note di rilascio](note-di-rilascio.md).

## Se qualcosa non va

Vedi [Risoluzione dei problemi](problemi.md).
