"""I confronti con le risposte vere: ogni classe di residuo si deve trovare. Qui anche le risposte «vere» sono inventate."""
import importlib.util
import json
import pathlib
import random
import sys

import pytest

STRUMENTI = pathlib.Path(__file__).resolve().parent.parent / "strumenti"
sys.path.insert(0, str(STRUMENTI))
import confronta_registrazioni as registrate  # noqa: E402

_spec = importlib.util.spec_from_file_location("confronta_testi", STRUMENTI / "confronta_testi.py")
testi = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(testi)


def u(*pezzi: str) -> str:
    return "".join(pezzi)


VIA, FORNITORE = u("Orni", "torinco"), u("Zuzz", "urello")
PREZZO, CODICE = u("171", "717"), u("qx77", "zk01")
VERE = json.dumps({"annunci": [
    {"id": CODICE, "address": f"Via {VIA} 14", "agencyName": f"Studio {FORNITORE}", "price": int(PREZZO), "mq": 61, "distanza": 37,
     "description": "una casa di prova con il giardino e la veranda, scritta per i test, abbastanza lunga da essere prosa vera"},
    {"id": "b", "address": u("Via ", "Prova"), "agencyName": u("Studio ", "Uno"), "price": 1000, "mq": 99, "distanza": 12, "description": ""},
    {"id": "c", "address": u("Via ", "Prova"), "agencyName": u("Studio ", "Due"), "price": 2000, "mq": 40, "distanza": 25, "description": ""}]})
VERI = testi.Veri([VERE])
VECCHIA = testi.terne("il ripiego scatta con 48 stanze e 7 cantine")


def classi(nome: str, testo: str, gia=frozenset()) -> list[tuple[int, str]]:
    return [(riga, classe) for _, riga, classe, _, _ in testi.controlla({nome: testo}, VERI, VECCHIA, set(gia))]


def con_punto(n: str, segno: str) -> str:
    return f"{n[:3]}{segno}{n[3:]}"


RESIDUI = {
    "via": f"in Via {VIA}", "via in uno slug": f"/annunci/via-{VIA.lower()}/", "prezzo": PREZZO, "prezzo con il punto": con_punto(PREZZO, "."),
    "prezzo con lo spazio": con_punto(PREZZO, " "), "prezzo con i decimali": con_punto(PREZZO, ".") + ",00",
    "prezzo in migliaia": f"{PREZZO[:3]},{PREZZO[3:]} mila", "prezzo in milioni": f"0,{PREZZO} mln", "codice": f"id {CODICE}",
    "due misure dello stesso annuncio": "61 mq a 37 metri",
}


@pytest.mark.parametrize("nome", ["docs/x.md", "plugin/x.py", "tests/test_x.py", "plugin/x.json"])
@pytest.mark.parametrize("residuo", RESIDUI.values(), ids=RESIDUI)
def test_un_valore_vero_si_trova_in_ogni_scrittura_e_in_ogni_file(nome, residuo):
    riga = f"# esempio: {residuo}" if nome.endswith(".py") else f'"nota": "{residuo}"'
    assert classi(nome, f"\n{riga}\n") == [(2, "valore vero")]


@pytest.mark.parametrize("riga", [
    f"{FORNITORE.upper()}_ID = 1", f"def scheda{FORNITORE}(): pass", f'x = "Via {VIA[:4]}" "{VIA[4:]}"', f'x = "Via {VIA[:4]}" + "{VIA[4:]}"',
    f"ANNUNCIO_{PREZZO} = 1", f"{CODICE} = 1",
    f'x = ("Via {VIA[:4]}"\n     "{VIA[4:]}")', f'x = u("{PREZZO[:2]}", "{PREZZO[2:]}")'])
def test_un_nome_dentro_una_variabile_o_un_valore_spezzato_si_trova(riga):
    assert (1, "valore vero") in classi("tests/test_x.py", riga)


def test_due_misure_di_annunci_diversi_non_sono_un_residuo_ma_vanno_guardate():
    assert classi("docs/x.md", "61 mq a 25 metri") == [(1, "mai guardata")]


def test_un_pezzo_della_vecchia_versione_si_trova_anche_con_numeri_di_una_cifra():
    assert classi("plugin/x.py", "# scatta con 48 stanze") == classi("plugin/x.py", "# e 7 cantine") == [(1, "vecchia versione")]


@pytest.mark.parametrize("riga", ["# il piano è 6", '# come "Bilocale in centro", detto da Livia', "assert piano == 6"])
def test_ogni_altro_esempio_resta_da_guardare(riga):
    assert classi("tests/test_x.py", riga) == [(1, "mai guardata")]


def test_il_codice_senza_esempi_e_la_prosa_comune_passano():
    assert classi("plugin/x.py", "def cerca(casa, giardino=None):\n    # Una casa con il giardino.\n    return casa") == []


def test_una_riga_approvata_passa_finche_non_cambia_e_un_valore_vero_la_ferma_comunque():
    guardata = {testi.confronto.impronta("docs/x.md", "Bilocale di 61 mq")}
    assert classi("docs/x.md", "Bilocale di 61 mq", guardata) == []
    assert classi("docs/x.md", "Bilocale di 62 mq", guardata) == [(1, "mai guardata")]
    vera = f"Bilocale a {PREZZO}"
    assert classi("docs/x.md", vera, {testi.confronto.impronta("docs/x.md", vera)}) == [(1, "valore vero")]


@pytest.mark.parametrize("tipo", ["Via", "Località", "localita", "Frazione", "Calle", "Carrer", "Ruga", "Vico", "vicoletto"])
def test_il_nome_dopo_una_denominazione_stradale_e_un_nome_vero(tipo):
    assert testi.Veri([json.dumps({"testo": f"casa in {tipo} {VIA} 14"})]).nomi == {VIA.lower()}


def test_un_valore_approvato_in_un_file_resta_vero_negli_altri():
    guardato = {testi.confronto.impronta("valore", "docs/x.md", PREZZO)}
    assert classi("docs/x.md", f"a {PREZZO}", guardato) == [(1, "mai guardata")]
    assert classi("docs/y.md", f"a {PREZZO}", guardato) == [(1, "valore vero")]


def test_le_approvazioni_e_le_risposte_vere_non_stanno_nel_repository():
    with pytest.raises(SystemExit):
        testi.main(["--vere", str(STRUMENTI)])
    with pytest.raises(SystemExit):
        registrate.approvate(str(STRUMENTI / "guardate.txt"))


# --- annunci interi ---

def annunci(seme: int, n: int = 12) -> list[dict]:
    caso = random.Random(seme)
    return [{"id": f"{seme}-{i}", "locali": caso.randint(1, 5), "piano": caso.randint(0, 6), "bagni": caso.randint(1, 3),
             "classe": caso.choice("ABCDEFG"), "stato": caso.choice(["nuovo", "buono", "da rifare"]), "ascensore": caso.choice([True, False])}
            for i in range(n)]


def pagina(righe: list[dict]) -> str:
    return "<html><body>" + "".join("<div class='card'>" + "".join(f"<span class='{k}'>{v}</span>" for k, v in x.items()) + "</div>" for x in righe) + "</body></html>"


INVOLUCRI = {"json": lambda r: json.dumps({"dati": {"elenco": r}}), "json in un har": lambda r: json.dumps({"log": [{"text": json.dumps({"elenco": r})}]}),
             "html": pagina, "script": lambda r: "<script>window.stato = " + json.dumps({"elenco": r, "altro": "x" * 200}) + "</script>"}


def trovati(nuovi: list[dict], veri: list[dict], involucro) -> set[str]:
    a, b = (registrate.tutti_gli_elenchi([involucro(x)]) for x in (nuovi, veri))
    return {x[0] for x in registrate.ricopiati(a, b)}


@pytest.mark.parametrize("involucro", INVOLUCRI.values(), ids=INVOLUCRI)
def test_un_annuncio_ricopiato_si_trova_anche_in_un_altra_posizione_e_con_un_altro_id(involucro):
    veri, nuovi = annunci(1), annunci(2)
    assert trovati(nuovi, veri, involucro) == set()
    nuovi[9] = veri[3] | {"id": "inventato"}
    assert trovati(nuovi, veri, involucro) == {"annuncio"}


def test_una_copia_parziale_si_trova_perche_resta_ferma_con_ogni_seme():
    veri = registrate.tutti_gli_elenchi([pagina(annunci(1, 24))])
    semi = [annunci(s, 24) for s in range(2, 8)]
    assert registrate.attributi_uguali([registrate.tutti_gli_elenchi([pagina(x)]) for x in semi], veri) == set()
    copia = {k: v for k, v in annunci(1, 24)[3].items() if k in ("locali", "piano", "classe", "stato")}
    for x in semi:
        x[9] |= copia
    assert {x[::2] for x in registrate.attributi_uguali([registrate.tutti_gli_elenchi([pagina(x)]) for x in semi], veri)} == {("attributi uguali", 9)}


def test_un_attributo_ricopiato_su_tutti_gli_annunci_nello_stesso_ordine_si_trova():
    veri, nuovi = annunci(1, 24), annunci(2, 24)
    assert "ordine" not in trovati(nuovi, veri, INVOLUCRI["json"])
    for x, y in zip(nuovi, veri):
        x["piano"], x["classe"] = y["piano"], y["classe"]
    assert "ordine" in trovati(nuovi, veri, INVOLUCRI["json"])
