"""Porta l'indice dalla cartella di lavoro, dove stava prima, al suo posto (posto.py): niente si rilegge.

Il testo dei documenti non resta mai in due posti: quello vecchio si toglie appena il nuovo c'è. Si toccano solo i file
dell'archivio: se nella cartella c'è altro, resta.
"""
import os
import plistlib
import shutil
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from .. import agenzia, bot
from . import indice, pianifica, posto
from .aggiorna import BLOCCO, STATO, Blocco

NOSTRI = (indice.NOME, indice.NOME + "-wal", indice.NOME + "-shm", STATO, STATO + ".nuovo", pianifica.REGISTRO, BLOCCO)
ATTESA = 5  # secondi
IN_USO = "l'indice va spostato fuori dalla cartella di lavoro, ma è in uso: chiudi gli altri programmi e riprova"


def _muovi(da: Path, a: Path) -> None:
    """In un colpo solo, anche verso un altro disco: a metà strada l'originale c'è ancora."""
    try:
        os.replace(da, a)
    except OSError:
        provvisorio = a.with_name(a.name + ".nuovo")
        try:
            shutil.copy2(da, provvisorio)
            os.replace(provvisorio, a)
        except OSError:
            provvisorio.unlink(missing_ok=True)
            raise


def _chiudi(file: Path) -> None:
    """Riporta nel file quello che sta ancora nel registro delle scritture. Un indice rovinato si sposta com'è."""
    try:
        with closing(sqlite3.connect(file, timeout=ATTESA)) as c:
            c.execute("pragma journal_mode=delete").fetchone()
    except sqlite3.OperationalError:
        raise indice.ErroreIndice(IN_USO) from None
    except sqlite3.DatabaseError:
        pass


def _registro_automatico(prima: Path, dopo: Path) -> None:
    """Il LaunchAgent già installato scrive ancora di là: il file nuovo vale dal prossimo accesso."""
    file = pianifica.file_plist()
    try:
        dati = plistlib.loads(file.read_bytes())
    except (OSError, plistlib.InvalidFileException, ValueError):
        return
    if dati.get("StandardOutPath") == str(prima / pianifica.REGISTRO):
        dati["StandardOutPath"] = dati["StandardErrorPath"] = str(dopo / pianifica.REGISTRO)
        file.write_bytes(plistlib.dumps(dati))


def _da_spostare(prima: Path) -> bool:
    """Una cartella `archivio` dell'utente non si tocca: la nostra ha l'indice o il blocco, o solo file nostri."""
    if (prima / indice.NOME).is_file() or (prima / BLOCCO).is_file():
        return True
    return (prima / pianifica.REGISTRO).is_file() and all(f.name in NOSTRI for f in prima.iterdir())


def _ha_voci(file: Path) -> bool:
    if not file.is_file():
        return False
    try:
        with closing(sqlite3.connect(file, timeout=ATTESA)) as c:
            return c.execute("select 1 from voce limit 1").fetchone() is not None
    except sqlite3.OperationalError as errore:
        if "no such table" in str(errore):
            return False
        raise indice.ErroreIndice(IN_USO) from None  # nel dubbio non si toglie niente
    except sqlite3.DatabaseError:
        return False


def sposta(a: agenzia.Agenzia) -> bool:
    """True se ha spostato l'indice. GiaInCorso se un giro lo sta scrivendo, ErroreIndice se non ci riesce."""
    prima, dopo = posto.vecchia(a), posto.cartella_indice(a)
    try:
        if not _da_spostare(prima):
            try:
                bot.aggiorna_guardia(a)  # anche chi comincia adesso può avere la guardia di una versione precedente
            except OSError:
                pass
            return False
        bot.aggiorna_guardia(a)  # la guardia di prima non conosce il posto nuovo
        spostato = False
        with Blocco(prima):
            if (prima / indice.NOME).is_file() and not _ha_voci(dopo / indice.NOME):
                with Blocco(dopo):
                    if sys.platform != "win32":  # il testo è in chiaro: la apre solo l'utente
                        dopo.chmod(0o700)
                    _chiudi(prima / indice.NOME)
                    if (prima / STATO).is_file():
                        _muovi(prima / STATO, dopo / STATO)
                    _muovi(prima / indice.NOME, dopo / indice.NOME)
                    spostato = True
        _registro_automatico(prima, dopo)
    except OSError:
        raise indice.ErroreIndice("l'indice non si riesce a spostare fuori dalla cartella di lavoro: libera spazio sul disco o "
                                  "chiudi gli altri programmi, e riprova") from None
    for nome in NOSTRI:
        try:
            (prima / nome).unlink(missing_ok=True)
        except OSError:  # su Windows, se un programma lo tiene aperto: ci riprova la volta dopo
            pass
    try:
        prima.rmdir()
    except OSError:  # c'è altro
        pass
    return spostato
