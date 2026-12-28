#!/usr/bin/env python3
"""Scrive le risposte dei portali usate dai test (tests/fixtures) da un catalogo di annunci inventati.

Uso:
  genera_registrazioni.py [PORTALE...]   riscrive i file, tutti o solo quelli di quei portali
  genera_registrazioni.py --controlla    esce 1 se un file di tests/fixtures non è quello del generatore, se un modulo
                                         scrive un valore fuori dalla lista chiusa, o se un test ne cita uno che le
                                         risposte non hanno. Dice file, riga e tipo, mai il valore
  genera_registrazioni.py --aggiorna     riscrive la lista dei valori scritti nei moduli: la differenza va riletta
"""
from __future__ import annotations

import importlib
import json
import pathlib
import pkgutil
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import registrazioni  # noqa: E402
import sintetiche  # noqa: E402
from sintetiche.catalogo import SEME, Catalogo  # noqa: E402

RADICE = pathlib.Path(__file__).resolve().parent.parent
MODULI = RADICE / "strumenti" / "sintetiche"
REGISTRATE = RADICE / "tests" / "fixtures"
PORTALI = sorted(m.name for m in pkgutil.iter_modules(sintetiche.__path__) if m.name != "catalogo")


def genera(portali: list[str] | None = None, seme: str = SEME) -> dict[str, bytes]:
    """percorso sotto tests/fixtures -> contenuto."""
    file: dict[str, bytes] = {}
    for nome in portali or PORTALI:
        nuovi = importlib.import_module(f"sintetiche.{nome}").genera(Catalogo(nome, seme))
        if doppi := file.keys() & nuovi.keys():
            raise SystemExit(f"due moduli scrivono lo stesso file: {', '.join(sorted(doppi))}")
        file |= {k: v.encode("utf-8") for k, v in nuovi.items()}
    return file


def differenze(attesi: dict[str, bytes], cartella: pathlib.Path = REGISTRATE) -> list[str]:
    presenti = {p.relative_to(cartella).as_posix(): p for p in cartella.rglob("*") if p.is_file()}
    return sorted([f"tests/fixtures/{f}: manca" for f in attesi.keys() - presenti.keys()]
                  + [f"tests/fixtures/{f}: non viene dal generatore" for f in presenti.keys() - attesi.keys()]
                  + [f"tests/fixtures/{f}: diverso da quello generato" for f in attesi.keys() & presenti.keys()
                     if presenti[f].read_bytes() != attesi[f]])


def test_dei_portali() -> list[pathlib.Path]:
    return [f for f in (*sorted((RADICE / "tests" / "clienti").glob("*.py")), RADICE / "tests" / "test_dettaglio.py") if f.is_file()]


def controlla() -> list[str]:
    attesi = genera()
    trovati = differenze(attesi)
    risposte = [v.decode("utf-8") for v in attesi.values()]
    cifre, parole = registrazioni.cifre_generate(risposte), registrazioni.parole_generate(risposte)
    for f in sorted(MODULI.glob("*.py")):
        trovati += [f"strumenti/sintetiche/{f.name}:{r}: {t}" for r, t in registrazioni.fuori_lista(f.stem, f.read_text(encoding="utf-8"))]
    for f in test_dei_portali():
        trovati += [f"{f.relative_to(RADICE).as_posix()}:{r}: {t}"
                    for r, t in registrazioni.fuori_dalle_risposte(f.read_text(encoding="utf-8"), cifre, parole)]
    return trovati


def aggiorna() -> None:
    lista = registrazioni.LISTA
    lista["moduli"] = {}
    for f in sorted(MODULI.glob("*.py")):
        valori = registrazioni.scritti(f.read_text(encoding="utf-8"))
        lista["moduli"][f.stem] = {t: " ".join(sorted({v for _, tipo, v in valori if tipo == t})) for t in ("numeri", "parole")}
    registrazioni.FILE_LISTA.write_text(json.dumps(lista, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def main(argomenti: list[str]) -> int:
    if argomenti == ["--aggiorna"]:
        aggiorna()
        return 0
    if argomenti == ["--controlla"]:
        trovati = controlla()
        print(*trovati, f"{len(PORTALI)} moduli, {len(trovati)} cose da correggere", sep="\n")
        return 1 if trovati else 0
    for nome, contenuto in genera(argomenti).items():
        file = REGISTRATE / nome
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(contenuto)
        print(f"{nome}: {len(contenuto)} byte")
    return 0


if __name__ == "__main__":
    for flusso in (sys.stdout, sys.stderr):
        flusso.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
