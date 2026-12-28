---
name: tavolare
description: Aggiorna dal Tavolare FVG il foglio Excel dei pignoramenti dell'ufficio tavolare dell'agenzia (nuove pratiche, stati cambiati, importi, indirizzi) e lo mette nella cartella Google Drive dell'agenzia. Usala anche per successioni e compravendite di cinque anni prima. Usala ogni settimana o quando qualcuno chiede "aggiorna i pignoramenti", "cosa c'è di nuovo al Tavolare", "il foglio dei pignoramenti", "ci sono pignoramenti nuovi?", "quando scade l'accesso al Tavolare?".
---

# Tavolare: il foglio dei pignoramenti

Leggi il Giornale per atti tavolari dalla stessa API che usa l'app del Tavolare, dal Chrome di questo computer, e
rifai il foglio dei pignoramenti sul modello del foglio precedente dell'agenzia. Com'è fatta l'API e cosa è stato
provato: `references/mappa-tavolare.md`, da leggere solo se un passo fallisce in un modo che questa pagina non spiega.
Le regole del foglio: `references/metodo-pignoramenti.md`.

Configurazione: sezione `[tavolare]` di `agenzia.toml`, scritta dalla skill `configura`
(`python -m motore.configura`):

- `ufficio`: l'ufficio tavolare dell'agenzia (Trieste, Gorizia, Monfalcone, Gradisca d'Isonzo, Cervignano del
  Friuli, Pontebba). Senza, passa `--ufficio` a ogni comando.
- `persona_spid`: nome della persona dell'agenzia che fa il login SPID.
- Dettagli, PDF e fogli vanno in `tavolare/` dentro la cartella di lavoro (`[cartelle] lavoro`).

## Giro di più uffici

Per il giro settimanale, le successioni e le compravendite di cinque anni prima segui
[la guida al giro](references/giro.md). Il comando completo gestisce già raccolta, revisione
e consegna configurata. Non ripetere la consegna manuale. Per una richiesta di sola elaborazione usa
`fogli`.

## Regole

- **Solo lettura.** Sul Tavolare non si compila e non si invia niente.
- **Il login SPID lo fa una persona, mai tu.** L'accesso è quello della persona indicata in
  `[tavolare] persona_spid` e vale 7 giorni dal suo login. Il token si salva cifrato per l'utente del
  computer: DPAPI su Windows, Portachiavi su macOS.
- **I dati restano qui.** Dettagli, PDF e fogli stanno nella cartella di lavoro di questo computer e, a fine giro, nella
  cartella Google Drive dell'agenzia. Mai in Delera, mai in chat oltre ai numeri GN.
- **Un errore ferma il giro.** Non rilanciare in ciclo: di' cosa è successo e cosa deve fare una persona.
- **Ogni estrazione dai documenti ha una revisione avversaria**: prima di consegnare importi,
  indirizzi o titoli letti dalle scansioni, lancia `python strumenti/revisione_ocr.py` (sezione 3 e sezione 6).
  Sono sessioni separate di Claude che cercano gli errori sulle immagini. Nel resoconto scrivi quanti errori hanno
  trovato e correggi le voci sbagliate.

Tutti i comandi si lanciano dalla cartella del plugin, due livelli sopra la cartella di questa skill:
`cd <cartella del plugin>` e poi `python -m ...`. Su Mac `python` non c'è: scrivi `python3`. Vale per tutti i comandi di questa skill.

## 1. Controllare l'accesso

Prima di avviare la raccolta occorre la conferma della persona del login SPID per l'uso del suo accesso da parte
dell'agente.

`python -m motore.portali.tavolare stato` dice fino a quando vale il token salvato.

- Scaduto o "nessun token salvato": fermati. Scrivi alla persona del login SPID che serve un suo login su
  https://tavolare.regione.fvg.it/interrogazioni/jsp/login.jsp nel Chrome di questo computer; entro un'ora il token
  viene salvato da solo. Riparti quando te lo dicono.
- Scade entro 24 ore: fai il giro e, alla fine, ricorda il login a quella persona.

`python -m motore.portali.tavolare salva` legge il token dal Chrome subito dopo il login e lo salva; `dimentica` lo
cancella dalla cassaforte del computer.

## 2. Raccogliere

`python -m motore.portali.giornale raccogli` (predefinito: pignoramenti dell'ufficio configurato dal 1°
gennaio a oggi). Apre una scheda sua nel Chrome, cerca gli atti, e per ogni pratica salva il dettaglio e il PDF del
Titolo con le prime pagine in PNG. Apre prima le pratiche nuove, poi rilegge tutte le altre tranne le ritirate, perché lo stato
cambia; non riscarica i PDF che ha già. Ci mette qualche secondo a pratica.

Fra una pratica e l'altra aspetta 3 secondi da solo. Nessun tetto giornaliero; `--massimo N` serve
solo se vuoi spezzare una corsa lunga: la corsa dopo riparte da lì.

Risponde con `aperte_oggi`, `restano_da_aprire`, `nuove`, `stati_cambiati`, `titoli_da_leggere`, `documenti_da_controllare`
e `file_titoli`. I documenti da controllare sono rovinati o incompleti, con il motivo:
dillo con il loro GN, vanno aperti a mano sul portale, e una lettura già fatta va corretta. Restano nell'elenco finché
nella `cartella` c'è il loro PDF: dopo il controllo spostalo nel Cestino, e se la pratica è aperta si riscarica. Se la
raccolta si interrompe, rilanciala una volta: riparte da dove era.

Un altro ufficio: `--ufficio Gorizia` (oppure uno degli altri della lista sopra) lavora in una cartella sua e fa
un foglio suo. Per sapere solo quante pratiche ci sono, senza aprirle:
`python -m motore.portali.giornale conta --dal 01/01/2026` (una ricerca per ciascuno dei 6 uffici).

## 3. Leggere i Titoli

Il Titolo è l'atto di pignoramento scansionato: non ha testo, si legge come immagine. Per ogni GN di
`titoli_da_leggere` guarda con Read le pagine `<GN>-Titolo-p1.png`, `-p2.png`, `-p3.png` nella `cartella` e aggiungi
una voce a `file_titoli` (un oggetto JSON con chiave `"<numero>/<anno>"`, per esempio `"999/2026"`):

```json
{"importo_capitale": 7000.10, "importo_precetto_totale": 7700.20,
 "importo_testo": "le parole esatte da cui prendi l'importo",
 "immobili": [{"pt": "99", "comune_catastale": "Comune di esempio", "via": "Via Prova", "civico": "14",
               "piano": "secondo", "particella": "99/9", "quota": "1/2"}],
 "note": "cosa non torna o manca"}
```

- `importo_capitale`: la somma del titolo esecutivo (decreto ingiuntivo, sentenza, credito da mutuo).
- `importo_precetto_totale`: il totale intimato nel precetto o il credito per cui si pignora. Il foglio usa questo.
- Importi italiani convertiti (1.000,50 diventa 1000.50). Un dato che non c'è nelle pagine è `null`: non dedurlo.
- Ipoteca e importo originario di un mutuo non sono il debito: se sono gli unici numeri, mettili in `note`.
- Atti con più debitori o più immobili: tutti nella lista, nell'ordine dell'atto.

Leggi i Titoli a gruppi di una decina e salva il file dopo ogni gruppo. Poi la revisione avversaria:
`python strumenti/revisione_ocr.py titoli <cartella> <cartella>/titoli-letti.json 20`. Le voci «sbagliato» si
correggono in `titoli-letti.json` dalle immagini, prima di scrivere il foglio.

## 4. Scrivere il foglio

`python -m motore.portali.giornale foglio` (con `--modello <file .xlsx>` per un foglio preciso)

Il modello è l'ultimo `Pignoramenti_<ufficio>_*.xlsx` nella cartella di lavoro dei pignoramenti. Se l'agenzia ha già
un suo foglio tenuto a mano con le stesse 19 colonne, la prima volta passalo con `--modello`; altrimenti si parte da
un modello vuoto. Dal modello il foglio tiene
colori, legenda, guida, telefoni e strategie di contatto scritti dalle persone; il resto viene dal Tavolare. Dove lo
stato è cambiato, la strategia si apre con "⚠ stato cambiato da …: rivedere".

Il foglio ha **una riga per pratica**: «Debitore» è la prima persona fisica, gli altri vanno in «Altri debitori» con
«N. debitori»; lo stesso per i creditori, con «Tipo creditore» (condominio, banca o società, ente, privato). Il foglio
**«Persone»** ha una riga per debitore e pratica, con età e «Anche nei GN» quando la stessa persona compare in altre
pratiche. Telefono, fonte, esito e note del foglio «Persone» li scrivono le persone che chiamano: il foglio nuovo li
riprende dal modello, quindi usa sempre come modello l'ultimo foglio che hanno compilato.

## 5. Consegnare

Carica il file con il connettore di Google Drive nella cartella **Pignoramenti** del Drive
dell'agenzia (creala se non c'è). Se il connettore non c'è, lascia il file dov'è e scrivi il percorso.

Poi rispondi in poche righe:

1. Quante pratiche, quante nuove (con i GN).
2. Gli stati cambiati, prima quelli diventati ALTA: sono le persone da contattare per prime.
3. Gli importi che non tornano con il foglio precedente (colonna Note Importo, "nel foglio precedente").
4. I Titoli assenti, riservati o senza importo.
5. Fino a quando vale l'accesso al Tavolare.

## 6. Compravendite e successioni

Sono intavolazioni della proprietà (`I`, tipologia `1`): in un ufficio grande sono molte ogni mese. Il titolo (compravendita,
successione, donazione…) sta solo nella Domanda scansionata (`references/mappa-tavolare.md`, sezione 7bis).

1. `python -m motore.portali.giornale raccogli --corsia proprieta --dal 01/02/2051 --al 01/03/2051`: dettagli e prime
   2 pagine della Domanda in PNG, nella cartella `proprieta`. Fra una pratica e l'altra aspetta: per più di un mese lancialo
   come attività pianificata.
2. OCR del sistema, senza servizi esterni:
   - Windows: `powershell -NoProfile -ExecutionPolicy Bypass -File strumenti\ocr_windows.ps1 <cartella>
     <cartella>\ocr-2051.json "*-2051-Domanda-p*.png"`
   - macOS: `swift strumenti/ocr_mac.swift <cartella> <cartella>/ocr-2051.json "*-2051-Domanda-p*.png"`
3. `python strumenti/classifica_domande.py <cartella>/ocr-2051.json <cartella>/titoli-2051.json`. Le voci «da
   leggere» guardale a vista (p1 e p2) e aggiorna il titolo.
4. Revisione avversaria: `python strumenti/revisione_ocr.py domande <cartella> <cartella>/titoli-2051.json 15`.

## Cosa non fa ancora

Mq e rendita vengono dal catasto, non dal Tavolare. Se te li chiedono, dillo.
