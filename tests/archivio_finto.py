"""Un'agenzia inventata con una cartella di documenti, un calendario e un OCR finti, per i test dell'archivio."""
import os
import types
from pathlib import Path

from motore import agenzia
from motore.archivio import aggiorna, calendari, indice, lettori, lettura, ocr
from motore.portali import segreti
from tests.conftest import usa_agenzia


class LetturaQui(lettura.Lettura):
    """Senza processo a parte, così un test può cambiare i lettori. Quello vero ha i suoi test, con «vero» nel nome."""
    def _chiedi(self, cosa, attesa, *argomenti):
        try:
            return lettura.LAVORI[cosa](*argomenti)
        finally:
            lettura._Aperto.chiudi()


def dentro_la_lettura(monkeypatch, cartella: Path, codice: str) -> None:
    """Fa girare `codice` all'avvio del processo a parte: `fermo()` resta bloccato dentro una sola istruzione della libreria
    standard, dove nessun controllo in Python arriva."""
    cartella.mkdir(exist_ok=True)
    (cartella / "sitecustomize.py").write_text(
        "import os, re, sys\ndef fermo(*_):\n    re.match(r'(a+)+$', 'a' * 60 + 'b')\n" + codice, encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join((str(cartella), str(Path(lettura.__file__).resolve().parents[2]))))


class OcrFinto:
    """Riceve le pagine come il motore vero, risponde con un testo fisso e le conta."""
    lette = 0
    lingua = "it-IT"
    testo = "testo riconosciuto ortensia"
    mancate: tuple[int, ...] = ()  # pagine che non riescono

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def immagine(self, contenuto, nome, pagine, lette):
        type(self).lette += 1
        for numero, _ in pagine:
            lette[numero] = self.testo

    def pagine_pdf(self, quali, disegnata, lette):
        type(self).lette += len(quali)
        mancate = {i: lettori.Passeggero("non risponde") for i in quali if i in self.mancate}
        for i in set(quali) - set(mancate):
            try:
                disegnata(i)
                lette[i] = self.testo
            except lettori.ErroreLettura as errore:
                mancate[i] = errore
        return mancate


class Archivio:
    def __init__(self, monkeypatch, base: Path):
        self._monkeypatch, self.base = monkeypatch, base
        self.lavoro, self.documenti = base / "lavoro", base / "documenti"
        self.documenti.mkdir()
        self.cassaforte: dict[str, str] = {}
        self.ics: dict[str, str | Exception] = {}  # indirizzo -> testo del calendario
        self.ocr = type("Ocr", (OcrFinto,), {})
        monkeypatch.setattr(segreti, "leggi", lambda nome: self.cassaforte.get(nome, ""))
        monkeypatch.setattr(segreti, "salva", self.cassaforte.__setitem__)
        monkeypatch.setattr(segreti, "cancella", lambda nome: self.cassaforte.pop(nome, None) is not None)
        monkeypatch.setattr(calendari, "scarica", self._scarica)
        monkeypatch.setattr(ocr, "Motore", self.ocr)
        self.configura(cartelle=[str(self.documenti)])

    def leggi_qui(self) -> None:
        self._monkeypatch.setattr(lettura, "Lettura", LetturaQui)

    def _scarica(self, indirizzo):
        risposta = self.ics[indirizzo]
        if isinstance(risposta, Exception):
            raise risposta
        return risposta

    def configura(self, **sezione) -> agenzia.Agenzia:
        usa_agenzia(self._monkeypatch, self.lavoro, archivio=sezione)
        self.a = agenzia.carica()
        return self.a

    @property
    def indice(self) -> Path:
        return aggiorna.cartella_indice(self.a)

    def scrivi(self, rif: str, contenuto: bytes | str) -> Path:
        file = self.documenti / rif
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(contenuto.encode("utf-8") if isinstance(contenuto, str) else contenuto)
        return file

    def aggiorna(self, **opzioni) -> dict:
        return aggiorna.aggiorna(self.a, **opzioni)

    def trova(self, parole="", **opzioni) -> list[str]:
        """I nomi dei file, o i titoli degli eventi, trovati."""
        return sorted(r["titolo"] for r in indice.cerca(self.indice, parole, **opzioni)["risultati"])

    def stati(self) -> dict[str, str]:
        c = indice.apri_lettura(self.indice)
        try:
            return {r["rif"].replace(os.sep, "/"): r["stato"] for r in c.execute("select rif, stato from voce where presente=1")}
        finally:
            c.close()


def stat_finto(vero: os.stat_result, **campi) -> types.SimpleNamespace:
    return types.SimpleNamespace(**{k: getattr(vero, k) for k in ("st_mode", "st_size", "st_mtime", "st_mtime_ns")}, **campi)
