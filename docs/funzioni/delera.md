# CRM Delera

<img src="../img/delera.svg" alt="Una frase sposta un'opportunità da Visita a Trattativa e crea una nota e un appuntamento" width="720">

L'agente legge e scrive il CRM Delera dell'agenzia attraverso l'API, con il PIT salvato sul computer e la location
di `agenzia.toml`. Le istruzioni sono nella skill `delera`. Ogni chiamata passa da `plugin/strumenti/delera.py`.

## Cosa chiedere

- «Chi è il cliente Dora Esempio? Cosa abbiamo fatto con lui?»
- «Sposta Livia Esempio in trattativa.»
- «Aggiungi una nota a Nino Esempio: mandare la planimetria.»
- «Fissa una visita martedì alle 10 con Remo Esempio nel calendario di Prova.»
- «Crea la scheda Immobile di via Rose 14: bilocale, 61 m², terzo piano, classe C.»
- «Cosa ho in agenda questa settimana?»
- «Quante trattative aperte abbiamo?»

## Cosa copre

| Area | Lettura | Scrittura |
|---|---|---|
| Contatti, tag, note, attività | sì | sì |
| Opportunità e fasi delle pipeline | sì | sì |
| Appuntamenti e calendari | sì | sì |
| Schede Immobile e collegamenti con i contatti | sì | sì |
| Conversazioni e messaggi | sì | sì, vedi i limiti |
| Utenti e campi personalizzati | sì | no |
| Workflow | sì | no |

## L'oggetto Immobile

Le schede Immobile sono un oggetto personalizzato di Delera. La configurazione guidata controlla che esista con i
campi degli annunci e i collegamenti con i contatti. Se manca, lo crea: solo la struttura, nessun dato.

```sh
python3 strumenti/delera.py immobile stato
python3 strumenti/delera.py immobile cerca "via Rose"
```

## Comandi utili

Dalla cartella `plugin/`:

```sh
python3 strumenti/delera.py mappa
python3 strumenti/delera.py api GET /users/ -q locationId=_LOCATION_
python3 strumenti/delera.py lotto chiamate.jsonl
```

- `mappa` legge utenti, pipeline con le fasi, calendari, oggetti, campi e collegamenti. L'agente prende gli id da lì.
- `api` fa una chiamata. `_LOCATION_` diventa l'id della location.
- `lotto` fa tante chiamate in fila, una per riga, e si ferma al primo errore.

## Cosa chiede prima di fare

Creare, modificare, spostare di fase, aggiungere note, attività, tag, appuntamenti e collegamenti partono subito.
Poi l'agente rilegge il record e dice cosa è cambiato.

L'agente chiede una conferma esplicita in chat prima di queste azioni:

- ogni eliminazione (`DELETE`);
- ogni `lotto`, cioè le scritture in blocco;
- ogni messaggio a un cliente (SMS, mail, WhatsApp). Prima scrive il testo esatto e il destinatario.

Dopo un no non riprova per altre strade.

## Limiti

- **Messaggi ai clienti.** Non sono provati dal vivo, perché la prova manderebbe un messaggio vero.
- **Ricerca lenta.** La ricerca di Delera vede un record nuovo dopo 5-15 secondi. L'agente rilegge per id.
- **Workflow.** L'API pubblica di Delera li legge e basta. Per scriverli serve l'editor di Delera, con una persona.
- **Una location sola**, quella di `agenzia.toml`.

## Stato

Riga 6 di [FUNZIONI.md](../../FUNZIONI.md). Provata dal vivo su Windows. Nel core: i test su un Delera
finto in locale e, dal vivo su una location di prova, `strumenti/prova_delera.py` dal contatto all'appuntamento, senza
dati di prova rimasti alla fine.
