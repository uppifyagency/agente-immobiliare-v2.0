"""Un messaggio di posta: intestazioni, testo e allegati. Il messaggio arriva da chiunque: può essere scritto male o apposta per
far cadere chi lo legge, quindi ogni pezzo che non si capisce si salta e il resto resta.

    m = apri(contenuto)    # Messaggio(oggetto, da, a, data, testo, allegati)

Il testo è contenuto di terzi: qui si toglie quello che non si vede (caratteri invisibili, che possono nascondere frasi a una
persona e non a chi legge il testo grezzo). Che non vada mai preso come istruzione lo dicono gli strumenti che lo mostrano.
"""
import binascii
import codecs
import datetime as dt
import email
import email.errors
import email.header
import email.message
import email.parser
import email.policy
import email.utils
import mimetypes
import os
import re
import unicodedata
from dataclasses import dataclass, field

from . import indice, lettori

VERSIONE = 1  # da alzare quando la lettura migliora: il prossimo aggiornamento rilegge i messaggi dalla copia

MASSIMI_ALLEGATI = 300
IMMAGINE_PICCOLA = 12 * 1024     # byte: un'immagine dentro il testo più piccola è un'icona o una riga decorativa
MASSIMO_NOME = 120
LIVELLI = 5                      # messaggi inoltrati uno dentro l'altro
MASSIMI_BYTE = 200 * 1024 * 1024  # di tutti gli allegati: ogni messaggio inoltrato ne ricopia il contenuto
MASSIMA_INTESTAZIONE = 20_000    # caratteri
MASSIMA_TESTATA = 1024 * 1024    # byte
CODIFICHE_LENTE = ("punycode", "idna")  # per i nomi dei siti, mai per un testo: rallentano con il quadrato della lunghezza
SENZA_OGGETTO = "(senza oggetto)"
ROVINATO = "messaggio rovinato"
FIRME = {"application/pkcs7-signature", "application/x-pkcs7-signature", "application/pgp-signature"}
BUSTE = {"application/pkcs7-mime", "application/x-pkcs7-mime"}
INCOMPRENSIBILE = (ValueError, LookupError, TypeError, AttributeError, AssertionError, RecursionError, binascii.Error,
                   email.errors.MessageError)


@dataclass(frozen=True)
class Allegato:
    nome: str
    contenuto: bytes
    in_linea: bool = False      # un'immagine dentro il testo


@dataclass
class Messaggio:
    oggetto: str
    da: str
    a: str
    data: str                   # AAAA-MM-GGTHH:MM nell'ora del computer, "" se non c'è o non si legge
    testo: str
    allegati: list[Allegato] = field(default_factory=list)
    manca: str = ""             # cosa non si è letto


def pulisci(testo: str) -> str:
    """Senza caratteri di controllo e invisibili, né accenti ammucchiati. A capo e tabulazioni restano."""
    testo = testo.encode("utf-16", "surrogatepass").decode("utf-16", "replace")
    return indice.sfoltisci("".join(c for c in testo if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cf", "Co", "Cn")))


def _riga(testo: str, massimo: int) -> str:
    testo = " ".join(pulisci(re.sub(r"[\r\n\t]+", " ", testo)).split())
    return testo if len(testo) <= massimo else testo[:massimo - 1] + "…"


# --- intestazioni ---

def _grezzo(valore) -> str:
    """Il valore com'è scritto: i byte fuori ASCII, vietati ma frequenti, si leggono come UTF-8 o come testo di Windows."""
    valore = str(valore)
    try:
        return lettori._decodifica(valore.encode("ascii", "surrogateescape"))
    except UnicodeEncodeError:
        return valore


def _intestazioni(m: email.message.Message) -> dict[str, str]:
    """La prima di ogni nome, già grezza."""
    esito: dict[str, str] = {}
    for nome, valore in m.raw_items():
        esito.setdefault(nome.lower(), _grezzo(valore)[:MASSIMA_INTESTAZIONE])
    return esito


def decodifica(valore: str) -> str:
    """=?utf-8?q?Citt=C3=A0?= -> Città. Un pezzo codificato male resta com'è."""
    valore = re.sub(r"\r?\n[ \t]*", " ", valore)
    try:
        pezzi = email.header.decode_header(valore)
    except INCOMPRENSIBILE:
        return valore
    testo = ""
    for pezzo, codifica in pezzi:
        if isinstance(pezzo, bytes):
            try:
                pezzo = pezzo.decode(codifica or "utf-8")
            except (LookupError, ValueError):  # codifica sconosciuta, o un nome che non può esserlo
                pezzo = lettori._decodifica(pezzo)
        testo += pezzo
    return testo


def _indirizzi(valore: str) -> list[str]:
    valore = valore[:2000]  # la ricerca qui sotto rallenta con il quadrato della lunghezza
    try:
        trovati = [a for _, a in email.utils.getaddresses([valore]) if "@" in a]
    except INCOMPRENSIBILE:
        trovati = []
    trovati = trovati or re.findall(r"[^\s<>,;:\"()]+@[^\s<>,;:\"()]+", valore)
    return sorted({re.sub(r"\s", "", a).lower() for a in trovati})


def mittenti(testata: bytes) -> list[str]:
    """Gli indirizzi del campo Da, in minuscolo, per `mittenti_esclusi`."""
    try:
        # Solo i campi: il corpo si legge altrove, con un limite di tempo.
        campi = email.parser.BytesParser(policy=email.policy.compat32).parsebytes(testata[:MASSIMA_TESTATA], headersonly=True)
        return _indirizzi(_intestazioni(campi).get("from", ""))
    except INCOMPRENSIBILE:
        return []


def escluso(indirizzi: list[str], esclusi: tuple[str, ...]) -> bool:
    """`esclusi`: indirizzi interi, o «@dominio», che vale anche per i suoi sottodomini."""
    return any(i == e or e.startswith("@") and (i.endswith(e) or i.endswith("." + e[1:]) and "@" in i)
               for i in indirizzi for e in esclusi)


def _data(valore: str) -> str:
    try:
        quando = email.utils.parsedate_to_datetime(valore[:200])
        if quando.tzinfo is None:
            quando = quando.replace(tzinfo=dt.timezone.utc)
        return locale(quando)
    except (*INCOMPRENSIBILE, OverflowError, OSError):
        return ""


def locale(quando: dt.datetime) -> str:
    return quando.astimezone().replace(tzinfo=None).isoformat(timespec="minutes")


# --- corpo ---

def _byte(parte: email.message.Message) -> bytes:
    try:
        return parte.get_payload(decode=True) or b""
    except INCOMPRENSIBILE:
        return str(parte.get_payload()).encode("utf-8", "replace")


def _nome(parte: email.message.Message) -> str:
    try:
        return _riga(decodifica(_grezzo(parte.get_filename() or "")[:2000]), 1000)
    except INCOMPRENSIBILE:
        return ""


def _testo(parte: email.message.Message) -> str:
    grezzo = _byte(parte)
    try:
        codifica = codecs.lookup(parte.get_content_charset() or "utf-8").name
        testo = lettori._decodifica(grezzo) if codifica in CODIFICHE_LENTE else grezzo.decode(codifica)
    except (*INCOMPRENSIBILE, UnicodeDecodeError):
        testo = lettori._decodifica(grezzo)
    if parte.get_content_type() == "text/html":
        try:
            return lettori._html(testo)
        except INCOMPRENSIBILE:
            return re.sub(r"<[^<>]*>", " ", testo)
    return testo.replace("\r\n", "\n")


def _e_allegato(parte: email.message.Message) -> bool:
    tipo = parte.get_content_type()
    if tipo == "message/rfc822":
        return True
    if parte.is_multipart():
        return False
    if parte.get_content_disposition() == "attachment" or not tipo.startswith("text/"):
        return True
    return bool(_nome(parte)) or tipo not in ("text/plain", "text/html")


def _testi(parte: email.message.Message) -> str:
    """Il testo da leggere. Di più versioni dello stesso testo si tiene quella semplice, se dice qualcosa."""
    if _e_allegato(parte):
        return ""
    if not parte.is_multipart():
        return _testo(parte)
    figli = [(f.get_content_type(), _testi(f).strip()) for f in parte.get_payload()]
    if parte.get_content_type() != "multipart/alternative":
        return "\n\n".join(t for _, t in figli if t)
    semplici = [t for tipo, t in figli if tipo == "text/plain" and t]
    altri = [t for tipo, t in figli if tipo != "text/plain" and t]
    if semplici and (not altri or len(semplici[0]) * 10 > len(altri[-1])):  # «il tuo programma non legge l'HTML» non basta
        return semplici[0]
    return altri[-1] if altri else ""


def _parti(m: email.message.Message):
    """(parte, livello) di tutte le parti, anche dentro i messaggi inoltrati come allegato: la posta certificata viaggia così."""
    da_vedere = [(m, 0)]
    while da_vedere:
        parte, livello = da_vedere.pop()
        yield parte, livello
        inoltrato = parte.get_content_type() == "message/rfc822"
        if parte.is_multipart() and not (inoltrato and livello == LIVELLI):
            livello += inoltrato
            da_vedere += [(p, livello) for p in reversed(parte.get_payload())]


RISERVATI = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)\s*(\.|$)", re.I)  # per Windows sono dispositivi, con qualsiasi estensione


def nome_sicuro(nome: str, tipo: str, numero: int) -> str:
    """Un nome solo, senza cartelle né caratteri che un disco rifiuta, con un'estensione anche quando manca."""
    nome = re.sub(r'[<>:"/\\|?*]', "_", re.split(r"[/\\]", nome)[-1]).strip(". ")
    if nome.lower() == "smime.p7m":
        return "smime.eml.p7m"  # dentro la firma c'è un messaggio
    if RISERVATI.match(nome):
        nome = "_" + nome
    base, estensione = os.path.splitext(nome)
    if estensione.lower() not in lettori.LEGGIBILI | lettori.NON_LETTI:
        giusta = {"image/jpeg": ".jpg", "text/plain": ".txt", "message/rfc822": ".eml", "text/html": ".html"}.get(tipo) or (
            mimetypes.guess_extension(tipo) if tipo not in ("application/octet-stream", *BUSTE) else None)
        if giusta and (giusta in lettori.LEGGIBILI | lettori.NON_LETTI or not estensione):
            base, estensione = nome, giusta
    return (base or f"allegato-{numero}")[:MASSIMO_NOME] + estensione[:20]


def _allegati(m: email.message.Message) -> tuple[list[Allegato], str]:
    esito, manca, byte = [], "", 0
    for parte, livello in _parti(m):
        if parte is m and parte.is_multipart() or not _e_allegato(parte):
            continue
        tipo = parte.get_content_type()
        if tipo in FIRME:
            continue  # la firma del messaggio, senza niente da leggere
        if len(esito) == MASSIMI_ALLEGATI:
            manca = f"più di {MASSIMI_ALLEGATI} allegati: letti i primi"
            break
        if byte > MASSIMI_BYTE:
            manca = "allegati troppo grandi: letti i primi"
            break
        nome = _nome(parte)
        if tipo == "message/rfc822":
            if livello == LIVELLI:
                manca = f"più di {LIVELLI} messaggi uno dentro l'altro: letti i primi"
            try:
                dentro = parte.get_payload(0)
                contenuto = dentro.as_bytes(policy=email.policy.compat32)
                nome = nome or _riga(decodifica(_intestazioni(dentro).get("subject", "")), MASSIMO_NOME) or "messaggio"
            except (*INCOMPRENSIBILE, UnicodeError):
                contenuto, manca = b"", "un messaggio allegato non si legge"
        else:
            contenuto = _byte(parte)
        byte += len(contenuto)
        in_linea = (tipo.startswith("image/") and parte.get_content_disposition() != "attachment"
                    and bool(parte.get("content-id") or parte.get_content_disposition() == "inline"))
        if in_linea and len(contenuto) < IMMAGINE_PICCOLA:
            continue
        esito.append(Allegato(nome_sicuro(nome, tipo, len(esito) + 1), contenuto, in_linea))
    return esito, manca


def apri(contenuto: bytes) -> Messaggio:
    """Non solleva: di un messaggio incomprensibile resta quello che si è capito, e `manca` lo dice."""
    esito = Messaggio(SENZA_OGGETTO, "", "", "", "")
    try:
        _riempi(esito, contenuto)
    except MemoryError:
        raise
    except Exception:  # noqa: BLE001 - un messaggio solo, scritto da chiunque, non deve fermare la casella
        esito.manca = ROVINATO
    return esito


def _riempi(esito: Messaggio, contenuto: bytes) -> None:
    m = email.message_from_bytes(contenuto, policy=email.policy.compat32)
    campi = _intestazioni(m)
    esito.oggetto = _riga(decodifica(campi.get("subject", "")), 500) or SENZA_OGGETTO
    esito.da = _riga(decodifica(campi.get("from", "")), 300)
    esito.a = _riga(", ".join(decodifica(campi[c]) for c in ("to", "cc") if campi.get(c)), 2000)
    esito.data = _data(campi.get("date", ""))
    try:
        testo = _testi(m)
        esito.testo = pulisci(testo[:lettori.MASSIMO_TESTO]).strip()
        if len(testo) > lettori.MASSIMO_TESTO:
            esito.manca = "testo troppo lungo: letta la prima parte"
    except INCOMPRENSIBILE:
        esito.manca = "il testo non si legge"
    try:
        esito.allegati, manca = _allegati(m)
        esito.manca = esito.manca or manca
    except INCOMPRENSIBILE:
        esito.manca = esito.manca or "gli allegati non si leggono"
    if not campi and not esito.testo and contenuto.strip():
        esito.manca = ROVINATO
