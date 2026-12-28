"""La copia di una casella: solo quello che manca, spostamenti, cancellazioni, interruzioni, limiti e guasti del server."""
import contextlib
import sqlite3

import pytest

from motore import agenzia
from motore.archivio import imap, posta
from tests.posta_finta import PASSWORD, ServerImap, messaggio

INFO = "info@example.com"


@pytest.fixture(autouse=True)
def senza_pause(monkeypatch):
    pause = []
    monkeypatch.setattr(posta.time, "sleep", pause.append)
    return pause


def casella(server, indirizzo=INFO, escluse=None, mittenti=()) -> agenzia.Casella:
    return agenzia.Casella(indirizzo, "localhost", server.porta, server.utente, escluse, mittenti)


def giro(base, server, password=PASSWORD, scaduto=lambda: False, su_nuovi=lambda _: None, **opzioni) -> posta.Esito:
    with posta.Copia(base, casella(server, **opzioni)) as copia:
        return copia.aggiorna(password, scaduto, su_nuovi)


def presenti(base, server, **opzioni) -> dict[str, tuple[str, ...]]:
    """{oggetto: cartelle} di quello che c'è nella copia."""
    with posta.Copia(base, casella(server, **opzioni)) as copia:
        return {posta.messaggi.apri(copia.contenuto(i)).oggetto: c for i, (_, c) in copia.presenti().items()}


def file(base) -> list[str]:
    return sorted(f.name for f in base.rglob("*.eml*"))


def test_copia_intera_poi_solo_i_nuovi(server, tmp_path, monkeypatch):
    monkeypatch.setattr(posta, "GRUPPO_MESSAGGI", 1)
    for n in range(5):
        server["INBOX"].metti(messaggio(f"n{n}"))
    server["Pratiche/Città"].metti(messaggio("Atto"))
    e = giro(tmp_path, server)
    assert e.completo and not e.errori and e.scaricati == 6 and presenti(tmp_path, server)["Atto"] == ("Pratiche/Città",)
    assert server.scaricati == [5, 4, 3, 2, 1, 1]  # i più recenti per primi
    server.scaricati.clear()
    server["INBOX"].metti(messaggio("nuovo"))
    assert giro(tmp_path, server).scaricati == 1 and server.scaricati == [6]
    assert server.scritture == [] and server.letti == set()


def test_un_messaggio_spostato_non_si_riscarica(server, tmp_path):
    uid = server["INBOX"].metti(messaggio("Atto"))
    giro(tmp_path, server)
    server.scaricati.clear()
    server["Archivio"].metti(server["INBOX"].messaggi.pop(uid))
    e = giro(tmp_path, server)
    assert (e.riconosciuti, e.scaricati, server.scaricati) == (1, 0, []) and presenti(tmp_path, server) == {"Atto": ("Archivio",)}


def test_cancellato_dal_server_esce_dalla_copia_con_il_suo_file(server, tmp_path):
    uid = server["INBOX"].metti(messaggio("Via"))
    server["INBOX"].metti(messaggio("Resta"))
    giro(tmp_path, server)
    del server["INBOX"].messaggi[uid]
    assert giro(tmp_path, server).tolti == 0 and len(file(tmp_path)) == 2  # poteva essere spostato proprio mentre si leggeva
    assert giro(tmp_path, server).tolti == 1 and set(presenti(tmp_path, server)) == {"Resta"} and len(file(tmp_path)) == 1


def test_lo_stesso_messaggio_in_due_cartelle_e_un_file_solo(server, tmp_path):
    server["INBOX"].metti(messaggio("Doppio"))
    server["Importanti"].metti(messaggio("Doppio"))
    server["INBOX"].metti(messaggio("Doppio"))
    giro(tmp_path, server)
    assert presenti(tmp_path, server) == {"Doppio": ("INBOX", "Importanti")} and len(file(tmp_path)) == 1


def test_stessa_dimensione_ma_messaggi_diversi_restano_due(server, tmp_path):
    server["INBOX"].metti(messaggio("aaa", numero="1"))
    giro(tmp_path, server)
    server["INBOX"].metti(messaggio("bbb", numero="2"))
    assert giro(tmp_path, server).scaricati == 1 and set(presenti(tmp_path, server)) == {"aaa", "bbb"}


def test_uidvalidity_nuova_riconosce_tutto(server, tmp_path):
    for n in range(4):
        server["INBOX"].metti(messaggio(f"n{n}"))
    giro(tmp_path, server)
    server["INBOX"].rinumera()
    server.scaricati.clear()
    e = giro(tmp_path, server)
    assert e.completo and e.riconosciuti == 4 and server.scaricati == [] and len(presenti(tmp_path, server)) == 4


def test_uidvalidity_nuova_con_lo_stesso_numero_e_un_altro_messaggio(server, tmp_path):
    server["INBOX"].metti(messaggio("Vecchio"))
    giro(tmp_path, server)
    server["INBOX"].validita, server["INBOX"].messaggi = 2, {1: messaggio("Tutto diverso")}
    giro(tmp_path, server)
    giro(tmp_path, server)
    assert set(presenti(tmp_path, server)) == {"Tutto diverso"} and len(file(tmp_path)) == 1


def test_i_recenti_prima_anche_in_una_cartella_grande(server, tmp_path, monkeypatch):
    monkeypatch.setattr(posta.imap, "PASSO_UID", 2)
    monkeypatch.setattr(posta, "GRUPPO_MESSAGGI", 1)
    for n in range(5):
        server["INBOX"].metti(messaggio(f"n{n}"))
    giro(tmp_path, server)
    assert server.scaricati == [5, 4, 3, 2, 1]


def test_rinumerata_a_meta_del_giro_si_dice_e_si_recupera(server, tmp_path):
    server["INBOX"].metti(messaggio("Uno"))
    volte = []

    def rinumera():
        if not volte:
            volte.append(1)
            server["INBOX"].rinumera()
    server.dopo_elenco = rinumera
    e = giro(tmp_path, server)
    assert not e.completo and "rinumerata" in e.errori[0]
    assert giro(tmp_path, server).completo and set(presenti(tmp_path, server)) == {"Uno"}


# --- interruzioni ---

def test_una_caduta_riprende_da_dove_era(server, tmp_path, senza_pause):
    for n in range(4):
        server["INBOX"].metti(messaggio(f"n{n}"))
    server.cade_su = {2: 1}
    e = giro(tmp_path, server)
    assert e.completo and not e.errori and len(presenti(tmp_path, server)) == 4 and senza_pause == [posta.PAUSA]


def test_un_messaggio_che_fa_cadere_sempre_non_blocca_gli_altri(server, tmp_path):
    for n in range(4):
        server["INBOX"].metti(messaggio(f"n{n}"))
    server.cade_su = {2: 99}
    primo = giro(tmp_path, server)
    assert len(presenti(tmp_path, server)) == 3 and "non è arrivato" in primo.avvisi[0]
    esiti = [giro(tmp_path, server) for _ in range(2)]
    assert len(presenti(tmp_path, server)) == 4 and esiti[-1].completo
    with posta.Copia(tmp_path, casella(server)) as copia:
        stati = [r["stato"] for r, _ in copia.presenti().values()]
        assert sorted(stati) == [posta.COPIATO] * 3 + [posta.NON_CONSEGNATO]
        copia.dimentica_tentativi()
    server.cade_su = {}
    assert giro(tmp_path, server).scaricati == 1 and len(file(tmp_path)) == 4
    with posta.Copia(tmp_path, casella(server)) as copia:
        assert {r["stato"] for r, _ in copia.presenti().values()} == {posta.COPIATO}


def test_un_guasto_passeggero_non_costa_nessun_messaggio(server, tmp_path):
    """Limiti di traffico e guasti generali non sono colpa di un messaggio: finito il guasto arriva tutto, da solo."""
    for n in range(3):
        server["INBOX"].metti(messaggio(f"n{n}"))
    server.limite_subito = True
    for _ in range(posta.TENTATIVI + 1):
        assert "limitato" in giro(tmp_path, server).errori[0]
    server.limite_subito = False
    server.no_messaggi = {1, 2, 3}
    for _ in range(posta.TENTATIVI - 1):
        giro(tmp_path, server)
    server.no_messaggi = set()
    assert giro(tmp_path, server).scaricati == 3
    server["INBOX"].metti(messaggio("n3"))
    server.cade_su = {4: 99}
    for _ in range(posta.TENTATIVI - 1):
        giro(tmp_path, server)
    server.cade_su = {}
    giro(tmp_path, server)
    with posta.Copia(tmp_path, casella(server)) as copia:
        assert [r["stato"] for r, _ in copia.presenti().values()] == [posta.COPIATO] * 4


def test_piu_cadute_nello_stesso_giro_contano_una_volta(server, tmp_path):
    for n in range(4):
        server["INBOX"].metti(messaggio(f"n{n}"))
    server.muti, server.cade_su = {1}, {2: 1, 3: 1, 4: 1}
    giro(tmp_path, server)
    server.muti = set()
    giro(tmp_path, server)
    with posta.Copia(tmp_path, casella(server)) as copia:
        assert [r["stato"] for r, _ in copia.presenti().values()] == [posta.COPIATO] * 4


def test_un_messaggio_non_consegnato_si_richiede_da_solo_dopo_qualche_giorno(server, tmp_path):
    server["INBOX"].metti(messaggio("Arriva poi"))
    server.no_messaggi = {1}
    esiti = [giro(tmp_path, server) for _ in range(posta.TENTATIVI)]
    assert "non lo consegna" in esiti[-1].avvisi[0]
    server.no_messaggi = set()
    assert giro(tmp_path, server).scaricati == 0  # non a ogni giro
    with posta.Copia(tmp_path, casella(server)) as copia, copia.c:
        copia.c.execute("update messaggio set provato='2000-01-01'")
    assert giro(tmp_path, server).scaricati == 1 and len(file(tmp_path)) == 1
    with posta.Copia(tmp_path, casella(server)) as copia:
        assert [r["stato"] for r, _ in copia.presenti().values()] == [posta.COPIATO]


def test_una_cartella_rifiutata_mentre_si_richiede_non_ferma_le_altre(server, tmp_path, monkeypatch):
    for nome, oggetto in (("INBOX", "Uno"), ("Archivio", "Due"), ("INBOX", "Tre")):
        server[nome].metti(messaggio(oggetto))
    server.no_messaggi = {1, 2}
    for _ in range(posta.TENTATIVI):
        giro(tmp_path, server)
    server.no_messaggi = set()
    with posta.Copia(tmp_path, casella(server)) as copia, copia.c:
        for cartella, uid, giorno in (("INBOX", 1, 1), ("Archivio", 1, 2), ("INBOX", 2, 3)):
            copia.c.execute("update messaggio set provato=? where impronta=(select impronta from posto where cartella=? and uid=?)",
                            (f"2000-01-0{giorno}", cartella, uid))
    vera, aperte = imap.Casella.apri, []

    def apri(self, cartella):
        aperte.append(cartella.nome)
        if cartella.nome == "Archivio" and aperte.count("Archivio") == 2:
            server.no_cartelle = {"Archivio": "no"}
        return vera(self, cartella)
    monkeypatch.setattr(imap.Casella, "apri", apri)
    giro(tmp_path, server)
    assert set(presenti(tmp_path, server)) >= {"Uno", "Tre"} and aperte[-3:] == ["INBOX", "Archivio", "INBOX"]


def test_anche_la_sola_testata_puo_far_cadere(server, tmp_path):
    server["INBOX"].metti(messaggio("Cattivo"))
    server["INBOX"].metti(messaggio("Buono"))
    server.cade_su, server.cade_testata = {1: 99}, {1}
    esiti = [giro(tmp_path, server) for _ in range(posta.TENTATIVI)]
    assert esiti[-1].completo and set(presenti(tmp_path, server)) == {"Buono", "(senza oggetto)"}


def test_testata_uguale_ma_testo_diverso_si_scarica(server, tmp_path):
    """Gli avvisi automatici senza Message-ID possono avere la stessa testata e la stessa lunghezza."""
    avviso = lambda testo: b"Subject: Avviso\r\nFrom: x@example.net\r\n\r\n" + testo  # noqa: E731
    server["INBOX"].metti(avviso(b"canone 500"))
    giro(tmp_path, server)
    server["INBOX"].metti(avviso(b"canone 900"))
    assert giro(tmp_path, server).scaricati == 1 and len(file(tmp_path)) == 2


def test_due_gia_copiati_che_si_somigliano_non_si_confondono(server, tmp_path):
    uguale = messaggio("Avviso", "canone 500")
    server["INBOX"].metti(uguale)
    server["INBOX"].metti(uguale.replace(b"500", b"900"))
    giro(tmp_path, server)
    server["Archivio"].metti(server["INBOX"].messaggi.pop(1))
    e = giro(tmp_path, server)
    assert e.riconosciuti == 0 and {c for c in presenti_impronte(tmp_path, server).values()} == {("INBOX",), ("Archivio",)}


def presenti_impronte(base, server) -> dict:
    with posta.Copia(base, casella(server)) as copia:
        return {i: c for i, (_, c) in copia.presenti().items()}


def test_una_cartella_svuotata_o_uno_spostamento_a_meta_aspettano_un_giro(server, tmp_path):
    for n in range(20):
        server["INBOX"].metti(messaggio(f"n{n}"))
    server["Inviati"].metti(messaggio("Altro"))
    giro(tmp_path, server)
    tutti, server["INBOX"].messaggi = server["INBOX"].messaggi, {}
    assert giro(tmp_path, server).tolti == 0 and len(file(tmp_path)) == 21
    server["INBOX"].messaggi = tutti
    server.scaricati.clear()
    assert giro(tmp_path, server).riconosciuti == 20 and server.scaricati == []


def test_un_disco_che_non_lascia_scrivere_non_ferma_la_casella(server, tmp_path, monkeypatch):
    server["INBOX"].metti(messaggio("Bloccato", "virus finto"))
    server["INBOX"].metti(messaggio("Buono"))
    vero = posta.os.replace

    def blocca(da, a):
        with open(da, "rb") as f:
            if b"virus finto" in f.read():
                raise PermissionError(13, "negato")
        vero(da, a)
    monkeypatch.setattr(posta.os, "replace", blocca)
    e = giro(tmp_path, server)
    assert e.completo and any("antivirus" in a for a in e.avvisi) and set(presenti(tmp_path, server)) == {"Buono"}
    monkeypatch.setattr(posta.os, "replace", vero)
    assert giro(tmp_path, server).scaricati == 1

    def pieno(*_):
        raise OSError(posta.errno.ENOSPC, "pieno")
    server["INBOX"].metti(messaggio("Nuovo"))
    monkeypatch.setattr(posta.os, "replace", pieno)
    assert "disco è pieno" in giro(tmp_path, server).errori[0]


def test_un_server_che_cade_sempre_si_lascia_dopo_poche_prove(server, tmp_path, monkeypatch, senza_pause):
    prove = []

    def cade(*_):
        prove.append(1)
        raise imap.Caduta("caduta")
    monkeypatch.setattr(posta.imap, "Casella", cade)
    e = giro(tmp_path, server)
    assert len(prove) == posta.CADUTE and "prossimo aggiornamento" in e.errori[0] and senza_pause == [3, 6]


def test_il_tempo_finito_non_perde_quello_scaricato_e_non_cancella(server, tmp_path, monkeypatch):
    monkeypatch.setattr(posta, "GRUPPO_MESSAGGI", 1)
    vecchio = server["INBOX"].metti(messaggio("vecchio"))
    giro(tmp_path, server)
    del server["INBOX"].messaggi[vecchio]
    for n in range(4):
        server["INBOX"].metti(messaggio(f"n{n}"))
    arrivati = []
    e = giro(tmp_path, server, scaduto=lambda: len(arrivati) >= 2, su_nuovi=arrivati.extend)
    assert e.fermato and not e.completo and not e.errori and len(presenti(tmp_path, server)) == 2 and len(file(tmp_path)) == 3
    assert giro(tmp_path, server).scaricati == 2 and len(file(tmp_path)) == 5
    assert giro(tmp_path, server).tolti == 1 and len(file(tmp_path)) == 4


# --- accesso e limiti ---

def test_accesso_rifiutato_una_volta_sola(server, tmp_path):
    e = giro(tmp_path, server, "sbagliata")
    assert "rifiutato" in e.errori[0] and server.accessi == 1
    e = giro(tmp_path, server)  # anche con la password giusta: qualcuno deve averla riscritta
    assert "motore.archivio password" in e.errori[0] and server.accessi == 1 and not e.completo
    with posta.Copia(tmp_path, casella(server)) as copia:
        copia.segna_rifiutata("")
    assert giro(tmp_path, server).completo and server.accessi == 2


def test_un_server_che_chiude_invece_di_rifiutare_non_riceve_troppe_password(server, tmp_path):
    server.chiude_in_accesso = True
    for n in range(posta.CHIUSURE + 2):
        e = giro(tmp_path, server, "sbagliata")
        assert e.errori and server.accessi == min(n + 1, posta.CHIUSURE)
    assert "non ci si riprova" in e.errori[0]


def test_una_chiusura_ogni_tanto_non_blocca_la_casella(server, tmp_path):
    server["INBOX"].metti(messaggio())
    server.chiude_in_accesso = True
    for _ in range(posta.CHIUSURE):
        giro(tmp_path, server, "x")
        with posta.Copia(tmp_path, casella(server)) as copia:
            copia.c.execute("delete from meta where chiave='rifiutata'")
            copia.c.commit()
        if _ < posta.CHIUSURE - 1:
            assert giro(tmp_path, server).completo
            with posta.Copia(tmp_path, casella(server)) as copia:
                assert not copia.c.execute("select 1 from meta where chiave='chiusure'").fetchone()


def test_un_altro_fornitore_con_la_stessa_numerazione(server, tmp_path, carte):
    for n in range(posta.POCHI_MESSAGGI + 2):
        server["INBOX"].metti(messaggio(f"v{n}"))
    giro(tmp_path, server)
    with contextlib.closing(ServerImap(carte[0], utente="nuovo")) as altro:
        assert "di colpo vuota" in giro(tmp_path, altro).errori[0] and len(presenti(tmp_path, altro)) == 0
        altro["INBOX"].metti(messaggio("v0"))
        altro["INBOX"].metti(messaggio("nuovo"))
        e = giro(tmp_path, altro)
        assert e.completo and (e.scaricati, e.riconosciuti) == (1, 1) and set(presenti(tmp_path, altro)) == {"v0", "nuovo"}


@pytest.mark.parametrize("guasto", ["cade", "rifiuta"])
def test_una_testata_che_non_arriva_non_ferma_la_casella(server, tmp_path, guasto):
    server["INBOX"].metti(messaggio("uno"))
    giro(tmp_path, server)
    server["INBOX"].metti(messaggio("due"))
    server["Altra"].metti(messaggio("tre"))
    if guasto == "cade":
        server.cade_testata = {2}
    else:
        server.no_testate = True
    e = giro(tmp_path, server)
    assert e.completo and set(presenti(tmp_path, server)) == {"uno", "due", "tre"}


def test_finche_un_messaggio_non_arriva_la_sua_copia_non_si_cancella(server, tmp_path):
    server["INBOX"].metti(messaggio("uno", numero="1"))
    server["INBOX"].metti(messaggio("lungo " * 9))
    giro(tmp_path, server)
    server["INBOX"].rinumera()
    server.muti = {100}
    for _ in range(2):
        giro(tmp_path, server)
        assert len([f for f in file(tmp_path)]) == 2
    server.muti, server.senza_corpo, server.no_testate = set(), {100}, True
    for _ in range(posta.TENTATIVI + 2):  # anche quando resta la voce segnalata
        giro(tmp_path, server)
        with posta.Copia(tmp_path, casella(server)) as copia:
            assert copia.c.execute("select count(*) from messaggio where stato='copiato'").fetchone()[0] == 2


def test_testata_e_corpo_che_fanno_cadere_non_fermano_i_messaggi_nuovi(server, tmp_path):
    uguale = messaggio("Avviso", "canone 500")
    server["INBOX"].metti(uguale)
    giro(tmp_path, server)
    cattivi = {server["INBOX"].metti(uguale.replace(b"500", b"900")) for _ in range(2)}  # grande come uno già copiato
    server["Altra"].metti(messaggio("nuovo"))
    server.cade_testata, server.cade_su = cattivi, dict.fromkeys(cattivi, 999)
    esiti = [giro(tmp_path, server) for _ in range(posta.TENTATIVI)]
    assert "nuovo" in presenti(tmp_path, server) and esiti[-1].completo


def test_quello_che_si_e_capito_da_una_caduta_vale_al_giro_dopo(server, tmp_path, monkeypatch):
    monkeypatch.setattr(posta, "CADUTE", 1)
    monkeypatch.setattr(posta, "CADUTE_UTILI", 1)
    server["INBOX"].metti(messaggio("buono"))
    server.cade_su = {server["INBOX"].metti(messaggio("cattivo")): 999}  # il più recente viaggia per primo
    for _ in range(posta.TENTATIVI + 1):
        giro(tmp_path, server)
    assert "buono" in presenti(tmp_path, server)


def test_un_server_che_cade_a_ogni_messaggio_non_si_martella(server, tmp_path):
    for n in range(60):
        server["INBOX"].metti(messaggio(f"n{n}"))
    server.cade_su = {n: 999 for n in range(1, 61)}
    assert "prossimo aggiornamento" in giro(tmp_path, server).errori[0]
    assert server.accessi <= posta.CADUTE_UTILI + posta.CADUTE


def test_di_un_messaggio_di_cui_non_si_sa_niente_si_tengono_le_copie_possibili(server, tmp_path):
    """Rinumerata la cartella, di uno il server non dà nemmeno la dimensione: la copia che c'è può essere la sua."""
    server["INBOX"].metti(messaggio("uno", numero="1"))
    server["INBOX"].metti(messaggio("due", numero="2"))
    server["INBOX"].metti(messaggio("via", numero="via"))
    giro(tmp_path, server)
    server["INBOX"].rinumera()
    server["INBOX"].messaggi.popitem()
    server.muti = {101}

    def copiati():
        with posta.Copia(tmp_path, casella(server)) as copia:
            return copia.c.execute("select count(*) from messaggio where stato='copiato'").fetchone()[0]
    for _ in range(posta.TENTATIVI + 3):
        giro(tmp_path, server)
        assert copiati() == 3
    altro = server["INBOX"].metti(messaggio("tre", numero="3"))  # gli altri si cancellano come sempre
    giro(tmp_path, server)
    del server["INBOX"].messaggi[altro]
    for _ in range(2):
        giro(tmp_path, server)
    assert copiati() == 3
    server.muti = set()
    with posta.Copia(tmp_path, casella(server)) as copia:
        copia.dimentica_tentativi()
    for _ in range(3):
        e = giro(tmp_path, server)
    assert e.completo and set(presenti(tmp_path, server)) == {"uno", "due"} and copiati() == 2


def test_una_cartella_esclusa_esce_anche_mentre_un_messaggio_non_arriva(server, tmp_path):
    server["Privata"].metti(messaggio("uno"))
    giro(tmp_path, server)
    server["INBOX"].metti(messaggio("muto"))
    server.muti = {1}
    for _ in range(posta.TENTATIVI):
        giro(tmp_path, server, escluse=("Privata",))
    assert "uno" not in presenti(tmp_path, server) and len(file(tmp_path)) == 1


def test_un_disco_che_non_lascia_scrivere_non_fa_perdere_la_copia_di_prima(server, tmp_path, monkeypatch):
    avviso = b"Subject: Avviso\r\nFrom: x@example.net\r\n\r\ncanone"  # senza Message-ID, dopo la rinumerazione si riscarica
    server["INBOX"].metti(avviso)
    server["INBOX"].metti(messaggio("Altro"))
    giro(tmp_path, server)
    server["INBOX"].rinumera()
    vero = posta.os.replace

    def negato(*_):
        raise PermissionError(13, "negato")
    monkeypatch.setattr(posta.os, "replace", negato)
    for _ in range(4):
        giro(tmp_path, server)
        assert len(list(tmp_path.rglob("*.eml"))) == 2
    monkeypatch.setattr(posta.os, "replace", vero)
    assert giro(tmp_path, server).completo and set(presenti(tmp_path, server)) == {"Avviso", "Altro"}


def test_una_casella_svuotata_poco_alla_volta_non_e_un_guasto(server, tmp_path):
    for n in range(20):
        server["INBOX"].metti(messaggio(f"n{n}"))
    giro(tmp_path, server)
    for resta in (5, 0, 0):
        server["INBOX"].messaggi = dict(list(server["INBOX"].messaggi.items())[:resta])
        assert giro(tmp_path, server).completo
    assert not list(tmp_path.rglob("*.eml"))


def test_un_limite_del_servizio_ferma_e_riprende(server, tmp_path, monkeypatch):
    monkeypatch.setattr(posta, "GRUPPO_MESSAGGI", 1)
    for n in range(5):
        server["INBOX"].metti(messaggio(f"n{n}"))
    server.limite_dopo = 2
    e = giro(tmp_path, server)
    assert "limitato" in e.errori[0] and server.accessi == 1 and len(presenti(tmp_path, server)) == 2
    server.limite_dopo = 0
    assert giro(tmp_path, server).scaricati == 3


def test_poco_spazio_sul_disco(server, tmp_path, monkeypatch):
    server["INBOX"].metti(messaggio())
    monkeypatch.setattr(posta, "SPAZIO_MINIMO", 10 ** 18)
    assert "spazio" in giro(tmp_path, server).errori[0] and server.scaricati == []


# --- messaggi difficili ---

def test_un_messaggio_enorme_lascia_solo_la_testata(server, tmp_path, monkeypatch):
    server["INBOX"].metti(messaggio("Enorme", "x" * 4000))
    monkeypatch.setattr(posta.imap, "MASSIMO_MESSAGGIO", 1000)
    assert giro(tmp_path, server).completo and server.scaricati == []
    with posta.Copia(tmp_path, casella(server)) as copia:
        (impronta, (riga, _)), = copia.presenti().items()
        assert riga["stato"] == posta.TROPPO_GRANDE and b"Enorme" in copia.contenuto(impronta) and b"xxxx" not in copia.contenuto(impronta)
    assert giro(tmp_path, server).scaricati == 0


@pytest.mark.parametrize("guasto", ["no", "cade"])
def test_un_messaggio_enorme_senza_testata_si_richiede(server, tmp_path, monkeypatch, guasto):
    server["INBOX"].metti(messaggio("Enorme", "x" * 4000))
    monkeypatch.setattr(posta.imap, "MASSIMO_MESSAGGIO", 1000)
    monkeypatch.setattr(posta, "PAUSA", 0)
    errore = posta.imap.Rifiutata("no") if guasto == "no" else posta.imap.Caduta("caduta")
    with monkeypatch.context() as m:
        def guasta(*_):
            raise errore
        m.setattr(posta.imap.Casella, "testate", guasta)
        for _ in range(posta.TENTATIVI):
            e = giro(tmp_path, server)
    assert any("non lo consegna" in a for a in e.avvisi)
    monkeypatch.setattr(posta, "GIORNI_RIPROVA", 0)
    giro(tmp_path, server)
    with posta.Copia(tmp_path, casella(server)) as copia:
        (impronta, (riga, _)), = copia.presenti().items()
        assert riga["stato"] == posta.TROPPO_GRANDE and b"Enorme" in copia.contenuto(impronta) and riga["mittenti"]


def test_molti_messaggi_persi_non_impediscono_un_giro_completo(server, tmp_path, monkeypatch):
    monkeypatch.setattr(posta, "PAUSA", 0)
    for n in range(20):
        server["INBOX"].metti(messaggio(f"n{n}"))
    server.no_messaggi = set(range(1, 21))
    for _ in range(posta.TENTATIVI):
        giro(tmp_path, server)
    server.no_messaggi = set()

    def giorno_dopo():
        with posta.Copia(tmp_path, casella(server)) as copia, copia.c:
            copia.c.execute("update messaggio set provato=date(provato, '-1 day')")

    def cade(*_):
        raise posta.imap.Caduta("caduta")
    giorno_dopo()
    with monkeypatch.context() as m:
        m.setattr(posta.imap.Casella, "messaggi", cade)
        assert giro(tmp_path, server).completo
    giorno_dopo()
    giro(tmp_path, server)
    assert len(presenti(tmp_path, server)) == 20


def test_i_persi_di_una_cartella_non_bloccano_quelli_delle_altre(server, tmp_path, monkeypatch):
    monkeypatch.setattr(posta, "PAUSA", 0)
    for n in range(8):
        server["Archivio"].metti(messaggio(f"n{n}"))
    server["INBOX"].metti(messaggio("ora arriva"))
    server.no_messaggi = set(range(1, 9))
    for _ in range(posta.TENTATIVI):
        giro(tmp_path, server)
    server.no_messaggi = set()
    vera, quale = posta.imap.Casella.messaggi, []
    monkeypatch.setattr(posta.imap.Casella, "apri", lambda self, c, _v=posta.imap.Casella.apri: (quale.append(c.nome), _v(self, c))[1])

    def cade(self, uid):
        if quale[-1] == "Archivio":
            raise posta.imap.Caduta("caduta")
        return vera(self, uid)
    monkeypatch.setattr(posta.imap.Casella, "messaggi", cade)
    for _ in range(4):
        with posta.Copia(tmp_path, casella(server)) as copia, copia.c:
            copia.c.execute("update messaggio set provato=date(provato, '-1 day')")
        assert giro(tmp_path, server).completo
    with posta.Copia(tmp_path, casella(server)) as copia:
        assert [r["stato"] for r, c in copia.presenti().values() if "INBOX" in c] == [posta.COPIATO]


def test_uno_che_fa_rifiutare_il_gruppo_non_ferma_gli_altri(server, tmp_path):
    for n in range(4):
        server["INBOX"].metti(messaggio(f"n{n}"))
    server.no_messaggi = {2}
    e = giro(tmp_path, server)
    assert len(presenti(tmp_path, server)) == 3 and any("non è arrivato" in a for a in e.avvisi)
    for _ in range(posta.TENTATIVI):
        e = giro(tmp_path, server)
    assert e.completo and not e.avvisi
    with posta.Copia(tmp_path, casella(server)) as copia:
        assert sum(r["stato"] == posta.NON_CONSEGNATO for r, _ in copia.presenti().values()) == 1


def test_uno_in_elenco_che_non_arriva_mai(server, tmp_path):
    server["INBOX"].metti(messaggio("arriva"))
    server.muti = {server["INBOX"].metti(messaggio("muto"))}
    assert "non è arrivato" in giro(tmp_path, server).avvisi[0]
    for _ in range(posta.TENTATIVI):
        e = giro(tmp_path, server)
    assert e.completo and not e.avvisi and len(presenti(tmp_path, server)) == 2


def test_uno_di_cui_manca_solo_il_contenuto_si_segnala(server, tmp_path):
    server["INBOX"].metti(messaggio("arriva"))
    server.senza_corpo = {server["INBOX"].metti(messaggio("vuoto"))}
    e = giro(tmp_path, server)
    assert "non è arrivato" in e.avvisi[0] and set(presenti(tmp_path, server)) == {"arriva"}
    server.senza_corpo = set()
    assert giro(tmp_path, server).scaricati == 1


def test_i_gruppi_stanno_nei_limiti(monkeypatch):
    monkeypatch.setattr(posta, "GRUPPO_MESSAGGI", 2)
    monkeypatch.setattr(posta, "GRUPPO_BYTE", 100)
    schede = {u: imap.Scheda(b, "") for u, b in {1: 10, 2: 10, 3: 10, 4: 95, 5: 500, 6: 10, 7: 10}.items()}
    assert list(posta.Copia._gruppi([1, 2, 3, 4, 5, 6, 7], schede, {6})) == [[1, 2], [3], [4], [5], [6], [7]]


# --- cancellazioni che non lo sono ---

def test_una_cartella_non_letta_non_cancella_niente(server, tmp_path):
    server["INBOX"].metti(messaggio("Uno"))
    server["Atti"].metti(messaggio("Due"))
    giro(tmp_path, server)
    del server["INBOX"].messaggi[1]
    server.no_cartelle = {"Atti": "permesso negato"}
    e = giro(tmp_path, server)
    assert not e.completo and "«Atti» non letta" in e.errori[0] and set(presenti(tmp_path, server)) == {"Due"}
    assert len(file(tmp_path)) == 2  # il file di «Uno» aspetta un giro completo: poteva essersi spostato in «Atti»


def test_casella_di_colpo_vuota(server, tmp_path):
    for n in range(posta.POCHI_MESSAGGI + 1):
        server["INBOX"].metti(messaggio(f"n{n}"))
    giro(tmp_path, server)
    server["INBOX"].messaggi.clear()
    e = giro(tmp_path, server)
    assert "di colpo vuota" in e.errori[0] and len(presenti(tmp_path, server)) == posta.POCHI_MESSAGGI + 1
    server.cartelle.clear()
    assert "nessuna cartella" in giro(tmp_path, server).errori[0] and len(file(tmp_path)) == posta.POCHI_MESSAGGI + 1


def test_una_cartella_cancellata_porta_via_i_suoi_messaggi(server, tmp_path):
    server["INBOX"].metti(messaggio("Uno"))
    server["Vecchia"].metti(messaggio("Due"))
    giro(tmp_path, server)
    del server.cartelle["Vecchia"]
    giro(tmp_path, server)
    assert giro(tmp_path, server).tolti == 1 and set(presenti(tmp_path, server)) == {"Uno"}


def test_un_file_sparito_o_tagliato_si_riscarica(server, tmp_path):
    for n in range(3):
        server["INBOX"].metti(messaggio(f"n{n}"))
    giro(tmp_path, server)
    primo, secondo, _ = sorted(tmp_path.rglob("*.eml"))
    primo.unlink()
    secondo.write_bytes(b"x")
    e = giro(tmp_path, server)
    assert e.scaricati == 2 and len(presenti(tmp_path, server)) == 3 and "2 messaggi non erano più nella copia" in e.avvisi[0]


def test_copia_rovinata_dice_quale_cartella(server, tmp_path):
    giro(tmp_path, server)
    (posta.cartella_casella(tmp_path, INFO) / "copia.sqlite").write_bytes(b"non un database" * 500)
    with pytest.raises(imap.ErrorePosta, match="rovinata"):
        posta.Copia(tmp_path, casella(server))


# --- più caselle, cartelle escluse ---

def test_due_caselle_con_lo_stesso_nome_non_si_mescolano(server, tmp_path):
    server["INBOX"].metti(messaggio("Uno"))
    giro(tmp_path, server)
    server["INBOX"].messaggi.clear()
    server["INBOX"].metti(messaggio("Due"))
    giro(tmp_path, server, indirizzo="info@example.org")
    assert set(presenti(tmp_path, server)) == {"Uno"} and set(presenti(tmp_path, server, indirizzo="info@example.org")) == {"Due"}
    assert posta.copie_presenti(tmp_path) == ["info@example.com", "info@example.org"]


def cartelle(*nomi, separatore="/", **segni):
    return [imap.Cartella(n.encode(), n, tuple(n.split(separatore)), separatore, frozenset({f"\\{segni[n]}"} if n in segni else ()))
            for n in nomi]


@pytest.mark.parametrize("escluse,fuori", [
    (None, {"Spam", "[Gmail]/Cestino", "Strana", "Strana/Sotto"}),
    ((), set()),
    (("clienti",), {"Clienti", "Clienti/Bozze"}),
    (("Clienti/Bozze", "INBOX"), {"Clienti/Bozze", "INBOX"}),
    (("citta",), {"Città"}),
])
def test_cartelle_lasciate_fuori(server, escluse, fuori):
    tutte = cartelle("INBOX", "INBOX/Atti", "Spam", "[Gmail]/Cestino", "Clienti", "Clienti/Bozze", "Strana", "Strana/Sotto", "Città", Strana="junk")
    assert {c.nome for c in posta.dividi(casella(server, escluse=escluse), tutte)[1]} == fuori


def test_cartella_esclusa_scritta_male_si_segnala(server, tmp_path):
    server["Privata"].metti(messaggio("Uno"))
    e = giro(tmp_path, server, escluse=("Privta",))
    assert e.completo and "«Privta»" in e.avvisi[0]
    e = giro(tmp_path, server, escluse=("Privata",))
    assert e.lasciate_fuori == ["Privata"] and e.tolti == 1 and not e.avvisi


def test_il_testo_cancellato_non_resta_nel_database(server, tmp_path):
    with posta.Copia(tmp_path, casella(server)) as copia:
        assert copia.c.execute("pragma secure_delete").fetchone()[0] == 1


def test_la_copia_non_contiene_la_password(server, tmp_path):
    server["INBOX"].metti(messaggio())
    giro(tmp_path, server)
    assert not any(PASSWORD.encode() in f.read_bytes() for f in tmp_path.rglob("*") if f.is_file())


def test_errore_del_database_occupato(server, tmp_path, monkeypatch):
    def occupato(*_, **__):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(posta, "SCHEMA", "errore di proposito")
    with pytest.raises(imap.ErrorePosta, match="riprova"):
        posta.Copia(tmp_path, casella(server))
