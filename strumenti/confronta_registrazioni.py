#!/usr/bin/env python3
"""Confronta le risposte sintetiche con risposte vere che stanno solo sul tuo computer: nessun valore vero deve ritrovarsi.

Uso: confronta_registrazioni.py CARTELLA [--approvate FILE [--approva]] [--mostra] [PORTALE...]
CARTELLA contiene le risposte vere (HAR, HTML, JSON), con il nome del portale nel percorso, e sta fuori dal repository.

Apre ogni livello (JSON dentro stringhe, HTML, script, payload di Nuxt, indirizzi) fino ai campi foglia e confronta:
  stesso campo   ogni valore, numeri piccoli compresi
  ovunque        numeri da 4 cifre in su e frasi, in qualunque campo dello stesso portale
Un numero vale in tutte le sue scritture: 123.000,00, 123,000, 123.000. I prezzi brevi (123K, 123,4) valgono le migliaia.
Le coincidenze si dividono in tre: valori scritti nella lista chiusa (strumenti/valori_ammessi.json), numeri del catalogo e
testi del catalogo. Per quelle del catalogo dà anche la media con altri semi: se è uguale, la coincidenza è un caso.
Una coincidenza che resta con tutti i semi non viene dal caso: l'ha scritta qualcuno in un modulo. Va guardata e approvata.

Confronta anche gli annunci interi: le righe di ogni elenco (JSON o blocchi HTML ripetuti), campo per campo, pesando di più
i valori rari. Un annuncio con quasi tutti gli attributi di uno vero, che resta con gli altri semi, è una combinazione
ricopiata anche se ogni valore da solo è comune. Lo stesso vale per tre o più attributi scritti nel modulo su un annuncio,
quindi uguali con ogni seme, se stanno insieme in un annuncio vero.

FILE tiene le impronte di ciò che è stato guardato (--approva le scrive) e sta fuori dal repository. Esce 1 se una
coincidenza fissa o una combinazione fissa non è approvata.
Stampa solo conteggi. --mostra stampa anche i valori: solo sul tuo terminale, mai in un registro o in una PR.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import html
import html.parser
import json
import math
import pathlib
import random
import re
import sys
import urllib.parse

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import genera_registrazioni as gen  # noqa: E402
import registrazioni as reg  # noqa: E402

VUOTI = {"br", "img", "input", "meta", "link", "hr", "source", "area", "base", "col", "wbr"}
ALTRI_SEMI = [f"confronto-{i}" for i in range(12)]


class _Pagina(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.pila: list[str] = []
        self.foglie: list[tuple[str, str]] = []
        self.pezzi: list[tuple[str, str]] = []

    def handle_starttag(self, tag, attributi):
        a = dict(attributi)
        nome = f"{tag}.{(a.get('class') or a.get('id') or a.get('type') or '').split(' ')[0]}"
        for k, v in attributi:
            if v and k not in ("class", "style"):
                chiave = a.get("name") or a.get("property") or a.get("itemprop") or "" if k in ("content", "value") else ""
                self.pezzi.append((f"{nome}@{k}{chiave}", v))
        if tag not in VUOTI:
            self.pila.append(nome)

    def handle_endtag(self, tag):
        for i in range(len(self.pila) - 1, -1, -1):
            if self.pila[i].startswith(tag + "."):
                del self.pila[i:]
                break

    def handle_data(self, testo):
        if testo.strip():
            self.pezzi.append((self.pila[-1] if self.pila else "", testo.strip()))


def _nuxt(elenco: list):
    """Gli oggetti di un payload di Nuxt rimandano per posizione: si rimette ogni valore sotto il suo campo."""
    for v in elenco:
        if isinstance(v, dict):
            for k, i in v.items():
                if type(i) is int and 0 <= i < len(elenco) and not isinstance(elenco[i], (dict, list)):
                    yield k, elenco[i]


def foglie(testo, campo: str = "", livello: int = 0):
    """(campo, valore) di ogni foglia, dentro qualunque involucro."""
    if isinstance(testo, dict):
        for k, v in testo.items():
            yield from foglie(v, k if isinstance(v, (dict, list)) or not campo else f"{campo.split('.')[-1]}.{k}", livello)
        return
    if isinstance(testo, list):
        for v in testo:
            yield from foglie(v, campo, livello)
        return
    if testo is None or isinstance(testo, bool):
        return
    if not isinstance(testo, str) or livello > 9:
        yield campo, str(testo)
        return
    t = testo.strip()
    if t[:1] in "[{" and len(t) > 2:
        try:
            dati = json.loads(t)
        except ValueError:
            pass
        else:
            if isinstance(dati, list) and "NUXT" in campo:
                for k, v in _nuxt(dati):
                    yield from foglie(v, k, livello + 1)
            else:
                yield from foglie(dati, campo, livello + 1)
            return
    if re.search(r"<[a-zA-Z!/]", t):
        p = _Pagina()
        p.feed(t)
        for c, v in p.pezzi:
            yield from foglie(v, c if "<" not in v[:1] else campo, livello + 1)
        return
    if re.match(r"https?:|/", t) and not re.search(r"\s", t):
        u = urllib.parse.urlsplit(t)
        for k, v in urllib.parse.parse_qsl(u.query):
            yield from foglie(v, f"?{k}", livello + 1)
        yield campo, urllib.parse.unquote(u.path)
        return
    if re.search(r"[\w\"']\s*[:=]\s*[\"'\[{\d]", t) and len(t) > 40:  # uno script: coppie nome e valore, e stringhe con JSON dentro
        for m in re.finditer(r"([\w$-]+)[\"']?\s*[:=(]\s*(\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|-?\d+(?:\.\d+)?)", t):
            v = m[2]
            if v[0] == '"':
                try:
                    v = json.loads(v)
                except ValueError:
                    v = v[1:-1]
            else:
                v = v.strip("'")
            yield from foglie(v, m[1], livello + 1)
        for m in re.finditer(r"(?<=[\[,(])\s*(\"(?:\\.|[^\"\\])*\")", t):
            try:
                yield from foglie(json.loads(m[1]), campo, livello + 1)
            except ValueError:
                pass
        return
    yield campo, html.unescape(t)


def numeri(valore: str):
    """I numeri di un valore come cifre intere, e in migliaia se il valore è un prezzo breve."""
    for m in reg.NUMERO.finditer(valore):
        if re.search(rf"[{reg.LETTERE}\d]", valore[max(0, m.start() - 1):m.start()] + valore[m.end():m.end() + 1].replace("K", "")):
            continue  # un pezzo di un codice
        n = reg._cifre(m[0]).lstrip("0") or "0"
        yield n
        if valore[m.end():m.end() + 1] == "K" or re.fullmatch(r"\d{2,3},\d", valore.strip(" €")):
            intero, _, decimale = m[0].replace(".", ",").partition(",")
            yield str(int(intero) * 1000 + int((decimale or "0")[:3].ljust(3, "0")))


def testo_pulito(v: str) -> str:
    return re.sub(r"\s+", " ", v).strip().lower()


class Valori:
    def __init__(self, testi) -> None:
        self.campi: dict[str, set[str]] = collections.defaultdict(set)
        self.lunghi: set[str] = set()
        self.frasi: set[str] = set()
        self.scritto: dict[str, str] = {}  # il valore com'era, con le maiuscole che dividono i nomi composti
        self.foglie = 0
        for testo in testi:
            for campo, v in foglie(testo):
                self.foglie += 1
                campo = re.sub(r"\d+", "9", campo.lower())
                self.campi[campo].add(testo_pulito(v))
                self.scritto[testo_pulito(v)] = v
                for n in numeri(v):
                    self.campi[campo].add(n)
                    if len(n) >= 4:
                        self.lunghi.add(n)
                if re.search(f"[{reg.LETTERE}]{{3}}", v):
                    self.frasi.add(testo_pulito(v))


def coincidenze(nuovi: Valori, veri: Valori) -> set[tuple[str, str]]:
    stesso = {(c, v) for c, vv in nuovi.campi.items() for v in vv & veri.campi.get(c, set())}
    return stesso | {("ovunque", v) for v in (nuovi.lunghi & veri.lunghi) | (nuovi.frasi & veri.frasi)}


def in_lista(valore: str, modulo: str) -> bool:
    """Ogni pezzo del valore è scritto nella lista del modulo o del catalogo."""
    liste = [reg.LISTA["moduli"].get(m, {}) for m in (modulo, "catalogo")]
    noti = {p for x in liste for t in ("numeri", "parole") for p in x.get(t, "").split()}
    noti |= {reg._cifre(p) for p in noti if p[0].isdigit()}
    return all(v in noti or (t == "numeri" and reg._cifre(v) in noti) for t, v in reg._pezzi(valore))


def classi(nuovi: Valori, veri: Valori, modulo: str) -> dict[str, set[tuple[str, str]]]:
    esito: dict[str, set] = {"lista": set(), "numeri corti": set(), "numeri lunghi": set(), "testi": set()}
    for c, v in coincidenze(nuovi, veri):
        dove = "lista" if in_lista(nuovi.scritto.get(v, v), modulo) else "testi" if re.search(f"[{reg.LETTERE}]", v) else \
            "numeri lunghi" if len(re.sub(r"\D", "", v)) >= 4 else "numeri corti"
        esito[dove].add((c, v))
    return esito


def testi_di(portale: str, seme: str = gen.SEME) -> list[str]:
    return [v.decode("utf-8") for v in gen.genera([portale], seme).values()]


# --- annunci interi ---

class _Albero(html.parser.HTMLParser):
    """Un nodo è [nome, testi e attributi, figli]."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.radice: list = ["", [], []]
        self.pila = [self.radice]

    def handle_starttag(self, tag, attributi):
        classe = (dict(attributi).get("class") or "").split(" ")[0]
        nodo = [f"{tag}.{re.sub(r'[0-9]+', '9', classe)}", [(k, v) for k, v in attributi if v and k not in ("style", "id")], []]
        self.pila[-1][2].append(nodo)
        if tag not in VUOTI:
            self.pila.append(nodo)

    def handle_endtag(self, tag):
        for i in range(len(self.pila) - 1, 0, -1):
            if self.pila[i][0].startswith(tag + "."):
                del self.pila[i:]
                break

    def handle_data(self, testo):
        if testo.strip():
            self.pila[-1][1].append(("", testo.strip()))


def _campi(x, campo: str = "", livello: int = 0) -> dict[str, str]:
    """I valori di un elemento di un elenco, piatti. Un elenco interno vale il numero, i valori semplici e i primi elementi."""
    if isinstance(x, dict):
        return {k: v for n, w in x.items() for k, v in _campi(w, f"{campo}.{n}", livello + 1).items()} if livello < 10 else {}
    if isinstance(x, list):
        semplici = [str(v) for v in x if not isinstance(v, (dict, list))]
        dentro = {k: v for i, w in enumerate(x[:6]) if isinstance(w, dict) for k, v in _campi(w, f"{campo}.{i}", livello + 1).items()}
        return {f"{campo}#": str(len(x))} | ({campo: "|".join(semplici)} if semplici else {}) | dentro
    return {campo: str(x)}


def _campi_nodo(nodo, campo: str = "") -> dict[str, str]:
    trovati: dict[str, str] = {}
    for k, v in nodo[1]:
        chiave = f"{campo}@{k}"
        trovati[chiave] = f"{trovati[chiave]}|{v}" if chiave in trovati else v
    for figlio in nodo[2]:
        for k, v in _campi_nodo(figlio, f"{campo}/{figlio[0]}").items():
            trovati[k] = f"{trovati[k]}|{v}" if k in trovati else v
    return trovati


def _rimonta(elenco: list, i, livello: int = 0):
    """Un payload di Nuxt rimesso com'era: ogni numero è la posizione del suo valore."""
    if type(i) is not int or not 0 <= i < len(elenco) or livello > 12:
        return None
    v = elenco[i]
    if isinstance(v, dict):
        return {k: _rimonta(elenco, j, livello + 1) for k, j in v.items()}
    if isinstance(v, list):
        if len(v) == 2 and isinstance(v[0], str):  # ["Reactive", 1]
            return _rimonta(elenco, v[1], livello + 1)
        return [_rimonta(elenco, j, livello + 1) for j in v]
    return v


def elenchi(testo, dove: str = "", livello: int = 0):
    """(posizione, [elemento, ...]) di ogni elenco di almeno 3 elementi con campi, dentro qualunque involucro."""
    if livello > 40:
        return
    if isinstance(testo, dict):
        for k, v in testo.items():
            yield from elenchi(v, f"{dove}.{re.sub(r'[0-9]+', '9', str(k))}", livello + 1)
    elif isinstance(testo, list):
        righe = [_campi(x) for x in testo if isinstance(x, dict)]
        if len(righe) >= 3:
            yield dove, righe
        for v in testo:
            yield from elenchi(v, dove, livello + 1)
    elif isinstance(testo, str) and len(testo) > 40:
        t = testo.strip()
        if t[0] in "[{":
            try:
                dati = json.loads(t)
            except ValueError:
                pass
            else:
                if isinstance(dati, list) and dati and isinstance(dati[0], (dict, list)) and any(type(v) is str for v in dati):
                    dati = [_rimonta(dati, i) for i in range(len(dati)) if isinstance(dati[i], list)]
                yield from elenchi(dati, dove, livello + 1)
                return
        if re.match(r"<[a-zA-Z!/]", t):
            albero = _Albero()
            albero.feed(t)
            yield from _elenchi_nodo(albero.radice, dove, livello + 1)
        else:  # uno script: x = {...}, JSON.parse("...")
            for m in re.finditer(r"(?:=|\()\s*(?=[\[{\"])", t):
                try:
                    dati, fine = json.JSONDecoder().raw_decode(t, m.end())
                except ValueError:
                    continue
                if fine - m.end() > 200:
                    yield from elenchi(dati, dove + "=", livello + 1)


def _elenchi_nodo(nodo, dove: str, livello: int):
    per_nome: dict[str, list] = collections.defaultdict(list)
    for figlio in nodo[2]:
        per_nome[figlio[0]].append(figlio)
    for nome, figli in per_nome.items():
        if len(figli) >= 3:
            yield f"{dove}/{nome}", [_campi_nodo(f) for f in figli]
    for figlio in nodo[2]:
        yield from _elenchi_nodo(figlio, f"{dove}/{figlio[0]}", livello)
    for _, v in nodo[1]:
        yield from elenchi(v, dove, livello + 1)


def tutti_gli_elenchi(testi) -> dict[str, list[list[dict]]]:
    trovati = collections.defaultdict(list)
    for testo in testi:
        for dove, righe in elenchi(testo):
            trovati[dove].append(righe)
    return trovati


QUASI = 0.85      # quota degli attributi, pesati, uguali a quelli di un annuncio vero
BIT_MINIMI = 8    # sotto, la combinazione è comune: due annunci qualunque possono averla
SCARTI = 3        # di quante deviazioni l'ordine degli annunci somiglia a quello vero più di un ordine a caso


def _attributi(righe: list[dict]) -> dict[str, dict]:
    """campo -> valore -> bit. Contano i campi che si ripetono fra gli annunci (locali, piano, ascensore): un id o un
    titolo cambia sempre e nasconderebbe la copia. Ogni valore pesa quanto è raro nell'elenco vero."""
    conti = {}
    for k in {k for x in righe for k in x}:
        c = collections.Counter(x.get(k) for x in righe)
        if 1 < len(c) <= max(2, len(righe) * 0.6):
            conti[k] = {v: -math.log2(q / len(righe)) for v, q in c.items()}
    return conti


def _corti(righe: list[dict]) -> list[dict]:
    """I nomi dei campi senza il percorso: una pagina sfoltita annida meno, ma chiama i campi allo stesso modo."""
    return [{"/".join(re.split(r"[/.](?=[^/.])", k)[-2:]) if "/" not in k else k.rsplit("/", 1)[-1]: v for k, v in x.items()} for x in righe]


def ricopiati(nuovi: dict, veri: dict) -> set[tuple]:
    """Gli annunci con quasi tutti gli attributi di uno vero, e gli elenchi che seguono quelli veri posizione per posizione."""
    trovati = set()
    nuovi_corti = [(d, _corti(r)) for d, rr in nuovi.items() for r in rr]
    for dove, righe in ((d, _corti(r)) for d, rr in veri.items() for r in rr):
        conti = _attributi(righe)
        if len(conti) < 3:
            continue
        for dove_nuovo, finte in nuovi_corti:
            presenti = {k for x in finte for k in x}
            pesi = {k: v for k, v in conti.items() if k in presenti}
            if len(pesi) < 3:
                continue
            uguali = [[sum(p[y.get(k)] for k, p in pesi.items() if x.get(k) == y.get(k)) for y in righe] for x in finte]
            tutti = [sum(p[y.get(k)] for k, p in pesi.items()) for y in righe]
            for i, riga in enumerate(uguali):
                if any(u >= BIT_MINIMI and u >= QUASI * q for u, q in zip(riga, tutti)):
                    trovati.add(("annuncio", dove_nuovo, i))
            n = min(len(finte), len(righe))
            if n >= 5:
                caso = random.Random(0)
                in_ordine = sum(uguali[i][i] for i in range(n))
                a_caso = [sum(uguali[i][j] for i, j in enumerate(caso.sample(range(n), n))) for _ in range(200)]
                scarto = (sum((x - sum(a_caso) / 200) ** 2 for x in a_caso) / 200) ** 0.5
                if scarto and (in_ordine - sum(a_caso) / 200) / scarto >= SCARTI:
                    trovati.add(("ordine", dove_nuovo, dove))
    return trovati


def attributi_uguali(per_seme: list[dict], veri: dict) -> set[tuple]:
    """Gli annunci con almeno tre attributi scritti da qualcuno, uguali con ogni seme, che stanno insieme in un annuncio vero.

    Trova anche una copia parziale: il resto dell'annuncio può cambiare."""
    trovati = set()
    veri_corti = [(r, c) for rr in veri.values() for r in map(_corti, rr) if len(c := _attributi(r)) >= 3]
    for dove, elenchi_nuovi in per_seme[0].items():
        for n in range(len(elenchi_nuovi)):
            stessi = [_corti(x[dove][n]) for x in per_seme if len(x.get(dove, ())) > n]
            if len(stessi) < len(per_seme):
                continue
            for i in range(min(map(len, stessi))):
                fissi = set.intersection(*(set(x[i].items()) for x in stessi))
                fissi = {(k, v) for k, v in fissi if any(y.get(k) != v for y in stessi[0])}  # uguale in tutte le righe: è la pagina
                for righe, conti in veri_corti if len(fissi) >= 3 else ():
                    # un campo con un valore solo, o assente, dice com'è fatta la pagina e non com'è la casa
                    pesi = {k: conti[k].get(v, 0) for k, v in fissi if len(conti.get(k, {}).keys() - {None}) > 1}
                    for y in righe:
                        uguali = [w for k, w in pesi.items() if w and y.get(k) == dict(fissi)[k]]
                        if len(uguali) >= 3 and len(uguali) >= QUASI * len(pesi) and sum(uguali) >= BIT_MINIMI:
                            trovati.add(("attributi uguali", dove, i))
    return trovati


# --- approvazioni ---

def impronta(*pezzi) -> str:
    return hashlib.sha256("\0".join(map(str, pezzi)).encode()).hexdigest()


def approvate(file: str | None) -> set[str]:
    if not file:
        return set()
    percorso = pathlib.Path(file).resolve()
    if percorso.is_relative_to(gen.RADICE):
        sys.exit("le approvazioni stanno fuori dal repository")
    return set(percorso.read_text(encoding="utf-8").split()) if percorso.exists() else set()


def main(argomenti: list[str]) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("cartella")
    p.add_argument("portali", nargs="*")
    p.add_argument("--approvate")
    p.add_argument("--approva", action="store_true")
    p.add_argument("--mostra", action="store_true")
    a = p.parse_intermixed_args(argomenti)
    if pathlib.Path(a.cartella).resolve().is_relative_to(gen.RADICE):
        sys.exit("le risposte vere stanno fuori dal repository")
    gia, da_approvare = approvate(a.approvate), set()
    for portale in a.portali or gen.PORTALI:
        file = [f for f in pathlib.Path(a.cartella).rglob("*") if f.is_file() and portale in f.as_posix().lower()]
        if not file:
            print(f"{portale}: nessuna risposta vera da confrontare")
            continue
        testi_veri = [f.read_text(encoding="utf-8", errors="replace") for f in file]
        testi = {s: testi_di(portale, s) for s in (gen.SEME, *ALTRI_SEMI)}
        veri, nuovi = Valori(testi_veri), Valori(testi[gen.SEME])
        c = classi(nuovi, veri, portale)
        altri = [classi(Valori(testi[s]), veri, portale) for s in ALTRI_SEMI]
        conti = "; ".join(f"{k} {len(v)}" + ("" if k == "lista" else f" (altri semi: {sum(len(x[k]) for x in altri) / len(altri):.1f})") for k, v in c.items())
        print(f"{portale}: {nuovi.foglie} foglie nuove contro {veri.foglie} vere in {len(file)} file. Coincidenze: {conti}")

        fisse = {x for v in c.values() for x in v}
        for altro in altri:
            fisse &= {x for v in altro.values() for x in v}
        elenchi_veri = tutti_gli_elenchi(testi_veri)
        per_seme = [tutti_gli_elenchi(testi[s]) for s in (gen.SEME, *ALTRI_SEMI)]
        combinazioni, *negli_altri = [ricopiati(x, elenchi_veri) for x in per_seme]
        combinazioni_fisse = {x for x in combinazioni if sum(x in y for y in negli_altri) >= len(ALTRI_SEMI) * 0.75}
        combinazioni_fisse |= attributi_uguali(per_seme, elenchi_veri)
        nuove = {impronta(portale, *x): x for x in fisse | combinazioni_fisse}
        mancano = {k: x for k, x in nuove.items() if k not in gia}
        da_approvare |= mancano.keys()
        print(f"    con tutti i semi: {len(fisse)} coincidenze. Annunci quasi uguali a uno vero: {len(combinazioni)} "
              f"(altri semi: {sum(map(len, negli_altri)) / len(ALTRI_SEMI):.1f}), fissi {len(combinazioni_fisse)}. Da guardare: {len(mancano)}")
        if a.mostra:
            for x in sorted(mancano.values(), key=str):
                print("    da guardare\t" + "\t".join(str(v)[:120] for v in x))
            for k, v in c.items():
                for campo, valore in sorted(v - fisse):
                    print(f"    {k}\t{campo}\t{valore[:120]}")
    if a.approva and a.approvate:
        pathlib.Path(a.approvate).write_text("\n".join(sorted(gia | da_approvare)) + "\n", encoding="utf-8")
        print(f"approvate {len(da_approvare)} voci")
        return 0
    return 1 if da_approvare else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
