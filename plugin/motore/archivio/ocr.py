"""OCR sul computer, senza servizi esterni: Vision su macOS, Windows.Media.Ocr su Windows, con gli script di
plugin/strumenti. Il motore resta acceso e legge un'immagine alla volta: accenderlo per ogni pagina costerebbe di più
della lettura.

    with Motore() as ocr:
        ocr.immagine(contenuto, "foto.jpg", pagine, lette)     # mette in `lette` il testo delle pagine, già preparate in PNG
        ocr.pagine_pdf((0, 3), disegnata, lette)               # lo stesso per un PDF; torna le pagine non riuscite
"""
import io
import json
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import warnings
from collections.abc import Callable, Iterable, Iterator
from contextlib import closing
from pathlib import Path

from .lettori import DaRiprovare, ErroreLettura, Passeggero

STRUMENTI = Path(__file__).resolve().parents[2] / "strumenti"
ATTESA_ACCENSIONE = 120  # la prima volta swift compila lo script
ATTESA_PRIMA = 400       # la prima pagina prepara il modello del sistema: su un Mac ci ha messo quasi un minuto
PAGINE_SENZA_RISPOSTA = 2  # di fila, poi le altre del documento aspettano il prossimo giro
ATTESA_PAGINA = 120
DPI = 200
LATO_MASSIMO = 4000      # pixel: Windows.Media.Ocr rifiuta immagini troppo grandi
LATO_MINIMO = 40         # sotto, Windows.Media.Ocr rifiuta l'immagine e comunque non c'è testo da leggere


class OcrAssente(RuntimeError):
    """Il motore non parte su questo computer: il testo dice cosa installare."""


def comando(piattaforma: str = sys.platform) -> list[str]:
    if piattaforma == "darwin":
        # /usr/bin/swift c'è sempre, ma senza gli strumenti di sviluppo apre una finestra e aspetta.
        if not shutil.which("swift") or subprocess.run(["/usr/bin/xcode-select", "-p"], capture_output=True).returncode:
            raise OcrAssente("mancano gli strumenti di sviluppo di Apple: `xcode-select --install`")
        return ["swift", str(STRUMENTI / "ocr_mac.swift"), "--flusso"]
    if piattaforma == "win32":
        return ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                str(STRUMENTI / "ocr_windows.ps1"), "-Flusso"]
    raise OcrAssente("l'OCR c'è solo su macOS e Windows")


class Motore:
    def __init__(self):
        self.lingua = ""
        self._processo = None
        self._righe: queue.Queue = queue.Queue()
        self._cartella = tempfile.TemporaryDirectory(prefix="archivio-ocr-")
        self._accendi()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.chiudi()

    def _accendi(self) -> None:
        try:
            self._processo = subprocess.Popen(
                comando(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError:
            raise OcrAssente("il motore OCR non si avvia") from None
        self._righe = queue.Queue()
        threading.Thread(target=self._ascolta, args=(self._processo.stdout, self._righe), daemon=True).start()
        try:
            risposta = self._risposta(ATTESA_ACCENSIONE)
        except ErroreLettura:
            risposta = {}
        if "lingua" not in risposta:
            self._spegni()
            raise OcrAssente(risposta.get("errore") or "il motore OCR non risponde")
        self.lingua = risposta["lingua"]
        self._attesa = ATTESA_PRIMA

    @staticmethod
    def _ascolta(uscita, righe: queue.Queue) -> None:
        for riga in uscita:
            righe.put(riga)
        righe.put(None)

    def _risposta(self, attesa: int) -> dict:
        try:
            riga = self._righe.get(timeout=attesa)
        except queue.Empty:
            raise Passeggero("il motore OCR non ha risposto in tempo") from None
        if riga is None:
            raise Passeggero("il motore OCR si è chiuso su questo file")
        try:
            return json.loads(riga)
        except ValueError:
            raise Passeggero("risposta dell'OCR non riconosciuta") from None

    def _spegni(self) -> None:
        if self._processo:
            self._processo.kill()
            self._processo.wait()
            for flusso in (self._processo.stdin, self._processo.stdout):
                try:
                    flusso.close()
                except OSError:
                    pass
            self._processo = None

    def chiudi(self) -> None:
        self._spegni()
        self._cartella.cleanup()

    def _leggi(self, file: Path) -> str:
        if self._processo is None:
            self._accendi()
        try:
            self._processo.stdin.write(f"{file}\n")
            self._processo.stdin.flush()
            risposta = self._risposta(self._attesa)
            self._attesa = ATTESA_PAGINA
        except (OSError, ErroreLettura) as errore:
            self._spegni()  # la prossima immagine trova un motore nuovo, non la risposta in ritardo di questa
            raise errore if isinstance(errore, ErroreLettura) else Passeggero("il motore OCR si è chiuso") from None
        if "testo" not in risposta:
            raise DaRiprovare(risposta.get("errore") or "OCR non riuscito")
        return risposta["testo"]

    @staticmethod
    def _scrivi(file: Path, contenuto: bytes) -> None:
        try:
            file.write_bytes(contenuto)
        except OSError:
            raise DaRiprovare("pagina non preparata: disco pieno") from None

    def _provvisorio(self, coda: str) -> Path:
        # resolve: su Windows la cartella temporanea può arrivare in forma breve (NOMEUT~1), che il motore non apre.
        return Path(self._cartella.name).resolve() / f"pagina{coda}"

    def immagine(self, contenuto: bytes, nome: str, pagine: Iterable[tuple[int, bytes]], lette: dict[int, str]) -> None:
        """Mette in `lette` il testo di ogni pagina (più di una solo in un TIFF): quelle riuscite prima di un errore restano lì.
        `pagine` viene da `lettura.Lettura.immagini`. Una foto HEIC la apre il motore da sé."""
        if nome.lower().endswith(".heic"):
            if sys.platform != "darwin":
                raise ErroreLettura("le foto HEIC si leggono solo su Mac: salvala come JPG")
            file = self._provvisorio(".heic")
            self._scrivi(file, contenuto)
            lette[0] = self._leggi(file)
            return
        file = self._provvisorio(".png")
        for numero, pronta in pagine:
            self._scrivi(file, pronta)
            lette[numero] = self._leggi(file)

    def pagine_pdf(self, quali: tuple[int, ...], disegnata: Callable[[int], bytes], lette: dict[int, str]) -> dict[int, ErroreLettura]:
        """Mette in `lette` il testo delle pagine riuscite e torna il perché delle altre. Una pagina che non si legge non ferma le
        altre. `disegnata` dà la pagina in PNG."""
        mancate, di_fila, file = {}, 0, self._provvisorio(".png")
        for i in quali:
            if di_fila == PAGINE_SENZA_RISPOSTA:
                mancate[i] = Passeggero("il motore OCR non risponde")
                continue
            try:
                self._scrivi(file, disegnata(i))
                lette[i] = self._leggi(file)
                di_fila = 0
            except ErroreLettura as errore:
                mancate[i] = errore
                di_fila = di_fila + 1 if isinstance(errore, Passeggero) else 0
        return mancate


def prepara(contenuto: bytes, file, da: int = 0) -> Iterator[int]:
    """Scrive in `file`, in PNG, una pagina alla volta dell'immagine e ne dà il numero: grigia, su fondo bianco, dritta se il
    telefono era girato. Quelle troppo piccole per avere un testo si saltano."""
    from PIL import Image, ImageOps, ImageSequence
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(contenuto)) as aperta:
                for numero, pagina in enumerate(ImageSequence.Iterator(aperta) if aperta.format == "TIFF" else [aperta]):
                    if numero < da:
                        continue
                    dritta = ImageOps.exif_transpose(pagina)
                    if dritta.mode in ("RGBA", "LA", "P", "PA"):  # il trasparente diventerebbe nero
                        dritta = dritta.convert("RGBA")
                        dritta = Image.alpha_composite(Image.new("RGBA", dritta.size, "white"), dritta)
                    if dritta.mode.startswith(("I", "F")):  # 16 bit: convert("L") taglierebbe a 255, cioè bianco
                        dritta = dritta.convert("F")
                        if dritta.getextrema()[1] > 255:
                            dritta = dritta.point(lambda v: v * (1 / 256) + 0)
                    dritta = dritta.convert("L")
                    dritta.thumbnail((LATO_MASSIMO, LATO_MASSIMO))
                    if min(dritta.size) < LATO_MINIMO:
                        continue
                    dritta.save(file, "PNG", compress_level=1)
                    yield numero
    except Exception as errore:  # noqa: BLE001 - Pillow ha un'eccezione diversa per ogni formato rovinato
        if isinstance(errore, MemoryError) or getattr(errore, "errno", None):  # senza errno è Pillow che parla del file
            raise DaRiprovare("immagine non preparata: memoria o disco pieni") from None
        raise ErroreLettura("immagine rovinata") from None


def disegna(documento, numero: int, file) -> None:
    try:
        with closing(documento[numero]) as pagina:
            scala = min(DPI / 72, LATO_MASSIMO / max(*pagina.get_size(), 1))
            pagina.render(scale=scala, grayscale=True).to_pil().save(file, "PNG", compress_level=1)
    except (MemoryError, OSError):
        raise DaRiprovare("pagina non disegnata: memoria o disco pieni") from None
    except Exception:  # noqa: BLE001 - PDFium e Pillow hanno eccezioni loro per una pagina rovinata
        raise ErroreLettura("pagina rovinata") from None
