# Giro settimanale del Tavolare FVG

Da `plugin/`, con lo stesso Python, utente e file di agenzia del ponte Chrome. Tieni configurazioni, registri e
documenti fuori dal repository. Il giro legge il Tavolare e non modifica il CRM.

## Prima configurazione

Salva un file locale `giro.json`. Questo esempio produce solo file locali e non invia notifiche.

```json
{
  "uffici": ["Gorizia", "Monfalcone"],
  "inizio": null,
  "drive": null,
  "destinatari": [],
  "resoconto": []
}
```

- Usa i nomi degli uffici della skill Tavolare. La prima raccolta delle proprietà copre gli ultimi sette giorni
  e lo stesso intervallo di cinque anni prima. Per partire prima, imposta `inizio` nel formato AAAA-MM-GG.
  I giri successivi riprendono dall'ultimo giorno incluso per ciascun ufficio e periodo. Le pratiche sono
  identificate da ufficio e GN. I pignoramenti vengono riletti dal primo gennaio per aggiornare gli stati.
- Per la consegna imposta `drive` con l'ID della cartella riservata dell'agenzia e configura il connettore
  Google Drive di Claude Code. Il giro chiede al connettore di caricare o aggiornare i tre Excel senza
  cambiare i permessi. Prima di inviare i link controlla che siano tornati tre ID distinti per i file attesi.
- `destinatari` riceve gli avvisi SPID e i link Drive. `resoconto` riceve i conteggi o la segnalazione di errore.
  Inserisci gli ID Telegram come stringhe, solo tra gli ammessi in `agenzia.toml`. Il token resta nella
  cassaforte del sistema. Con liste vuote non parte alcun messaggio.

## Comandi

Sostituisci `giro.json` con il percorso del file. Puoi indicare il file di agenzia con `--agenzia PERCORSO`.

```sh
python -m motore.giro prova giro.json
python -m motore.giro raccogli giro.json
python -m motore.giro applica giro.json --letture letture.json
python -m motore.giro fogli giro.json
```

`prova` verifica il login nel Chrome. `raccogli` legge le pratiche e usa OCR italiano locale su Windows o
macOS. Nella cartella di lavoro, `giro-tavolare/` contiene stato, `raccolta-pignoramenti.json` e `settimana.json`.
Per la revisione manuale segui le indicazioni sui Titoli della skill e leggi le Domande dubbie dalle immagini.
Esempio di `letture.json` per `applica` dopo la lettura di una Domanda già raccolta

```json
{"Gorizia|99-2051": "successione"}
```

`fogli` elabora i dati già presenti senza raccogliere o inviare. Nelle consegne, sotto `tavolare/AAAA-MM-GG/`,
trovi pignoramenti, successioni e compravendite. Verifica le informazioni e le autorizzazioni prima di usare i
recapiti. Nessun comando contatta le persone dei fogli.

## Automazione

```sh
python -m motore.giro completo giro.json
python -m motore.giro installa giro.json
```

`completo` usa Claude Code per leggere le scansioni e far verificare un campione in sessioni separate.
Richiede quindi che l'agenzia abbia autorizzato l'elaborazione dei documenti con Claude. Il resoconto
dettagliato resta in `giro-tavolare/resoconto.txt`. Se la revisione è incompleta, controlla il resoconto
e le immagini prima di riprendere. Un nuovo giro nella stessa giornata aggiorna gli stessi file.

Dopo due rifiuti del login a due minuti di distanza, il giro completo chiede SPID ai destinatari e riprova
ogni quarto d'ora per dieci ore. Senza destinatari si ferma. Per provare solo la richiesta usa
`python -m motore.giro simula giro.json`. Questo invia messaggi reali ai soli destinatari del resoconto,
simula il rifiuto iniziale e verifica il rientro senza raccogliere.

`installa` registra su Windows l'attività `AgenteImmobiliare-GiroTavolare` del lunedì alle 06:00, con utente
collegato. Verifica prima che non ci sia già un altro giro attivo e che i percorsi siano stabili.
Per disattivarla usa Utilità di pianificazione. Su Mac pianifica il comando completo con launchd dalla cartella
del plugin. I dati di un'installazione precedente non vengono migrati automaticamente.
