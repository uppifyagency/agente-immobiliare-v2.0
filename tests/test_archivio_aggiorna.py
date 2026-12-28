"""Il giro di aggiornamento su cartelle e calendari inventati: cosa entra, cosa cambia, cosa resta e cosa si segnala."""
import contextlib
import datetime as dt
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import types
from contextlib import closing
from pathlib import Path

import pytest

from motore.archivio import aggiorna, calendari, indice, lettori, lettura, ocr
from tests import documenti_finti as finti
from tests.archivio_finto import Archivio, dentro_la_lettura, stat_finto

INDIRIZZO = "https://example.org/calendario-di-prova.ics"
VOCE = "archivio-ics-visite"
DOMANI = dt.datetime.combine(dt.date.today() + dt.timedelta(days=1), dt.time(9))


@pytest.fixture
def ar(monkeypatch, tmp_path):
    return Archivio(monkeypatch, tmp_path)


# --- documenti ---

def test_primo_giro_e_secondo_senza_novita(ar):
    ar.scrivi("Contratti/preliminare.docx", finti.docx("Caparra per la mansarda"))
    ar.scrivi("scansione.pdf", finti.scansione("qualcosa"))
    ar.scrivi("foto.jpg", finti.immagine("qualcosa", "JPEG"))
    ar.scrivi("video.mp4", "x")
    ar.scrivi("vecchio.doc", "x")
    ar.scrivi("vuoto.txt", "")
    ar.scrivi("rotto.pdf", "non è un pdf")
    stato = ar.aggiorna()
    assert stato["esito"] == "riuscito" and stato["ultima_riuscita"] == stato["fine"]
    assert ar.stati() == {"Contratti/preliminare.docx": "letto", "scansione.pdf": "letto", "foto.jpg": "letto",
                          "video.mp4": "solo_nome", "vecchio.doc": "formato_non_letto", "vuoto.txt": "senza_testo",
                          "rotto.pdf": "errore"}
    assert ar.trova("mansarda") == ["preliminare.docx"] and ar.trova("ortensia") == ["foto.jpg", "scansione.pdf"]
    # Anche ciò che non si legge si trova per nome.
    assert ar.trova("vecchio") == ["vecchio.doc"] and ar.trova("video") == ["video.mp4"]
    fatti = ar.aggiorna()["fatti"]
    assert not any(fatti.values()) and ar.ocr.lette == 2


def test_un_file_cambiato_si_rilegge_e_il_testo_vecchio_sparisce(ar):
    file = ar.scrivi("a.txt", "primula")
    ar.aggiorna()
    file.write_text("genziana e altro", encoding="utf-8")
    assert ar.aggiorna()["fatti"]["letti"] == 1
    assert ar.trova("genziana") == ["a.txt"] and ar.trova("primula") == []


def test_un_file_spostato_o_copiato_non_si_rilegge_e_non_ripassa_in_ocr(ar):
    ar.scrivi("prima/scansione.pdf", finti.scansione("qualcosa"))
    ar.aggiorna()
    (ar.documenti / "dopo").mkdir()
    shutil.move(ar.documenti / "prima" / "scansione.pdf", ar.documenti / "dopo" / "rinominata.pdf")
    shutil.copy(ar.documenti / "dopo" / "rinominata.pdf", ar.documenti / "copia.pdf")
    fatti = ar.aggiorna()["fatti"]
    assert (fatti["letti"], fatti["riconosciuti"], fatti["passati_in_ocr"], ar.ocr.lette) == (0, 2, 0, 1)
    assert ar.trova("ortensia") == ["copia.pdf", "rinominata.pdf"]
    assert ar.trova("ortensia dopo") == ["rinominata.pdf"] and ar.trova("prima") == []


def test_un_file_solo_toccato_non_si_rilegge(ar):
    file = ar.scrivi("a.txt", "primula")
    ar.aggiorna()
    os.utime(file, (1_900_000_000, 1_900_000_000))
    fatti = ar.aggiorna()["fatti"]
    assert (fatti["letti"], fatti["riconosciuti"]) == (0, 1)
    assert indice.cerca(ar.indice, "primula")["risultati"][0]["data"].startswith("2030-03-1")


def test_la_stessa_scansione_in_due_cartelle_passa_in_ocr_una_volta(ar):
    contenuto = finti.scansione("qualcosa")
    ar.scrivi("uno/a.pdf", contenuto)
    ar.scrivi("due/b.pdf", contenuto)
    ar.aggiorna()
    assert ar.ocr.lette == 1 and ar.trova("ortensia") == ["a.pdf", "b.pdf"]


def test_un_file_cancellato_sparisce_e_il_testo_non_resta_nel_file_dell_indice(ar):
    ar.scrivi("a.txt", "parolachesparisce")
    ar.scrivi("b.txt", "resta")
    ar.aggiorna()
    (ar.documenti / "a.txt").unlink()
    assert ar.aggiorna()["fatti"]["tolti"] == 1
    assert ar.trova("parolachesparisce") == [] and list(ar.stati()) == ["b.txt"]
    assert b"parolachesparisce" not in b"".join(p.read_bytes() for p in ar.indice.iterdir() if p.is_file())


def test_un_disco_staccato_o_una_cartella_di_colpo_vuota_non_cancellano_l_indice(ar):
    ar.scrivi("a.txt", "primula")
    prima = ar.aggiorna()["ultima_riuscita"]
    via = ar.base / "staccata"
    ar.documenti.rename(via)
    stato = ar.aggiorna()
    assert stato["esito"] == "con errori" and "cartella non trovata" in stato["errori"][0] and stato["ultima_riuscita"] == prima
    assert ar.trova("primula") == ["a.txt"]
    assert "spostato o cancellato" in indice.cerca(ar.indice, "primula")["risultati"][0]["avviso"]
    ar.documenti.mkdir()
    assert "di colpo vuota" in ar.aggiorna()["errori"][0] and ar.trova("primula") == ["a.txt"]


@pytest.mark.skipif(sys.platform == "win32" or not hasattr(os, "geteuid") or os.geteuid() == 0,
                    reason="i permessi con chmod valgono su macOS e Linux, e non per l'amministratore")
def test_una_sottocartella_senza_permesso_si_segnala_e_le_sue_voci_restano(ar):
    chiusa = ar.scrivi("chiusa/a.txt", "primula").parent
    file = ar.scrivi("b.txt", "genziana")
    ar.aggiorna()
    chiusa.chmod(0)
    file.write_text("viola del pensiero", encoding="utf-8")
    file.chmod(0)
    try:
        stato = ar.aggiorna()
        assert "non leggibili" in stato["errori"][0] and ar.trova("primula") == ["a.txt"]
        assert ar.stati()["b.txt"] == "non_accessibile"
        assert indice.riepilogo(ar.indice)["segnalati"]["non_accessibile"]["quanti"] == 1
    finally:
        chiusa.chmod(0o700)
        file.chmod(0o600)
    assert ar.aggiorna()["esito"] == "riuscito"  # si riprova da solo
    assert ar.stati()["b.txt"] == "letto" and ar.trova("viola") == ["b.txt"]
    ar.documenti.chmod(0)
    try:
        assert "cartella non leggibile" in ar.aggiorna()["errori"][0]
    finally:
        ar.documenti.chmod(0o700)
    assert ar.trova("primula") == ["a.txt"]


def test_cosa_non_si_cataloga(ar):
    for rif in (".nascosto", "~$aperto.docx", "Thumbs.db", ".git/x.txt", "Libreria.photoslibrary/x.txt", "Personale/x.txt", "ok.txt"):
        ar.scrivi(rif, "x")
    ar.configura(cartelle=[str(ar.documenti)], escludi=["personale"])
    ar.aggiorna()
    assert list(ar.stati()) == ["ok.txt"]


def test_l_indice_non_cataloga_se_stesso(ar):
    ar.scrivi("a.txt", "x")
    ar.lavoro.mkdir(exist_ok=True)
    (ar.lavoro / "nota.txt").write_text("y", encoding="utf-8")
    ar.configura(cartelle=[str(ar.lavoro)])
    ar.aggiorna()
    ar.aggiorna()
    assert list(ar.stati()) == ["nota.txt"]


@pytest.mark.skipif(sys.platform == "win32", reason="creare un collegamento su Windows chiede un permesso speciale")
def test_un_collegamento_si_segnala_e_non_si_segue(ar):
    ar.scrivi("a.txt", "x")
    (ar.documenti / "giro").symlink_to(ar.documenti, target_is_directory=True)
    stato = ar.aggiorna()
    assert stato["esito"] == "riuscito" and "1 collegamenti non seguiti" in stato["avvisi"][0]
    assert list(ar.stati()) == ["a.txt"]


def test_un_file_troppo_grande_si_segnala(ar, monkeypatch):
    monkeypatch.setattr(aggiorna, "MASSIMO_FILE", 10)
    ar.scrivi("a.txt", "più di dieci byte")
    ar.aggiorna()
    assert ar.stati() == {"a.txt": "troppo_grande"}


def test_un_documento_con_password_si_segnala(ar):
    ar.scrivi("a.docx", lettori.OLE + b"\0" * 50)
    ar.aggiorna()
    s = indice.riepilogo(ar.indice)["segnalati"]["protetto"]
    assert s["quanti"] == 1 and s["esempi"][0]["percorso"] == str(ar.documenti / "a.docx") and s["esempi"][0]["motivo"]


# --- file rimasti nel cloud ---

@pytest.fixture
def nel_cloud(monkeypatch):
    """I nomi messi qui sembrano solo online."""
    nomi, vero = set(), aggiorna.esplora

    def esplora(*argomenti):
        for rif, s in vero(*argomenti):
            nel = os.path.basename(rif) in nomi
            yield rif, stat_finto(s, st_file_attributes=0x400000 if nel else 0)
    monkeypatch.setattr(aggiorna, "esplora", esplora)
    return nomi


def test_solo_online_si_segnala_senza_aprirlo_e_si_legge_quando_arriva(ar, nel_cloud, monkeypatch):
    nel_cloud.add("a.txt")
    ar.scrivi("a.txt", "primula")
    aperti = []
    vero = aggiorna.Giro._apri_file
    monkeypatch.setattr(aggiorna.Giro, "_apri_file", lambda self, r: aperti.append(r["rif"]) or vero(self, r))
    ar.aggiorna()
    assert ar.stati() == {"a.txt": "solo_online"} and aperti == [] and ar.trova("a.txt") == ["a.txt"]
    nel_cloud.clear()
    ar.aggiorna()
    assert ar.stati() == {"a.txt": "letto"} and ar.trova("primula") == ["a.txt"]
    # Tornato nel cloud senza cambiare: il testo resta. Spostato lì: lo si riconosce senza aprirlo.
    nel_cloud.update(("a.txt",))
    (ar.documenti / "altra").mkdir()
    (ar.documenti / "a.txt").rename(ar.documenti / "altra" / "a.txt")
    aperti.clear()
    ar.aggiorna()
    assert ar.stati() == {"altra/a.txt": "letto"} and ar.trova("primula altra") == ["a.txt"] and aperti == []


def test_solo_online_con_leggi_si_scarica_si_legge_e_si_ridà_lo_spazio(ar, nel_cloud, monkeypatch):
    nel_cloud.add("a.txt")
    file = ar.scrivi("a.txt", "primula")
    rimessi = []
    monkeypatch.setattr(aggiorna, "_rimetti_online", rimessi.append)
    ar.configura(cartelle=[str(ar.documenti)], solo_online="leggi")
    monkeypatch.setattr(aggiorna, "SPAZIO_MINIMO", 1 << 80)
    ar.aggiorna()
    assert ar.stati() == {"a.txt": "solo_online"} and rimessi == []
    assert "poco spazio" in indice.riepilogo(ar.indice)["segnalati"]["solo_online"]["esempi"][0]["motivo"]
    monkeypatch.setattr(aggiorna, "SPAZIO_MINIMO", 0)
    ar.aggiorna()
    assert ar.stati() == {"a.txt": "letto"} and ar.trova("primula") == ["a.txt"] and rimessi == [str(file)]
    # Una scansione si apre due volte e torna online ogni volta: tenerle tutte fino all'OCR riempirebbe il disco.
    nel_cloud.add("b.png")
    foto = ar.scrivi("b.png", finti.immagine("x"))
    ar.aggiorna()
    assert ar.stati()["b.png"] == "letto" and rimessi == [str(file), str(foto), str(foto)]


def test_come_si_riconosce_un_file_solo_online(tmp_path):
    vero = tmp_path.stat()
    assert not aggiorna.solo_online(vero) and not aggiorna.solo_online(stat_finto(vero, st_file_attributes=0x20))
    for attributo in (0x1000, 0x40000, 0x400000):
        assert aggiorna.solo_online(stat_finto(vero, st_file_attributes=attributo))
    assert aggiorna.solo_online(stat_finto(vero, st_flags=0x40000000))


# --- giri interrotti ---

def test_il_limite_di_tempo_ferma_e_il_prossimo_riprende(ar, monkeypatch):
    for n in range(3):
        ar.scrivi(f"{n}.txt", f"testo {n}")
    with monkeypatch.context() as m:  # non undo(): toglierebbe anche le protezioni di conftest.py
        m.setattr(aggiorna.Limite, "scaduto", lambda self: True)
        stato = ar.aggiorna(minuti=1)
    assert stato["esito"] == "interrotto" and stato["ultima_riuscita"] == "" and "limite di tempo" in stato["avvisi"][0]
    assert set(ar.stati().values()) == {"da_leggere"}
    assert ar_ripreso(ar)["fatti"]["letti"] == 3


def ar_ripreso(ar):
    return aggiorna.aggiorna(ar.a)


def test_il_limite_conta_i_minuti():
    import time
    assert not aggiorna.Limite(0, time.monotonic() - 9999).scaduto()
    assert not aggiorna.Limite(1, time.monotonic()).scaduto() and aggiorna.Limite(1, time.monotonic() - 61).scaduto()


def test_uno_spostamento_si_riconosce_anche_se_il_giro_si_ferma_a_meta(ar, monkeypatch):
    ar.scrivi("a.pdf", finti.scansione("qualcosa"))
    ar.aggiorna()
    (ar.documenti / "a.pdf").rename(ar.documenti / "b.pdf")
    with monkeypatch.context() as m:
        m.setattr(aggiorna.Limite, "scaduto", lambda self: True)
        ar.aggiorna(minuti=1)
    assert ar.trova("ortensia") == []  # quello di prima non c'è più, quello nuovo non è ancora letto
    ar.aggiorna()
    assert ar.trova("ortensia") == ["b.pdf"] and ar.ocr.lette == 1


def test_un_file_che_fa_cadere_il_processo_si_salta_dopo_tre_volte(ar, monkeypatch):
    ar.leggi_qui()
    ar.scrivi("cattivo.txt", "x")
    ar.scrivi("buono.docx", finti.docx("primula"))
    vero = lettori.leggi

    def cade(contenuto, nome):
        if "cattivo" in nome:
            raise SystemExit  # come un processo chiuso: nessuno lo gestisce
        return vero(contenuto, nome)
    monkeypatch.setattr(lettori, "leggi", cade)
    for _ in range(aggiorna.TENTATIVI):
        with pytest.raises(SystemExit):
            ar.aggiorna()
    assert ar.aggiorna()["esito"] == "riuscito"
    assert ar.stati() == {"cattivo.txt": "errore", "buono.docx": "letto"}


def test_un_errore_inatteso_su_un_file_non_ferma_gli_altri(ar, monkeypatch):
    ar.leggi_qui()
    ar.scrivi("a.txt", "x")
    ar.scrivi("b.docx", finti.docx("primula"))
    vero = lettori.leggi
    monkeypatch.setattr(lettori, "leggi", lambda c, n: 1 / 0 if n == "a.txt" else vero(c, n))
    assert ar.aggiorna()["esito"] == "riuscito" and ar.stati() == {"a.txt": "errore", "b.docx": "letto"}


def test_senza_ocr_le_scansioni_aspettano_e_il_resto_si_cerca(ar, monkeypatch):
    ar.scrivi("a.pdf", finti.scansione("qualcosa"))
    ar.scrivi("b.txt", "primula")

    def assente():
        raise ocr.OcrAssente("manca il motore")
    with monkeypatch.context() as m:
        m.setattr(ocr, "Motore", assente)
        stato = ar.aggiorna()
    assert stato["esito"] == "con errori" and "OCR non disponibile: manca il motore" in stato["errori"][0]
    assert ar.stati() == {"a.pdf": "da_ocr", "b.txt": "letto"}
    ar.aggiorna()
    assert ar.stati()["a.pdf"] == "letto"


def test_una_scansione_cambiata_durante_il_giro_si_rilegge_al_prossimo(ar, monkeypatch):
    file = ar.scrivi("a.png", finti.immagine("x"))
    vero = aggiorna.Giro._ocr_tutti

    def cambia_e_leggi(self):
        file.write_bytes(finti.immagine("y"))
        vero(self)
    with monkeypatch.context() as m:
        m.setattr(aggiorna.Giro, "_ocr_tutti", cambia_e_leggi)
        ar.aggiorna()
    assert ar.stati() == {"a.png": "da_leggere"} and ar.ocr.lette == 0
    ar.aggiorna()
    assert ar.stati() == {"a.png": "letto"}


def test_una_lingua_diversa_dall_italiano_si_dice(ar):
    ar.ocr.lingua = "en-US"
    ar.scrivi("a.png", finti.immagine("x"))
    assert "OCR in lingua en-US" in ar.aggiorna()["avvisi"][0]


def test_lettori_nuovi_rileggono_tutto(ar, monkeypatch):
    ar.scrivi("a.txt", "primula")
    ar.aggiorna()
    monkeypatch.setattr(lettori, "VERSIONE", lettori.VERSIONE + 1)
    assert ar.aggiorna()["fatti"]["letti"] == 1
    assert ar.aggiorna()["fatti"]["letti"] == 0


def test_una_cartella_tolta_dalla_configurazione_esce_dall_indice(ar):
    ar.scrivi("a.txt", "primula")
    altra = ar.base / "altra"
    altra.mkdir()
    (altra / "b.txt").write_text("genziana", encoding="utf-8")
    ar.configura(cartelle=[str(ar.documenti), str(altra)])
    ar.aggiorna()
    assert ar.trova("genziana") == ["b.txt"]
    ar.configura(cartelle=[str(ar.documenti)])
    ar.aggiorna()
    assert ar.trova("genziana") == [] and ar.trova("primula") == ["a.txt"]


def test_una_cartella_che_cambia_posto_si_riconosce_senza_rifare_l_ocr(ar):
    ar.scrivi("a.pdf", finti.scansione("qualcosa"))
    ar.aggiorna()
    nuova = ar.base / "disco nuovo"
    # Prima la configurazione, poi il disco: finché la cartella nuova non si legge, il testo di prima aspetta.
    ar.configura(cartelle=[str(nuova)])
    assert ar.aggiorna()["esito"] == "con errori" and ar.trova("ortensia") == []
    assert ar.aggiorna()["fatti"]["tolti"] == 0  # contato una volta sola
    ar.documenti.rename(nuova)
    fatti = ar.aggiorna()["fatti"]
    assert (fatti["riconosciuti"], ar.ocr.lette) == (1, 1) and ar.trova("ortensia") == ["a.pdf"]
    # Di nuovo su un posto che non c'è, poi indietro mentre anche il primo disco è staccato.
    ar.configura(cartelle=[str(ar.base / "assente")])
    ar.aggiorna()
    nuova.rename(ar.base / "staccato")
    ar.configura(cartelle=[str(nuova)])
    ar.aggiorna()
    (ar.base / "staccato").rename(nuova)
    ar.aggiorna()
    assert ar.trova("ortensia") == ["a.pdf"] and ar.ocr.lette == 1
    ar.configura(calendari=["Visite"])
    ar.aggiorna()
    assert b"ortensia" not in b"".join(p.read_bytes() for p in ar.indice.iterdir() if p.is_file())


# --- errori passeggeri e letture a metà ---

def test_l_ocr_che_non_risponde_si_riprova_e_dopo_tre_volte_e_un_errore(ar, monkeypatch):
    ar.scrivi("a.png", finti.immagine("x"))
    with monkeypatch.context() as m:
        def lento(self, contenuto, nome, *_):
            raise lettori.Passeggero("non ha risposto in tempo")
        m.setattr(ar.ocr, "immagine", lento)
        for _ in range(aggiorna.TENTATIVI):
            ar.aggiorna()
            assert ar.stati() == {"a.png": "da_ocr"}
        ar.aggiorna()
        assert ar.stati() == {"a.png": "errore"}
        assert "in tempo" in indice.riepilogo(ar.indice)["segnalati"]["errore"]["esempi"][0]["motivo"]
    ar.aggiorna()
    assert ar.stati() == {"a.png": "errore"}
    ar.aggiorna(riprova=True)
    assert ar.stati() == {"a.png": "letto"}


def test_le_pagine_non_riuscite_si_riprovano_e_le_altre_si_cercano_subito(ar):
    ar.ocr.mancate = (1,)
    ar.scrivi("a.pdf", finti.scansione("una", "due"))
    ar.aggiorna()
    assert ar.stati() == {"a.pdf": "da_ocr"} and ar.trova("ortensia") == ["a.pdf"]
    for _ in range(aggiorna.TENTATIVI):
        ar.aggiorna()
    assert ar.stati() == {"a.pdf": "letto_in_parte"} and ar.trova("ortensia") == ["a.pdf"]
    assert "alle pagine 2" in indice.riepilogo(ar.indice)["segnalati"]["letto_in_parte"]["esempi"][0]["motivo"]
    ar.ocr.mancate = ()
    ar.aggiorna(riprova=True)
    assert ar.stati() == {"a.pdf": "letto"}


def test_i_tentativi_sommano_le_pagine_riuscite(ar, monkeypatch):
    riesce, chieste = [0], []

    def a_pezzi(self, quali, disegnata, lette):
        chieste.append(quali)
        lette.update({i: f"parola{i}" for i in quali if i in riesce})
        return {i: lettori.Passeggero("muto") for i in quali if i not in riesce}
    monkeypatch.setattr(ar.ocr, "pagine_pdf", a_pezzi)
    ar.scrivi("a.pdf", finti.scansione("una", "due", "tre"))
    ar.aggiorna()
    riesce[:] = [1]
    ar.aggiorna()
    assert ar.trova("parola0 parola1") == ["a.pdf"]
    assert not {"0", "1", "dettagli"} & set(indice.cerca(ar.indice, "parola0")["risultati"][0])  # il lavoro a metà resta interno
    with monkeypatch.context() as m:  # un motore che manca non fa perdere il lavoro già fatto
        def assente(*_):
            raise ocr.OcrAssente("manca")
        m.setattr(ar.ocr, "pagine_pdf", assente)
        ar.aggiorna()
    riesce[:] = []
    for _ in range(aggiorna.TENTATIVI):
        ar.aggiorna()
    assert chieste[:3] == [(0, 1, 2), (1, 2), (2,)] and set(chieste[3:]) == {(2,)} and ar.stati() == {"a.pdf": "letto_in_parte"}
    assert ar.trova("parola0 parola1") == ["a.pdf"]
    assert "alle pagine 3" in indice.riepilogo(ar.indice)["segnalati"]["letto_in_parte"]["esempi"][0]["motivo"]
    assert pagine_da_parte(ar) == {"{}"}
    ar.aggiorna(riprova=True)
    assert chieste[-1] == (0, 1, 2)  # una richiesta esplicita ricomincia da capo


def pagine_da_parte(ar):
    with closing(indice.apri_lettura(ar.indice)) as c:
        return {r[0] for r in c.execute("select dettagli from voce")}


@pytest.mark.parametrize("nuovo", [b"rovinato", finti.pdf_con_password(), b"", finti.pdf("tulipano " * 40)],
                         ids=["rovinato", "protetto", "vuoto", "con testo"])
def test_il_testo_di_un_contenuto_sostituito_non_resta_da_parte(ar, nuovo):
    ar.ocr.mancate = (1,)
    ar.scrivi("a.pdf", finti.scansione("una", "due"))
    ar.aggiorna()
    assert "ortensia" in str(pagine_da_parte(ar))
    ar.scrivi("a.pdf", nuovo)
    ar.aggiorna()
    assert pagine_da_parte(ar) == {"{}"}


def test_una_copia_gemella_non_lascia_pagine_da_parte(ar):
    ar.ocr.mancate = (1,)
    for nome in ("a.pdf", "b.pdf"):
        ar.scrivi(nome, finti.scansione("una", "due"))
    ar.aggiorna()
    ar.ocr.mancate = ()
    ar.aggiorna()
    assert set(ar.stati().values()) == {"letto"} and pagine_da_parte(ar) == {"{}"}


def test_le_pagine_di_un_contenuto_vecchio_non_passano_al_nuovo(ar):
    ar.ocr.mancate = (1,)
    ar.scrivi("a.pdf", finti.scansione("una", "due"))
    ar.aggiorna()
    ar.ocr.mancate, prima = (), ar.ocr.lette
    ar.scrivi("a.pdf", finti.scansione("tre", "quattro", "cinque"))
    ar.aggiorna()
    assert ar.stati() == {"a.pdf": "letto"} and ar.ocr.lette == prima + 3


def test_un_testo_troppo_lungo_si_segnala(ar, monkeypatch):
    ar.leggi_qui()
    monkeypatch.setattr(lettori, "MASSIMO_TESTO", 10)
    ar.scrivi("a.txt", "primula e molto altro testo")
    ar.aggiorna()
    assert ar.stati() == {"a.txt": "letto_in_parte"} and ar.trova("primula") == ["a.txt"]
    # Una copia si riconosce, e dice lo stesso motivo.
    ar.scrivi("copia.txt", "primula e molto altro testo")
    ar.scrivi("scansione.pdf", finti.scansione("x"))
    ar.aggiorna()
    assert set(ar.stati().values()) == {"letto_in_parte"}
    assert {e["motivo"] for e in indice.riepilogo(ar.indice)["segnalati"]["letto_in_parte"]["esempi"]} == {lettori.TROPPO_LUNGO}


def test_riprova_non_cancella_il_testo_di_un_file_tornato_online(ar, nel_cloud, monkeypatch):
    ar.leggi_qui()
    monkeypatch.setattr(lettori, "MASSIMO_TESTO", 10)
    ar.scrivi("a.txt", "primula e molto altro testo")
    ar.aggiorna()
    nel_cloud.add("a.txt")
    ar.aggiorna()
    ar.aggiorna(riprova=True)
    assert ar.trova("primula") == ["a.txt"]


def test_se_l_ocr_non_risponde_su_piu_file_il_giro_smette(ar, monkeypatch):
    for n in range(5):
        ar.scrivi(f"{n}.png", finti.immagine(str(n)))
    chiesti = []

    def muto(self, contenuto, nome, *_):
        chiesti.append(nome)
        raise lettori.Passeggero("non risponde")
    monkeypatch.setattr(ar.ocr, "immagine", muto)
    assert "l'OCR non risponde" in ar.aggiorna()["errori"][0] and len(chiesti) == aggiorna.FILE_SENZA_RISPOSTA


def test_se_l_ocr_non_risponde_sulle_pagine_dei_pdf_il_giro_smette(ar):
    ar.ocr.mancate = (0,)
    for n in range(aggiorna.FILE_SENZA_RISPOSTA + 2):
        ar.scrivi(f"{n}.pdf", finti.scansione(str(n)))
    assert "l'OCR non risponde" in ar.aggiorna()["errori"][0] and ar.ocr.lette == aggiorna.FILE_SENZA_RISPOSTA


def test_le_pagine_che_non_si_disegnano_non_passano_per_un_ocr_muto(ar, monkeypatch):
    def rovinata(self, *_):
        return {0: lettori.ErroreLettura("pagina rovinata")}
    monkeypatch.setattr(ar.ocr, "pagine_pdf", rovinata)
    for n in range(aggiorna.FILE_SENZA_RISPOSTA + 2):
        ar.scrivi(f"{n}.pdf", finti.scansione(str(n)))
    ar.scrivi("foto.png", finti.immagine("x"))  # le foto sono in fondo alla coda
    assert ar.aggiorna()["errori"] == []
    stati = ar.stati()
    assert stati.pop("foto.png") == "letto" and set(stati.values()) == {"letto_in_parte"}


def test_un_guasto_del_momento_su_una_pagina_si_riprova_e_non_ferma_il_giro(ar, monkeypatch):
    def guasto(self, *_):
        return {0: lettori.DaRiprovare("disco pieno")}
    with monkeypatch.context() as m:
        m.setattr(ar.ocr, "pagine_pdf", guasto)
        for n in range(aggiorna.FILE_SENZA_RISPOSTA + 2):
            ar.scrivi(f"{n}.pdf", finti.scansione(str(n)))
        assert ar.aggiorna()["errori"] == [] and set(ar.stati().values()) == {"da_ocr"}
    ar.aggiorna()
    assert set(ar.stati().values()) == {"letto"}


def test_la_memoria_esaurita_su_piu_file_non_e_colpa_dell_ocr(ar, monkeypatch):
    ar.leggi_qui()
    def pieno(contenuto, nome):
        if nome != "z.txt":
            raise MemoryError
        return lettori.Letto("primula")
    monkeypatch.setattr(lettori, "leggi", pieno)
    for n in range(aggiorna.FILE_SENZA_RISPOSTA + 2):
        ar.scrivi(f"{n}.txt", str(n))
    ar.scrivi("z.txt", "z")
    assert ar.aggiorna()["errori"] == [] and ar.stati()["z.txt"] == "letto"


def test_un_pdf_interrotto_si_cerca_e_si_segnala_anche_dopo_l_ocr(ar):
    scritto = finti.pdf("Prima pagina con la parola primula e altre", "Seconda pagina")
    scansito = finti.scansione("una", "due")
    ar.scrivi("scritto.pdf", scritto[:scritto.rindex(b"\nxref\n")])
    ar.scrivi("scansito.pdf", scansito[:scansito.rindex(b"\nxref\n")])
    ar.aggiorna()
    assert ar.stati() == {"scritto.pdf": "letto_in_parte", "scansito.pdf": "letto_in_parte"}
    assert ar.trova("primula") == ["scritto.pdf"] and ar.trova("ortensia") == ["scansito.pdf"]
    motivi = {e["motivo"] for e in indice.riepilogo(ar.indice)["segnalati"]["letto_in_parte"]["esempi"]}
    assert motivi == {lettori.INTERROTTO}
    ar.ocr.mancate = (1,)
    ar.scrivi("scansito.pdf", scansito[:scansito.rindex(b"xref\n0 1")])
    for _ in range(aggiorna.TENTATIVI):
        ar.aggiorna()
    motivi = {e["motivo"] for e in indice.riepilogo(ar.indice)["segnalati"]["letto_in_parte"]["esempi"]}
    assert f"{lettori.INTERROTTO}; OCR non riuscito alle pagine 2" in motivi


def test_una_libreria_che_manca_ferma_il_giro_senza_dare_colpa_ai_file(ar, monkeypatch):
    ar.leggi_qui()
    ar.scrivi("a.txt", "primula")
    with monkeypatch.context() as m:
        def manca(contenuto, nome):
            raise ModuleNotFoundError("x", name="libreria_di_prova")
        m.setattr(lettori, "leggi", manca)
        for _ in range(aggiorna.TENTATIVI + 1):
            assert "manca la libreria libreria_di_prova" in ar.aggiorna()["errori"][0]
    assert ar.stati() == {"a.txt": "da_leggere"}
    ar.aggiorna()
    assert ar.stati() == {"a.txt": "letto"}


# --- documenti scritti per bloccare il giro ---

def motivi(ar, stato):
    return {Path(e["percorso"]).name: e["motivo"] for e in indice.riepilogo(ar.indice)["segnalati"][stato]["esempi"]}


def test_vero_un_documento_che_non_finisce_e_uno_che_fa_cadere_il_processo_si_segnalano_e_il_giro_prosegue(ar, monkeypatch, tmp_path):
    provati = tmp_path / "provati"
    dentro_la_lettura(monkeypatch, tmp_path / "guasti", f"""
from motore.archivio import lettori
vero = lettori.leggi
def leggi(contenuto, nome):
    with open({str(provati)!r}, "a") as f:
        f.write(nome + " ")
    if nome == "lento.txt":
        fermo()
    if nome == "cade.txt":
        os._exit(9)
    return vero(contenuto, nome)
lettori.leggi = leggi
""")
    monkeypatch.setattr(lettura, "ATTESA_FILE", 2)
    for nome in ("a.txt", "cade.txt", "lento.txt", "z.txt"):
        ar.scrivi(nome, f"primula {nome}")
    stato = ar.aggiorna()
    assert stato["esito"] == "riuscito" and stato["errori"] == []
    assert ar.trova("primula") == ["a.txt", "z.txt"] and ar.stati()["lento.txt"] == ar.stati()["cade.txt"] == "da_leggere"
    for _ in range(aggiorna.TENTATIVI + 2):
        ar.aggiorna()
    assert ar.stati() == {"a.txt": "letto", "cade.txt": "errore", "lento.txt": "errore", "z.txt": "letto"}
    assert set(motivi(ar, "errore")) == {"cade.txt", "lento.txt"} and "non finisce" in motivi(ar, "errore")["lento.txt"]
    volte = provati.read_text(encoding="utf-8").split()
    assert sorted(volte) == sorted(["a.txt", "z.txt", *["cade.txt", "lento.txt"] * aggiorna.TENTATIVI])


def test_vero_una_lettura_interrotta_una_volta_sola_riesce_al_giro_dopo(ar, monkeypatch, tmp_path):
    ar.scrivi("a.txt", "primula")
    ar.aggiorna()
    ar.scrivi("a.txt", "camelia nuova")
    with monkeypatch.context() as m:
        dentro_la_lettura(m, tmp_path / "guasti", "from motore.archivio import lettori\nlettori.leggi = lambda *_: os._exit(9)\n")
        ar.aggiorna()
    assert ar.stati() == {"a.txt": "da_leggere"} and ar.trova("primula") == ["a.txt"]  # intanto si cerca quello che c'era
    ar.aggiorna()
    assert ar.stati() == {"a.txt": "letto"} and ar.trova("camelia") == ["a.txt"]


def pagine_disegnate(ar, monkeypatch) -> list[int]:
    """Le pagine che il motore ha ricevuto, una lista sola per tutti i giri."""
    arrivate = []

    def pagine_pdf(self, quali, disegnata, lette):
        mancate = {}
        for i in quali:
            try:
                disegnata(i)
                arrivate.append(i)
                lette[i] = f"parola{i}"
            except lettori.ErroreLettura as errore:
                mancate[i] = errore
        return mancate

    def immagine(self, contenuto, nome, pagine, lette):
        for i, _ in pagine:
            arrivate.append(i)
            lette[i] = f"parola{i}"
    monkeypatch.setattr(ar.ocr, "pagine_pdf", pagine_pdf)
    monkeypatch.setattr(ar.ocr, "immagine", immagine)
    return arrivate


def tiff(*misure: int) -> bytes:
    from PIL import Image
    file, pagine = io.BytesIO(), [Image.new("L", (m, 100), 200) for m in misure]
    pagine[0].save(file, "TIFF", save_all=True, append_images=pagine[1:])
    return file.getvalue()


GUASTO_ALLA_TERZA = {
    "a.pdf": "vera = ocr.disegna\nocr.disegna = lambda d, n, f: fermo() if n == 2 else vera(d, n, f)\n",
    "a.tif": "vera = ocr.prepara\ndef prepara(c, f, da):\n    for n in vera(c, f, da):\n        yield fermo() if n == 2 else n\n"
             "ocr.prepara = prepara\n"}


@pytest.mark.parametrize("nome", GUASTO_ALLA_TERZA)
def test_vero_le_pagine_gia_lette_restano_se_una_blocca_la_lettura(ar, monkeypatch, tmp_path, nome):
    arrivate = pagine_disegnate(ar, monkeypatch)
    ar.scrivi(nome, finti.scansione("a", "b", "c") if nome == "a.pdf" else tiff(100, 101, 102))
    with monkeypatch.context() as m:
        dentro_la_lettura(m, tmp_path / "guasti", "from motore.archivio import ocr\n" + GUASTO_ALLA_TERZA[nome])
        m.setattr(lettura, "ATTESA_PAGINA", 2)
        ar.aggiorna()
        assert ar.stati() == {nome: "da_ocr"} and ar.trova("parola0 parola1") == [nome] and arrivate == [0, 1]
    ar.aggiorna()  # il guasto era del momento: si legge solo quella che mancava
    assert ar.stati() == {nome: "letto"} and ar.trova("parola0 parola1 parola2") == [nome] and arrivate == [0, 1, 2]
    assert pagine_da_parte(ar) == {"{}"}


@pytest.mark.parametrize("nome", GUASTO_ALLA_TERZA)
def test_vero_una_pagina_che_blocca_sempre_si_segnala_e_non_si_ritenta_all_infinito(ar, monkeypatch, tmp_path, nome):
    arrivate = pagine_disegnate(ar, monkeypatch)
    ar.scrivi(nome, finti.scansione("a", "b", "c") if nome == "a.pdf" else tiff(100, 101, 102))
    dentro_la_lettura(monkeypatch, tmp_path / "guasti", "from motore.archivio import ocr\n" + GUASTO_ALLA_TERZA[nome])
    monkeypatch.setattr(lettura, "ATTESA_PAGINA", 1)
    for _ in range(aggiorna.TENTATIVI):
        ar.aggiorna()
    assert ar.stati() == {nome: "letto_in_parte"} and ar.trova("parola0 parola1") == [nome] and arrivate == [0, 1]
    assert re.search("alle pagine 3|dopo la pagina 2", motivi(ar, "letto_in_parte")[nome])
    monkeypatch.setattr(lettura.Lettura, "_chiedi", None)  # da qui nessuno lo riapre
    assert ar.aggiorna()["errori"] == [] and ar.stati() == {nome: "letto_in_parte"}


@pytest.mark.parametrize("nome", ["a.pdf", "a.tif"])
@pytest.mark.parametrize("guasto", [lettura.Assente("non parte"), MemoryError(), ocr.OcrAssente("manca"), KeyboardInterrupt()],
                         ids=["lettura", "memoria", "motore", "fermato"])
def test_le_pagine_gia_lette_restano_se_il_giro_si_ferma_a_meta(ar, monkeypatch, nome, guasto):
    arrivate = pagine_disegnate(ar, monkeypatch)
    ar.scrivi(nome, finti.scansione("a", "b", "c") if nome == "a.pdf" else tiff(100, 101, 102))
    vera = lettura.Lettura._chiedi

    def chiedi(self, cosa, *x):
        if cosa in ("disegna", "immagine") and x[-1] == 2:
            raise guasto
        return vera(self, cosa, *x)
    with monkeypatch.context() as m:
        m.setattr(lettura.Lettura, "_chiedi", chiedi)
        with contextlib.suppress(KeyboardInterrupt):
            ar.aggiorna()
    assert ar.stati() == {nome: "da_ocr"} and arrivate == [0, 1]
    ar.aggiorna()
    assert ar.stati() == {nome: "letto"} and arrivate == [0, 1, 2] and ar.trova("parola0 parola1 parola2") == [nome]


def test_le_parole_scritte_restano_accanto_a_quelle_dell_ocr(ar):
    ar.scrivi("a.pdf", finti.scansione("una", testo_sopra="tulipano"))
    ar.aggiorna()
    assert ar.trova("tulipano ortensia") == ["a.pdf"]


def test_le_pagine_gia_lette_si_cercano_anche_se_il_resto_finisce_in_errore(ar, monkeypatch):
    ar.ocr.mancate = (1,)
    ar.scrivi("a.pdf", finti.scansione("una", "due", testo_sopra="tulipano"))
    ar.aggiorna()
    assert ar.trova("tulipano ortensia") == ["a.pdf"]

    def mai(*_):
        raise lettura.Interrotta("non finisce")
    monkeypatch.setattr(lettura.Lettura, "_chiedi", mai)
    for _ in range(aggiorna.TENTATIVI):
        ar.aggiorna()
    assert ar.stati() == {"a.pdf": "errore"} and ar.trova("tulipano ortensia") == ["a.pdf"]


def test_il_testo_di_prima_esce_se_quello_nuovo_non_si_legge_mai(ar, monkeypatch):
    ar.scrivi("a.txt", "primula")
    ar.aggiorna()
    ar.scrivi("a.txt", "camelia nuova")

    def mai(*_):
        raise lettura.Interrotta("non finisce")
    monkeypatch.setattr(lettura.Lettura, "_chiedi", mai)
    for _ in range(aggiorna.TENTATIVI + 1):
        ar.aggiorna()
    assert ar.stati() == {"a.txt": "errore"} and ar.trova("primula") == []


def test_riprova_non_toglie_il_testo_di_un_file_rimasto_uguale(ar, monkeypatch):
    ar.ocr.mancate = (0,)
    ar.scrivi("a.pdf", finti.scansione("una", testo_sopra="tulipano"))
    for _ in range(aggiorna.TENTATIVI):
        ar.aggiorna()
    assert ar.stati() == {"a.pdf": "letto_in_parte"}

    def mai(*_):
        raise lettura.Interrotta("non finisce")
    monkeypatch.setattr(lettura.Lettura, "_chiedi", mai)
    ar.aggiorna(riprova=True)
    for _ in range(aggiorna.TENTATIVI):
        ar.aggiorna()
    assert ar.stati() == {"a.pdf": "errore"} and ar.trova("tulipano") == ["a.pdf"]


def test_il_segno_di_contenuto_cambiato_dura_quanto_il_testo_vecchio(ar, monkeypatch):
    ar.scrivi("a.txt", "primula")
    ar.aggiorna()
    ar.scrivi("a.txt", "camelia nuova")
    vera, aperti = aggiorna.Giro._apri_file, []

    def mai(*_):
        raise lettura.Interrotta("non finisce")

    def apri(self, r):
        aperti.append(1)
        if len(aperti) == 2:  # un tentativo si ferma prima ancora di sapere che cosa c'è nel file
            raise lettori.DaRiprovare("disco occupato")
        return vera(self, r)
    with monkeypatch.context() as m:
        m.setattr(aggiorna.Giro, "_apri_file", apri)
        m.setattr(lettura.Lettura, "_chiedi", mai)
        for _ in range(aggiorna.TENTATIVI):
            ar.aggiorna()
        assert ar.trova("primula") == ["a.txt"] and pagine_da_parte(ar) != {"{}"}
        ar.aggiorna()
    assert ar.stati() == {"a.txt": "errore"} and ar.trova("primula") == [] and pagine_da_parte(ar) == {"{}"}
    ar.aggiorna(riprova=True)
    assert ar.trova("camelia") == ["a.txt"] and pagine_da_parte(ar) == {"{}"}


@pytest.mark.parametrize("nome", ["a.pdf", "a.tif"])
def test_le_pagine_si_mettono_al_sicuro_mentre_il_documento_va_avanti(ar, monkeypatch, nome):
    """Quello che vede un altro programma è quello che resta se il computer si spegne."""
    pagine_disegnate(ar, monkeypatch)
    monkeypatch.setattr(aggiorna, "PAGINE_A_VOLTA", 2)
    ar.scrivi(nome, finti.scansione(*"abcde") if nome == "a.pdf" else tiff(100, 101, 102, 103, 104))
    vera, viste = lettura.Lettura._chiedi, []

    def chiedi(self, cosa, *x):
        if cosa in ("disegna", "immagine"):
            c = indice.apri_lettura(ar.indice)
            dettagli, tentativi = c.execute("select dettagli, tentativi from voce").fetchone()
            c.close()
            viste.append((len(json.loads(dettagli).get(aggiorna.PAGINE, {})), tentativi))
        return vera(self, cosa, *x)
    monkeypatch.setattr(lettura.Lettura, "_chiedi", chiedi)
    ar.aggiorna()
    assert viste[:5] == [(0, 1), (0, 1), (2, 0), (2, 0), (4, 0)] and ar.stati() == {nome: "letto"}


@pytest.mark.parametrize("avanza", [True, False])
def test_fermare_il_giro_conta_come_tentativo_solo_se_non_si_e_letto_niente(ar, monkeypatch, avanza):
    arrivate = pagine_disegnate(ar, monkeypatch)
    ar.scrivi("a.pdf", finti.scansione(*"abcdef"))
    vera, giro = lettura.Lettura._chiedi, []

    def chiedi(self, cosa, *x):
        if cosa == "disegna" and x[-1] == (len(giro) if avanza else 0):
            raise KeyboardInterrupt
        return vera(self, cosa, *x)
    with monkeypatch.context() as m:
        m.setattr(lettura.Lettura, "_chiedi", chiedi)
        for _ in range(aggiorna.TENTATIVI + 2):
            giro.append(1)
            with contextlib.suppress(KeyboardInterrupt):
                ar.aggiorna()
    assert ar.stati() == {"a.pdf": "da_ocr" if avanza else "errore"}
    assert arrivate == ([0, 1, 2, 3, 4] if avanza else [])


def test_il_testo_di_prima_esce_anche_se_a_fermarsi_e_sempre_il_giro(ar, monkeypatch):
    ar.scrivi("a.txt", "primula")
    ar.aggiorna()
    ar.scrivi("a.txt", "camelia nuova")

    def ferma(*_):
        raise KeyboardInterrupt
    monkeypatch.setattr(lettura.Lettura, "_chiedi", ferma)
    for _ in range(aggiorna.TENTATIVI + 1):
        with contextlib.suppress(KeyboardInterrupt):
            ar.aggiorna()
    assert ar.stati() == {"a.txt": "errore"} and ar.trova("primula") == []


@pytest.mark.parametrize("nome", ["a.pdf", "a.tif"])
def test_riprova_tiene_le_pagine_di_prima_se_l_ocr_si_blocca(ar, monkeypatch, nome):
    pagine_disegnate(ar, monkeypatch)
    ar.scrivi(nome, finti.scansione("a", "b", "c") if nome == "a.pdf" else tiff(100, 101, 102))
    vera, blocca = lettura.Lettura._chiedi, [2]

    def chiedi(self, cosa, *x):
        if cosa in ("disegna", "immagine") and x[-1] >= blocca[0]:
            raise lettura.Interrotta("non finisce")
        return vera(self, cosa, *x)
    monkeypatch.setattr(lettura.Lettura, "_chiedi", chiedi)
    for _ in range(aggiorna.TENTATIVI):
        ar.aggiorna()
    assert ar.stati() == {nome: "letto_in_parte"}
    blocca[0] = 0
    ar.aggiorna(riprova=True)
    for _ in range(aggiorna.TENTATIVI):
        assert ar.trova("parola0 parola1") == [nome]
        ar.aggiorna()
    assert ar.trova("parola0 parola1") == [nome] and ar.stati()[nome] in ("errore", "letto_in_parte")
    blocca[0] = 9
    ar.aggiorna(riprova=True)
    assert ar.trova("parola0 parola1 parola2") == [nome] and ar.stati() == {nome: "letto"}


def test_riprova_trova_almeno_le_parole_scritte_di_un_file_che_era_in_errore(ar, monkeypatch):
    ar.scrivi("a.pdf", finti.scansione("una", testo_sopra="tulipano"))

    def rovinato(*_):
        raise lettori.ErroreLettura("rovinato")
    with monkeypatch.context() as m:
        m.setattr(lettura.Lettura, "_chiedi", rovinato)
        ar.aggiorna()
    assert ar.stati() == {"a.pdf": "errore"}
    ar.ocr.mancate = (0,)
    ar.aggiorna(riprova=True)
    assert ar.stati() == {"a.pdf": "da_ocr"} and ar.trova("tulipano") == ["a.pdf"]


def test_una_scansione_cambiata_non_tiene_le_pagine_di_prima(ar, monkeypatch):
    pagine_disegnate(ar, monkeypatch)
    ar.scrivi("a.tif", tiff(100, 101))
    ar.aggiorna()
    assert ar.trova("parola1") == ["a.tif"]
    ar.scrivi("a.tif", tiff(100, 101, 102))

    def mai(*_):
        raise lettura.Interrotta("non finisce")
    monkeypatch.setattr(lettura.Lettura, "_chiedi", mai)
    ar.aggiorna()
    assert ar.trova("parola1") == []


def test_un_guasto_del_sistema_a_meta_dell_ocr_tiene_le_pagine_lette(ar, monkeypatch):
    arrivate = pagine_disegnate(ar, monkeypatch)
    ar.scrivi("a.pdf", finti.scansione("a", "b", "c"))
    vera = lettura.Lettura._chiedi

    def chiedi(self, cosa, *x):
        if cosa == "disegna" and x[-1] == 2:
            raise OSError(35, "troppi processi")
        return vera(self, cosa, *x)
    with monkeypatch.context() as m:
        m.setattr(lettura.Lettura, "_chiedi", chiedi)
        ar.aggiorna()
    assert ar.stati() == {"a.pdf": "da_ocr"}
    ar.aggiorna()
    assert ar.stati() == {"a.pdf": "letto"} and arrivate == [0, 1, 2]


def test_la_memoria_che_manca_a_ogni_giro_non_e_un_errore_se_si_va_avanti(ar, monkeypatch):
    arrivate = pagine_disegnate(ar, monkeypatch)
    ar.scrivi("a.pdf", finti.scansione(*"abcdef"))
    vera, giro = lettura.Lettura._chiedi, []

    def chiedi(self, cosa, *x):
        if cosa == "disegna" and x[-1] == len(giro):
            raise MemoryError
        return vera(self, cosa, *x)
    monkeypatch.setattr(lettura.Lettura, "_chiedi", chiedi)
    for _ in range(6):
        giro.append(1)
        ar.aggiorna()
    assert ar.stati() == {"a.pdf": "letto"} and arrivate == [0, 1, 2, 3, 4, 5]


def test_un_documento_in_uso_a_meta_dell_ocr_tiene_le_pagine_lette(ar, monkeypatch):
    arrivate = pagine_disegnate(ar, monkeypatch)
    ar.scrivi("a.pdf", finti.scansione("a", "b", "c"))
    vera = lettura.Lettura._chiedi

    def chiedi(self, cosa, *x):
        if cosa == "disegna" and x[-1] == 2:
            raise MemoryError
        return vera(self, cosa, *x)

    def in_uso(*_):
        raise PermissionError(13, "in uso")
    with monkeypatch.context() as m:
        m.setattr(lettura.Lettura, "_chiedi", chiedi)
        ar.aggiorna()
    with monkeypatch.context() as m:
        m.setattr(aggiorna.Giro, "_apri_file", in_uso)
        ar.aggiorna()
    assert ar.stati() == {"a.pdf": "da_ocr"} and motivi(ar, "da_ocr") == {"a.pdf": "in uso"}
    ar.aggiorna()
    assert ar.stati() == {"a.pdf": "letto"} and arrivate == [0, 1, 2]


def test_un_tiff_senza_nemmeno_una_pagina_leggibile_e_un_errore(ar):
    ar.scrivi("a.tif", b"rovinato")
    ar.aggiorna()
    assert ar.stati() == {"a.tif": "errore"}


def test_vero_se_la_lettura_non_parte_il_giro_lo_dice_e_nessun_file_ne_ha_colpa(ar, monkeypatch, tmp_path):
    ar.scrivi("a.txt", "primula")
    with monkeypatch.context() as m:
        dentro_la_lettura(m, tmp_path / "guasti", "os._exit(9)\n")
        for _ in range(aggiorna.TENTATIVI + 1):
            stato = ar.aggiorna()
            assert stato["esito"] == aggiorna.CON_ERRORI and "non parte" in stato["errori"][0]
    assert ar.stati() == {"a.txt": "da_leggere"}
    ar.aggiorna()
    assert ar.stati() == {"a.txt": "letto"}


def test_un_documento_pieno_di_accenti_ammucchiati_non_ferma_l_indice(ar):
    ar.scrivi("a.txt", "primula e" + "\u0301\u0323" * 400_000 + " camelia")
    prima = time.monotonic()
    ar.aggiorna()
    assert ar.trova("primula camelia") == ["a.txt"] and time.monotonic() - prima < 30


# --- file strani ---

def test_una_data_che_il_sistema_rifiuta_si_calcola(monkeypatch):
    class Rifiuta(dt.datetime):
        @classmethod
        def fromtimestamp(cls, *_):
            raise OSError
    monkeypatch.setattr(aggiorna.dt, "datetime", Rifiuta)
    assert aggiorna._data(-86400) == "1969-12-31T00:00" and aggiorna._data(1e300) == ""


def test_un_nome_non_valido_si_segnala_e_gli_altri_entrano(ar, monkeypatch):
    ar.scrivi("a.txt", "primula")
    vero = aggiorna.esplora

    def esplora(*argomenti):
        for rif, s in vero(*argomenti):
            yield "strano\ud800.txt", s
            yield rif, s
    monkeypatch.setattr(aggiorna, "esplora", esplora)
    stato = ar.aggiorna()
    assert stato["esito"] == "riuscito" and "strano?.txt" in stato["avvisi"][0] and ar.stati() == {"a.txt": "letto"}


def test_una_giunzione_di_windows_vale_come_un_collegamento():
    def voce(**campi):
        return types.SimpleNamespace(is_symlink=lambda: False, stat=lambda follow_symlinks: types.SimpleNamespace(**campi))
    assert aggiorna._collegamento(voce(st_reparse_tag=0xA0000003))
    assert not aggiorna._collegamento(voce(st_reparse_tag=0x9000001A)) and not aggiorna._collegamento(voce())  # OneDrive no


def test_un_segnaposto_di_icloud_e_il_file_che_rappresenta(ar):
    ar.scrivi("a.txt", "primula")
    ar.aggiorna()
    (ar.documenti / "a.txt").rename(ar.base / "a.txt")
    ar.scrivi(".a.txt.icloud", "segnaposto")
    ar.scrivi(".b.txt.icloud", "segnaposto")
    ar.aggiorna()
    ar.aggiorna()
    assert ar.stati() == {"a.txt": "letto", "b.txt": "solo_online"} and ar.trova("primula") == ["a.txt"]
    assert not any("avviso" in r for r in indice.cerca(ar.indice, "txt")["risultati"])
    (ar.documenti / ".b.txt.icloud").unlink()
    ar.scrivi("b.txt", "genziana")
    ar.aggiorna()
    assert ar.stati()["b.txt"] == "letto"


def test_lo_stato_si_scrive_anche_se_qualcuno_lo_sta_leggendo(ar, monkeypatch):
    vero, volte = os.replace, []

    def occupato(da, a):
        volte.append(1)
        if len(volte) < 3:
            raise PermissionError
        vero(da, a)
    monkeypatch.setattr(aggiorna.os, "replace", occupato)
    assert ar.aggiorna()["esito"] == "riuscito" and aggiorna.leggi_stato(ar.indice)["esito"] == "riuscito"


def test_da_capo_ripara_un_indice_rovinato(ar):
    ar.scrivi("a.txt", "primula")
    ar.aggiorna()
    (ar.indice / indice.NOME).write_bytes(b"non sono un database" * 500)
    stato = ar.aggiorna()
    assert stato["esito"] == "con errori" and "--da-capo" in stato["errori"][0]
    with pytest.raises(indice.ErroreIndice, match="--da-capo"):
        indice.cerca(ar.indice, "primula")
    assert ar.aggiorna(da_capo=True)["esito"] == "riuscito" and ar.trova("primula") == ["a.txt"]


# --- un giro alla volta, e lo stato ---

ALTRO_PROCESSO = """
import sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from motore.archivio import aggiorna
with aggiorna.Blocco(Path(sys.argv[2])):
    print("preso", flush=True)
    time.sleep(60)
"""


def test_un_altro_processo_tiene_il_blocco_finche_vive(ar):
    ar.scrivi("a.txt", "primula")
    ar.aggiorna()
    plugin = str(aggiorna.Path(aggiorna.__file__).resolve().parents[2])
    altro = subprocess.Popen([sys.executable, "-c", ALTRO_PROCESSO, plugin, str(ar.indice)], stdout=subprocess.PIPE, text=True,
                             encoding="utf-8")
    try:
        assert altro.stdout.readline().strip() == "preso"
        prima = (ar.indice / aggiorna.STATO).read_bytes()
        with pytest.raises(aggiorna.GiaInCorso):
            ar.aggiorna()
        assert (ar.indice / aggiorna.STATO).read_bytes() == prima and aggiorna.in_corso(ar.indice)
        assert ar.trova("primula") == ["a.txt"]  # intanto si cerca
    finally:
        altro.kill()
        altro.wait()
        altro.stdout.close()
    assert not aggiorna.in_corso(ar.indice) and ar.aggiorna()["esito"] == "riuscito"


def test_un_giro_morto_a_meta_si_legge_come_interrotto(ar):
    assert aggiorna.leggi_stato(ar.indice) == {}
    ar.indice.mkdir(parents=True)
    (ar.indice / aggiorna.STATO).write_text(json.dumps({"esito": "in corso", "ultima_riuscita": "ieri"}), encoding="utf-8")
    stato = aggiorna.leggi_stato(ar.indice)
    assert stato["esito"] == "interrotto" and stato["errori"] and stato["ultima_riuscita"] == "ieri"
    with aggiorna.Blocco(ar.indice):
        assert aggiorna.leggi_stato(ar.indice)["esito"] == "in corso"


def test_un_errore_imprevisto_si_legge_nello_stato(ar, monkeypatch):
    def guasto(self):
        raise RuntimeError("dettaglio che non deve uscire")
    monkeypatch.setattr(aggiorna.Giro, "tutto", guasto)
    ar.aggiorna()
    stato = aggiorna.leggi_stato(ar.indice)
    assert stato["esito"] == "con errori" and stato["errori"] == ["errore inatteso: RuntimeError"]


# --- calendari ---

@pytest.fixture
def con_calendario(ar):
    ar.configura(calendari=["Visite"])
    ar.cassaforte[VOCE] = INDIRIZZO
    return ar


def test_gli_eventi_entrano_cambiano_e_si_cancellano(con_calendario):
    ar = con_calendario
    ar.ics[INDIRIZZO] = finti.calendario(finti.evento("a", "Visita attico", DOMANI, None, "LOCATION:Sala Glicini"),
                                         finti.evento("b", "Rogito", DOMANI))
    assert ar.aggiorna()["fatti"]["eventi"] == 2
    r = indice.cerca(ar.indice, "glicini")["risultati"][0]
    assert (r["calendario"], r["luogo"], r["data"]) == ("Visite", "Sala Glicini", DOMANI.strftime("%Y-%m-%dT%H:%M"))
    assert ar.aggiorna()["fatti"]["eventi"] == 0
    ar.ics[INDIRIZZO] = finti.calendario(finti.evento("a", "Visita mansarda", DOMANI))
    fatti = ar.aggiorna()["fatti"]
    assert (fatti["eventi"], fatti["tolti"]) == (1, 1)
    assert ar.trova("visita") == ["Visita mansarda"] and ar.trova("rogito") == [] and ar.trova("glicini") == []


def test_un_evento_uscito_dalla_finestra_pubblicata_resta(con_calendario):
    ar = con_calendario
    vecchio = finti.evento("a", "Sopralluogo antico", DOMANI - dt.timedelta(days=700))
    ar.ics[INDIRIZZO] = finti.calendario(vecchio, finti.evento("b", "Recente", DOMANI))
    ar.aggiorna()
    ar.ics[INDIRIZZO] = finti.calendario(finti.evento("b", "Recente", DOMANI))
    ar.aggiorna()
    assert ar.trova("antico") == ["Sopralluogo antico"]


def test_una_visita_futura_annullata_sparisce_anche_se_e_la_prima(con_calendario):
    ar = con_calendario
    ar.ics[INDIRIZZO] = finti.calendario(finti.evento("a", "Annullata", DOMANI), finti.evento("b", "Resta", DOMANI + dt.timedelta(hours=3)))
    ar.aggiorna()
    ar.ics[INDIRIZZO] = finti.calendario(finti.evento("b", "Resta", DOMANI + dt.timedelta(hours=3)))
    ar.aggiorna()
    assert ar.trova("annullata") == [] and ar.trova("resta") == ["Resta"]
    ar.ics[INDIRIZZO] = finti.calendario()  # annullata anche l'ultima: un calendario così piccolo può essere vuoto davvero
    assert ar.aggiorna()["esito"] == "riuscito" and ar.trova("resta") == []


def test_un_guasto_imprevisto_di_un_calendario_non_ferma_i_documenti(con_calendario, monkeypatch):
    ar = con_calendario
    ar.scrivi("a.txt", "primula")
    ar.configura(cartelle=[str(ar.documenti)], calendari=["Visite"])
    ar.ics[INDIRIZZO] = subprocess.TimeoutExpired(["comando", INDIRIZZO], 5)
    stato = ar.aggiorna()
    assert stato["errori"] == ["calendario «Visite»: errore inatteso: TimeoutExpired"] and ar.trova("primula") == ["a.txt"]


def test_un_calendario_che_non_risponde_o_di_colpo_vuoto_non_cancella(con_calendario):
    ar = con_calendario
    ar.ics[INDIRIZZO] = finti.calendario(finti.evento("a", "Rogito", DOMANI),
                                         *(finti.evento(f"b{n}", f"Altro {n}", DOMANI) for n in range(aggiorna.POCHI_EVENTI)))
    ar.aggiorna()
    for risposta in (calendari.ErroreCalendario("il servizio non risponde"), finti.calendario(), "<html>"):
        ar.ics[INDIRIZZO] = risposta
        stato = ar.aggiorna()
        assert stato["esito"] == "con errori" and "calendario «Visite»" in stato["errori"][0]
        assert ar.trova("rogito") == ["Rogito"]
        assert INDIRIZZO not in (ar.indice / aggiorna.STATO).read_text(encoding="utf-8")
    ar.cassaforte.clear()
    assert "manca l'indirizzo segreto" in ar.aggiorna()["errori"][0]


def test_gli_eventi_incomprensibili_si_contano_negli_avvisi(con_calendario):
    ar = con_calendario
    ar.ics[INDIRIZZO] = finti.calendario("BEGIN:VEVENT\r\nUID:x\r\nDTSTART:mai\r\nEND:VEVENT", finti.evento("b", "Buono", DOMANI))
    assert "1 eventi scritti in modo non riconosciuto" in ar.aggiorna()["avvisi"][0] and ar.trova("buono") == ["Buono"]


def test_un_calendario_tolto_dalla_configurazione_esce_e_i_documenti_restano(con_calendario):
    ar = con_calendario
    ar.scrivi("a.txt", "primula")
    ar.ics[INDIRIZZO] = finti.calendario(finti.evento("a", "Rogito", DOMANI))
    ar.configura(cartelle=[str(ar.documenti)], calendari=["Visite"])
    ar.aggiorna()
    ar.configura(cartelle=[str(ar.documenti)])
    ar.aggiorna()
    assert ar.trova("rogito") == [] and ar.trova("primula") == ["a.txt"]


def test_l_indirizzo_segreto_non_finisce_in_nessun_file(con_calendario):
    ar = con_calendario
    ar.ics[INDIRIZZO] = finti.calendario(finti.evento("a", "Rogito", DOMANI))
    ar.aggiorna()
    for file in ar.base.rglob("*"):
        if file.is_file():
            assert INDIRIZZO.encode() not in file.read_bytes()
