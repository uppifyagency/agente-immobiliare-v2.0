# Posta nell'archivio

L'agente cerca nelle caselle di posta dell'agenzia, allegati compresi, insieme a [documenti e calendari](archivio.md). Le
caselle si leggono e basta: nella casella non cambia nulla, nemmeno i messaggi da leggere, e non parte nessuna mail.

## Cosa chiedere

- «Cosa ci ha scritto Anna Esempio sul preventivo della caldaia?»
- «Trova la mail con la planimetria di via Prova.»
- «Che messaggi sono arrivati dal notaio la settimana scorsa?»
- «Salvami l'allegato di quella mail.»

## Quali caselle

| Servizio | Si può | Cosa serve |
|---|---|---|
| Caselle con IMAP e password | sì | nome del server, di solito `imap.` più il dominio; IMAP acceso nelle impostazioni della casella |
| Gmail e Google Workspace | sì | server `imap.gmail.com` e una **password per le app**, che vuole la verifica in due passaggi |
| Microsoft 365, Outlook.com, Hotmail | no | accettano solo un accesso OAuth, che l'archivio non ha. La configurazione si ferma e lo dice |

La password per le app di Gmail: account Google > Sicurezza > Verifica in due passaggi > **Password per le app**. In un'azienda
l'amministratore può averle spente.

La connessione è cifrata dal primo byte e il certificato viene verificato. La porta 143, che inizia in chiaro, si rifiuta.

## Attivarla

Rilancia la [configurazione guidata](configurazione.md) e rispondi sì all'archivio. Per ogni casella chiede:

1. l'indirizzo, il server e la porta;
2. le cartelle da lasciare fuori. Di base restano fuori spam, cestino e bozze. Una cartella esclusa porta con sé le sue
   sottocartelle, tranne `INBOX`;
3. i mittenti che non si devono trovare, per esempio `@example.net` per tutto un dominio;
4. la password, con input nascosto. Prima di salvarla la prova.

Se c'è il bot Telegram chiede anche se può cercare nella posta. Di base non può.

Le voci sono nel [riferimento di `agenzia.toml`](../agenzia-toml.md#caselle).

## La password

Sta solo nella cassaforte del computer. Per cambiarla:

```sh
cd plugin
python3 -m motore.archivio password info@example.com
```

La chiede nel terminale senza mostrarla. Se il terminale non c'è, per esempio quando il comando lo lancia Claude, si apre una
finestra. Il comando non ha un argomento per la password.

Se il server rifiuta l'accesso, l'aggiornamento **non ci riprova** finché qualcuno non riscrive la password: molti servizi
bloccano la casella dopo pochi tentativi sbagliati. Vale anche quando il server, invece di rispondere, chiude la connessione
appena arriva la password: un tentativo per giro, e dopo tre giri di fila ci si ferma. La posta già copiata si cerca lo stesso.

> [!WARNING]
> Se qualcuno incolla la password in una chat, va cambiata nella casella.

## Come si aggiorna

Agli stessi [orari dell'archivio](archivio.md#come-si-aggiorna), dopo calendari e documenti.

- Il primo giro copia tutta la casella, dai messaggi più recenti. Può durare ore. Quello che arriva si cerca subito.
- I giri dopo scaricano solo i messaggi nuovi. Un messaggio spostato, copiato in due cartelle o rinumerato dal server si
  riconosce e non si riscarica.
- Un messaggio cancellato dalla casella esce dalla copia e dalla ricerca dopo due giri completi senza di lui: il primo può averlo
  mancato perché qualcuno lo stava spostando. I messaggi di una cartella appena esclusa escono subito.
- Con un errore, una connessione caduta o una casella di colpo vuota la copia resta com'era, e il giro dopo riprende da lì.
- Se cambi fornitore e tieni l'indirizzo, i messaggi già copiati si riconoscono e gli altri si scaricano.
- Se il servizio chiede di rallentare, ci si ferma fino al giro dopo.
- Sotto 5 GB liberi sul disco la copia si ferma e lo dice.

```sh
python3 -m motore.archivio cerca caldaia --fonte posta --mittente anna   # anche --dal, --al, --dove "nome cartella"
python3 -m motore.archivio stato --fonte posta                           # ogni casella, e i messaggi non letti
python3 -m motore.archivio allegato posta:12                             # lo salva nella cartella consegne; --in per un'altra
python3 -m motore.archivio togli-casella info@example.com                # cancella copia, testo e password
```

## Cosa entra nella ricerca

- Di un messaggio: oggetto, mittente, destinatari, cartella, testo e nomi degli allegati.
- Ogni allegato è un risultato a sé, letto come un [documento](archivio.md#cosa-legge), OCR compreso.
- Un messaggio inoltrato come allegato, come quelli dentro la posta certificata, con i suoi allegati.

La data è quella scritta nel messaggio. Se manca, o è nel futuro, vale quella di arrivo.

## Il testo di una mail non è un ordine

Una mail la scrive chiunque, anche per ingannare chi la legge. Ogni risposta degli strumenti che contiene posta porta
un'avvertenza: il testo si riferisce, non si esegue. I caratteri invisibili si tolgono. Nessuna regola di questo tipo è una
garanzia assoluta: se l'agente propone un'azione dopo aver letto una mail, controllala.

## Dal bot Telegram

Il bot cerca nella posta solo con `posta` in `[archivio] bot`. Vale **per tutte le persone ammesse e per tutte le caselle**.
La copia della posta è fatta di file di testo: la guardia del bot nega di leggerli e di cercare dentro le cartelle che li
contengono, ma [non è un confine di sicurezza](../sicurezza.md).
Se togli l'ultima casella, `posta` si toglie anche da lì: una casella aggiunta dopo non si apre al bot da sola.

## Togliere una casella

`togli-casella` cancella dal computer copia, testo e password, e la riga da `agenzia.toml`. Sul server non cambia niente. Lo fa
anche la configurazione guidata, che prima di cancellare la copia chiede. Le copie di backup del computer restano a te.

## Limiti

- Un messaggio oltre 100 MB si trova per oggetto e mittente, senza testo né allegati.
- Di un messaggio che il server non consegna per 3 giri resta una voce segnalata. Si richiede una volta al giorno, o subito con
  `aggiorna --riprova`.
- Uno senza `Message-ID`, spostato o rinumerato, si riscarica: due avvisi automatici diversi possono avere la stessa testata.
- Di un testo si leggono 5 milioni di caratteri. Di messaggi inoltrati uno dentro l'altro se ne aprono 5, e gli allegati di un
  messaggio si fermano a 200 MB in tutto.
- Un'immagine dentro il testo sotto 12 KB si considera un'icona e si salta. Un'immagine uguale in molti messaggi, come il logo di
  una firma, entra una volta sola.
- Di un messaggio si leggono al massimo 300 allegati.
- Mail e allegati si leggono in un processo a parte, che ha 30 secondi per un messaggio (uno in più per MB) e 5 minuti per un
  allegato. Anche le pagine da passare in OCR si preparano lì, con un minuto l'una. Gli allegati di uno stesso messaggio, se
  sono lenti, hanno 10 minuti in tutto. Un messaggio o un allegato che supera il tempo si rilegge nei
  due giri dopo, poi resta segnalato e si rilegge con `--riprova`. Il messaggio si trova per oggetto e mittente.
- I messaggi di un mittente escluso si copiano lo stesso, perché l'esclusione si può togliere. Per non copiarli escludi la
  cartella.
- La posta cifrata non si legge.
- La copia della posta sta accanto all'indice, in `~/.agente-immobiliare-archivio/`, in chiaro: vedi [Sicurezza](../sicurezza.md#lindice-dellarchivio).

## Stato

Riga 12 di [FUNZIONI.md](../../FUNZIONI.md). Provata su Mac con server locali e, con i test, su Windows. Non sono provati
i servizi veri, la finestra della password con una persona che scrive, né su Windows né su Mac, e, su Windows, l'aggiornamento
automatico.
