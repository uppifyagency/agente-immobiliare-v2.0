import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "plugin"))

import pytest  # noqa: E402

from motore import agenzia  # noqa: E402
from motore.archivio import posto  # noqa: E402


def pytest_make_parametrize_id(val, argname):
    """Nel registro di GitHub il nome di una prova dice l'argomento e il suo numero, mai il valore."""
    return argname if os.environ.get("CI") and argname not in ("portale", "modulo") else None


@pytest.fixture(autouse=True)
def nessuna_agenzia_vera(monkeypatch, tmp_path_factory):
    """Nessun test legge l'agenzia.toml vero del computer, o scrive tra gli indici veri: di base la configurazione manca."""
    monkeypatch.setenv(agenzia.VARIABILE, str(tmp_path_factory.mktemp("senza-agenzia") / "agenzia.toml"))
    dati = tmp_path_factory.mktemp("dati") / posto.NOME
    monkeypatch.setattr(posto, "cartella_dati", lambda: dati)


def usa_agenzia(monkeypatch, lavoro: pathlib.Path, **sezioni) -> pathlib.Path:
    """Scrive un agenzia.toml sintetico fuori da `lavoro`, con `lavoro` come cartella di lavoro, e lo rende attivo."""
    dati = {"agenzia": {"nome": "Agenzia di Prova", "zone": ["Bologna"]},
            "cartelle": {"lavoro": str(lavoro), "consegne": str(lavoro / "consegne")},
            "delera": {"location_id": "locprova123"}, "annunci": {"portali": ["getrix", "idealista"]}, **sezioni}
    file = lavoro.parent / f"{lavoro.name}-agenzia.toml"
    monkeypatch.setenv(agenzia.VARIABILE, str(file))
    agenzia.scrivi(dati, file)
    return file


def annuncio_sintetico():
    from motore.portali.modello import Annuncio

    return Annuncio(portale="esempio", id="1", url="https://example.org/a", titolo="Bilocale",
                    prezzo=710, mq=61, locali="2", bagni=None, piano="1", ascensore=None,
                    indirizzo="Viale Prova 14", zona=None, lat=None, lon=None, descrizione=None,
                    foto=None, agenzia=None, condizione=None, caratteristiche=[], ribasso_pct=None,
                    letto_il="2026-12-13T10:00:00Z")


@pytest.fixture(scope="session")
def carte(tmp_path_factory):
    """Due certificati creati adesso: uno per questo computer, uno per un altro nome."""
    from tests.posta_finta import certificato
    cartella = tmp_path_factory.mktemp("certificati")
    return certificato(cartella), certificato(cartella, "altro.invalid")


@pytest.fixture
def python_senza_autorita(carte, monkeypatch, tmp_path):
    """Il Python di python.org su macOS: nessuna autorità sua. Quelle del sistema qui sono solo il certificato di prova."""
    from motore import trasporto
    monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "manca.pem"))
    monkeypatch.setenv("SSL_CERT_DIR", str(tmp_path / "manca"))
    monkeypatch.setattr(trasporto, "CERTIFICATI_MACOS", carte[0][0])
    monkeypatch.setattr(trasporto, "RADICI_MACOS", tmp_path / "manca")


@pytest.fixture
def server(carte, monkeypatch):
    """Un server IMAP finto, vuoto, di cui questo computer si fida solo durante il test."""
    from tests.posta_finta import ServerImap
    monkeypatch.setenv("SSL_CERT_FILE", str(carte[0][0]))
    s = ServerImap(carte[0])
    yield s
    s.chiudi()
