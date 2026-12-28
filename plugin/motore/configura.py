"""Configurazione guidata dell'agenzia: chiede i dati, prova ogni voce e scrive agenzia.toml.

    python -m motore.configura              # dalla cartella del plugin: domande, prove, scrittura
    python -m motore.configura --controlla  # solo le prove, nessuna domanda e nessuna scrittura (skill benvenuto)
    python -m motore.configura --controlla --json

Per una persona non tecnica: ogni domanda propone il valore di prima (Invio lo tiene), il PIT di Delera si scrive
senza che compaia sullo schermo e va cifrato in `segreti` (Portachiavi su macOS, DPAPI su Windows), mai nel file.
Rilanciarla corregge senza rifare quello che va già: il PIT che funziona non si richiede, l'oggetto Immobile completo
non si ricrea, il ponte installato non si riscrive.

Voci provate: cartelle (si scrive davvero), Delera (la location risponde con il PIT), mappa del CRM (utenti, pipeline,
campi: registrata in <cartella di lavoro>/delera-mappa.json, utenti in agenzia.toml), oggetto Immobile con i campi
degli annunci, ponte con Chrome (installa_ponte), token del Tavolare se l'ufficio è configurato, bot Telegram (token
da BotFather cifrato come il PIT, persone ammesse in agenzia.toml, cartella del bot, plugin Telegram, avvio automatico),
archivio di documenti, calendari e posta (cartelle leggibili, indirizzi ICS provati e cifrati, accesso alle caselle provato e
password cifrate, aggiornamento automatico).
"""
import argparse
import getpass
import json
import sys
import time
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from . import agenzia, bot, delera
from .archivio import aggiorna, calendari, caselle, controllo, imap, indice, pianifica, posta, posto, trasloco
from .portali import browser, segreti, tavolare

PLUGIN = Path(__file__).resolve().parents[1]
TENTATIVI_PIT = 3


@dataclass
class Voce:
    nome: str
    pronta: bool
    dettaglio: str
    cosa_fare: str = ""


class Domande:
    """Le domande nel terminale. I test ne passano una versione con le risposte già scritte."""

    def testo(self, domanda: str, predefinito: str = "") -> str:
        coda = f" [{predefinito}]" if predefinito else ""
        risposta = input(f"{domanda}{coda}: ").strip()
        return risposta or predefinito

    def segreto(self, domanda: str) -> str:
        return getpass.getpass(f"{domanda} (non si vede mentre scrivi): ").strip()

    def si(self, domanda: str, predefinito: bool = True) -> bool:
        risposta = input(f"{domanda} [{'S/n' if predefinito else 's/N'}]: ").strip().lower()
        return predefinito if not risposta else risposta.startswith(("s", "y"))

    def di(self, messaggio: str) -> None:
        print(messaggio)


# --- prove, una per voce: le usa sia la configurazione sia --controlla ---

def prova_cartella(nome: str, cartella: Path) -> Voce:
    try:
        cartella.mkdir(parents=True, exist_ok=True)
        sonda = cartella / ".prova-scrittura"
        sonda.write_text("ok", encoding="utf-8")
        sonda.unlink()
    except OSError as errore:
        return Voce(nome, False, f"{cartella}: {errore}", "scegli una cartella in cui il tuo utente può scrivere")
    return Voce(nome, True, str(cartella))


def prova_delera(location: str) -> tuple[Voce, delera.Delera | None]:
    token = segreti.leggi(delera.NOME_SEGRETO)
    if not token:
        return Voce("Delera", False, "PIT non salvato su questo computer", "rilancia la configurazione guidata"), None
    d = delera.Delera(token, location)
    try:
        nome = delera.location(d)["nome"]
    except delera.ErroreDelera as errore:
        return Voce("Delera", False, str(errore), "controlla PIT e id della location nella configurazione guidata"), None
    return Voce("Delera", True, f"location «{nome}» ({location})"), d


def prova_immobile(d: delera.Delera) -> Voce:
    stato = delera.stato_immobile(d)
    mancano = (["l'oggetto"] if not stato["oggetto"] else []) + stato["campi_mancanti"] + stato["collegamenti_mancanti"]
    if mancano:
        return Voce("Oggetto Immobile", False, "mancano: " + ", ".join(mancano),
                    "rilancia la configurazione guidata e rispondi sì a «Creo quello che manca»")
    return Voce("Oggetto Immobile", True, f"{len(delera.CAMPI_IMMOBILE) + 1} campi e {len(delera.COLLEGAMENTI)} collegamenti")


def prova_ponte() -> Voce:
    stato = browser.stato_ponte()
    if stato["ponte"] == "funziona" and stato.get("script_utente") == "acceso":
        return Voce("Ponte con Chrome", True, f"Chrome {stato.get('chrome', '')}".strip())
    cosa = stato.get("script_utente") if stato["ponte"] == "funziona" else stato["ponte"]
    from .portali import host
    return Voce("Ponte con Chrome", False, cosa,
                f"in Chrome apri chrome://extensions, accendi Modalità sviluppatore, «Carica estensione non "
                f"pacchettizzata» dalla cartella {host.cartella() / 'estensione'}, poi in Dettagli accendi «Consenti "
                f"script utente»")


def prova_tavolare(t: agenzia.Tavolare | None) -> Voce:
    if t is None:
        return Voce("Tavolare", True, "non usato (nessun ufficio tavolare in agenzia.toml)")
    jwt = tavolare.salvato()
    if jwt and tavolare.valido(jwt, time.time()):
        return Voce("Tavolare", True, f"ufficio {t.ufficio}, accesso valido fino al {tavolare._quando(tavolare.scadenza(jwt))}")
    return Voce("Tavolare", False, f"ufficio {t.ufficio}, nessun accesso valido salvato",
                f"{t.persona_spid} fa il login SPID nel Chrome dell'agenzia, poi `{agenzia.PYTHON} -m motore.portali.tavolare salva`")


def controlla() -> list[Voce]:
    """Tutte le voci, senza domande e senza scrivere nulla fuori dalla sonda di scrittura delle cartelle."""
    try:
        a = agenzia.carica()
    except agenzia.ErroreConfigurazione as errore:
        return [Voce("Configurazione", False, str(errore), f"lancia `{agenzia.COMANDO_CONFIGURA}`"), prova_ponte()]
    voci = [Voce("Configurazione", True, f"{a.nome}, zone: {', '.join(a.zone) or 'nessuna'}"),
            prova_cartella("Cartella di lavoro", a.cartella_lavoro),
            prova_cartella("Cartella consegne", a.cartella_consegne)]
    voce, d = prova_delera(a.delera_location)
    voci.append(voce)
    if d is not None:
        voci.append(prova_immobile(d))
    voci.append(Voce("Portali degli annunci", bool(a.portali_annunci), ", ".join(a.portali_annunci) or "nessuno",
                     "" if a.portali_annunci else "rilancia la configurazione guidata e scegli i portali"))
    voci += [prova_ponte(), prova_tavolare(a.tavolare)]
    voci += [Voce(*v) for v in bot.stato(a)]
    voci += [Voce(*v) for v in controllo.voci(a)]
    return voci


# --- configurazione guidata ---

def _ammessi(testo: str) -> tuple[list[dict], str]:
    """«Livia Esempio=111111111, Nino=222222222» -> righe di [[ammessi]], oppure l'errore da mostrare."""
    righe = []
    for parte in _elenco(testo):
        nome, _, numero = parte.rpartition("=")
        nome, numero = nome.strip(), numero.strip()
        if not nome or not numero.isdigit():
            return [], f"«{parte}» va scritto nome=numero, per esempio Livia Esempio=111111111 (il numero lo dà @userinfobot)"
        righe.append({"nome": nome, "telegram_id": numero})
    if not righe:
        return [], "serve almeno una persona: senza nessuno nell'elenco il bot non risponde a nessuno"
    return righe, ""


def _token_telegram(domande: Domande) -> None:
    """Il token che funziona già non si richiede. Quello nuovo si prova con getMe e si salva cifrato."""
    salvato = segreti.leggi(bot.NOME_SEGRETO)
    if salvato:
        try:
            domande.di(f"  Bot: @{bot.nome_del_bot(salvato)}, token già salvato")
            return
        except bot.ErroreBot as errore:
            domande.di(f"  Il token salvato non va: {errore}")
    for _ in range(TENTATIVI_PIT):
        token = domande.segreto("Token del bot (in Telegram, @BotFather > /newbot, oppure /mybots > API Token)")
        if not token:
            continue
        try:
            nome = bot.nome_del_bot(token)
        except bot.ErroreBot as errore:
            domande.di(f"  {errore}")
            continue
        segreti.salva(bot.NOME_SEGRETO, token)
        domande.di(f"  Bot: @{nome}, token salvato cifrato su questo computer")
        return
    raise agenzia.ErroreConfigurazione(
        f"Telegram non ha accettato il token dopo {TENTATIVI_PIT} tentativi: copialo di nuovo da @BotFather e rilancia")


def passo_telegram(domande: Domande, prima: dict) -> dict:
    """Le sezioni [telegram] e [[ammessi]] di agenzia.toml, o {} se l'agenzia non usa il bot."""
    sezione = prima.get("telegram") if isinstance(prima.get("telegram"), dict) else None
    if not domande.si("Bot Telegram dell'agenzia (vi scrivete con l'agente da Telegram): lo usate?", sezione is not None):
        return {}
    _token_telegram(domande)
    ammessi_prima = prima.get("ammessi") if isinstance(prima.get("ammessi"), list) else []
    ammessi_prima = [r for r in ammessi_prima if isinstance(r, dict)]
    proposta = ", ".join(f"{r.get('nome', '')}={r.get('telegram_id', '')}" for r in ammessi_prima)
    while True:
        ammessi, errore = _ammessi(domande.testo(
            "Chi può scrivere al bot: nome=numero Telegram, separati da virgola (il numero lo dà @userinfobot)", proposta))
        if not errore:
            break
        domande.di(f"  {errore}")
    responsabile = ""
    while not responsabile:
        responsabile = domande.testo("Chi fa dal computer quello che il bot non fa (cancellare file, impostazioni)",
                                     (sezione or {}).get("responsabile") or ammessi[0]["nome"])
    nuova = {"responsabile": responsabile}
    if sezione and sezione.get("cartella"):
        nuova = {"cartella": sezione["cartella"], **nuova}
    if sezione and sezione.get("interni"):
        nuova["interni"] = sezione["interni"]
    avvisi = [n for n in (sezione or {}).get("avvisi") or [] if n in {r["nome"] for r in ammessi}]
    if avvisi:  # chi non è più ammesso esce anche dagli avvisi
        nuova["avvisi"] = avvisi
    return {"telegram": nuova, "ammessi": ammessi}


def installa_bot(domande: Domande, a: agenzia.Agenzia) -> None:
    """Cartella del bot, elenco degli ammessi, plugin Telegram, prima accensione, avvio automatico. Rilanciata non
    rifà quello che va: file uguali non si riscrivono, plugin e avvio già installati restano."""
    t = a.telegram
    cambiati = bot.prepara(a)
    domande.di(f"Bot: cartella {t.cartella}, " + (f"scritti {', '.join(cambiati)}" if cambiati else "già a posto"))
    if sys.platform not in ("win32", "darwin"):
        domande.di("Bot: l'avvio automatico c'è solo su macOS e Windows")
        return
    mancano = [n for n in ("claude", "bun") if not bot.programma(n)]
    if mancano:
        domande.di(f"Bot: manca {', '.join(mancano)}: {bot._cosa_installare(mancano, sys.platform)}")
        return
    installazioni = bot.plugin_telegram(t.cartella)
    if not installazioni:
        bot.installa_plugin_telegram(t.cartella)
        domande.di("Bot: plugin Telegram installato, acceso solo nella cartella del bot")
    elif bot.acceso_per_tutti(installazioni):
        domande.di(f"Bot: attenzione, il plugin Telegram è acceso per tutte le sessioni di Claude: ognuna accenderebbe "
                   f"un poller. Spegnilo con `claude plugin disable {bot.PLUGIN_TELEGRAM} --scope user`")
    if not bot.cartella_accettata(t.cartella) and not bot.avvio_installato():
        if not domande.si("Bot: prima accensione qui, per rispondere sì a «Ti fidi di questa cartella?» di Claude Code; "
                          "quando il bot risponde su Telegram chiudilo con /exit. La faccio?"):
            domande.di("Bot: senza la prima accensione l'avvio automatico resterebbe fermo su quella domanda. "
                       "Rilancia la configurazione quando puoi.")
            return
        bot.accendi_qui(a)
    if sys.platform == "win32":
        domande.di("Per partire senza desktop salvo una copia del token Telegram e una del PIT di Delera, cifrate per questo PC. "
                   "Solo il tuo account ha accesso ai file. Chi è amministratore del PC, o ha il disco senza BitLocker, può "
                   "arrivarci: il PIT apre tutto il CRM.")
    quando = "all’accensione, anche senza desktop" if sys.platform == "win32" else "all’accesso al computer"
    if domande.si(f"Bot: installo l'avvio automatico ({quando}, e riparte da solo)?"):
        domande.di("Bot: avvio automatico " + bot.installa_avvio(a))


# --- archivio ---

def _righe(testo: str) -> list[str]:
    return [p.strip().strip('"') for p in testo.split(";") if p.strip()]  # la virgola può stare nel nome di una cartella


def _indirizzo_calendario(domande: Domande, nome: str) -> bool:
    """L'indirizzo che funziona già non si richiede. Quello nuovo si prova e si salva cifrato. Vuoto: calendario saltato."""
    voce = agenzia.segreto_calendario(nome)
    salvato = segreti.leggi(voce)
    if salvato:
        try:
            eventi, _ = calendari.leggi(calendari.scarica(salvato))
            domande.di(f"  Calendario «{nome}»: {len(eventi)} eventi, indirizzo già salvato")
            return True
        except calendari.ErroreCalendario as errore:
            domande.di(f"  Calendario «{nome}», indirizzo salvato: {errore}")
    for _ in range(TENTATIVI_PIT):
        indirizzo = domande.segreto(f"Indirizzo segreto in formato iCal di «{nome}» (vuoto: "
                                    f"{'tieni quello salvato' if salvato else 'lascia fuori questo calendario'})")
        if not indirizzo:
            return bool(salvato)
        try:
            eventi, _ = calendari.leggi(calendari.scarica(indirizzo))
        except calendari.ErroreCalendario as errore:
            domande.di(f"  {errore}")
            continue
        segreti.salva(voce, indirizzo)
        domande.di(f"  Calendario «{nome}»: {len(eventi)} eventi, indirizzo salvato cifrato su questo computer")
        return True
    domande.di(f"  Calendario «{nome}» lasciato fuori: rilancia la configurazione quando hai l'indirizzo giusto")
    return bool(salvato)


SERVER_NOTI = {"gmail.com": "imap.gmail.com", "googlemail.com": "imap.gmail.com", "libero.it": "imapmail.libero.it",
               "icloud.com": "imap.mail.me.com", "me.com": "imap.mail.me.com", "yahoo.it": "imap.mail.yahoo.com",
               "yahoo.com": "imap.mail.yahoo.com", "outlook.com": "outlook.office365.com", "outlook.it": "outlook.office365.com",
               "hotmail.com": "outlook.office365.com", "hotmail.it": "outlook.office365.com", "live.it": "outlook.office365.com",
               "live.com": "outlook.office365.com"}
DI_BASE, NIENTE = "spam, cestino e bozze", "niente"


def _una_casella(domande: Domande, indirizzo: str, prima: dict) -> dict:
    """Le voci di una [[caselle]]. La password si chiede dopo, quando sono tutte giuste."""
    dominio = indirizzo.rpartition("@")[2]
    riga = {"indirizzo": indirizzo,
            "server": domande.testo(f"  Server IMAP di {indirizzo}", prima.get("server") or SERVER_NOTI.get(dominio, f"imap.{dominio}"))}
    porta = domande.testo("  Porta (solo connessione cifrata)", str(prima.get("porta", imap.PORTA)))
    riga["porta"] = int(porta) if porta.isdecimal() else porta
    if prima.get("utente"):
        riga["utente"] = prima["utente"]
    escluse = prima.get("cartelle_escluse")
    risposta = domande.testo("  Cartelle della posta da lasciare fuori, separate da punto e virgola («niente» per copiarle tutte)",
                             DI_BASE if escluse is None else "; ".join(escluse) or NIENTE)
    if risposta != DI_BASE:
        riga["cartelle_escluse"] = [] if risposta.lower() == NIENTE else _righe(risposta)
    mittenti = _elenco_o_niente(domande.testo("  Mittenti che non si devono trovare (indirizzi o @dominio, separati da virgola; «niente» per nessuno)",
                                     ", ".join(prima.get("mittenti_esclusi", [])) or NIENTE))
    if mittenti:
        riga["mittenti_esclusi"] = mittenti
    return riga


def _password_casella(domande: Domande, casella: agenzia.Casella, archivio: Path) -> bool:
    """La password che funziona non si richiede. Una già rifiutata non si riprova: potrebbe far bloccare la casella."""
    salvata = segreti.leggi(agenzia.segreto_casella(casella.indirizzo))
    if salvata and not caselle.rifiutata(archivio, casella):
        try:
            domande.di(f"  Casella {casella.indirizzo}: {len(caselle.prova(casella, salvata))} cartelle, password già salvata")
            return True
        except imap.AccessoRifiutato as errore:
            caselle.segna_rifiutata(archivio, casella)
            domande.di(f"  {errore}")
        except imap.ErrorePosta as errore:  # la rete, o il servizio: la password può essere giusta
            domande.di(f"  Casella {casella.indirizzo}: {errore}. Tengo la password salvata")
            return True
    for _ in range(caselle.TENTATIVI):
        password = domande.segreto(f"Password di {casella.indirizzo} (vuoto: {'tieni quella salvata' if salvata else 'lascia fuori questa casella'})")
        if not password:
            break
        password = caselle.ripulita(casella.server, password)
        try:
            cartelle = caselle.prova(casella, password)
        except imap.ErrorePosta as errore:
            domande.di(f"  {errore}")
            continue
        caselle.salva_password(archivio, casella, password)
        dentro, fuori = posta.dividi(casella, cartelle)
        domande.di(f"  Casella {casella.indirizzo}: {len(dentro)} cartelle da copiare"
                   + (f", lasciate fuori: {', '.join(c.nome for c in fuori)}" if fuori else "") + ". Password salvata cifrata su questo computer")
        return True
    if not salvata:
        domande.di(f"  Casella {casella.indirizzo} lasciata fuori: rilancia la configurazione quando hai la password giusta")
    return bool(salvata)


def passo_archivio(domande: Domande, prima: dict, con_bot: bool, archivio: Path) -> dict:
    """Le sezioni [archivio] e [[caselle]] di agenzia.toml, o {} se l'agenzia non lo usa. `archivio`: la cartella dell'indice."""
    sezione = prima.get("archivio") if isinstance(prima.get("archivio"), dict) else None
    if not domande.si("Archivio (cerchi nei documenti, nei calendari e nella posta dell'agenzia): lo usate?", sezione is not None):
        return {}
    di_prima = lambda chiave: [str(v) for v in (sezione or {}).get(chiave, []) if v] \
        if isinstance((sezione or {}).get(chiave, []), list) else []  # noqa: E731
    righe_prima = {str(r.get("indirizzo", "")).strip().lower(): r for r in _caselle_di(prima)}
    while True:
        nuova = {}
        while True:
            cartelle = _righe(domande.testo("Cartelle dei documenti, con il percorso completo, separate da punto e virgola",
                                            "; ".join(di_prima("cartelle"))))
            assenti = [c for c in cartelle if not Path(c).expanduser().is_dir()]
            for c in assenti:
                if c in di_prima("cartelle"):
                    domande.di(f"  Ora non trovo {c}: la tengo, l'indice resta com'è finché non torna")
            mancano = [c for c in assenti if c not in di_prima("cartelle")]
            if not mancano:
                break
            domande.di(f"  Non trovo {'; '.join(mancano)}")
        if cartelle:
            nuova["cartelle"] = cartelle
            escludi = _righe(domande.testo("Nomi di cartelle da lasciare fuori, separati da punto e virgola",
                                           "; ".join(di_prima("escludi"))))
            if escludi:
                nuova["escludi"] = escludi
        nomi = _elenco(domande.testo("Calendari: un nome per ognuno, separati da virgola (gli indirizzi li chiedo dopo)",
                                     ", ".join(di_prima("calendari"))))
        if nomi:
            nuova["calendari"] = nomi
        indirizzi = dict.fromkeys(_elenco_o_niente(domande.testo(
            "Caselle di posta con IMAP: gli indirizzi, separati da virgola (le password le chiedo dopo; «niente» per nessuna)",
            ", ".join(righe_prima) or NIENTE)))
        righe = [_una_casella(domande, x, righe_prima.get(x, {})) for x in indirizzi]
        nuova["orari"] = _elenco(domande.testo("Orari dell'aggiornamento automatico",
                                               ", ".join(di_prima("orari") or agenzia.ORARI_ARCHIVIO)))
        if (sezione or {}).get("solo_online"):
            nuova["solo_online"] = sezione["solo_online"]
        if con_bot:
            fonti = [f for f in agenzia.FONTI_ARCHIVIO if f != "posta" or righe]
            nuova["bot"] = _elenco_o_niente(domande.testo(
                f"Il bot Telegram può cercare in: {', '.join(fonti)} (vale per tutti gli ammessi; «niente» per nessuno)",
                ", ".join(f for f in di_prima("bot") if f in fonti) or NIENTE))
        try:  # gli stessi controlli di agenzia.toml, prima di chiedere gli indirizzi
            provata = agenzia.da_dizionario({"agenzia": {"nome": "x"}, "delera": {"location_id": "x"}, "archivio": nuova,
                                             **({"caselle": righe} if righe else {})})
        except agenzia.ErroreConfigurazione as errore:
            domande.di(f"  {errore}")
            continue
        nuova["calendari"] = [n for n in nomi if _indirizzo_calendario(domande, n)]
        righe = [r for r, c in zip(righe, provata.archivio.caselle) if _password_casella(domande, c, archivio)]
        if not righe and "posta" in nuova.get("bot", []):
            nuova["bot"].remove("posta")
        if nuova["calendari"] or cartelle or righe:
            return {"archivio": nuova, **({"caselle": righe} if righe else {})}
        domande.di("  Nessuna cartella, nessun calendario e nessuna casella: l'archivio resta spento")
        return {}


def _caselle_di(dati: dict) -> list[dict]:
    righe = dati.get("caselle")
    return [r for r in righe if isinstance(r, dict)] if isinstance(righe, list) else []


def _togli_caselle(domande: Domande, prima: dict, a: agenzia.Agenzia) -> None:
    """Di una casella tolta la password si cancella sempre, la copia dei messaggi dopo un sì."""
    lavoro = (prima.get("cartelle") or {}).get("lavoro")
    # Con la cartella di lavoro cambiata nello stesso giro, la copia sta ancora accanto all'indice di prima.
    dove = {aggiorna.cartella_indice(a), *([posto.cartella_di(Path(lavoro).expanduser())] if isinstance(lavoro, str) and lavoro else [])}
    tenute = {c.indirizzo for c in (a.archivio.caselle if a.archivio else ())}
    scritte = {str(r.get("indirizzo", "")).strip().lower() for r in _caselle_di(prima)}
    copie = {indirizzo: [c for c in dove if indirizzo in posta.copie_presenti(c)]
             for indirizzo in {i for c in dove for i in posta.copie_presenti(c)}}
    for indirizzo in sorted((scritte | set(copie)) - tenute):
        if agenzia.INDIRIZZO.fullmatch(indirizzo):
            segreti.cancella(agenzia.segreto_casella(indirizzo))
        if indirizzo in copie and domande.si(f"Archivio: la casella {indirizzo} non si usa più. Cancello la sua copia da questo computer?"):
            for cartella in copie[indirizzo]:
                try:
                    caselle.cancella_dati(cartella, indirizzo)
                except (aggiorna.GiaInCorso, imap.ErrorePosta, indice.ErroreIndice) as errore:
                    # Quella della cartella di lavoro di prima il comando non la trova più.
                    domande.di(f"Archivio: copia non cancellata, {errore}. Riprova con `{agenzia.PYTHON} -m motore.archivio togli-casella {indirizzo}`"
                               if cartella == aggiorna.cartella_indice(a) else "Archivio: la copia della posta accanto all'indice della "
                               f"cartella di lavoro di prima è in uso. Chiudi Claude Code e cancella tu {cartella}")


def dopo_archivio(domande: Domande, prima: dict, a: agenzia.Agenzia) -> None:
    """Aggiornamento automatico, indirizzi dei calendari e caselle tolti e, se l'archivio non si usa più, l'indice."""
    _togli_caselle(domande, prima, a)
    vecchia = prima.get("archivio") if isinstance(prima.get("archivio"), dict) else {}
    vecchi = vecchia.get("calendari") if isinstance(vecchia.get("calendari"), list) else []
    tenuti = {agenzia.segreto_calendario(n) for n in (a.archivio.calendari if a.archivio else ())}
    for voce in {agenzia.segreto_calendario(str(n)) for n in vecchi} - tenuti:
        segreti.cancella(voce)
    try:
        trasloco.sposta(a)
    except (aggiorna.GiaInCorso, indice.ErroreIndice):
        domande.di(f"Archivio: l'indice in {posto.vecchia(a)} è in uso. Chiudi Claude Code e rilancia la configurazione")
    lavoro = (prima.get("cartelle") or {}).get("lavoro")
    if isinstance(lavoro, str) and lavoro and Path(lavoro).expanduser() != a.cartella_lavoro:
        # L'indice delle prime versioni sta ancora nella cartella di lavoro di prima, che da qui in poi nessuno ricorda.
        di_prima = replace(a, cartella_lavoro=Path(lavoro).expanduser(), telegram=None)
        try:
            trasloco.sposta(di_prima)
        except (aggiorna.GiaInCorso, indice.ErroreIndice):
            domande.di("Archivio: nella cartella di lavoro di prima resta un indice in uso, con il testo dei documenti. "
                       f"Chiudi Claude Code e cancella tu {posto.vecchia(di_prima)}")
    if a.archivio is None:
        if vecchia:
            pianifica.togli()
        cartella = aggiorna.cartella_indice(a)
        if (cartella / indice.NOME).exists() and domande.si("Archivio: cancello l'indice con il testo dei documenti?"):
            try:
                with aggiorna.Blocco(cartella):
                    indice.cancella(cartella)
            except (aggiorna.GiaInCorso, OSError):
                domande.di(f"Archivio: l'indice è in uso e non si cancella. Chiudi Claude Code e cancella tu {cartella}")
        return
    if sys.platform not in ("win32", "darwin"):
        domande.di("Archivio: l'aggiornamento automatico c'è solo su macOS e Windows")
    elif domande.si("Archivio: installo l'aggiornamento automatico?"):
        domande.di("Archivio: " + pianifica.installa(a))
    else:
        domande.di(f"Archivio: per aggiornarlo a mano, `{agenzia.PYTHON} -m motore.archivio aggiorna`")


def _elenco(testo: str) -> list[str]:
    return [p.strip() for p in testo.replace(";", ",").split(",") if p.strip()]


def _elenco_o_niente(testo: str) -> list[str]:
    return [p for p in _elenco(testo.lower()) if p != NIENTE]


def _accesso_delera(domande: Domande, prima: str) -> tuple[str, delera.Delera]:
    """Location e PIT che funzionano insieme. Il PIT già salvato che funziona non si richiede."""
    location = domande.testo("Id della location Delera (Impostazioni > Profilo dell'attività > Location ID)", prima)
    for _ in range(TENTATIVI_PIT):
        voce, d = prova_delera(location)
        if d is not None:
            domande.di(f"  Delera: {voce.dettaglio}")
            return location, d
        if segreti.leggi(delera.NOME_SEGRETO):
            domande.di(f"  Delera non accetta il PIT salvato: {voce.dettaglio}")
        token = domande.segreto("PIT di Delera (Impostazioni > Integrazioni private, inizia con pit-)")
        if not token:
            continue
        prova = delera.Delera(token, location)
        try:
            nome = delera.location(prova)["nome"]
        except delera.ErroreDelera as errore:
            domande.di(f"  Delera ha rifiutato: {errore}")
            if not domande.si("  Il PIT è giusto e vuoi cambiare l'id della location?", False):
                continue
            location = domande.testo("Id della location Delera", location)
            continue
        segreti.salva(delera.NOME_SEGRETO, token)
        domande.di(f"  Delera: location «{nome}», PIT salvato cifrato su questo computer")
        return location, prova
    raise agenzia.ErroreConfigurazione(
        f"Delera non ha accettato il PIT dopo {TENTATIVI_PIT} tentativi: controlla in Delera che l'integrazione privata "
        "abbia gli accessi a contatti, opportunità, oggetti, campi e calendari, poi rilancia")


def configura(domande: Domande) -> list[Voce]:
    prima = agenzia.leggi_grezzo()
    sez = lambda nome: prima.get(nome) if isinstance(prima.get(nome), dict) else {}  # noqa: E731
    domande.di(f"Configurazione dell'agenzia in {agenzia.percorso()}. Invio tiene il valore tra parentesi.\n")

    nome = ""
    while not nome:
        nome = domande.testo("Nome dell'agenzia", sez("agenzia").get("nome", ""))
    zone_prima = sez("agenzia").get("zone", [])
    zone = _elenco(domande.testo("Città e zone in cui lavorate, separate da virgola",
                                 ", ".join(zone_prima) if isinstance(zone_prima, list) else str(zone_prima)))

    while True:
        lavoro = domande.testo("Cartella di lavoro (ricerche, Tavolare, annunci)",
                               sez("cartelle").get("lavoro", "~/agente-immobiliare"))
        voce = prova_cartella("Cartella di lavoro", Path(lavoro).expanduser())
        if voce.pronta:
            break
        domande.di(f"  {voce.dettaglio}: {voce.cosa_fare}")
    while True:
        consegne = domande.testo("Cartella consegne (i file da mandare o caricare su Drive)",
                                 sez("cartelle").get("consegne", str(Path(lavoro) / "consegne")))
        voce = prova_cartella("Cartella consegne", Path(consegne).expanduser())
        if voce.pronta:
            break
        domande.di(f"  {voce.dettaglio}: {voce.cosa_fare}")

    location, d = _accesso_delera(domande, sez("delera").get("location_id", ""))
    mappa = delera.mappa(d)
    file_mappa = Path(lavoro).expanduser() / "delera-mappa.json"
    file_mappa.write_text(json.dumps(mappa, ensure_ascii=False, indent=1), encoding="utf-8")
    domande.di(f"  Mappa del CRM: {len(mappa['utenti'])} utenti, {len(mappa['pipeline'])} pipeline, "
               f"{len(mappa['campi_contatto'])} campi dei contatti, registrata in {file_mappa}")
    utenti = [{"nome": u["nome"] or u["id"], "delera_id": u["id"],
               "ruolo": "amministratore" if u.get("ruolo") == "admin" else "agente"} for u in mappa["utenti"]]

    voce = prova_immobile(d)
    if voce.pronta:
        domande.di(f"  Oggetto Immobile: {voce.dettaglio}")
    elif domande.si(f"  Oggetto Immobile di Delera: {voce.dettaglio}. Creo quello che manca? (non tocca i dati)"):
        fatto = delera.prepara_immobile(d)
        domande.di(f"  Creati: {', '.join(fatto)}")

    while True:
        portali_prima = sez("annunci").get("portali", agenzia.PORTALI_ANNUNCI)
        portali = _elenco(domande.testo(f"Portali degli annunci che usate ({', '.join(agenzia.PORTALI_ANNUNCI)})",
                                        ", ".join(portali_prima) if isinstance(portali_prima, (list, tuple))
                                        else str(portali_prima)).lower())
        sconosciuti = [p for p in portali if p not in agenzia.PORTALI_ANNUNCI]
        if not sconosciuti:
            break
        domande.di(f"  Non conosco {', '.join(sconosciuti)}: scegli fra {', '.join(agenzia.PORTALI_ANNUNCI)}")

    from .portali.giornale import UFFICI
    while True:
        ufficio = domande.testo(f"Ufficio tavolare ({', '.join(UFFICI)}; vuoto se non usate il Tavolare)",
                                sez("tavolare").get("ufficio", ""))
        if not ufficio or any(u.lower() == ufficio.lower() for u in UFFICI):
            break
        domande.di(f"  «{ufficio}» non è un ufficio tavolare")
    dati = {"agenzia": {"nome": nome, "zone": zone}, "cartelle": {"lavoro": lavoro, "consegne": consegne},
            "delera": {"location_id": location}, "utenti": utenti, "annunci": {"portali": portali}}
    if ufficio:
        spid = ""
        while not spid:
            spid = domande.testo("Chi fa il login SPID per il Tavolare (nome e cognome)",
                                 sez("tavolare").get("persona_spid", ""))
        dati["tavolare"] = {"ufficio": ufficio, "persona_spid": spid}
    dati.update(passo_telegram(domande, prima))
    dati.update(passo_archivio(domande, prima, "telegram" in dati, posto.cartella_di(Path(lavoro).expanduser())))

    scritta = agenzia.scrivi(dati)
    domande.di(f"\nScritto {agenzia.percorso()}: {scritta.nome}, {len(scritta.utenti)} utenti.")

    if sys.platform in ("win32", "darwin"):
        sys.path.insert(0, str(PLUGIN))
        import installa_ponte
        cambiati = installa_ponte.installa()
        domande.di("Ponte con Chrome: " + ("installato" if cambiati else "già installato"))
    if scritta.telegram:
        installa_bot(domande, scritta)
    elif sez("telegram") or bot.resta_installato():  # con l'avvio automatico spariscono anche le copie dei segreti per il bot
        bot.togli_avvio()
        domande.di("Bot: avvio automatico ancora installato, rilancia la configurazione come amministratore" if bot.resta_installato()
                   else "Bot: avvio automatico tolto")
    dopo_archivio(domande, prima, scritta)
    return controlla()


def stampa(voci: list[Voce], come_json: bool) -> None:
    if come_json:
        print(json.dumps([asdict(v) for v in voci], ensure_ascii=False, indent=1))
        return
    print("\n| Voce | Esito | Dettaglio | Cosa fare |\n|---|---|---|---|")
    for v in voci:
        print(f"| {v.nome} | {'pronta' if v.pronta else 'manca'} | {v.dettaglio} | {v.cosa_fare} |")
    mancano = sum(not v.pronta for v in voci)
    print("\nTutto pronto." if not mancano else f"\nMancano {mancano} voci.")


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog=agenzia.COMANDO_CONFIGURA, description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--controlla", action="store_true", help="solo le prove, senza domande e senza scrivere")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    try:
        voci = controlla() if a.controlla else configura(Domande())
    except (agenzia.ErroreConfigurazione, delera.ErroreDelera, segreti.ErroreSegreti, bot.ErroreBot,
            pianifica.ErrorePianificazione, aggiorna.GiaInCorso) as errore:
        print(f"Fermato: {errore}", file=sys.stderr)
        return 2
    except (KeyboardInterrupt, EOFError):
        print("\nInterrotta: agenzia.toml non è cambiato. Rilanciala quando vuoi: riparte dalle voci che mancano.", file=sys.stderr)
        return 130
    stampa(voci, a.json)
    return 0 if all(v.pronta for v in voci) else 1


if __name__ == "__main__":
    sys.exit(main())
