from types import SimpleNamespace
import subprocess
import sys
from pathlib import Path

import pytest

from motore import bot, bot_windows as servizio, delera
from motore.portali import segreti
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


@pytest.fixture
def cassaforte(tmp_path, monkeypatch):
    """Una DPAPI finta: la chiave dell'utente si può togliere (come senza desktop), una copia si apre solo con i suoi byte."""
    stato = SimpleNamespace(desktop=True, cartella=tmp_path)

    def dpapi(dati, cifra, macchina=False, legato=b""):
        chiave = b"M" + legato if macchina or not cifra and dati[:1] == b"M" else b"U"
        if chiave == b"U" and not stato.desktop:
            raise segreti.ErroreSegreti("DPAPI: errore 13")
        if cifra:
            return chiave + b"|" + dati[::-1]
        if not dati.startswith(chiave + b"|"):
            raise segreti.ErroreSegreti("DPAPI: errore 13")
        return dati[len(chiave) + 1:][::-1]
    monkeypatch.setattr(segreti.host, "cartella", lambda: tmp_path)
    monkeypatch.setattr(segreti, "_piattaforma", lambda: "win32")
    monkeypatch.setattr(segreti, "_dpapi", dpapi)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: None)
    return stato


def test_senza_desktop_il_pit_si_legge_dalla_copia_e_segue_i_cambi(cassaforte):
    segreti.salva("delera-pit", "primo")
    assert not segreti.copia("delera-pit").exists()  # la copia nasce solo con l'avvio automatico
    servizio.prepara_pit()
    segreti.salva("delera-pit", "secondo")
    cassaforte.desktop = False
    assert segreti.leggi("delera-pit") == "secondo" and servizio.pit_pronto()


def test_una_copia_vecchia_non_si_usa(cassaforte):
    segreti.salva("delera-pit", "primo")
    servizio.prepara_pit()
    vecchia = segreti.copia("delera-pit").read_bytes()
    segreti.salva("delera-pit", "secondo")
    segreti.copia("delera-pit").write_bytes(vecchia)
    cassaforte.desktop = False
    assert not servizio.pit_pronto()
    with pytest.raises(segreti.ErroreSegreti, match="PIT precedente"):
        segreti.leggi("delera-pit")


def test_la_copia_sparisce_con_il_pit_e_con_il_bot(cassaforte, monkeypatch):
    monkeypatch.setattr(bot, "_esegui", lambda argv, **k: None)
    segreti.salva("delera-pit", "primo")
    servizio.prepara_pit()
    bot.togli_avvio("win32")
    assert not segreti.copia("delera-pit").exists() and segreti.leggi("delera-pit") == "primo"
    servizio.prepara_pit()
    segreti.cancella("delera-pit")
    assert not segreti.copia("delera-pit").exists() and segreti.leggi("delera-pit") == ""


def test_gli_altri_segreti_senza_desktop_restano_chiusi(cassaforte):
    segreti.salva("tavolare-token", "finto")
    servizio.prepara_token("finto")
    cassaforte.desktop = False
    with pytest.raises(segreti.ErroreSegreti):
        segreti.leggi("tavolare-token")


@pytest.mark.parametrize("c_era", [True, False])
def test_se_l_attivita_non_si_registra_le_copie_nuove_spariscono(cassaforte, monkeypatch, tmp_path, c_era):
    segreti.salva(bot.NOME_SEGRETO, "finto")
    segreti.salva("delera-pit", "finto")
    monkeypatch.setattr(bot, "avvio_installato", lambda piattaforma: c_era)
    monkeypatch.setattr(bot, "_esegui", lambda argv, **k: subprocess.CompletedProcess(argv, 1, "", "negato"))
    with pytest.raises(bot.ErroreBot, match="negato"):
        bot.installa_avvio(con_bot(monkeypatch, tmp_path), "win32")
    assert segreti.copia("delera-pit").exists() is c_era and segreti.copia(bot.NOME_SEGRETO).exists() is c_era


def test_una_scrittura_interrotta_o_scaduta_non_lascia_copie(cassaforte, monkeypatch, tmp_path):
    segreti.salva(bot.NOME_SEGRETO, "finto")
    segreti.salva("delera-pit", "finto")
    (tmp_path / "autonomo-xyz.tmp").write_bytes(b"cifrato")

    def scade(argv, **k):
        raise subprocess.TimeoutExpired(argv, 120)
    monkeypatch.setattr(bot, "avvio_installato", lambda piattaforma: False)
    monkeypatch.setattr(bot, "_esegui", scade)
    with pytest.raises(subprocess.TimeoutExpired):
        bot.togli_avvio("win32")
    assert not bot.resta_installato("win32")
    (tmp_path / "autonomo-xyz.tmp").write_bytes(b"cifrato")
    assert bot.resta_installato("win32")
    with pytest.raises(subprocess.TimeoutExpired):
        bot.installa_avvio(con_bot(monkeypatch, tmp_path), "win32")
    assert not bot.resta_installato("win32") and not list(tmp_path.glob("*autonomo*"))


def test_il_pit_non_esce_stampando_l_oggetto():
    assert "finto" not in repr(delera.Delera("finto", "locprova123"))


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


@solo_windows
def test_vero_la_copia_del_pit_segue_i_cambi_e_vecchia_non_si_apre(tmp_path, monkeypatch):
    monkeypatch.setattr(segreti.host, "cartella", lambda: tmp_path)
    segreti.salva("delera-pit", "valore-finto")
    servizio.prepara_pit()
    copia, utente = segreti.copia("delera-pit"), tmp_path / "delera-pit.bin"
    vecchia = copia.read_bytes()
    assert b"valore-finto" not in vecchia and servizio.leggi_pit(utente.read_bytes()) == "valore-finto"
    segreti.salva("delera-pit", "altro-finto")
    assert servizio.leggi_pit(utente.read_bytes()) == "altro-finto"
    assert permessi(copia) == {"voci": 1, "ereditate": 0, "altrui": 0}
    copia.write_bytes(vecchia)
    with pytest.raises(segreti.ErroreSegreti, match="PIT precedente"):
        servizio.leggi_pit(utente.read_bytes())
    with pytest.raises(segreti.ErroreSegreti):
        segreti._dpapi(vecchia, cifra=False)  # da sola, senza il file dell'utente, non si apre
