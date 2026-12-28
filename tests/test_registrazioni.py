"""Le risposte di prova vengono tutte dal generatore, e nei generatori passa solo ciò che è in lista. I casi sono inventati."""
import importlib.util
import json
import pathlib
import re
import subprocess
import sys

import pytest

RADICE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE / "strumenti"))
import confronta_registrazioni as confronto  # noqa: E402
import genera_registrazioni as gen  # noqa: E402
import registrazioni as reg  # noqa: E402

_spec = importlib.util.spec_from_file_location("controlla_dati", RADICE / "strumenti" / "controlla_dati.py")
dati = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dati)

LISTA = {"moduli": {"finto": {"numeri": "1 20", "parole": "casa prezzo url"}}}
VALORI = {
    "numero fuori lista": ["61", "4", "2051", "170000", "170.000", "170,000", "44.0001", "0,5", "01/02/2051", "10:00", "170 K"],
    "parola fuori lista": ["Ornitorinco", "Città", "casaOrnitorinco", "a1b2c3", "170K", "Š", "id_ornitorinco"],
}
DOVE = {
    "stringa": lambda v: f"x = {v!r}",
    "f-string": lambda v: f"x = f'casa {{url}} {v}'",
    "chiave": lambda v: f"x = {{{v!r}: 1}}",
    "html": lambda v: f"x = '<a href=\"{v}\">casa</a>'",
    "argomento": lambda v: f"casa(url={v!r})",
    "predefinito": lambda v: f"def casa(url={v!r}):\n    return url",
}


@pytest.mark.parametrize("dove", DOVE)
@pytest.mark.parametrize("tipo, valore", [(t, v) for t, vv in VALORI.items() for v in vv])
def test_un_valore_scritto_in_un_modulo_deve_stare_nella_lista(dove, tipo, valore):
    trovati = reg.fuori_lista("finto", "url = 1\n" + DOVE[dove](valore), LISTA)
    assert (2, tipo) in trovati


@pytest.mark.parametrize("riga", ["x = 61", "x = 61_000", "x = 44.01", "x = -7", "casa(1, 61)", "x = c.intero(1, 61)"])
def test_vale_anche_per_i_numeri_del_codice(riga):
    assert reg.fuori_lista("finto", riga, LISTA) == [(1, "numero fuori lista")]


@pytest.mark.parametrize("riga", ["import os", "from pathlib import Path", "x = open('casa')", "from motore import casa", "x = eval('1')", "x = b'casa'"])
def test_un_modulo_non_legge_file_e_non_importa_altro(riga):
    assert (1, reg.TIPI["vietati"]) in reg.fuori_lista("finto", riga, LISTA)


def test_passa_cio_che_e_in_lista_e_la_lista_e_di_quel_modulo_solo():
    testo = '"""Descrizione."""\nx = {"urlPrezzo": 20, "url": f"casa {1}"}'
    assert reg.fuori_lista("finto", testo, LISTA) == []
    assert reg.fuori_lista("altro", testo, LISTA)


def test_i_file_sono_quelli_del_generatore_e_i_valori_quelli_della_lista():
    assert gen.controlla() == []


def test_la_lista_non_ha_voci_che_nessun_modulo_scrive():
    for f in gen.MODULI.glob("*.py"):
        usati = {(t, v) for _, t, v in reg.scritti(f.read_text(encoding="utf-8"))}
        assert not {(t, v) for t, vv in reg.LISTA["moduli"][f.stem].items() for v in vv.split()} - usati, f.stem


def test_due_esecuzioni_danno_gli_stessi_byte():
    uscite = [subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, 'strumenti'); import genera_registrazioni as g, hashlib;"
                              "print(hashlib.sha256(repr(sorted(g.genera().items())).encode()).hexdigest())"], cwd=RADICE,
                             env={"PYTHONHASHSEED": s, "SYSTEMROOT": __import__("os").environ.get("SYSTEMROOT", "")},
                             capture_output=True, text=True, check=True).stdout for s in ("1", "2")]
    assert uscite[0] == uscite[1]


@pytest.mark.parametrize("modulo", gen.PORTALI)
def test_con_un_altro_seme_cambiano_tutti_i_valori_che_non_sono_in_lista(modulo):
    """Se un numero resta uguale con semi diversi non viene dal catalogo: deve essere scritto nel modulo, che la lista controlla."""
    fissi = set.intersection(*(confronto.Valori(confronto.testi_di(modulo, f"prova-{i}")).lunghi for i in range(5)))
    scritti = [(gen.MODULI / f"{m}.py").read_text(encoding="utf-8") for m in (modulo, "catalogo")]
    assert fissi - reg.cifre_generate(scritti) == set()


def test_il_confronto_trova_un_valore_vero_in_ogni_scrittura():
    vere = confronto.Valori(['{"price": 123450, "mq": 83, "titolo": "Attico Ornitorinco"}', '<b class="prezzo">124K</b>'])
    for nuova in ('{"price": "123.450,00 €"}', '{"altro": "123,450"}', "<i>123450.0</i>", '{"a": "{\\"b\\": \\"124.000\\"}"}', '{"x": "attico ornitorinco"}', '{"mq": "83"}'):
        assert confronto.coincidenze(confronto.Valori([nuova]), vere), nuova
    assert confronto.coincidenze(confronto.Valori(['{"price": 123451, "locali": 83}']), vere) == set()


def test_differenze_dice_il_file_e_mai_il_contenuto(tmp_path):
    (tmp_path / "a.json").write_text("Ornitorinco", encoding="utf-8")
    (tmp_path / "b.json").write_text("Ornitorinco", encoding="utf-8")
    assert gen.differenze({"a.json": b"casa", "c.json": b"casa"}, tmp_path) == [
        "tests/fixtures/a.json: diverso da quello generato", "tests/fixtures/b.json: non viene dal generatore", "tests/fixtures/c.json: manca"]


def test_il_test_di_un_portale_cita_solo_valori_delle_risposte():
    cifre, parole = reg.cifre_generate(["€ 123.450,00, id 5512345"]), reg.parole_generate(["Via Badelomo"])
    assert reg.fuori_dalle_risposte("assert 123450, '5512345', 'Via Badelomo', 85", cifre, parole) == []
    assert reg.fuori_dalle_risposte("uno\nassert 123_451", cifre, parole) == [(2, "numero che le risposte generate non hanno")]
    assert reg.fuori_dalle_risposte("'Via Ornitorinco'", cifre, parole) == [(1, "nome di strada fuori lista")]


@pytest.mark.parametrize("nome, contenuto", [
    ("foto.png", b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR"), ("elenco.xlsx", b"PK\x03\x04" + b"\0" * 30), ("visura.pdf", b"%PDF-1.7\n")])
def test_un_file_binario_tra_i_test_ferma(nome, contenuto):
    assert "file binario" in dati.controlla_dati(f"tests/fixtures/{nome}", contenuto)[0][2]


@pytest.mark.parametrize("testo, tipo", [
    ("id 98123457", "numero fuori lista"), ("Via Ornitorinco 4", "nome di strada fuori lista"), ("in via dell'Esempio, 4", None),
    ("codice X9812345", "codice fuori lista"), ("viale degli Ornitorinchi", "nome di strada fuori lista"), ("prezzo 250000", None),
    ("prezzo 171717", "numero fuori lista"), ("Via Prova 14", None), ("via Chrome", None)])
def test_codice_e_documenti_seguono_una_lista_piu_corta(testo, tipo):
    assert {t for _, _, t in dati.controlla_dati("docs/x.md", testo.encode())} == ({tipo} if tipo else set())
