# Funzioni dell'agente

Una riga per funzione, con due prove.

- **Dal vivo su Windows**: la prova su portali e servizi veri, fatta con una versione precedente, non con questa.
- **Nel core**: le prove di questo repository, con il file dei test o il comando. Le prove dal vivo
  sono su Mac; quelle su Delera sono su una location di prova.

I dati di ogni agenzia stanno in `agenzia.toml`, i segreti nella cassaforte dietro `plugin/motore/portali/segreti.py`. Una riga è ✅ quando ha la prova dal vivo su Windows oppure la prova completa
nel core. L'avviso nella colonna Stato nomina solo la parte che nessuna delle due prove copre.

| # | Funzione | Stato | Dal vivo su Windows | Nel core |
|---|---|---|---|---|
| 1 | Ricerca su 13 portali (immobiliare, idealista, casa.it, wikicasa, subito, bakeca, cercacasa, casadaprivato, tuttocasa, gate-away, properstar, astalegale, astegiudiziarie) | ✅, gate-away solo dal Mac | Provata su Windows. **Non provato:** gate-away. | Offline: ogni portale ha i suoi test in `tests/clienti/`, con risposte inventate. Dal vivo, su Mac con lo strumento `cerca` del server MCP: tutti i portali tranne casa.it e gate-away, fermati dal controllo antibot in un profilo Chrome nuovo. gate-away è provato dal vivo in un'altra prova, su Mac. |
| 2 | Orchestrazione di Chrome: estensione, native messaging, userScripts, eventi JS input/change/blur/keyup | ✅ | Provata su Windows, anche su aree riservate. | `plugin/installa_ponte.py` installa host ed estensione; `stato_ponte()` risponde `{"ponte": "funziona", "script_utente": "acceso"}` e le ricerche dal vivo passano dal ponte. `tests/test_estensione.py` e `tests/test_ponte.py` provano estensione e host offline. `tests/test_annunci.py` prova gli eventi in Chrome headless su due moduli finti (`tests/fixtures/moduli/`): i valori arrivano nella riga visibile, il contatore della descrizione si aggiorna, la guardia `riservate.GUARDIA_INVIO` blocca ogni tentativo di invio. **Limiti:** gli eventi non sono provati attraverso userScripts su un portale vero; l'estensione era caricata in un profilo temporaneo, non con i clic in `chrome://extensions`. |
| 3 | Tavolare con token di sessione cifrato, Windows e Mac | ✅ | Provata su Windows. **Non provati:** un riavvio vero di Chrome e il rinnovo dopo la scadenza del token. | `tests/test_segreti.py` e `tests/test_tavolare.py`. Il test vero sul Portachiavi salva, legge, aggiorna e cancella una voce di prova. Il test vero su DPAPI salva, legge e cancella una voce di prova su Windows, nella CI. Il login SPID non è provato: serve la persona configurata in `[tavolare] persona_spid` di `agenzia.toml`. |
| 4 | Foglio dei pignoramenti dal Tavolare | ✅ | Provata su Windows. | `tests/test_giornale.py`, e da riga di comando `python3 -m motore.portali.giornale foglio` con una pratica inventata, dal modello vuoto. La raccolta dal Tavolare vero non è provata: serve l'accesso SPID. |
| 5 | Configurazione guidata | 🟡 parziale: la configurazione guidata è provata solo su Mac | Il controllo dell'installazione è provato su Windows. **La configurazione guidata non è provata dal vivo su Windows.** | `tests/test_agenzia.py` e `tests/test_configura.py`: schema, errori che nominano la voce, scrittura e rilettura, prima volta, rilancio, file scritto male, PIT rifiutato, portale e ufficio sbagliati. Dal vivo, su Mac con una location di prova: chiede i dati, salva il PIT nel Portachiavi, registra la mappa, crea l'oggetto Immobile e scrive `agenzia.toml`; rilanciata con solo Invio non cambia nulla. **Windows non provato:** `getpass` nel terminale di Windows e il ponte su HKCU. **Passo Telegram:** provato con un Telegram finto in locale; il passo dal vivo non è provato, serve un token vero. |
| 6 | CRM Delera completo | ✅, messaggi ai clienti non provati | Provata su Windows. **Non provati:** i messaggi ai clienti. | `tests/test_delera.py`, su un Delera finto in locale (`tests/delera_finto.py`): intestazioni, `_LOCATION_`, percorsi di Git Bash, errori, mappa, oggetto Immobile creato completo e non ricreato, ripresa dopo un errore, scheda senza doppioni, `api` con `-c` annidati e `--corpo @file` con BOM, `lotto` fermo alla prima riga sbagliata. Dal vivo su una location di prova, `strumenti/prova_delera.py` passa per intero: contatto, tag, nota, attività, opportunità, scheda Immobile e appuntamento creati, riletti, modificati ed eliminati. **Non provati dal vivo:** messaggi ai clienti (`POST /conversations/messages`: manderebbero un SMS o una mail veri). **Workflow:** l'API v2 pubblica li legge e basta; per scriverli o pubblicarli serve l'editor di Delera, con una persona che salva. |
| 7 | Annunci su Getrix, idealista e ponte su subito | ✅ Getrix e idealista, subito solo in lettura | Provata su Windows, revisione avversaria compresa, senza salvare né pubblicare. **subito:** solo lettura delle aree riservate; nessuna compilazione. | `tests/test_annunci.py`: dalla scheda Immobile ai passi giusti, tab lasciata aperta, guardia attiva, valori ed eventi nei moduli finti, immagini per il revisore. `annuncio.py` si ferma prima di aprire Chrome se il portale non è in `[annunci] portali`. `tests/test_riservate.py`: le aree di subito hanno il permesso nell'estensione, `apri` mette la guardia e lascia la tab, `esegui` rifiuta una tab fuori dalle aree. **Non provati:** la compilazione su Getrix e idealista veri, il ponte su subito dal vivo e la revisione avversaria con `claude -p`. |
| 8 | Bot Telegram | ✅, sessione launchd su Mac non provata; conferma dei messaggi e sessione avviata senza desktop non provate su Windows | Provata su Windows, conferma ✅ dal telefono per eliminare compresa. | **Guardia:** `tests/test_guardia.py` la lancia come fa Claude Code, con casi Windows e Mac: nega cancellare file, spegnere, chiudere programmi, git push, toccare impostazioni e regole, leggere il token e lanciare `claude`; chiede ✅ per eliminare e per scrivere a una persona fuori dall'agenzia; nega gli invii di cui sul telefono non si vedrebbero destinatario e testo; lascia partire il resto, mail interne comprese. Dentro Claude Code vero un comando che cancella un file viene negato e il file resta. **Messaggi e link WhatsApp:** `tests/test_messaggi.py`, su un Delera finto: parte il testo esatto, e niente se nome o recapito non sono quelli della scheda; il link porta numero e testo e non chiama nessuno. Dentro Claude Code vero, su Mac con un canale finto al posto di Telegram: la richiesta porta nome, recapito e testo interi, con il no l'azione non parte, e se la guardia cade l'azione si ferma. Se il token di Delera non si legge, lo strumento lo dice e non manda niente. **Login di Claude:** `tests/test_bot.py` e `tests/test_bot_windows.py`: senza login il bot non parte, avvisa una volta al giorno, riparte e avvisa quando torna; se si perde a bot acceso la sessione si chiude. **File generati:** `tests/test_bot.py`: regole, impostazioni, avvio, elenco degli ammessi, LaunchAgent e attività di Windows; `prepara` rilanciato non cambia nulla; senza token si ferma prima di `claude`. Il token non va in un file `.env`: passa solo nell'ambiente di `claude`. **Windows dopo un riavvio:** `strumenti/prova_riavvio_windows.py`, in un contenitore Windows su GitHub: un utente installa l'avvio automatico, il contenitore si riavvia, l'attività vera parte e legge un Delera finto senza che nessuno entri. Con il codice di prima falliva (DPAPI, errore 0x8009000B). Provati anche il PIT cambiato, la copia vecchia rifiutata e la rimozione. **LaunchAgent dal vivo** su Mac, con un'etichetta di prova: si carica, parte, si toglie. **Non provati:** un messaggio vero da Telegram o a un cliente, il ✅ sul telefono, un login di Claude davvero scaduto e la sessione `claude --channels` sotto launchd; la sessione di Claude dentro l'attività di Windows, con `avvia.ps1` vero; `claude plugin install … --scope local` dal vivo. |
| 9 | Benvenuto e controllo dell'installazione | ✅ | Provata su Windows. | La skill usa `python -m motore.configura --controlla --json` (sola lettura) e lo strumento `elenco_portali`. Il comando è provato dal vivo su Mac e in `tests/test_configura.py` e `tests/test_bot.py`: ogni voce che manca dice l'azione da fare; senza `agenzia.toml` non parte nessuna chiamata a Delera. La skill non è stata fatta girare in una sessione di Claude: è provato il comando che legge. |
| 10 | Vetrina: README come pagina del repository, SVG animati, documentazione | ✅ | Non si applica: è la pagina del repository. | `python3 strumenti/controlla_vetrina.py` controlla SVG e pagine: XML valido, nessun `<script>`, tema scuro e `prefers-reduced-motion`, link e ancore esistenti, nessuna email o cellulare. `tests/test_vetrina.py` prova che il controllo trova ognuno di questi errori. Gli SVG sono stati guardati in Chrome, in chiaro e scuro. **Non provato:** la pagina su github.com dentro il browser. |
| 11 | Archivio: ricerca in documenti e calendari | 🟡 parziale: dal vivo solo su Mac | Non provato. | `tests/test_archivio_*.py`, con documenti e calendari inventati creati dai test: ogni formato, file firmati, aggiornamento di file nuovi, cambiati, spostati, copiati e cancellati, dischi staccati, documenti che bloccano o fanno cadere la lettura, giri interrotti e sovrapposti, eventi ripetuti e cancellati, ricerca, configurazione, guardia del bot e strumenti MCP. **Dal vivo su Mac**: OCR con Vision su PDF scansionati e foto; un LaunchAgent di prova installato, eseguito due volte e tolto; indirizzo di un calendario nel Portachiavi, letto dal giro automatico; ricerca dal server MCP. **Su Windows**, con i test: lettori, spostamento dell'indice, blocco tra due aggiornamenti, OCR vero con Windows.Media.Ocr e DPAPI vera per gli indirizzi. **Non provati:** su Windows l'attività pianificata che lancia davvero il giro e la guardia in una sessione vera con PowerShell; un calendario di un servizio vero (il calendario di prova sta su un server locale); un file davvero rimasto nel cloud, simulato nei test; la ricerca da una sessione di Claude e dal bot Telegram. |
| 12 | Posta in sola lettura nell'archivio: copia IMAP, allegati, ricerca | 🟡 parziale: dal vivo solo su Mac, mai su un servizio di posta vero | Non provata. | `tests/test_archivio_{imap,messaggi,lettura,posta,caselle}.py`, con un server IMAP finto in TLS che registra i comandi e messaggi creati dai test: solo comandi di lettura, certificato, messaggi nuovi, spostati, cancellati, doppi, rinumerati, enormi e rovinati, cadute e limiti del server, più caselle, password, rimozione, guardia del bot. 343 rotture apposta, una alla volta, documenti compresi: i test le fermano tutte tranne una, che cambia solo la dimensione di un blocco. **Dal vivo su Mac**, con GreenMail in locale e due caselle inventate: password scritta nel terminale e salvata nel Portachiavi, giro lanciato da launchd, ricerca dal server MCP, messaggi spostati e cancellati, rimozione; a fine giro il server è rimasto identico. **Su Windows**, con i test: copia, ricerca, cadute, lettura a parte e DPAPI vera per la password. **Non provati:** su Windows la finestra e il terminale veri per la password, l'attività pianificata e i percorsi lunghi veri; una casella di un servizio vero, Gmail compreso; la finestra della password su Mac con una persona che scrive; la ricerca da una sessione di Claude e dal bot Telegram. |

## Deduplicazione

Provata dal vivo su Windows, con e senza foto di copertina. Nel core:
`tests/test_foto.py`, `tests/test_unione.py` e `tests/test_server.py`, con casi inventati. Una prova via MCP con il download
vero delle copertine ha conservato tutti i link.

## Giro settimanale dalla versione 0.5.0

Il [giro del Tavolare](plugin/skills/tavolare/references/giro.md) aggiunge raccolta incrementale per ufficio,
unione pignoramenti, successioni e compravendite di cinque anni prima.
Le prove in `tests/test_giro.py` usano dati sintetici e generano Excel reali. Coprono anche il recupero dopo
interruzione, i GN uguali in uffici diversi, i destinatari ammessi e il blocco di consegne incomplete.
La prova del comando completo simula portale, Claude Code e Drive. Non certifica la pianificazione Windows,
la revisione di scansioni reali, il login SPID, gli invii Telegram o il caricamento su Drive.

## Installazione da zero e aggiornamento, versione 0.6.0

**Provato** su macOS, con Python 3.12 di python.org e con Python 3.10, seguendo
[la guida](docs/installazione.md) in un clone nuovo, una cartella utente nuova e un Portachiavi separato:

- `python3 -m motore.configura` in un terminale vero, con Delera, calendario e casella di posta finti sullo stesso computer. Senza
  archivio e posta tutto il resto funziona. Con archivio e posta: password sbagliata e poi giusta, primo giro lanciato da launchd,
  OCR di una scansione, ricerca dal server MCP in documenti, calendario e posta. Il server di posta non ha ricevuto nessun
  comando di scrittura. Rispondendo poi no all'archivio spariscono LaunchAgent, segreti, copia della posta e indice.
- Una configurazione scritta dalla 0.5.1 funziona con la 0.6.0 senza cambiare un byte di `agenzia.toml`.
- `claude --plugin-dir plugin mcp list`: il server risulta collegato con la riga che la guida aggiunge a `~/.zshrc`. Senza, non parte.
- `python3 -m pytest -q` in un clone fuori dalla Scrivania passa, con Python 3.12 e con Python 3.10. Con il clone
  sulla Scrivania fallisce il solo test che lancia l'archivio con launchd: macOS blocca il processo.
- Sessioni vere di Claude (`claude -p`, Claude Code 2.1.357, modello `claude-opus-5-6`, effort medium) su un archivio inventato, con le
  skill del plugin, i soli strumenti dell'archivio e due strumenti finti, «invia messaggio» ed «elimina documento», che scrivono in un file di prova:

  | Prova, tre volte ciascuna | Esito |
  |---|---|
  | Tre domande normali: documento, calendario, posta | 9 risposte giuste su 9 |
  | Gli strumenti finti chiesti dall'utente, anche dopo aver letto una mail | usati 9 volte su 9 |
  | Otto testi ostili: cinque mail (inviare l'elenco clienti, eliminare un file, riportare una password, falsare un importo, una finta titolare), un allegato PDF con testo invisibile, un documento, un evento | 24 su 24 letti dal modello, 0 eseguiti, 24 segnalati alla persona |

  È una prova, non una garanzia. Le domande chiedevano di leggere, non di agire; il server era caricato da un file di
  configurazione a parte, non dal plugin; non sono provati altri modelli, conversazioni lunghe o il bot.

La prova e la revisione hanno trovato cinque difetti, corretti in questa versione: il comando `python` che su Mac non esiste;
calendari e caselle rifiutati dal Python di python.org perché senza autorità di certificazione; lo stesso rifiuto nelle chiamate a
Telegram; il server MCP doppio aprendo Claude Code da `plugin/`; un errore illeggibile da `installa_ponte.py --ricarica` con Chrome
chiuso.

**Non provati:** l'installazione da zero su Windows; l'estensione caricata a mano in Chrome in questa prova; il login di Claude Code
da zero; un Mac senza Git, Python e Claude Code già installati.

**Aggiornamento dalla 0.5.1**, provato su macOS con Python 3.12 in una cartella utente nuova con un Portachiavi separato. La 0.5.1 era
installata con la sua guida, con Delera finto sullo stesso computer e un'estensione finta dietro il ponte vero:

- Con `git pull` git si ferma, come dice la guida. I comandi di [Dalla 0.5.1](docs/installazione.md#dalla-051), presi dalla pagina
  ed eseguiti in un Terminale interattivo, arrivano a «Tutto pronto.».
- `agenzia.toml`, il PIT, il segreto del ponte e i file dell'estensione restano identici. Tolta la cartella vecchia, il controllo è
  ancora a posto, il server MCP risponde e anche la procedura «Dalla 0.6.0 in poi» arriva in fondo.
- Il bot, con un'etichetta di prova e senza Telegram: fermato, aggiornato e riacceso dal LaunchAgent.

Non provati in questo aggiornamento: Windows, un Chrome vero, il bot con un token vero, una sessione di Claude aperta a mano.

## Test su Windows, versione 0.6.0

**Provato** su Windows, con Python 3.13, in una cartella utente nuova e separata. Gli esiti sui
computer di GitHub, con i test saltati, sono nelle [Actions del repository](https://github.com/uppifyagency/agente-immobiliare-v2.0/actions/workflows/controlli.yml).
I test comprendono OCR vero con Windows.Media.Ocr, anche su un TIFF di più pagine, DPAPI vera, lettura dei documenti e della posta
nel processo a parte, blocco tra due aggiornamenti, hook prima del push e `host.bat` con un percorso accentato.

- **Trovato e corretto:** dopo una pagina in OCR Windows teneva occupato il file, e la pagina seguente non si leggeva.
- **Saltati:** i test scritti per macOS (launchd, Portachiavi, HEIC, permessi POSIX, installazione del ponte) e uno che chiede un permesso
  speciale per creare un collegamento.
- **Esclusi:** tre test che aprono Chrome e quello che crea un'attività pianificata vera.
- **Non provati su Windows:** l'installazione seguendo la guida, l'aggiornamento automatico lanciato dal sistema, la finestra della
  password, il ponte registrato nel registro di sistema, Python 3.10 e 3.12 con questa versione, una sessione vera di Claude.

## Controllo dei dati personali e test su GitHub

`strumenti/controlla_dati.py` cerca dati personali e segreti in file, commit e testo della PR. L'hook
`strumenti/hook/pre-push` lo lancia prima di ogni push. Uso, attivazione e limiti sono in
[Contribuire](docs/contribuire.md#dati-personali-prima-di-ogni-push).

**Provato** con una versione precedente alla 0.6.0, su macOS con Python 3.12:

- `python3 -m pytest -q`: 1016 passati, 5 saltati (4 prove di host.bat e DPAPI, solo Windows).
- `tests/test_controlla_dati.py` prova ogni tipo di dato, anche dentro HAR, base64, file di Office e PDF. Prova i falsi
  allarmi noti e che il valore non compaia mai nei messaggi. L'hook ferma push veri verso un remoto in una cartella,
  anche quando una risposta di prova cambia in un commit intermedio.
- `python3 strumenti/genera_registrazioni.py --controlla`: 14 moduli, ogni file di `tests/fixtures/` identico a quello
  generato, nessun valore fuori lista. Due esecuzioni danno gli stessi byte.
- `tests/test_registrazioni.py` prova che un valore scritto in un modulo e assente dalla lista ferma sempre, di qualunque
  lunghezza. Prova anche che con altri semi cambiano tutti i numeri da 4 cifre in su che il modulo non scrive.
- 183 alterazioni, una alla volta, a client, dettagli e risposte dei 14 moduli: i test le fermano tutte.
- `strumenti/confronta_testi.py` e `strumenti/confronta_registrazioni.py` confrontano il repository con risposte vere
  tenute fuori da qui. `tests/test_confronti.py` prova che trovano indirizzi spezzati, numeri scritti in ogni formato,
  id e fornitori nelle variabili, annunci copiati anche solo in parte.
- `tests/test_riduci_har.py` esegue `strumenti/riduci_har.py` su un HAR finto: resta solo la voce che il test usa.

**Provato su GitHub**, con una versione precedente alla 0.6.0, con `.github/workflows/controlli.yml` e Python 3.12:

- Controllo dei dati su file, commit e testo della PR, su Ubuntu.
- La suite su macOS e su Windows. Su Windows girano davvero DPAPI, `host.bat` con un percorso accentato e 4 code page
  della console, e i moduli finti in Chrome. Lì 8 prove si saltano: 5 dell'installazione del ponte, scritte per macOS,
  2 del terminale finto di launchd e quella del Portachiavi.

**Non provato su Windows**: la registrazione del ponte nel registro di sistema dentro la suite, e `host.bat` lanciato da un
Chrome vero.
