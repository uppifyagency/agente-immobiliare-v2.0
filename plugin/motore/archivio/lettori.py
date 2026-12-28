"""Il testo dentro un file, senza AI e senza rete: PDF, Office, OpenDocument, testo, RTF, HTML, .eml, file firmati .p7m.

    letto = leggi(contenuto, "contratto.pdf")   # Letto(testo, pagine_ocr), oppure ErroreLettura / Protetto

Le pagine PDF senza un testo utile finiscono in `pagine_ocr`: il testo lo mette poi ocr.py.
"""
import base64
import binascii
import datetime
import email
import email.policy
import io
import re
import warnings
import xml.etree.ElementTree as ET
import zipfile
from contextlib import closing
from dataclasses import dataclass
from html.parser import HTMLParser

VERSIONE = 1  # da alzare quando un lettore migliora: il prossimo aggiornamento rilegge i documenti

FOGLI = (".xlsx", ".xlsm")
XML_IN_ZIP = (".docx", ".docm", ".pptx", ".pptm", ".odt", ".ods", ".odp")
TESTO = (".txt", ".csv", ".md", ".log")
IMMAGINI = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".gif", ".webp", ".heic")
LEGGIBILI = {".pdf", ".p7m", ".rtf", ".html", ".htm", ".eml", *FOGLI, *XML_IN_ZIP, *TESTO, *IMMAGINI}
# Documenti che qui non si leggono: si segnalano, il nome si trova lo stesso.
NON_LETTI = {".doc", ".xls", ".ppt", ".xlsb", ".msg", ".pages", ".numbers", ".key", ".wps", ".wpd", ".xps"}

MASSIMO_ESTRATTO = 300 * 1024 * 1024   # byte di un file Office aperto
MASSIMO_TESTO = 5_000_000              # caratteri per documento
POCO_TESTO = 30                        # sotto, una pagina con un disegno è una scansione
TESTO_DI_CORNICE = 250                 # sotto, una pagina coperta da un'immagine ha solo intestazione o numero
TROPPO_LUNGO = "troppo lungo: letta solo la prima parte"
INTERROTTO = "PDF interrotto o rovinato: possono mancare delle pagine"
OLE = b"\xd0\xcf\x11\xe0"              # contenitore dei vecchi Office, e dei nuovi con password


class ErroreLettura(ValueError):
    """Il testo dice il motivo, mai il contenuto."""


class Protetto(ErroreLettura):
    pass


class DaRiprovare(ErroreLettura):
    """Può essere un guasto del momento: memoria, disco, un errore dell'OCR su una pagina."""


class Passeggero(DaRiprovare):
    """Il file non c'entra: il motore OCR non ha risposto o si è chiuso. Dopo qualche file così il giro smette."""


@dataclass(frozen=True)
class Letto:
    testo: str
    pagine_ocr: tuple[int, ...] = ()
    manca: str = ""  # cosa non si è potuto leggere


def leggi(contenuto: bytes, nome: str) -> Letto:
    contenuto, estensione = apri_firmato(contenuto, nome)
    if estensione == ".pdf":
        pagine, da_ocr, manca = pagine_pdf(contenuto)
        testo = "\n\n".join(pagine)
        return Letto(testo[:MASSIMO_TESTO], tuple(da_ocr), manca or _troppo_lungo(testo))
    if estensione in FOGLI:
        testo = _foglio(_office(contenuto))
    elif estensione in XML_IN_ZIP:
        testo = _xml_in_zip(_office(contenuto), estensione)
    elif estensione == ".rtf":
        testo = _rtf(contenuto)
    elif estensione in (".html", ".htm"):
        testo = _html(_decodifica(contenuto))
    elif estensione == ".eml":
        testo = _eml(contenuto)
    elif estensione in TESTO:
        testo = _decodifica(contenuto)
    else:
        raise ErroreLettura(f"formato {estensione or 'senza estensione'} non letto")
    return Letto(testo[:MASSIMO_TESTO], manca=_troppo_lungo(testo))


def _troppo_lungo(testo: str) -> str:
    return TROPPO_LUNGO if len(testo) > MASSIMO_TESTO else ""


def _decodifica(b: bytes) -> str:
    if b.startswith((b"\xff\xfe", b"\xfe\xff")):
        return b.decode("utf-16", "replace")
    try:
        return b.decode("utf-8-sig")
    except UnicodeDecodeError:
        return b.decode("cp1252", "replace")


# --- PDF ---

def apri_pdf(contenuto: bytes):
    """(documento, se può mancarne una parte). Il documento va chiuso. PDFium non regge più thread insieme: chi legge i
    PDF lo fa da uno solo."""
    import pypdfium2
    for ricostruito in (False, True):
        try:
            byte = _con_indice(contenuto) if ricostruito else contenuto
            documento = pypdfium2.PdfDocument(byte)
        except pypdfium2.PdfiumError as errore:
            if errore.err_code in (pypdfium2.raw.FPDF_ERR_PASSWORD, pypdfium2.raw.FPDF_ERR_SECURITY):
                raise Protetto("PDF con password") from None
            continue
        if len(documento) and not (ricostruito and _senza_contenuto(byte)):
            documento.init_forms()  # prepara il disegno dei campi compilati che ne sono privi
            return documento, ricostruito or _interrotto(contenuto)
        documento.close()
    raise ErroreLettura("PDF rovinato")


def _interrotto(b: bytes) -> bool:
    """Dopo l'indice in fondo non ci sono altri oggetti: se ci sono, o se l'indice manca, il file è stato tagliato.
    PDFium in certi casi lo ricostruisce da solo, senza dirlo."""
    return re.search(rb"\d\s+\d+\s+obj\b", b[max(b.rfind(b"startxref"), 0):]) is not None


def _senza_contenuto(contenuto: bytes) -> bool:
    """Di un PDF interrotto possono restare solo pagine vuote: non è un documento letto, è un documento perso."""
    # Si guarda su una copia: dopo una pagina che non si apre, PDFium può sbagliare a riaprire quelle già viste.
    from pypdfium2 import PdfDocument, PdfiumError
    with closing(PdfDocument(contenuto)) as documento:
        for i in range(len(documento)):
            try:
                with closing(documento[i]) as pagina:
                    if next(pagina.get_objects(), None):
                        return False
            except PdfiumError:
                pass
    return True


def _con_indice(b: bytes) -> bytes:
    """Un PDF interrotto a metà o senza l'indice in fondo: PDFium lo ricostruisce, ma va detto dove comincia l'albero
    delle pagine. Se si è perso anche quello, si fa un elenco delle pagine rimaste, nell'ordine del file."""
    # Cifrato: senza l'indice di prima manca la chiave, e il testo uscirebbe cifrato.
    if re.search(rb"/Encrypt\s*(\d+\s+\d+\s+R|<<)", b):
        raise ErroreLettura("PDF rovinato")
    # Davanti: l'intestazione può mancare o essere lontana dall'inizio. In fondo: il taglio può cadere dentro un flusso,
    # che si mangerebbe le righe aggiunte sotto.
    b = b"%PDF-1.7\n" + b + b"\nendstream\nendobj\n"
    catalogo = _oggetti(b, rb"/Type\s*/Catalog\b")
    if catalogo:
        radice = catalogo[-1]
    else:
        pagine = _oggetti(b, rb"/Type\s*/Page\b")
        if not pagine:
            raise ErroreLettura("PDF rovinato")
        libero = max(int(n) for n in re.findall(rb"\b(\d{1,7})\s+\d+\s+obj\b", b)) + 1
        radice = b"%d 0" % libero
        b += (b"%d 0 obj\n<</Type/Catalog/Pages %d 0 R>>\nendobj\n%d 0 obj\n<</Type/Pages/Count %d/Kids[%s]>>\nendobj\n"
              % (libero, libero + 1, libero + 1, len(pagine), b" ".join(p + b" R" for p in pagine)))
    return b + b"trailer\n<</Root %s R>>\nstartxref\n0\n%%%%EOF\n" % radice


def _oggetti(b: bytes, tipo: bytes) -> list[bytes]:
    """«numero generazione» degli oggetti di quel tipo, una volta sola, nell'ordine del file."""
    trovati, oggetto = {}, None
    for m in re.finditer(rb"\b(\d{1,7}\s+\d+)\s+obj\b|" + tipo, b):
        if m[1]:
            oggetto = b" ".join(m[1].split())
        elif oggetto:
            trovati[oggetto] = None
    return list(trovati)


def apri_pagina(documento, numero: int):
    """La pagina con i campi dei moduli, i timbri e i commenti dentro il disegno: PDFium da solo non li mette nel testo."""
    from pypdfium2 import raw
    pagina = documento[numero]
    if raw.FPDFPage_GetAnnotCount(pagina) > 0:
        pagina.render(scale=0.02)  # prepara il disegno dei commenti che ne sono privi
        if raw.FPDFPage_Flatten(pagina, raw.FLAT_NORMALDISPLAY) == raw.FLATTEN_SUCCESS:
            pagina.close()
            pagina = documento[numero]
    return pagina


def pagine_pdf(contenuto: bytes) -> tuple[list[str], list[int], str]:
    """Il testo di ogni pagina, i numeri (da 0) di quelle da passare in OCR, e cosa manca."""
    from pypdfium2 import PdfiumError
    pagine, da_ocr, rovinate = [], [], []
    documento, interrotto = apri_pdf(contenuto)
    with closing(documento):
        for i in range(len(documento)):
            try:
                with closing(apri_pagina(documento, i)) as pagina:
                    testo, visibili = _testo_pagina(pagina)
                    ocr = _da_ocr(pagina, visibili)
            except PdfiumError:
                testo, ocr = "", False
                rovinate.append(i)
            pagine.append(testo)
            if ocr:
                da_ocr.append(i)
    if len(rovinate) == len(pagine):
        raise ErroreLettura("PDF rovinato")
    manca = [INTERROTTO] if interrotto else []
    manca += [f"non si aprono le pagine {elenco(rovinate)}"] if rovinate else []
    return pagine, da_ocr, "; ".join(manca)


def elenco(pagine: list[int]) -> str:
    return ", ".join(str(n + 1) for n in pagine[:10]) + (" e altre" if len(pagine) > 10 else "")


def _testo_pagina(pagina) -> tuple[str, int]:
    """(testo, caratteri dentro il ritaglio della pagina)."""
    # Con la rotazione PDFium legge le righe al contrario; con get_text_bounded a volte attacca due righe.
    pagina.set_rotation(0)
    with closing(pagina.get_textpage()) as foglio:
        testo, visibile = foglio.get_text_range(), foglio.get_text_bounded()
    testo = testo.replace("\r\n", "\n").replace("\ufffe", "-\n")  # il trattino di fine riga
    return testo, len(visibile.strip())


def _da_ocr(pagina, caratteri: int) -> bool:
    if caratteri >= TESTO_DI_CORNICE:
        return False
    from pypdfium2 import raw
    oggetti = list(pagina.get_objects([raw.FPDF_PAGEOBJ_IMAGE, raw.FPDF_PAGEOBJ_PATH, raw.FPDF_PAGEOBJ_SHADING]))
    if caratteri < POCO_TESTO:
        return bool(oggetti)  # il testo può essere disegnato, non scritto
    area = pagina.get_width() * pagina.get_height() or 1
    return any(_area(o) > area / 2 for o in oggetti if o.type == raw.FPDF_PAGEOBJ_IMAGE)


def _area(oggetto) -> float:
    """Quanto occupa sulla pagina: dentro un gruppo le misure sono quelle del gruppo, e vanno riportate alla pagina."""
    x1, y1, x2, y2 = oggetto.get_bounds()
    angoli = [(x1, y1), (x2, y1), (x1, y2), (x2, y2)]
    while oggetto := oggetto.container:
        matrice = oggetto.get_matrix()
        angoli = [matrice.on_point(*p) for p in angoli]
    xx, yy = zip(*angoli)
    return (max(xx) - min(xx)) * (max(yy) - min(yy))


# --- file firmati (.p7m): il documento sta dentro una busta CMS ---

def apri_firmato(contenuto: bytes, nome: str) -> tuple[bytes, str]:
    """(documento, estensione) togliendo le firme: «atto.pdf.p7m» -> il PDF. Gli altri file tornano come sono."""
    nome = nome.lower()
    firmato = False
    while nome.endswith(".p7m"):
        contenuto, nome, firmato = _dalla_busta(contenuto), nome[:-4], True
    punto = nome.rfind(".")
    estensione = nome[punto:] if punto > 0 else ""
    if firmato and estensione not in LEGGIBILI:
        if not contenuto.startswith(b"%PDF"):
            raise ErroreLettura("documento firmato di un formato non letto")
        estensione = ".pdf"
    return contenuto, estensione


def _dalla_busta(b: bytes) -> bytes:
    if not b.startswith(b"\x30"):  # alcune firme arrivano in base64, con o senza le righe BEGIN ed END
        try:
            b = base64.b64decode(re.sub(rb"-----[^-]+-----|\s", b"", b), validate=True)
        except (binascii.Error, ValueError):
            raise ErroreLettura("firma digitale non riconosciuta") from None
    try:
        # ContentInfo { tipo, [0] SignedData { versione, algoritmi, { tipo, [0] documento }, … } }
        dati_firmati = _figli(_figli(_figli(b)[0][1])[1][1])[0][1]
        busta = _figli(_figli(dati_firmati)[2][1])
        if len(busta) < 2:
            raise ErroreLettura("firma separata: il documento sta in un altro file")
        tag, valore = _figli(busta[1][1])[0]
        documento = _ottetti(tag, valore)
    except (IndexError, RecursionError):
        raise ErroreLettura("firma digitale rovinata") from None
    if not documento:
        raise ErroreLettura("firma digitale senza documento")
    return documento


def _figli(b: bytes) -> list[tuple[int, bytes]]:
    """Gli elementi ASN.1 (BER o DER) uno dopo l'altro: (tag, contenuto). Legge anche le lunghezze indefinite."""
    voci, i = [], 0
    while i < len(b):
        if b[i:i + 2] == b"\0\0":
            break
        tag, inizio, fine, i = _elemento(b, i)
        voci.append((tag, b[inizio:fine]))
    return voci


def _elemento(b: bytes, i: int, livello: int = 0) -> tuple[int, int, int, int]:
    """(tag, inizio e fine del contenuto, inizio dell'elemento dopo)."""
    if livello > 40:
        raise RecursionError
    tag, i = b[i], i + 1
    if tag & 0x1F == 0x1F:
        while b[i] & 0x80:
            i += 1
        i += 1
    lunghezza, i = b[i], i + 1
    if lunghezza == 0x80:
        inizio = i
        while b[i:i + 2] != b"\0\0":
            i = _elemento(b, i, livello + 1)[3]
        return tag, inizio, i, i + 2
    if lunghezza & 0x80:
        n = lunghezza & 0x7F
        lunghezza, i = int.from_bytes(b[i:i + n], "big"), i + n
    if i + lunghezza > len(b):
        raise IndexError
    return tag, i, i + lunghezza, i + lunghezza


def _ottetti(tag: int, valore: bytes) -> bytes:
    if tag & 0x20:  # OCTET STRING a pezzi
        return b"".join(_ottetti(t, v) for t, v in _figli(valore))
    return valore


# --- Office e OpenDocument ---

def _office(b: bytes) -> zipfile.ZipFile:
    if b.startswith(OLE):
        raise Protetto("documento Office con password")
    try:
        archivio = zipfile.ZipFile(io.BytesIO(b))
    except zipfile.BadZipFile:
        raise ErroreLettura("documento Office rovinato") from None
    if sum(v.file_size for v in archivio.infolist()) > MASSIMO_ESTRATTO:
        raise ErroreLettura("documento Office troppo grande una volta aperto")
    return archivio


PARTI = {
    ".docx": r"word/(document\d*|header\d*|footer\d*|footnotes|endnotes|comments)\.xml",
    ".pptx": r"ppt/(slides|notesSlides)/[^/]+\.xml",
}
PARTI[".docm"], PARTI[".pptm"] = PARTI[".docx"], PARTI[".pptx"]
A_CAPO = {"p", "h", "table-row", "tr"}
SPAZIO = {"tab", "br", "cr", "s", "line-break", "tc", "table-cell"}


def _xml_in_zip(z: zipfile.ZipFile, estensione: str) -> str:
    aperto = estensione.startswith(".od")
    parti = PARTI.get(estensione, r"content\.xml")
    nomi = sorted((n for n in z.namelist() if re.fullmatch(parti, n)),
                  key=lambda n: ("document" not in n, [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", n)]))
    if not nomi:
        raise ErroreLettura("documento Office senza testo riconoscibile")
    pezzi: list[str] = []
    try:
        for nome in nomi:
            _testo_xml(ET.fromstring(z.read(nome)), aperto, pezzi)
            pezzi.append("\n")
    except (ET.ParseError, zipfile.BadZipFile, RuntimeError, NotImplementedError):
        raise ErroreLettura("documento Office rovinato") from None
    return _righe("".join(pezzi))


def _testo_xml(nodo: ET.Element, aperto: bool, pezzi: list[str], dentro: bool = False) -> None:
    """In Office il testo sta solo nei nodi `t`, spesso con una parola divisa su più nodi: si attaccano senza spazi.
    In OpenDocument sta ovunque dentro i paragrafi."""
    nome = nodo.tag.rsplit("}", 1)[-1] if isinstance(nodo.tag, str) else ""
    dentro = dentro or (aperto and nome in ("p", "h"))
    if nodo.text and (dentro if aperto else nome == "t"):
        pezzi.append(nodo.text)
    for figlio in nodo:
        _testo_xml(figlio, aperto, pezzi, dentro)
        if dentro and figlio.tail:
            pezzi.append(figlio.tail)
    if nome in A_CAPO:
        pezzi.append("\n")
    elif nome in SPAZIO:
        pezzi.append(" ")


def _righe(testo: str) -> str:
    return "\n".join(r for r in (" ".join(riga.split()) for riga in testo.splitlines()) if r)


def _foglio(z: zipfile.ZipFile) -> str:
    """Nome di ogni foglio e valori delle celle, riga per riga. Delle formule si legge il risultato salvato."""
    import openpyxl
    righe, caratteri = [], 0
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            libro = openpyxl.load_workbook(z.fp, read_only=True, data_only=True)
            for foglio in libro.worksheets:
                foglio.reset_dimensions()  # alcuni programmi scrivono dimensioni sbagliate e le righe sparirebbero
                righe.append(foglio.title)
                for riga in foglio.iter_rows(values_only=True):
                    testo = " | ".join(_cella(v) for v in riga if v not in (None, ""))
                    if testo:
                        righe.append(testo)
                        caratteri += len(testo)
                        if caratteri > MASSIMO_TESTO:
                            return "\n".join(righe)
    except MemoryError:
        raise
    except Exception:  # noqa: BLE001 - openpyxl non ha un'eccezione sola per i file rovinati
        raise ErroreLettura("foglio di calcolo rovinato") from None
    return "\n".join(righe)


def _cella(v) -> str:
    if isinstance(v, datetime.datetime) and v.time() == datetime.time():
        v = v.date()
    if isinstance(v, (datetime.datetime, datetime.date)):
        return v.strftime("%d/%m/%Y %H:%M" if isinstance(v, datetime.datetime) else "%d/%m/%Y")
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v)


# --- RTF, HTML, posta salvata ---

RTF = re.compile(rb"\\([a-z]{1,32})(-?\d{1,10})? ?|\\'([0-9a-fA-F]{2})|\\([^a-z])|([{}])|[\r\n]+|([^\\{}\r\n]+)", re.I)
RTF_NASCOSTI = {b"fonttbl", b"colortbl", b"stylesheet", b"info", b"pict", b"object", b"themedata", b"datastore",
                b"listtable", b"listoverridetable", b"rsidtbl", b"generator", b"xmlnstbl", b"latentstyles"}


def _rtf(b: bytes) -> str:
    if not b.lstrip().startswith(b"{\\rtf"):
        raise ErroreLettura("RTF rovinato")
    pezzi: list[str] = []
    pila, nascosto, salta_unicode, da_saltare = [], False, 1, 0
    for m in RTF.finditer(b):
        comando, numero, esadecimale, simbolo, graffa, testo = m.groups()
        if graffa == b"{":
            pila.append((nascosto, salta_unicode))
        elif graffa == b"}":
            nascosto, salta_unicode = pila.pop() if pila else (False, 1)
        elif comando:
            if comando in RTF_NASCOSTI:
                nascosto = True
            elif comando == b"uc":
                salta_unicode = int(numero or 1)
            elif nascosto:
                continue
            elif comando in (b"par", b"line", b"row", b"page", b"sect"):
                pezzi.append("\n")
            elif comando in (b"tab", b"cell"):
                pezzi.append(" ")
            elif comando == b"u" and numero:
                pezzi.append(chr(int(numero) % 65536))
                da_saltare = salta_unicode  # dopo \uN c'è il carattere sostitutivo per i programmi vecchi
        elif simbolo == b"*":
            nascosto = True
        elif nascosto:
            continue
        elif esadecimale:
            if da_saltare:
                da_saltare -= 1
            else:
                pezzi.append(bytes([int(esadecimale, 16)]).decode("cp1252", "replace"))
        elif simbolo:
            pezzi.append({b"~": " ", b"_": "-", b"-": ""}.get(simbolo, simbolo.decode("cp1252", "replace")))
        elif testo:
            pezzi.append(testo[da_saltare:].decode("cp1252", "replace"))
            da_saltare = max(0, da_saltare - len(testo))
    return _righe("".join(pezzi).encode("utf-16", "surrogatepass").decode("utf-16", "replace"))


class _Pagina(HTMLParser):
    def __init__(self):
        super().__init__()
        self.pezzi: list[str] = []
        self.nascosti = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.nascosti += 1
        elif tag in ("p", "br", "div", "tr", "li", "h1", "h2", "h3", "h4", "table"):
            self.pezzi.append("\n")
        elif tag in ("td", "th"):
            self.pezzi.append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.nascosti = max(0, self.nascosti - 1)

    def handle_data(self, data):
        if not self.nascosti:
            self.pezzi.append(data)


def _html(testo: str) -> str:
    pagina = _Pagina()
    pagina.feed(testo)
    pagina.close()
    return _righe("".join(pagina.pezzi))


def _eml(b: bytes) -> str:
    try:
        m = email.message_from_bytes(b, policy=email.policy.default)
        righe = [f"{nome}: {m[campo]}" for nome, campo in (("Oggetto", "subject"), ("Da", "from"), ("A", "to"),
                                                          ("Data", "date")) if m[campo]]
        allegati = [a.get_filename() for a in m.iter_attachments() if a.get_filename()]
        if allegati:
            righe.append("Allegati: " + ", ".join(allegati))
        corpo = m.get_body(("plain", "html"))
        if corpo is not None:
            grezzo = corpo.get_payload(decode=True) or b""
            try:
                testo = grezzo.decode(corpo.get_content_charset() or "utf-8")
            except (LookupError, UnicodeDecodeError):
                testo = _decodifica(grezzo)
            righe.append(_html(testo) if corpo.get_content_type() == "text/html" else testo)
    except MemoryError:
        raise
    except Exception:  # noqa: BLE001 - il parser della posta inciampa in modi diversi sui messaggi malformati
        raise ErroreLettura("messaggio di posta rovinato") from None
    if not righe:
        raise ErroreLettura("messaggio di posta vuoto")
    return "\n".join(righe)
