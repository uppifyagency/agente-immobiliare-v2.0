# Riferimento di agenzia.toml

`agenzia.toml` contiene la configurazione dell'agenzia. Lo scrive la [configurazione guidata](funzioni/configurazione.md).
Non serve scriverlo a mano.

- Percorso predefinito: `~/agente-immobiliare/agenzia.toml`.
- Altro percorso: variabile d'ambiente `AGENTE_IMMOBILIARE_AGENZIA`.
- Esempio completo e commentato: [agenzia.esempio.toml](../agenzia.esempio.toml).
- Chi lo legge: `plugin/motore/agenzia.py`, e solo lui.

Il file non contiene segreti. PIT di Delera, token del Tavolare, token del bot, indirizzi segreti dei calendari e
password delle caselle stanno cifrati nella cassaforte del computer. Vedi [Sicurezza e dati](sicurezza.md).

## Controlli

`agenzia.py` ferma l'agente con un messaggio che nomina la voce da correggere in questi casi:

- una sezione o una chiave sconosciuta;
- un testo vuoto dove serve un valore;
- un valore del tipo sbagliato, per esempio un numero al posto di un testo;
- un ufficio tavolare che non esiste;
- un portale degli annunci che non esiste;
- una cartella dell'archivio dentro un'altra, o l'indirizzo di un calendario al posto del nome.

Il messaggio inizia con `agenzia.toml:`. Correggi la voce rilanciando la configurazione guidata.

## [agenzia]

Obbligatoria.

| Chiave | Tipo | Obbligatoria | Significato |
|---|---|---|---|
| `nome` | testo non vuoto | sì | Il nome dell'agenzia. |
| `zone` | elenco di testi | no, predefinito `[]` | Città e zone di lavoro. |

## [cartelle]

Facoltativa. Percorsi completi o che iniziano con `~`. Su Windows `~` è la cartella dell'utente.

| Chiave | Predefinito | Contenuto |
|---|---|---|
| `lavoro` | `~/agente-immobiliare` | `ricerche/`, `tavolare/`, `annunci/`, `delera-mappa.json` |
| `consegne` | `<lavoro>/consegne` | I file da mandare o caricare su Drive. |

## [delera]

Obbligatoria.

| Chiave | Tipo | Significato |
|---|---|---|
| `location_id` | testo | Delera > Impostazioni > Profilo dell'attività > Location ID |

## [[utenti]]

Gli utenti della location Delera, una tabella per utente. La configurazione guidata li legge da Delera.

| Chiave | Tipo | Significato |
|---|---|---|
| `nome` | testo | Nome e cognome. |
| `delera_id` | testo | L'id dell'utente in Delera. |
| `ruolo` | `"amministratore"` o `"agente"` | Predefinito `"agente"`. |

## [annunci]

Facoltativa.

| Chiave | Valori | Significato |
|---|---|---|
| `portali` | elenco tra `getrix`, `idealista`, `subito` | I portali su cui l'agenzia pubblica. L'agente lavora solo su questi. |

## [tavolare]

Facoltativa. Senza `ufficio` il Tavolare non si usa.

| Chiave | Valori | Significato |
|---|---|---|
| `ufficio` | Trieste, Gorizia, Monfalcone, Gradisca d'Isonzo, Cervignano del Friuli, Pontebba | L'ufficio tavolare dell'agenzia. |
| `persona_spid` | testo | Chi fa il login SPID. Compare nel messaggio che chiede di rifarlo. |

## [telegram]

Facoltativa. Senza `[telegram]` il bot non c'è.

| Chiave | Predefinito | Significato |
|---|---|---|
| `cartella` | `<lavoro>/bot` | La cartella della sessione del bot, con `consegne/`. |
| `responsabile` | il primo ammesso | Chi fa dal computer quello che il bot non fa. |
| `avvisi` | il responsabile, se è tra gli ammessi, altrimenti il primo ammesso | Nomi di `[[ammessi]]` che ricevono gli avvisi sul bot, per esempio quando manca il login di Claude. |
| `interni` | `[]` | Indirizzi dell'agenzia, o `"@dominio"`, a cui il bot scrive senza conferma. Le `[[caselle]]` ci sono già. Domini come `@gmail.com` non sono accettati. |

Dopo una modifica rilancia la [configurazione guidata](funzioni/configurazione.md): `interni` arriva così alla guardia.

## [[ammessi]]

Chi può scrivere al bot, una tabella per persona.

| Chiave | Tipo | Significato |
|---|---|---|
| `nome` | testo | Nome della persona. |
| `telegram_id` | testo di cifre | Il numero Telegram. Lo dà @userinfobot alla voce `Id`. |

## [archivio]

Facoltativa. Senza `[archivio]` l'agente non cerca in documenti, calendari e posta. Serve almeno una cartella, un calendario o
una casella. Vedi
[Archivio](funzioni/archivio.md).

| Chiave | Predefinito | Significato |
|---|---|---|
| `cartelle` | `[]` | Percorsi completi, o che iniziano con `~`. Entrano tutte le sottocartelle. |
| `escludi` | `[]` | Nomi di cartelle da lasciare fuori, ovunque si trovino. |
| `calendari` | `[]` | I nomi dei calendari. L'indirizzo segreto lo chiede la configurazione guidata e lo salva cifrato. |
| `orari` | `["12:30", "19:30"]` | Quando si aggiorna, ogni giorno, `HH:MM`. |
| `solo_online` | `"segnala"` | File rimasti nel cloud: `"segnala"` li elenca, `"leggi"` li scarica e li legge. |
| `bot` | `[]` | Dove può cercare il bot Telegram: `documenti`, `calendari`, `posta`. Vale per tutti gli ammessi. |

## [[caselle]]

Facoltativa, una tabella per casella di posta. Vuole la sezione `[archivio]`, anche vuota. Vedi
[Posta nell'archivio](funzioni/posta.md).

| Chiave | Predefinito | Significato |
|---|---|---|
| `indirizzo` | obbligatorio | L'indirizzo intero. Dà il nome alla copia sul computer e alla password nella cassaforte. |
| `server` | obbligatorio | Il nome del server IMAP. |
| `porta` | `993` | La porta cifrata, un numero senza virgolette. La 143 si rifiuta. |
| `utente` | l'indirizzo | Il nome per l'accesso, solo se il servizio ne vuole uno diverso. |
| `cartelle_escluse` | spam, cestino e bozze | Nomi o percorsi, come `"Personale"` o `"Clienti/Vecchi"`. `[]` copia tutto. |
| `mittenti_esclusi` | `[]` | Indirizzi o `"@dominio"`. Si copiano ma non si trovano. |

La password non sta qui: la chiede la configurazione guidata.

## Variabili d'ambiente

| Variabile | Predefinito | A cosa serve |
|---|---|---|
| `AGENTE_IMMOBILIARE_AGENZIA` | `~/agente-immobiliare/agenzia.toml` | Un altro percorso per `agenzia.toml`. |
| `AGENTE_IMMOBILIARE_PYTHON` | `python` | L'interprete Python del server MCP. Su Mac va impostata: vedi [Installazione](installazione.md#1-installa-i-programmi). |

## Esempio minimo

```toml
[agenzia]
nome = "Immobiliare Esempio"
zone = ["Bologna", "Imola"]

[delera]
location_id = "abcDEF1234567890ghij"
```
