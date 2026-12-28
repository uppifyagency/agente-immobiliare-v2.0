"""L'aggiornamento automatico, ogni giorno agli orari di [archivio] orari, con il computer acceso e l'utente collegato.

macOS: un LaunchAgent, che parte anche all'accesso. Windows: un'attività dell'Utilità di pianificazione che recupera un
orario saltato. Gira nella sessione dell'utente perché gli indirizzi dei calendari sono cifrati per lui: un'attività senza
sessione (S4U) non potrebbe leggerli. Registrarla di nuovo la sostituisce: non ce ne sono mai due.
"""
import plistlib
import subprocess
import sys
from pathlib import Path

from .. import agenzia
from ..bot import _dominio, _esegui, _ps
from .aggiorna import REGISTRO, cartella_indice

PLUGIN = Path(__file__).resolve().parents[2]
ETICHETTA = "it.uppify.agente-immobiliare.archivio"
ATTIVITA = "AgenteImmobiliare-Archivio"


class ErrorePianificazione(RuntimeError):
    pass


def argomenti() -> list[str]:
    return ["-m", "motore.archivio", "aggiorna", "--automatico", "--agenzia", str(agenzia.percorso().resolve())]


def file_plist(etichetta: str = ETICHETTA) -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{etichetta}.plist"


def plist(a: agenzia.Agenzia, etichetta: str = ETICHETTA) -> bytes:
    registro = str(cartella_indice(a) / REGISTRO)
    return plistlib.dumps({
        "Label": etichetta,
        "ProgramArguments": [sys.executable, *argomenti()],
        "WorkingDirectory": str(PLUGIN),
        "StartCalendarInterval": [{"Hour": int(o[:2]), "Minute": int(o[3:])} for o in a.archivio.orari],
        "RunAtLoad": True,  # recupera l'orario passato a computer spento
        "ProcessType": "Background",
        "LowPriorityIO": True,
        "EnvironmentVariables": {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "PYTHONIOENCODING": "utf-8"},
        "StandardOutPath": registro,
        "StandardErrorPath": registro,
    })


def comando_attivita(a: agenzia.Agenzia, attivita: str = ATTIVITA, python: str = sys.executable) -> str:
    senza_finestra = Path(python).with_name("pythonw.exe")
    python = str(senza_finestra) if senza_finestra.exists() else python
    return "; ".join([
        "$ErrorActionPreference = 'Stop'",
        f"$a = New-ScheduledTaskAction -Execute {_ps(python)} -Argument {_ps(subprocess.list2cmdline(argomenti()))} "
        f"-WorkingDirectory {_ps(PLUGIN)}",
        "$t = @(" + ", ".join(f"(New-ScheduledTaskTrigger -Daily -At {_ps(o)})" for o in a.archivio.orari) + ")",
        "$s = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero) "
        "-AllowStartIfOnBatteries -DontStopIfGoingOnBatteries",
        "$p = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) "
        "-LogonType Interactive -RunLevel Limited",
        f"Register-ScheduledTask -TaskName {_ps(attivita)} -Action $a -Trigger $t -Settings $s -Principal $p -Force | Out-Null",
    ])


def installato(piattaforma: str = sys.platform, etichetta: str = ETICHETTA, attivita: str = ATTIVITA) -> bool:
    if piattaforma == "darwin":
        return _esegui(["launchctl", "print", f"{_dominio()}/{etichetta}"]).returncode == 0
    if piattaforma == "win32":
        return _esegui(["schtasks", "/query", "/tn", attivita]).returncode == 0
    return False


def installa(a: agenzia.Agenzia, piattaforma: str = sys.platform, etichetta: str = ETICHETTA, attivita: str = ATTIVITA) -> str:
    """Installa o aggiorna, e fa partire subito il primo giro in sottofondo. Torna cosa ha fatto."""
    cartella_indice(a).mkdir(parents=True, exist_ok=True)
    quando = ", ".join(a.archivio.orari)
    if piattaforma == "darwin":
        file, testo = file_plist(etichetta), plist(a, etichetta)
        if file.exists() and file.read_bytes() == testo and installato(piattaforma, etichetta):
            return f"già installato: ogni giorno alle {quando}"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(testo)
        _esegui(["launchctl", "bootout", f"{_dominio()}/{etichetta}"])  # se non c'era, errore da ignorare
        r = _esegui(["launchctl", "bootstrap", _dominio(), str(file)])
        if r.returncode:
            raise ErrorePianificazione(f"launchctl bootstrap non riuscito: {(r.stderr or r.stdout).strip()}")
    elif piattaforma == "win32":
        r = _esegui(["powershell.exe", "-NoProfile", "-Command", comando_attivita(a, attivita)])
        if r.returncode:
            raise ErrorePianificazione(f"Register-ScheduledTask non riuscito: {(r.stderr or r.stdout).strip()}")
        _esegui(["schtasks", "/run", "/tn", attivita])
    else:
        raise ErrorePianificazione("l'aggiornamento automatico c'è solo su macOS e Windows")
    return f"installato: ogni giorno alle {quando}. Il primo aggiornamento è partito in sottofondo"


def togli(piattaforma: str = sys.platform, etichetta: str = ETICHETTA, attivita: str = ATTIVITA) -> None:
    if piattaforma == "darwin":
        _esegui(["launchctl", "bootout", f"{_dominio()}/{etichetta}"])
        file_plist(etichetta).unlink(missing_ok=True)
    elif piattaforma == "win32":
        _esegui(["schtasks", "/end", "/tn", attivita])
        _esegui(["schtasks", "/delete", "/tn", attivita, "/f"])
