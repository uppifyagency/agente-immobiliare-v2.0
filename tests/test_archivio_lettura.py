"""Mail e allegati letti in un processo a parte: uno che blocca o fa cadere la lettura si perde da solo."""
import contextlib
import io
import time
import types

import pytest

from motore.archivio import lettori, lettura, messaggi, ocr
from tests import documenti_finti as finti
from tests.archivio_finto import LetturaQui, dentro_la_lettura
from tests.posta_finta import messaggio


@pytest.fixture
def aperta():
    with lettura.Lettura() as aperta:
        yield aperta


def test_vero_un_processo_solo_legge_messaggi_e_allegati(aperta):
    contenuto = messaggio("Uno", "calla", allegati=[("p.pdf", finti.pdf("tulipano " * 40), "application/pdf")])
    m = aperta.apri(contenuto)
    processo = aperta._processo
    assert m == messaggi.apri(contenuto) and "tulipano" in aperta.leggi(m.allegati[0].contenuto, "p.pdf").testo
    assert aperta._processo is processo
    aperta.chiudi()
    assert processo.poll() is not None


def test_vero_gli_errori_dei_lettori_arrivano_interi(aperta):
    with pytest.raises(lettori.Protetto, match="password"):
        aperta.leggi(finti.pdf_con_password(), "a.pdf")
    with pytest.raises(lettori.ErroreLettura, match="rovinato"):
        aperta.leggi(b"%PDF-1.7 niente", "a.pdf")


def test_vero_una_lettura_che_non_finisce_si_ferma_e_resta_la_testata(aperta, monkeypatch, tmp_path):
    dentro_la_lettura(monkeypatch, tmp_path,
                      "from motore.archivio import lettori, messaggi\n"
                      "messaggi._testo = fermo\n"
                      "vero = lettori.leggi\n"
                      "lettori.leggi = lambda c, n: fermo() if n == 'lento.txt' else vero(c, n)\n")
    monkeypatch.setattr(lettura, "ATTESA_MESSAGGIO", 2)
    monkeypatch.setattr(lettura, "ATTESA_FILE", 2)
    prima = time.monotonic()
    m = aperta.apri(messaggio("Lenta", allegati=[("a.txt", b"x", "text/plain")]))
    assert m.manca == lettura.NON_FINISCE and m.allegati == [] and m.testo == ""
    with pytest.raises(lettori.ErroreLettura, match="non finisce"):
        aperta.leggi(b"x", "lento.txt")
    assert aperta.leggi(b"calla", "svelto.txt").testo == "calla" and time.monotonic() - prima < 60


def test_vero_un_file_che_fa_cadere_il_processo_si_perde_da_solo(aperta, monkeypatch, tmp_path):
    dentro_la_lettura(monkeypatch, tmp_path, "from motore.archivio import lettori\nvero = lettori.leggi\n"
                      "lettori.leggi = lambda c, n: os._exit(9) if n == 'cade.txt' else vero(c, n)\n")
    for _ in range(2):
        with pytest.raises(lettura.Interrotta, match="si interrompe") as errore:
            aperta.leggi(b"x", "cade.txt")
        assert isinstance(errore.value, lettori.DaRiprovare) and not isinstance(errore.value, lettori.Passeggero)
        assert aperta.leggi(b"calla", "a.txt").testo == "calla"


def test_vero_un_processo_che_non_parte_non_e_colpa_del_file(aperta, monkeypatch, tmp_path):
    dentro_la_lettura(monkeypatch, tmp_path, "os._exit(9)\n")
    for prova in (lambda: aperta.leggi(b"x", "a.txt"), lambda: aperta.apri(messaggio("Uno"))):
        with pytest.raises(lettura.Assente, match="non parte"):
            prova()
    monkeypatch.setattr(lettura.sys, "executable", str(tmp_path / "manca"))
    with pytest.raises(lettura.Assente, match="non parte"):
        aperta.leggi(b"x", "a.txt")


def test_vero_un_processo_che_non_finisce_di_partire_si_ferma(aperta, monkeypatch, tmp_path):
    dentro_la_lettura(monkeypatch, tmp_path, "fermo()\n")
    monkeypatch.setattr(lettura, "ATTESA_AVVIO", 1)
    with pytest.raises(lettura.Assente):
        aperta.leggi(b"x", "a.txt")


def test_vero_un_processo_partito_non_si_ferma_piu_da_solo(aperta, monkeypatch):
    monkeypatch.setattr(lettura, "ATTESA_AVVIO", 2)
    aperta.leggi(b"x", "a.txt")
    time.sleep(2.5)
    assert aperta._processo.poll() is None


def test_vero_un_avvio_interrotto_non_lascia_risposte_a_meta(aperta, monkeypatch):
    def pieno(_):
        raise MemoryError
    with monkeypatch.context() as m:
        m.setattr(lettura, "_ricevi", pieno)
        with pytest.raises(MemoryError):
            aperta.leggi(b"x", "a.txt")
    assert aperta.leggi(b"calla", "a.txt").testo == "calla"


@pytest.mark.parametrize("nome,modulo,funzione", [("a.xlsx", "openpyxl", "load_workbook"), ("a.eml", "email", "message_from_bytes")])
def test_la_memoria_esaurita_non_e_colpa_del_file(monkeypatch, nome, modulo, funzione):
    def pieno(*_, **__):
        raise MemoryError
    monkeypatch.setattr(f"{modulo}.{funzione}", pieno)
    contenuto = finti.xlsx({"a": [["calla"]]}) if nome == "a.xlsx" else messaggio("Uno")
    with pytest.raises(MemoryError):
        lettori.leggi(contenuto, nome)


def test_la_memoria_esaurita_su_un_messaggio_non_lo_dice_rovinato(monkeypatch):
    def pieno(*_):
        raise MemoryError
    monkeypatch.setattr(messaggi, "_riempi", pieno)
    with pytest.raises(MemoryError):
        messaggi.apri(messaggio("Uno"))


def test_il_testo_si_pulisce_e_si_taglia_nel_processo_a_parte(monkeypatch):
    monkeypatch.setattr(lettori, "MASSIMO_TESTO", 50)
    letto = lettura.LAVORI["leggi"](("perche\u0301 " + "\ufdfa" * 10).encode(), "a.txt")  # un segno solo ne vale diciotto
    assert letto.testo.startswith("perché ") and len(letto.testo) == 50 and letto.manca == lettori.TROPPO_LUNGO
    m = lettura.LAVORI["apri"](messaggio("Uno", "\ufdfa" * 10))
    assert len(m.testo) == 50 and m.manca == lettori.TROPPO_LUNGO
    pagine, _, _ = lettura.LAVORI["pagine_pdf"](finti.pdf("tulipano " * 4, "calla " * 20, "ortica"), "a.pdf")
    assert len(pagine) == 3 and sum(map(len, pagine)) == 51


def test_vero_un_tiff_lungo_si_scorre_una_volta_sola(aperta, monkeypatch, tmp_path):
    from PIL import Image
    dentro_la_lettura(monkeypatch, tmp_path, "from motore.archivio import ocr\nvera, volte = ocr.prepara, []\n"
                      "def prepara(*x):\n    volte.append(1)\n    return vera(*x) if len(volte) < 3 else iter(())\nocr.prepara = prepara\n")
    file, pagine = io.BytesIO(), [Image.new("L", (100 + n, 100), 200) for n in range(6)]
    pagine[0].save(file, "TIFF", save_all=True, append_images=pagine[1:])
    contenuto = file.getvalue()
    assert [n for n, _ in aperta.immagini(contenuto)] == [0, 1, 2, 3, 4, 5]
    assert [Image.open(io.BytesIO(p)).size[0] for _, p in aperta.immagini(contenuto, 4)] == [104, 105]


def test_un_pdf_si_apre_una_volta_sola_per_tutte_le_pagine(monkeypatch):
    aperti, vera = [], lettori.apri_pdf
    monkeypatch.setattr(lettori, "apri_pdf", lambda c: aperti.append(1) or vera(c))
    contenuto = finti.scansione("a", "b", "c")
    try:
        assert all(lettura.LAVORI["disegna"](contenuto, "a.pdf", n) for n in range(3)) and aperti == [1]
    finally:
        lettura._Aperto.chiudi()


def test_un_immagine_rovinata_resta_un_errore_anche_se_si_richiede():
    contenuto = b"rovinata"
    for _ in range(2):
        with pytest.raises(lettori.ErroreLettura):
            lettura.LAVORI["immagine"](contenuto, 0)


def test_una_pagina_oltre_la_fine_non_confonde_la_richiesta_dopo():
    contenuto = finti.immagine("a")
    try:
        assert [bool(lettura.LAVORI["immagine"](contenuto, n)[0]) for n in (5, 0, 5, 5, 0)] == [False, True, False, False, True]
    finally:
        lettura._Aperto.chiudi()


def test_una_foto_sola_non_chiede_altre_pagine(monkeypatch):
    chieste, vera = [], lettura.LAVORI["immagine"]
    monkeypatch.setitem(lettura.LAVORI, "immagine", lambda *x: chieste.append(x[1]) or vera(*x))
    assert len(list(LetturaQui().immagini(finti.immagine("a")))) == 1 and chieste == [0]


def test_vero_un_guasto_del_disco_si_riprova_e_un_file_rovinato_no(aperta, monkeypatch, tmp_path):
    dentro_la_lettura(monkeypatch, tmp_path, "from motore.archivio import lettori\ndef leggi(c, n):\n"
                      "    raise OSError(28, 'pieno') if n == 'a.txt' else OSError('strano')\nlettori.leggi = leggi\n")
    with pytest.raises(lettori.DaRiprovare):
        aperta.leggi(b"x", "a.txt")
    with pytest.raises(lettori.ErroreLettura) as errore:
        aperta.leggi(b"x", "b.txt")
    assert not isinstance(errore.value, lettori.DaRiprovare)


def test_vero_un_contenuto_si_manda_una_volta_sola(aperta, monkeypatch):
    mandati, vera = [], lettura._manda
    monkeypatch.setattr(lettura, "_manda", lambda flusso, x: mandati.append(x[2]) or vera(flusso, x))
    uno, due = finti.scansione("a", "b"), finti.scansione("c")
    aperta.pagine_pdf(uno, "a.pdf")
    pagine = [aperta.disegna(uno, "a.pdf", n) for n in (0, 1)]
    altra = aperta.disegna(due, "b.pdf", 0)
    assert mandati == [uno, None, None, due] and len({*pagine, altra}) == 3
    aperta.chiudi()  # un processo nuovo non ha niente
    assert aperta.disegna(due, "b.pdf", 0) == altra and mandati[-1] == due


def test_un_documento_disegnato_si_chiude_quando_ne_arriva_un_altro(monkeypatch):
    entrata, uscita = io.BytesIO(), io.BytesIO()
    for domanda in (("disegna", 60, finti.scansione("a"), ("a.pdf", 0)), ("leggi", 60, b"calla", ("a.txt",))):
        lettura._manda(entrata, domanda)
    entrata.seek(0)
    monkeypatch.setattr(lettura.sys, "stdin", types.SimpleNamespace(buffer=entrata))
    monkeypatch.setattr(lettura.sys, "stdout", types.SimpleNamespace(buffer=uscita))
    lettura._servi()
    uscita.seek(0)
    risposte = [lettura._ricevi(uscita) for _ in range(3)]
    assert risposte[0] == "pronto" and risposte[1][1].startswith(b"\x89PNG") and risposte[2][1].testo == "calla"
    assert lettura._Aperto.documento is None and lettura._Aperto.contenuto is None


def test_vero_una_libreria_che_manca_si_dice_con_il_suo_nome(aperta, monkeypatch, tmp_path):
    dentro_la_lettura(monkeypatch, tmp_path, "from motore.archivio import lettori\ndef leggi(*_):\n"
                      "    raise ModuleNotFoundError('manca', name='libreria_di_prova')\nlettori.leggi = leggi\n")
    with pytest.raises(ImportError) as errore:
        aperta.leggi(b"x", "a.txt")
    assert errore.value.name == "libreria_di_prova"


def test_un_file_grande_ha_piu_tempo(aperta, monkeypatch):
    attese = []
    monkeypatch.setattr(aperta, "_chiedi", lambda cosa, attesa, *_: attese.append(attesa))
    for contenuto in (b"x", bytes(5 * 2 ** 20)):
        aperta.leggi(contenuto, "a.txt")
        aperta.pagine_pdf(contenuto, "a.pdf")
        aperta.disegna(contenuto, "a.pdf", 0)
    assert attese == [n + mb for mb in (0, 5) for n in (lettura.ATTESA_FILE, lettura.ATTESA_FILE, lettura.ATTESA_PAGINA)]


@pytest.mark.parametrize("guasto", [lettura.Interrotta, MemoryError])
def test_se_non_si_legge_nemmeno_la_testata_resta_una_voce(aperta, monkeypatch, guasto):
    def mai(*_):
        raise guasto
    monkeypatch.setattr(aperta, "_chiedi", mai)
    m = aperta.apri(messaggio("Uno"))
    assert m.oggetto == messaggi.SENZA_OGGETTO and m.manca == lettura.NON_FINISCE


def test_una_codifica_lenta_non_si_usa():
    grezzo = b"Content-Type: text/plain; charset=punycode\r\n\r\n" + b"a" * 2_000_000
    prima = time.monotonic()
    assert messaggi.apri(grezzo).testo.startswith("aaa") and time.monotonic() - prima < 10


# --- per l'OCR ---

def test_vero_le_pagine_si_preparano_nel_processo_a_parte(aperta):
    from PIL import Image
    contenuto = finti.scansione("a", "b")
    assert aperta.pagine_pdf(contenuto, "a.pdf") == lettori.pagine_pdf(contenuto)
    qui = io.BytesIO()
    documento, _ = lettori.apri_pdf(contenuto)
    with contextlib.closing(documento):
        ocr.disegna(documento, 1, qui)
    assert aperta.disegna(contenuto, "a.pdf", 1) == qui.getvalue() == aperta.disegna(finti.firmato(contenuto, a_pezzi=True), "a.pdf.p7m", 1)
    tiff, pagine = io.BytesIO(), [Image.new("L", (100 + n, 100), 200) for n in range(3)]
    pagine.insert(1, Image.new("L", (10, 10)))  # un francobollo in mezzo
    pagine[0].save(tiff, "TIFF", save_all=True, append_images=pagine[1:])
    assert [(n, Image.open(io.BytesIO(p)).size) for n, p in aperta.immagini(tiff.getvalue())] == [(0, (100, 100)), (2, (101, 100)),
                                                                                                 (3, (102, 100))]
    assert [n for n, _ in aperta.immagini(tiff.getvalue(), 3)] == [3]
    with pytest.raises(lettori.ErroreLettura, match="rovinata"):
        list(aperta.immagini(b"non un'immagine"))


def test_vero_una_pagina_che_non_si_finisce_di_disegnare_si_perde_da_sola(aperta, monkeypatch, tmp_path):
    dentro_la_lettura(monkeypatch, tmp_path, "from motore.archivio import ocr\nvera = ocr.disegna\n"
                      "ocr.disegna = lambda d, n, f: fermo() if n == 0 else vera(d, n, f)\n")
    monkeypatch.setattr(lettura, "ATTESA_PAGINA", 3)
    with pytest.raises(lettura.Interrotta, match="non finisce"):
        aperta.disegna(finti.scansione("a", "b"), "a.pdf", 0)
    assert aperta.disegna(finti.scansione("a", "b"), "a.pdf", 1).startswith(b"\x89PNG")


def test_tanti_allegati_lenti_nello_stesso_messaggio_hanno_un_tetto_solo(aperta, monkeypatch):
    ora, attese = [0.0], []

    def lento(cosa, attesa, *_):
        attese.append(attesa)
        ora[0] += attesa
        raise lettura.Interrotta("lenta")
    monkeypatch.setattr(lettura.time, "monotonic", lambda: ora[0])
    monkeypatch.setattr(lettura, "ATTESA_FILE", 400)
    monkeypatch.setattr(aperta, "_chiedi", lento)
    aperta.insieme("uno")
    for _ in range(300):
        with pytest.raises(lettori.ErroreLettura):
            aperta.leggi(b"x", "a.pdf")
    assert sum(attese) <= lettura.LENTEZZA + 5
    aperta.insieme("due")  # un altro messaggio non ne ha colpa
    with pytest.raises(lettori.ErroreLettura, match="lenta"):
        aperta.leggi(b"x", "a.pdf")
    assert attese[-1] == lettura.ATTESA_FILE


@pytest.mark.parametrize("secondi", [0.9, 1.2])
def test_tanti_allegati_svelti_non_toccano_il_tetto(aperta, monkeypatch, secondi):
    ora = [0.0]

    def svelto(*_):
        ora[0] += secondi
        return lettori.Letto("calla")
    monkeypatch.setattr(lettura.time, "monotonic", lambda: ora[0])
    monkeypatch.setattr(aperta, "_chiedi", svelto)
    assert all(aperta.leggi(b"x", "a.pdf").testo for _ in range(2000))
