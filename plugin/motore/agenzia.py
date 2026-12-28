"""La configurazione dell'agenzia: `agenzia.toml`, letto e controllato solo qui.

Il file sta in `~/agente-immobiliare/agenzia.toml`; la variabile d'ambiente AGENTE_IMMOBILIARE_AGENZIA può indicarne
un altro (per esempio per una prova in una cartella temporanea). Lo scrive la configurazione guidata
(`python -m motore.configura`); lo schema commentato è in `agenzia.esempio.toml` nella radice del repo.

I segreti non stanno qui: il PIT di Delera, il token del Tavolare, gli indirizzi segreti dei calendari e le password delle
caselle di posta li tiene `motore.portali.segreti`, cifrati per l'utente del computer.

    agenzia = carica()               # Agenzia, oppure ErroreConfigurazione con cosa correggere
    agenzia.cartella("ricerche")     # sotto la cartella di lavoro, creata se manca
"""
import json
import os
import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - Python 3.10
    import tomli as tomllib

VARIABILE = "AGENTE_IMMOBILIARE_AGENZIA"
PREDEFINITO = Path("~/agente-immobiliare/agenzia.toml")
PORTALI_ANNUNCI = ("getrix", "idealista", "subito")
FONTI_ARCHIVIO = ("documenti", "calendari", "posta")
ORARI_ARCHIVIO = ("12:30", "19:30")
SOLO_ONLINE = ("segnala", "leggi")
PYTHON = "python" if sys.platform == "win32" else "python3"  # il nome da scrivere nei comandi: su macOS `python` non c'è
COMANDO_CONFIGURA = f"{PYTHON} -m motore.configura"


class ErroreConfigurazione(ValueError):
    """Il testo dice quale voce di agenzia.toml correggere, o di lanciare la configurazione guidata."""


@dataclass(frozen=True)
class Utente:
    nome: str
    delera_id: str
    ruolo: str


@dataclass(frozen=True)
class Tavolare:
    ufficio: str
    persona_spid: str


@dataclass(frozen=True)
class Ammesso:
    nome: str
    telegram_id: str


@dataclass(frozen=True)
class Telegram:
    cartella: Path               # la cartella del bot: cwd della sessione, con CLAUDE.md, guardia e consegne/
    responsabile: str            # chi fa dal computer quello che il bot non fa (cancellare file, impostazioni, …)
    ammessi: tuple[Ammesso, ...]
    avvisi: tuple[Ammesso, ...] = ()   # chi riceve gli avvisi sul funzionamento del bot
    interni: tuple[str, ...] = ()      # indirizzi dell'agenzia, o «@dominio»: il bot ci scrive senza chiedere

    @property
    def consegne(self) -> Path:
        """Dentro la cartella del bot: il bot non vede fuori dal suo cwd, e il connettore di Drive carica da qui."""
        return self.cartella / "consegne"


@dataclass(frozen=True)
class Casella:
    indirizzo: str                            # in minuscolo; la password sta in segreti, alla voce segreto_casella(indirizzo)
    server: str
    porta: int
    utente: str                               # quasi sempre l'indirizzo
    cartelle_escluse: tuple[str, ...] | None  # None: spam, cestino e bozze. (): nessuna
    mittenti_esclusi: tuple[str, ...]         # indirizzi o «@dominio»: si copiano ma non si trovano


@dataclass(frozen=True)
class Archivio:
    cartelle: tuple[Path, ...]     # indicizzate con tutte le sottocartelle
    calendari: tuple[str, ...]     # solo i nomi: l'indirizzo ICS sta in segreti, alla voce segreto_calendario(nome)
    orari: tuple[str, ...]         # HH:MM, ogni giorno
    escludi: tuple[str, ...]       # nomi di cartelle da lasciare fuori, ovunque si trovino
    solo_online: str               # "segnala": i file rimasti nel cloud si elencano. "leggi": si scaricano e si leggono
    bot: tuple[str, ...]           # le fonti in cui può cercare il bot Telegram. Vuoto: nessuna
    caselle: tuple[Casella, ...] = ()


def segreto_calendario(nome: str) -> str:
    """La voce della cassaforte con l'indirizzo segreto del calendario: «Visite guidate» -> archivio-ics-visite-guidate."""
    semplice = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode("ascii").lower()
    return "archivio-ics-" + re.sub(r"[^a-z0-9]+", "-", semplice).strip("-")


def segreto_casella(indirizzo: str) -> str:
    """La voce della cassaforte con la password della casella."""
    return "posta-" + indirizzo.lower()


@dataclass(frozen=True)
class Agenzia:
    nome: str
    zone: tuple[str, ...]
    cartella_lavoro: Path
    cartella_consegne: Path
    delera_location: str
    utenti: tuple[Utente, ...]
    portali_annunci: tuple[str, ...]
    tavolare: Tavolare | None
    telegram: Telegram | None = None
    archivio: Archivio | None = None

    def cartella(self, nome: str) -> Path:
        """Una sottocartella della cartella di lavoro (ricerche, tavolare, annunci, …), creata se manca."""
        percorso = self.cartella_lavoro / nome
        percorso.mkdir(parents=True, exist_ok=True)
        return percorso


def percorso() -> Path:
    return Path(os.environ.get(VARIABILE) or PREDEFINITO).expanduser()


def leggi_grezzo(file: Path | None = None) -> dict:
    """Il contenuto del file così com'è, senza controlli: {} se manca. Serve alla configurazione guidata per
    proporre i valori di prima anche quando il file ha un errore."""
    file = file or percorso()
    try:
        return tomllib.loads(file.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def carica(file: Path | None = None) -> Agenzia:
    file = file or percorso()
    if not file.exists():
        raise ErroreConfigurazione(
            f"manca la configurazione dell'agenzia ({file}): dalla cartella del plugin lancia `{COMANDO_CONFIGURA}`")
    try:
        dati = tomllib.loads(file.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as errore:
        raise ErroreConfigurazione(f"{file} non si legge: {errore}. Correggilo o rilancia `{COMANDO_CONFIGURA}`") from None
    return da_dizionario(dati, str(file))


# --- controllo ---

SCHEMA = {
    "agenzia": {"nome", "zone"},
    "cartelle": {"lavoro", "consegne"},
    "delera": {"location_id"},
    "utenti": {"nome", "delera_id", "ruolo"},
    "annunci": {"portali"},
    "tavolare": {"ufficio", "persona_spid"},
    "telegram": {"cartella", "responsabile", "avvisi", "interni"},
    "ammessi": {"nome", "telegram_id"},
    "archivio": {"cartelle", "calendari", "orari", "escludi", "solo_online", "bot"},
    "caselle": {"indirizzo", "server", "porta", "utente", "cartelle_escluse", "mittenti_esclusi"},
}
TABELLE_MULTIPLE = ("utenti", "ammessi", "caselle")  # si scrivono [[utenti]], [[ammessi]] e [[caselle]]
OBBLIGATORIE = ("agenzia", "delera")


def _testo(sezione: dict, nome: str, chiave: str, obbligatorio: bool = True) -> str:
    valore = sezione.get(chiave, "")
    if not isinstance(valore, str):
        raise ErroreConfigurazione(f"{nome}.{chiave} deve essere un testo tra virgolette, non {valore!r}")
    if obbligatorio and not valore.strip():
        raise ErroreConfigurazione(f"manca {nome}.{chiave}")
    return valore.strip()


def _elenco(sezione: dict, nome: str, chiave: str) -> tuple[str, ...]:
    valore = sezione.get(chiave, [])
    if not isinstance(valore, list) or not all(isinstance(v, str) and v.strip() for v in valore):
        raise ErroreConfigurazione(f'{nome}.{chiave} deve essere un elenco di testi, per esempio ["a", "b"]')
    return tuple(v.strip() for v in valore)


def _sconosciute(dati: dict, dove: str) -> None:
    for sezione, valore in dati.items():
        if sezione not in SCHEMA:
            raise ErroreConfigurazione(f"{dove}: sezione sconosciuta [{sezione}]; le sezioni sono {', '.join(SCHEMA)}")
        righe = valore if sezione in TABELLE_MULTIPLE else [valore]
        if not isinstance(righe, list) or not all(isinstance(r, dict) for r in righe):
            forma = f"[[{sezione}]]" if sezione in TABELLE_MULTIPLE else f"[{sezione}]"
            raise ErroreConfigurazione(f"{dove}: {sezione} va scritta come tabella {forma}")
        for riga in righe:
            for chiave in riga:
                if chiave not in SCHEMA[sezione]:
                    raise ErroreConfigurazione(
                        f"{dove}: chiave sconosciuta {sezione}.{chiave}; le chiavi sono {', '.join(sorted(SCHEMA[sezione]))}")


def da_dizionario(dati: dict, dove: str = "agenzia.toml") -> Agenzia:
    _sconosciute(dati, dove)
    for sezione in OBBLIGATORIE:
        if sezione not in dati:
            raise ErroreConfigurazione(f"{dove}: manca la sezione [{sezione}]; rilancia `{COMANDO_CONFIGURA}`")
    agenzia, delera = dati["agenzia"], dati["delera"]
    cartelle = dati.get("cartelle", {})
    lavoro = Path(_testo(cartelle, "cartelle", "lavoro", False) or "~/agente-immobiliare").expanduser()
    consegne = Path(_testo(cartelle, "cartelle", "consegne", False) or str(lavoro / "consegne")).expanduser()
    for nome, cartella in (("cartelle.lavoro", lavoro), ("cartelle.consegne", consegne)):
        if not cartella.is_absolute():
            raise ErroreConfigurazione(f"{dove}: {nome} deve essere un percorso completo (o iniziare con ~), non {cartella}")

    utenti = []
    for riga in dati.get("utenti", []):
        ruolo = _testo(riga, "utenti", "ruolo", False) or "agente"
        utenti.append(Utente(_testo(riga, "utenti", "nome"), _testo(riga, "utenti", "delera_id"), ruolo))

    portali = _elenco(dati.get("annunci", {}), "annunci", "portali")
    sconosciuti = [p for p in portali if p not in PORTALI_ANNUNCI]
    if sconosciuti:
        raise ErroreConfigurazione(
            f"{dove}: annunci.portali ha {', '.join(sconosciuti)}; i portali degli annunci sono {', '.join(PORTALI_ANNUNCI)}")

    tavolare = None
    if "tavolare" in dati and _testo(dati["tavolare"], "tavolare", "ufficio", False):
        from .portali.giornale import UFFICI  # qui e non in cima: giornale legge questo modulo
        scritto = _testo(dati["tavolare"], "tavolare", "ufficio")
        ufficio = next((u for u in UFFICI if u.lower() == scritto.lower()), None)
        if ufficio is None:
            raise ErroreConfigurazione(
                f"{dove}: tavolare.ufficio = {scritto!r} non è un ufficio tavolare; gli uffici sono {', '.join(UFFICI)}")
        tavolare = Tavolare(ufficio, _testo(dati["tavolare"], "tavolare", "persona_spid"))

    return Agenzia(
        nome=_testo(agenzia, "agenzia", "nome"),
        zone=_elenco(agenzia, "agenzia", "zone"),
        cartella_lavoro=lavoro,
        cartella_consegne=consegne,
        delera_location=_testo(delera, "delera", "location_id"),
        utenti=tuple(utenti),
        portali_annunci=portali,
        tavolare=tavolare,
        telegram=_telegram(dati, dove, lavoro),
        archivio=_archivio(dati, dove),
    )


# Domini in cui chiunque apre una casella: «@gmail.com» tra gli interni farebbe partire senza conferma le mail a metà dei clienti.
DOMINI_DI_TUTTI = re.compile(r"@(gmail|googlemail|outlook|hotmail|live|msn|yahoo|ymail|icloud|me|mac|aol|proton|protonmail|gmx|libero|"
                             r"virgilio|alice|tin|tim|tiscali|tiscalinet|inwind|iol|blu|email|fastwebnet|vodafone|poste|pec|legalmail|arubapec)"
                             r"\.(com|it|net|me|de|fr|co\.uk|eu)")
INDIRIZZO = re.compile(r"[a-z0-9][a-z0-9._+-]*@[a-z0-9]([a-z0-9.-]*[a-z0-9])?")


def _caselle(dati: dict, dove: str) -> tuple[Casella, ...]:
    from .archivio.imap import MICROSOFT, PORTA, SOLO_OAUTH  # qui e non in cima: l'archivio legge questo modulo
    esito: list[Casella] = []
    for riga in dati.get("caselle", []):
        indirizzo = _testo(riga, "caselle", "indirizzo").lower()
        if len(indirizzo) > 150 or not INDIRIZZO.fullmatch(indirizzo):
            raise ErroreConfigurazione(f"{dove}: caselle.indirizzo vuole un indirizzo intero, come info@example.com, con lettere "
                                       "senza accenti, cifre, punto, trattino e più")
        if any(c.indirizzo == indirizzo for c in esito):
            raise ErroreConfigurazione(f"{dove}: la casella {indirizzo} c'è due volte: togline una")
        server = _testo(riga, "caselle", "server").lower()
        if len(server) > 253 or not re.fullmatch(r"(?!-)[a-z0-9-]{1,63}(?<!-)(\.(?!-)[a-z0-9-]{1,63}(?<!-))*", server):
            raise ErroreConfigurazione(f"{dove}: caselle.server di {indirizzo} vuole solo il nome del server, come imap.example.com")
        if MICROSOFT.search(server):
            raise ErroreConfigurazione(f"{dove}: casella {indirizzo}: {SOLO_OAUTH}")
        porta = riga.get("porta", PORTA)
        if type(porta) is not int or not 0 < porta < 65536:
            raise ErroreConfigurazione(f"{dove}: caselle.porta di {indirizzo} vuole un numero senza virgolette, di solito {PORTA}")
        if porta == 143:
            raise ErroreConfigurazione(f"{dove}: casella {indirizzo}: la porta 143 inizia in chiaro. Usa quella cifrata, di solito {PORTA}")
        utente = _testo(riga, "caselle", "utente", False) or indirizzo
        if not utente.isprintable():
            raise ErroreConfigurazione(f"{dove}: caselle.utente di {indirizzo} contiene caratteri non validi")
        mittenti = tuple(m.lower() for m in _elenco(riga, "caselle", "mittenti_esclusi"))
        if not all(re.fullmatch(r"[^\s@]*@[^\s@]+", m) for m in mittenti):
            raise ErroreConfigurazione(f'{dove}: caselle.mittenti_esclusi di {indirizzo} vuole indirizzi interi, oppure "@dominio" '
                                       "per tutto un dominio")
        esito.append(Casella(indirizzo, server, porta, utente,
                             _elenco(riga, "caselle", "cartelle_escluse") if "cartelle_escluse" in riga else None, mittenti))
    return tuple(esito)


def _archivio(dati: dict, dove: str) -> Archivio | None:
    caselle = _caselle(dati, dove)
    if "archivio" not in dati:
        if caselle:
            raise ErroreConfigurazione(f"{dove}: ci sono [[caselle]] ma manca la sezione [archivio]")
        return None
    sezione = dati["archivio"]
    cartelle = tuple(Path(c).expanduser() for c in _elenco(sezione, "archivio", "cartelle"))
    calendari = _elenco(sezione, "archivio", "calendari")
    if not cartelle and not calendari and not caselle:
        raise ErroreConfigurazione(f"{dove}: [archivio] senza cartelle, senza calendari e senza [[caselle]]: non c'è niente in cui cercare")
    confronto = []
    for cartella in cartelle:
        if not cartella.is_absolute():
            raise ErroreConfigurazione(
                f"{dove}: archivio.cartelle vuole percorsi completi (o che iniziano con ~), non {cartella}")
        confronto.append(Path(os.path.normcase(os.path.normpath(cartella))))
    for i, una in enumerate(confronto):
        for j, altra in enumerate(confronto):
            if i != j and una.is_relative_to(altra):
                raise ErroreConfigurazione(f"{dove}: archivio.cartelle: {cartelle[i]} è già dentro {cartelle[j]}, togline una")

    voci = [segreto_calendario(nome) for nome in calendari]
    for nome, voce in zip(calendari, voci):
        if "://" in nome:  # il valore è una credenziale: non si ripete nel messaggio
            raise ErroreConfigurazione(f"{dove}: archivio.calendari vuole i nomi dei calendari, non gli indirizzi: "
                                       f"togli l'indirizzo dal file e rilancia `{COMANDO_CONFIGURA}`, che lo salva cifrato")
        if voce == "archivio-ics-":
            raise ErroreConfigurazione(f"{dove}: archivio.calendari: un nome deve avere almeno una lettera o una cifra")
    if len(set(voci)) != len(voci):
        raise ErroreConfigurazione(f"{dove}: archivio.calendari ha due nomi uguali o quasi uguali: cambiane uno")

    orari = _elenco(sezione, "archivio", "orari") or ORARI_ARCHIVIO
    if not all(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", o) for o in orari):
        raise ErroreConfigurazione(f'{dove}: archivio.orari vuole orari come "07:30", con due cifre per ore e minuti')
    solo_online = _testo(sezione, "archivio", "solo_online", False) or SOLO_ONLINE[0]
    if solo_online not in SOLO_ONLINE:
        raise ErroreConfigurazione(f"{dove}: archivio.solo_online può essere {' o '.join(SOLO_ONLINE)}")
    fonti_bot = _elenco(sezione, "archivio", "bot")
    if not set(fonti_bot) <= set(FONTI_ARCHIVIO):
        raise ErroreConfigurazione(f"{dove}: archivio.bot può avere solo {', '.join(FONTI_ARCHIVIO)}")
    if "posta" in fonti_bot and not caselle:  # varrebbe di nascosto per una casella aggiunta domani
        raise ErroreConfigurazione(f"{dove}: archivio.bot ha posta ma non c'è nessuna [[caselle]]: toglila")
    return Archivio(cartelle, calendari, tuple(sorted(set(orari))), _elenco(sezione, "archivio", "escludi"),
                    solo_online, fonti_bot, caselle)


def _telegram(dati: dict, dove: str, lavoro: Path) -> Telegram | None:
    ammessi = []
    for riga in dati.get("ammessi", []):
        nome, numero = _testo(riga, "ammessi", "nome"), _testo(riga, "ammessi", "telegram_id")
        if not numero.isdigit():
            raise ErroreConfigurazione(
                f"{dove}: ammessi.telegram_id di {nome} deve essere il numero dell'utente Telegram (solo cifre, lo dà "
                f"@userinfobot), non {numero!r}")
        ammessi.append(Ammesso(nome, numero))
    if "telegram" not in dati:
        if ammessi:
            raise ErroreConfigurazione(f"{dove}: ci sono [[ammessi]] ma manca la sezione [telegram]")
        return None
    if not ammessi:
        raise ErroreConfigurazione(f"{dove}: [telegram] senza [[ammessi]]: nessuno potrebbe scrivere al bot")
    sezione = dati["telegram"]
    cartella = Path(_testo(sezione, "telegram", "cartella", False) or str(lavoro / "bot")).expanduser()
    if not cartella.is_absolute():
        raise ErroreConfigurazione(f"{dove}: telegram.cartella deve essere un percorso completo (o iniziare con ~)")
    responsabile = _testo(sezione, "telegram", "responsabile", False) or ammessi[0].nome
    per_nome = {a.nome: a for a in ammessi}
    nomi = _elenco(sezione, "telegram", "avvisi") or (responsabile if responsabile in per_nome else ammessi[0].nome,)
    for nome in nomi:
        if nome not in per_nome:
            raise ErroreConfigurazione(f"{dove}: telegram.avvisi ha {nome!r}, che non è tra gli [[ammessi]]")
    interni = tuple(i.lower() for i in _elenco(sezione, "telegram", "interni"))
    for i in interni:
        if not (INDIRIZZO.fullmatch(i) or re.fullmatch(r"@[a-z0-9-]+(\.[a-z0-9-]+)+", i)):
            raise ErroreConfigurazione(f'{dove}: telegram.interni vuole indirizzi interi, oppure "@dominio" dell\'agenzia, non {i!r}')
        if DOMINI_DI_TUTTI.fullmatch(i):
            raise ErroreConfigurazione(f"{dove}: telegram.interni: {i} è un dominio in cui chiunque ha una casella: scrivi gli indirizzi interi")
    return Telegram(cartella, responsabile, tuple(ammessi), tuple(per_nome[n] for n in dict.fromkeys(nomi)), interni)


# --- scrittura ---

def _valore(v) -> str:
    # Le stringhe JSON sono stringhe TOML valide: stesse virgolette e stesse sequenze \" \\ \n \uXXXX.
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_valore(x) for x in v) + "]"
    return json.dumps(v, ensure_ascii=False)


def in_toml(dati: dict) -> str:
    """Il dizionario nella forma di agenzia.toml: tabelle semplici, [[utenti]], [[ammessi]] e [[caselle]], valori testo, numero o elenco di testi."""
    righe = ["# Configurazione dell'agenzia per agente-immobiliare.",
             f"# La scrive `{COMANDO_CONFIGURA}`: rilanciala per cambiare una voce. Schema: agenzia.esempio.toml.", ""]
    for sezione in SCHEMA:
        if sezione not in dati:
            continue
        if sezione in TABELLE_MULTIPLE:
            for utente in dati[sezione]:
                righe.append(f"[[{sezione}]]")
                righe += [f"{k} = {_valore(v)}" for k, v in utente.items()]
                righe.append("")
            continue
        righe.append(f"[{sezione}]")
        righe += [f"{k} = {_valore(v)}" for k, v in dati[sezione].items()]
        righe.append("")
    return "\n".join(righe)


def scrivi(dati: dict, file: Path | None = None) -> Agenzia:
    """Controlla `dati`, li scrive (passando da un file temporaneo) e rilegge il file: torna l'Agenzia riletta."""
    file = file or percorso()
    da_dizionario(dati, str(file))
    file.parent.mkdir(parents=True, exist_ok=True)
    provvisorio = file.with_name(file.name + ".nuovo")
    provvisorio.write_text(in_toml(dati), encoding="utf-8")
    os.replace(provvisorio, file)
    return carica(file)
