"""Client astalegale offline: pagine sintetiche, nessuna richiesta di rete."""
from __future__ import annotations

import json
import pathlib

import pytest

from motore.clienti.astalegale import Client, ErroreStruttura, leggi_pagina
from motore.trasporto import Bloccato, Risposta, _controlla

RADICE = pathlib.Path(__file__).resolve().parents[2]
SALVATE = RADICE / "tests" / "fixtures" / "scoperta" / "astalegale"
MAPPA = json.loads((RADICE / "plugin" / "motore" / "filtri" / "astalegale.json").read_text(encoding="utf-8"))


class Salvata:
    """Serve sempre la stessa pagina e ricorda i percorsi chiesti."""

    def __init__(self, nome: str = "comune-bologna.html", testo: str | None = None):
        self.testo = testo if testo is not None else (SALVATE / nome).read_text(encoding="utf-8")
        self.richieste: list[str] = []

    def get(self, percorso, params=None, intestazioni=None):
        self.richieste.append(percorso)
        return Risposta(200, self.testo, "https://www.astalegale.net" + percorso)


def test_bologna_tutte_le_aste_del_comune():
    t = Salvata()
    p = Client(t).cerca("Bologna")
    assert t.richieste == ["/Immobili?comuni=bologna"]
    assert (p.totale, p.pagine, len(p.annunci)) == (7, 1, 7)
    assert len({a.id for a in p.annunci}) == 7
    for a in p.annunci:
        assert a.portale == "astalegale" and a.letto_il.endswith("Z")
        assert a.url.startswith("https://www.astalegale.net/Aste/Detail/" + a.id)
        assert a.prezzo and a.asta and a.asta.data and a.asta.offerta_minima and a.asta.tribunale == "Bologna"

    prima = next(a for a in p.annunci if a.id == "P7950905")
    assert prima.url == "https://www.astalegale.net/Aste/Detail/P7950905-Terreno-Via-Tosoriro-132-Bologna"
    assert (prima.prezzo, prima.indirizzo, prima.lat, prima.lon) == (
        225178, "Via Tosoriro, 132, Bologna", 44.45769, 11.36531)
    assert prima.asta.data == "2051-12-25T09:50"
    assert (prima.asta.offerta_minima, prima.asta.procedura, prima.asta.lotto, prima.asta.modalita) == (
        189150, "632/2049", "3", "Asincrona")
    assert "Fonte: Portale Vendite Pubbliche" in prima.caratteristiche
    # la stessa casa pubblicata due volte resta due annunci, con id e link diversi
    doppia = next(a for a in p.annunci if a.id == "P8519689")
    assert (doppia.titolo, doppia.asta) == (prima.titolo, prima.asta) and doppia.url != prima.url

    # pubblicata da astalegale: ha la descrizione, e l'offerta minima è scritta senza il segno dell'euro
    diretta = next(a for a in p.annunci if a.id == "B4460313")
    assert (diretta.prezzo, diretta.asta.offerta_minima, diretta.asta.data) == (202377, 186187, "2051-11-02T06:32")
    assert diretta.descrizione.startswith("Casa inventata per i test") and prima.descrizione is None

    # il titolo "-" vuol dire che manca la via
    senza_via = next(a for a in p.annunci if a.id == "P6183143")
    assert senza_via.indirizzo == "Bologna" and senza_via.titolo == "Cantina, Bologna"
    assert [a.id for a in p.annunci if "Virtual tour" in a.caratteristiche] == ["P9249908"]


def test_pagina_piena_e_conteggio_pagine():
    p = Client(Salvata("emilia-romagna-residenziali.html")).cerca("Regione Emilia Romagna")
    assert (p.totale, p.pagine, len(p.annunci)) == (57, 5, 12)


def test_asta_oscurata_e_prezzo_senza_numero():
    annunci = Client(Salvata("emilia-romagna-residenziali.html")).cerca("Regione Emilia Romagna").annunci
    # il sito copre con delle X un'asta riservata e le toglie scheda, posizione e prezzo numerico
    coperta = next(a for a in annunci if a.id == "P4175902")
    assert coperta.url == "https://www.astalegale.net/Aste/Detail/P4175902"
    assert (coperta.prezzo, coperta.asta.offerta_minima, coperta.asta.data, coperta.lat, coperta.lon) == (None,) * 5
    assert next(a for a in annunci if a.id == "P2535263").prezzo == round(267457.62)  # centesimi arrotondati
    assert next(a for a in annunci if a.id == "P5675039").prezzo == 281335  # solo il testo del prezzo


def test_zero_risultati():
    ricerca = json.loads((SALVATE / "zero-risultati.json").read_text(encoding="utf-8"))
    p = leggi_pagina(ricerca, Client.ORIGINE)
    assert (p.totale, p.pagine, p.annunci) == (0, 0, [])


def test_percorsi_come_li_costruisce_la_pagina():
    c = Client(None)
    assert c.percorso("Bologna") == "/Immobili?comuni=bologna"
    assert c.percorso("San Lazzaro di Savena") == "/Immobili?comuni=san-lazzaro-di-savena"
    assert c.percorso("Provincia di Bologna") == "/Immobili?province=bo"
    assert c.percorso("provincia di MI") == "/Immobili?province=mi"
    assert c.percorso("Regione Valle d'Aosta") == "/Immobili?regioni=valle-daosta"
    assert c.percorso("Bologna", pagina=2) == "/Immobili?comuni=bologna&page=2"
    assert c.percorso("Bologna", tipologia="residenziali", sottocategoria=["villa", "appartamento"]) == (
        "/Immobili?categories=residenziali,villa,appartamento&comuni=bologna")
    assert c.percorso("Bologna", prezzo_min=100, prezzo_max=900) == (
        "/Immobili?comuni=bologna&prezzo_a=900&prezzo_da=100")
    assert c.percorso("Bologna", procedura="123/2041") == "/Immobili?comuni=bologna&proc_anno=2041&proc_numero=123"
    assert c.percorso("Bologna", con_foto=True, con_perizia=True) == "/Immobili?comuni=bologna&tipo_allegati=foto,perizia"
    assert c.percorso("Bologna", includi_aste_passate=True, esito="Aggiudicata") == (
        "/Immobili?aste_passate=true&comuni=bologna&esito=Aggiudicata")
    assert c.percorso("Bologna", sito_provenienza="altri_siti") == "/Immobili?comuni=bologna&sitoEsterno=true"
    assert c.percorso("Bologna", parola_chiave="box auto") == "/Immobili?comuni=bologna&q=box+auto"
    assert c.percorso("Bologna", raggio="44.4,11.3,800") == "/Immobili?radius=800&wkt=44.4,11.3"
    assert c.percorso("Bologna", mappa_area="44.4,11.3;44.4,11.4;44.5,11.4") == (
        "/Immobili?wkt=44.4,11.3;44.4,11.4;44.5,11.4")


def _prove(voce):
    return voce["prova"] if isinstance(voce["prova"], list) else [voce["prova"]]


def test_ogni_filtro_della_mappa_cambia_la_richiesta():
    chiavi = set()
    for voce in MAPPA["filtri"]:
        if voce["chiave"] in ("comune", "contratto", "pagina"):
            continue
        chiavi.add(voce["chiave"])
        for pr in _prove(voce):
            comune = pr.get("comune", "Bologna")
            base = {**pr.get("base_filtri", {})}
            con, senza = Salvata(), Salvata()
            for t, filtri in ((con, {**base, voce["chiave"]: pr["valore"]}), (senza, base)):
                try:
                    Client(t).cerca(comune, **filtri)
                except ValueError:
                    pass  # la pagina salvata è di Bologna: il controllo del luogo scatta dopo la richiesta
            assert con.richieste != senza.richieste, (voce["chiave"], con.richieste)
    assert chiavi == set(Client.FILTRI), chiavi ^ set(Client.FILTRI)


@pytest.mark.parametrize("comune, kw", [
    ("Bologna", {"balcone": True}),
    ("Bologna", {"tipologia": "case"}),
    ("Bologna", {"sottocategoria": ["villa", "castello"]}),
    ("Bologna", {"tribunale": "atlantide"}),
    ("Bologna", {"prezzo_min": "100"}),
    ("Bologna", {"risultati_per_pagina": 50}),
    ("Bologna", {"procedura": "123-2041"}),
    ("Bologna", {"data_asta_da": "12/06/2051"}),
    ("Bologna", {"con_foto": False}),
    ("Bologna", {"includi_aste_passate": "si"}),
    ("Bologna", {"sito_provenienza": "pvp"}),
    ("Bologna", {"ordinamento": "prezzo"}),
    ("Bologna", {"raggio": "44.4,11.3"}),
    ("Bologna", {"mappa_area": "44.4,11.3;44.4,11.4"}),
    ("Bologna", {"raggio": "44.4,11.3,800", "mappa_area": "44.4,11.3;44.4,11.4;44.5,11.4"}),
    ("Bologna", {"pagina": 0}),
    ("Bologna", {"contratto": "affitto"}),
    ("Provincia di Atlantide", {}),
    ("Regione Padania", {}),
])
def test_valori_non_ammessi(comune, kw):
    with pytest.raises(ValueError):
        Client(None).percorso(comune, **kw)


def test_luogo_non_riconosciuto_dal_sito():
    with pytest.raises(ValueError, match="non riconosciuto"):
        Client(Salvata()).cerca("Imola")


def test_pagina_senza_ricerca():
    with pytest.raises(ErroreStruttura):
        Client(Salvata(testo="<html><body>scheda</body></html>")).cerca("Bologna")


def test_blocco():
    with pytest.raises(Bloccato):
        _controlla(Risposta(429, "Too Many Requests", "x"))
