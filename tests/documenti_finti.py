"""Documenti e calendari inventati, creati al momento: nessun file di prova sta nel repository."""
import datetime as dt
import io
import zipfile
import zlib


def pagina(disegno: str = "", *righe: str, figura: bytes = b"", misura=(595, 842), voci: str = "", gruppo: int = 0) -> dict:
    """Una pagina per `componi`. `disegno` sono istruzioni PDF, `figura` una PNG che si disegna con /F1 Do,
    `gruppo` il numero di un Form XObject tra gli `altri`, con /G1 Do."""
    testo = "".join(f"BT /C1 12 Tf 60 {misura[1] - 80 - 16 * n} Td ({_pdf_testo(riga)}) Tj ET\n" for n, riga in enumerate(righe))
    return {"disegno": f"{disegno}\n{testo}", "figura": figura, "misura": misura, "voci": voci, "gruppo": gruppo}


def _pdf_testo(testo: str) -> str:
    return testo.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def _flusso(voci: str, dati: bytes) -> bytes:
    return f"<<{voci}/Length {len(dati)}>>\nstream\n".encode() + dati + b"\nendstream"


def componi(*pagine: dict, altri: dict[int, bytes] | None = None, catalogo: str = "", coda: str = "", comprimi: bool = False) -> bytes:
    """Un PDF scritto a mano: la pagina n è l'oggetto 10n, `altri` sono oggetti in più (da 1000). Il catalogo sta in fondo,
    così un file tagliato lo perde."""
    from PIL import Image
    oggetti = {3: b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>"}
    for n, p in enumerate(pagine, 1):
        figure = ""
        if p["figura"]:
            with Image.open(io.BytesIO(p["figura"])) as foto:
                grigia = foto.convert("L")
            oggetti[10 * n + 2] = _flusso(f"/Type/XObject/Subtype/Image/Width {grigia.width}/Height {grigia.height}/ColorSpace/DeviceGray"
                                          "/BitsPerComponent 8/Filter/FlateDecode", zlib.compress(grigia.tobytes()))
            figure = f"/F1 {10 * n + 2} 0 R"
        if p["gruppo"]:
            figure += f"/G1 {p['gruppo']} 0 R"
        dati = p["disegno"].encode("cp1252")
        oggetti[10 * n + 1] = _flusso("/Filter/FlateDecode", zlib.compress(dati)) if comprimi else _flusso("", dati)
        oggetti[10 * n] = (f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 {p['misura'][0]} {p['misura'][1]}]/Contents {10 * n + 1} 0 R"
                           f"/Resources<</Font<</C1 3 0 R>>/XObject<<{figure}>>>>{p['voci']}>>").encode()
    oggetti |= altri or {}
    oggetti[2] = f"<</Type/Pages/Count {len(pagine)}/Kids[{' '.join(f'{10 * n} 0 R' for n in range(1, len(pagine) + 1))}]>>".encode()
    oggetti[1] = f"<</Type/Catalog/Pages 2 0 R{catalogo}>>".encode()
    uscita, posti = b"%PDF-1.7\n", {}
    for n, corpo in oggetti.items():
        posti[n] = len(uscita)
        uscita += b"%d 0 obj\n%s\nendobj\n" % (n, corpo)
    indice = "".join(f"{n} 1\n{posto:010} 00000 n \n" for n, posto in sorted(posti.items()))
    return uscita + (f"xref\n0 1\n0000000000 65535 f \n{indice}trailer\n<</Size {max(posti) + 1}/Root 1 0 R{coda}>>\n"
                     f"startxref\n{len(uscita)}\n%%EOF\n").encode()


def commentato(riga: str, *commenti: str, catalogo: str = "", altri: dict[int, bytes] | None = None) -> bytes:
    """Una riga di testo e i commenti, da 1000 in su."""
    voci = {1000 + n: c.encode() for n, c in enumerate(commenti)}
    return componi(pagina("", riga, voci=f"/Annots[{' '.join(f'{n} 0 R' for n in voci)}]"), altri=voci | (altri or {}), catalogo=catalogo)


def aspetto(testo: str) -> dict[int, bytes]:
    """Il disegno di un campo o di un timbro, da indicare con /AP<</N 2000 0 R>>."""
    return {2000: _flusso("/Type/XObject/Subtype/Form/BBox[0 0 240 20]/Resources<</Font<</C1 3 0 R>>>>",
                          f"/Tx BMC BT /C1 12 Tf 2 5 Td ({testo}) Tj ET EMC".encode())}


def modulo(riga: str, valore: str, con_aspetto: bool = True) -> bytes:
    """Un modulo con un campo compilato. Certi programmi salvano il valore e lasciano il disegno a chi apre il file."""
    campo = (f"<</Type/Annot/Subtype/Widget/FT/Tx/T(campo)/V({valore})/DA(/C1 12 Tf 0 g)/Rect[60 600 300 620]/F 4/P 10 0 R"
             f"{'/AP<</N 2000 0 R>>' if con_aspetto else ''}>>")
    return commentato(riga, campo, altri=aspetto(valore) if con_aspetto else {}, catalogo=(
        "/AcroForm<</Fields[1000 0 R]/NeedAppearances true/DA(/C1 12 Tf 0 g)/DR<</Font<</C1 3 0 R>>>>>>"))


def pdf(*pagine: str) -> bytes:
    """Un PDF con testo vero, una stringa per pagina."""
    return componi(*(pagina("", *testo.split("\n")) for testo in pagine))


def pdf_con_password() -> bytes:
    """Le impronte della password sono a caso: nessuna lo apre, e per chi legge è un PDF protetto."""
    return componi(pagina("", "Segreto"), altri={1000: f"<</Filter/Standard/V 1/R 2/P -4/O<{'1a' * 32}>/U<{'2b' * 32}>>>".encode()},
                   coda=f"/Encrypt 1000 0 R/ID[<{'3c' * 16}><{'3c' * 16}>]")


def immagine(testo: str, formato: str = "PNG", **opzioni) -> bytes:
    """Una pagina bianca con il testo scritto a pixel: per leggerla serve l'OCR."""
    from PIL import Image, ImageDraw, ImageFont
    foglio = Image.new("RGB", (1400, 700), "white")
    ImageDraw.Draw(foglio).multiline_text((80, 80), testo, fill="black", font=ImageFont.load_default(size=52), spacing=30)
    uscita = io.BytesIO()
    foglio.save(uscita, formato, **opzioni)
    return uscita.getvalue()


def scansita(testo: str, testo_sopra: str = "") -> dict:
    """Una pagina fatta di una sola immagine, come esce da uno scanner. `testo_sopra` è una riga di testo vero."""
    sopra = f"BT /C1 8 Tf 20 10 Td ({_pdf_testo(testo_sopra)}) Tj ET" if testo_sopra else ""
    return pagina(f"q 700 0 0 350 0 0 cm /F1 Do Q {sopra}", figura=immagine(testo), misura=(700, 350))


def scansione(*pagine: str, testo_sopra: str = "") -> bytes:
    return componi(*(scansita(testo, testo_sopra) for testo in pagine))


def zippato(**parti: str) -> bytes:
    uscita = io.BytesIO()
    with zipfile.ZipFile(uscita, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, testo in parti.items():
            z.writestr(nome, testo)
    return uscita.getvalue()


def docx(*paragrafi: str, **altre_parti: str) -> bytes:
    """Ogni parola è divisa su due nodi, come fa Word dopo una correzione."""
    def nodi(testo):
        meta = len(testo) // 2
        return f'<w:r><w:t xml:space="preserve">{testo[:meta]}</w:t></w:r><w:r><w:t xml:space="preserve">{testo[meta:]}</w:t></w:r>'
    corpo = "".join(f"<w:p>{nodi(p)}</w:p>" for p in paragrafi)
    return zippato(**{"[Content_Types].xml": "<Types/>",
                      "word/document.xml": f'<w:document xmlns:w="urn:w"><w:body>{corpo}</w:body></w:document>'}, **altre_parti)


def xlsx(fogli: dict[str, list[list]]) -> bytes:
    import openpyxl
    libro = openpyxl.Workbook()
    libro.remove(libro.active)
    for nome, righe in fogli.items():
        foglio = libro.create_sheet(nome)
        for riga in righe:
            foglio.append(riga)
    uscita = io.BytesIO()
    libro.save(uscita)
    return uscita.getvalue()


# --- busta di una firma digitale ---

def _der(tag: int, contenuto: bytes) -> bytes:
    n = len(contenuto)
    lunghezza = bytes([n]) if n < 128 else bytes([0x80 | (n.bit_length() + 7) // 8]) + n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([tag]) + lunghezza + contenuto


def firmato(documento: bytes | None, a_pezzi: bool = False) -> bytes:
    """Una busta CMS SignedData senza firme vere. Con `a_pezzi` il documento è diviso e le lunghezze sono indefinite."""
    oid = lambda ultimo: _der(0x06, bytes([0x2A, 0x86, 0x48, 0x86, 0xF7, 0x0D, 0x01, 0x07, ultimo]))  # noqa: E731
    contenuto = b""
    if documento is not None and a_pezzi:
        pezzi = b"".join(_der(0x04, documento[i:i + 1000]) for i in range(0, len(documento), 1000))
        contenuto = b"\xa0\x80\x24\x80" + pezzi + b"\0\0\0\0"
    elif documento is not None:
        contenuto = _der(0xA0, _der(0x04, documento))
    dati = _der(0x02, b"\x01") + _der(0x31, b"") + _der(0x30, oid(1) + contenuto) + _der(0x31, b"")
    if a_pezzi:
        return b"\x30\x80" + oid(2) + b"\xa0\x80" + _der(0x30, dati) + b"\0\0\0\0"
    return _der(0x30, oid(2) + _der(0xA0, _der(0x30, dati)))


# --- calendari ---

def ora(m: dt.datetime, zulu: bool = False) -> str:
    return m.strftime("%Y%m%dT%H%M%S") + ("Z" if zulu else "")


def giorno(d: dt.date) -> str:
    return d.strftime("%Y%m%d")


def evento(uid: str, titolo: str, inizio: dt.datetime | dt.date, fine=None, *righe: str) -> str:
    def data(nome, v):
        return f"{nome}:{ora(v)}" if isinstance(v, dt.datetime) else f"{nome};VALUE=DATE:{giorno(v)}"
    voci = ["BEGIN:VEVENT", f"UID:{uid}", f"SUMMARY:{titolo}", data("DTSTART", inizio)]
    voci += [data("DTEND", fine)] if fine else []
    return "\r\n".join([*voci, *righe, "END:VEVENT"])


def calendario(*eventi: str) -> str:
    return "\r\n".join(["BEGIN:VCALENDAR", "VERSION:2.0", *eventi, "END:VCALENDAR", ""])
