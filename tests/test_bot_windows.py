from types import SimpleNamespace
import json
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest

from motore import bot, bot_windows as servizio, delera
from motore.portali import segreti
from tests import delera_finto
from tests.test_bot import con_bot


def test_quattro_assenze_consecutive():
    eventi = iter([False, False, False, True, False, False, False, False])
    tempi = []
    assert servizio.controlla(SimpleNamespace(isalive=lambda: True), lambda: next(eventi), tempi.append) == 1
    assert tempi == [30] * 8


def test_uscita_richiede_riavvio():
    assert servizio.controlla(SimpleNamespace(isalive=lambda: False), lambda: True) == 1


@pytest.mark.parametrize("risposte,giri", [([True, None, False], 60), ([False], 20)])
def test_il_login_perso_chiude_la_sessione(risposte, giri):
    tempi, login = [], iter(risposte)
    assert servizio.controlla(SimpleNamespace(isalive=lambda: True), lambda: True, tempi.append, lambda: next(login)) == 1
    assert len(tempi) == giri


def test_pid_mancante_o_errato(tmp_path):
    file = tmp_path / "bot.pid"
    assert servizio.pid_canale(file) is None
    for testo in ["", "-1", "abc", "0"]:
        file.write_text(testo, encoding="utf-8")
        assert servizio.pid_canale(file) is None
    file.write_text("123\n", encoding="utf-8-sig")
    assert servizio.pid_canale(file) == 123


def test_non_avvia_un_secondo_canale(tmp_path, monkeypatch):
    (tmp_path / "bot.pid").write_text("123", encoding="utf-8")
    monkeypatch.setitem(sys.modules, "psutil", SimpleNamespace(pid_exists=lambda pid: True,
                        Process=lambda pid: SimpleNamespace(name=lambda: "bun.exe")))
    monkeypatch.setitem(sys.modules, "winpty", SimpleNamespace(PtyProcess=None))
    assert servizio.esegui([], tmp_path, {}, tmp_path, lambda: True) == 1


def test_acl_prima_del_token_e_rotazione(tmp_path, monkeypatch):
    file = tmp_path / "telegram-autonomo.bin"
    monkeypatch.setattr(segreti.host, "cartella", lambda: tmp_path)
    monkeypatch.setattr(segreti, "_piattaforma", lambda: "win32")
    monkeypatch.setattr(segreti, "_dpapi", lambda dati, cifra, macchina=False: b"macchina" if macchina else b"utente")

    def proteggi(argv, env, **kwargs):
        assert "valore-fittizio" not in str(argv)
        assert "SetAccessRuleProtection" in argv[-1]
        assert not file.exists()
        assert next(tmp_path.iterdir()).stat().st_size == 0

    monkeypatch.setattr(subprocess, "run", proteggi)
    servizio.prepara_token("valore-fittizio")
    assert file.read_bytes() == b"macchina"
    segreti.salva("telegram-token", "nuovo")
    assert not file.exists()
    file.write_bytes(b"macchina")
    segreti.cancella("telegram-token")
    assert not file.exists()


def test_acl_negata_non_lascia_copie(tmp_path, monkeypatch):
    def errore(*args, **kwargs):
        raise subprocess.CalledProcessError(1, "powershell")

    monkeypatch.setattr(subprocess, "run", errore)
    monkeypatch.setattr(segreti, "_dpapi", lambda *args, **kwargs: b"cifrato")
    with pytest.raises(segreti.ErroreSegreti):
        servizio.prepara_token("finto", tmp_path / "prova.bin")
    assert not list(tmp_path.iterdir())


# --- vero: DPAPI, permessi e un'attività senza desktop. Solo segreti inventati ---

solo_windows = pytest.mark.skipif(sys.platform != "win32", reason="DPAPI, permessi e attività solo su Windows")


def permessi(file: Path) -> dict:
    """Le voci dei permessi: quante, quante ereditate, se sono solo dell'utente di adesso."""
    script = """
$a = [IO.File]::GetAccessControl($env:PROVA_FILE)
$io = [Security.Principal.WindowsIdentity]::GetCurrent().User
$v = @($a.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]))
"$($v.Count) $(@($v | Where-Object { $_.IsInherited }).Count) $(@($v | Where-Object { $_.IdentityReference -ne $io }).Count)"
"""
    r = subprocess.run(["powershell.exe", "-NoProfile", "-Command", script], capture_output=True, text=True, check=True,
                       env={**servizio.os.environ, "PROVA_FILE": str(file)}, timeout=60)
    voci, ereditate, altrui = map(int, r.stdout.split())
    return {"voci": voci, "ereditate": ereditate, "altrui": altrui}


@solo_windows
def test_vero_la_copia_e_solo_dell_utente_anche_da_powershell_7(tmp_path, monkeypatch):
    moduli = Path(servizio.os.environ["ProgramFiles"]) / "PowerShell" / "7" / "Modules"
    monkeypatch.setenv("PSModulePath", f"{moduli};{servizio.os.environ.get('PSModulePath', '')}")
    servizio.prepara_token("valore-finto", tmp_path / "copia.bin")
    assert permessi(tmp_path / "copia.bin") == {"voci": 1, "ereditate": 0, "altrui": 0}
