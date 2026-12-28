"""Il bot su Windows dopo un riavvio, quando nessuno è ancora entrato: Delera risponde?

Usa un contenitore Windows come PC: un utente di prova configura l'avvio automatico vero, il contenitore si riavvia e
l'attività parte senza che l'utente entri. Delera è finto e sta nel contenitore. Segreti inventati, mai stampati.
Serve Docker con i contenitori Windows: lo lancia GitHub.

    python strumenti/prova_riavvio_windows.py
"""
import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

RADICE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RADICE), str(RADICE / "plugin")]
IMMAGINE = "mcr.microsoft.com/windows/servercore:ltsc2022"
NOME, UTENTE = "prova-riavvio", "utente-prova"
LAVORO = Path("C:/prova")
CRM, TAVOLARE = "CRM Delera", "token Tavolare, cifrato per l'utente"
ESITO, FATTO = LAVORO / "esito.json", LAVORO / "fatto.json"


# --- dentro il contenitore ---

def scrivi(file: Path, dati) -> None:
    file.with_suffix(".nuovo").write_text(json.dumps(dati, ensure_ascii=False), encoding="utf-8")
    file.with_suffix(".nuovo").replace(file)


def prova(azione) -> str:
    try:
        return azione()
    except Exception as errore:
        return f"{type(errore).__name__}: {errore}"


def persona() -> None:
    """Con la password, come chi si siede al PC: salva i segreti e installa l'avvio automatico."""
    from motore import agenzia, bot, delera
    from motore.portali import segreti
    from tests.delera_finto import LOCATION, PIT

    def installa():
        agenzia.scrivi({"agenzia": {"nome": "Agenzia di Prova", "zone": ["Bologna"]},
                        "cartelle": {"lavoro": str(LAVORO), "consegne": str(LAVORO / "consegne")},
                        "delera": {"location_id": LOCATION}, "annunci": {"portali": ["getrix"]},
                        "telegram": {"responsabile": "Anna Prova"},
                        "ammessi": [{"nome": "Anna Prova", "telegram_id": "100000001"}]}, LAVORO / "agenzia.toml")
        for nome, valore in ((bot.NOME_SEGRETO, "finto"), (delera.NOME_SEGRETO, PIT), ("tavolare-token", "finto")):
            segreti.salva(nome, valore)
        a = agenzia.carica(LAVORO / "agenzia.toml")
        a.telegram.cartella.mkdir(parents=True, exist_ok=True)
        (a.telegram.cartella / "avvia.ps1").write_text(f"& '{sys.executable}' '{Path(__file__).resolve()}' bot\n", encoding="utf-8-sig")
        return bot.installa_avvio(a)
    scrivi(FATTO, {"installazione": prova(installa)})


def cambia() -> None:
    """Un PIT nuovo, che il Delera finto rifiuta: se dal bot arriva un 401, ha usato quello nuovo. Tiene da parte la copia vecchia."""
    from motore.portali import segreti
    (LAVORO / "vecchia.bin").write_bytes(segreti.copia(segreti.PIT).read_bytes())
    scrivi(FATTO, {"PIT nuovo": prova(lambda: segreti.salva(segreti.PIT, "altro-finto") or "salvato")})


def rimetti() -> None:
    from motore.portali import segreti
    scrivi(FATTO, {"copia vecchia": prova(
        lambda: segreti.copia(segreti.PIT).write_bytes((LAVORO / "vecchia.bin").read_bytes()) and "rimessa al posto della nuova")})


def togli() -> None:
    from motore import bot
    from motore.portali import segreti
    bot.togli_avvio()
    scrivi(FATTO, {"attività": "resta" if bot.avvio_installato() else "tolta",
                   "copie dei segreti": "restano" if any(segreti.copia(n).exists() for n in segreti.COPIE) else "tolte"})


def dal_bot() -> None:
    """Quello che vede il bot: ogni segreto, e una lettura dal CRM."""
    from motore import agenzia, bot_windows, delera
    from motore.portali import segreti
    from tests import delera_finto
    os.environ[agenzia.VARIABILE] = str(LAVORO / "agenzia.toml")
    server, delera.BASE = delera_finto.avvia(delera_finto.CrmFinto())
    letto = lambda valore: "letto" if valore else "vuoto"  # noqa: E731
    scrivi(ESITO, {
        "token Telegram, copia per il servizio": prova(lambda: letto(bot_windows.leggi_token())),
        TAVOLARE: prova(lambda: letto(segreti.leggi("tavolare-token"))),
        CRM: prova(lambda: delera.location(delera.Delera.da_configurazione())["nome"])})
    server.shutdown()


# --- fuori: il contenitore ---

def docker(*argomenti: str, **ambiente) -> str:
    r = subprocess.run(["docker", *argomenti], capture_output=True, text=True, errors="replace", timeout=600,
                       env={**os.environ, **ambiente})
    if r.returncode:
        raise RuntimeError(f"docker {argomenti[0]}: {(r.stderr or r.stdout).strip()[-1500:]}")
    return r.stdout.strip()


def ps(script: str, *variabili: str, **ambiente) -> str:
    return docker("exec", *[x for v in variabili for x in ("-e", v)], NOME, "powershell", "-NoProfile", "-Command",
                  "$ErrorActionPreference = 'Stop'\n" + script, **ambiente)


def aspetta(file: Path, secondi: int) -> dict | None:
    fine = time.monotonic() + secondi
    while time.monotonic() < fine:
        testo = ps(f"if (Test-Path {file}) {{ [Convert]::ToBase64String([IO.File]::ReadAllBytes('{file}')) }}")
        if testo:
            import base64
            return json.loads(base64.b64decode(testo).decode("utf-8"))
        time.sleep(1)
    return None


def mostra(titolo: str, dati: dict | None) -> dict:
    print(f"\n{titolo}")
    for voce, valore in (dati or {"nessun risultato": ""}).items():
        print(f"   {voce}: {valore}", flush=True)
    return dati or {}


def passo(nome: str, titolo: str) -> dict:
    ps(f"Remove-Item {FATTO} -ErrorAction SilentlyContinue; Start-ScheduledTask {nome}")
    return mostra(titolo, aspetta(FATTO, 60))


def chiedi_al_bot(titolo: str) -> dict:
    ps(f"Remove-Item {ESITO} -ErrorAction SilentlyContinue; Start-ScheduledTask AgenteImmobiliare-BotTelegram")
    return mostra(titolo, aspetta(ESITO, 40))


def main() -> int:
    python = Path(sys.base_prefix)
    docker("run", "-d", "--name", NOME, "-v", f"{python}:{python}:ro", "-v", f"{RADICE}:C:\\core:ro", IMMAGINE, "ping", "-t", "localhost")
    try:
        ps("""
New-Item -ItemType Directory C:\\prova | Out-Null
$p = ConvertTo-SecureString $env:P_PASSWORD -AsPlainText -Force
$u = New-LocalUser utente-prova -Password $p
Add-LocalGroupMember -SID S-1-5-32-544 -Member $u
secedit /export /cfg C:\\diritti.inf /areas USER_RIGHTS | Out-Null
(Get-Content C:\\diritti.inf) -replace '^(SeBatchLogonRight = .*)$', "`$1,*$($u.SID.Value)" | Set-Content C:\\diritti.inf -Encoding Unicode
secedit /configure /db C:\\diritti.sdb /cfg C:\\diritti.inf /areas USER_RIGHTS | Out-Null
foreach ($passo in 'persona', 'cambia', 'rimetti', 'togli') {
  $a = New-ScheduledTaskAction -Execute $env:P_PYTHON -Argument "C:\\core\\strumenti\\prova_riavvio_windows.py $passo"
  Register-ScheduledTask $passo -Action $a -User utente-prova -Password $env:P_PASSWORD -RunLevel Highest | Out-Null
}
""", "P_PASSWORD", "P_PYTHON", P_PASSWORD=secrets.token_urlsafe(24) + "aA1!", P_PYTHON=str(python / "python.exe"))
        passo("persona", "La persona configura il bot")
        chiedi_al_bot("Il bot, prima del riavvio")
        ps(f"Remove-Item {ESITO} -ErrorAction SilentlyContinue")
        docker("restart", "-t", "5", NOME)
        dopo = mostra("Dopo il riavvio l'attività parte da sola, e nessuno è entrato", aspetta(ESITO, 25))
        dopo = dopo or chiedi_al_bot("Dopo il riavvio, attività lanciata a mano")
        passo("cambia", "La persona cambia il PIT")
        docker("restart", "-t", "5", NOME)
        nuovo = chiedi_al_bot("Dopo un altro riavvio, con il PIT nuovo che Delera rifiuta")
        passo("rimetti", "Torna la copia vecchia")
        docker("restart", "-t", "5", NOME)
        vecchia = chiedi_al_bot("Dopo un altro riavvio, con la copia vecchia")
        tolto = passo("togli", "La persona toglie il bot")
        attesi = {
            "Delera risponde dopo il riavvio": dopo.get(CRM) == "Agenzia di Prova",
            "il PIT nuovo vale subito": "401" in nuovo.get(CRM, ""),
            "la copia vecchia non si usa": "PIT precedente" in vecchia.get(CRM, ""),
            "il Tavolare resta chiuso": "ErroreSegreti" in dopo.get(TAVOLARE, ""),
            "tolto il bot, spariscono attività e copie": tolto == {"attività": "tolta", "copie dei segreti": "tolte"}}
        mostra("Esito", {k: "sì" if v else "NO" for k, v in attesi.items()})
        return 0 if all(attesi.values()) else 1
    finally:
        docker("rm", "-f", NOME)


if __name__ == "__main__":
    sys.exit({"persona": persona, "bot": dal_bot, "cambia": cambia, "rimetti": rimetti, "togli": togli}[sys.argv[1]]() if len(sys.argv) > 1 else main())
