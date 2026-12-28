"""L'aggiornamento automatico: i comandi giusti, e un giro vero lanciato dal sistema con un'etichetta di prova."""
import contextlib
import os
import plistlib
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest

from motore import agenzia
from motore.archivio import aggiorna, indice, pianifica, posto
from motore.archivio.__main__ import main
from tests.archivio_finto import Archivio


@pytest.fixture
def ar(monkeypatch, tmp_path):
    return Archivio(monkeypatch, tmp_path)


class Comandi:
    def __init__(self):
        self.fatti, self.caricato, self.codice = [], False, 0

    def __call__(self, argv):
        self.fatti.append(argv)
        codice = self.codice if argv[1] in ("bootstrap", "-NoProfile") else 0
        if argv[1] in ("print", "/query"):
            codice = 0 if self.caricato else 1
        elif argv[1] in ("bootstrap", "-NoProfile"):
            self.caricato = not codice
        elif argv[1] in ("bootout", "/delete"):
            self.caricato = False
        return subprocess.CompletedProcess(argv, codice, "", "guasto")

    def nomi(self):
        return [a[1] for a in self.fatti]


@pytest.fixture
def comandi(monkeypatch, tmp_path):
    c = Comandi()
    monkeypatch.setattr(pianifica, "_esegui", c)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "casa")
    monkeypatch.setattr(pianifica, "_dominio", lambda: "gui/501")
    return c


def test_mac_installa_una_volta_aggiorna_e_toglie(ar, comandi):
    ar.configura(cartelle=[str(ar.documenti)], orari=["19:05", "08:30"])
    assert "08:30, 19:05" in pianifica.installa(ar.a, "darwin")
    file = pianifica.file_plist()
    p = plistlib.loads(file.read_bytes())
    assert p["StartCalendarInterval"] == [{"Hour": 8, "Minute": 30}, {"Hour": 19, "Minute": 5}] and p["RunAtLoad"]
    assert p["ProgramArguments"][0] == sys.executable and "--automatico" in p["ProgramArguments"]
    assert pianifica.installato("darwin") and list(file.parent.iterdir()) == [file]
    comandi.fatti.clear()
    assert "già installato" in pianifica.installa(ar.a, "darwin") and comandi.nomi() == ["print"]
    ar.configura(cartelle=[str(ar.documenti)], orari=["07:00"])
    comandi.fatti.clear()
    pianifica.installa(ar.a, "darwin")
    assert comandi.nomi()[-2:] == ["bootout", "bootstrap"] and list(file.parent.iterdir()) == [file]
    pianifica.togli("darwin")
    assert not file.exists() and not pianifica.installato("darwin")


def test_windows_una_attivita_sola_nella_sessione_dell_utente(ar, comandi):
    ar.configura(cartelle=[str(ar.documenti)], orari=["08:30", "19:05"])
    pianifica.installa(ar.a, "win32")
    comando = next(a[-1] for a in comandi.fatti if a[0] == "powershell.exe")
    for pezzo in ("-Daily -At '08:30'", "-Daily -At '19:05'", "IgnoreNew", "StartWhenAvailable", "-LogonType Interactive",
                  "-RunLevel Limited", "-Force", f"-TaskName '{pianifica.ATTIVITA}'", "--automatico"):
        assert pezzo in comando
    assert comandi.fatti[-1] == ["schtasks", "/run", "/tn", pianifica.ATTIVITA] and pianifica.installato("win32")
    pianifica.togli("win32")
    assert not pianifica.installato("win32")


@pytest.mark.parametrize("piattaforma", ["darwin", "win32"])
def test_un_rifiuto_del_sistema_si_dice(ar, comandi, piattaforma):
    comandi.codice = 5
    with pytest.raises(pianifica.ErrorePianificazione, match="guasto"):
        pianifica.installa(ar.a, piattaforma)


def test_altri_sistemi(ar, comandi):
    with pytest.raises(pianifica.ErrorePianificazione, match="solo su macOS e Windows"):
        pianifica.installa(ar.a, "linux")
    assert not pianifica.installato("linux")


# --- vero: launchd su macOS, Utilità di pianificazione su Windows ---

def _attendi(condizione, secondi=90) -> bool:
    fine = time.monotonic() + secondi
    while time.monotonic() < fine:
        if condizione():
            return True
        time.sleep(0.3)
    return False


def sessione_grafica() -> bool:
    if sys.platform == "darwin":
        return subprocess.run(["launchctl", "print", pianifica._dominio()], capture_output=True).returncode == 0
    if sys.platform == "win32":  # l'attività gira solo con l'utente collegato a una sessione
        import ctypes
        sessione = ctypes.c_ulong()
        ctypes.windll.kernel32.ProcessIdToSessionId(ctypes.windll.kernel32.GetCurrentProcessId(), ctypes.byref(sessione))
        return sessione.value != 0
    return False


def casa_del_sistema() -> Path:
    """La cartella utente che riceve un processo lanciato da launchd: quella dell'account, qualunque HOME abbia questa prova.
    Su Windows si segue USERPROFILE: lì una cartella utente finta non è gestita."""
    if sys.platform != "darwin":
        return Path.home()
    import pwd
    return Path(pwd.getpwuid(os.getuid()).pw_dir)


@contextlib.contextmanager
def indice_di_prova(cartella: Path, ferma=lambda: None):
    """Alla fine, anche se la prova fallisce, ferma il giro e toglie l'indice nato qui. Uno che c'era già non si tocca."""
    assert not cartella.exists(), "l'indice c'è già e non è di questa prova"
    try:
        yield
    finally:
        try:
            ferma()
        finally:
            for _ in range(20):  # un giro fermato a metà può scrivere ancora per un attimo
                shutil.rmtree(cartella, ignore_errors=True)
                time.sleep(0.1)
                if not cartella.exists():
                    break
            with contextlib.suppress(OSError):  # la cartella che li contiene, solo se è rimasta vuota
                cartella.parent.rmdir()
            assert not cartella.exists(), "l'indice di prova è rimasto"


def test_l_indice_di_prova_si_toglie_anche_se_la_prova_fallisce(tmp_path):
    fermati = []
    nuovo = tmp_path / "dati" / "nuovo"
    with pytest.raises(ZeroDivisionError):
        with indice_di_prova(nuovo, lambda: fermati.append(1)):
            nuovo.mkdir(parents=True)
            (nuovo / "stato.json").write_bytes(b"{}")
            1 / 0
    assert fermati and not nuovo.parent.exists()


def test_un_indice_che_c_era_gia_non_si_tocca(tmp_path):
    altrui = tmp_path / "dati" / "altrui"
    altrui.mkdir(parents=True)
    (altrui / "indice.sqlite").write_bytes(b"vero")
    with pytest.raises(AssertionError, match="non è di questa prova"):
        with indice_di_prova(altrui):
            pytest.fail("non deve partire")
    with indice_di_prova(altrui.parent / "nuovo"):
        (altrui.parent / "nuovo").mkdir()
    assert [f.name for f in altrui.parent.iterdir()] == ["altrui"] and (altrui / "indice.sqlite").read_bytes() == b"vero"


@pytest.mark.skipif(sys.platform not in ("darwin", "win32"), reason="pianificazione solo su macOS e Windows")
def test_vero_il_sistema_lancia_il_giro_e_poi_si_toglie(ar, monkeypatch):
    if not sessione_grafica():
        pytest.skip("nessuna sessione utente collegata: l'attività non può partire")
    monkeypatch.setattr(posto, "cartella_dati", lambda: casa_del_sistema() / posto.NOME)  # il giro lanciato dal sistema scrive lì
    nome = f"prova-archivio-{uuid.uuid4().hex[:8]}"
    opzioni = {"etichetta": f"it.uppify.{nome}", "attivita": nome}
    ar.scrivi("a.txt", "primula")

    def finito(dopo=""):
        s = aggiorna.leggi_stato(ar.indice)
        return s.get("esito") == "riuscito" and s["fine"] > dopo
    with indice_di_prova(ar.indice, lambda: pianifica.togli(**opzioni)):
        pianifica.installa(ar.a, **opzioni)
        assert _attendi(finito), "il primo giro non è arrivato in fondo"
        assert pianifica.installato(**opzioni) and ar.trova("primula") == ["a.txt"]
        prima = aggiorna.leggi_stato(ar.indice)["fine"]
        # Orari nuovi: la stessa voce si sostituisce e riparte, anche subito dopo un giro.
        ar.scrivi("b.txt", "genziana")
        ar.configura(cartelle=[str(ar.documenti)], orari=["04:44"])
        time.sleep(1)
        pianifica.installa(ar.a, **opzioni)
        assert _attendi(lambda: finito(prima)), "il secondo giro non è arrivato in fondo"
        assert ar.trova("genziana") == ["b.txt"]
    assert not pianifica.installato(**opzioni) and not pianifica.file_plist(opzioni["etichetta"]).exists()


# --- riga di comando ---

def test_comandi_aggiorna_cerca_stato(ar, capsys):
    ar.scrivi("a.txt", "primula rossa")
    ar.scrivi("rotto.pdf", "x")
    assert main(["stato"]) == 2 and "non c'è ancora" in capsys.readouterr().err
    assert main(["aggiorna"]) == 0 and "riuscito" in capsys.readouterr().out
    assert main(["cerca", "primula"]) == 0
    uscita = capsys.readouterr().out
    assert "a.txt" in uscita and "«primula» rossa" in uscita and "1 risultati su 1" in uscita
    assert main(["stato"]) == 0
    uscita = capsys.readouterr().out
    assert "documenti: 2" in uscita and "rotto.pdf" in uscita
    assert main(["stato", "--json"]) == 0 and '"ultima_riuscita"' in capsys.readouterr().out


def test_codici_di_uscita(ar, capsys):
    with aggiorna.Blocco(ar.indice):
        assert main(["aggiorna"]) == 5
    ar.documenti.rmdir()
    assert main(["aggiorna"]) == 1
    file = agenzia.percorso()
    file.write_text(file.read_text(encoding="utf-8").split("[archivio]")[0], encoding="utf-8")
    for comando in (["aggiorna"], ["cerca", "x"], ["stato"], ["pianifica"]):
        assert main(comando) == 2
    capsys.readouterr()


def test_il_giro_automatico_scrive_nel_registro_senza_farlo_crescere(ar, monkeypatch):
    registro = ar.indice / pianifica.REGISTRO
    ar.indice.mkdir(parents=True)
    registro.write_bytes(b"x" * 1_000_001)
    with monkeypatch.context() as m:
        m.setattr(sys, "stdout", None)  # come pythonw su Windows
        m.setattr(sys, "stderr", None)
        assert main(["aggiorna", "--automatico", "--agenzia", str(agenzia.percorso())]) == 0
        sys.stdout.close()
    testo = registro.read_text(encoding="utf-8")
    assert "riuscito" in testo and len(testo) < 1000
    assert (ar.indice / indice.NOME).exists()
