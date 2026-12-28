"""Le forme in cui i portali scrivono piano, ascensore, vista e comune, con valori inventati."""
from dataclasses import replace

import pytest

from motore.normalizza import nel_comune, normalizza, stesso_comune
from motore.portali.modello import Annuncio

BASE = Annuncio(portale="finto", id="1", url="https://finto.example/1", titolo=None, prezzo=None, mq=None,
                locali=None, bagni=None, piano=None, ascensore=None, indirizzo=None, zona=None, lat=None,
                lon=None, descrizione=None, foto=None, agenzia=None, condizione=None, caratteristiche=[],
                ribasso_pct=None, letto_il="2026-11-16T10:00:00Z")


def annuncio(**campi) -> Annuncio:
    return replace(BASE, **campi)


@pytest.mark.parametrize("portale, piano, breve", [
    ("immobiliare", "7°, con ascensore", "7"),
    ("immobiliare", "8° piano, con ascensore", "8"),
    ("immobiliare", "Piano terra, con ascensore", "T"),
    ("immobiliare", "9°", "9"),
    ("immobiliare", "2 piani: da 7° a 8°, con ascensore", "7 - 8"),
    ("idealista", "6º piano", "6"),
    ("idealista", "Piano terra", "T"),
    ("idealista", "Piano rialzato", "R"),
    ("idealista", "Seminterrato", "S"),
    ("casait", "6° piano", "6"),
    ("casadaprivato", "Sesto piano", "6"),
    ("casadaprivato", "Nono piano", "9"),
    ("subito", "0", "T"),
    ("subito", "Rialzato", "R"),
    ("subito", "11", "11"),
    ("immobiliare", "T, 7", "T, 7"),
    ("immobiliare", "S3, T, 7", "S3, T, 7"),
    ("immobiliare", "7 - 8", "7 - 8"),
    ("casadaprivato", "Piano su più livelli", "Piano su più livelli"),
])
def test_piano_in_forma_breve(portale, piano, breve):
    assert normalizza(annuncio(portale=portale, piano=piano)).piano == breve


@pytest.mark.parametrize("piano, caratteristiche, ascensore", [
    ("7°, con ascensore", [], True),
    ("6º piano senza ascensore", [], False),
    (None, ["Forno", "Ascensore"], True),
    (None, ["No Ascensore"], False),
    ("9°", ["Forno"], None),
])
def test_ascensore_da_piano_e_caratteristiche(piano, caratteristiche, ascensore):
    assert normalizza(annuncio(piano=piano, caratteristiche=caratteristiche)).ascensore is ascensore


def test_ascensore_mai_dalla_descrizione():
    assert normalizza(annuncio(descrizione="Casa di prova con ascensore")).ascensore is None


def test_ascensore_del_client_non_si_tocca():
    # idealista: "Piano terra" con ascensore False dal client; una caratteristica contraria non lo cambia.
    assert normalizza(annuncio(piano="Piano terra", ascensore=False, caratteristiche=["Ascensore"])).ascensore is False


@pytest.mark.parametrize("portale, caratteristiche, vista", [
    ("idealista", ["Vista lago", "Forno"], ["lago"]),
    ("idealista", ["Vista lago", "Vista lago"], ["lago"]),
    ("casait", ["forno", "VISTA PARCO"], ["parco"]),
    ("subito", ["Forno", "Veranda"], []),
])
def test_vista_dalle_caratteristiche(portale, caratteristiche, vista):
    risultato = normalizza(annuncio(portale=portale, caratteristiche=caratteristiche))
    assert risultato.vista == vista
    assert risultato.caratteristiche == caratteristiche


def test_vista_del_client_non_si_tocca():
    dato = ["lago", "parco", "bosco"]
    assert normalizza(annuncio(vista=dato, caratteristiche=["Vista cortile"])).vista == dato


def test_idempotente():
    pieno = annuncio(piano="Piano terra, con ascensore", caratteristiche=["Vista lago"])
    una = normalizza(pieno)
    assert (una.piano, una.ascensore, una.vista) == ("T", True, ["lago"])
    assert normalizza(una) == una


def test_lascia_gli_altri_campi():
    originale = annuncio(titolo="Bilocale via Prova 14", prezzo=170000, mq=61, locali="2",
                         indirizzo="Via Prova", condizione="Da vedere")
    assert normalizza(originale) == originale


@pytest.mark.parametrize("dichiarato, chiesto, stesso", [
    ("Bologna", "bologna", True),
    ("Borgo di Prova-Prüf Dorf", "Borgo-di-Prova", True),
    ("Borgo di Prova-Prüf Dorf", "Borgo di Prova - Pruf Dorf", True),
    ("Merano - Meran", "Merano", True),
    ("Cefalù", "cefalu", True),
    ("Modena", "Imola", False),
    ("Castello Di Prova", "Prova", False),
    ("Imola", "Bologna", False),
])
def test_stesso_comune(dichiarato, chiesto, stesso):
    assert stesso_comune(dichiarato, chiesto) is stesso


BILINGUE = "Borgo di Prova-Prüf Dorf"


@pytest.mark.parametrize("zona, comune, chiesto, dentro", [
    # la forma delle località di tuttocasa: "[frazione, ]comune (PR)"
    ("Frazione Uno, Borgo di Prova-Prüf Dorf (BO)", BILINGUE, "Frazione Uno", True),
    ("Frazione Uno, Borgo di Prova-Prüf Dorf (BO)", BILINGUE, "Borgo di Prova", True),
    ("Frazione Due, Borgo di Prova-Prüf Dorf (BO)", BILINGUE, "Frazione Uno", False),
    ("Borgo di Prova-Prüf Dorf (BO)", BILINGUE, "Frazione Uno", False),
    ("Frazione Uno, Bologna (BO)", "Bologna", "Frazione Uno", True),
    ("Frazione Uno, Bologna (BO)", "Bologna", "Bologna", True),
    ("Imola (BO)", "Imola", "Bologna", False),
    ("Imola (BO)", "Imola", "Provincia di Bologna", True),
    ("Imola (BO)", "Imola", "Regione Emilia-Romagna", True),
    ("Centro", None, "Bologna", True),
])
def test_nel_comune(zona, comune, chiesto, dentro):
    assert nel_comune(annuncio(zona=zona, comune=comune), chiesto) is dentro
