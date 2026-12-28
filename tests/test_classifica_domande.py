"""Compravendite e successioni dal testo OCR della Domanda: il titolo dopo «sulla base» decide."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("classifica", Path(__file__).parents[1] / "plugin/strumenti/classifica_domande.py")
classifica = importlib.util.module_from_spec(spec)
spec.loader.exec_module(classifica)


def test_il_passo_del_titolo_decide_anche_se_il_resto_cita_altro():
    vendita = "Prima riga di prova.\nsulla base della compravendita di esempio, da chi " \
              "aveva avuto la casa in eredità"
    assert classifica.titolo(vendita) == ("compravendita", "passo del titolo")
    eredita = "sulla base: di un certificato di eredità di esempio"
    assert classifica.titolo(eredita) == ("successione", "passo del titolo")


def test_senza_passo_del_titolo_si_cerca_nel_resto_e_allegato_non_e_un_legato():
    assert classifica.titolo("una donazione di esempio") == ("donazione", "resto del testo")
    assert classifica.titolo("due fogli allegati di prova; nient'altro") == (
        "da leggere", "nessuna parola chiave")


def test_le_pagine_dello_stesso_gn_si_uniscono():
    testi = classifica.per_gn({"901-2051-Domanda-p2.png": "due", "901-2051-Domanda-p1.png": "uno", "902-2051-Domanda-p1.png": "x"})
    assert testi == {"901-2051": "\nuno\ndue", "902-2051": "\nx"}
