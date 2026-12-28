<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/tema/hero-scuro.svg">
    <img src="docs/img/tema/hero-chiaro.svg" alt="agente-immobiliare: una richiesta in italiano entra nell'agente, che cerca su 13 portali, tiene il CRM Delera, prepara gli annunci, legge il Tavolare e risponde da Telegram; l'ultimo clic resta a una persona" width="100%">
  </picture>
</p>

<h3 align="center">Un collaboratore in più per l'agenzia immobiliare: cerca case su 13 portali, tiene il CRM Delera, prepara gli annunci, legge il Tavolare e risponde da Telegram.</h3>

<p align="center">
  <a href="#installa-in-cinque-passi"><b>Installa</b></a> ·
  <a href="#funzioni"><b>Funzioni</b></a> ·
  <a href="docs/README.md"><b>Documentazione</b></a> ·
  <a href="FUNZIONI.md"><b>Cosa è provato</b></a> ·
  <a href="docs/sicurezza.md"><b>Sicurezza</b></a>
</p>

<p align="center">
  <img alt="Plugin di Claude Code" src="https://img.shields.io/badge/plugin-Claude%20Code-c4572e">
  <img alt="Python 3.10 o più recente" src="https://img.shields.io/badge/python-3.10%2B-1f7a6d">
  <img alt="macOS e Windows" src="https://img.shields.io/badge/sistema-macOS%20%C2%B7%20Windows-5f6b78">
  <img alt="Lingua italiana" src="https://img.shields.io/badge/lingua-italiano-a86a12">
</p>

agente-immobiliare è un plugin di [Claude Code](https://claude.com/claude-code) per le agenzie partner del CRM
Delera. Gira sul computer dell'agenzia, con il Chrome dell'agenzia. Una persona scrive in italiano cosa le serve.
L'agente usa i portali, il CRM e il Tavolare come un collaboratore attento.

Le azioni che non si possono annullare restano a una persona. L'agente non salva gli annunci, non pubblica e dal
telefono non elimina nulla senza una conferma.

## Funzioni

### Cerca case su 13 portali e unisce i doppioni

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/tema/ricerca-scuro.svg">
  <img src="docs/img/tema/ricerca-chiaro.svg" alt="Una richiesta diventa filtri per ogni portale; due annunci della stessa casa diventano una scheda con due link" width="720">
</picture>

L'agente sceglie i portali, scrive i filtri che ognuno accetta e legge gli annunci. La stessa casa pubblicata su più
portali può essere riconosciuta dall’indirizzo, dal testo e dal riferimento dell’agenzia. Su Immobiliare.it,
idealista e Casa.it l’agente confronta anche le foto di copertina. Conserva tutti i link e segnala i casi
dubbi. Le aste stanno in una sezione a parte.

> «Il cliente cerca un bilocale a Bologna, massimo 170.000 euro, con terrazzo.»

immobiliare, idealista, casa.it, wikicasa, subito, bakeca, cercacasa, casadaprivato, tuttocasa, gate-away,
properstar, astalegale, astegiudiziarie. [Come si usa](docs/funzioni/ricerca.md)

### Usa Chrome come una persona

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/tema/chrome-scuro.svg">
  <img src="docs/img/tema/chrome-chiaro.svg" alt="Claude Code, ponte e estensione; i campi del modulo ricevono gli eventi input, change, blur e keyup; la guardia blocca il clic su Salva" width="720">
</picture>

Un ponte (native messaging) collega Claude Code a un'estensione di Chrome che lavora nella pagina con userScripts.
Quando scrive in un modulo, l'agente manda gli eventi che la pagina ascolta: `input`, `change`, `blur`, `keyup`.

> «Il ponte con Chrome funziona?»

[Come funziona](docs/funzioni/chrome.md)

### Tiene il CRM Delera

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/tema/delera-scuro.svg">
  <img src="docs/img/tema/delera-chiaro.svg" alt="Una frase sposta un'opportunità da Visita a Trattativa e crea una nota e un appuntamento" width="720">
</picture>

Contatti, note, attività, tag, opportunità e fasi, appuntamenti, conversazioni e schede Immobile, dall'API di
Delera. Ogni scrittura si rilegge. Eliminazioni e messaggi ai clienti chiedono conferma.

> «Sposta Livia Esempio in trattativa e fissa la seconda visita martedì alle 10.»

[Come si usa](docs/funzioni/delera.md)

### Prepara gli annunci, con un revisore

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/tema/annunci-scuro.svg">
  <img src="docs/img/tema/annunci-chiaro.svg" alt="La scheda Immobile riempie i moduli di Getrix e idealista; un revisore separato controlla; il clic su Salva resta a una persona" width="720">
</picture>

Dalla scheda Immobile di Delera l'agente compila i moduli di Getrix e idealista. Una seconda sessione di Claude
controlla la pagina compilata, campo per campo. Su subito lavora nelle aree riservate. Il clic che salva è di una
persona.

> «Prepara l'annuncio di via Rose 14 su Getrix.»

[Come si usa](docs/funzioni/annunci.md)

### Legge il Tavolare e aggiorna il foglio dei pignoramenti

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/tema/tavolare-scuro.svg">
  <img src="docs/img/tema/tavolare-chiaro.svg" alt="Login SPID di una persona, token cifrato sul computer, pratiche dal Giornale tavolare, foglio Excel con priorità" width="720">
</picture>

Per il Friuli Venezia Giulia. Una persona fa il login SPID e il token resta cifrato sul computer per 7 giorni.
L'agente legge le pratiche e riscrive il foglio Excel dei pignoramenti, tenendo le note delle persone.

> «Aggiorna i pignoramenti e dimmi quali pratiche sono diventate ad alta priorità.»

Con il [giro settimanale](plugin/skills/tavolare/references/giro.md) puoi riunire più uffici e seguire successioni
e compravendite di cinque anni prima, ognuna nel suo foglio.

[Come si usa](docs/funzioni/tavolare.md)

### Cerca nei documenti, nei calendari e nella posta dell'agenzia

Un indice sul computer dell'agenzia tiene il testo di PDF, scansioni, foto, file Office e appuntamenti. Le scansioni le
legge l'OCR del sistema operativo, senza servizi esterni. La risposta porta il percorso, la data e un estratto. I file che
non si leggono vengono segnalati, mai saltati in silenzio. Le caselle di posta con IMAP si copiano in sola lettura, allegati
compresi.

> «In quali documenti si parla di servitù di passaggio?»
>
> «Trova la mail con il preventivo della caldaia.»

[Come si usa](docs/funzioni/archivio.md) · [La posta](docs/funzioni/posta.md)

### Si configura con una guida

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/tema/configura-scuro.svg">
  <img src="docs/img/tema/configura-chiaro.svg" alt="Il terminale della configurazione guidata: domande, prove voce per voce, tabella finale" width="720">
</picture>

Un comando fa le domande, prova ogni voce e scrive `agenzia.toml`. PIT e token non compaiono sullo schermo e non
finiscono nel file. Rilanciarla corregge una voce senza rifare il resto.

> «È tutto pronto?»

[Come si usa](docs/funzioni/configurazione.md)

### Risponde da Telegram, con conferma

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/tema/bot-scuro.svg">
  <img src="docs/img/tema/bot-chiaro.svg" alt="Chat con il bot: una nota parte subito; per eliminare il bot chiede la spunta" width="720">
</picture>

Le persone ammesse scrivono al bot dell'agenzia dal telefono. Le richieste normali partono subito. Per eliminare e
per scrivere a un cliente il bot chiede una spunta. Una guardia nega i comandi pericolosi.

> «Scrivi una nota sulla scheda di Livia Esempio: preferisce essere chiamata dopo le 18.»

[Come si usa](docs/funzioni/bot-telegram.md)

## Installa in cinque passi

Servono macOS o Windows, [Claude Code](https://claude.com/claude-code), Google Chrome e Python 3.10 o più recente.
Circa 30 minuti.

1. Prepara l'id della location Delera e un PIT con gli accessi elencati nella [guida](docs/installazione.md#prima-di-iniziare).
2. Scarica il plugin e installa le librerie.
3. Lancia la configurazione guidata dalla cartella `plugin/`.
4. Carica l'estensione in `chrome://extensions`, una volta sola.
5. Apri Claude Code con il plugin e chiedi «è tutto pronto?».

```sh
git clone https://github.com/uppifyagency/agente-immobiliare-v2.0.git
cd agente-immobiliare-v2.0
python3 -m pip install -e .
cd plugin
python3 -m motore.configura
cd ..
claude --plugin-dir plugin
```

Su Windows scrivi `py` al posto di `python3`. Su Mac, prima di aprire Claude Code, scegli il Python del server come dice il
[passo 1 della guida](docs/installazione.md#1-installa-i-programmi). La guida completa, con il passo dell'estensione e l'aggiornamento, è
in [docs/installazione.md](docs/installazione.md).

<details>
<summary><b>Requisiti nel dettaglio</b></summary>

| Cosa | Versione | A cosa serve |
|---|---|---|
| macOS o Windows | provati entrambi in parte: cosa manca su ciascuno è in [FUNZIONI.md](FUNZIONI.md) | il computer dell'agenzia |
| Claude Code | con il login normale (`claude auth login`) | l'agente |
| Google Chrome | recente; le prove usano Chrome 158 | portali, annunci, Tavolare |
| Git | recente | scaricare e aggiornare il plugin |
| Python | 3.10 o più recente | il plugin e il server MCP |
| [Bun](https://bun.sh) | solo per il bot Telegram | il plugin Telegram di Claude Code |
| Delera | una location e un PIT | il CRM |

</details>

## Come è fatto

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/tema/architettura-scuro.svg">
  <img src="docs/img/tema/architettura-chiaro.svg" alt="Chi chiede (Claude Code, Telegram), il plugin (skill, server MCP, strumenti Python), cosa usa (portali, Chrome, API di Delera, cassaforte del computer)" width="720">
</picture>

Tutto gira sul computer dell'agenzia. Il plugin non ha un server suo.

<details>
<summary><b>Le parti del plugin</b></summary>

- **Skill** in `plugin/skills/`. Dicono all'agente come lavorare: `cerca-casa`, `delera`, `annunci`, `tavolare`,
  `archivio`, `configura`, `benvenuto`.
- **Server MCP** in `plugin/server/server.py`. Dà gli strumenti di ricerca: `elenco_portali`, `elenco_filtri`,
  `cerca`, `unisci`, `dettagli`; e quelli dell'archivio: `cerca_archivio`, `leggi_archivio`, `stato_archivio`.
- **Motore e strumenti Python** in `plugin/motore/` e `plugin/strumenti/`. Un client per portale, l'unione dei
  doppioni, Delera, Tavolare, annunci, configurazione, bot.
- **Ponte ed estensione** in `plugin/motore/portali/host.py` e `plugin/estensione/`. Collegano l'agente al Chrome
  dell'agenzia.
- **Guardia del bot** in `plugin/bot/guardia.py`. Legge ogni comando della sessione del bot prima che parta.

La configurazione sta in [`agenzia.toml`](docs/agenzia-toml.md), i segreti nella cassaforte del sistema operativo.

</details>

## Sicurezza

| Regola | Come la fa rispettare il codice |
|---|---|
| I segreti non stanno in chiaro | PIT di Delera, token del Tavolare, token del bot, indirizzi dei calendari e password delle caselle sono cifrati per l'utente del computer: Portachiavi su macOS, DPAPI su Windows. Per il bot, Windows tiene due [copie leggibili senza desktop](docs/sicurezza.md#le-copie-per-il-bot-su-windows). Mai in `agenzia.toml`, in un file `.env` o in chat. |
| Gli annunci non si salvano da soli | Una guardia nella pagina blocca i clic di script su Salva e gli invii del modulo. Il clic finale è di una persona. |
| Il bot chiede prima di eliminare o scrivere a un cliente | La guardia nega i comandi pericolosi. Per le eliminazioni e i messaggi a chi sta fuori dall'agenzia chiede la spunta alle persone ammesse. |
| I portali si leggono senza account | L'agente non chiede credenziali, non aggira CAPTCHA e si ferma al primo blocco. |

Dove vanno i dati e cosa resta a una persona: [docs/sicurezza.md](docs/sicurezza.md).

## Cosa è provato e cosa no

[FUNZIONI.md](FUNZIONI.md) ha per ogni funzione due prove: dal vivo su Windows e nel core di questo repository,
con il file dei test o il comando. Le prove dal vivo su Windows sono state fatte con una versione
precedente, prima di `agenzia.toml`. Quello che nessuna delle due copre si dice.

| Funzione | Stato | Cosa non è provato |
|---|---|---|
| Ricerca su 13 portali | ✅ dal vivo su Windows | gate-away, provato dal vivo solo su Mac |
| Chrome con ponte ed eventi | ✅ dal vivo su Windows | |
| Tavolare, login SPID e token cifrato | ✅ dal vivo su Windows | un riavvio vero di Chrome e il rinnovo dopo la scadenza |
| Foglio dei pignoramenti | ✅ dal vivo su Windows | |
| CRM Delera | ✅ dal vivo su Windows | i messaggi ai clienti |
| Annunci su Getrix e idealista, con revisore | ✅ dal vivo su Windows | subito: provate solo la lettura delle aree riservate e i permessi |
| Bot Telegram con conferma | ✅ dal vivo su Windows | su Mac, la sessione del bot sotto launchd con un token vero; su Windows, la conferma dei messaggi ai clienti e l'avvio con il controllo del login |
| Benvenuto e controllo dell'installazione | ✅ dal vivo su Windows | |
| Configurazione guidata | 🟡 provata su Mac | Windows e il passo Telegram dal vivo |
| Archivio di documenti e calendari | 🟡 provato dal vivo su Mac, con i test anche su Windows | su Windows l'aggiornamento automatico; un calendario di un servizio vero |
| Posta nell'archivio | 🟡 provata dal vivo su Mac, con i test anche su Windows | la finestra della password, su Windows e su Mac; su Windows l'aggiornamento automatico; una casella di un servizio vero |

## Documentazione

| Pagina | Per chi |
|---|---|
| [Installazione](docs/installazione.md) | chi installa, passo per passo |
| [Note di rilascio](docs/note-di-rilascio.md) | chi aggiorna: novità, come aggiornare, cosa non è provato |
| [Riferimento di agenzia.toml](docs/agenzia-toml.md) | chi configura |
| [Le funzioni](docs/README.md#le-funzioni) | chi usa l'agente: cosa chiedere, limiti |
| [Sicurezza e dati](docs/sicurezza.md) | chi risponde dei dati dell'agenzia |
| [Risoluzione dei problemi](docs/problemi.md) | chi assiste l'agenzia |
| [Licenze delle librerie](docs/licenze.md) | chi distribuisce il plugin o aggiunge una libreria |
| [Contribuire](docs/contribuire.md) | chi aggiunge un portale o corregge il codice |

## Test

```sh
python3 -m pip install -e '.[dev]'
python3 -m pytest -q
```

I test non toccano i portali veri, né Delera. Leggono risposte sintetiche in `tests/fixtures/` e usano un CRM
finto in locale. I test degli annunci usano Chrome headless e si saltano se Chrome non c'è.

## Licenza

MIT, Copyright (c) 2026 Uppify Agency. Vedi [LICENSE](LICENSE). Le librerie che usa sono in
[Licenze delle librerie](docs/licenze.md).
