"""Una casella di posta fuori dal giro: la password, la prova di accesso, la rimozione, un allegato da salvare.

La password arriva da un input nascosto nel terminale o da una finestra. Non passa mai da un argomento, da un registro, da un
errore o dalla chat: va dritta nella cassaforte del computer.
"""
import datetime as dt
import getpass
import os
import re
import shutil
import subprocess
import sys
import time
import warnings
from pathlib import Path

from .. import agenzia
from ..portali import segreti
from . import aggiorna, imap, indice, lettura, messaggi, pianifica, posta

TENTATIVI = 3  # scritti da una persona, uno per volta


class Annullata(RuntimeError):
    """Nessuna password scritta: non è cambiato niente."""


def trova(a: agenzia.Agenzia, indirizzo: str) -> agenzia.Casella:
    for c in a.archivio.caselle if a.archivio else ():
        if c.indirizzo == indirizzo.strip().lower():
            return c
    raise agenzia.ErroreConfigurazione(f"in agenzia.toml questa casella non c'è: aggiungila con `{agenzia.COMANDO_CONFIGURA}`")


# --- password ---

def ripulita(casella_server: str, password: str) -> str:
    """Google mostra le password per le app in quattro gruppi separati da spazi, che non ne fanno parte."""
    if "gmail" in casella_server or "google" in casella_server:
        senza = re.sub(r"\s", "", password)
        return senza if re.fullmatch(r"[a-z]{16}", senza) else password
    return password


def _finestra(domanda: str) -> str:
    if sys.platform == "darwin":
        # La risposta torna su stdout del comando, non nell'elenco dei processi. L'icona e il titolo sono quelli del sistema.
        testo = domanda.replace("\\", "").replace('"', "")
        r = subprocess.run(["/usr/bin/osascript", "-e", f'text returned of (display dialog "{testo}" default answer "" with hidden '
                            'answer with title "Archivio dell\'agenzia" buttons {"Annulla", "Salva"} default button 2 cancel button 1)'],
                           capture_output=True, text=True, encoding="utf-8")
        if r.returncode:
            raise Annullata("finestra chiusa, nessuna password salvata")
        return r.stdout.rstrip("\n")
    try:
        import tkinter
        from tkinter import simpledialog
        radice = tkinter.Tk()
    except Exception:  # noqa: BLE001 - manca Tk, o manca lo schermo
        raise Annullata("qui non si può aprire una finestra: lancia lo stesso comando in un terminale") from None
    try:
        radice.withdraw()
        radice.attributes("-topmost", True)
        return simpledialog.askstring("Archivio dell'agenzia", domanda, show="•", parent=radice) or ""
    finally:
        radice.destroy()


def _terminale() -> bool:
    """C'è una tastiera da cui leggere? Su Windows anche NUL dice di essere un terminale, e lì l'attesa non finirebbe mai."""
    if sys.stdin is None or not sys.stdin.isatty():
        return False
    if sys.platform != "win32":
        return True
    import ctypes
    import msvcrt
    modo = ctypes.c_ulong()
    return bool(ctypes.windll.kernel32.GetConsoleMode(ctypes.c_void_p(msvcrt.get_osfhandle(sys.stdin.fileno())), ctypes.byref(modo)))


def chiedi(domanda: str) -> str:
    """Input nascosto se c'è un terminale, altrimenti una finestra. Mai un input che si vede."""
    if _terminale():
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            try:
                scritta = getpass.getpass(f"{domanda} (non si vede mentre scrivi): ")
            except getpass.GetPassWarning:
                scritta = _finestra(domanda)
    else:
        scritta = _finestra(domanda)
    scritta = scritta.strip()
    if not scritta:
        raise Annullata("nessuna password scritta, non è cambiato niente")
    return scritta


def prova(casella: agenzia.Casella, password: str) -> list[imap.Cartella]:
    """Entra ed elenca le cartelle, senza aprirne nessuna. ErrorePosta dice cosa non va."""
    with imap.Casella(casella.server, casella.porta, casella.utente, password) as server:
        return server.cartelle()


def rifiutata(archivio: Path, casella: agenzia.Casella) -> bool:
    if not posta.cartella_casella(archivio, casella.indirizzo).is_dir():
        return False
    with posta.Copia(archivio, casella) as copia:
        return bool(copia.rifiutata())


def segna_rifiutata(archivio: Path, casella: agenzia.Casella) -> None:
    with posta.Copia(archivio, casella) as copia:
        copia.segna_rifiutata(dt.datetime.now().isoformat(timespec="minutes"))


def salva_password(archivio: Path, casella: agenzia.Casella, password: str) -> None:
    """Nella cassaforte, e il prossimo giro torna a provare anche dopo un accesso rifiutato."""
    segreti.salva(agenzia.segreto_casella(casella.indirizzo), password)
    if posta.cartella_casella(archivio, casella.indirizzo).is_dir():
        with posta.Copia(archivio, casella) as copia:
            copia.segna_rifiutata("")


def nuova_password(a: agenzia.Agenzia, indirizzo: str) -> str:
    casella = trova(a, indirizzo)
    for _ in range(TENTATIVI):
        password = ripulita(casella.server, chiedi(f"Password di {casella.indirizzo}"))
        try:
            cartelle = prova(casella, password)
        except imap.AccessoRifiutato as errore:
            print(errore)
            continue
        salva_password(aggiorna.cartella_indice(a), casella, password)
        return f"accesso riuscito, {len(cartelle)} cartelle. Password salvata cifrata su questo computer"
    raise imap.ErrorePosta(f"password rifiutata {TENTATIVI} volte: controllala nella posta sul web prima di riprovare. Non è cambiato niente")


# --- rimozione ---

def cancella_dati(archivio: Path, indirizzo: str) -> None:
    """Password, copia dei messaggi e voci dell'indice. Con il blocco: nessun giro la sta riscrivendo."""
    with aggiorna.Blocco(archivio):
        segreti.cancella(agenzia.segreto_casella(indirizzo))
        if (archivio / indice.NOME).exists():
            c = indice.apri(archivio)
            try:
                indice.togli(c, [r[0] for r in c.execute("select id from voce where fonte='posta' and origine=?", (indirizzo,))])
                c.execute("delete from meta where chiave=?", (f"posta:{indirizzo}",))
                c.execute("insert into testo(testo) values('optimize')")  # con SQLite vecchi le parole cancellate restano fino a qui
                c.commit()
                in_uso = not _svuota_servizio(c)
            finally:
                c.close()
            if in_uso:  # la copia resta: è quella che permette di rilanciare
                raise imap.ErrorePosta("un altro programma sta usando l'indice: chiudi Claude e rilancia")
        cartella = posta.cartella_casella(archivio, indirizzo)
        if cartella.exists():
            try:
                shutil.rmtree(indice.percorso_lungo(str(cartella)))
            except OSError:
                raise imap.ErrorePosta(f"la copia è in uso e non si cancella tutta: chiudi i messaggi aperti e rilancia. Resta in {cartella}") from None
        aggiorna.scorda_casella(archivio, indirizzo)


def _svuota_servizio(c) -> bool:
    """Il testo cancellato non deve restare nel file di servizio di SQLite. Falso se qualcuno lo sta ancora leggendo."""
    c.execute("pragma busy_timeout=1000")  # aspetta già SQLite, a ogni prova
    for prova_ in range(5):
        if not c.execute("pragma wal_checkpoint(truncate)").fetchone()[0]:
            return True
        time.sleep(prova_ / 5)
    return False


def togli(a: agenzia.Agenzia, indirizzo: str) -> str:
    """Toglie la casella da agenzia.toml e cancella dal computer copia, indice e password. Sul server non cambia niente."""
    indirizzo = indirizzo.strip().lower()
    archivio = aggiorna.cartella_indice(a)
    configurate = [c.indirizzo for c in a.archivio.caselle] if a.archivio else []
    if indirizzo not in configurate and indirizzo not in posta.copie_presenti(archivio):
        raise agenzia.ErroreConfigurazione("questa casella non c'è, né in agenzia.toml né tra le copie. Ci sono: "
                                           + (", ".join(sorted({*configurate, *posta.copie_presenti(archivio)})) or "nessuna"))
    cancella_dati(archivio, indirizzo)
    if indirizzo in configurate:
        dati = agenzia.leggi_grezzo()
        dati["caselle"] = [r for r in dati["caselle"] if r["indirizzo"].strip().lower() != indirizzo]
        if not dati["caselle"]:
            del dati["caselle"]
            if "posta" in dati["archivio"].get("bot", []):
                dati["archivio"]["bot"] = [f for f in dati["archivio"]["bot"] if f != "posta"]
            if not dati["archivio"].get("cartelle") and not dati["archivio"].get("calendari"):
                del dati["archivio"]  # era l'unica fonte
                pianifica.togli()
        nuova = agenzia.scrivi(dati)
        if nuova.telegram:
            from .. import bot
            bot.prepara(nuova)  # la guardia segue le fonti rimaste
    return f"casella {indirizzo} tolta: password, copia e testo cancellati da questo computer. Sul server non è cambiato niente"


# --- un allegato, o un messaggio intero, in un file ---

def salva_allegato(a: agenzia.Agenzia, identificativo: str, cartella: Path | None = None) -> Path:
    """Scrive il file in `cartella`, di base quella delle consegne. Non ne sovrascrive mai uno e non lo apre."""
    file, numero, nome = indice.file_posta(aggiorna.cartella_indice(a), identificativo)
    try:
        contenuto = file.read_bytes()
        if numero:
            with lettura.Lettura() as aperta:
                contenuto = aperta.apri(contenuto).allegati[numero - 1].contenuto
    except (OSError, IndexError):
        raise indice.ErroreIndice("il messaggio non è più nella copia: lancia un aggiornamento") from None
    cartella = cartella or a.cartella_consegne
    cartella.mkdir(parents=True, exist_ok=True)
    base, estensione = os.path.splitext(messaggi.nome_sicuro(nome, "message/rfc822" if not numero else "", numero or 1))
    for n in range(1, 1000):
        destinazione = cartella / (f"{base} ({n}){estensione}" if n > 1 else base + estensione)
        try:
            with open(destinazione, "xb") as f:
                f.write(contenuto)
            return destinazione
        except FileExistsError:
            continue
    raise indice.ErroreIndice("ci sono già troppi file con questo nome")
