"""La lettura di un messaggio: intestazioni, testo, allegati, e tutto quello che può arrivare scritto male."""
import datetime as dt
import email.message
import time
from email.message import EmailMessage

import pytest

from motore.archivio import indice, messaggi
from tests.posta_finta import messaggio

IMMAGINE = b"\x89PNG" + b"0" * (messaggi.IMMAGINE_PICCOLA + 1)


def test_un_messaggio_normale():
    m = messaggi.apri(messaggio("Visita in città", "Ciao,\r\nci vediamo.", allegati=[("pianta.txt", b"piano terra", "text/plain")]))
    assert (m.oggetto, m.da, m.a, m.testo, m.manca) == ("Visita in città", "Anna Prova <anna@example.org>", "info@example.com",
                                                         "Ciao,\nci vediamo.", "")
    assert m.data == messaggi.locale(dt.datetime(2030, 1, 2, 10, tzinfo=dt.timezone.utc))
    assert m.allegati == [messaggi.Allegato("pianta.txt", b"piano terra")]


def test_di_due_versioni_si_legge_quella_che_dice_qualcosa():
    assert messaggi.apri(messaggio(testo="versione semplice", html="<p>versione ricca</p>")).testo == "versione semplice"
    ricca = "<style>p{}</style><p>" + "testo vero " * 40 + "</p>"
    letto = messaggi.apri(messaggio(testo="apri nel browser", html=ricca)).testo
    assert "testo vero" in letto and "style" not in letto and "browser" not in letto
    assert "solo ricca" in messaggi.apri(messaggio(testo="", html="<b>solo ricca</b>")).testo


def test_le_immagini_della_firma_piccole_non_sono_allegati():
    m = messaggi.apri(messaggio(html="<img src='cid:img@example.com'>", in_linea=[("logo.png", b"x", "image/png"), ("foto.png", IMMAGINE, "image/png")],
                                allegati=[("icona.png", b"x", "image/png")]))
    assert [(a.nome, a.in_linea) for a in m.allegati] == [("foto.png", True), ("icona.png", False)]


def test_la_firma_digitale_del_messaggio_non_e_un_allegato():
    m = messaggi.apri(messaggio(allegati=[("smime.p7s", b"x", "application/pkcs7-signature"), ("atto.txt", b"x", "text/plain")]))
    assert [a.nome for a in m.allegati] == ["atto.txt"]


def test_una_data_senza_fuso_e_in_utc():
    assert messaggi._data("Wed, 02 Jan 2030 10:00:00 -0000") == messaggi._data("Wed, 02 Jan 2030 10:00:00 +0000") != ""


def test_un_contenuto_senza_niente_da_leggere_e_rovinato():
    assert messaggi.apri(b"\0\0\0").manca == messaggi.ROVINATO and messaggi.apri(b"").manca == ""


def test_un_messaggio_inoltrato_come_allegato_e_i_suoi_allegati():
    dentro = EmailMessage()
    dentro["Subject"], dentro["From"] = "Originale", "bruno@example.org"
    dentro.set_content("testo interno")
    dentro.add_attachment(b"atto", "application", "pdf", filename="atto.pdf")
    fuori = EmailMessage()
    fuori["Subject"] = "Inoltro"
    fuori.set_content("vedi sotto")
    fuori.add_attachment(dentro)
    m = messaggi.apri(fuori.as_bytes())
    assert [a.nome for a in m.allegati] == ["Originale.eml", "atto.pdf"] and b"testo interno" in m.allegati[0].contenuto
    assert m.testo == "vedi sotto"


@pytest.mark.parametrize("nome,tipo,atteso", [
    ("../../fuori.txt", "text/plain", "fuori.txt"),
    ("C:\\cartella\\atto.pdf", "application/pdf", "atto.pdf"),
    ('a<b>:"c|?*.pdf', "application/pdf", "a_b___c___.pdf"),
    ("smime.p7m", "application/pkcs7-mime", "smime.eml.p7m"),
    ("", "image/jpeg", "allegato-4.jpg"),
    ("", "application/octet-stream", "allegato-4"),
    ("scansione", "application/pdf", "scansione.pdf"),
    ("..", "text/plain", "allegato-4.txt"),
    ("x" * 400 + ".pdf", "application/pdf", "x" * messaggi.MASSIMO_NOME + ".pdf"),
])
def test_nomi_degli_allegati(nome, tipo, atteso):
    assert messaggi.nome_sicuro(nome, tipo, 4) == atteso


def test_intestazioni_scritte_male():
    grezzo = "Subject: Città di prova\r\nFrom: =?x-inventata?q?Anna?= <ANNA@Example.org>\r\nDate: ieri\r\n\r\ntesto".encode("cp1252")
    m = messaggi.apri(grezzo)
    assert m.oggetto == "Città di prova" and m.data == "" and "ANNA@Example.org" in m.da and m.testo == "testo"
    assert messaggi.mittenti(grezzo) == ["anna@example.org"]
    assert messaggi.apri(b"From: a@example.com\r\n\r\nx").oggetto == messaggi.SENZA_OGGETTO
    assert messaggi.decodifica("=?utf-8?q?Citt=C3=A0?=\r\n =?utf-8?q?_nuova?=") == "Città nuova"


def test_l_oggetto_non_porta_a_capo_ne_caratteri_invisibili():
    m = messaggi.apri(b"Subject: =?utf-8?q?uno=0Adue=E2=80=8B=E2=80=AEtre?=\r\n\r\nciao\xe2\x80\x8b nascosto\x00")
    assert m.oggetto == "uno duetre" and m.testo == "ciao nascosto"


@pytest.mark.parametrize("contenuto", [
    b"", b"\x00\xff" * 500, b"\r\n\r\n", b"Content-Type: multipart/mixed; boundary=x\r\n\r\n--x",
    b"Content-Type: multipart/mixed\r\n\r\nsenza confine", b"Content-Type: text/plain; charset=inventata\r\n\r\nciao",
    b"Content-Transfer-Encoding: base64\r\n\r\n%%%", b"Content-Type: message/rfc822\r\n\r\n",
    b"Content-Type: text/html\r\n\r\n<![inventata[<p", b"Content-Disposition: attachment; filename*=x''%ff\r\n\r\nx",
    b"Content-Type: multipart/mixed; boundary=a\r\n\r\n" + b"--a\r\nContent-Type: multipart/mixed; boundary=a\r\n\r\n" * 3000,
])
def test_niente_fa_cadere_la_lettura(contenuto):
    assert isinstance(messaggi.apri(contenuto), messaggi.Messaggio)
    assert isinstance(messaggi.mittenti(contenuto), list)


def test_quello_che_manca_si_dice(monkeypatch):
    assert messaggi.apri(b"\x00\x01\x02").manca in ("", messaggi.ROVINATO)
    monkeypatch.setattr(messaggi, "MASSIMI_ALLEGATI", 2)
    tanti = messaggi.apri(messaggio(allegati=[(f"{n}.txt", b"x", "text/plain") for n in range(4)]))
    assert len(tanti.allegati) == 2 and "più di 2" in tanti.manca

    def scoppia(_):
        raise RecursionError
    monkeypatch.setattr(messaggi, "_testi", scoppia)
    assert messaggi.apri(messaggio("Resta")).oggetto == "Resta" and "testo" in messaggi.apri(messaggio()).manca
    normale = messaggio()
    monkeypatch.setattr(email.message.Message, "raw_items", scoppia)
    assert messaggi.apri(normale).manca == messaggi.ROVINATO


@pytest.mark.parametrize("indirizzo,esclusi,atteso", [
    ("anna@example.org", ("anna@example.org",), True), ("anna@example.org", ("@example.org",), True),
    ("anna@posta.example.org", ("@example.org",), True), ("anna@example.org", ("@ample.org",), False),
    ("joanna@example.org", ("anna@example.org",), False), ("anna@example.org", (), False),
])
def test_mittenti_esclusi(indirizzo, esclusi, atteso):
    assert messaggi.escluso([indirizzo], esclusi) is atteso


# --- messaggi scritti apposta per fermare la lettura ---

@pytest.mark.parametrize("oggetto", [b"=?undefined?q?ciao?=", b"=?a\0b?q?ciao?=", b"=?idna?q?=ff?=", b"=?utf-8?b?a?="])
def test_una_codifica_impossibile_non_fa_perdere_il_messaggio(oggetto):
    m = messaggi.apri(b"Subject: " + oggetto + b"\r\nFrom: " + oggetto + b" <x@example.net>\r\n\r\nginestra")
    assert m.testo == "ginestra" and m.manca == ""


def test_un_guasto_imprevisto_resta_nel_suo_messaggio(monkeypatch):
    def rotto(*_):
        raise ZeroDivisionError
    monkeypatch.setattr(messaggi, "_testi", rotto)
    m = messaggi.apri(messaggio("Uno"))
    assert m.oggetto == "Uno" and m.manca == messaggi.ROVINATO


def test_messaggi_uno_dentro_l_altro_fino_a_un_limite():
    dentro = messaggio("0", allegati=[("fondo.txt", b"x", "text/plain")])
    for n in range(1, 9):
        dentro = (f"Subject: {n}\r\nMIME-Version: 1.0\r\nContent-Type: multipart/mixed; boundary=b{n}\r\n\r\n--b{n}\r\n"
                  "Content-Type: message/rfc822\r\n\r\n").encode() + dentro + f"\r\n--b{n}--\r\n".encode()
        m = messaggi.apri(dentro)
        assert len(m.allegati) == (n + 1 if n <= messaggi.LIVELLI else messaggi.LIVELLI + 1)
        assert bool(m.manca) == (n > messaggi.LIVELLI)


def test_allegati_e_testo_hanno_un_tetto(monkeypatch):
    monkeypatch.setattr(messaggi, "MASSIMI_BYTE", 100)
    m = messaggi.apri(messaggio(allegati=[(f"{n}.txt", b"x" * 80, "text/plain") for n in range(4)]))
    assert len(m.allegati) == 2 and "troppo grandi" in m.manca
    monkeypatch.setattr(messaggi.lettori, "MASSIMO_TESTO", 10)
    m = messaggi.apri(messaggio(testo="a" * 50))
    assert m.testo == "a" * 10 and "troppo lungo" in m.manca


def test_intestazioni_enormi_non_rallentano():
    prima = time.monotonic()
    assert messaggi._indirizzi("a" * 300_000) == messaggi.mittenti(b"From: " + b"a" * 300_000 + b"\r\n\r\n") == []
    messaggi.apri(b"From: " + b"a" * 300_000 + b"\r\nSubject: " + b"=?" * 100_000 + b"\r\nDate: " + b"1 " * 100_000 + b"\r\n\r\nx")
    assert time.monotonic() - prima < 5


@pytest.mark.parametrize("nome,atteso", [("CON.txt", "_CON.txt"), ("aux.pdf", "_aux.pdf"), ("lpt1.tar.gz", "_lpt1.tar.gz"), ("console.txt", "console.txt")])
def test_i_nomi_riservati_di_windows(nome, atteso):
    assert messaggi.nome_sicuro(nome, "application/octet-stream", 1) == atteso


def test_gli_accenti_ammucchiati_non_rallentano_l_indice():
    assert len(messaggi.pulisci("a" + "\u0323" * 500)) <= 1 + indice.MASSIMI_ACCENTI
    testo = messaggi.pulisci("e" + "\u0301\u0323" * 400_000 + " fine")
    prima = time.monotonic()
    pulito = indice.pulisci(testo)
    assert pulito.endswith(" fine") and len(pulito) < 100 and time.monotonic() - prima < 1
    prima = time.monotonic()
    indice.pulisci(messaggi.pulisci(("\u0301" * 30 + "\uff9e") * 20_000))  # un segno che si riconosce solo nella forma sciolta
    assert time.monotonic() - prima < 2
    assert messaggi.pulisci("\uff76\uff9e perche\u0301") == "\uff76\uff9e perche\u0301"
    assert messaggi.pulisci("perche\u0301 citta\u0300") == "perche\u0301 citta\u0300"


def test_i_mittenti_si_leggono_senza_analizzare_il_corpo():
    parti = b"".join(b'--%d\rContent-Type: multipart/mixed; boundary="%d"\r\r' % (n, n + 1) for n in range(20_000))
    testata = b'From: Anna <anna@example.org>\rContent-Type: multipart/mixed; boundary="0"\r\r' + parti
    prima = time.monotonic()
    assert messaggi.mittenti(testata) == ["anna@example.org"] and time.monotonic() - prima < 3
