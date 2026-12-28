"""L'indice delle prime versioni stava nella cartella di lavoro: si sposta una volta, senza rileggere niente e senza perderlo."""
import json
import os
import plistlib
import shutil
import sqlite3
import sys
from contextlib import closing
from dataclasses import replace

import pytest

from motore import agenzia, bot, configura
from motore.archivio import aggiorna, indice, pianifica, posto, trasloco
from motore.archivio.__main__ import main
from tests.archivio_finto import Archivio
from tests.conftest import usa_agenzia
from tests.test_configura import Risposte
from tests.test_server import chiama


@pytest.fixture
def ar(monkeypatch, tmp_path):
    monkeypatch.setattr(pianifica, "file_plist", lambda etichetta="": tmp_path / "archivio.plist")
    ar = Archivio(monkeypatch, tmp_path)
    ar.scrivi("a.txt", "primula rossa")
    ar.vecchia = ar.lavoro / "archivio"
    return ar


@pytest.fixture
def vecchio(ar):
    """Come lo lasciava una versione precedente: indice, stato, blocco e registro nella cartella di lavoro."""
    ar.aggiorna()
    ar.lavoro.mkdir(exist_ok=True)
    shutil.move(ar.indice, ar.vecchia)
    (ar.vecchia / pianifica.REGISTRO).write_text("riga", encoding="utf-8")
    return ar


def test_si_sposta_una_volta_e_non_rilegge_niente(vecchio, capsys):
    ar = vecchio
    riuscita = json.loads((ar.vecchia / aggiorna.STATO).read_text(encoding="utf-8"))["ultima_riuscita"]
    assert main(["cerca", "primula"]) == 0 and "a.txt" in capsys.readouterr().out
    assert not ar.vecchia.exists() and aggiorna.leggi_stato(ar.indice)["ultima_riuscita"] == riuscita
    assert not trasloco.sposta(ar.a)
    ar.ocr.lette = 0
    assert ar.aggiorna()["fatti"].get("letti", 0) == 0 and ar.trova("primula") == ["a.txt"]


def test_porta_anche_quello_che_sta_ancora_nel_registro_delle_scritture(vecchio, tmp_path):
    """Un giro interrotto lascia le ultime righe nel file -wal: una copia a caldo lo riproduce."""
    ar = vecchio
    with closing(sqlite3.connect(ar.vecchia / indice.NOME)) as c:
        c.execute("pragma journal_mode=wal")
        c.execute("update voce set titolo='dal registro.txt'")
        c.commit()
        shutil.copytree(ar.vecchia, tmp_path / "copia")
    assert (tmp_path / "copia" / (indice.NOME + "-wal")).stat().st_size
    shutil.rmtree(ar.vecchia)
    shutil.move(tmp_path / "copia", ar.vecchia)
    assert trasloco.sposta(ar.a) and ar.trova("primula") == ["dal registro.txt"]


@pytest.mark.parametrize("strumento", ["cerca_archivio", "stato_archivio"])
def test_anche_gli_strumenti_di_claude_lo_spostano(vecchio, strumento):
    errore, _ = chiama(strumento, {"parole": "primula"})
    assert not errore and not vecchio.vecchia.exists()


def test_i_file_di_altri_restano(vecchio):
    (vecchio.vecchia / "appunti.txt").write_text("miei", encoding="utf-8")
    assert trasloco.sposta(vecchio.a) and [f.name for f in vecchio.vecchia.iterdir()] == ["appunti.txt"]


def test_una_cartella_archivio_che_non_e_nostra_non_si_tocca(ar):
    ar.vecchia.mkdir(parents=True)
    (ar.vecchia / aggiorna.STATO).write_text("{}", encoding="utf-8")
    assert not trasloco.sposta(ar.a) and [f.name for f in ar.vecchia.iterdir()] == [aggiorna.STATO]
    (ar.vecchia / pianifica.REGISTRO).write_text("di un altro programma", encoding="utf-8")
    (ar.vecchia / "appunti.txt").write_text("miei", encoding="utf-8")
    assert not trasloco.sposta(ar.a) and len(list(ar.vecchia.iterdir())) == 3


def test_se_ce_ne_sono_due_vale_quello_al_posto_giusto(vecchio):
    ar = vecchio
    ar.scrivi("b.txt", "genziana")
    ar.aggiorna()
    assert not trasloco.sposta(ar.a) and not ar.vecchia.exists() and ar.trova("genziana") == ["b.txt"]


def test_verso_un_altro_disco(vecchio, monkeypatch):
    vero = os.replace

    def tra_dischi(da, a):
        if str(da).startswith(str(vecchio.vecchia)):
            raise OSError(18, "dischi diversi")
        vero(da, a)
    monkeypatch.setattr(os, "replace", tra_dischi)
    assert trasloco.sposta(vecchio.a) and vecchio.trova("primula") == ["a.txt"] and not vecchio.vecchia.exists()
    assert not list(vecchio.indice.glob("*.nuovo"))


def test_un_disco_pieno_non_perde_niente(vecchio, monkeypatch, capsys):
    def pieno(da, a):
        if str(a).endswith(".nuovo"):
            a.write_bytes(b"meta")  # quanto ci stava
        raise OSError(28, "disco pieno")
    with monkeypatch.context() as m:
        m.setattr(os, "replace", pieno)
        m.setattr(shutil, "copy2", pieno)
        assert main(["cerca", "primula"]) == 2 and "libera spazio" in capsys.readouterr().err
    assert not list(vecchio.indice.glob("*.nuovo"))
    assert (vecchio.vecchia / indice.NOME).exists() and not (vecchio.indice / indice.NOME).exists()
    assert trasloco.sposta(vecchio.a) and vecchio.trova("primula") == ["a.txt"]


def test_in_uso_non_si_sposta_e_non_se_ne_rifa_un_altro(vecchio, capsys, monkeypatch):
    ar = vecchio
    with aggiorna.Blocco(ar.vecchia):  # un giro della versione precedente
        assert main(["aggiorna"]) == 5 and "in corso" in capsys.readouterr().out
        errore, testo = chiama("cerca_archivio", {"parole": "primula"})
        assert errore and "in corso" in testo
    monkeypatch.setattr(trasloco, "ATTESA", 0.1)
    with closing(sqlite3.connect(ar.vecchia / indice.NOME)) as c:  # qualcuno lo sta leggendo
        c.execute("begin")
        c.execute("select count(*) from voce").fetchone()
        assert main(["aggiorna"]) == 2 and "in uso" in capsys.readouterr().err
    assert (ar.vecchia / indice.NOME).exists() and not (ar.indice / indice.NOME).exists()
    assert main(["aggiorna"]) == 0 and not ar.vecchia.exists()


def test_un_indice_rovinato_si_sposta_e_si_rifa_da_capo(vecchio, capsys):
    (vecchio.vecchia / indice.NOME).write_bytes(b"non sono un database" * 500)
    assert main(["cerca", "primula"]) == 2 and "--da-capo" in capsys.readouterr().err and not vecchio.vecchia.exists()
    assert main(["aggiorna", "--da-capo"]) == 0 and vecchio.trova("primula") == ["a.txt"]


def test_il_launch_agent_gia_installato_scrive_nel_posto_nuovo(vecchio, tmp_path):
    file = tmp_path / "archivio.plist"
    registro = str(vecchio.vecchia / pianifica.REGISTRO)
    dati = plistlib.loads(pianifica.plist(vecchio.a))
    file.write_bytes(plistlib.dumps({**dati, "StandardOutPath": registro, "StandardErrorPath": registro}))
    trasloco.sposta(vecchio.a)
    assert plistlib.loads(file.read_bytes()) == dati and str(vecchio.indice) in dati["StandardOutPath"]
    altro = {**dati, "StandardOutPath": "/altrove/a.log"}  # di un'altra cartella di lavoro
    file.write_bytes(plistlib.dumps(altro))
    vecchio.vecchia.mkdir()
    (vecchio.vecchia / pianifica.REGISTRO).write_text("riga", encoding="utf-8")  # launchd l'ha riaperto con il percorso di prima
    trasloco.sposta(vecchio.a)
    assert plistlib.loads(file.read_bytes()) == altro and not vecchio.vecchia.exists()


def test_la_guardia_del_bot_cambia_prima_dello_spostamento(vecchio, monkeypatch):
    usa_agenzia(monkeypatch, vecchio.lavoro, archivio={"cartelle": [str(vecchio.documenti)]},
                telegram={"responsabile": "Anna Prova"}, ammessi=[{"nome": "Anna Prova", "telegram_id": "100000001"}])
    a = agenzia.carica()
    a.telegram.cartella.mkdir(parents=True)
    bot.aggiorna_guardia(a)
    assert list(a.telegram.cartella.iterdir()) == []  # un bot mai installato non si installa da qui
    (a.telegram.cartella / "guardia.json").write_text("{}", encoding="utf-8")
    (a.telegram.cartella / "guardia.py").write_text("vecchia", encoding="utf-8")
    visto = []
    monkeypatch.setattr(trasloco, "_chiudi", lambda f: visto.append((a.telegram.cartella / "guardia.py").read_text(encoding="utf-8")))
    assert trasloco.sposta(a) and "indice_vecchio" in visto[0]
    assert json.loads((a.telegram.cartella / "guardia.json").read_text(encoding="utf-8"))["indice"] == str(posto.cartella_dati())
    assert not {n for n, testo in bot.file_della_guardia(a).items() if (a.telegram.cartella / n).read_text(encoding="utf-8") != testo}


def test_smettere_toglie_anche_l_indice_vecchio(vecchio, monkeypatch):
    monkeypatch.setattr(pianifica, "togli", lambda: None)
    senza = replace(vecchio.a, archivio=None)
    configura.dopo_archivio(Risposte("s"), {"archivio": {"cartelle": [str(vecchio.documenti)]}}, senza)
    assert not vecchio.vecchia.exists() and not (vecchio.indice / indice.NOME).exists()


def test_due_cartelle_di_lavoro_hanno_due_indici(ar, tmp_path):
    altra = replace(ar.a, cartella_lavoro=tmp_path / "altra" / ar.lavoro.name)
    assert posto.cartella_indice(altra) != ar.indice and posto.cartella_indice(altra).parent == ar.indice.parent


@pytest.mark.skipif(sys.platform == "win32", reason="i permessi POSIX su Windows non valgono")
def test_la_cartella_la_apre_solo_l_utente(vecchio):
    vecchio.vecchia.chmod(0o755)
    assert trasloco.sposta(vecchio.a) and vecchio.indice.stat().st_mode & 0o077 == 0


def test_un_indice_nuovo_vuoto_non_vince_su_quello_buono(vecchio):
    vecchio.indice.mkdir(parents=True)
    (vecchio.indice / indice.NOME).write_bytes(b"")
    indice.apri(vecchio.indice).close()  # le tabelle ci sono, i documenti no
    assert trasloco.sposta(vecchio.a) and vecchio.trova("primula") == ["a.txt"]


def test_smettere_mentre_e_in_uso_lo_richiede_la_volta_dopo(vecchio, monkeypatch):
    monkeypatch.setattr(pianifica, "togli", lambda: None)
    senza, prima = replace(vecchio.a, archivio=None), {"archivio": {"cartelle": [str(vecchio.documenti)]}}
    d = Risposte()
    with aggiorna.Blocco(vecchio.vecchia):
        configura.dopo_archivio(d, prima, senza)
    assert "in uso" in d.messaggi[0] and (vecchio.vecchia / indice.NOME).exists()
    configura.dopo_archivio(Risposte("s"), {}, senza)  # agenzia.toml ormai non ha più [archivio]
    assert not vecchio.vecchia.exists() and not (vecchio.indice / indice.NOME).exists()


def test_cambiando_cartella_di_lavoro_l_indice_vecchio_esce_da_quella_di_prima(vecchio, monkeypatch, tmp_path):
    monkeypatch.setattr(pianifica, "installa", lambda a: "fatto")
    nuova = replace(vecchio.a, cartella_lavoro=tmp_path / "nuova")
    configura.dopo_archivio(Risposte(*(["n"] if sys.platform in ("win32", "darwin") else [])),
                            {"cartelle": {"lavoro": str(vecchio.lavoro)}}, nuova)
    assert not vecchio.vecchia.exists() and vecchio.trova("primula") == ["a.txt"]


def test_il_giro_automatico_scrive_nel_registro_anche_se_lo_spostamento_fallisce(vecchio, monkeypatch):
    monkeypatch.setattr(sys, "stdout", None)  # come con pythonw su Windows
    monkeypatch.setattr(sys, "stderr", None)
    with aggiorna.Blocco(vecchio.vecchia):
        assert main(["aggiorna", "--automatico"]) == 5
    assert "in corso" in (vecchio.indice / pianifica.REGISTRO).read_text(encoding="utf-8")


def test_cambiando_cartella_con_l_indice_in_uso_si_dice_quale_cancellare(vecchio, tmp_path):
    d = Risposte(*(["n"] if sys.platform in ("win32", "darwin") else []))
    with aggiorna.Blocco(vecchio.vecchia):
        configura.dopo_archivio(d, {"cartelle": {"lavoro": str(vecchio.lavoro)}}, replace(vecchio.a, cartella_lavoro=tmp_path / "nuova"))
    assert any(str(vecchio.vecchia) in m and "cancella" in m for m in d.messaggi) and (vecchio.vecchia / indice.NOME).exists()


def test_togliere_l_automatico_non_aspetta_lo_spostamento(vecchio, monkeypatch):
    tolto = []
    monkeypatch.setattr(pianifica, "togli", lambda: tolto.append(1))
    with aggiorna.Blocco(vecchio.vecchia):
        assert main(["togli"]) == 0 and tolto


def test_chi_comincia_adesso_riceve_la_guardia_nuova(ar, monkeypatch):
    usa_agenzia(monkeypatch, ar.lavoro, archivio={"cartelle": [str(ar.documenti)]},
                telegram={"responsabile": "Anna Prova"}, ammessi=[{"nome": "Anna Prova", "telegram_id": "100000001"}])
    cartella = agenzia.carica().telegram.cartella
    cartella.mkdir(parents=True)
    (cartella / "guardia.json").write_text("{}", encoding="utf-8")
    assert main(["aggiorna"]) == 0 and "indice_vecchio" in (cartella / "guardia.json").read_text(encoding="utf-8")
    negati = json.loads(bot.file_del_bot(agenzia.carica(), "python", "darwin")[".claude/settings.json"])["permissions"]["deny"]
    assert f"Read({bot.regola(posto.cartella_dati())}/**)" in negati


def test_se_l_indice_nuovo_non_si_puo_guardare_quello_vecchio_resta(vecchio, monkeypatch):
    monkeypatch.setattr(trasloco, "ATTESA", 0.1)
    vecchio.indice.mkdir(parents=True)
    indice.apri(vecchio.indice).close()
    with closing(sqlite3.connect(vecchio.indice / indice.NOME)) as c:
        c.execute("pragma locking_mode=exclusive")
        c.execute("begin exclusive")
        with pytest.raises(indice.ErroreIndice, match="in uso"):
            trasloco.sposta(vecchio.a)
    assert (vecchio.vecchia / indice.NOME).exists()
    assert trasloco.sposta(vecchio.a) and vecchio.trova("primula") == ["a.txt"]
