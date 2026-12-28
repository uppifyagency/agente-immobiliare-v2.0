"""Calendari ICS: formato, ripetizioni, fusi, e un indirizzo segreto che non esce mai."""
import datetime as dt
import http.server
import ssl
import sys
import threading
import traceback

import pytest

from motore.archivio import calendari
from motore.archivio.calendari import ErroreCalendario, leggi
from tests.documenti_finti import calendario, evento, giorno, ora

OGGI = dt.date(2031, 3, 3)  # un lunedì
NOVE = dt.datetime(2031, 3, 3, 9, 0)
MEZZA = dt.timedelta(minutes=30)


def uno(testo):
    eventi, saltati = leggi(calendario(testo), OGGI)
    assert len(eventi) == 1 and saltati == 0
    return eventi[0]


def test_un_evento_con_luogo_persone_testo_piegato_e_promemoria():
    e = uno(evento("a@prova", "Sopralluogo\\, attico", NOVE, NOVE + MEZZA, "LOCATION:Via dei Tigli\\; scala B",
                   'ORGANIZER;CN="Esempio, Anna":mailto:anna@example.org', "DESCRIPTION:Portare la pianti", " na\\ne il\u2028SUMMARY:metro",
                   "BEGIN:VALARM", "DESCRIPTION:Promemoria", "END:VALARM"))
    assert (e.titolo, e.inizio, e.fine) == ("Sopralluogo, attico", "2031-03-03T09:00", "2031-03-03T09:30")
    assert e.descrizione == "Portare la piantina\ne il\nSUMMARY:metro"
    assert e.contesto.splitlines() == ["Via dei Tigli; scala B", "Esempio, Anna", "anna@example.org"]
    assert e.dettagli == {"luogo": "Via dei Tigli; scala B"}


def test_giornata_intera_la_fine_e_l_ultimo_giorno():
    e = uno(evento("a", "Fiera", OGGI, OGGI + dt.timedelta(days=3)))
    assert (e.inizio, e.fine) == ("2031-03-03", "2031-03-05")
    assert uno(evento("a", "Fiera", OGGI)).fine == "2031-03-03"


def test_i_fusi_diventano_l_ora_del_computer():
    atteso = dt.datetime(2031, 7, 1, 8, 0, tzinfo=dt.timezone.utc).astimezone().strftime("%Y-%m-%dT%H:%M")
    base = "BEGIN:VEVENT\r\nUID:a\r\nSUMMARY:x\r\n{}\r\nEND:VEVENT"
    assert uno(base.format("DTSTART:" + ora(dt.datetime(2031, 7, 1, 8), zulu=True))).inizio == atteso
    assert uno(base.format("DTSTART;TZID=Europe/Rome:" + ora(dt.datetime(2031, 7, 1, 10)))).inizio == atteso
    # Un nome di fuso che qui non esiste vale come ora del computer.
    assert uno(base.format('DTSTART;TZID="Ora di Esempio":' + ora(dt.datetime(2031, 7, 1, 10)))).inizio == "2031-07-01T10:00"


def test_una_serie_ha_tutte_le_volte_meno_quelle_tolte():
    e = uno(evento("a", "Riunione", NOVE, NOVE + MEZZA, "RRULE:FREQ=WEEKLY;COUNT=4", "EXDATE:" + ora(NOVE + dt.timedelta(days=7))))
    assert [v[0][:10] for v in e.volte] == ["2031-03-03", "2031-03-17", "2031-03-24"]
    assert e.volte[0] == ("2031-03-03T09:00", "2031-03-03T09:30") and e.dettagli == {"si_ripete": "ogni settimana"}


def test_una_serie_finisce_con_until_o_poco_piu_di_un_anno_da_oggi():
    e = uno(evento("a", "x", NOVE, None, "RRULE:FREQ=DAILY;INTERVAL=2;UNTIL=" + giorno(OGGI + dt.timedelta(days=4))))
    assert [v[0][:10] for v in e.volte] == ["2031-03-03", "2031-03-05", "2031-03-07"]
    assert e.dettagli["si_ripete"] == "ogni 2 giorni"
    senza_fine = uno(evento("a", "x", NOVE, None, "RRULE:FREQ=MONTHLY"))
    assert senza_fine.volte[-1][0][:10] == "2032-04-03"


def test_until_in_ora_universale_vale_nel_fuso_dell_evento():
    """L'ultima volta è alle 23 a Roma, le 22 in ora universale: con UNTIL alle 22 c'è ancora, un minuto prima no."""
    for minuti, volte in ((0, 3), (-1, 2)):
        until = ora(dt.datetime(2031, 3, 5, 22, 0) + dt.timedelta(minutes=minuti), zulu=True)
        e = uno("BEGIN:VEVENT\r\nUID:a\r\nSUMMARY:x\r\nRRULE:FREQ=DAILY;UNTIL=" + until + "\r\nDTSTART;TZID=Europe/Rome:"
                + ora(dt.datetime(2031, 3, 3, 23, 0)) + "\r\nEND:VEVENT")
        assert len(e.volte) == volte


def test_alle_nove_resta_alle_nove_dopo_il_cambio_dell_ora():
    e = uno("BEGIN:VEVENT\r\nUID:a\r\nSUMMARY:x\r\nRRULE:FREQ=WEEKLY;COUNT=6\r\nDTSTART;TZID=Europe/Rome:" + ora(NOVE) + "\r\nEND:VEVENT")
    from zoneinfo import ZoneInfo
    attese = [(NOVE + dt.timedelta(weeks=n)).replace(tzinfo=ZoneInfo("Europe/Rome")).astimezone().strftime("%Y-%m-%dT%H:%M")
              for n in range(6)]
    assert [v[0] for v in e.volte] == attese


def test_una_volta_spostata_e_una_cancellata_escono_dalla_serie():
    seconda, terza = NOVE + dt.timedelta(days=7), NOVE + dt.timedelta(days=14)
    eventi, _ = leggi(calendario(
        evento("a", "Riunione", NOVE, None, "RRULE:FREQ=WEEKLY;COUNT=3"),
        evento("a", "Riunione spostata", seconda + dt.timedelta(days=1), None, "RECURRENCE-ID:" + ora(seconda)),
        evento("a", "Riunione", terza, None, "RECURRENCE-ID:" + ora(terza), "STATUS:CANCELLED"),
        evento("b", "Annullato", NOVE, None, "STATUS:CANCELLED")), OGGI)
    assert {e.titolo: [v[0][:10] for v in e.volte] for e in eventi} == {
        "Riunione": ["2031-03-03"], "Riunione spostata": ["2031-03-11"]}
    assert len({e.uid for e in eventi}) == 2


def test_un_evento_incomprensibile_si_conta_e_gli_altri_restano():
    eventi, saltati = leggi(calendario("BEGIN:VEVENT\r\nUID:x\r\nDTSTART:domani\r\nEND:VEVENT", evento("a", "Buono", NOVE)), OGGI)
    assert [e.titolo for e in eventi] == ["Buono"] and saltati == 1


def test_una_pagina_web_o_un_calendario_a_meta_non_sono_un_calendario_vuoto():
    with pytest.raises(ErroreCalendario, match="non porta a un calendario"):
        leggi("<html>Accedi</html>")
    with pytest.raises(ErroreCalendario, match="a metà"):
        leggi(calendario(evento("a", "x", NOVE))[:-20])


# --- rete ---

SEGRETO = "percorso-esempio-riservato"


class Servizio(http.server.BaseHTTPRequestHandler):
    corpo = calendario(evento("a", "Dal servizio", NOVE))

    def do_GET(self):
        if self.path.endswith("vero.ics"):
            dati = self.corpo.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Length", str(len(dati)))
            self.end_headers()
            self.wfile.write(dati)
        elif self.path.endswith("altrove.ics"):
            self.send_response(302)
            self.send_header("Location", f"http://example.org/{SEGRETO}")
            self.end_headers()
        else:
            self.send_error(500 if "guasto" in self.path else 404)

    def log_message(self, *_):
        pass


@pytest.fixture
def servizio():
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Servizio)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_address[1]}/{SEGRETO}/"
    s.shutdown()


def test_scarica_un_calendario(servizio):
    assert leggi(calendari.scarica(servizio + "vero.ics"), OGGI)[0][0].titolo == "Dal servizio"


@pytest.mark.skipif(sys.platform == "win32", reason="su Windows Python usa già le autorità del sistema")
def test_scarica_in_https_con_le_autorita_del_sistema(carte, python_senza_autorita):
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Servizio)
    contesto = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    contesto.load_cert_chain(*carte[0])
    s.socket = contesto.wrap_socket(s.socket, server_side=True)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        assert "Dal servizio" in calendari.scarica(f"https://localhost:{s.server_address[1]}/vero.ics")
    finally:
        s.shutdown()


def test_nessun_errore_contiene_l_indirizzo(servizio):
    casi = [servizio + "manca.ics", servizio + "guasto.ics", servizio + "altrove.ics", f"http://example.org/{SEGRETO}",
            f"https://127.0.0.1:1/{SEGRETO}", f"https://esempio non valido/{SEGRETO}", f"https://[rotto/{SEGRETO}",
            f"file:///{SEGRETO}", SEGRETO, f"https://127.0.0.1:porta/{SEGRETO}", f"http://127.0.0.1:1/{SEGRETO}\n"]
    for indirizzo in casi:
        with pytest.raises(ErroreCalendario) as preso:
            calendari.scarica(indirizzo)
        # Anche la traccia intera: è quello che finirebbe in un registro.
        intera = "".join(traceback.format_exception(preso.value))
        assert SEGRETO not in intera.replace(traceback.format_tb(preso.tb)[0], "")


def test_webcal_e_https():
    assert calendari.normalizza(" webcal://example.org/a ") == "https://example.org/a"
    with pytest.raises(ErroreCalendario):
        calendari.normalizza("http://example.org/a")


FUSO_DESCRITTO = "\r\n".join((
    "BEGIN:VTIMEZONE", "TZID:Ora di Esempio", "X-MICROSOFT-CDO-TZID:4",
    "BEGIN:STANDARD", "DTSTART:16010101T030000", "TZOFFSETFROM:+0900", "TZOFFSETTO:+0800",
    "RRULE:FREQ=YEARLY;BYDAY=-1SU;BYMONTH=10", "END:STANDARD",
    "BEGIN:DAYLIGHT", "DTSTART:16010101T020000", "TZOFFSETFROM:+0800", "TZOFFSETTO:+0900",
    "RRULE:FREQ=YEARLY;BYDAY=-1SU;BYMONTH=3", "END:DAYLIGHT", "END:VTIMEZONE"))


def test_un_fuso_con_un_nome_suo_si_legge_dalla_sua_descrizione():
    """Outlook scrive nomi che nessun altro conosce, e le regole del fuso nello stesso file."""
    def atteso(mese, ora_universale):
        return dt.datetime(2031, mese, 1, ora_universale, tzinfo=dt.timezone.utc).astimezone().strftime("%Y-%m-%dT%H:%M")
    for mese, ora_universale in ((7, 1), (1, 2)):
        e = uno(FUSO_DESCRITTO + '\r\nBEGIN:VEVENT\r\nUID:a\r\nSUMMARY:x\r\nDTSTART;TZID="Ora di Esempio":'
                + ora(dt.datetime(2031, mese, 1, 10)) + "\r\nEND:VEVENT")
        assert e.inizio == atteso(mese, ora_universale)


def test_until_in_ora_universale_senza_fuso_vale_nell_ora_del_computer():
    ultima = (NOVE + dt.timedelta(days=2)).astimezone(dt.timezone.utc)
    for minuti, volte in ((0, 3), (-1, 2)):
        until = ora((ultima + dt.timedelta(minutes=minuti)).replace(tzinfo=None), zulu=True)
        assert len(uno(evento("a", "x", NOVE, None, "RRULE:FREQ=DAILY;UNTIL=" + until)).volte) == volte


def test_eventi_diversi_con_lo_stesso_identificativo_restano_tutti():
    domani = NOVE + dt.timedelta(days=1)
    eventi, _ = leggi(calendario(evento("a", "Primo", NOVE), evento("a", "Secondo", domani), evento("a", "Secondo corretto", domani),
                                 evento("b", "Altro", NOVE)), OGGI)
    assert sorted(e.titolo for e in eventi) == ["Altro", "Primo", "Secondo corretto"] and len({e.uid for e in eventi}) == 3


def test_la_descrizione_perde_solo_i_tag_veri():
    def descrizione(testo):
        return uno(evento("a", "x", NOVE, None, "DESCRIPTION:" + testo)).descrizione
    assert descrizione("Scrivere a <anna@example.org> per <chiavi>") == "Scrivere a <anna@example.org> per <chiavi>"
    assert descrizione("Anna <p.esempio@example.org> porta le chiavi") == "Anna <p.esempio@example.org> porta le chiavi"
    assert descrizione("Prima<br/>dopo").split() == ["Prima", "dopo"]
    assert descrizione("<p>Portare <b>chiavi</b></p>") == "Portare chiavi"
