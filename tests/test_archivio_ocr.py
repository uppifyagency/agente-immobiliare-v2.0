"""L'OCR: quello vero del sistema quando c'è, e un motore finto per i casi che quello vero non fa a comando."""
import io
import sys
from pathlib import Path

import pytest

from motore.archivio import aggiorna, indice, lettori, ocr
from motore.archivio.lettori import ErroreLettura
from tests import documenti_finti as finti
from tests.archivio_finto import Archivio, LetturaQui

FRASE = "Planimetria del magazzino\nSuperficie 145 metri"


@pytest.fixture(scope="module")
def motore():
    try:
        m = ocr.Motore()
    except ocr.OcrAssente:
        pytest.skip("su questo computer il motore OCR del sistema non c'è")
    yield m
    m.chiudi()


def immagine(m: ocr.Motore, contenuto: bytes, nome: str) -> str:
    lette: dict[int, str] = {}
    m.immagine(contenuto, nome, LetturaQui().immagini(contenuto), lette)
    return "\n\n".join(lette.values())


def pagine_pdf(m: ocr.Motore, contenuto: bytes, pagine: list[str], quali: tuple[int, ...]):
    lette: dict[int, str] = {}
    mancate = m.pagine_pdf(quali, lambda i: LetturaQui().disegna(contenuto, "a.pdf", i), lette)
    return [f"{pagina}\n{lette[i]}".strip() if i in lette else pagina for i, pagina in enumerate(pagine)], mancate


def legge(testo: str) -> bool:
    return "planimetria" in testo.lower() and "145" in testo


# --- motore vero: Vision su macOS, Windows.Media.Ocr su Windows ---

def test_vero_dice_la_lingua(motore):
    assert motore.lingua


@pytest.mark.parametrize("formato", ["PNG", "JPEG", "BMP", "WEBP"])
def test_vero_legge_un_immagine(motore, formato):
    assert legge(immagine(motore, finti.immagine(FRASE, formato), "a.img"))


def test_vero_raddrizza_una_foto_girata(motore):
    from PIL import Image
    girata = Image.open(io.BytesIO(finti.immagine(FRASE))).rotate(90, expand=True)
    exif = Image.Exif()
    exif[0x0112] = 6  # «ruotala di 90 gradi in senso orario»
    uscita = io.BytesIO()
    girata.save(uscita, "JPEG", exif=exif)
    assert legge(immagine(motore, uscita.getvalue(), "a.jpg"))


def test_vero_legge_ogni_pagina_di_un_tiff_e_il_nero_su_trasparente(motore):
    from PIL import Image
    prima, seconda = (Image.open(io.BytesIO(finti.immagine(t))) for t in (FRASE, "Seconda pagina ribes"))
    uscita = io.BytesIO()
    prima.save(uscita, "TIFF", save_all=True, append_images=[seconda])
    testo = immagine(motore, uscita.getvalue(), "a.tif")
    assert legge(testo) and "ribes" in testo.lower()
    trasparente = Image.new("RGBA", prima.size, (0, 0, 0, 0))
    trasparente.putalpha(prima.convert("L").point(lambda v: 255 - v))
    uscita = io.BytesIO()
    trasparente.save(uscita, "PNG")
    assert legge(immagine(motore, uscita.getvalue(), "a.png"))


def test_vero_legge_solo_le_pagine_chieste_di_un_pdf(motore):
    contenuto = finti.scansione(FRASE, "Seconda pagina ribes")
    pagine, mancate = pagine_pdf(motore, contenuto, ["testo di prima", "già letta"], (0,))
    assert mancate == {}
    assert pagine[0].startswith("testo di prima") and legge(pagine[0]) and pagine[1] == "già letta"


def test_vero_dopo_un_file_rovinato_continua(motore):
    with pytest.raises(ErroreLettura):
        immagine(motore, b"non e' un'immagine", "a.png")
    file = motore._provvisorio(".png")
    file.write_bytes(b"rotto")
    with pytest.raises(ErroreLettura):
        motore._leggi(file)
    assert legge(immagine(motore, finti.immagine(FRASE), "a.png"))


@pytest.mark.skipif(sys.platform != "darwin", reason="HEIC solo su macOS")
def test_vero_legge_heic(motore, tmp_path):
    import subprocess
    (tmp_path / "a.png").write_bytes(finti.immagine(FRASE))
    subprocess.run(["sips", "-s", "format", "heic", str(tmp_path / "a.png"), "--out", str(tmp_path / "a.heic")],
                   check=True, capture_output=True)
    assert legge(immagine(motore, (tmp_path / "a.heic").read_bytes(), "a.HEIC"))


def test_vero_dall_indice_alla_ricerca(motore, monkeypatch, tmp_path):
    class Acceso:
        def __call__(self):
            return self

        def __enter__(self):
            return motore

        def __exit__(self, *_):
            pass
    ar = Archivio(monkeypatch, tmp_path)
    ar.scrivi("scansione.pdf", finti.scansione(FRASE))
    ar.scrivi("firmata.pdf.p7m", finti.firmato(finti.scansione(FRASE)))
    ar.scrivi("foto.jpg", finti.immagine(FRASE, "JPEG"))
    monkeypatch.setattr(ocr, "Motore", Acceso())
    assert aggiorna.aggiorna(ar.a)["esito"] == "riuscito"
    assert ar.trova("planimetria 145") == ["firmata.pdf.p7m", "foto.jpg", "scansione.pdf"]
    voce = indice.cerca(ar.indice, "planimetria")["risultati"][0]["id"]
    assert legge(indice.leggi(ar.indice, voce)["testo"])


# --- motore finto ---

FINTO = r"""
import json, sys, time
print(json.dumps({"lingua": "it-IT"}), flush=True)
for riga in sys.stdin:
    dati = open(riga.strip(), "rb").read()
    if dati == b"cade":
        sys.exit(1)
    if dati == b"dorme":
        time.sleep(60)
    print("boh" if dati == b"strano" else json.dumps({"testo": "letto"}), flush=True)
"""


@pytest.fixture
def finto(monkeypatch):
    monkeypatch.setattr(ocr, "comando", lambda: [sys.executable, "-c", FINTO])
    monkeypatch.setattr(ocr, "ATTESA_PRIMA", 10)
    monkeypatch.setattr(ocr, "ATTESA_PAGINA", 1)
    with ocr.Motore() as m:
        yield m


@pytest.mark.parametrize("caso,errore", [(b"cade", "si è chiuso"), (b"dorme", "in tempo"), (b"strano", "non riconosciuta")])
def test_un_motore_che_cade_o_si_blocca_si_riaccende_da_solo(finto, caso, errore):
    file = finto._provvisorio(".png")
    file.write_bytes(b"prima pagina")
    assert finto._leggi(file) == "letto"
    file.write_bytes(caso)
    with pytest.raises(ErroreLettura, match=errore):
        finto._leggi(file)
    file.write_bytes(b"buono")
    assert finto._leggi(file) == "letto"


def test_la_prima_pagina_ha_piu_tempo(monkeypatch, tmp_path):
    lento = FINTO.replace("for riga in sys.stdin:", "for riga in sys.stdin:\n    time.sleep(1.5)")
    monkeypatch.setattr(ocr, "comando", lambda: [sys.executable, "-c", lento])
    monkeypatch.setattr(ocr, "ATTESA_PAGINA", 0.5)
    file = tmp_path / "a.png"
    file.write_bytes(b"x")
    with ocr.Motore() as m:
        assert m._leggi(file) == "letto"
        with pytest.raises(ErroreLettura, match="in tempo"):
            m._leggi(file)


def test_chiudere_spegne_il_processo_e_toglie_le_pagine(finto):
    processo, cartella = finto._processo, Path(finto._cartella.name)
    immagine(finto, finti.immagine("x"), "a.png")
    assert list(cartella.iterdir())
    finto.chiudi()
    assert processo.poll() is not None and not cartella.exists()


def test_un_motore_che_non_parte_lo_dice(monkeypatch):
    for argomenti, errore in ((["comando-che-non-esiste"], "non si avvia"),
                              ([sys.executable, "-c", "pass"], "non risponde"),
                              ([sys.executable, "-c", "print('{\"errore\": \"manca la lingua\"}')"], "manca la lingua")):
        monkeypatch.setattr(ocr, "comando", lambda: argomenti)
        with pytest.raises(ocr.OcrAssente, match=errore):
            ocr.Motore()


def test_un_francobollo_non_va_in_ocr(finto):
    from PIL import Image
    uscita = io.BytesIO()
    Image.new("RGB", (10, 10)).save(uscita, "PNG")
    assert immagine(finto, uscita.getvalue(), "a.png") == ""


def test_una_foto_girata_arriva_dritta_al_motore(finto):
    from PIL import Image
    exif = Image.Exif()
    exif[0x0112] = 6
    uscita = io.BytesIO()
    Image.new("RGB", (300, 100)).save(uscita, "JPEG", exif=exif)
    immagine(finto, uscita.getvalue(), "a.jpg")
    with Image.open(finto._provvisorio(".png")) as vista:
        assert vista.size == (100, 300)


def test_su_un_sistema_senza_ocr():
    with pytest.raises(ocr.OcrAssente, match="solo su macOS e Windows"):
        ocr.comando("linux")
    assert ocr.comando("win32")[-1] == "-Flusso"


def test_ogni_immagine_dichiarata_e_leggibile():
    assert set(lettori.IMMAGINI) <= set(lettori.LEGGIBILI)


def test_una_pagina_che_fa_cadere_il_motore_non_ferma_le_altre(finto, monkeypatch):
    vero, chieste = finto._leggi, []

    def leggi_pagina(file):
        chieste.append(1)
        if len(chieste) == 2:
            file.write_bytes(b"cade")
        return vero(file)
    monkeypatch.setattr(finto, "_leggi", leggi_pagina)
    testi, mancate = pagine_pdf(finto, finti.scansione("a", "b", "c"), ["", "sopra", ""], (0, 1, 2))
    assert testi == ["letto", "sopra", "letto"] and list(mancate) == [1] and isinstance(mancate[1], lettori.Passeggero)


def test_una_pagina_che_non_si_disegna_e_tra_le_mancate(finto):
    contenuto = finti.scansione("a", "b", "c").replace(b"20 0 R", b"77 0 R")
    assert pagine_pdf(finto, contenuto, ["", "", ""], (0, 1, 2))[0] == ["letto", "", "letto"]
    mancata = pagine_pdf(finto, contenuto, ["", "", ""], (0, 1, 2))[1]
    assert list(mancata) == [1] and not isinstance(mancata[1], lettori.Passeggero)  # riprovare non serve


def test_un_errore_del_motore_su_una_pagina_si_riprova_ma_il_motore_risponde(finto, monkeypatch):
    monkeypatch.setattr(finto, "_risposta", lambda attesa: {"errore": "immagine non analizzata"})
    mancata = pagine_pdf(finto, finti.scansione("a"), [""], (0,))[1][0]
    assert isinstance(mancata, lettori.DaRiprovare) and not isinstance(mancata, lettori.Passeggero)


def test_a_disco_pieno_la_pagina_si_riprova_e_le_altre_restano(finto, monkeypatch):
    vera, scritte = Path.write_bytes, []

    def write_bytes(self, contenuto):
        scritte.append(contenuto)
        if len(scritte) > 1:
            raise OSError(28, "disco pieno")
        return vera(self, contenuto)
    monkeypatch.setattr(Path, "write_bytes", write_bytes)
    lette: dict[int, str] = {}
    mancate = finto.pagine_pdf((0, 1), lambda i: b"pagina", lette)
    assert lette == {0: "letto"} and isinstance(mancate[1], lettori.DaRiprovare) and not isinstance(mancate[1], lettori.Passeggero)
    for nome in ("a.png", "a.heic") if sys.platform == "darwin" else ("a.png",):
        with pytest.raises(lettori.DaRiprovare):
            finto.immagine(b"x", nome, iter([(0, b"x")]), {})


def test_le_pagine_di_un_tiff_lette_prima_di_un_errore_restano(finto):
    def pagine():
        yield 0, b"uno"
        raise lettori.DaRiprovare("disco pieno")
    lette: dict[int, str] = {}
    with pytest.raises(lettori.DaRiprovare):
        finto.immagine(b"mai aperta", "a.tif", pagine(), lette)
    assert lette == {0: "letto"}


@pytest.mark.parametrize("guasto", [MemoryError(), OSError(28, "disco pieno")])
def test_un_guasto_del_momento_mentre_si_disegna_si_riprova(finto, monkeypatch, guasto):
    from PIL import Image

    def si_rompe(*_, **__):
        raise guasto
    monkeypatch.setattr(Image.Image, "save", si_rompe)
    contenuto = finti.componi(finti.pagina("", "Parole"))
    mancata = pagine_pdf(finto, contenuto, [""], (0,))[1][0]
    assert isinstance(mancata, lettori.DaRiprovare) and not isinstance(mancata, lettori.Passeggero)


@pytest.mark.parametrize("guasto,passa", [(MemoryError(), True), (OSError(28, "disco pieno"), True), (OSError("tagliata"), False)])
def test_un_guasto_del_momento_su_una_foto_si_riprova_e_una_foto_rovinata_no(finto, monkeypatch, guasto, passa):
    from PIL import Image

    def si_rompe(*_, **__):
        raise guasto
    foto = finti.immagine("x")
    monkeypatch.setattr(Image.Image, "save", si_rompe)
    with pytest.raises(ErroreLettura) as errore:
        immagine(finto, foto, "a.png")
    assert isinstance(errore.value, lettori.DaRiprovare) is passa


def test_la_pagina_si_disegna_grigia_a_200_dpi_e_mai_oltre_il_massimo(finto, monkeypatch):
    from PIL import Image
    viste = []

    def misura(file):
        with Image.open(file) as foglio:
            viste.append((foglio.mode, foglio.size, foglio.getextrema()[0] < 100))
        return ""
    monkeypatch.setattr(finto, "_leggi", misura)
    riga = "Parole scritte"
    contenuto = finti.componi(finti.pagina("", riga, misura=(720, 360)), finti.pagina("", riga, misura=(720, 360), voci="/Rotate 90"),
                              finti.pagina("0 0 3000 1500 re f", misura=(14400, 7200)))
    pagine_pdf(finto, contenuto, [""] * 3, (0, 1, 2))
    assert viste == [("L", (2000, 1000), True), ("L", (1000, 2000), True), ("L", (4000, 2000), True)]


def test_un_motore_che_non_risponde_non_fa_aspettare_ogni_pagina(finto, monkeypatch):
    chieste = []

    def muto(file):
        chieste.append(1)
        raise lettori.Passeggero("non risponde")
    monkeypatch.setattr(finto, "_leggi", muto)
    mancate = pagine_pdf(finto, finti.scansione(*"abcde"), [""] * 5, tuple(range(5)))[1]
    assert list(mancate) == [0, 1, 2, 3, 4] and all(isinstance(e, lettori.Passeggero) for e in mancate.values())
    assert len(chieste) == ocr.PAGINE_SENZA_RISPOSTA


def test_un_immagine_a_16_bit_non_diventa_bianca(finto):
    from PIL import Image
    uscita = io.BytesIO()
    Image.frombytes("I;16", (200, 100), (32768).to_bytes(2, "little") * 20000).save(uscita, "PNG")
    immagine(finto, uscita.getvalue(), "a.png")
    with Image.open(finto._provvisorio(".png")) as vista:
        assert vista.mode == "L" and 120 <= vista.getpixel((5, 5)) <= 136


def test_le_pagine_gia_preparate_altrove_vanno_al_motore_come_sono(finto, monkeypatch):
    viste = []
    monkeypatch.setattr(finto, "_leggi", lambda file: viste.append(file.read_bytes()) or "letto")

    def disegnata(numero):
        if numero == 1:
            raise ErroreLettura("rovinata")
        return b"pagina %d" % numero
    lette: dict[int, str] = {}
    finto.immagine(b"mai aperta", "a.tif", iter([(0, b"uno"), (2, b"due")]), lette)
    assert lette == {0: "letto", 2: "letto"}
    lette = {}
    mancate = finto.pagine_pdf((0, 1, 2), disegnata, lette)
    assert viste == [b"uno", b"due", b"pagina 0", b"pagina 2"] and lette == {0: "letto", 2: "letto"} and list(mancate) == [1]
