# Contribuire

Ogni modifica arriva con la sua prova. Una funzione si spunta in [FUNZIONI.md](../FUNZIONI.md) solo quando la prova
è stata eseguita e la riga dice il comando e il risultato. Quello che non è provato si scrive come non provato.

## Preparare l'ambiente

```sh
git clone https://github.com/uppifyagency/agente-immobiliare-v2.0.git
cd agente-immobiliare-v2.0
python3 -m pip install -e '.[dev]'
git config core.hooksPath strumenti/hook
python3 -m pytest -q
```

La riga `git config` attiva il controllo dei dati personali prima di ogni push. Va lanciata una volta per ogni clone:
git non la copia da solo. Vedi [Dati personali](#dati-personali-prima-di-ogni-push).

I test girano offline. Leggono risposte dei portali scritte in `tests/fixtures/`, usano un Delera finto in
locale (`tests/delera_finto.py`) e un'estensione finta. I test degli annunci usano Chrome headless e si saltano se
Chrome non c'è.

Le risposte sono sintetiche: le scrive `strumenti/genera_registrazioni.py` da un catalogo di annunci inventati, ambientati
a Bologna. Nessuna viene da una risposta vera.

## Dati personali: prima di ogni push

**Un ramo è pubblico appena parte il push**, anche senza PR. Cancellarlo dopo non basta: il commit resta raggiungibile
con il suo indirizzo e può essere già stato copiato. La difesa vera è quella sul tuo computer. La CI ripete lo stesso
controllo, ma quando si accende i dati sono già fuori: serve ad accorgersene, non a evitarlo.

Con `core.hooksPath` attivo, `git push` si ferma se trova un dato in un file, in una versione intermedia di un file,
nel nome di un file, in un messaggio di commit, nel nome di un ramo o nel messaggio di un tag. A mano:

```sh
python3 strumenti/controlla_dati.py                             # tutti i file, anche quelli non ancora aggiunti
python3 strumenti/controlla_dati.py --commit origin/main..HEAD  # ogni versione e ogni messaggio dei commit nuovi
python3 strumenti/controlla_dati.py --testo pr.md               # il testo della PR, prima di aprirla
```

Il testo della PR non passa da git, quindi l'hook non lo vede: controllalo a mano prima di aprirla o di cambiarla.

Il controllo cerca codici fiscali, partite IVA, IBAN, email, telefoni, IP pubblici, chiavi, password, percorsi con il
nome dell'utente, nomi vietati, e nomi di persone e agenzie nei campi che li contengono. Una credenziale si riconosce dal
nome del campo (password, pass, pwd, token, secret, API key), anche annidato, con un prefisso o un suffisso comune. Il controllo
guarda JSON, HAR, moduli e meta HTML, cookie, indirizzi, file di ambiente e assegnazioni nel codice.

Non trova una credenziale più corta di 4 caratteri, con più di 5 spazi, sotto un nome diverso, in una frase, in uno YAML
senza virgolette, tra gli argomenti di un comando o di una funzione. Lascia passare i segnaposto: un valore con le parole
«prova», «esempio», «finto», «fake», con sei x o con otto zeri di fila. Entra negli HAR (JSON annidato
e base64), negli ZIP, nei file di Office e nei PDF. L'errore dice file, riga e tipo, mai il valore.

Controlla anche autore e committer di ogni commit, e chi crea un tag: serve un indirizzo noreply, perché con il push diventa pubblico.
Quello di GitHub si trova in **Settings, Emails**. Impostalo solo in questo clone:

```sh
git config --local user.email "<id>+<utente>@users.noreply.github.com"
```

### Risposte dei portali: solo quelle del generatore

I file di `tests/fixtures/` non si copiano da un portale e non si correggono a mano. Ogni portale ha un modulo in
`strumenti/sintetiche/` che scrive le sue risposte. Struttura, nomi dei campi e valori enumerati sono quelli del portale.
Prezzi, superfici, distanze, coordinate, date, anni, id, conteggi, vie e nomi vengono da `strumenti/sintetiche/catalogo.py`.

```sh
python3 strumenti/genera_registrazioni.py <portale>    # riscrive le risposte di un portale
python3 strumenti/genera_registrazioni.py --controlla  # dice cosa non torna: file, riga e tipo
python3 strumenti/genera_registrazioni.py --aggiorna   # riscrive la lista dei valori scritti nei moduli
```

Il controllo rigenera le risposte e si ferma in quattro casi:

- un file di `tests/fixtures/` non è identico, byte per byte, a quello generato;
- un modulo scrive di suo un numero o una parola che non è in `strumenti/valori_ammessi.json`. Vale per numeri di
  qualunque lunghezza, soglie tonde e anni compresi;
- un modulo legge un file o importa altro dal catalogo e da poche librerie standard;
- il test di un portale cita un numero da 4 cifre in su, o una strada, che le risposte generate non hanno.

Dopo `--aggiorna` rileggi la differenza della lista, voce per voce: è lì che un valore vero si vedrebbe. Ci stanno solo
nomi di campo, etichette, valori enumerati, luoghi pubblici e numeri strutturali del portale. Se cambi un modulo cambiano
anche i valori attesi nei test: aggiornali leggendo le risposte nuove. Immagini, Excel e PDF non si salvano tra i test: si
creano dentro il test.

Cosa il controllo **non** trova: un nome fatto solo di parole in lista; nel resto del codice e nei documenti, un numero
fino a 5 cifre, un nome di persona o un caso reale raccontato in una frase, e il testo dentro un'immagine. Codice e
documenti vanno riletti a occhio.

Se hai registrato risposte vere per scrivere un modulo, tienile fuori dal repository e confrontale prima del commit:

```sh
python3 strumenti/confronta_registrazioni.py <cartella> <portale>  # valori, combinazioni e ordine degli annunci
python3 strumenti/confronta_testi.py --vere <cartella>             # codice, documenti e test
```

I due comandi dicono solo dove guardare. Un numero corto da solo, come una superficie, esce tra le righe mai guardate:
lo riconosce soltanto chi legge.

- **Nome vietato**: scrivilo in `.git/nomi-vietati.txt`, uno per riga. Il file resta sul tuo computer, quindi la CI non
  controlla questi nomi. Non pubblicarne nemmeno l'impronta: da un nome comune si risale al valore in pochi tentativi.
- **Falso allarme**: usa un valore inventato. Se il valore è pubblico e non è di una persona, come la partita IVA di un
  portale, aggiungi la sua impronta (`--impronta`) a `strumenti/dati_ammessi.json` con il motivo. Mai l'impronta di un telefono o di un codice fiscale:
  si ricostruisce provando tutte le combinazioni.
- **Limite dell'hook**: git usa l'hook della versione che hai sul disco. Su un commit che non ha ancora
  `strumenti/hook/` il push parte senza controllo. `git push --no-verify` lo salta: non usarlo.

Se un dato è già uscito, avvisa i manutentori in privato. Una chiave va revocata subito, prima di pulire la storia.

## Regole del codice

- Python 3.10 o più recente. Il plugin gira dalla cartella `plugin/`, non da un pacchetto installato.
- Nomi, messaggi e commenti in italiano. Un messaggio d'errore dice cosa fare.
- Un client di portale non fa HTTP da solo: chiama `trasporto.get(...)`. Così il test lo fa girare su risposte
  inventate.
- Dopo un blocco antibot il client si ferma. Nessun nuovo tentativo, nessun modo per aggirare il blocco.
- Nessun segreto nel codice, nei test o in `agenzia.toml`. I segreti passano da `plugin/motore/portali/segreti.py`.

## Aggiungere o correggere un portale

Un portale ha quattro pezzi:

| Pezzo | Percorso |
|---|---|
| Client di ricerca | `plugin/motore/clienti/<portale>.py`, con la classe `Client` |
| Mappa dei filtri | `plugin/motore/filtri/<portale>.json`, nella forma di `plugin/motore/filtri/SCHEMA.md` |
| Dettaglio dell'annuncio, facoltativo | `plugin/motore/dettaglio/<portale>.py` |
| Test offline | `tests/clienti/test_<portale>.py` e `strumenti/sintetiche/<portale>.py` |

Il nome del file è il nome del portale. Il registro `plugin/motore/clienti/__init__.py` trova il client da solo.

1. Registra un HAR in Chrome: apri DevTools, scheda **Network**, fai una ricerca sul portale e applica ogni filtro.
   Salva con **Save all as HAR**.
2. Scrivi il client. Imposta `TRASPORTO = "http"` se il portale risponde senza browser, `TRASPORTO = "chrome"` se
   ha una protezione antibot. Elenca le chiavi accettate in `FILTRI`.
3. Scrivi la mappa dei filtri. Usa le chiavi canoniche di `SCHEMA.md` quando il significato coincide.
4. Controlla la mappa:

   ```sh
   python3 strumenti/valida_filtri.py
   ```

5. Scrivi il test offline. Il trasporto finto del test serve le risposte di `tests/fixtures/`. Per capire quali richieste
   servono davvero puoi mettere l'HAR in `tests/fixtures/har/<portale>.har` e lanciare
   `python3 strumenti/riduci_har.py <portale>`. Quel file contiene risposte vere: **non va mai in un commit**.
6. Scrivi `strumenti/sintetiche/<portale>.py`, che imita la struttura di quelle risposte con i valori del catalogo, e
   lancia `python3 strumenti/genera_registrazioni.py <portale>`: il file dell'HAR vero viene sostituito da quello
   inventato. Un portale può mandare password, dati catastali e note interne: non copiarne nessuno. Scrivi nel test i
   valori generati, poi `--aggiorna` e rileggi la lista. Alla fine lancia `python3 strumenti/controlla_dati.py`.

7. Prova il client dal vivo, sul trasporto vero:

   ```sh
   python3 strumenti/banco_live.py <portale>
   ```

8. Prova ogni filtro dal vivo con `python3 strumenti/prova_mappa.py <portale>`, poi segna le voci provate con
   `python3 strumenti/timbra_live.py <portale>`.
9. Controlla che il portale sia completo:

   ```sh
   python3 strumenti/cancello.py <portale>
   ```

   `cancello.py` esce con 0 solo se la mappa è valida, ogni filtro ha una prova dal vivo riuscita, `FILTRI` coincide
   con la mappa e il test offline passa.

10. Aggiungi il dominio del portale a `host_permissions` di `plugin/estensione/manifest.json` se il trasporto è
    `chrome`.

## Documentazione e vetrina

Il README è la pagina di presentazione del repository. README e `docs/` usano gli SVG di `docs/img/`. Il README li mostra con
`<picture>` in due varianti a tema fisso, in `docs/img/tema/`, così seguono il tema scelto su GitHub. Le varianti
non si scrivono a mano. Dopo una modifica a uno SVG:

```sh
python3 strumenti/varianti_svg.py
python3 strumenti/controlla_vetrina.py
```

Il controllo verifica che le varianti siano aggiornate e che ogni SVG sia XML valido, sotto i 30 KB, senza `<script>` e con la regola
`prefers-reduced-motion`. Verifica anche che ogni link relativo di README e `docs/` porti a un file che
esiste, e che non ci siano nomi di agenzie o persone reali. Gira anche dentro `python3 -m pytest -q`.

Scrivi in italiano semplice, frasi brevi, una istruzione per frase. Esempi solo inventati: «Immobiliare Esempio»,
«Anna Esempio», indirizzi e numeri di fantasia.

## Mandare una modifica

1. Crea un ramo da `main`.
2. Fai girare `python3 -m pytest -q`. GitHub ripete i test su Windows e macOS. Su Mac tieni il clone fuori da
   Scrivania, Documenti e Download: lì macOS può bloccare il test che lancia l'aggiornamento dell'archivio con launchd.
3. Aggiorna la riga di [FUNZIONI.md](../FUNZIONI.md): la prova nel core con comando e risultato, e la prova dal vivo su Windows, se c'è. Mai nomi, luoghi, date o
   dettagli di chi la usa.
4. Controlla il testo con `controlla_dati.py --testo`, poi apri una pull request che dice cosa cambia, come l'hai provato e cosa resta da provare.
