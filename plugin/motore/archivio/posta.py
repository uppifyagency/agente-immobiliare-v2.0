"""La copia locale di una casella di posta: scarica solo quello che manca e segue spostamenti e cancellazioni.

Sta in <archivio>/posta/casella-<indirizzo intero>/:
    messaggi/ab/<impronta>.eml   un file per messaggio, con il nome dato dal contenuto: lo stesso messaggio in due cartelle è
                                 un file solo
    copia.sqlite                 quali messaggi stanno in quale cartella, e quelli che il server non consegna

Regole:
- prima si leggono gli elenchi di tutte le cartelle, poi si scarica: un messaggio spostato si riconosce da dimensione e testata
  e non si riscarica, anche quando il server rinumera la cartella (UIDVALIDITY nuova);
- un messaggio si toglie dalla copia quando manca per due giri completi: può essere stato spostato mentre si leggevano gli
  elenchi. Con un errore, un'interruzione o una casella di colpo vuota la copia resta com'è;
- ogni gruppo scaricato è salvo subito: il giro dopo riprende da lì;
- un accesso rifiutato non si ripete finché qualcuno non riscrive la password.
"""
import datetime as dt
import errno
import hashlib
import os
import re
import shutil
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .. import agenzia
from . import imap, messaggi
from .indice import percorso_lungo as _lungo
from .indice import piega

CARTELLA = "posta"
GRUPPO_MESSAGGI = 40
GRUPPO_BYTE = 8 * 1024 * 1024
TENTATIVI = 3               # giri a vuoto su un messaggio che non arriva
GIORNI_RIPROVA = 1          # poi si richiede ogni tanto: il guasto può passare
CHIUSURE = 3                # giri di fila in cui il server chiude appena arriva la password
CADUTE = 3                  # di fila, senza un messaggio nuovo in mezzo
CADUTE_UTILI = 12           # in un giro: quelle che dicono qual è il messaggio che fa cadere la connessione
PAUSA = 3                   # secondi prima di riconnettersi, ogni volta il doppio
SPAZIO_MINIMO = 5 * 1024 ** 3
POCHI_MESSAGGI = 10         # una casella più piena che di colpo è vuota è un guasto
FUORI_DI_BASE = {"\\junk", "\\trash", "\\drafts"}
NOMI_FUORI_DI_BASE = {"spam", "junk", "junk mail", "junk e-mail", "junk email", "posta indesiderata", "indesiderata", "trash",
                      "cestino", "posta eliminata", "deleted items", "deleted messages", "drafts", "draft", "bozze"}

COPIATO, TROPPO_GRANDE, NON_CONSEGNATO = "copiato", "troppo_grande", "non_consegnato"
TENUTO = 2  # in `sparito`, dove 1 vuol dire che mancava già al giro completo prima

SCHEMA = """
create table if not exists messaggio(
  impronta text primary key, byte integer not null, dichiarati integer, testata text not null, arrivo text not null,
  mittenti text not null, stato text not null, provato text not null, sparito integer not null default 0) without rowid;
create index if not exists messaggio_dichiarati on messaggio(dichiarati);
create table if not exists posto(
  cartella text not null, validita integer not null, uid integer not null, impronta text not null,
  primary key(cartella, validita, uid)) without rowid;
create index if not exists posto_impronta on posto(impronta);
create table if not exists tentativo(
  cartella text not null, validita integer not null, uid integer not null, quanti integer not null,
  primary key(cartella, validita, uid)) without rowid;
create table if not exists meta(chiave text primary key, valore text);
"""


def cartella_casella(archivio: Path, indirizzo: str) -> Path:
    # L'indirizzo intero: due caselle con lo stesso nome prima della chiocciola non si mescolano. Il prefisso evita i nomi
    # che Windows si riserva, come «aux».
    return archivio / CARTELLA / f"casella-{indirizzo}"


def copie_presenti(archivio: Path) -> list[str]:
    """Gli indirizzi che hanno una copia su questo computer."""
    base = archivio / CARTELLA
    return sorted(d.name.removeprefix("casella-") for d in base.glob("casella-*") if d.is_dir()) if base.is_dir() else []


def _forme(cartella: imap.Cartella) -> list[set[str]]:
    """Come si può chiamare la cartella e ognuna di quelle che la contengono: il nome solo, o il percorso."""
    livelli = [piega(x) for x in cartella.livelli]
    return [{livelli[k], "/".join(livelli[:k + 1]), piega(cartella.separatore).join(livelli[:k + 1])}
            for k in range(len(livelli)) if livelli[k] != "inbox" or len(livelli) == 1]


def dividi(casella: agenzia.Casella, cartelle: list[imap.Cartella]) -> tuple[list[imap.Cartella], list[imap.Cartella]]:
    """(da copiare, lasciate fuori). Una cartella esclusa porta con sé le sottocartelle, INBOX no: su certi server contiene
    tutto. Senza `cartelle_escluse` restano fuori spam, cestino e bozze."""
    if casella.cartelle_escluse is None:
        segnate = [c.livelli for c in cartelle if c.segni & FUORI_DI_BASE]

        def fuori(c: imap.Cartella) -> bool:
            livelli = [piega(x) for x in c.livelli]
            # Il nome vale in cima, o subito sotto INBOX o [Gmail]: «Clienti/Bozze» è una cartella dell'agenzia.
            cima = livelli[1:2] if livelli[0] in ("inbox", "[gmail]", "[google mail]") else livelli[:1]
            return bool(set(cima) & NOMI_FUORI_DI_BASE) or any(c.livelli[:len(s)] == s for s in segnate)
    else:
        escluse = {piega(x) for x in casella.cartelle_escluse}

        def fuori(c: imap.Cartella) -> bool:
            return any(forme & escluse for forme in _forme(c))
    esito: tuple[list, list] = ([], [])
    for c in cartelle:
        esito[fuori(c)].append(c)
    return esito


def _senza_riscontro(casella: agenzia.Casella, cartelle: list[imap.Cartella]) -> list[str]:
    """Le cartelle da escludere che sul server non ci sono: forse sono scritte male, e verrebbero copiate."""
    noti = {n for c in cartelle for forme in _forme(c) for n in forme}
    return [x for x in casella.cartelle_escluse or () if piega(x) not in noti]


@dataclass
class Esito:
    completo: bool = False
    scaricati: int = 0
    riconosciuti: int = 0
    tolti: int = 0
    cartelle: list[str] = field(default_factory=list)
    lasciate_fuori: list[str] = field(default_factory=list)
    errori: list[str] = field(default_factory=list)
    avvisi: list[str] = field(default_factory=list)
    fermato: bool = False  # al limite di tempo: non è un errore


def _senza_coda(testata: bytes) -> bytes:
    return testata.replace(b"\r\n", b"\n").strip(b"\n")


def _testata(contenuto: bytes) -> bytes:
    fine = re.search(rb"\r?\n\r?\n", contenuto)
    return contenuto[:fine.start()] if fine else contenuto


CON_NUMERO = re.compile(rb"^message-id:\s*\S", re.I | re.M)


def _impronta(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


class Copia:
    def __init__(self, archivio: Path, casella: agenzia.Casella):
        self.casella = casella
        self.cartella = cartella_casella(archivio, casella.indirizzo)
        self.cartella.mkdir(parents=True, exist_ok=True)
        self.c = sqlite3.connect(self.cartella / "copia.sqlite", timeout=60)
        self.c.row_factory = sqlite3.Row
        try:
            self.c.execute("pragma secure_delete=on")
            self.c.executescript(SCHEMA)
        except sqlite3.DatabaseError as errore:
            self.c.close()
            if isinstance(errore, sqlite3.OperationalError):
                raise imap.ErrorePosta("la copia locale non risponde: riprova tra poco") from None
            raise imap.ErrorePosta(f"la copia locale è rovinata: cancella la cartella {self.cartella}, il prossimo aggiornamento "
                                   "la rifà dal server") from None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.c.close()

    # --- lettura, per l'indice ---

    def file(self, impronta: str) -> Path:
        return self.cartella / "messaggi" / impronta[:2] / f"{impronta}.eml"

    def contenuto(self, impronta: str) -> bytes:
        with open(_lungo(str(self.file(impronta))), "rb") as f:
            return f.read()

    def presenti(self, solo: list[str] | None = None) -> dict[str, tuple[sqlite3.Row, tuple[str, ...]]]:
        """{impronta: (riga, cartelle)} dei messaggi che stanno in almeno una cartella."""
        dove = "" if solo is None else f"where m.impronta in ({','.join('?' * len(solo))}) "
        esito: dict = {}
        for r in self.c.execute("select m.*, p.cartella from messaggio m join posto p on p.impronta=m.impronta "
                                f"{dove}group by m.impronta, p.cartella order by p.cartella", solo or []):
            esito.setdefault(r["impronta"], (r, []))[1].append(r["cartella"])
        return {k: (r, tuple(c)) for k, (r, c) in esito.items()}

    def in_attesa(self) -> dict[str, sqlite3.Row]:
        """I messaggi che non sono più in nessuna cartella e che il prossimo giro completo può togliere."""
        return {r["impronta"]: r for r in self.c.execute(
            "select * from messaggio where impronta not in (select impronta from posto)")}

    # --- accesso rifiutato ---

    def rifiutata(self) -> str:
        r = self.c.execute("select valore from meta where chiave='rifiutata'").fetchone()
        return r[0] if r else ""

    def segna_rifiutata(self, quando: str) -> None:
        with self.c:
            if quando:
                self.c.execute("insert or replace into meta values('rifiutata', ?)", (quando,))
            else:
                self.c.execute("delete from meta where chiave in ('rifiutata', 'chiusure')")

    def dimentica_tentativi(self) -> None:
        """--riprova: si richiedono anche i messaggi che il server non consegnava."""
        with self.c:
            self.c.execute("delete from tentativo")
            self.c.execute("delete from posto where impronta in (select impronta from messaggio where stato=?)", (NON_CONSEGNATO,))

    def _chiuso_in_accesso(self) -> None:
        """Riprovare subito con una password sbagliata può far bloccare la casella: un tentativo per giro, e pochi giri."""
        with self.c:
            self.c.execute("insert into meta values('chiusure', '1') on conflict do update set valore=valore+1")
        if int(self.c.execute("select valore from meta where chiave='chiusure'").fetchone()[0]) >= CHIUSURE:
            self.segna_rifiutata(dt.datetime.now().isoformat(timespec="minutes"))

    def _stesso_servizio(self) -> None:
        """Con un altro fornitore la numerazione dei messaggi riparte: i posti di prima indicherebbero messaggi diversi. Quelli
        già copiati si riconoscono dalla testata."""
        ora = f"{self.casella.server} {self.casella.utente}"
        prima = self.c.execute("select valore from meta where chiave='servizio'").fetchone()
        with self.c:
            if prima and prima[0] != ora:
                self.c.execute("delete from posto")
                self.c.execute("delete from tentativo")
            self.c.execute("insert or replace into meta values('servizio', ?)", (ora,))

    # --- il giro ---

    def aggiorna(self, password: str, scaduto: Callable[[], bool] = lambda: False,
                 su_nuovi: Callable[[list[str]], None] = lambda _: None) -> Esito:
        """`su_nuovi` riceve le impronte appena salvate, gruppo per gruppo: si cercano prima che il giro finisca."""
        self._scaduto, self._su_nuovi = scaduto, su_nuovi
        self.esito = esito = Esito()
        quando = self.rifiutata()
        if quando:
            esito.errori.append(f"accesso rifiutato il {quando.replace('T', ' alle ')}: per non far bloccare la casella non ci si riprova. "
                                f"Riscrivi la password con `{agenzia.PYTHON} -m motore.archivio password {self.casella.indirizzo}`")
            return esito
        self._contati: set[tuple] = set()          # (cartella, validità, uid) già contati in questo giro
        self._soli: set[tuple] = set()             # da chiedere uno alla volta
        self._caduti: set[tuple] = set()           # la connessione è caduta mentre viaggiavano da soli
        self._testate_chieste: set[tuple] = set()
        self._da_scaricare: set[tuple] = set()     # la testata non arriva: si chiede il messaggio intero
        self._ricaduti: set[tuple] = set()         # già dati per persi, e la connessione è caduta di nuovo
        self._stesso_servizio()
        self._spariti = self._verifica_file()
        cadute = utili = 0
        while True:
            prima, saputo = esito.scaricati, self._saputo()
            try:
                with imap.Casella(self.casella.server, self.casella.porta, self.casella.utente, password) as server:
                    self.segna_rifiutata("")
                    self._giro(server)
                break
            except imap.AccessoRifiutato as errore:
                self.segna_rifiutata(dt.datetime.now().isoformat(timespec="minutes"))
                esito.errori.append(str(errore))
                break
            except imap.CadutaInAccesso as errore:
                self._chiuso_in_accesso()
                esito.errori.append(f"{errore}. Si riprova al prossimo aggiornamento, poche volte: può voler dire che la password è sbagliata")
                break
            except imap.Caduta as errore:
                if self._saputo() > saputo and utili < CADUTE_UTILI:
                    utili += 1  # si è stretto il cerchio sul messaggio che fa cadere: al ritorno si passa oltre
                else:
                    cadute = 1 if esito.scaricati > prima else cadute + 1
                if cadute >= CADUTE or scaduto():
                    esito.errori.append(f"{errore}. Si riprende al prossimo aggiornamento")
                    break
                time.sleep(PAUSA * 2 ** max(cadute - 1, 0))
            except imap.ErrorePosta as errore:
                esito.errori.append(str(errore))
                break
        esito.completo = esito.completo and not esito.errori
        if esito.completo and not self._in_sospeso:
            self._pota()
        return esito

    def _saputo(self) -> int:
        return sum(map(len, (self._soli, self._caduti, self._testate_chieste, self._da_scaricare, self._ricaduti)))

    def _verifica_file(self) -> int:
        """Un file della copia sparito o tagliato si riscarica. Torna quanti sono."""
        qui = {}
        base = self.cartella / "messaggi"
        for gruppo in os.scandir(_lungo(str(base))) if base.is_dir() else []:
            if gruppo.is_dir():
                with os.scandir(gruppo.path) as voci:
                    qui.update({v.name: v.stat().st_size for v in voci})
        persi = [(r[0],) for r in self.c.execute("select impronta, byte from messaggio") if qui.get(f"{r[0]}.eml") != r[1]]
        with self.c:
            self.c.executemany("delete from posto where impronta=?", persi)
            self.c.executemany("delete from messaggio where impronta=?", persi)
        return len(persi)

    def _giro(self, server: imap.Casella) -> None:
        esito = self.esito
        self._non_scritti: set[int | None] = set()  # quanto sono grandi i messaggi che il disco non lascia scrivere
        self._in_sospeso = False  # un messaggio in elenco che non è arrivato: potrebbe essere uno di quelli che sembrano spariti
        esito.completo, esito.errori, esito.avvisi = False, [], []  # dopo una caduta si ricomincia dagli elenchi
        if self._spariti:
            esito.avvisi.append(f"{self._spariti} messaggi non erano più nella copia e si riscaricano. Se succede a ogni aggiornamento li "
                                "toglie l'antivirus: escludi la cartella dell'archivio")
        try:
            tutte = server.cartelle()
        except imap.Rifiutata as errore:
            raise imap.ErrorePosta(f"elenco delle cartelle: {errore}") from None
        if not tutte:
            raise imap.ErrorePosta("il server non mostra nessuna cartella: la copia resta com'era")
        dentro, fuori = dividi(self.casella, tutte)
        esito.cartelle, esito.lasciate_fuori = [c.nome for c in dentro], [c.nome for c in fuori]
        esito.avvisi += [f"cartella esclusa non trovata: «{n}». Se è scritta male, viene copiata" for n in _senza_riscontro(self.casella, tutte)]

        elenchi: dict[imap.Cartella, tuple[int, set[int]]] = {}
        for c in dentro:
            if self._fermati():
                return
            try:
                elenchi[c] = server.elenco(c)
            except imap.Rifiutata as errore:
                esito.errori.append(f"cartella «{c.nome}» non letta: {errore}. Se non serve, aggiungila a cartelle_escluse")
        avuti = self.c.execute("select count(*) from messaggio where not sparito").fetchone()[0]
        if elenchi and not esito.errori and avuti > POCHI_MESSAGGI and not any(uid for _, uid in elenchi.values()):
            raise imap.ErrorePosta("la casella è di colpo vuota: la copia resta com'era. Se l'hai svuotata tu, toglila e rimettila")
        self._togli_posti(dentro, elenchi, {c.nome for c in fuori})

        for c, (validita, uid) in elenchi.items():
            avuti = {r[0] for r in self.c.execute("select uid from posto where cartella=? and validita=?", (c.nome, validita))}
            mancano = sorted(uid - avuti, reverse=True)  # prima i più recenti: sono quelli che si cercano
            if not mancano:
                continue
            try:
                if server.apri(c)[0] != validita:
                    raise imap.Rifiutata("il server l'ha rinumerata durante il giro")
                if not self._scarica(server, c, validita, mancano):
                    return
            except imap.Rifiutata as errore:
                esito.errori.append(f"cartella «{c.nome}» letta in parte: {errore}. Si riprova al prossimo aggiornamento")
        esito.completo = self._richiedi_perduti(server, elenchi)

    def _fermati(self) -> bool:
        self.esito.fermato = self._scaduto()
        return self.esito.fermato

    def _togli_posti(self, dentro, elenchi, escluse: set[str]) -> None:
        """I messaggi che non sono più in una cartella. I file restano fino a _pota: servono a riconoscere quelli spostati."""
        non_lette = {c.nome for c in dentro if c not in elenchi}
        letti = {c.nome: v for c, v in elenchi.items()}
        via, scelti = [], []
        for r in self.c.execute("select cartella, validita, uid, impronta from posto"):
            if r["cartella"] in non_lette:
                continue
            validita, uid = letti.get(r["cartella"], (None, ()))
            if r["validita"] != validita or r["uid"] not in uid:
                via.append(tuple(r)[:3])
                if r["cartella"] in escluse:
                    scelti.append((r["impronta"],))
        with self.c:
            self.c.executemany("delete from posto where cartella=? and validita=? and uid=?", via)
            self.c.executemany("delete from tentativo where cartella=? and validita=? and uid=?", via)
            # Una cartella esclusa l'ha scelta una persona: questi escono subito, senza aspettare un altro giro.
            self.c.executemany("update messaggio set sparito=1 where impronta=?", scelti)

    def _scarica(self, server: imap.Casella, cartella: imap.Cartella, validita: int, mancano: list[int]) -> bool:
        """False se il tempo è finito."""
        for i in range(0, len(mancano), imap.PASSO_UID):
            gruppo = mancano[i:i + imap.PASSO_UID]
            schede = server.schede(gruppo)
            for u in gruppo:
                if u not in schede:  # appena cancellato, e il prossimo elenco non l'avrà, o un guasto del server
                    self._rinuncia(server, cartella, validita, u, None)
            restano = self._riconosci(server, cartella, validita, schede)
            soli = {r[0] for r in self.c.execute("select uid from tentativo where cartella=? and validita=?", (cartella.nome, validita))}
            soli |= {u for nome, v, u in self._soli | self._caduti if (nome, v) == (cartella.nome, validita)}
            for uid in self._gruppi(restano, schede, soli):
                if self._fermati():
                    return False
                if shutil.disk_usage(self.cartella).free < SPAZIO_MINIMO:
                    raise imap.ErrorePosta("poco spazio sul disco: servono almeno 5 GB liberi per copiare la posta")
                self._scarica_gruppo(server, cartella, validita, uid, schede)
        return True

    @staticmethod
    def _gruppi(uid: list[int], schede: dict[int, imap.Scheda], soli: set[int]):
        """Gruppi piccoli in numero e in byte. Un messaggio enorme, o su cui si è già inciampato, viaggia da solo."""
        gruppo, byte = [], 0
        for u in uid:
            n = schede[u].byte or 0
            solo = u in soli or n > GRUPPO_BYTE
            if gruppo and (solo or len(gruppo) == GRUPPO_MESSAGGI or byte + n > GRUPPO_BYTE):
                yield gruppo
                gruppo, byte = [], 0
            if solo:
                yield [u]
            else:
                gruppo.append(u)
                byte += n
        if gruppo:
            yield gruppo

    def _riconosci(self, server, cartella, validita: int, schede: dict[int, imap.Scheda]) -> list[int]:
        """Collega i messaggi che la copia ha già, perché spostati, copiati in due cartelle o rinumerati. Torna gli altri. Uno
        senza Message-ID, o che somiglia a due diversi, si riscarica: due avvisi automatici possono avere la stessa testata."""
        simili: dict[int, list[tuple[str, str]]] = {}
        for u, s in schede.items():
            if s.byte is not None and (cartella.nome, validita, u) not in self._da_scaricare:
                trovati = [(r["testata"], r["impronta"]) for r in self.c.execute(
                    "select testata, impronta from messaggio where dichiarati=? and stato<>?", (s.byte, NON_CONSEGNATO))]
                if trovati:
                    simili[u] = trovati
        noti = []
        if simili:
            try:
                testate = server.testate(sorted(simili))
            except imap.Caduta:
                self._da_scaricare |= {(cartella.nome, validita, u) for u in simili}
                raise
            except imap.Rifiutata:
                testate = {}
            for u, testata in testate.items():
                sua = _impronta(_senza_coda(testata))
                uguali = [impronta for t, impronta in simili[u] if t == sua]
                if len(uguali) == 1 and CON_NUMERO.search(testata):
                    noti.append((cartella.nome, validita, u, uguali[0]))
        with self.c:
            self.c.executemany("insert or replace into posto values(?,?,?,?)", noti)
        self.esito.riconosciuti += len(noti)
        collegati = {n[2] for n in noti}
        return [u for u in sorted(schede, reverse=True) if u not in collegati]

    def _conta(self, chiave: tuple) -> int:
        """Quanti giri sono andati a vuoto su questo messaggio. Al massimo uno per giro: la rete può cadere molte volte di fila."""
        with self.c:
            if chiave not in self._contati:
                self._contati.add(chiave)
                self.c.execute("insert into tentativo values(?,?,?,1) on conflict do update set quanti=quanti+1", chiave)
        return self.c.execute("select quanti from tentativo where cartella=? and validita=? and uid=?", chiave).fetchone()[0]

    def _rinuncia(self, server, cartella, validita: int, uid: int, scheda: imap.Scheda | None) -> None:
        """Per questo giro. Dopo qualche giro a vuoto resta una voce segnalata, e il messaggio si richiede ogni tanto."""
        if self._conta((cartella.nome, validita, uid)) < TENTATIVI:
            self._in_sospeso = True
            self.esito.avvisi.append(f"cartella «{cartella.nome}»: qualche messaggio non è arrivato, si richiede al prossimo aggiornamento")
            return
        testata = self._sola_testata(server, cartella, validita, uid) if scheda else b""
        self.esito.avvisi.append(f"cartella «{cartella.nome}»: qualche messaggio il server non lo consegna. Si richiede una volta al "
                                 "giorno, o subito con `aggiorna --riprova`")
        self._su_nuovi(self._salva(cartella, validita, uid, testata, scheda or imap.Scheda(None, ""), NON_CONSEGNATO))

    def _sola_testata(self, server, cartella, validita: int, uid: int) -> bytes:
        chiave = (cartella.nome, validita, uid)
        if chiave in self._testate_chieste:  # la connessione è caduta anche su questa
            return b""
        self._testate_chieste.add(chiave)
        try:
            return server.testate([uid]).get(uid, b"")
        except imap.Rifiutata:
            return b""

    def _scarica_gruppo(self, server, cartella, validita: int, uid: list[int], schede) -> None:
        chiavi = {(cartella.nome, validita, u) for u in uid}
        solo = uid[0] if len(uid) == 1 else None
        if solo is not None and (schede[solo].byte or 0) > imap.MASSIMO_MESSAGGIO:
            testata = self._sola_testata(server, cartella, validita, solo)
            if testata:
                self._su_nuovi(self._salva(cartella, validita, solo, testata, schede[solo], TROPPO_GRANDE))
            else:
                self._rinuncia(server, cartella, validita, solo, schede[solo])
            return
        if solo is not None and chiavi <= self._caduti:
            self._rinuncia(server, cartella, validita, solo, schede[solo])
            return
        try:
            arrivati = server.messaggi(uid)
        except imap.Caduta:
            # Al ritorno questi viaggiano uno alla volta, e quello su cui si cade da solo si lascia al prossimo giro.
            (self._soli if solo is None else self._caduti).update(chiavi)
            if solo is not None:
                self._conta(*chiavi)  # subito: se il giro finisce qui, il prossimo sa già da chi guardarsi
            raise
        except imap.Rifiutata:
            arrivati = {}
        self._su_nuovi([i for u, corpo in arrivati.items() for i in self._salva(cartella, validita, u, corpo, schede[u], COPIATO)])
        for u in uid:
            if u not in arrivati:
                if solo is None:  # uno solo può far rifiutare tutto il gruppo
                    self._scarica_gruppo(server, cartella, validita, [u], schede)
                else:
                    self._rinuncia(server, cartella, validita, u, schede[u])

    def _richiedi_perduti(self, server, elenchi: dict) -> bool:
        """I messaggi che il server non consegnava: il guasto può essere passato. False se il tempo è finito."""
        oggi = dt.date.today()
        perduti = [(provato, n, u, impronta, c, validita) for n, (c, (validita, _)) in enumerate(elenchi.items())
                   for provato, u, impronta in self.c.execute(
                       "select m.provato, p.uid, p.impronta from posto p join messaggio m on m.impronta=p.impronta where m.stato=? "
                       "and p.cartella=? and p.validita=? and m.provato<=?",
                       (NON_CONSEGNATO, c.nome, validita, str(oggi - dt.timedelta(GIORNI_RIPROVA)))).fetchall()]
        aperta = None
        for _, _, u, impronta, c, validita in sorted(perduti, key=lambda p: p[:4]):  # prima chi aspetta da più tempo
            if self._fermati():
                return False
            if len(self._ricaduti) >= CADUTE:  # gli altri al prossimo giro: questo deve poter finire
                return True
            with self.c:  # prima di chiedere: se la connessione cade qui, al ritorno si passa oltre
                self.c.execute("update messaggio set provato=? where impronta=?", (str(oggi), impronta))
            try:
                if c is not aperta:
                    aperta = None  # se il server rifiuta questa, quella di prima non è più aperta
                    server.apri(c)
                    aperta = c
                scheda = server.schede([u]).get(u)
                enorme = scheda is not None and (scheda.byte or 0) > imap.MASSIMO_MESSAGGIO
                corpo = (server.testate if enorme else server.messaggi)([u]).get(u) if scheda else None
            except imap.Rifiutata:
                continue
            except imap.Caduta:
                self._ricaduti.add((c.nome, validita, u))
                raise
            if corpo:
                self._su_nuovi(self._salva(c, validita, u, corpo, scheda, TROPPO_GRANDE if enorme else COPIATO))
        return True

    def _salva(self, cartella, validita: int, uid: int, contenuto: bytes, scheda: imap.Scheda, stato: str) -> list[str]:
        """L'impronta salvata, o niente se il disco non lascia scrivere."""
        # Un messaggio di cui c'è solo la testata, o niente, non deve confondersi con uno intero uguale.
        impronta = _impronta(contenuto if stato == COPIATO else f"{stato}|{cartella.nome}|{validita}|{uid}|".encode() + contenuto)
        testata = _testata(contenuto)
        file = _lungo(str(self.file(impronta)))
        try:
            os.makedirs(os.path.dirname(file), exist_ok=True)
            with open(file + ".nuovo", "wb") as f:
                f.write(contenuto)
                f.flush()
                os.fsync(f.fileno())  # se manca la corrente resta il file intero, o niente
            os.replace(file + ".nuovo", file)
        except OSError as errore:
            if errore.errno == errno.ENOSPC:
                raise imap.ErrorePosta("il disco è pieno: la copia riprende quando c'è spazio") from None
            self._non_scritti.add(scheda.byte)
            self.esito.avvisi.append("qualche messaggio non si può scrivere sul disco, si richiede al prossimo aggiornamento. Se si "
                                     "ripete lo blocca l'antivirus: escludi la cartella dell'archivio")
            return []
        with self.c:
            self.c.execute("insert or ignore into messaggio values(?,?,?,?,?,?,?,?,0)",
                           (impronta, len(contenuto), scheda.byte, _impronta(_senza_coda(testata)), scheda.arrivo,
                            " ".join(messaggi.mittenti(testata)), stato, str(dt.date.today())))
            self.c.execute("insert or replace into posto values(?,?,?,?)", (cartella.nome, validita, uid, impronta))
            self.c.execute("delete from tentativo where cartella=? and validita=? and uid=?", (cartella.nome, validita, uid))
            if stato == NON_CONSEGNATO and scheda.byte is None:  # può essere uno qualunque di quelli che oggi non hanno un posto
                self.c.execute("update messaggio set sparito=? where not sparito and impronta not in (select impronta from posto)",
                               (TENUTO,))
        self.esito.scaricati += 1
        return [impronta]

    def _pota(self) -> None:
        """Fine di un giro completo: i messaggi che non stanno più in nessuna cartella, e mancavano già al giro prima, si
        cancellano con il loro file. Di quelli mai arrivati interi non c'è niente da aspettare. Uno che può essere proprio il
        messaggio che il server non consegna, o che il disco non lascia scrivere, resta: è l'unica copia."""
        attesi = [r[0] for r in self.c.execute("select m.dichiarati from messaggio m join posto p on p.impronta=m.impronta "
                                               "where m.stato=?", (NON_CONSEGNATO,))]
        grandi = {*attesi, *self._non_scritti} - {None}
        via = [(r["impronta"],) for r in self.c.execute("select * from messaggio where impronta not in (select impronta from posto)")
               if r["stato"] != COPIATO or r["sparito"] and r["dichiarati"] not in grandi and not (r["sparito"] == TENUTO and None in attesi)]
        with self.c:
            self.c.executemany("delete from messaggio where impronta=?", via)
            self.c.execute("update messaggio set sparito=case when impronta in (select impronta from posto) then 0 "
                           "when sparito=? then sparito else 1 end", (TENUTO,))
        self.esito.tolti = len(via)
        tenuti = {f"{r[0]}.eml" for r in self.c.execute("select impronta from messaggio")}
        base = self.cartella / "messaggi"
        for gruppo in list(os.scandir(_lungo(str(base)))) if base.is_dir() else []:
            for v in list(os.scandir(gruppo.path)) if gruppo.is_dir() else []:
                if v.name not in tenuti:
                    try:
                        os.unlink(v.path)
                    except OSError:
                        self.esito.avvisi.append("un messaggio cancellato è ancora aperto in un programma: si cancella al prossimo aggiornamento")
