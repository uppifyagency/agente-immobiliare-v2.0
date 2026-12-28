#!/usr/bin/env python3
"""Confronta codice, documenti e test con risposte vere e con una vecchia versione che stanno solo sul tuo computer.

Uso: confronta_testi.py --vere CARTELLA [--vecchia REPO] [--approvate FILE [--approva]] [--mostra] [FILE...]
  --vere       risposte vere dei portali (HAR, HTML, JSON), fuori dal repository
  --vecchia    un repository git con la versione da cui vengono i testi: si legge il suo HEAD
  --approvate  impronte delle righe già guardate da una persona o da un revisore; sta fuori dal repository
  --approva    segna come guardate le righe di adesso: solo dopo averle lette
  --approva-valori   segna come innocui, file per file, i numeri e i nomi che coincidono col vero (Bologna, 1000): le righe
               restano da guardare, e lo stesso valore in un altro file torna a contare

Per ogni riga dice al massimo una classe, la più grave:
  valore vero       un numero da 4 cifre in su, due numeri corti con la loro unità presi dallo stesso annuncio, un codice, o il
                    nome di una via, di una persona o di un'agenzia che sta nelle risposte vere, anche spezzato fra più
                    stringhe o dentro il nome di una variabile
  vecchia versione  tre parole di fila con un numero o un nome, uguali alla vecchia versione
  mai guardata      ha un numero o un nome e nessuno l'ha ancora approvata
Una riga con un esempio cambia impronta appena cambia una cifra: torna da guardare. Esce 1 se resta qualcosa.
Stampa file, riga e classe, mai il valore; --mostra stampa la riga, solo sul tuo terminale.
Le risposte generate (tests/fixtures) si confrontano con confronta_registrazioni.py.
"""
from __future__ import annotations

import argparse
import collections
import io
import pathlib
import re
import subprocess
import sys
import tokenize

sys.path[:0] = [str(pathlib.Path(__file__).resolve().parent), str(pathlib.Path(__file__).resolve().parents[1] / "plugin")]
import confronta_registrazioni as confronto  # noqa: E402
import registrazioni as reg  # noqa: E402
from motore.portali.unione import TIPI_STRADA  # noqa: E402

RADICE = pathlib.Path(__file__).resolve().parent.parent
L = reg.LETTERE
CLASSI = ("valore vero", "vecchia versione", "mai guardata")
ESCLUSI = ("tests/fixtures/", "strumenti/valori_ammessi.json", "strumenti/dati_ammessi.json", "LICENSE")
# I campi delle risposte vere che portano un nome proprio, e quelli che portano prosa.
CAMPI_NOME = re.compile(r"(?i)addr|indiriz|street|strada|\bvia\b|agen[czt]|advertis|publisher|seller|owner|contact|author|person|"
                        r"cognome|nome|soggett|referen|broker|company|logo|displayname|realestate.*name|ragione")
CAMPI_PROSA = re.compile(r"(?i)desc|testo|body|text|caption|abstract|annuncio|p\.|title|titolo|subject|h[1-4]\.")
ALTRI_TIPI = {"calata", "frazione", "gradinata", "rampa", "ruga", "supportico", "traversa", "vico", "vicoletto"}  # qui un nome in più non fa danni
TIPI = "|".join(sorted(TIPI_STRADA | ALTRI_TIPI)).replace("localita", "localit[aà]")
VIA = re.compile(rf"(?i)(?<![{L}])(?:{TIPI})"
                 rf"\s+((?:[{L}.']+\s+){{0,3}}[{L}']+)")
PAROLA = re.compile(rf"[{L}]+")
PEZZO = re.compile(rf"\d+(?:[.,]\d+)*|[{L}]+")
MULTIPLI = {"mila": 1000, "k": 1000, "mln": 1_000_000, "milioni": 1_000_000, "milione": 1_000_000, "m€": 1_000_000}
CON_MULTIPLO = re.compile(r"(?i)(\d+(?:[.,]\d+)?)\s?(mila|mln|milion[ei]|k|m€)(?![a-zà-ÿ])")
CUCITURA = re.compile(r"[\"'`]\s*(?:[+,\\]\s*)?(?:#[^\n]*)?\n?\s*[rbfu]{0,2}[\"'`]")
MISURA = re.compile(r"(?i)(?P<prima>€|euro|mq|m²|m2|metri|piano|locali|bagni|camere|civico|n\.|particella|foglio|sub|anno|km)?\s*[:=]?\s*"
                    r"(?<![\w.,])(?P<n>\d{1,3}(?:[.,]\d+)?)(?![\w]|[.,]\d)\s*(?P<dopo>€|euro|mq|m²|m2|metri|locali|bagni|camere|anni|km|m\b)?")
CORTE = {"della", "dello", "delle", "degli", "dalla", "nella", "alla", "alle", "agli", "santa", "santo", "san"}



def numeri_di(testo: str) -> set[str]:
    """I numeri da 4 cifre in su di un testo, in ogni scrittura: 250.000, 250 mila, 250K, 1,2 mln, 250_000, 44.4949."""
    trovati = {n for n in confronto.numeri(testo) if len(n) >= 4}
    for m in reg.NUMERO.finditer(testo):  # qui anche un numero attaccato a lettere conta: id_12345, r12345
        if len(n := reg._cifre(m[0]).lstrip("0")) >= 4:
            trovati.add(n)
    for m in CON_MULTIPLO.finditer(testo):
        intero = round(float(m[1].replace(",", ".")) * MULTIPLI[m[2].lower()])
        if intero >= 1000:
            trovati.add(str(intero))
    for m in re.finditer(r"(?<!\d)\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?!\d)", testo):  # 250 000
        trovati.add(re.sub(r"\D", "", m[0]))
    return trovati


def nomi_composti(testo: str) -> list[str]:
    """Le parole di un testo, anche dentro un nome di variabile: AGENZIA_ROSSI e casaRossi danno rossi."""
    return [p.lower() for m in PAROLA.finditer(testo) for p in reg.PAROLE.findall(m[0])]


class Veri:
    """Ciò che le risposte vere contengono, nella forma in cui può finire in un testo."""

    def __init__(self, testi: list[str]) -> None:
        self.numeri: set[str] = set()
        self.nomi: set[str] = set()
        self.codici: set[str] = set()
        self.annunci: list[frozenset[str]] = []
        minuscole: collections.Counter[str] = collections.Counter()
        nomi: collections.Counter[str] = collections.Counter()
        for testo in testi:
            for campo, v in confronto.foglie(testo):
                self.numeri |= numeri_di(v) if len(v) < 5000 else set()
                self.codici |= {m[0].lower() for m in re.finditer(r"(?<![\w])(?=\w*\d)(?=\w*[A-Za-z])\w{5,24}(?!\w)", v)} if len(v) < 5000 else set()
                if CAMPI_NOME.search(campo) and len(v) < 120:
                    nomi.update(p for p in PAROLA.findall(v) if p[0].isupper())
                for m in VIA.finditer(v):
                    nomi.update(p for p in PAROLA.findall(m[1]) if p[0].isupper())
                if CAMPI_PROSA.search(campo) or len(v) > 120:
                    minuscole.update(p for p in PAROLA.findall(v) if p.islower())
            for _, righe in confronto.elenchi(testo):
                for x in righe:
                    corti = {n for v in x.values() if len(v) < 60 for m in re.finditer(r"(?<![\w.,])\d{2,3}(?:[.,]\d+)?(?![\w.,])", v) for n in [m[0]]}
                    if 2 <= len(corti) <= 40:
                        self.annunci.append(frozenset(corti))
        # Una parola che la prosa vera usa anche in minuscolo (casa, sole, giardino) non identifica nessuno.
        self.nomi = {p.lower() for p in nomi if len(p) >= 4 and minuscole[p.lower()] == 0} - CORTE


def testo_da_guardare(percorso: str, testo: str) -> tuple[list[str], list[str]]:
    """Le righe con solo ciò che può contenere un esempio, e a parte i nomi delle variabili.

    Nel Python valgono commenti, stringhe e numeri (nei test anche di una cifra); nel resto tutto."""
    righe = testo.split("\n")
    nomi = [""] * (len(righe) + 1)
    if not percorso.endswith(".py"):
        return righe, nomi
    uscita = [""] * (len(righe) + 1)
    try:
        for t in tokenize.generate_tokens(io.StringIO(testo).readline):
            if t.type == tokenize.NAME:
                nomi[t.start[0] - 1] += t.string + " "
            elif t.type in (tokenize.COMMENT, tokenize.STRING) or tokenize.tok_name[t.type].startswith("FSTRING") or \
                    (t.type == tokenize.NUMBER and (percorso.startswith("tests/") or len(t.string) > 1)):
                for i, pezzo in enumerate(t.string.split("\n")):
                    if t.start[0] - 1 + i < len(uscita):
                        uscita[t.start[0] - 1 + i] += pezzo + " "
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return righe, nomi
    return uscita[:len(righe)], nomi


def ha_un_esempio(riga: str) -> bool:
    """Un numero, o un nome proprio che non apre la frase."""
    return bool(re.search(r"\d", riga) or re.search(rf"[{L},;:«(]\s+[A-ZÀ-Þ][a-zß-ÿ]{{2,}}", riga))


def _pregnante(t: str) -> bool:
    return t[0].isdigit() or (t[0].isupper() and len(t) > 2)


def terne(testo: str) -> set[tuple[str, ...]]:
    """Tre pezzi di fila con almeno un numero o un nome; un numero di 2 cifre in su basta in una coppia."""
    pezzi = PEZZO.findall(testo)
    return {tuple(p.lower() for p in pezzi[i:i + 3]) for i in range(len(pezzi) - 2) if any(map(_pregnante, pezzi[i:i + 3]))}


def valori_veri(riga: str, nomi: str, veri: Veri) -> set[str]:
    """I numeri, i nomi e i codici veri di una riga; due misure dello stesso annuncio vero contano insieme."""
    trovati = numeri_di(riga) & veri.numeri
    for parola in PAROLA.findall(riga):  # nella prosa «guardia» è una parola, «Guardia» può essere un cognome
        trovati |= {p.lower() for p in reg.PAROLE.findall(parola) if not p.islower()} & veri.nomi
    for slug in re.findall(rf"[{L}\d]+(?:[-_+.@/%][{L}\d]+)+", riga):
        trovati |= set(nomi_composti(slug)) & veri.nomi
    trovati |= set(nomi_composti(nomi)) & veri.nomi | {n for n in numeri_di(nomi) if len(n) >= 5} & veri.numeri
    trovati |= {m[0].lower() for m in re.finditer(r"(?=\w*\d)(?=\w*[A-Za-z])\w{5,24}", riga + " " + nomi)} & veri.codici
    corti = {m["n"] for m in MISURA.finditer(riga) if (m["prima"] or m["dopo"]) and len(re.sub(r"\D", "", m["n"])) >= 2}
    if len(corti) >= 2 and any(corti <= a for a in veri.annunci):
        trovati.add(" e ".join(sorted(corti)))
    return trovati


def controlla(file: dict[str, str], veri: Veri, vecchie: set[tuple[str, ...]], gia: set[str]) -> list[tuple[str, int, str, str, set[str]]]:
    """(file, riga, classe, impronta, valori veri) di ogni riga con qualcosa da guardare."""
    trovate = []
    for percorso, testo in sorted(file.items()):
        interi = testo.split("\n")
        righe, nomi = testo_da_guardare(percorso, testo)
        for i, riga in enumerate(righe):
            if not interi[i].strip():
                continue
            segno = confronto.impronta(percorso, interi[i].strip())
            valori = valori_veri(riga, nomi[i], veri)
            insieme = "\n".join(interi[i:i + 3])
            if (cucita := CUCITURA.sub("", insieme)) != insieme:
                valori |= valori_veri(cucita.split("\n")[0], "", veri)
            valori = {v for v in valori if confronto.impronta("valore", percorso, v) not in gia}
            if valori:  # un valore vero non approvato ferma anche una riga già guardata
                trovate.append((percorso, i + 1, CLASSI[0], segno, valori))
            elif segno not in gia and (terne(riga) & vecchie or ha_un_esempio(riga)):
                trovate.append((percorso, i + 1, CLASSI[1] if terne(riga) & vecchie else CLASSI[2], segno, valori))
    return trovate


def _git(cartella, *argomenti: str) -> str:
    return subprocess.run(["git", "-C", str(cartella), *argomenti], capture_output=True, check=True).stdout.decode("utf-8", "replace")


def del_repository(radice: pathlib.Path) -> dict[str, str]:
    file = {}
    for nome in _git(radice, "ls-files", "-co", "--exclude-standard", "-z").split("\0"):
        if nome and not nome.startswith(ESCLUSI) and (radice / nome).is_file():
            try:
                file[nome] = (radice / nome).read_text(encoding="utf-8")
            except UnicodeDecodeError:
                pass  # un binario: lo ferma controlla_dati.py
    return file


def della_vecchia(repo: str) -> set[tuple[str, ...]]:
    trovate: set[tuple[str, ...]] = set()
    for nome in _git(repo, "ls-tree", "-r", "-z", "--name-only", "HEAD").split("\0"):
        if nome and not nome.startswith("tests/fixtures/") and not re.search(r"\.(png|jpg|xlsx|pdf|har|ico|woff2?)$", nome):
            testo = _git(repo, "show", f"HEAD:{nome}")
            for riga in testo_da_guardare(nome, testo)[0]:
                trovate |= terne(riga)
    return trovate


def main(argomenti: list[str], radice: pathlib.Path = RADICE) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("file", nargs="*")
    p.add_argument("--vere", required=True)
    p.add_argument("--vecchia")
    p.add_argument("--approvate")
    p.add_argument("--approva", action="store_true")
    p.add_argument("--approva-valori", action="store_true")
    p.add_argument("--mostra", action="store_true")
    a = p.parse_intermixed_args(argomenti)
    if pathlib.Path(a.vere).resolve().is_relative_to(radice):
        sys.exit("le risposte vere stanno fuori dal repository")
    veri = Veri([f.read_text(encoding="utf-8", errors="replace") for f in pathlib.Path(a.vere).rglob("*") if f.is_file()])
    gia = confronto.approvate(a.approvate)
    file = {k: v for k, v in del_repository(radice).items() if not a.file or k in a.file}
    trovate = controlla(file, veri, della_vecchia(a.vecchia) if a.vecchia else set(), gia)
    for percorso, riga, classe, _, valori in trovate:
        print(f"{percorso}:{riga}: {classe}" + (f"\t{', '.join(sorted(valori))}\t{file[percorso].split(chr(10))[riga - 1].strip()[:200]}" if a.mostra else ""))
    conti = collections.Counter(t[2] for t in trovate)
    print(f"{len(file)} file, {len(veri.numeri)} numeri e {len(veri.nomi)} nomi veri. Da guardare: " + ", ".join(f"{c} {conti[c]}" for c in CLASSI))
    if a.approvate and (a.approva or a.approva_valori):
        nuove = {t[3] for t in trovate} if a.approva else {confronto.impronta("valore", t[0], v) for t in trovate for v in t[4]}
        pathlib.Path(a.approvate).write_text("\n".join(sorted(gia | nuove)) + "\n", encoding="utf-8")
        return 0
    return 1 if trovate else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
