# Archivio di documenti e calendari

L'agente cerca nelle cartelle di documenti, nei calendari e nelle [caselle di posta](posta.md) dell'agenzia e risponde con il percorso, la data e un
estratto. L'indice sta sul computer dell'agenzia. L'OCR è quello del sistema operativo: nessun documento va a un servizio
esterno. Quello che l'agente trova lo legge Claude, come tutto il resto della conversazione.

## Cosa chiedere

- «Trova il preliminare di Livia Esempio.»
- «In quali documenti si parla di servitù di passaggio?»
- «Che visite avevamo la prima settimana di marzo?»
- «Cosa dice la perizia sulla caldaia?»
- «L'archivio è aggiornato?»

## Cosa legge

| Tipo | Come |
|---|---|
| PDF con testo, `.docx`, `.docm`, `.pptx`, `.pptm`, `.xlsx`, `.xlsm`, `.odt`, `.ods`, `.odp`, `.rtf`, `.html`, `.eml`, `.txt`, `.csv`, `.md`, `.log` | il testo del file |
| PDF scansionati e foto (`.jpg`, `.png`, `.tif`, `.bmp`, `.webp`; `.heic` solo su Mac) | OCR: Vision su macOS, Windows.Media.Ocr su Windows |
| File firmati `.p7m` | il documento dentro la firma. La firma non viene verificata |
| Calendari | indirizzo in formato iCal (ICS), con eventi ripetuti, spostati e cancellati |
| Tutto il resto (video, disegni, vecchi `.doc` e `.xls`) | solo nome, cartella e data |

Un file che non si legge non sparisce: si trova per nome e compare nello stato con il motivo. I motivi sono: password,
file rovinato, vecchio formato Office, oltre 200 MB, permesso negato, rimasto solo nel cloud, letto solo in parte.

## Attivarlo

Rilancia la [configurazione guidata](configurazione.md), `python3 -m motore.configura` dalla cartella `plugin/`, e rispondi sì
all'archivio. Chiede:

1. le cartelle, con il percorso completo, e i nomi di quelle da lasciare fuori. Per copiare il percorso su Mac fai clic destro
   sulla cartella nel Finder, tieni premuto **Opzione** e scegli **Copia come nome percorso**; su Windows, **Copia come percorso**;
2. un nome per ogni calendario, poi il suo indirizzo segreto in formato iCal, con input nascosto;
3. le [caselle di posta](posta.md), se servono;
4. gli orari dell'aggiornamento;
5. se c'è il bot Telegram, in cosa può cercare.

L'indirizzo segreto in Google Calendar: Impostazioni > il calendario > **Integra calendario** > **Indirizzo segreto in
formato iCal**. In Outlook sul web: Impostazioni > Calendario > **Calendari condivisi** > pubblica e copia il link ICS.

> [!WARNING]
> Chi ha l'indirizzo segreto legge tutto il calendario. È una credenziale: sta solo nella cassaforte del computer, mai in
> `agenzia.toml`, nei registri o in una chat.

Le voci di `agenzia.toml` sono nel [riferimento](../agenzia-toml.md#archivio).

## Come si aggiorna

Ogni giorno agli orari scelti, con il computer acceso e l'utente collegato.

- macOS: il LaunchAgent `it.uppify.agente-immobiliare.archivio`, che parte anche all'accesso.
- Windows: l'attività `AgenteImmobiliare-Archivio`, che recupera un orario saltato. Vuole l'utente collegato perché gli
  indirizzi dei calendari sono cifrati per lui.

Ogni giro legge solo i file nuovi o cambiati. Un file spostato, copiato o rinominato si riconosce dal contenuto e non
ripassa in OCR, anche se la cartella ha cambiato disco. Un file cancellato esce dalla ricerca subito, e il suo testo si
cancella alla fine della lettura dei file. Un disco staccato o una cartella di colpo vuota sono un errore: l'indice resta
com'era. Se l'OCR non risponde su un file o su una pagina, si riprova nei due giri dopo, senza rifare le pagine già lette. Due giri insieme non partono mai.

```sh
cd plugin
python3 -m motore.archivio aggiorna              # subito; --minuti 30 per fermarsi e riprendere al prossimo giro
python3 -m motore.archivio aggiorna --riprova    # rilegge anche i file rovinati o letti in parte
python3 -m motore.archivio cerca "parole"        # --fonte, --dal, --al, --dove, --mittente, --ordina data
python3 -m motore.archivio stato                 # ultimo giro, ultima riuscita, errori, file segnalati
python3 -m motore.archivio pianifica             # installa l'aggiornamento automatico; togli lo rimuove
```

## File rimasti nel cloud

OneDrive e iCloud mostrano file che sul computer non ci sono. Di base l'archivio li elenca senza aprirli, perché
aprirli li scaricherebbe. Due modi per leggerli:

- rendi la cartella «sempre disponibile su questo dispositivo»;
- metti `solo_online = "leggi"` in `[archivio]`: ogni file si scarica e si legge. Su Windows torna solo online subito dopo; una
  scansione si scarica due volte, per la lettura e per l'OCR.
  Sotto 5 GB liberi si ferma e lo segnala.

Su macOS 13 e precedenti `solo_online = "leggi"` non scarica da iCloud: resta la prima strada. Google Drive in streaming non
è provato, e i suoi file possono non risultare «solo online»: usa la modalità mirroring.

## Dal bot Telegram

Di base il bot non cerca nell'archivio. `[archivio] bot` apre documenti, calendari e posta, ognuno per conto suo, **per tutte
le persone ammesse al bot**: non c'è un permesso per persona. La guardia controlla la fonte a ogni ricerca e nega il
comando e la cartella dell'indice, che sta fuori dalla cartella di lavoro (`~/.agente-immobiliare-archivio/`). Se una
ricerca del bot su tutta la cartella dell'utente viene negata, basta restringerla a una cartella o a un tipo di file.

La guardia copre i modi normali di lavorare e [non è un confine di sicurezza](../sicurezza.md#che-cosa-può-ancora-passare):
chi non deve vedere quei documenti non va tra gli ammessi.

## Se l'indice è ancora nella cartella di lavoro

Nelle prime versioni stava in `<cartella di lavoro>/archivio/`. Al primo aggiornamento o alla prima ricerca si sposta da
solo, senza rileggere i documenti, e aggiorna la guardia del bot. Se qualcuno lo sta usando si ferma e lo dice. Finché il
file vecchio c'è, la guardia protegge anche quello.

## Limiti

- I documenti si leggono, e si preparano per l'OCR, in un processo a parte. Ha 5 minuti per aprire un documento (un secondo in più
  per MB) e uno per pagina da disegnare. Oltre al primo secondo di ogni lettura, il tempo di un documento si ferma a 10 minuti per
  giro. Un documento che supera il tempo, o fa cadere il processo, non ferma gli altri: ci si riprova nei due giri dopo, poi
  resta tra i segnalati finché non cambia o non lanci `--riprova`. Le pagine già lette si cercano.
- Su una lettera restano al massimo 30 accenti.
- L'OCR sbaglia qualche lettera, soprattutto su foto storte e scrittura a mano. Importi e date si ricontrollano sul file.
- Per un documento la data è quella dell'ultima modifica, non quella scritta nel testo.
- Gli eventi ripetuti si espandono fino a circa un anno da oggi.
- Un evento più vecchio del periodo che il servizio pubblica resta nell'indice, perché non si distingue da uno cancellato.
- Un disco montato dentro una sottocartella non si distingue da file cancellati: indica il disco come cartella a sé.
- Un file dentro una cartella tolta da `agenzia.toml` esce dalla ricerca al primo aggiornamento.
- I collegamenti a cartelle non si seguono: indica la cartella vera.

## Stato

Riga 11 di [FUNZIONI.md](../../FUNZIONI.md). Provato dal vivo su Mac e, con i test, su Windows. Su Windows non è provato
l'aggiornamento automatico.
