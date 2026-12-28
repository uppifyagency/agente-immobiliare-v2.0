"""Un giro di aggiornamento dell'indice: cataloga, legge i file nuovi o cambiati, passa in OCR le scansioni, scarica i
calendari e la posta. Le fonti non si modificano mai.

Regole:
- un file cambiato (dimensione o data) si rilegge. Se il contenuto è lo stesso di una voce già letta, come succede per un
  file spostato, copiato o solo toccato, se ne copia il testo: niente lettura e niente OCR;
- una voce sparisce dall'indice solo quando la sua cartella è stata letta davvero. Un disco staccato, un permesso negato o
  una cartella di colpo vuota sono un errore, non una cancellazione;
- ogni file che non si legge resta nell'indice con il suo stato e si trova per nome (indice.SEGNALATI);
- un solo giro alla volta, con un blocco che il sistema toglie da solo se il processo muore;
- `stato.json`, accanto all'indice, dice com'è andato l'ultimo giro e quando è riuscito l'ultimo.
"""
import datetime as dt
import hashlib
import json
import os
import shutil
import sqlite3
import stat as st
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from .. import agenzia
from ..portali import segreti
from . import calendari, imap, indice, indice_posta, lettori, lettura, messaggi, ocr, posta
from .indice import percorso_lungo as _lungo
from .posto import cartella_indice

REGISTRO = "aggiornamento.log"  # quello che i giri pianificati scrivono
STATO = "stato.json"
BLOCCO = "aggiornamento.lock"
MASSIMO_FILE = 200 * 1024 * 1024
SPAZIO_MINIMO = 5 * 1024 ** 3   # sotto, i file rimasti nel cloud non si scaricano
TENTATIVI = 3                   # un file su cui il giro si è interrotto tante volte non si riprova più
FILE_SENZA_RISPOSTA = 3  # file di fila su cui l'OCR non risponde, poi il giro smette: ogni attesa dura minuti
POCHI_EVENTI = 3  # un calendario più pieno che di colpo è vuoto è un guasto del servizio
PAGINE = indice.PAGINE
CAMBIATO = indice.CAMBIATO
PAGINE_A_VOLTA = 10  # ogni quante pagine l'OCR le mette al sicuro
SALTATI = {"thumbs.db", "desktop.ini"}
PACCHETTI = (".app", ".photoslibrary", ".musiclibrary")  # su macOS sembrano file, ma sono cartelle di un programma

RIUSCITO, CON_ERRORI, INTERROTTO, IN_CORSO = "riuscito", "con errori", "interrotto", "in corso"


class GiaInCorso(RuntimeError):
    pass


DOCUMENTI, POSTA = "documenti", "posta"


# --- un giro alla volta ---

class Blocco:
    """Il blocco è del processo, non del file: se il giro muore, il sistema lo toglie."""

    def __init__(self, cartella: Path):
        cartella.mkdir(parents=True, exist_ok=True)
        self._file = open(cartella / BLOCCO, "a+b")

    def __enter__(self):
        try:
            if sys.platform == "win32":
                import msvcrt
                self._file.seek(0)
                msvcrt.locking(self._file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self._file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self._file.close()
            raise GiaInCorso("un aggiornamento è già in corso") from None
        return self

    def __exit__(self, *_):
        if sys.platform == "win32":
            import msvcrt
            self._file.seek(0)
            msvcrt.locking(self._file.fileno(), msvcrt.LK_UNLCK, 1)
        self._file.close()


def in_corso(cartella: Path) -> bool:
    if not cartella.is_dir():
        return False
    try:
        with Blocco(cartella):
            return False
    except GiaInCorso:
        return True


# --- stato ---

def _ora() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def leggi_stato(cartella: Path) -> dict:
    """L'ultimo giro: {} se non ce n'è mai stato uno. Un giro «in corso» senza più il blocco si è interrotto."""
    try:
        stato = json.loads((cartella / STATO).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if stato.get("esito") == IN_CORSO and not in_corso(cartella):
        stato["esito"] = INTERROTTO
        stato["errori"] = ["l'ultimo aggiornamento si è chiuso prima della fine: il prossimo riprende da lì"]
    return stato


def _scrivi_stato(cartella: Path, stato: dict) -> None:
    scrivi_json(cartella / STATO, stato)


def scorda_casella(cartella: Path, indirizzo: str) -> None:
    """Una casella tolta non resta nello stato, dove ci sono i nomi delle sue cartelle, né nel registro."""
    try:
        stato = json.loads((cartella / STATO).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        stato = {}
    if stato:
        stato.get("caselle", {}).pop(indirizzo, None)
        for elenco in ("errori", "avvisi"):
            stato[elenco] = [x for x in stato.get(elenco, []) if indirizzo not in x]
        _scrivi_stato(cartella, stato)
    try:
        (cartella / REGISTRO).write_bytes(b"")
    except OSError:
        pass  # non c'è, o è aperto: riparte da zero da solo quando cresce


def scrivi_json(file: Path, dati: dict) -> None:
    """Il file cambia tutto insieme: chi lo legge non ne trova mai mezzo."""
    provvisorio = file.with_name(file.name + ".nuovo")
    provvisorio.write_text(json.dumps(dati, ensure_ascii=False, indent=1), encoding="utf-8")
    for prova in range(20):
        try:
            os.replace(provvisorio, file)
            return
        except PermissionError:  # su Windows, mentre un altro programma lo sta leggendo
            if prova == 19:
                raise
            time.sleep(0.1)


# --- file system ---

def _data(secondi: float) -> str:
    """L'ora di questo computer. Windows rifiuta le date prima del 1970, che si trovano nei file usciti da ZIP e NAS."""
    try:
        return dt.datetime.fromtimestamp(secondi).isoformat(timespec="minutes")
    except (OSError, OverflowError, ValueError):
        try:
            return (dt.datetime(1970, 1, 1) + dt.timedelta(seconds=secondi)).isoformat(timespec="minutes")
        except OverflowError:
            return ""


def _mostra(percorso: str) -> str:
    """Un nome con caratteri non validi, possibile su NTFS, in una forma che si può scrivere."""
    return percorso.encode("utf-8", "replace").decode("utf-8")


def _collegamento(v: os.DirEntry) -> bool:
    """Un collegamento, o una giunzione di Windows: `is_junction` c'è solo da Python 3.12."""
    return v.is_symlink() or getattr(v.stat(follow_symlinks=False), "st_reparse_tag", 0) == 0xA0000003


def solo_online(s: os.stat_result) -> bool:
    """Il file si vede ma il contenuto sta nel cloud (OneDrive, iCloud, Drive): aprirlo lo scaricherebbe."""
    # Windows: OFFLINE, RECALL_ON_OPEN, RECALL_ON_DATA_ACCESS. macOS: SF_DATALESS.
    return bool(getattr(s, "st_file_attributes", 0) & 0x441000 or getattr(s, "st_flags", 0) & 0x40000000)


def _rimetti_online(percorso: str) -> None:
    """Su Windows ridà lo spazio al file che questo giro ha scaricato. Su macOS lo fa il sistema quando serve spazio."""
    if sys.platform == "win32":
        subprocess.run(["attrib", "+U", "-P", percorso], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def esplora(radice: str, escludi: set[str], salta: str, illeggibili: list[str], collegamenti: list[str]):
    """(percorso relativo, stat) di ogni file; stat è None per un file che iCloud ha tolto dal disco. Cartelle
    illeggibili e collegamenti si annotano, non si seguono."""
    da_vedere = [""]
    while da_vedere:
        relativa = da_vedere.pop()
        assoluta = os.path.join(radice, relativa) if relativa else radice
        try:
            with os.scandir(_lungo(assoluta)) as voci:
                elenco = sorted(voci, key=lambda v: v.name)
        except OSError:
            illeggibili.append(relativa)
            continue
        for v in elenco:
            nome = v.name.lower()
            if nome.startswith(".") and nome.endswith(".icloud"):  # macOS 13 e precedenti: «.a.pdf.icloud» al posto di «a.pdf»
                yield os.path.join(relativa, v.name[1:-7]), None
                continue
            if v.name.startswith((".", "~$")) or nome in SALTATI:
                continue
            rif = os.path.join(relativa, v.name)
            try:
                if _collegamento(v):
                    collegamenti.append(rif)
                elif v.is_dir(follow_symlinks=False):
                    if (indice.piega(v.name) not in escludi and not nome.endswith(PACCHETTI)
                            and os.path.normcase(os.path.join(radice, rif)) != salta):
                        da_vedere.append(rif)
                else:
                    s = v.stat(follow_symlinks=False)
                    if st.S_ISREG(s.st_mode):
                        yield rif, s
            except OSError:
                illeggibili.append(rif)


def _tipo(nome: str, byte: int, online: bool, scarica: bool) -> str:
    """Lo stato di partenza di un file nuovo o cambiato."""
    estensione = os.path.splitext(nome)[1].lower()
    if estensione in lettori.NON_LETTI:
        return "formato_non_letto"
    if estensione not in lettori.LEGGIBILI:
        return "solo_nome"  # video, disegni, programmi: si trovano per nome
    if byte == 0:
        return "senza_testo"
    if byte > MASSIMO_FILE:
        return "troppo_grande"
    return "solo_online" if online and not scarica else "da_leggere"


# --- il giro ---

@dataclass
class Limite:
    """--minuti: il giro si ferma tra un file e l'altro e il prossimo riprende."""
    minuti: float = 0
    partenza: float = 0

    def scaduto(self) -> bool:
        return bool(self.minuti) and time.monotonic() - self.partenza > self.minuti * 60


class Giro:
    def __init__(self, a: agenzia.Agenzia, minuti: float = 0, riprova: bool = False, caselle: dict | None = None):
        self.archivio = a.archivio
        self.cartella = cartella_indice(a)
        self.limite = Limite(minuti, time.monotonic())
        self.errori: list[str] = []
        self.avvisi: list[str] = []
        self.fatti = {"nuovi_o_cambiati": 0, "tolti": 0, "letti": 0, "riconosciuti": 0, "passati_in_ocr": 0, "eventi": 0}
        self.completo = True
        self.riprova = riprova
        self.caselle = {k: v for k, v in (caselle or {}).items() if k in {c.indirizzo for c in self.archivio.caselle}}
        self.ultimo_aperto: tuple[str, messaggi.Messaggio] | None = None
        self.lettura = lettura.Lettura()
        self.manca_una_nuova = False  # una cartella appena indicata non si è potuta leggere
        self.c = indice.apri(self.cartella)

    def tutto(self) -> None:
        self._versione_lettori()
        self._togli_origini("documenti", [str(p) for p in self.archivio.cartelle])
        self._togli_origini("calendari", list(self.archivio.calendari))
        self._togli_origini(POSTA, [c.indirizzo for c in self.archivio.caselle])
        for nome in self.archivio.calendari:
            self._calendario(nome)
        for radice in self.archivio.cartelle:
            self._cataloga(str(radice))
        self._leggi_tutti(DOCUMENTI)
        # Solo ora: fino a qui il testo delle voci sparite serviva ai file spostati, anche in una cartella nuova.
        if self.completo and not self.manca_una_nuova:
            self._pota()
        self._posta()
        self._leggi_tutti(POSTA)
        self._ocr_tutti()
        if sqlite3.sqlite_version_info < (3, 42) and any(self.fatti.values()):
            self.c.execute("insert into testo(testo) values('optimize')")  # toglie dal file le parole dei testi cancellati
            self.c.commit()

    def _versione_lettori(self) -> None:
        r = self.c.execute("select valore from meta where chiave='lettori'").fetchone()
        if r is None or int(r[0]) != lettori.VERSIONE:
            self.c.execute("update voce set mtime_ns=-1, completo='' where fonte='documenti' and online=0")
            self.c.execute("insert or replace into meta values('lettori', ?)", (str(lettori.VERSIONE),))
            self.c.commit()

    def _togli_origini(self, fonte: str, tenute: list[str]) -> None:
        """Una cartella o un calendario tolti da agenzia.toml escono dalla ricerca. Il testo dei documenti si cancella a
        fine lettura: se la cartella ha solo cambiato posto, i file si riconoscono."""
        presenti = [r[0] for r in self.c.execute("select distinct origine from voce where fonte=?", (fonte,))]
        for origine in set(presenti) - set(tenute):
            voci = [r[0] for r in self.c.execute("select id from voce where fonte=? and origine=? and presente=1", (fonte, origine))]
            if fonte == "documenti":
                self.c.executemany("update voce set presente=0 where id=?", [(v,) for v in voci])
            else:
                indice.togli(self.c, voci)
            self.fatti["tolti"] += len(voci)
        self.c.commit()

    def _pota(self) -> None:
        voci = [r[0] for r in self.c.execute("select id from voce where presente=0")]
        indice.togli(self.c, voci)
        self.c.commit()

    # --- documenti ---

    def _cataloga(self, radice: str) -> None:
        errori = len(self.errori)
        nuova = self.c.execute("select 1 from voce where fonte='documenti' and origine=? and presente=1 limit 1",
                               (radice,)).fetchone() is None
        self._cataloga_cartella(radice)
        self.manca_una_nuova |= nuova and len(self.errori) > errori

    def _cataloga_cartella(self, radice: str) -> None:
        if not os.path.isdir(_lungo(radice)):
            self.errori.append(f"cartella non trovata: {radice}. Se sta su un disco esterno, collegalo")
            return
        illeggibili: list[str] = []
        collegamenti: list[str] = []
        vecchie = {r["rif"]: r for r in self.c.execute(
            "select id, rif, byte, mtime_ns, stato, presente, online from voce where fonte='documenti' and origine=?", (radice,))}
        escludi = {indice.piega(n) for n in self.archivio.escludi}
        scarica = self.archivio.solo_online == "leggi"
        viste, strani = set(), []
        for rif, s in esplora(radice, escludi, os.path.normcase(str(self.cartella)), illeggibili, collegamenti):
            viste.add(rif)
            try:
                self._cataloga_file(radice, rif, s, vecchie.get(rif), scarica)
            except (ValueError, OverflowError):  # un nome che non è Unicode valido, una dimensione impossibile
                strani.append(rif)
        if "" in illeggibili:
            self.errori.append(f"cartella non leggibile: {radice}. " + (
                "In Impostazioni di Sistema > Privacy e sicurezza > Accesso completo al disco aggiungi Python"
                if sys.platform == "darwin" else "Controlla i permessi del tuo utente"))
            self.c.commit()
            return
        if not viste and any(r["presente"] for r in vecchie.values()):
            self.errori.append(f"cartella di colpo vuota: {radice}. L'indice resta com'era: se l'hai svuotata tu, toglila "
                               "da agenzia.toml")
            self.c.commit()
            return
        if illeggibili:
            self.errori.append(f"{len(illeggibili)} sottocartelle o file non leggibili in {radice}, per esempio {_mostra(illeggibili[0])}")
        if collegamenti:
            self.avvisi.append(f"{len(collegamenti)} collegamenti non seguiti in {radice}, per esempio {_mostra(collegamenti[0])}")
        if strani:
            self.avvisi.append(f"{len(strani)} file con un nome non valido in {radice}, da rinominare, per esempio {_mostra(strani[0])}")
        ciechi = tuple(x + os.sep for x in illeggibili)
        sparite = [(r["id"],) for rif, r in vecchie.items()
                   if rif not in viste and r["presente"] and not (rif in illeggibili or rif.startswith(ciechi or ("\0",)))]
        self.c.executemany("update voce set presente=0 where id=?", sparite)
        self.fatti["tolti"] += len(sparite)
        self.c.commit()

    def _cataloga_file(self, radice: str, rif: str, s: os.stat_result | None, prima, scarica: bool) -> None:
        if s is None:  # non si sa se è cambiato: quello che si sapeva resta
            if not (prima and prima["presente"]):
                self.c.execute("""insert into voce(fonte, origine, rif, titolo, inizio, online, stato) values('documenti',?,?,?,'',1,
                    'solo_online') on conflict(fonte, origine, rif) do update set presente=1, stato='solo_online', online=1,
                    completo='', mtime_ns=null""", (radice, rif, os.path.basename(rif)))
                voce = self.c.execute("select id from voce where fonte='documenti' and origine=? and rif=?", (radice, rif)).fetchone()[0]
                self._testo(voce, rif, "")
                self._scorda_pagine(voce)
                self.fatti["nuovi_o_cambiati"] += 1
            return
        online = solo_online(s)
        nome = os.path.basename(rif)
        if prima and prima["presente"] and prima["byte"] == s.st_size and prima["mtime_ns"] == s.st_mtime_ns:
            stato = prima["stato"]
            if stato == "non_accessibile" or stato == "solo_online" and (scarica or not online):
                stato = _tipo(nome, s.st_size, online, scarica)
            elif stato in ("da_leggere", "da_ocr") and online and not scarica:
                stato = "solo_online"
            if stato != prima["stato"] or online != bool(prima["online"]):
                self.c.execute("update voce set stato=?, online=?, tentativi=0 where id=?", (stato, online, prima["id"]))
            return
        stato = _tipo(nome, s.st_size, online, scarica)
        data = _data(s.st_mtime)
        self.fatti["nuovi_o_cambiati"] += 1
        # Il testo di prima resta cercabile finché il file non viene riletto. `sha` e `completo` restano: se il
        # contenuto è lo stesso, _leggi_uno se ne accorge.
        self.c.execute(
            """insert into voce(fonte, origine, rif, titolo, inizio, fine, byte, mtime_ns, online, stato)
               values('documenti',?,?,?,?,?,?,?,?,?) on conflict(fonte, origine, rif) do update set inizio=excluded.inizio,
               fine=excluded.fine, byte=excluded.byte, mtime_ns=excluded.mtime_ns, online=excluded.online,
               stato=excluded.stato, motivo='', tentativi=0, presente=1""",
            (radice, rif, nome, data, data, s.st_size, s.st_mtime_ns, online, stato))
        voce = self.c.execute("select id from voce where fonte='documenti' and origine=? and rif=?", (radice, rif)).fetchone()[0]
        if stato == "solo_online" and self._copia_gemella(
                voce, "v.titolo=? and v.byte=? and v.mtime_ns=? and v.origine||v.rif<>?", (nome, s.st_size, s.st_mtime_ns, radice + rif)):
            return  # spostato, e non si può aprire per l'impronta: nome, dimensione e data al nanosecondo bastano
        if stato != "da_leggere" or prima is None:
            self._testo(voce, rif, "")
            self._scorda_pagine(voce)
            self.c.execute("update voce set completo='' where id=?", (voce,))

    def _testo(self, voce: int, rif: str, corpo: str) -> None:
        self.c.execute("update voce set dettagli=json_remove(dettagli, ?) where id=?", (f"$.{CAMBIATO}", voce))
        r = self.c.execute("select origine, titolo, dettagli from voce where id=? and fonte='posta'", (voce,)).fetchone()
        if r:
            indice.metti_testo(self.c, voce, r["titolo"], indice_posta.contesto(r["origine"], json.loads(r["dettagli"])),
                               messaggi.pulisci(corpo))
            return
        cartella, nome = os.path.split(rif)
        indice.metti_testo(self.c, voce, nome, cartella.replace("\\", " / ").replace("/", " / "), corpo)

    def _copia_gemella(self, voce: int, condizione: str, valori: tuple) -> bool:
        """Il testo già letto di una voce con lo stesso contenuto, anche se intanto è sparita. Un allegato divide il tempo con gli
        altri del suo messaggio, un documento ne ha uno suo: a un documento un testo a metà di un allegato non basta."""
        g = self.c.execute(f"select v.id, v.sha, v.completo, v.motivo, t.corpo from voce v join testo t on t.rowid=v.id "
                           f"where v.fonte in ('documenti', 'posta') and v.completo<>'' and {condizione} and (v.fonte='documenti' "
                           "or v.completo<>'letto_in_parte' or (select fonte from voce where id=?)='posta') limit 1", (*valori, voce)).fetchone()
        if g is None:
            return False
        rif = self.c.execute("select rif from voce where id=?", (voce,)).fetchone()[0]
        self._testo(voce, rif, g["corpo"])
        motivo = g["motivo"] if g["completo"] == "letto_in_parte" else ""
        self._scorda_pagine(voce)
        self.c.execute("update voce set stato=?, completo=?, sha=?, motivo=? where id=?",
                       (g["completo"], g["completo"], g["sha"], motivo, voce))
        self.fatti["riconosciuti"] += 1
        return True

    def _in_coda(self, stato: str, fonte: str = ""):
        # Prima i documenti recenti, per ultime le foto: sono tante e di solito senza testo.
        foto = " or ".join(f"lower(rif) like '%{e}'" for e in lettori.IMMAGINI)
        return self.c.execute(f"select id, fonte, origine, rif, online, sha, tentativi, motivo, dettagli from voce where presente=1 "
                              f"and fonte in (?, ?) and stato=? order by online, ({foto}), inizio desc",
                              (fonte or DOCUMENTI, fonte or POSTA, stato)).fetchall()

    def _esito(self, voce: int, stato: str, motivo: str = "") -> None:
        self.c.execute("update voce set stato=?, motivo=?, tentativi=0 where id=?", (stato, motivo, voce))
        if stato != "da_ocr":  # le pagine già riuscite servono solo tra un tentativo e l'altro
            self._scorda_pagine(voce)

    def _scorda_pagine(self, voce: int) -> None:
        self._pagine(voce, {})

    def _pagine(self, voce: int, riuscite: dict[int, str]) -> None:
        """Le pagine già passate in OCR, accanto agli altri dettagli: di un allegato dicono in che messaggio sta."""
        dettagli = json.loads(self.c.execute("select dettagli from voce where id=?", (voce,)).fetchone()[0])
        if riuscite or PAGINE in dettagli:
            dettagli.pop(PAGINE, None)
            dettagli |= {PAGINE: riuscite} if riuscite else {}
            self.c.execute("update voce set dettagli=? where id=?", (json.dumps(dettagli, ensure_ascii=False), voce))

    def _apri_file(self, r) -> bytes:
        if r["fonte"] == POSTA:
            return self._apri_allegato(r)
        with open(_lungo(os.path.join(r["origine"], r["rif"])), "rb") as f:
            return f.read()

    def _apri_allegato(self, r) -> bytes:
        file = json.loads(r["dettagli"])["file"]
        if self.ultimo_aperto is None or self.ultimo_aperto[0] != file:  # un messaggio può avere tanti allegati
            with open(_lungo(str(self.cartella / file)), "rb") as f:
                self.ultimo_aperto = (file, self.lettura.apri(f.read()))
        if self.ultimo_aperto[1].manca == lettura.NON_FINISCE:  # si era letto, se no i suoi allegati non sarebbero in coda
            raise lettura.Interrotta("il messaggio che lo contiene non si finisce di leggere")
        return self.ultimo_aperto[1].allegati[int(r["rif"].split("/", 2)[1]) - 1].contenuto

    def _a_parte(self, r) -> lettura.Lettura:
        """Un file lo ha scritto chiunque: si legge, e si prepara per l'OCR, nel processo con il limite di tempo."""
        self.lettura.insieme(json.loads(r["dettagli"])["file"] if r["fonte"] == POSTA else os.path.join(r["origine"], r["rif"]))
        return self.lettura

    def _uno_alla_volta(self, stato: str, lavora, fonte: str = "") -> None:
        """Ogni file ha il suo esito e il suo commit: un file che fa cadere il processo dopo qualche giro si salta."""
        di_fila = 0
        for r in self._in_coda(stato, fonte):
            if di_fila == FILE_SENZA_RISPOSTA:
                self.errori.append("l'OCR non risponde: ci si riprova al prossimo aggiornamento")
                return
            if self.limite.scaduto():
                self.completo = False
                return
            if r["tentativi"] >= TENTATIVI:
                if stato == "da_leggere" and CAMBIATO in json.loads(r["dettagli"]):  # il testo di prima non è di questo contenuto
                    self._testo(r["id"], r["rif"], "")
                self._esito(r["id"], "errore", r["motivo"] or "la lettura si è interrotta più volte su questo file")
                self.c.commit()
                continue
            if r["online"] and shutil.disk_usage(self.cartella).free < SPAZIO_MINIMO:
                self._esito(r["id"], "solo_online", "poco spazio sul disco per scaricarlo")
                self.c.commit()
                continue
            self.c.execute("update voce set tentativi=tentativi+1 where id=?", (r["id"],))
            self.c.commit()
            passeggero = False
            try:
                lavora(r)
            except lettori.Protetto as errore:
                self._testo(r["id"], r["rif"], "")
                self._esito(r["id"], "protetto", str(errore))
            except (lettori.DaRiprovare, MemoryError) as errore:  # non dipende dal file: si riprova al prossimo giro
                passeggero = isinstance(errore, lettori.Passeggero)
                self.c.execute("update voce set motivo=? where id=?", (str(errore) or "memoria esaurita", r["id"]))
            except lettori.ErroreLettura as errore:
                if stato == "da_leggere":
                    self._testo(r["id"], r["rif"], "")
                self._esito(r["id"], "errore", str(errore))
            except OSError as errore:
                dettagli = self.c.execute("select dettagli from voce where id=?", (r["id"],)).fetchone()[0]
                a_meta = stato == "da_ocr" and PAGINE in json.loads(dettagli)  # un file in uso: le pagine lette servono ancora
                self._esito(r["id"], "da_ocr" if a_meta else "non_accessibile", errore.strerror or type(errore).__name__)
            except (ocr.OcrAssente, lettura.Assente, ImportError):  # manca qualcosa sul computer: nessun file ne ha colpa
                self._esito(r["id"], stato)
                self.c.commit()
                raise
            except Exception as errore:  # noqa: BLE001 - un file strano non ferma gli altri
                self._esito(r["id"], "errore", type(errore).__name__)
            self.c.commit()
            di_fila = di_fila + 1 if passeggero else 0
            if r["online"]:  # anche una scansione, che l'OCR riscarica: tenerle tutte riempirebbe il disco
                _rimetti_online(os.path.join(r["origine"], r["rif"]))

    def _leggi_tutti(self, fonte: str) -> None:
        self._uno_alla_volta("da_leggere", self._leggi_uno, fonte)

    def _leggi_uno(self, r) -> None:
        self._scorda_pagine(r["id"])  # il contenuto o i lettori sono cambiati
        contenuto = self._apri_file(r)
        sha = hashlib.sha256(contenuto).hexdigest()
        if self._copia_gemella(r["id"], "v.sha=?", (sha,)):
            self.c.execute("update voce set tentativi=0 where id=?", (r["id"],))
            return
        self.c.execute("update voce set sha=?, completo='' where id=?", (sha, r["id"]))
        if r["sha"] and r["sha"] != sha:
            self.c.execute("update voce set dettagli=json_set(dettagli, ?, 1) where id=?", (f"$.{CAMBIATO}", r["id"]))
            self.c.commit()  # se il giro si ferma qui, il prossimo deve saperlo
        if os.path.splitext(r["rif"])[1].lower() in lettori.IMMAGINI:
            if not self._vale_ancora(r["id"]):
                self._testo(r["id"], r["rif"], "")
            self._esito(r["id"], "da_ocr")
            return
        letto = self._a_parte(r).leggi(contenuto, r["rif"])
        if not (letto.pagine_ocr and self._vale_ancora(r["id"])):
            self._testo(r["id"], r["rif"], letto.testo)
        self.fatti["letti"] += 1
        if letto.pagine_ocr:
            self._esito(r["id"], "da_ocr")
        else:
            self._finito(r["id"], letto.testo, letto.manca)

    def _vale_ancora(self, voce: int) -> bool:
        """Se il contenuto non è cambiato, le pagine di un OCR di prima si cercano finché quello nuovo non ne dà altre."""
        r = self.c.execute("select v.dettagli, t.corpo from voce v join testo t on t.rowid=v.id where v.id=?", (voce,)).fetchone()
        return r is not None and bool(r["corpo"]) and CAMBIATO not in json.loads(r["dettagli"])

    def _finito(self, voce: int, testo: str, manca: str = "") -> None:
        stato = "letto_in_parte" if manca else "letto" if any(x.isalnum() for x in testo) else "senza_testo"
        self._esito(voce, stato, manca)
        self.c.execute("update voce set completo=? where id=?", (stato, voce))

    def _ocr_tutti(self) -> None:
        if not self._in_coda("da_ocr") or self.limite.scaduto():
            self.completo = self.completo and not self._in_coda("da_ocr")
            return
        try:
            with ocr.Motore() as motore:
                if not motore.lingua.lower().startswith("it"):
                    self.avvisi.append(f"OCR in lingua {motore.lingua}: per l'italiano aggiungi la lingua in Impostazioni > "
                                       "Data/ora e lingua > Lingua")
                self._uno_alla_volta("da_ocr", lambda r: self._ocr_uno(motore, r))
        except ocr.OcrAssente as errore:
            self.errori.append(f"OCR non disponibile: {errore}. Le scansioni restano in attesa")

    def _ocr_uno(self, motore: ocr.Motore, r) -> None:
        contenuto = self._apri_file(r)
        if hashlib.sha256(contenuto).hexdigest() != r["sha"]:
            self._esito(r["id"], "da_leggere")  # cambiato durante il giro
            return
        if self._copia_gemella(r["id"], "v.sha=?", (r["sha"],)):  # la stessa scansione in due cartelle
            self.c.execute("update voce set tentativi=0 where id=?", (r["id"],))
            return
        a_parte = self._a_parte(r)
        lette = {int(i): t for i, t in json.loads(r["dettagli"]).get(PAGINE, {}).items()}  # dai tentativi su questo contenuto
        manca, mancate, prima, salvate, fermato = "", {}, len(lette), len(lette), True

        def salva() -> None:
            nonlocal salvate
            if len(lette) >= salvate + PAGINE_A_VOLTA:  # restano anche se il computer si spegne, e chi va avanti non ha fallito
                self._pagine(r["id"], lette)
                self.c.execute("update voce set tentativi=0 where id=?", (r["id"],))
                self.c.commit()
                salvate = len(lette)

        def una_alla_volta() -> Iterator[tuple[int, bytes]]:
            for pagina in a_parte.immagini(contenuto, max(lette, default=-1) + 1):
                yield pagina
                salva()

        def disegnata(i: int) -> bytes:
            salva()
            return a_parte.disegna(contenuto, r["rif"], i)

        try:
            if os.path.splitext(r["rif"])[1].lower() in lettori.IMMAGINI:
                try:
                    motore.immagine(contenuto, r["rif"], una_alla_volta(), lette)
                except lettori.ErroreLettura as errore:
                    if not lette:
                        raise
                    mancate = {max(lette) + 1: errore}
                    manca = f"OCR fermo dopo la pagina {max(lette) + 1}"
                testo = "\n\n".join(lette.values()).strip()
            else:
                pagine, quali, manca = a_parte.pagine_pdf(contenuto, r["rif"])
                mancate = motore.pagine_pdf(tuple(i for i in quali if i not in lette), disegnata, lette)
                for i, letta in lette.items():
                    pagine[i] = f"{pagine[i].strip()}\n{letta}".strip()
                testo = "\n\n".join(pagine)
                if mancate:
                    manca = "; ".join(filter(None, [manca, f"OCR non riuscito alle pagine {lettori.elenco(list(mancate))}"]))
            fermato = False
        finally:  # anche se qualcuno ferma il giro qui: al prossimo non si rifanno
            self._pagine(r["id"], lette)
            avanti = fermato and len(lette) > prima
            self.c.execute("update voce set tentativi=? where id=?", (0 if avanti else r["tentativi"] + 1, r["id"]))
            self.c.commit()
        if lette or not mancate:  # se no in ricerca c'è già quello che si sa
            self._testo(r["id"], r["rif"], testo[:lettori.MASSIMO_TESTO])
        if r["tentativi"] + 1 < TENTATIVI:  # le pagine lette si cercano già, le altre si riprovano; quelle rovinate no
            for tipo in (lettori.Passeggero, lettori.DaRiprovare):
                if any(isinstance(e, tipo) for e in mancate.values()):
                    raise tipo(manca)
        if len(testo) > lettori.MASSIMO_TESTO:
            manca = manca or lettori.TROPPO_LUNGO
        self.fatti["passati_in_ocr"] += 1
        self._finito(r["id"], testo, manca)

    # --- posta ---

    def _posta(self) -> None:
        versione = f"{lettori.VERSIONE}.{messaggi.VERSIONE}"
        self.c.execute("update voce set stato='da_leggere' where fonte='posta' and stato='non_accessibile'")
        self.c.commit()
        for casella in self.archivio.caselle:
            try:
                self._casella(casella, versione)
            except Exception as errore:  # noqa: BLE001 - una casella non ferma le altre
                self.c.rollback()
                self._errore_casella(casella, str(errore) if isinstance(errore, (imap.ErrorePosta, segreti.ErroreSegreti, lettura.Assente))
                                     else f"errore inatteso: {type(errore).__name__}")
        tolte = set(posta.copie_presenti(self.cartella)) - {c.indirizzo for c in self.archivio.caselle}
        self.avvisi += [f"casella {x}: non è più in agenzia.toml ma la sua copia è ancora qui: cancellala con "
                        f"`{agenzia.PYTHON} -m motore.archivio togli-casella {x}`" for x in sorted(tolte)]

    def _errore_casella(self, casella: agenzia.Casella, testo: str) -> None:
        self.errori.append(f"casella {casella.indirizzo}: {testo}")
        self.caselle[casella.indirizzo] = {**self.caselle.get(casella.indirizzo, {}), "esito": CON_ERRORI}

    def _casella(self, casella: agenzia.Casella, versione: str) -> None:
        chiave = f"posta:{casella.indirizzo}"  # con quale versione dei lettori è stata letta
        self.c.execute("insert or ignore into meta values(?, ?)", (chiave, versione))
        rileggi = self.c.execute("select valore from meta where chiave=?", (chiave,)).fetchone()[0] != versione
        password = segreti.leggi(agenzia.segreto_casella(casella.indirizzo))
        with posta.Copia(self.cartella, casella) as copia:
            if self.riprova:
                copia.dimentica_tentativi()
            indicizza = indice_posta.IndicePosta(self.c, lambda nome, byte: _tipo(nome, byte, False, False), self.cartella,
                                                 self.lettura.apri)
            if password and not self.limite.scaduto():
                fatto = copia.aggiorna(password, self.limite.scaduto, lambda nuovi: indicizza.aggiungi(copia, nuovi))
            else:
                fatto = posta.Esito(fermato=bool(password))
                if not password:
                    fatto.errori.append("manca la password su questo computer: scrivila con "
                                        f"`{agenzia.PYTHON} -m motore.archivio password {casella.indirizzo}`")
            self.fatti["tolti"] += indicizza.allinea(copia, fatto.completo, rileggi)
            if indicizza.non_aperti:
                fatto.avvisi.append(f"{len(indicizza.non_aperti)} messaggi della copia non si aprono e per ora non si trovano: ci si riprova "
                                    "al prossimo aggiornamento")
            else:
                self.c.execute("insert or replace into meta values(?, ?)", (chiave, versione))
                self.c.commit()
            quanti = copia.c.execute("select count(*) from messaggio").fetchone()[0]
        self.fatti["messaggi"] = self.fatti.get("messaggi", 0) + fatto.scaricati
        self.completo = self.completo and not fatto.fermato
        self.avvisi += [f"casella {casella.indirizzo}: {x}" for x in dict.fromkeys(fatto.avvisi)]
        esito = CON_ERRORI if fatto.errori else RIUSCITO if fatto.completo else INTERROTTO
        prima = self.caselle.get(casella.indirizzo, {})
        self.caselle[casella.indirizzo] = {
            "esito": esito, "ultima_riuscita": _ora() if esito == RIUSCITO else prima.get("ultima_riuscita", ""), "messaggi": quanti,
            "cartelle": fatto.cartelle or prima.get("cartelle", []),
            "lasciate_fuori": fatto.lasciate_fuori if fatto.cartelle else prima.get("lasciate_fuori", [])}
        self.errori += [f"casella {casella.indirizzo}: {x}" for x in fatto.errori]

    # --- calendari ---

    def _calendario(self, nome: str) -> None:
        try:
            self._leggi_calendario(nome)
        except Exception as errore:  # noqa: BLE001 - un calendario non ferma i documenti
            self.c.rollback()
            self.errori.append(f"calendario «{nome}»: {_manca_libreria(errore) or f'errore inatteso: {type(errore).__name__}'}")

    def _leggi_calendario(self, nome: str) -> None:
        try:
            indirizzo = segreti.leggi(agenzia.segreto_calendario(nome))
            if not indirizzo:
                raise calendari.ErroreCalendario("manca l'indirizzo segreto su questo computer: rilancia la configurazione guidata")
            eventi, saltati = calendari.leggi(calendari.scarica(indirizzo))
        except (calendari.ErroreCalendario, segreti.ErroreSegreti) as errore:
            self.errori.append(f"calendario «{nome}»: {errore}")
            return
        vecchi = {r["rif"]: r for r in self.c.execute(
            "select id, rif, sha, inizio, fine, stato from voce where fonte='calendari' and origine=?", (nome,))}
        if not eventi and len(vecchi) > POCHI_EVENTI:
            self.errori.append(f"calendario «{nome}»: di colpo vuoto, gli eventi di prima restano nell'indice. Se l'hai svuotato "
                               "tu, toglilo da agenzia.toml")
            return
        if saltati:
            self.avvisi.append(f"calendario «{nome}»: {saltati} eventi scritti in modo non riconosciuto, non indicizzati")
        visti = set()
        for e in eventi:
            visti.add(e.uid)
            prima = vecchi.get(e.uid)
            if prima is None or prima["sha"] != e.impronta:
                self.c.execute(
                    """insert into voce(fonte, origine, rif, titolo, inizio, fine, sha, stato, dettagli) values('calendari',?,?,?,?,?,?,
                       'letto',?) on conflict(fonte, origine, rif) do update set titolo=excluded.titolo, inizio=excluded.inizio,
                       fine=excluded.fine, sha=excluded.sha, dettagli=excluded.dettagli""",
                    (nome, e.uid, e.titolo, e.inizio, e.fine, e.impronta, json.dumps(e.dettagli, ensure_ascii=False)))
            voce = self.c.execute("select id from voce where fonte='calendari' and origine=? and rif=?", (nome, e.uid)).fetchone()[0]
            if prima is None or prima["sha"] != e.impronta:
                indice.metti_testo(self.c, voce, e.titolo, f"{nome}\n{e.contesto}", e.descrizione)
                self.fatti["eventi"] += 1
            self.c.execute("delete from quando where voce=?", (voce,))
            self.c.executemany("insert into quando values(?,?,?)", [(voce, i, f) for i, f in e.volte])
        # Alcuni servizi pubblicano solo gli ultimi mesi: un evento più vecchio del primo pubblicato è uscito dalla
        # finestra, non è stato cancellato, e resta. Un appuntamento di oggi o futuro che manca è stato cancellato.
        singoli = [e.inizio for e in eventi if "si_ripete" not in e.dettagli]
        soglia = min([*singoli, dt.date.today().isoformat()])
        tolti = []
        for rif, r in vecchi.items():
            if rif not in visti:
                ultima = self.c.execute("select max(fine) from quando where voce=?", (r["id"],)).fetchone()[0] or r["fine"]
                if ultima >= soglia:
                    tolti.append(r["id"])
        indice.togli(self.c, tolti)
        self.fatti["tolti"] += len(tolti)
        self.c.commit()


def _manca_libreria(errore: Exception) -> str:
    if not isinstance(errore, ImportError):
        return ""
    return f"manca la libreria {errore.name}: dalla cartella agente-immobiliare-v2.0 rilancia `{agenzia.PYTHON} -m pip install -e .`"


def aggiorna(a: agenzia.Agenzia, minuti: float = 0, da_capo: bool = False, riprova: bool = False) -> dict:
    """Un giro intero. Torna lo stato, lo stesso scritto in stato.json. GiaInCorso se ne gira un altro."""
    if a.archivio is None:
        raise agenzia.ErroreConfigurazione(
            f"in agenzia.toml non c'è [archivio]: rilancia `{agenzia.COMANDO_CONFIGURA}` e rispondi sì all'archivio")
    cartella = cartella_indice(a)
    with Blocco(cartella):
        try:
            prima = json.loads((cartella / STATO).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            prima = {}
        stato = {"esito": IN_CORSO, "inizio": _ora(), "fine": "", "ultima_riuscita": prima.get("ultima_riuscita", "")}
        if a.archivio.caselle:
            stato["caselle"] = prima.get("caselle", {})
        _scrivi_stato(cartella, stato)
        giro = None
        errori, avvisi = [], []
        try:
            if da_capo:
                indice.cancella(cartella)
            giro = Giro(a, minuti, riprova, stato.get("caselle"))
            errori, avvisi = giro.errori, giro.avvisi
            if riprova:
                # Un file tornato solo online, se non si può riscaricare, tiene il testo che ha.
                quali = "" if a.archivio.solo_online == "leggi" else " and online=0"
                giro.c.execute("update voce set completo='' where stato='letto_in_parte'" + quali)
                giro.c.execute("update voce set mtime_ns=-1 where stato in ('errore', 'letto_in_parte')" + quali)
                giro.c.execute("update voce set stato='da_leggere', completo='', tentativi=0 where fonte='posta' and rif like '%/%' "
                               "and stato in ('errore', 'letto_in_parte')")
                indice.togli(giro.c, [r[0] for r in giro.c.execute(  # tornano dalla copia, letti da capo
                    "select id from voce where fonte='posta' and motivo=?", (lettura.NON_FINISCE,))])
            giro.tutto()
            stato["esito"] = CON_ERRORI if errori else RIUSCITO if giro.completo else INTERROTTO
            if not giro.completo:
                avvisi.append("fermato al limite di tempo: il prossimo aggiornamento riprende da qui")
        except KeyboardInterrupt:
            stato["esito"] = INTERROTTO
            raise
        except Exception as errore:  # noqa: BLE001 - lo stato deve dirlo, chiunque l'abbia lanciato
            stato["esito"] = CON_ERRORI
            errori.append(str(errore) if isinstance(errore, (indice.ErroreIndice, lettura.Assente))
                          else indice.spiega(errore) if isinstance(errore, sqlite3.Error)
                          else _manca_libreria(errore) or f"errore inatteso: {type(errore).__name__}")
        finally:
            if giro:
                stato["fatti"] = giro.fatti
                if giro.caselle:
                    stato["caselle"] = giro.caselle
                giro.lettura.chiudi()
                giro.c.close()
            stato.update(fine=_ora(), errori=errori, avvisi=avvisi)
            if stato["esito"] == RIUSCITO:
                stato["ultima_riuscita"] = stato["fine"]
            _scrivi_stato(cartella, stato)
        return stato
