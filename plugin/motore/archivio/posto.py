"""Dove sta l'indice: nella cartella dell'utente, fuori dalla cartella di lavoro.

Nella cartella di lavoro il bot Telegram cerca di continuo, e ogni ricerca larga ci passerebbe sopra. Qui la guardia deve
negare solo un nome che nessun altro usa e le ricerche su tutta la cartella dell'utente. Il nome comincia con un punto:
i caratteri jolly del terminale e il catalogo dei documenti lo saltano.
"""
import hashlib
import os
from pathlib import Path

from .. import agenzia

NOME = ".agente-immobiliare-archivio"


def cartella_dati() -> Path:
    return Path.home() / NOME


def cartella_di(lavoro: Path) -> Path:
    """Una per cartella di lavoro: due configurazioni sullo stesso computer non si scambiano l'indice."""
    return cartella_dati() / hashlib.sha256(os.fsencode(os.path.normcase(os.path.abspath(lavoro)))).hexdigest()[:12]


def cartella_indice(a: agenzia.Agenzia) -> Path:
    return cartella_di(a.cartella_lavoro)


def vecchia(a: agenzia.Agenzia) -> Path:
    """Dove stava prima: la svuota trasloco.py."""
    return a.cartella_lavoro / "archivio"
