"""Il client IMAP: legge e basta, solo in TLS verificato, e dice cosa non va senza ripetere password o risposte del server."""
import contextlib
import imaplib
import socket
import sys
import threading

import pytest

from motore.archivio import imap
from tests.posta_finta import PASSWORD, ServerImap, messaggio, utf7


def entra(server, password=PASSWORD, utente="info@example.com", nome="localhost"):
    return imap.Casella(nome, server.porta, utente, password)


def test_legge_cartelle_elenco_e_messaggi_senza_scrivere_niente(server):
    server["INBOX"].metti(messaggio("Uno"))
    server["Attività/Città «A&B»"].metti(messaggio("Due"))
    with entra(server) as c:
        cartelle = {x.nome: x for x in c.cartelle()}
        assert set(cartelle) == {"INBOX", "Attività/Città «A&B»"}
        dentro = cartelle["Attività/Città «A&B»"]
        assert dentro.livelli == ("Attività", "Città «A&B»") and c.elenco(dentro) == (1, {1})
        assert c.schede([1]) == {1: imap.Scheda(len(server["Attività/Città «A&B»"].messaggi[1]), "2030-01-02T10:00")}
        assert c.testate([1])[1].startswith(b"Subject: Due") and c.messaggi([1])[1] == messaggio("Due")
    assert server.scritture == [] and server.letti == set() and server.comandi[-1] == "LOGOUT"


@pytest.mark.parametrize("nome", ["STORE", "SELECT", "EXPUNGE", "APPEND", "CREATE", "DELETE", "COPY", "CLOSE", "SEARCH"])
def test_un_comando_che_non_e_di_lettura_non_parte(server, nome):
    with entra(server) as c:
        prima = list(server.comandi)
        with pytest.raises(PermissionError):
            c._c._simple_command(nome, "1")
        assert server.comandi == prima


def test_uid_e_fetch_accettano_solo_le_richieste_di_lettura(server):
    server["INBOX"].metti(messaggio())
    with entra(server) as c:
        c.elenco(c.cartelle()[0])
        for sbagliata in (lambda: c._c.uid("STORE", "1", "+FLAGS", "(\\Seen)"), lambda: c._c.uid("MOVE", "1", '"x"'), lambda: c._c._simple_command("UID", "STORE", "1", imap.SOLO_UID),
                          lambda: c._c.uid("FETCH", "1", "(BODY[])"), lambda: c._c.fetch("1", "(RFC822)"),
                          lambda: c._c.select('"INBOX"')):
            with pytest.raises(PermissionError):
                sbagliata()
    assert server.scritture == [] and server.letti == set()


def test_un_divieto_nostro_non_passa_per_una_caduta_di_rete(server):
    with entra(server) as c, pytest.raises(PermissionError):
        c._chiedi(c._c.expunge)


# --- connessione ---

def test_un_certificato_non_verificato_ferma_prima_della_password(server, monkeypatch, carte):
    monkeypatch.setenv("SSL_CERT_FILE", str(carte[1][0]))
    with pytest.raises(imap.ErrorePosta, match="certificato") as preso:
        entra(server)
    assert server.comandi == [] and PASSWORD not in str(preso.value)


def test_un_certificato_per_un_altro_nome_si_rifiuta(carte, monkeypatch):
    monkeypatch.setenv("SSL_CERT_FILE", str(carte[1][0]))
    s = ServerImap(carte[1])
    try:
        with pytest.raises(imap.ErrorePosta, match="certificato"):
            entra(s)
        assert s.comandi == []
    finally:
        s.chiudi()


@pytest.mark.skipif(sys.platform == "win32", reason="su Windows Python usa già le autorità del sistema")
def test_senza_autorita_di_python_valgono_quelle_del_sistema(server, python_senza_autorita):
    with entra(server) as c:
        assert c.cartelle()


def test_un_server_in_chiaro_non_riceve_niente():
    ricevuto = []
    with socket.create_server(("127.0.0.1", 0)) as ascolta:
        def rispondi():
            presa, _ = ascolta.accept()
            with presa:
                presa.settimeout(5)
                ricevuto.append(presa.recv(65536))  # prima di rispondere: chi rifiuta chiude di colpo, e su Windows si perde
                presa.sendall(b"* OK pronto\r\n")
                with contextlib.suppress(ConnectionError):
                    ricevuto.append(presa.recv(65536))
        t = threading.Thread(target=rispondi, daemon=True)
        t.start()
        with pytest.raises(imap.ErrorePosta, match="TLS"):
            imap.Casella("localhost", ascolta.getsockname()[1], "info@example.com", PASSWORD)
        t.join(5)
    assert ricevuto[0] and b"LOGIN" not in b"".join(ricevuto) and PASSWORD.encode() not in b"".join(ricevuto)


def test_tls_vecchio_non_si_accetta():
    assert imap.contesto().minimum_version == imap.ssl.TLSVersion.TLSv1_2
    assert imap.contesto().check_hostname and imap.contesto().verify_mode == imap.ssl.CERT_REQUIRED


def test_server_spento():
    with socket.create_server(("127.0.0.1", 0)) as s:
        porta = s.getsockname()[1]
    with pytest.raises(imap.Caduta, match="non risponde"):
        imap.Casella("localhost", porta, "info@example.com", PASSWORD)


@pytest.mark.parametrize("nome", ["outlook.office365.com", "imap-mail.outlook.com", "OUTLOOK.OFFICE365.COM"])
def test_microsoft_si_ferma_subito_e_dice_oauth(nome):
    with pytest.raises(imap.ErrorePosta, match="OAuth"):
        imap.Casella(nome, 993, "info@example.com", PASSWORD)


# --- accesso ---

def test_accesso_rifiutato_non_ripete_password_ne_risposta(server):
    server.no_accesso = "[AUTHENTICATIONFAILED] no per sbagliata-segreta"
    with pytest.raises(imap.AccessoRifiutato, match="rifiutato") as preso:
        entra(server, "sbagliata-segreta")
    assert "segreta" not in str(preso.value) and preso.value.__suppress_context__


@pytest.mark.parametrize("risposta", ["[UNAVAILABLE] manutenzione", "[LIMIT] troppe connessioni", "Too many simultaneous connections"])
def test_un_no_momentaneo_non_e_colpa_della_password(server, risposta):
    server.no_accesso = risposta
    with pytest.raises(imap.LimiteDelServizio):
        entra(server, "x")


def test_password_con_accenti_virgolette_e_barre(server):
    for password in ('con "virgolette" e \\barre', "perché-no-€"):
        server.password = password
        with entra(server, password) as c:
            assert c.cartelle()
    assert server.comandi.count("AUTHENTICATE") == 1  # LOGIN non porta gli accenti


def test_server_che_vuole_solo_oauth(server):
    server.capacita = "IMAP4rev1 LOGINDISABLED AUTH=XOAUTH2"
    with pytest.raises(imap.ErrorePosta, match="OAuth"):
        entra(server)
    assert server.accessi == 0
    server.capacita = "IMAP4rev1"
    with pytest.raises(imap.ErrorePosta, match="accentate"):
        entra(server, "perché")
    assert server.accessi == 0


# --- risposte strane ---

def test_un_elenco_monco_non_si_prende_per_buono(server):
    for _ in range(3):
        server["INBOX"].metti(messaggio())
    server.elenco_monco = True
    with entra(server) as c, pytest.raises(imap.Rifiutata, match="incompleto"):
        c.elenco(c.cartelle()[0])


def test_un_elenco_lungo_si_chiede_a_pezzi(server, monkeypatch):
    monkeypatch.setattr(imap, "PASSO_ELENCO", 3)
    monkeypatch.setattr(imap, "PASSO_UID", 2)
    for n in range(8):
        server["INBOX"].metti(messaggio(f"n{n}"))
    with entra(server) as c:
        assert c.elenco(c.cartelle()[0])[1] == set(range(1, 9))
        assert set(c.schede(list(range(1, 9)))) == set(range(1, 9))
    assert [x for x in server.comandi if x.startswith("FETCH")] == ["FETCH 1:3 (UID)", "FETCH 4:6 (UID)", "FETCH 7:8 (UID)"]
    assert "UID FETCH 1:2 " + imap.SCHEDA in server.comandi


def test_una_risposta_interrotta_e_una_caduta(server):
    server["INBOX"].metti(messaggio(testo="x" * 5000))
    server.cade_su = {1: 1}
    with entra(server) as c:
        c.elenco(c.cartelle()[0])
        with pytest.raises(imap.Caduta):
            c.messaggi([1])


def test_un_letterale_enorme_non_riempie_la_memoria(server, monkeypatch):
    server["INBOX"].metti(messaggio(testo="x" * 5000))
    monkeypatch.setattr(imap, "MASSIMO_MESSAGGIO", 1000)
    with entra(server) as c:
        c.elenco(c.cartelle()[0])
        with pytest.raises(imap.Caduta):
            c.messaggi([1])


def test_senza_uidvalidity_il_numero_e_sempre_nuovo(server, monkeypatch):
    server.senza_validita = True
    server["INBOX"].metti(messaggio())
    monkeypatch.setattr(imap.time, "time", lambda: 1234.5)
    with entra(server) as c:
        assert c.elenco(c.cartelle()[0]) == (1234, {1})


@pytest.mark.parametrize("nome", ["Attività", "Più & meno", "日本", "a&b-c", "Perizie/Città", "A～B"])
def test_nomi_accentati_andata_e_ritorno(nome):
    assert imap.nome_leggibile(utf7(nome)) == nome


@pytest.mark.parametrize("grezzo", [b"&!!!-", b"&AOA", b"\xff\xfe", b"&2D0-"])
def test_un_nome_che_non_segue_la_regola_resta_leggibile(grezzo):
    assert isinstance(imap.nome_leggibile(grezzo), str) and imap.nome_leggibile(grezzo)


def test_le_forme_di_un_elenco_di_cartelle():
    assert imap._cartella(b'(\\HasNoChildren \\Junk) "." INBOX.Spam').livelli == ("INBOX", "Spam")
    assert imap._cartella(b'(\\Noselect) "/" "Gruppo"') is None
    assert imap._cartella((b'() "/" {9}', b'con "due"')).nome == 'con "due"'
    assert imap._cartella(b'() NIL "Sola"').livelli == ("Sola",)
    assert imap._cartella(b'() "\\\\" "A\\\\B"').livelli == ("A", "B")
    with pytest.raises(imap.ErrorePosta):
        imap._cartella(b"cose strane")


def test_due_cartelle_con_lo_stesso_nome_mostrato_restano_due(server, monkeypatch):
    with entra(server) as c:
        monkeypatch.setattr(c._c, "list", lambda *_: ("OK", [b'() "/" "&AOA-"', '() "/" "à"'.encode()]))
        assert [x.nome for x in c.cartelle()] == ["à", "à (2)"]


def test_un_nome_con_un_a_capo_non_diventa_un_comando(server):
    with entra(server) as c, pytest.raises(imap.Rifiutata):
        c.apri(imap.Cartella(b"x\r\na1 DELETE INBOX", "x", ("x",), "/", frozenset()))
    assert server.scritture == []


def test_insieme_e_risposte():
    assert imap.insieme([7, 1, 3, 2]) == "1:3,7"
    # Gli attributi possono arrivare dopo il letterale.
    assert [(imap._uid(a), b) for a, b in imap._risposte([(b"1 (BODY[] {1}", b"x"), b" UID 5)", b"2 (UID 6)"])] == [(5, b"x"), (6, None)]
    assert issubclass(imap._Protocollo, imaplib.IMAP4_SSL)


def test_l_ora_di_arrivo_e_in_utc():
    assert imap._arrivo(b'INTERNALDATE "02-Jan-2030 10:00:00 +0200"') == "2030-01-02T08:00"
    assert imap._arrivo(b'INTERNALDATE "ieri"') == imap._arrivo(b"") == ""


def test_una_risposta_non_richiesta_si_ignora(server):
    """Il server può mandare di sua iniziativa novità su altri messaggi."""
    with entra(server) as c:
        c._c.uid = lambda *_: ("OK", [b"1 (UID 1 RFC822.SIZE 5)", b"9 (UID 9 RFC822.SIZE 7)"])
        assert set(c.schede([1])) == {1}


def test_una_riga_troppo_lunga_chiude_senza_salutare(server, monkeypatch):
    server["x" * 3000].metti(messaggio())
    saluti = []
    with entra(server) as c:
        monkeypatch.setattr(imaplib, "_MAXLINE", 1000)
        monkeypatch.setattr(c._c, "logout", lambda: saluti.append(1))
        with pytest.raises(imap.Caduta, match="troppo lunga"):
            c.cartelle()
    assert saluti == []


@pytest.mark.parametrize("utente", ["ufficio prova", "ESEMPIO\\prova", 'a"b'])
def test_un_nome_utente_con_spazi_o_barre(server, utente):
    server.utente = utente
    with entra(server, utente=utente) as c:
        assert c.cartelle()
