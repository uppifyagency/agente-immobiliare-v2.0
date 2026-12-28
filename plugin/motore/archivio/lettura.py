"""La lettura di mail, allegati e documenti in un processo a parte. Li scrive chiunque: un file costruito apposta può tenere occupata
una libreria per ore, o farla cadere. Così si perde quel file solo, e il giro va avanti.

    with Lettura() as l:
        l.apri(contenuto)            # messaggi.Messaggio, con quello che si è riuscito a leggere
        l.leggi(contenuto, nome)     # lettori.Letto, oppure i suoi errori
        l.pagine_pdf(contenuto, nome), l.disegna(contenuto, nome, 0), l.immagini(contenuto)     # per l'OCR

Il limite di tempo lo tiene il processo stesso, con un orologio del sistema che scatta anche dentro una libreria bloccata: se il
giro viene ucciso, nessun processo resta indietro a consumare il computer.

Un'attesa scaduta può anche essere colpa del momento (il computer sospeso, il disco occupato), perciò `Interrotta` si riprova: quante
volte lo decide chi chiama. Se il processo non parte proprio, `Assente`: nessun file ne ha colpa.
"""
import faulthandler
import io
import os
import pickle
import re
import struct
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

from . import indice, lettori, messaggi, ocr

ATTESA_AVVIO = 120
ATTESA_MESSAGGIO = 30    # secondi, più uno per MB
ATTESA_FILE = 300        # un allegato o un documento, più uno per MB
ATTESA_PAGINA = 60       # per disegnare una pagina o preparare un'immagine per l'OCR, più uno per MB
ATTESA_TESTATA = 10
LENTEZZA = 600           # secondi in un giro per un documento, o per gli allegati di un messaggio insieme, oltre al primo di ogni lettura
BYTE_TESTATA = 20_000
NON_FINISCE = "la lettura non finisce: si vede solo la testata"


class Interrotta(lettori.DaRiprovare):
    pass


class Assente(Exception):
    pass


class Lettura:
    def __init__(self):
        self._processo: subprocess.Popen | None = None
        self._lentezza: dict[str, float] = {}
        self._insieme = ""
        self._mandato: bytes | None = None  # il contenuto che il processo ha già: le pagine di un file grande lo chiedono una alla volta

    def insieme(self, quale: str) -> None:
        """Le letture che seguono si dividono lo stesso tempo: cento allegati lenti di un messaggio non valgono cento attese."""
        self._insieme = quale

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.chiudi()

    def chiudi(self) -> None:
        self._mandato = None
        if self._processo:
            self._processo.kill()
            self._processo.wait()
            for flusso in (self._processo.stdin, self._processo.stdout):
                try:
                    flusso.close()
                except OSError:
                    pass  # il processo era già caduto
            self._processo = None

    def apri(self, contenuto: bytes) -> messaggi.Messaggio:
        try:
            return self._chiedi("apri", ATTESA_MESSAGGIO + len(contenuto) // 2 ** 20, contenuto)
        except (Interrotta, MemoryError):
            pass
        testata = re.split(rb"\r?\n\r?\n", contenuto[:BYTE_TESTATA], maxsplit=1)[0]
        try:
            esito = self._chiedi("apri", ATTESA_TESTATA, testata + b"\r\n\r\n")
        except (Interrotta, MemoryError):
            esito = messaggi.Messaggio(messaggi.SENZA_OGGETTO, "", "", "", "")
        esito.testo, esito.allegati, esito.manca = "", [], NON_FINISCE
        return esito

    def leggi(self, contenuto: bytes, nome: str) -> lettori.Letto:
        return self._file("leggi", ATTESA_FILE, contenuto, nome)

    def pagine_pdf(self, contenuto: bytes, nome: str) -> tuple[list[str], list[int], str]:
        return self._file("pagine_pdf", ATTESA_FILE, contenuto, nome)

    def disegna(self, contenuto: bytes, nome: str, pagina: int) -> bytes:
        """Una pagina di un PDF, anche firmato, in PNG."""
        return self._file("disegna", ATTESA_PAGINA, contenuto, nome, pagina)

    def immagini(self, contenuto: bytes, da: int = 0) -> Iterator[tuple[int, bytes]]:
        """Le pagine di un'immagine pronte per l'OCR, dalla numero `da`: (numero, PNG)."""
        prossima: int | None = da
        while prossima is not None:
            pronta, questa, prossima = self._file("immagine", ATTESA_PAGINA, contenuto, prossima)
            if pronta:
                yield questa, pronta

    def _file(self, cosa: str, attesa: int, contenuto: bytes, *argomenti):
        persa = self._lentezza.get(self._insieme, 0)
        if LENTEZZA - persa < 5:
            raise Interrotta("la lettura è troppo lenta")
        inizio = time.monotonic()
        try:
            return self._chiedi(cosa, min(attesa + len(contenuto) // 2 ** 20, int(LENTEZZA - persa)), contenuto, *argomenti)
        finally:
            if (durata := time.monotonic() - inizio) > 1:
                self._lentezza[self._insieme] = persa + durata - 1

    def _accendi(self) -> None:
        try:
            self._processo = subprocess.Popen(
                [sys.executable, "-m", "motore.archivio.lettura"], cwd=Path(__file__).resolve().parents[2], stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            sveglia = threading.Timer(ATTESA_AVVIO, self._processo.kill)
            sveglia.start()
            try:
                _ricevi(self._processo.stdout)
            finally:
                sveglia.cancel()
        except BaseException as errore:
            self.chiudi()
            if not isinstance(errore, (OSError, EOFError)):
                raise
            raise Assente("il processo che legge i file non parte: ci si riprova al prossimo aggiornamento") from None

    def _chiedi(self, cosa: str, attesa: int, contenuto: bytes, *argomenti):
        if self._processo is None:
            self._accendi()
        try:
            _manda(self._processo.stdin, (cosa, attesa, None if contenuto is self._mandato else contenuto, argomenti))
            self._mandato = contenuto
            riuscito, esito = _ricevi(self._processo.stdout)
        except (OSError, EOFError):
            self.chiudi()
            raise Interrotta("la lettura non finisce, o si interrompe") from None
        except BaseException:
            self.chiudi()  # la prossima domanda non deve trovare la risposta di questa
            raise
        if not riuscito:
            raise esito
        return esito


def _manda(flusso, oggetto) -> None:
    dati = pickle.dumps(oggetto, pickle.HIGHEST_PROTOCOL)
    flusso.write(struct.pack(">Q", len(dati)))
    flusso.write(dati)
    flusso.flush()


def _ricevi(flusso):
    testa = flusso.read(8)
    if len(testa) < 8:
        raise EOFError
    quanti = struct.unpack(">Q", testa)[0]
    dati = flusso.read(quanti)
    if len(dati) < quanti:
        raise EOFError
    return pickle.loads(dati)


def _pulito(testo: str) -> tuple[str, str]:
    """(il testo come entrerà nell'indice, cosa manca). Qui, perché sciogliere certi caratteri è lento e può moltiplicare il testo."""
    testo = indice.pulisci(testo)
    return testo[:lettori.MASSIMO_TESTO], lettori.TROPPO_LUNGO if len(testo) > lettori.MASSIMO_TESTO else ""


def _apri(contenuto: bytes) -> messaggi.Messaggio:
    esito = messaggi.apri(contenuto)
    esito.testo, lungo = _pulito(esito.testo)
    esito.manca = esito.manca or lungo
    return esito


def _leggi(contenuto: bytes, nome: str) -> lettori.Letto:
    letto = lettori.leggi(contenuto, nome)
    testo, lungo = _pulito(letto.testo)
    return replace(letto, testo=testo, manca=letto.manca or lungo)


def _pagine_pdf(contenuto: bytes, nome: str) -> tuple[list[str], tuple[int, ...], str]:
    pagine, quali, manca = lettori.pagine_pdf(lettori.apri_firmato(contenuto, nome)[0])
    corte, resta = [], lettori.MASSIMO_TESTO + 1  # quel carattere in più dice a chi le unisce che non ci stanno tutte
    for pagina in pagine:
        corte.append(indice.pulisci(pagina)[:resta])
        resta -= len(corte[-1])
    return corte, quali, manca


class _Aperto:
    """Il file di cui si preparano le pagine resta aperto da una all'altra: riaprirlo ogni volta, se sono tante, costa di più."""
    contenuto: bytes | None = None
    documento = None                    # un PDF
    pagine: Iterator[int] | None = None     # o un'immagine, con la prossima pagina e dove finisce
    prossima = 0
    file = io.BytesIO()

    @classmethod
    def pdf(cls, contenuto: bytes, nome: str):
        if cls.contenuto is not contenuto or cls.documento is None:
            cls.chiudi()
            cls.documento = lettori.apri_pdf(lettori.apri_firmato(contenuto, nome)[0])[0]
            cls.contenuto = contenuto
        return cls.documento

    @classmethod
    def immagine(cls, contenuto: bytes, numero: int) -> Iterator[int]:
        if cls.contenuto is not contenuto or cls.pagine is None or cls.prossima != numero:
            cls.chiudi()
            cls.contenuto, cls.file, cls.prossima = contenuto, io.BytesIO(), numero
            cls.pagine = ocr.prepara(contenuto, cls.file, numero)
        return cls.pagine

    @classmethod
    def chiudi(cls) -> None:
        for aperto in (cls.documento, cls.pagine):
            if aperto is not None:
                aperto.close()
        cls.contenuto = cls.documento = cls.pagine = None


def _disegna(contenuto: bytes, nome: str, pagina: int) -> bytes:
    file = io.BytesIO()
    ocr.disegna(_Aperto.pdf(contenuto, nome), pagina, file)
    return file.getvalue()


def _immagine(contenuto: bytes, numero: int) -> tuple[bytes, int, int | None]:
    """(la prima pagina con del testo possibile da `numero` in poi, il suo numero, quello da chiedere dopo), o (niente, _, None)."""
    pagine = _Aperto.immagine(contenuto, numero)
    _Aperto.file.seek(0)
    _Aperto.file.truncate()
    try:
        questa = next(pagine, None)
    except BaseException:
        _Aperto.chiudi()  # interrotta a metà sembrerebbe finita
        raise
    if questa is None:
        return b"", numero, None
    _Aperto.prossima = questa + 1
    return _Aperto.file.getvalue(), questa, questa + 1 if contenuto[:2] in (b"II", b"MM") else None  # solo un TIFF ne ha altre


LAVORI = {"apri": _apri, "leggi": _leggi, "pagine_pdf": _pagine_pdf, "disegna": _disegna,
          "immagine": _immagine}


def _servi() -> None:
    entrata, uscita = sys.stdin.buffer, sys.stdout.buffer
    sys.stdout = sys.stderr  # le librerie non devono scrivere in mezzo alle risposte
    contenuto = b""
    _manda(uscita, "pronto")
    with open(os.devnull, "w", encoding="utf-8") as nulla:
        while True:
            try:
                cosa, attesa, nuovo, argomenti = _ricevi(entrata)
            except EOFError:
                return
            faulthandler.dump_traceback_later(attesa, exit=True, file=nulla)
            try:
                if nuovo is not None:
                    _Aperto.chiudi()
                    contenuto = nuovo
                esito = True, LAVORI[cosa](contenuto, *argomenti)
            except (lettori.ErroreLettura, ImportError, MemoryError) as errore:
                esito = False, errore
            except OSError as errore:  # senza errno è una libreria che parla del file
                esito = False, (lettori.DaRiprovare(os.strerror(errore.errno)) if errore.errno
                                else lettori.ErroreLettura(type(errore).__name__))
            except Exception as errore:  # noqa: BLE001 - un'eccezione di una libreria può non passare da un processo all'altro
                esito = False, lettori.ErroreLettura(type(errore).__name__)
            faulthandler.cancel_dump_traceback_later()
            _manda(uscita, esito)


if __name__ == "__main__":
    _servi()
