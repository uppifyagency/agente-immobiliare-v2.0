"""Da dove viene ogni valore delle risposte di prova (tests/fixtures): dal catalogo inventato o da una lista chiusa.

Le risposte le scrivono i moduli di strumenti/sintetiche. Un valore vero può entrarci solo se qualcuno lo scrive in un
modulo, quindi qui si guarda ogni testo e ogni numero scritto nei moduli, di qualunque lunghezza: deve stare in
valori_ammessi.json, divisi per modulo. Chi ne aggiunge uno cambia la lista, e la differenza si vede nella revisione.
I moduli non possono leggere file né importare altro: il resto dei valori viene per forza dal catalogo.

Nei test dei portali un numero da 4 cifre in su o un nome di strada deve comparire nelle risposte generate. Nel resto del
codice e nei documenti si guardano i numeri da 6 cifre in su e i nomi di strade.
Ogni errore dice file, riga e tipo, mai il valore.
"""
from __future__ import annotations

import ast
import json
import pathlib
import re

FILE_LISTA = pathlib.Path(__file__).resolve().parent / "valori_ammessi.json"
LISTA = json.loads(FILE_LISTA.read_text(encoding="utf-8"))
NUMERI_CODICE = set(LISTA["codice"]["numeri"].split())
STRADE = set(LISTA["codice"]["strade"].split())
LETTERE = "A-Za-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u02af\u0370-\u1fff\u2c00-\ud7ff\uf900-\ufdff"
IMPORT = {"__future__", "base64", "dataclasses", "datetime", "html", "json", "random", "re", "urllib.parse", "catalogo"}
VIETATI = {"open", "exec", "eval", "compile", "__import__", "getattr", "globals"}
# Lettere e cifre mescolate restano un pezzo solo: un codice non passa perché passano le sue lettere.
PEZZI = re.compile(rf"(?=[{LETTERE}]*\d)(?=\d*[{LETTERE}])[{LETTERE}\d]+|\d+(?:[.,]\d+)*|[{LETTERE}]+")
PAROLE = re.compile(r"[A-ZÀ-Þ]+(?![a-zß-ÿ])|[A-ZÀ-Þ]?[^A-ZÀ-Þ]+")


def _pezzi(testo: str) -> set[tuple[str, str]]:
    """(tipo, pezzo) di un testo: numeri, codici e parole. agencyName vale agency e name."""
    trovati = set()
    for m in PEZZI.finditer(testo):
        if m[0][0].isdigit() and not re.search(f"[{LETTERE}]", m[0]):
            trovati.add(("numeri", m[0]))
        elif re.search(r"\d", m[0]):
            trovati.add(("parole", m[0].lower()))
        else:
            trovati |= {("parole", p.lower()) for p in PAROLE.findall(m[0])}
    return trovati


def scritti(testo: str) -> list[tuple[int, str, str]]:
    """(riga, tipo, valore) di tutto ciò che un modulo scrive di suo, esclusi commenti e descrizioni."""
    albero = ast.parse(testo)
    descrizioni = {id(n.value) for n in ast.walk(albero) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)}
    trovati = []
    for n in ast.walk(albero):
        if isinstance(n, ast.Constant) and id(n) not in descrizioni:
            if isinstance(n.value, bytes):
                trovati.append((n.lineno, "vietati", "byte"))
            elif isinstance(n.value, str):
                trovati += [(n.lineno, *p) for p in _pezzi(n.value)]
            elif isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
                trovati.append((n.lineno, "numeri", repr(n.value)))
        elif isinstance(n, ast.keyword) and n.arg:  # dict(prezzo=...) scrive un nome di campo
            trovati += [(n.value.lineno, *p) for p in _pezzi(n.arg)]
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            nomi = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or a.name for a in n.names]
            trovati += [(n.lineno, "vietati", x) for x in nomi if x not in IMPORT]
        elif isinstance(n, ast.Name) and n.id in VIETATI:
            trovati.append((n.lineno, "vietati", n.id))
    return trovati


TIPI = {"numeri": "numero fuori lista", "parole": "parola fuori lista", "vietati": "i moduli non leggono file e non importano altro"}


def fuori_lista(modulo: str, testo: str, lista: dict = LISTA) -> list[tuple[int, str]]:
    """(riga, tipo) di ogni valore scritto nel modulo che la sua lista non ha."""
    sua = {t: set(v.split()) for t, v in lista["moduli"].get(modulo, {}).items()}
    return sorted((riga, TIPI[t]) for riga, t, v in scritti(testo) if v not in sua.get(t, ()))


STRADA = re.compile(rf"(?<![{LETTERE}])(?:[Vv]ia|[Vv]iale|[Pp]iazza|[Vv]icolo|[Cc]orso|[Ll]argo|[Ss]trada|[Ss]alita|Località)[ _-]"
                    rf"(?:(?:d[aei]|de[gi]l?i?|del|dell[aeo]|san|san[ -]t[ao]?)[ _-]|dell?')?(?P<nome>[A-ZÀ-Þ][{LETTERE}]+)")


def _strade(testo: str, ammesse: set[str]) -> list[tuple[int, str]]:
    return [(testo.count("\n", 0, m.start()) + 1, "nome di strada fuori lista") for m in STRADA.finditer(testo)
            if m["nome"].lower() not in STRADE and m["nome"].lower() not in ammesse]


def fuori_lista_codice(testo: str) -> list[tuple[int, str]]:
    """Codice, documenti e test comuni: numeri e codici da 6 cifre in su, e nomi di strade."""
    trovati = [(testo.count("\n", 0, m.start()) + 1, "numero fuori lista")
               for m in re.finditer(r"(?<![\w.#])\d{6,}(?!\w)", testo) if not re.fullmatch(r"\d{1,3}0{4,}", m[0]) and m[0] not in NUMERI_CODICE]
    trovati += [(testo.count("\n", 0, m.start()) + 1, "codice fuori lista")
                for m in re.finditer(r"(?<![A-Za-z0-9_#\\%])[A-Z]{1,3}(\d{6,})(?!\w)", testo) if m[1] not in NUMERI_CODICE]
    return trovati + _strade(testo, set())


# 123.000,00 è un numero solo, 44.49,11.34 sono due.
NUMERO = re.compile(r"\d{1,3}(?:([.,])\d{3}(?!\d))(?:\1\d{3}(?!\d))*(?:[.,]\d{1,2}(?![.,]?\d))?|\d+(?:_\d+)+|\d+(?:\.\d+)?")


def _cifre(t: str) -> str:
    """123.000,00, 123000.0 e 123,000 sono lo stesso numero."""
    return re.sub(r"\D", "", re.sub(r"(?<=\d)[.,]0{1,2}$", "", t))


def cifre_generate(risposte: list[str]) -> set[str]:
    return {_cifre(m[0]) for t in risposte for m in NUMERO.finditer(t)}


def parole_generate(risposte: list[str]) -> set[str]:
    return {p.lower() for t in risposte for p in re.findall(f"[{LETTERE}]+", t)}


def fuori_dalle_risposte(testo: str, cifre: set[str], parole: set[str]) -> list[tuple[int, str]]:
    """Il test di un portale: ogni numero da 4 cifre in su e ogni strada deve comparire nelle risposte generate."""
    ammessi = set(LISTA["test"]["numeri"].split())
    return [(testo.count("\n", 0, m.start()) + 1, "numero che le risposte generate non hanno")
            for m in NUMERO.finditer(testo)
            if len(n := _cifre(m[0])) >= 4 and n not in cifre and n not in ammessi] + _strade(testo, parole)
