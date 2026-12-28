"""Sessione Windows senza desktop, con controllo del processo Telegram del bot."""
import os
import threading
import time
from pathlib import Path


def lettore(terminale):
    # Svuota il terminale per non bloccare Claude. Non registrare conversazioni.
    try:
        while terminale.isalive():
            terminale.read(4096)
    except (EOFError, OSError):
        pass


def pid_canale(file: Path):
    try:
        numero = int(file.read_text(encoding="utf-8-sig").strip())
        return numero if numero > 0 else None
    except (ValueError, OSError):
        return None


def controlla(terminale, pronto, pausa=time.sleep, collegato=lambda: None):
    """`collegato` dice se Claude ha ancora il login: si chiede ogni dieci minuti, e solo un no chiude la sessione."""
    assenze = giri = 0
    while terminale.isalive():
        pausa(30)
        if not terminale.isalive():
            break
        giri += 1
        if giri % 20 == 0 and collegato() is False:
            print("Login di Claude perso: chiudo la sessione", flush=True)
            return 1
        assenze = 0 if pronto() else assenze + 1
        if assenze >= 4:
            print("Canale Telegram assente da quattro controlli", flush=True)
            return 1
    return 1  # anche una chiusura normale deve far ripartire il servizio


def esegui(argv, cartella, ambiente, stato, collegato):
    import psutil
    from winpty import PtyProcess

    file = stato / "bot.pid"
    precedente = pid_canale(file)
    if precedente and psutil.pid_exists(precedente):
        try:
            if psutil.Process(precedente).name().lower() == "bun.exe":
                print("Canale Telegram già in uso", flush=True)
                return 1
        except psutil.NoSuchProcess:
            pass

    ambiente = {k.upper(): v for k, v in ambiente.items()}
    ambiente["PATH"] = str(Path.home() / ".bun/bin") + os.pathsep + ambiente.get("PATH", "")
    terminale = PtyProcess.spawn(argv, cwd=str(cartella), env=ambiente, dimensions=(40, 125))
    try:
        radice = psutil.Process(terminale.pid)
        threading.Thread(target=lettore, args=(terminale,), daemon=True).start()

        def pronto():
            pid = pid_canale(file)
            try:
                return bool(pid and any(p.pid == pid and p.name().lower() == "bun.exe"
                                        for p in radice.children(recursive=True)))
            except psutil.Error:
                return False

        return controlla(terminale, pronto, collegato=collegato)
    finally:
        if terminale.isalive():
            terminale.close(force=True)


# --- copie per l'avvio senza desktop: S4U non carica le chiavi DPAPI personali ---

def file_servizio():
    from .portali import segreti
    return segreti.copia("telegram-token")


def prepara_token(token, file=None):
    from .portali import segreti

    if not token:
        raise segreti.ErroreSegreti("Configurare il token Telegram prima dell'avvio autonomo")
    _scrivi_riservato(file or file_servizio(), segreti._dpapi(token.encode("utf-8"), cifra=True, macchina=True))


def prepara_pit():
    """La copia del PIT di Delera è legata al file cifrato dell'utente: se quello cambia o sparisce, non si apre più."""
    from .portali import segreti

    try:
        cifrato = segreti._file(segreti.PIT).read_bytes()
    except FileNotFoundError:  # nessun PIT: nessuna copia
        return
    _scrivi_riservato(segreti.copia(segreti.PIT),
                      segreti._dpapi(segreti._dpapi(cifrato, cifra=False), cifra=True, macchina=True, legato=cifrato))


def leggi_pit(cifrato):
    from .portali import segreti
    try:
        return segreti._dpapi(segreti.copia(segreti.PIT).read_bytes(), cifra=False, legato=cifrato).decode("utf-8")
    except FileNotFoundError:
        raise segreti.ErroreSegreti("manca la copia per il bot") from None
    except OSError:
        raise segreti.ErroreSegreti("la copia per il bot non si apre o è di un PIT precedente") from None


def pit_pronto():
    """La copia per il bot c'è ed è quella del PIT salvato adesso."""
    from .portali import segreti
    try:
        return bool(leggi_pit(segreti._file(segreti.PIT).read_bytes()))
    except OSError:
        return False


def copie_presenti():
    """Le due copie, e quelle provvisorie di una scrittura interrotta."""
    from .portali import segreti
    copie = [segreti.copia(nome) for nome in segreti.COPIE]
    return [c for c in copie if c.exists()] + list(copie[0].parent.glob("autonomo-*.tmp"))


def togli_copie():
    for file in copie_presenti():
        file.unlink(missing_ok=True)


def _scrivi_riservato(file, dati):
    import subprocess
    import tempfile
    from .portali import segreti

    file.parent.mkdir(parents=True, exist_ok=True)
    for resto in file.parent.glob("autonomo-*.tmp"):  # di una scrittura interrotta
        resto.unlink(missing_ok=True)
    # Imposta i permessi prima di scrivere. Nessun segreto sulla riga di comando.
    # Senza Set-Acl: lanciato da PowerShell 7, Windows PowerShell non ne trova il modulo.
    script = """
$ErrorActionPreference = 'Stop'
$sid = [Security.Principal.WindowsIdentity]::GetCurrent().User
$acl = New-Object Security.AccessControl.FileSecurity
$acl.SetAccessRuleProtection($true, $false)
$acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new($sid, 'FullControl', 'Allow'))
[IO.File]::SetAccessControl($env:BOT_FILE_TEMP, $acl)
"""
    with tempfile.NamedTemporaryFile(dir=file.parent, prefix="autonomo-", suffix=".tmp", delete=False) as tmp:
        percorso = Path(tmp.name)
    try:
        subprocess.run(["powershell.exe", "-NoProfile", "-Command", script], check=True,
                       env={**os.environ, "BOT_FILE_TEMP": str(percorso)}, timeout=30)
        percorso.write_bytes(dati)
        percorso.replace(file)
    except (OSError, subprocess.SubprocessError) as exc:
        raise segreti.ErroreSegreti("Impossibile proteggere la copia per il servizio Windows") from exc
    finally:
        percorso.unlink(missing_ok=True)


def leggi_token():
    from .portali import segreti
    try:
        return segreti._dpapi(file_servizio().read_bytes(), cifra=False).decode("utf-8")
    except FileNotFoundError:
        return ""
