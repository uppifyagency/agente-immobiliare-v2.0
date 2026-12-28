# Mappa del Tavolare FVG per l'agente

Riferimento per leggere il Tavolare (`tavolare.regione.fvg.it/interrogazioni/app/`) dalla stessa API che usa l'app.
Fonti: il codice dell'app (`main.3d24aff9d5ce0d646afe.bundle.js`, Angular) e le chiamate fatte da un
Chrome collegato. Ogni voce dice se è **provata** (chiamata fatta, risposta vista) o **dal codice** (letta nel
JavaScript, mai chiamata).

Regole: solo lettura; 3 secondi fra una pratica e l'altra, nessun tetto giornaliero; le risposte restano sul
computer dell'agenzia nella cartella di lavoro (`tavolare/` dentro `[cartelle] lavoro` di
`agenzia.toml`); i dati del Tavolare restano fuori da Delera.

## 1. Accesso

- Login: SPID della persona dell'agenzia indicata nella configurazione (`[tavolare] persona_spid` di `agenzia.toml`), su
  LoginFVG. La sessione SPID dura meno di un'ora; il token JWT
  (`interrogazioniJwtToken`) vale 7 giorni. **Provato.**
- Il token sta in un cookie di sessione e l'app lo legge dalla `sessionStorage` della singola tab.
  `motore.portali.tavolare.entra` lo prende dal Chrome o dalla cassaforte del computer (`motore.portali.segreti`:
  DPAPI su Windows, Portachiavi su macOS) e lo mette nella tab dell'agente. **Provato.**
- Ogni chiamata: `GET|POST https://tavolare.regione.fvg.it/interrogazioni/api/v1/<percorso>`, con intestazioni
  `Authorization: Bearer <jwt>` e `Interrogazioni-Profilo-Id: <sessionStorage.interrogazioniProfileId>`.
  Esiste anche `Interrogazioni-Visura-Pubblica`, non usata. **Provato.**
- Le chiamate partono con `fetch` dalla tab del Tavolare aperta dal ponte nel Chrome dell'agenzia: stesso IP, stesso
  profilo dell'app. Mai da un altro computer.
- Token scaduto: serve un nuovo login SPID di una persona. L'agente avvisa, non lo fa.

## 2. Sezioni dell'app

| Rotta | Cosa |
|---|---|
| `giornale/domande-view` | elenco delle domande (risultato di ogni ricerca del Giornale) |
| `giornale/domanda-detail-view` | dettaglio di una domanda |
| `giornale/documento-view` | documenti ante 1999 |
| `indici/partite-view`, `indici/partite-section-view` | Indici tavolari: partite e loro contenuto |
| `amministrazione/gestione-profili` | profili dell'utente (non toccare) |

Libro maestro e piani ottocenteschi si aprono in un visualizzatore esterno (`applicazione/libromaestro`,
`applicazione/pianotavolari`).

## 3. Ricerche del Giornale per atti tavolari

Tutte chiamano `GET domande` con parametri diversi, più `pageNumber` (da 0) e `pageSize`. Le date sono in
**millisecondi** Unix (l'app le converte da `gg/mm/aaaa`). La risposta è una pagina:
`content[]`, `totalElements`, `last`.

| Ricerca nell'app | Parametri | Stato |
|---|---|---|
| **per oggetto** (tipo di atto) | `idUfficio`, `dataPresentazioneDal`, `dataPresentazioneAl`, `idTipoRichiesta`, `idTipologiaRichiesta` | **provata** |
| per giornale numero | `idUfficio`, `dalNumeroGiornalNumero`, `dalAnnoGiornalNumero`, `alNumeroGiornalNumero`, `alAnnoGiornalNumero` | dal codice |
| per data | `idUfficio`, `tipoDomanda`, `dataPresentazioneDal/Al`, `dataAccoglimentoDal/Al`, `dataEseguitaNotificaDal/Al`, `dataConclusioneIscrizioneDal/Al` | dal codice |
| per partita tavolare | `idUfficio`, `idComuneCatastale`, `tipoPartita`, `numeroPartita`, `idTipoImmobile` | dal codice |
| per particella catastale | `idUfficio`, `idComuneCatastale`, `numeroParticella`, `subnumeroParticella`, `idTipoImmobile` | dal codice |
| per soggetti | prima `GET personeFisiche` o `personeGiuridiche`, poi le domande della persona | dal codice |
| documenti ante 1999 | `GET documenti` con `ufficioGN`, `annoGN`, `numeroGN` | dal codice |

Altre: `GET domanda/gn` (una domanda dal numero GN), `GET report/domande` (stessi parametri, stampa).

### Valori fissi (elenchi, **provati**)

- **Uffici**: gli `idUfficio` dei 6 uffici attivi sono in `motore.portali.giornale.UFFICI` (Cormons è soppresso).
  L'ufficio dell'agenzia viene dalla configurazione (`[tavolare] ufficio` di `agenzia.toml`) o da `--ufficio`.
- **Tipi di richiesta**: `A` annotazione, `I` intavolazione, `P` prenotazione, `T` trasposizione.
- **Tipologie** (164 voci, `GET` della lista tipologie dell'app). Quelle utili:

| Cosa cerchiamo | Tipo | Tipologia | Stato |
|---|---|---|---|
| pignoramento | `A` | `569` pignoramento | **provato** |
| pignoramento cancellato | `A` | `618` cancellazione di pignoramento | dal codice |
| avviso di esecuzione immobiliare | `A` | `552` | dal codice |
| compravendita, successione | `I` | `1` proprietà | **provato** (sezione 7bis): stessa tipologia; si distinguono solo leggendo la Domanda |
| usufrutto (nuda proprietà) | `I` | `8` usufrutto | da verificare |
| ipoteca | `I` | `4` ipoteca | dal codice |
| eredità giacente | `A` | `593` | dal codice |

## 4. Una domanda: `GET domanda/{id}` (**provato**)

L'elenco della ricerca dà già GN, stato e decreti; soggetti, partite e documenti arrivano solo dal dettaglio.

| Campo | Contenuto | Colonna del foglio pignoramenti |
|---|---|---|
| `numeroGN`, `annoGN`, `presentato` (ms) | numero e data di presentazione | GN, Data |
| `statoDomanda` | decretata, notificata, in istruttoria, ritirata… ; `flagDomandaEseguita` | Stato, Priorità |
| `controparti[]` | contro chi: codice fiscale, cognome, nome, data e luogo di nascita, sesso | Debitore, C.F., età |
| `ricorrenti[]` | chi chiede: denominazione, codice fiscale, città | Creditore |
| `oggetti[]` | tipo e tipologia dell'atto | (filtro) |
| `partite[]` | comune catastale, tipo e numero di ogni partita tavolare | Zona, N.Partite |
| `decreti[]` | data di accoglimento, esito (ACCOLTO), giudice | data del decreto |
| `documentiDomanda[]` | Domanda, Decreto, Titolo: `numeroDocumento`, `idVersione`, `gn`, `flagRiservato` | (per il PDF) |

## 5. I documenti: `GET documentoDownload?idCopia=&idVersione=&gn=` (**provato**)

- I valori vengono da `documentiDomanda[]` (`numeroDocumento`, `idVersione`, `gn`), passati con l'URL encoding.
- Risposta: `application/pdf`. Il Titolo è una **scansione** senza testo. Va letto come immagine: pagine renderizzate in PNG con pypdfium2 e lette da Claude.
- Il **Titolo** (atto di pignoramento) contiene, provato: importo del credito (verificato sul foglio), residenza del debitore, descrizione dell'immobile (piano, via e numero civico, particella catastale,
  quota). È la fonte di Importo, Piano e indirizzo.

## 6. Indici tavolari (dal codice, mai chiamati)

| Chiamata | A cosa serve |
|---|---|
| `GET indici/persone/{codiceFiscale}` | le partite di una persona: gli immobili intestati a lei |
| `POST indici/persone`, `POST indici/beni`, `POST indici/partite` | ricerca di partite per persona, bene o numero |
| `indici/partite/{partita}` | contenuto di una partita (foglio) |
| `GET comuniCatastali`, `GET tipiImmobili` | elenchi fissi per le ricerche |

## 7. Flusso settimanale dei pignoramenti

1. `entra`: token valido, altrimenti avviso alla persona del login SPID e stop.
2. Ricerca per oggetto: l'ufficio dell'agenzia, `A`/`569`, presentate nella settimana. Una pagina da 50 basta
   (in caso contrario si leggono le pagine successive).
3. Per ogni GN nuovo: `domanda/{id}`, poi il PDF del Titolo, letto come immagine.
4. Per i GN già nel foglio con stato ALTA o MEDIA: rileggere lo stato, che cambia nel tempo.
5. Righe del foglio con le 19 colonne, la priorità dallo stato (vedi `metodo-pignoramenti.md`), età, indirizzo e
   piano dal Titolo.
6. Pausa fra le chiamate. Nessuna chiamata fuori dalla lettura.

Comandi: `python -m motore.portali.giornale raccogli` e `foglio` (dalla cartella del plugin). Provati dal vivo su Windows.

## 7bis. Compravendite e successioni (**provato**)

- **Cosa comprendono.** Tutti i passaggi di proprietà: compravendite, successioni, donazioni, divisioni e trasferimenti giudiziali.
- **Nessuna tipologia le separa.** Le 164 tipologie hanno per l'eredità solo annotazioni (`593` eredità giacente,
  `572` revoca del certificato di eredità). Compravendita e successione sono entrambe `I`/`1` proprietà.
- **L'API non dice il titolo.** Nell'elenco `titoli` e `oggetti` sono vuoti. Nel dettaglio `titoli` è vuoto,
  `oggetti` dice solo il diritto (proprietà, a volte abitazione o cancellazione di abitazione), la controparte ha
  nome, nascita ed `estremi` (nome e nascita in una riga), senza data di morte. Documenti: Domanda, Decreto, Titolo;
  «Titolo (N)» nella descrizione è il numero di pagine.
- **La Domanda è una scansione**, senza testo, di 1-2 pagine. Il titolo dell'atto sta dopo «sulla base» o «in base»,
  in prima pagina o in quella dopo.
- **I segnali dell'API non bastano** (cognomi uguali, età della controparte): non validati, non usarli come filtro.

**Costo per distinguerle:** 1 dettaglio, 1 PDF della Domanda e 1 o 2 pagine lette come immagine per atto.
Comando: `python -m motore.portali.giornale raccogli --corsia proprieta --dal 01/02/2051 --al 01/03/2051` salva dettagli
e Domande nella cartella `proprieta`, accanto a `pignoramenti`; poi si leggono le pagine `<GN>-Domanda-p1.png` e `-p2.png`.

**Giro provato dal vivo su Windows:** OCR del sistema (`strumenti/ocr_windows.ps1`; su macOS
`strumenti/ocr_mac.swift`), classificazione con `strumenti/classifica_domande.py`, le voci «da leggere» lette a vista
da Claude, poi revisione avversaria a campione (`strumenti/revisione_ocr.py domande`).

## 8. Da verificare

1. Compravendite e successioni: fatto (sezione 7bis).
2. Usufrutto e indici per persona.
3. Lettura del Titolo su più atti: importo sempre in prima pagina? formati diversi fra avvocati?
4. Il dettaglio di un atto ritirato o in istruttoria: quali documenti ha.
