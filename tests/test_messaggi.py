"""Messaggi e link WhatsApp, chiamati come li chiama Claude, su un Delera finto. Persone e recapiti sono inventati."""
import re
import urllib.parse

import pytest

from motore import delera
from tests import delera_finto
from tests.conftest import usa_agenzia
from tests.delera_finto import LOCATION, PIT, CrmFinto
from tests.test_delera import cli
from tests.test_server import chiama, server

NUMERO = "+1 202 555 0143"  # la serie 555-01xx è riservata ai numeri inventati
CIFRE = re.sub("[^0-9]", "", NUMERO)
TRE = "3" * 10  # un cellulare italiano che si vede subito che è finto
SMS = {"nome": "Prova Esempio", "recapito": NUMERO, "canale": "SMS", "testo": "La visita è confermata per giovedì. Anna", "contatto": "c1"}
MAIL = {**SMS, "recapito": "livia@example.com", "canale": "Email", "oggetto": "Visita", "testo": "Ciao,\nmq < 60"}


@pytest.fixture
def crm(monkeypatch, tmp_path):
    finto = CrmFinto()
    finto.contatti["c1"] = {"firstName": "Prova", "lastName": "Esempio", "phone": "+" + CIFRE, "email": "Livia@example.com"}
    finto.contatti["c2"] = {"companyName": "Impresa Esempio", "phone": "+" + CIFRE}
    finto.forzati[("POST", "/conversations/messages")] = (201, {"messageId": "m1"})
    http, base = delera_finto.avvia(finto)
    usa_agenzia(monkeypatch, tmp_path / "lavoro", delera={"location_id": LOCATION})
    monkeypatch.setattr(delera.segreti, "leggi", lambda nome: PIT)
    monkeypatch.setattr(delera, "BASE", base)
    yield finto
    http.shutdown()


def partiti(crm):
    return [r["corpo"] for r in crm.richieste if r["metodo"] == "POST"]


def test_un_sms_parte_con_il_testo_esatto(crm):
    errore, esito = chiama("invia_messaggio", SMS)
    assert not errore and esito["a"] == "Prova Esempio" and esito["messaggio"] == "m1"
    assert partiti(crm) == [{"type": "SMS", "contactId": "c1", "message": SMS["testo"]}]


def test_una_mail_parte_con_l_oggetto_e_il_testo_come_scritto(crm):
    assert not chiama("invia_messaggio", MAIL)[0]
    assert partiti(crm) == [{"type": "Email", "contactId": "c1", "message": MAIL["testo"], "subject": "Visita",
                             "html": "Ciao,<br>mq &lt; 60"}]


def test_un_azienda_senza_nome_di_persona(crm):
    assert not chiama("invia_messaggio", {**SMS, "nome": "impresa  esempio", "contatto": "c2"})[0]


@pytest.mark.parametrize("cambio,parola", [
    ({"nome": "Livia Esempio"}, "nome"), ({"recapito": "+1 202 555 0199"}, "recapito"), ({"recapito": ""}, "recapito"),
    ({"canale": "Email", "oggetto": "x"}, "recapito"), ({"canale": "Fax"}, "canale"), ({"testo": " "}, "testo"),
    ({"canale": "Email", "recapito": "livia@example.com"}, "oggetto"), ({"oggetto": "x"}, "oggetto"),
    ({"contatto": "c1/workflow/w1"}, "id"), ({"contatto": "c9"}, "Delera"),
])
def test_se_la_conferma_direbbe_altro_non_parte_niente(crm, cambio, parola):
    errore, testo = chiama("invia_messaggio", {**SMS, **cambio})
    assert errore and parola in testo and partiti(crm) == []


@pytest.mark.parametrize("scritto,scheda,uguale", [
    ("Marco Altro " + NUMERO, "+" + CIFRE, False), ("+39 " + CIFRE, "+" + CIFRE, False), ("00" + CIFRE, "+" + CIFRE, True),
    (TRE, "+39" + TRE, True), (TRE, "+" + TRE, False), ("+39" + TRE, TRE, True), ("", "", False)])
def test_il_recapito_letto_e_proprio_quello_della_scheda(crm, scritto, scheda, uguale):
    crm.contatti["c1"]["phone"] = scheda
    assert chiama("invia_messaggio", {**SMS, "recapito": scritto})[0] is not uguale


@pytest.mark.parametrize("scritto", ["codice _LOCATION_", "Ciao {{contact.first_name}}"])
def test_un_testo_che_delera_cambierebbe_non_parte(crm, scritto):
    errore, testo = chiama("invia_messaggio", {**SMS, "testo": scritto})
    assert errore and "_LOCATION_" in testo and partiti(crm) == []


def test_se_il_token_non_si_legge_lo_dice_e_non_manda(crm, monkeypatch, capsys):
    """Il bot su Windows avviato senza desktop: DPAPI dell'utente non è disponibile."""
    def illeggibile(nome):
        raise delera.segreti.ErroreSegreti("DPAPI: errore 13")
    monkeypatch.setattr(delera.segreti, "leggi", illeggibile)
    errore, testo = chiama("invia_messaggio", SMS)
    assert errore and testo.startswith("Messaggio non inviato") and "senza desktop" in testo and crm.richieste == []
    assert cli.main(["mappa"]) == 2 and "senza desktop" in capsys.readouterr().err


def test_un_campo_nullo_vale_come_assente(crm):
    assert not chiama("invia_messaggio", {**SMS, "oggetto": None})[0]
    errore, testo = chiama("invia_messaggio", {**MAIL, "oggetto": None})
    assert errore and "oggetto" in testo and len(partiti(crm)) == 1


def test_se_delera_non_risponde_in_tempo_si_dice_di_controllare(crm, monkeypatch):
    def tardi(*_, **__):
        raise TimeoutError("timed out")
    monkeypatch.setattr(delera.Delera, "chiama", tardi)
    errore, testo = chiama("invia_messaggio", SMS)
    assert errore and "Controlla la conversazione prima di riprovare" in testo


def test_un_rifiuto_di_delera_non_diventa_inviato(crm):
    crm.forzati[("POST", "/conversations/messages")] = (400, {"message": "DND attivo"})
    errore, testo = chiama("invia_messaggio", SMS)
    assert errore and "non confermato" in testo and "DND attivo" in testo


@pytest.mark.parametrize("numero,cifre", [(NUMERO, CIFRE), ("001 202 555 0143", CIFRE),
                                          (TRE, "39" + TRE), ("+39 333-333.3333", "39" + TRE),
                                          ("39" + TRE, "39" + TRE)])
def test_il_link_whatsapp_porta_numero_e_testo(crm, numero, cifre):
    testo = "Ciao Livia, è di giovedì?\nA presto & grazie 🏠"
    errore, esito = chiama("link_whatsapp", {"numero": numero, "testo": testo})
    indirizzo = urllib.parse.urlsplit(esito["link"])
    assert not errore and (indirizzo.netloc, indirizzo.path) == ("wa.me", "/" + cifre)
    assert urllib.parse.parse_qs(indirizzo.query) == {"text": [testo]}
    assert crm.richieste == []  # prepara e basta


@pytest.mark.parametrize("numero,testo", [("", "x"), ("12", "x"), ("555 0143", "x"), ("+39 02", "x"), ("333 333 333a", "x"),
                                          (NUMERO, " "), (NUMERO, "è" * 1000)])
def test_un_link_dubbio_non_si_prepara(numero, testo):
    errore, motivo = chiama("link_whatsapp", {"numero": numero, "testo": testo})
    assert errore and motivo.startswith("Link non preparato")


def test_la_descrizione_sta_nello_spazio_che_la_guardia_le_lascia():
    assert len(server.STRUMENTI["invia_messaggio"]["descrizione"]) <= 400  # DESCRIZIONE_NOSTRA in plugin/bot/guardia.py
