"""Un server IMAP di prova, in TLS su questo computer, e i messaggi inventati da metterci.

Registra ogni comando ricevuto. Un comando che cambierebbe qualcosa finisce in `scritture`, e un BODY[] senza PEEK segna il
messaggio come letto, come farebbe un server vero. Il certificato si crea a ogni esecuzione: nel repo non c'è nessuna chiave.
"""
import base64
import datetime as dt
import ipaddress
import re
import socket
import ssl
import threading
from dataclasses import dataclass, field
from email.message import EmailMessage
from pathlib import Path

PASSWORD = "prova-non-vera"
LETTURA = {"CAPABILITY", "LOGIN", "AUTHENTICATE", "LIST", "EXAMINE", "FETCH", "UID FETCH", "LOGOUT"}


def certificato(cartella: Path, nome: str = "localhost") -> tuple[Path, Path]:
    """(certificato, chiave) che valgono per questo computer con quel nome."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    chiave = ec.generate_private_key(ec.SECP256R1())
    chi = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, nome)])
    adesso = dt.datetime.now(dt.timezone.utc)
    nomi = [x509.DNSName(nome)] + ([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))] if nome == "localhost" else [])
    cert = (x509.CertificateBuilder().subject_name(chi).issuer_name(chi).public_key(chiave.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(adesso - dt.timedelta(days=1))
            .not_valid_after(adesso + dt.timedelta(days=2)).add_extension(x509.SubjectAlternativeName(nomi), False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), True).sign(chiave, hashes.SHA256()))
    dove = cartella / f"{nome}.pem", cartella / f"{nome}.key"
    dove[0].write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    dove[1].write_bytes(chiave.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return dove


def utf7(nome: str) -> bytes:
    """Il nome di una cartella come lo manda un server: UTF-7 modificato."""
    def pezzo(m):
        return "&" + base64.b64encode(m[0].encode("utf-16-be")).decode().rstrip("=").replace("/", ",") + "-"
    return re.sub(r"[^\x20-\x7e]+", pezzo, nome.replace("&", "&-")).encode("ascii")


@dataclass
class CartellaFinta:
    messaggi: dict[int, bytes] = field(default_factory=dict)
    validita: int = 1
    segni: str = ""
    prossimo: int = 1

    def metti(self, contenuto: bytes) -> int:
        self.messaggi[self.prossimo] = contenuto
        self.prossimo += 1
        return self.prossimo - 1

    def rinumera(self) -> None:
        """Quello che succede quando il servizio ricostruisce la cartella."""
        tutti = list(self.messaggi.values())
        self.validita, self.messaggi, self.prossimo = self.validita + 1, {}, 100
        for m in tutti:
            self.metti(m)


class Riagganciato(Exception):
    pass


class ServerImap:
    def __init__(self, certificato_e_chiave: tuple[Path, Path], utente="info@example.com", password=PASSWORD):
        self.utente, self.password = utente, password
        self.cartelle: dict[str, CartellaFinta] = {"INBOX": CartellaFinta()}
        self.comandi: list[str] = []         # tutti, nell'ordine; gli accessi senza argomenti
        self.scritture: list[str] = []       # quelli che cambierebbero qualcosa
        self.letti: set[int] = set()         # segnati come letti per colpa di un BODY[] senza PEEK
        self.scaricati: list[int] = []       # uid dei messaggi interi consegnati
        self.accessi = 0
        # Guasti
        self.capacita = "IMAP4rev1 AUTH=PLAIN"
        self.no_accesso = "[AUTHENTICATIONFAILED] Invalid credentials"
        self.no_cartelle: dict[str, str] = {}    # cartella: perché non si apre
        self.no_messaggi: set[int] = set()       # uid che fanno rifiutare tutta la richiesta
        self.cade_su: dict[int, int] = {}        # uid: quante volte la connessione cade mentre lo manda
        self.muti: set[int] = set()              # uid in elenco che non arrivano mai
        self.senza_corpo: set[int] = set()       # uid di cui arriva la scheda ma non il contenuto
        self.limite_dopo = 0                     # dopo tanti messaggi interi, il servizio chiede di rallentare
        self.limite_subito = False               # lo stesso, dal primo
        self.cade_testata: set[int] = set()      # uid su cui la connessione cade anche per la sola testata
        self.dimensioni: dict[int, int] = {}     # uid: dimensione dichiarata al posto di quella vera
        self.chiude_in_accesso = False           # invece di dire che la password è sbagliata
        self.no_testate = False
        self.elenco_monco = False
        self.senza_validita = False
        self.dopo_elenco = None                  # chiamata quando il client ha letto gli elenchi
        self.separatore = "/"
        contesto = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        contesto.load_cert_chain(*certificato_e_chiave)
        principale = socket.create_server(("127.0.0.1", 0))
        self.porta = principale.getsockname()[1]
        self._contesto = contesto
        self._prese = [principale]
        try:  # «localhost» è prima ::1: se lì non risponde nessuno, Windows perde circa due secondi a ogni connessione
            self._prese.append(socket.create_server(("::1", self.porta), family=socket.AF_INET6))
        except OSError:
            pass
        for ascolta in self._prese:
            threading.Thread(target=self._accetta, args=(ascolta,), daemon=True).start()

    def __getitem__(self, nome: str) -> CartellaFinta:
        return self.cartelle.setdefault(nome, CartellaFinta())

    def chiudi(self) -> None:
        for ascolta in self._prese:
            ascolta.close()

    close = chiudi

    def _accetta(self, ascolta: socket.socket) -> None:
        while True:
            try:
                presa, _ = ascolta.accept()
            except OSError:
                return
            threading.Thread(target=self._sessione, args=(presa,), daemon=True).start()

    def _sessione(self, presa: socket.socket) -> None:
        try:
            presa.settimeout(20)
            with self._contesto.wrap_socket(presa, server_side=True) as s:
                with s.makefile("rb") as righe:
                    self._parla(s, righe)
        except (OSError, Riagganciato):
            pass  # il client ha chiuso, o il test ha chiesto di far cadere la connessione
        finally:
            presa.close()

    def _parla(self, s, righe) -> None:
        s.sendall(b"* OK pronto\r\n")
        dentro, aperta = False, None
        while riga := righe.readline():
            sigla, _, resto = riga.rstrip(b"\r\n").partition(b" ")
            nome, _, argomenti = resto.partition(b" ")
            comando = nome.decode().upper()
            if comando == "UID":
                secondo, _, argomenti = argomenti.partition(b" ")
                comando = f"UID {secondo.decode().upper()}"
            self.comandi.append(comando if comando in ("LOGIN", "AUTHENTICATE") else f"{comando} {argomenti.decode('latin-1')}".strip())
            if comando not in LETTURA:
                self.scritture.append(comando)
            no = b""
            if comando == "CAPABILITY":
                s.sendall(f"* CAPABILITY {self.capacita}\r\n".encode())
            elif comando in ("LOGIN", "AUTHENTICATE"):
                self.accessi += 1
                if comando == "LOGIN":
                    m = re.fullmatch(rb'"((?:\\.|[^"\\])*)" "((?:\\.|[^"\\])*)"', argomenti)
                    dato = tuple(re.sub(rb"\\(.)", rb"\1", x) for x in m.groups()) if m else None
                else:
                    s.sendall(b"+ \r\n")
                    dato = tuple(base64.b64decode(righe.readline()).split(b"\0")[1:])
                dentro = dato == (self.utente.encode(), self.password.encode())
                if self.chiude_in_accesso and not dentro:
                    s.sendall(b"* BYE\r\n")
                    raise Riagganciato
                no = b"" if dentro else self.no_accesso.encode()
            elif comando == "LOGOUT":
                s.sendall(b"* BYE\r\n" + sigla + b" OK\r\n")
                return
            elif not dentro:
                no = b"prima l'accesso"
            elif comando == "LIST":
                for n, c in self.cartelle.items():
                    s.sendall(f'* LIST ({c.segni}) "{self.separatore}" "'.encode() + utf7(n).replace(b"\\", b"\\\\").replace(b'"', b'\\"') + b'"\r\n')
            elif comando in ("EXAMINE", "SELECT"):
                grezzo = re.sub(rb"\\(.)", rb"\1", argomenti.strip()[1:-1])
                nome_cartella = next((n for n in self.cartelle if utf7(n) == grezzo), None)
                if nome_cartella is None or nome_cartella in self.no_cartelle:
                    no = self.no_cartelle.get(nome_cartella, "non esiste").encode()
                else:
                    aperta = self.cartelle[nome_cartella]
                    s.sendall(f"* {len(aperta.messaggi)} EXISTS\r\n".encode())
                    if not self.senza_validita:
                        s.sendall(f"* OK [UIDVALIDITY {aperta.validita}] ok\r\n".encode())
            elif comando in ("FETCH", "UID FETCH"):
                no = self._consegna(s, aperta, comando, argomenti)
            else:
                no = b"comando non ammesso"
            esito = b" NO " + no if no else b" OK [READ-ONLY] fatto" if comando == "EXAMINE" else b" OK fatto"
            s.sendall(sigla + esito + b"\r\n")

    def _consegna(self, s, aperta: CartellaFinta, comando: str, argomenti: bytes) -> bytes:
        quali, _, voci = argomenti.decode().partition(" ")
        voluti = set()
        for tratto in quali.split(","):
            da, _, a = tratto.partition(":")
            voluti |= set(range(int(da), int(a or da) + 1))
        elenco = list(enumerate(sorted(aperta.messaggi), 1))
        scelti = [(n, u) for n, u in elenco if (u if comando == "UID FETCH" else n) in voluti]
        intero = re.search(r"BODY(\.PEEK)?\[\]", voci)
        if intero and self.no_messaggi & {u for _, u in scelti}:
            return b"[SERVERBUG] errore interno"
        if self.no_testate and "HEADER" in voci:
            return b"non ora"
        for n, u in scelti[:-1] if self.elenco_monco and voci == "(UID)" else scelti:
            contenuto = aperta.messaggi[u]
            if voci != "(UID)" and u in self.muti or intero and u in self.senza_corpo:
                continue
            if "RFC822.SIZE" in voci:
                s.sendall(f'* {n} FETCH (UID {u} RFC822.SIZE {self.dimensioni.get(u, len(contenuto))} '
                          f'INTERNALDATE "02-Jan-2030 10:00:00 +0000")\r\n'.encode())
            elif "BODY" in voci:
                if "PEEK" not in voci:
                    self.letti.add(u)
                    self.scritture.append("BODY senza PEEK")
                if not intero and u in self.cade_testata:
                    raise Riagganciato
                if intero and self.limite_subito or intero and self.limite_dopo and len(self.scaricati) >= self.limite_dopo:
                    return b"[OVERQUOTA] Account exceeded bandwidth limits"
                corpo = contenuto if intero else contenuto.partition(b"\r\n\r\n")[0] + b"\r\n\r\n"
                testa = f"* {n} FETCH (UID {u} BODY[{'' if intero else 'HEADER'}] {{{len(corpo)}}}\r\n".encode()
                if intero and self.cade_su.get(u):
                    self.cade_su[u] -= 1
                    s.sendall(testa + corpo[:len(corpo) // 2])
                    raise Riagganciato
                s.sendall(testa + corpo + b")\r\n")
                if intero:
                    self.scaricati.append(u)
            else:
                s.sendall(f"* {n} FETCH (UID {u})\r\n".encode())
        if voci == "(UID)" and self.dopo_elenco:
            self.dopo_elenco()
        return b""


# --- messaggi inventati ---

def messaggio(oggetto="Prova", testo="testo di prova", da="Anna Prova <anna@example.org>", a="info@example.com",
              data="Wed, 02 Jan 2030 10:00:00 +0000", numero="", html="", allegati=(), in_linea=()) -> bytes:
    """`allegati`: (nome, contenuto, tipo). `in_linea`: immagini dentro il testo."""
    m = EmailMessage()
    m["Subject"], m["From"], m["To"], m["Date"] = oggetto, da, a, data
    m["Message-ID"] = f"<{numero or oggetto.encode().hex()[:40]}@example.com>"
    m.set_content(testo)
    if html:
        m.add_alternative(html, subtype="html")
    for nome, contenuto, tipo in in_linea:
        m.add_attachment(contenuto, *tipo.split("/"), filename=nome, disposition="inline", cid="<img@example.com>")
    for nome, contenuto, tipo in allegati:
        m.add_attachment(contenuto, *tipo.split("/"), filename=nome)
    return m.as_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
