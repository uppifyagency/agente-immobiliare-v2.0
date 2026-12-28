"""Il testo dentro ogni formato. I file si creano qui."""
import base64
import datetime as dt

import pytest

from motore.archivio import lettori
from motore.archivio.lettori import ErroreLettura, Protetto, leggi
from tests import documenti_finti as finti


def test_pdf_con_testo_non_chiede_l_ocr():
    letto = leggi(finti.pdf("Contratto di prova per il quadrilocale", "Seconda pagina con altre parole di prova"), "a.PDF")
    assert "quadrilocale" in letto.testo and "Seconda pagina" in letto.testo and letto.pagine_ocr == ()


SCRITTA = "Una pagina scritta al computer, con parole a sufficienza"


def test_pdf_misto_manda_in_ocr_solo_le_pagine_scansionate():
    contenuto = finti.componi(finti.pagina("", SCRITTA), finti.scansita("Pagina passata dallo scanner"), finti.pagina())
    assert leggi(contenuto, "misto.pdf").pagine_ocr == (1,)  # l'ultima è bianca: niente da leggere


def test_una_pagina_di_soli_tratti_va_in_ocr():
    assert leggi(finti.componi(finti.pagina("60 60 m 200 300 l S")), "a.pdf").pagine_ocr == (0,)


def test_pdf_tiene_accenti_a_capo_e_trattini_di_fine_riga():
    letto = leggi(finti.pdf("La città è così: 12 € e 3 m²\nSi vende un bell'appar-\ntamento, da 100-\n200 mila"), "a.pdf")
    assert letto.testo == "La città è così: 12 € e 3 m²\nSi vende un bell'appar-\ntamento, da 100-\n200 mila"


@pytest.mark.parametrize("gradi", [0, 90, 180, 270])
def test_una_pagina_girata_tiene_l_ordine_delle_righe(gradi):
    contenuto = finti.componi(finti.pagina("", "Prima riga in alto", "Seconda riga sotto", "Terza riga in fondo", voci=f"/Rotate {gradi}"))
    assert leggi(contenuto, "a.pdf").testo.splitlines() == ["Prima riga in alto", "Seconda riga sotto", "Terza riga in fondo"]


def test_le_righe_scritte_in_verticale_non_si_attaccano():
    righe = "".join(f"BT /C1 9 Tf 0 1 -1 0 {80 + 20 * n} 60 Tm (Riga numero {n} con altre parole in fondo) Tj ET\n" for n in range(6))
    assert "fondoRiga" not in leggi(finti.componi(finti.pagina(righe, voci="/Rotate 90")), "a.pdf").testo


@pytest.mark.parametrize("con_aspetto", [True, False])
def test_i_campi_compilati_di_un_modulo_si_leggono(con_aspetto):
    testo = leggi(finti.modulo(SCRITTA, "Ribes compilato", con_aspetto), "a.pdf").testo
    assert SCRITTA in testo and "Ribes compilato" in testo


def test_un_timbro_messo_come_commento_si_legge():
    timbro = "<</Type/Annot/Subtype/Stamp/Rect[60 600 300 620]/F 4/AP<</N 2000 0 R>>>>"
    assert "Ribes compilato" in leggi(finti.commentato(SCRITTA, timbro, altri=finti.aspetto("Ribes compilato")), "a.pdf").testo


def test_una_nota_di_testo_senza_disegno_si_legge():
    nota = "<</Type/Annot/Subtype/FreeText/Rect[60 600 300 640]/F 4/DA(/Helv 12 Tf 0 g)/Contents(Ribes a margine)>>"
    assert "Ribes a margine" in leggi(finti.commentato(SCRITTA, nota), "a.pdf").testo


def test_uno_sfondo_colorato_non_e_una_scansione():
    assert leggi(finti.componi(finti.pagina("0.9 g 0 0 595 842 re f 0 g", SCRITTA)), "a.pdf").pagine_ocr == ()


def test_una_scansione_che_ha_gia_il_suo_testo_non_va_in_ocr():
    foglio = finti.pagina("q 595 0 0 842 0 0 cm /F1 Do Q", *["Testo riconosciuto dallo scanner"] * 10, figura=finti.immagine("x"))
    assert leggi(finti.componi(foglio), "a.pdf").pagine_ocr == ()


def test_un_immagine_dentro_un_gruppo_conta_per_quanto_occupa_sulla_pagina():
    def con_lato(lato):  # l'immagine riempie il gruppo, 100 per 100, e il gruppo si disegna grande `lato`
        pagina = finti.pagina(f"q {lato / 100} 0 0 {lato / 100} 0 0 cm /G1 Do Q", SCRITTA, figura=finti.immagine("x"),
                              misura=(500, 500), gruppo=1000)
        return finti.componi(pagina, altri={1000: finti._flusso(
            "/Type/XObject/Subtype/Form/BBox[0 0 100 100]/Resources<</XObject<</F1 12 0 R>>>>", b"q 100 0 0 100 0 0 cm /F1 Do Q")})
    assert [leggi(con_lato(lato), "a.pdf").pagine_ocr for lato in (500, 200)] == [(0,), ()]


def test_il_testo_fuori_dal_ritaglio_si_tiene_ma_non_evita_l_ocr():
    fuori = ["Parole nascoste sotto il bordo della pagina ritagliata"] * 10  # più di TESTO_DI_CORNICE
    contenuto = finti.componi(finti.pagina("q 595 0 0 842 0 0 cm /F1 Do Q", *fuori, figura=finti.immagine("x"), voci="/CropBox[0 0 595 400]"))
    letto = leggi(contenuto, "a.pdf")
    assert "Parole nascoste" in letto.testo and letto.pagine_ocr == (0,)


def test_una_scansione_con_una_riga_di_testo_sopra_va_in_ocr():
    contenuto = finti.scansione("Pagina passata dallo scanner", testo_sopra="Documento ricevuto e protocollato in ufficio, pagina uno")
    letto = leggi(contenuto, "a.pdf")
    assert "protocollato" in letto.testo and letto.pagine_ocr == (0,)


def test_pdf_con_password_e_pdf_rovinato():
    with pytest.raises(Protetto, match="password"):
        leggi(finti.pdf_con_password(), "a.pdf")
    with pytest.raises(ErroreLettura, match="rovinato"):
        leggi(b"non sono un pdf", "a.pdf")


TRE = [f"{SCRITTA}, foglio {n}" for n in ("uno", "due", "tre")]


@pytest.mark.parametrize("taglio, fogli", [
    (b"\nxref\n", ["uno", "due", "tre"]),          # manca solo l'indice in fondo
    (b"2 0 obj", ["uno", "due", "tre"]),           # mancano anche il catalogo e l'albero delle pagine
    (b"31 0 obj", ["uno", "due"])])                # manca anche la terza pagina
def test_un_pdf_interrotto_da_quello_che_e_rimasto(taglio, fogli):
    contenuto = finti.pdf(*TRE)
    letto = leggi(contenuto[:contenuto.rindex(taglio)], "a.pdf")
    assert [n for n in ("uno", "due", "tre") if f"foglio {n}" in letto.testo] == fogli
    assert letto.manca == lettori.INTERROTTO  # e lo dice


def test_un_pdf_interrotto_dentro_un_flusso_da_le_pagine_prima():
    contenuto = finti.componi(*(finti.pagina("", riga) for riga in TRE), comprimi=True)
    testo = leggi(contenuto[:contenuto.index(b"stream", contenuto.index(b"31 0 obj")) + 20], "a.pdf").testo
    assert "foglio uno" in testo and "foglio due" in testo


def test_un_pdf_senza_indice_tiene_l_ordine_delle_pagine_e_salta_quelle_perse():
    contenuto = finti.pdf(*TRE).replace(b"[10 0 R 20 0 R 30 0 R]", b"[77 0 R 30 0 R 10 0 R]")
    letto = leggi(contenuto[:contenuto.rindex(b"\nxref\n")], "a.pdf")
    assert letto.testo.index("foglio tre") < letto.testo.index("foglio uno")
    assert letto.manca == f"{lettori.INTERROTTO}; non si aprono le pagine 1"


def test_un_pdf_interrotto_che_pdfium_ricostruisce_da_solo_lo_dice():
    contenuto = finti.pdf(*TRE)
    intero = contenuto + b"\n% 12 objects\n" + b"\0" * 5000  # qualche programma lascia una coda
    aggiornato = contenuto + b"40 0 obj\n<</Type/Annot"  # il taglio è in un'aggiunta fatta dopo
    assert [leggi(c, "a.pdf").manca for c in (contenuto, intero, aggiornato)] == ["", "", lettori.INTERROTTO]


def test_la_ricostruzione_trova_anche_una_pagina_con_tante_voci_prima_del_tipo():
    lunga = finti.pdf(*TRE).replace(b"20 0 obj\n<<", b"20 0 obj\n<</Prima[" + b"(voce) " * 1500 + b"]")
    testo = leggi(lunga[:lunga.rindex(b"2 0 obj")], "a.pdf").testo
    assert [n for n in ("uno", "due", "tre") if f"foglio {n}" in testo] == ["uno", "due", "tre"]


def test_la_parola_encrypt_nel_testo_non_fa_credere_il_file_cifrato():
    contenuto = finti.pdf("Il manuale spiega la voce /Encrypt e altre parole")
    assert "manuale" in leggi(contenuto[:contenuto.rindex(b"\nxref\n")], "a.pdf").testo


def test_un_pdf_con_altri_byte_davanti_si_legge():
    assert "foglio uno" in leggi(b"x" * 3000 + finti.pdf(*TRE), "a.pdf").testo


def test_un_pdf_interrotto_senza_contenuto_o_cifrato_e_rovinato_non_vuoto():
    vuoto = finti.pdf(SCRITTA).replace(b"/Contents 11 0 R", b"/Contents 99 0 R")  # resta la pagina, il contenuto no
    cifrato = finti.pdf_con_password()
    for contenuto in (vuoto[:vuoto.rindex(b"\nxref\n")], cifrato[:cifrato.index(b"\nxref\n")] + b"\ntrailer<</Encrypt 1000 0 R"):
        with pytest.raises(ErroreLettura, match="rovinato"):
            leggi(contenuto, "a.pdf")


def test_una_pagina_che_non_si_apre_non_ferma_le_altre():
    contenuto = finti.pdf(*TRE).replace(b"[10 0 R 20 0 R", b"[10 0 R 77 0 R")
    letto = leggi(contenuto, "a.pdf")
    assert "foglio uno" in letto.testo and "foglio tre" in letto.testo
    assert letto.pagine_ocr == () and letto.manca == "non si aprono le pagine 2"


def test_un_pdf_di_cui_non_si_apre_nessuna_pagina_e_rovinato():
    with pytest.raises(ErroreLettura, match="rovinato"):
        leggi(finti.pdf("Una").replace(b"[10 0 R]", b"[77 0 R]"), "a.pdf")


def test_docx_ricompone_le_parole_divise_e_legge_note_e_intestazioni():
    contenuto = finti.docx("Caparra confirmatoria", "Consegna delle chiavi", **{
        "word/header1.xml": '<w:hdr xmlns:w="urn:w"><w:p><w:r><w:t>Intestazione</w:t></w:r></w:p></w:hdr>',
        "word/footnotes.xml": '<w:f xmlns:w="urn:w"><w:p><w:r><w:t>Postilla</w:t><w:tab/><w:t>finale</w:t></w:r>'
                              "<w:r><w:delText>cancellato</w:delText></w:r></w:p></w:f>"})
    assert leggi(contenuto, "a.docx").testo.splitlines() == [
        "Caparra confirmatoria", "Consegna delle chiavi", "Postilla finale", "Intestazione"]


def test_pptx_nell_ordine_delle_diapositive():
    def diapositiva(t):
        return f'<p:sld xmlns:p="urn:p" xmlns:a="urn:a"><a:p><a:r><a:t>{t}</a:t></a:r></a:p></p:sld>'
    contenuto = finti.zippato(**{f"ppt/slides/slide{n}.xml": diapositiva(f"Diapositiva {n}") for n in (10, 2, 1)})
    assert leggi(contenuto, "a.pptx").testo.splitlines() == ["Diapositiva 1", "Diapositiva 2", "Diapositiva 10"]


def test_opendocument_tiene_il_testo_dentro_e_dopo_gli_stili():
    corpo = ('<o:d xmlns:o="urn:o" xmlns:text="urn:t"><o:meta>fuori</o:meta><text:h>Titolo</text:h>'
             "<text:p>Prima <text:span>in gras</text:span>setto<text:s/>dopo</text:p></o:d>")
    assert leggi(finti.zippato(**{"content.xml": corpo}), "a.odt").testo.splitlines() == ["Titolo", "Prima in grassetto dopo"]


def test_xlsx_legge_valori_date_e_nomi_dei_fogli_senza_numeri_estranei():
    contenuto = finti.xlsx({"Scadenze": [["Pratica", "Data", "Importo"], ["Lavanda", dt.datetime(2031, 5, 7), 1250.0]],
                            "Vuoto": [], "Note": [[None, "girasole"]]})
    assert leggi(contenuto, "a.xlsx").testo.splitlines() == [
        "Scadenze", "Pratica | Data | Importo", "Lavanda | 07/05/2031 | 1250", "Vuoto", "Note", "girasole"]


@pytest.mark.parametrize("nome", ["a.docx", "a.xlsx", "a.odt", "a.pptx"])
def test_office_con_password_e_rovinato(nome):
    with pytest.raises(Protetto):
        leggi(lettori.OLE + b"\0" * 100, nome)
    with pytest.raises(ErroreLettura, match="rovinato"):
        leggi(b"PK rotto", nome)


def test_un_archivio_che_si_gonfia_troppo_si_rifiuta(monkeypatch):
    monkeypatch.setattr(lettori, "MASSIMO_ESTRATTO", 1000)
    with pytest.raises(ErroreLettura, match="troppo grande"):
        leggi(finti.docx("x" * 5000), "a.docx")


@pytest.mark.parametrize("codifica", ["utf-8", "utf-8-sig", "utf-16", "cp1252"])
def test_testo_in_ogni_codifica(codifica):
    assert leggi("Perché così è già".encode(codifica), "a.txt").testo == "Perché così è già"


def test_rtf_accenti_unicode_e_parti_nascoste():
    rtf = (rb"{\rtf1\ansi{\fonttbl{\f0 Arial;}}{\*\generator Scrittore;}\f0 Citt\'e0 e perch\u233?\par "
           rb"Prezzo in \u8364\'80 \{netto\}\par}")
    assert leggi(rtf, "a.rtf").testo.splitlines() == ["Città e perché", "Prezzo in € {netto}"]


def test_html_senza_script():
    assert leggi(b"<style>p{}</style><h1>Titolo</h1><script>var x</script><p>Uno &amp; due</p>", "a.html").testo == "Titolo\nUno & due"


def test_eml_con_oggetto_corpo_e_allegati():
    from email.message import EmailMessage
    m = EmailMessage()
    m["Subject"], m["From"], m["To"] = "Visita confermata", "anna@example.org", "luca@example.org"
    m.set_content("Ci vediamo in piazza.")
    m.add_attachment(b"x", maintype="application", subtype="pdf", filename="piantina.pdf")
    testo = leggi(m.as_bytes(), "a.eml").testo
    assert all(x in testo for x in ("Visita confermata", "anna@example.org", "piantina.pdf", "Ci vediamo in piazza."))


@pytest.mark.parametrize("a_pezzi", [False, True])
@pytest.mark.parametrize("in_base64", [False, True])
def test_un_file_firmato_si_legge_senza_la_busta(a_pezzi, in_base64):
    documento = finti.pdf("Atto firmato con tulipano e altre parole di prova")
    busta = finti.firmato(documento, a_pezzi)
    if in_base64:
        busta = b"-----BEGIN PKCS7-----\n" + base64.encodebytes(busta) + b"-----END PKCS7-----\n"
    assert lettori.apri_firmato(busta, "atto.pdf.p7m") == (documento, ".pdf")
    assert "tulipano" in leggi(busta, "atto.p7m").testo


def test_due_firme_una_dentro_l_altra():
    documento = finti.docx("Doppia firma")
    assert leggi(finti.firmato(finti.firmato(documento)), "a.docx.p7m.p7m").testo == "Doppia firma"


@pytest.mark.parametrize("busta", [finti.firmato(None), finti.firmato(b"x" * 500)[:200], b"\x30", b"testo qualunque"])
def test_una_busta_senza_documento_o_rovinata_lo_dice(busta):
    with pytest.raises(ErroreLettura, match="firma"):
        leggi(busta, "a.pdf.p7m")


def test_un_testo_troppo_lungo_si_dichiara_a_meta(monkeypatch):
    monkeypatch.setattr(lettori, "MASSIMO_TESTO", 10)
    for contenuto, nome in ((b"primula e altro ancora", "a.txt"), (finti.pdf("Una pagina scritta con parole a sufficienza"), "a.pdf")):
        letto = leggi(contenuto, nome)
        assert len(letto.testo) == 10 and letto.manca == lettori.TROPPO_LUNGO
    assert leggi(b"primula", "a.txt").manca == ""


def test_docx_con_la_parte_principale_numerata():
    corpo = '<w:document xmlns:w="urn:w"><w:p><w:r><w:t>Capitolato</w:t></w:r></w:p></w:document>'
    assert leggi(finti.zippato(**{"word/document2.xml": corpo}), "a.docx").testo == "Capitolato"
