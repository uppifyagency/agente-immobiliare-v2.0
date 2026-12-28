"""Una casella IMAP in sola lettura.

Il client conosce solo i comandi di COMANDI, e di un messaggio solo le richieste di RICHIESTE: qualunque altra cosa si ferma
qui, prima di arrivare al server. Le cartelle si aprono con EXAMINE e i messaggi si leggono con BODY.PEEK, quindi la
casella resta com'era, messaggi da leggere compresi. Solo TLS dal primo byte, con il certificato verificato.

Gli errori non riportano mai la password, né il testo mandato dal server, che potrebbe ripeterla.

    with Casella(server, porta, utente, password) as c:
        c.cartelle()                       # [Cartella]
        validita, uid = c.elenco(cartella) # la cartella resta aperta
        c.schede([4, 7])                   # {uid: Scheda(byte, arrivo)}
        c.testate([4, 7]); c.messaggi([4, 7])   # {uid: bytes}
"""
import base64
import binascii
import datetime as dt
import imaplib
import re
import ssl
import time
from collections.abc import Iterable
from dataclasses import dataclass, replace

from ..trasporto import _contesto_tls

PORTA = 993
ATTESA = 60                              # secondi di silenzio prima di dare la connessione per caduta
PASSO_ELENCO = 5000                      # messaggi per volta: di una casella enorme non si aspetta una risposta sola
PASSO_UID = 200                          # uid per comando: alcuni server rifiutano righe lunghe
MASSIMO_MESSAGGIO = 100 * 1024 * 1024    # sopra, si legge solo la testata

SOLO_UID = "(UID)"
SCHEDA = "(UID RFC822.SIZE INTERNALDATE)"
TESTATA = "(UID BODY.PEEK[HEADER])"
INTERO = "(UID BODY.PEEK[])"
RICHIESTE = {SOLO_UID, SCHEDA, TESTATA, INTERO}
COMANDI = {"CAPABILITY", "LOGIN", "AUTHENTICATE", "LIST", "EXAMINE", "FETCH", "UID", "LOGOUT"}

# Servizi Microsoft: dal 2022 IMAP accetta solo OAuth, che qui non c'è.
MICROSOFT = re.compile(r"(^|\.)(office365\.com|office\.com|outlook\.com|hotmail\.com|live\.com|partner\.outlook\.cn)$", re.I)
SOLO_OAUTH = ("Microsoft 365 e Outlook.com non sono supportati: chiedono un accesso OAuth, che l'archivio non ha. "
              "Le altre caselle con IMAP e password funzionano")


class ErrorePosta(RuntimeError):
    """Il testo dice cosa fare."""


class AccessoRifiutato(ErrorePosta):
    """La password non va: riprovarci da soli può far bloccare la casella."""


class Caduta(ErrorePosta):
    """Connessione persa: si può riprendere."""


class CadutaInAccesso(Caduta):
    """Appena arrivata la password. Può essere la rete, o un server che chiude invece di dire che è sbagliata."""


class LimiteDelServizio(ErrorePosta):
    """Il servizio chiede di rallentare: si riprende al prossimo giro."""


class Rifiutata(ErrorePosta):
    """Il server ha detto no a una richiesta sola: il resto della casella si legge."""


@dataclass(frozen=True)
class Cartella:
    grezzo: bytes            # il nome sul server
    nome: str                # quello da mostrare, con gli accenti
    livelli: tuple[str, ...]
    separatore: str
    segni: frozenset[str]    # attributi, in minuscolo: \\trash, \\junk, ...


@dataclass(frozen=True)
class Scheda:
    byte: int | None
    arrivo: str              # AAAA-MM-GGTHH:MM in UTC, "" se il server non lo dice


def contesto() -> ssl.SSLContext:
    c = _contesto_tls()  # certificato e nome del server verificati
    c.minimum_version = ssl.TLSVersion.TLSv1_2
    return c


# --- nomi delle cartelle: UTF-7 modificato (RFC 3501, 5.1.3) ---

def nome_leggibile(grezzo: bytes) -> str:
    """«Attivit&AOA-» -> «Attività». Un nome che non segue la regola si mostra com'è."""
    def pezzo(m: re.Match) -> str:
        if not m[1]:
            return "&"
        b = m[1].replace(b",", b"/")
        return base64.b64decode(b + b"=" * (-len(b) % 4), validate=True).decode("utf-16-be")
    try:
        testo, fine = [], 0
        for m in re.finditer(rb"&([^-]*)-", grezzo):
            testo += [grezzo[fine:m.start()].decode("utf-8"), pezzo(m)]
            fine = m.end()
        return "".join([*testo, grezzo[fine:].decode("utf-8")])
    except (binascii.Error, UnicodeDecodeError):
        return grezzo.decode("utf-8", "replace")


def _tra_virgolette(grezzo: bytes) -> bytes:
    return b'"' + grezzo.replace(b"\\", b"\\\\").replace(b'"', b'\\"') + b'"'


ELENCATA = re.compile(rb'\(([^)]*)\) (?:"((?:\\.|[^"\\])*)"|NIL) (.*)\Z', re.S)


def _cartella(voce) -> Cartella | None:
    """Una riga di LIST: (attributi) separatore nome. Il nome può essere nudo, tra virgolette o un letterale."""
    m = ELENCATA.match(voce[0] if isinstance(voce, tuple) else voce)
    if not m:
        raise ErrorePosta("il server ha mandato un elenco delle cartelle non riconosciuto")
    if isinstance(voce, tuple):
        grezzo = voce[1]
    else:
        grezzo = m[3].strip()
        if grezzo.startswith(b'"'):
            grezzo = re.sub(rb"\\(.)", rb"\1", grezzo[1:-1])
    segni = frozenset(m[1].decode("ascii", "replace").lower().split())
    if segni & {"\\noselect", "\\nonexistent"}:
        return None
    nome = "".join(c if c.isprintable() else "?" for c in nome_leggibile(grezzo))
    separatore = re.sub(rb"\\(.)", rb"\1", m[2] or b"").decode("ascii", "replace")
    return Cartella(grezzo, nome, tuple(nome.split(separatore)) if separatore else (nome,), separatore, segni)


# --- risposte di FETCH ---

def _risposte(dati: Iterable) -> list[tuple[bytes, bytes | None]]:
    """(attributi, letterale) di ogni messaggio. Gli attributi possono arrivare prima o dopo il letterale."""
    esito, aperta = [], None
    for x in dati:
        if isinstance(x, tuple):
            if aperta:
                esito.append(aperta)
            aperta = (x[0], x[1])
        elif isinstance(x, bytes):
            esito.append((aperta[0] + b" " + x, aperta[1]) if aperta else (x, None))
            aperta = None
    return esito + ([aperta] if aperta else [])


def _uid(attributi: bytes) -> int | None:
    m = re.search(rb"\bUID (\d+)", attributi)
    return int(m[1]) if m else None


def _arrivo(attributi: bytes) -> str:
    m = re.search(rb'INTERNALDATE "([^"]+)"', attributi)
    try:
        quando = dt.datetime.strptime(m[1].decode("ascii").strip(), "%d-%b-%Y %H:%M:%S %z")
        return quando.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M")
    except (TypeError, ValueError, OverflowError):
        return ""


def insieme(uid: list[int]) -> str:
    """[1, 2, 3, 7] -> «1:3,7»."""
    tratti: list[list[int]] = []
    for u in sorted(uid):
        if tratti and u == tratti[-1][1] + 1:
            tratti[-1][1] = u
        else:
            tratti.append([u, u])
    return ",".join(str(a) if a == b else f"{a}:{b}" for a, b in tratti)


# --- il protocollo ---

class _Protocollo(imaplib.IMAP4_SSL):
    def _command(self, name, *args):
        richiesta = args[-1] if args else None
        if name not in COMANDI or name == "UID" and args[0] != "FETCH" or name in ("FETCH", "UID") and richiesta not in RICHIESTE:
            raise PermissionError("comando non ammesso: la posta si legge soltanto")
        return super()._command(name, *args)

    def login(self, user, password):
        """Come quella della libreria, che però non mette tra virgolette il nome utente: con uno spazio il comando si spezza."""
        esito, dati = self._simple_command("LOGIN", *(_tra_virgolette(x.encode("ascii")) for x in (user, password)))
        if esito != "OK":
            raise self.error(dati[-1])
        self.state = "AUTH"
        return esito, dati

    def read(self, size):
        if size > MASSIMO_MESSAGGIO * 2:  # la dimensione dichiarata prima era un'altra: non si riempie la memoria
            raise self.abort("risposta troppo grande")
        return super().read(size)


# Quando il no del server chiede di aspettare (RFC 5530, e le parole dei servizi più comuni). Durante l'accesso anche un guasto
# del server non è colpa della password.
LIMITE = re.compile(r"\[(INUSE|LIMIT|OVERQUOTA|THROTTLED)\]|too many|exceeded|throttl|rate.?limit", re.I)
MOMENTANEO = re.compile(LIMITE.pattern + r"|\[(UNAVAILABLE|SERVERBUG)\]|try again later", re.I)


def _testo_del_no(dati) -> str:
    primo = dati[-1] if dati else b""
    return primo.decode("ascii", "replace") if isinstance(primo, bytes) else str(primo)


class Casella:
    def __init__(self, server: str, porta: int, utente: str, password: str):
        self.server = server
        self._persa = False
        self._ora = int(time.time())
        self._connetti(server, porta)
        try:
            self._entra(utente, password)
        except BaseException:
            self.chiudi()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.chiudi()

    def _connetti(self, server: str, porta: int) -> None:
        if MICROSOFT.search(server):
            raise ErrorePosta(SOLO_OAUTH)
        try:
            self._c = _Protocollo(server, porta, ssl_context=contesto(), timeout=ATTESA)
        except ssl.SSLCertVerificationError:
            raise ErrorePosta(f"il certificato di {server} non è valido per questo computer: la password non è partita. Controlla "
                              "il nome del server") from None
        except ssl.SSLError:
            raise ErrorePosta(f"{server}, porta {porta}, non risponde in TLS: la password non è partita. Di solito la porta è 993") from None
        except UnicodeError:
            raise ErrorePosta(f"{server} non è un nome di server valido") from None
        except (OSError, imaplib.IMAP4.error) as errore:
            raise Caduta(f"{server} non risponde ({type(errore).__name__}): controlla rete, nome del server e porta") from None

    def _entra(self, utente: str, password: str) -> None:
        capacita = {str(x).upper() for x in self._c.capabilities}
        if "LOGINDISABLED" in capacita and "AUTH=PLAIN" not in capacita:
            raise ErrorePosta(f"{self.server} non accetta una password, vuole OAuth: questa casella non è supportata")
        semplice = f"{utente}{password}".isascii()
        if not semplice and "AUTH=PLAIN" not in capacita:
            raise ErrorePosta(f"{self.server} non accetta password con lettere accentate o simboli particolari: cambiala")
        try:
            if semplice and "LOGINDISABLED" not in capacita:
                self._c.login(utente, password)
            else:
                self._c.authenticate("PLAIN", lambda _: f"\0{utente}\0{password}".encode("utf-8"))
        except (imaplib.IMAP4.abort, OSError):
            raise CadutaInAccesso(f"{self.server} ha chiuso la connessione durante l'accesso") from None
        except imaplib.IMAP4.error as errore:
            if MOMENTANEO.search(_testo_del_no(errore.args)):
                raise LimiteDelServizio(f"{self.server} per ora non accetta accessi: si riprova al prossimo aggiornamento") from None
            raise AccessoRifiutato(
                f"{self.server} ha rifiutato l'accesso. Controlla la password e che IMAP sia acceso nelle impostazioni della "
                "casella" + (". Gmail vuole una password per le app, non quella dell'account" if "gmail" in self.server
                             or "google" in self.server else "")) from None

    def chiudi(self) -> None:
        """Saluta e chiude. Dopo una caduta non saluta: aspetterebbe il resto di una risposta che non arriva."""
        try:
            if not self._persa:
                self._c.logout()
        except (OSError, imaplib.IMAP4.error):
            pass  # non c'era niente da salvare sul server
        finally:
            try:
                self._c.shutdown()
            except (OSError, ValueError):
                pass  # già chiusa

    def _chiedi(self, funzione, *argomenti) -> list:
        try:
            esito, dati = funzione(*argomenti)
        except (imaplib.IMAP4.abort, OSError) as errore:
            if isinstance(errore, PermissionError) and not errore.errno:
                raise  # è il divieto di _Protocollo: un errore nostro, da non scambiare per la rete
            self._persa = True
            raise Caduta(f"{self.server}: connessione caduta") from None
        except imaplib.IMAP4.error as errore:
            if "got more than" in str(errore):  # riga troppo lunga: il resto della risposta è ancora in viaggio
                self._persa = True
                raise Caduta(f"{self.server} ha mandato una risposta troppo lunga") from None
            raise Rifiutata("il server non ha capito la richiesta") from None
        if esito != "OK":
            if LIMITE.search(_testo_del_no(dati)):
                raise LimiteDelServizio(f"{self.server} ha limitato il traffico di questa casella: si riprende al prossimo aggiornamento")
            raise Rifiutata("il server ha detto no")
        return dati

    def cartelle(self) -> list[Cartella]:
        voci = {v.grezzo: v for x in self._chiedi(self._c.list, '""', "*") if x and (v := _cartella(x))}
        visti: dict[str, int] = {}
        esito = []
        for v in sorted(voci.values(), key=lambda v: v.grezzo):
            visti[v.nome] = visti.get(v.nome, 0) + 1
            esito.append(replace(v, nome=f"{v.nome} ({visti[v.nome]})") if visti[v.nome] > 1 else v)  # il nome fa da chiave
        return esito

    def elenco(self, cartella: Cartella) -> tuple[int, set[int]]:
        """(UIDVALIDITY, uid presenti). Rifiutata se l'elenco non è completo: da uno a metà si dedurrebbero cancellazioni."""
        validita, quanti = self.apri(cartella)
        uid: set[int] = set()
        for da in range(1, quanti + 1, PASSO_ELENCO):
            tratto = f"{da}:{min(da + PASSO_ELENCO - 1, quanti)}"
            uid |= {u for a, _ in _risposte(self._chiedi(self._c.fetch, tratto, SOLO_UID)) if (u := _uid(a))}
        if len(uid) < quanti:
            raise Rifiutata("l'elenco dei messaggi è arrivato incompleto")
        return validita, uid

    def apri(self, cartella: Cartella) -> tuple[int, int]:
        """(UIDVALIDITY, quanti messaggi)."""
        if re.search(rb"[\r\n\0]", cartella.grezzo):
            raise Rifiutata("il nome contiene caratteri non validi")
        quanti = self._chiedi(self._c.select, _tra_virgolette(cartella.grezzo), True)[0]
        validita = self._c.response("UIDVALIDITY")[1][0]
        # Senza UIDVALIDITY gli uid valgono solo ora: con un numero sempre nuovo i messaggi si riconoscono dalla testata.
        return int(validita) if validita else self._ora, int(quanti or 0)

    def _leggi(self, uid: list[int], richiesta: str) -> list[tuple[int, bytes, bytes | None]]:
        voluti, esito = set(uid), []
        for i in range(0, len(uid), PASSO_UID):
            for attributi, corpo in _risposte(self._chiedi(self._c.uid, "FETCH", insieme(uid[i:i + PASSO_UID]), richiesta)):
                if (u := _uid(attributi)) in voluti:
                    esito.append((u, attributi, corpo))
        return esito

    def schede(self, uid: list[int]) -> dict[int, Scheda]:
        esito = {}
        for u, attributi, _ in self._leggi(uid, SCHEDA):
            byte = re.search(rb"RFC822\.SIZE (\d+)", attributi)
            if byte or b"INTERNALDATE" in attributi:
                esito[u] = Scheda(int(byte[1]) if byte else None, _arrivo(attributi))
        return esito

    def testate(self, uid: list[int]) -> dict[int, bytes]:
        return self._corpi(uid, TESTATA)

    def messaggi(self, uid: list[int]) -> dict[int, bytes]:
        return self._corpi(uid, INTERO)

    def _corpi(self, uid: list[int], richiesta: str) -> dict[int, bytes]:
        esito = {}
        for u, attributi, corpo in self._leggi(uid, richiesta):
            if corpo is None:  # un testo corto può arrivare tra virgolette invece che come letterale
                m = re.search(rb'BODY\[(?:HEADER)?\] "((?:\\.|[^"\\])*)"', attributi)
                corpo = re.sub(rb"\\(.)", rb"\1", m[1]) if m else None
            if corpo is not None:
                esito[u] = corpo
        return esito
