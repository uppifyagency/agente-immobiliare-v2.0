"""Client astegiudiziarie offline: risposte di search/map e search/Data sintetiche, nessuna rete."""
from __future__ import annotations

import json
import pathlib

import pytest

from motore.clienti.astegiudiziarie import CORPO_VUOTO, Client, ErroreStruttura
from motore.trasporto import Bloccato, Risposta, _controlla

RADICE = pathlib.Path(__file__).resolve().parents[2]
SALVATE = RADICE / "tests" / "fixtures" / "scoperta" / "astegiudiziarie"
MAPPA = json.loads((RADICE / "plugin" / "motore" / "filtri" / "astegiudiziarie.json").read_text(encoding="utf-8"))
MAP = json.loads((SALVATE / "map-bologna.json").read_text(encoding="utf-8"))
DATA = json.loads((SALVATE / "data-bologna.json").read_text(encoding="utf-8"))


class Api:
    """Risponde a search/map con i marcatori dati e a search/Data con i dettagli degli id chiesti."""

    def __init__(self, marcatori=MAP, dettagli=DATA):
        self.marcatori, self.dettagli = marcatori, {d["idLotto"]: d for d in dettagli}
        self.chiamate: list[tuple[str, object]] = []

    def post(self, percorso, corpo, intestazioni=None):
        corpo = json.loads(corpo) if isinstance(corpo, str) else corpo
        self.chiamate.append((percorso, corpo))
        if percorso == "/api/search/map":
            return Risposta(200, json.dumps(self.marcatori), percorso)
        return Risposta(200, json.dumps([self.dettagli[i] for i in reversed(corpo)]), percorso)


def test_bologna():
    api = Api()
    p = Client(api).cerca("Bologna")
    (percorso_map, corpo), (percorso_data, ids) = api.chiamate
    assert percorso_map == "/api/search/map" and percorso_data == "/api/search/Data"
    assert corpo == {**CORPO_VUOTO, "comune": "Bologna"}
    assert corpo["idPubblicazione"] is None and corpo["indirizzo"] is None
    assert ids == [m["idLotto"] for m in MAP]
    assert (p.totale, p.pagine) == (8, 1)
    assert [a.id for a in p.annunci] == [str(m["idLotto"]) for m in MAP], "l'ordine è quello di search/map"

    a = p.annunci[0]
    assert a.url == ("https://www.astegiudiziarie.it/vendita-asta-ufficio-bologna-via-zomafilo-191-40100-"
                     "bologna-bo-italia-l7535557-p4301879")
    assert (a.prezzo, a.indirizzo, a.lat, a.lon) == (239465, "Via Zomafilo, 191, 40100 Bologna BO, Italia",
                                                     44.49443, 11.34625)
    assert a.titolo == "Ufficio, Via Zomafilo, 191, 40100 Bologna BO, Italia"
    assert a.foto == "https://www.astegiudiziarie.it/Allegato/foto-bo-lc-198-2038-8.jpg/7535557"
    assert a.asta.data == "2051-11-24T04:17"
    assert (a.asta.tribunale, a.asta.procedura, a.asta.lotto, a.asta.modalita, a.asta.offerta_minima) == (
        "Bologna", "198/2038", "1", "Asincrona telematica", None)
    assert "Vendita telematica" in a.caratteristiche
    aggiudicata = next(x for x in p.annunci if x.id == "5114162")
    assert "Esito: Aggiudicata" in aggiudicata.caratteristiche
    assert aggiudicata.prezzo == round(183446.8)  # la base d'asta ha i centesimi, arrotondati
    # senza foto, planimetrie e vendita telematica; un esito sconosciuto non si scrive
    spoglia = next(x for x in p.annunci if x.id == "4508599")
    assert spoglia.foto is None and spoglia.caratteristiche == ["Opificio industriale", "Vendita diretta"]


def test_pagine_di_venti():
    marcatori = [{**MAP[i % len(MAP)], "idLotto": 100 + i} for i in range(45)]
    dettagli = [{**DATA[i % len(DATA)], "idLotto": 100 + i} for i in range(45)]
    api = Api(marcatori, dettagli)
    p = Client(api).cerca("Bologna", pagina=3)
    assert (p.totale, p.pagine) == (45, 3)
    assert api.chiamate[1][1] == list(range(140, 145))
    assert [a.id for a in p.annunci] == [str(i) for i in range(140, 145)]
    vuota = Client(Api(marcatori, dettagli)).cerca("Bologna", pagina=4)
    assert (vuota.totale, vuota.annunci) == (45, [])


def test_zero_risultati_senza_seconda_chiamata():
    api = Api([], [])
    p = Client(api).cerca("Bologna", codice_asta=1)
    assert (p.totale, p.pagine, p.annunci) == (0, 0, []) and len(api.chiamate) == 1


def test_corpo_come_lo_costruisce_la_pagina():
    c = Client(None)
    assert c.corpo("Provincia di Bologna")["provincia"] == "Bologna"
    assert c.corpo("Regione Lombardia")["regione"] == "Lombardia"
    corpo = c.corpo("Bologna", tipologia="1", sottocategoria=["2", "11"], prezzo_min=100, prezzo_max=900,
                    tribunale="14", procedura="123/2034", tipo_procedura="1", professionista="Esempio",
                    tipo_vendita="3", modalita_vendita="4", numero_pubblicazione=">1", codice_asta=123,
                    data_asta_da="2051-06-12", data_asta_a="2051-06-29", con_foto=True, solo_telematiche=True,
                    escludi_aste_bandite=True, ordinamento="1")
    atteso = {"comune": "Bologna", "idTipologie": [1], "idCategorie": [2, 11], "prezzoDa": 100, "prezzoA": 900,
              "idTribunale": 14, "numeroProcedura": "123", "annoProcedura": 2034, "idTipologiaProcedura": 1,
              "professionista": "Esempio", "idTipologiaVendita": 3, "idModalitaVendita": 4,
              "idPubblicazione": ">1", "codiceAsta": 123, "dataVenditaDa": "2051-06-12",
              "dataVenditaA": "2051-06-29", "hasFoto": "true", "telematica": "true", "bandita": "true", "orderBy": 1}
    assert {k: corpo[k] for k in atteso} == atteso
    area = c.corpo("Bologna", mappa_area="44.4,11.4;44.5,11.3")
    assert (area["comune"], area["latitudineNW"], area["longitudineNW"], area["latitudineSE"], area["longitudineSE"]) == (
        None, 44.5, 11.3, 44.4, 11.4)


def _prove(voce):
    return voce["prova"] if isinstance(voce["prova"], list) else [voce["prova"]]


def test_ogni_filtro_della_mappa_cambia_la_richiesta():
    chiavi = set()
    for voce in MAPPA["filtri"]:
        if voce["chiave"] in ("comune", "contratto", "pagina"):
            continue
        chiavi.add(voce["chiave"])
        for pr in _prove(voce):
            comune, base = pr.get("comune", "Bologna"), pr.get("base_filtri", {})
            con, senza = Api(), Api()
            Client(con).cerca(comune, **{**base, voce["chiave"]: pr["valore"]})
            Client(senza).cerca(comune, **base)
            assert con.chiamate[0] != senza.chiamate[0], voce["chiave"]
    assert chiavi == set(Client.FILTRI), chiavi ^ set(Client.FILTRI)


@pytest.mark.parametrize("comune, kw", [
    ("Bologna", {"balcone": True}),
    ("Bologna", {"tipologia": 1}),
    ("Bologna", {"tipologia": "9"}),
    ("Bologna", {"sottocategoria": ["2", "999"]}),
    ("Bologna", {"tribunale": "Bologna"}),
    ("Bologna", {"prezzo_min": "100"}),
    ("Bologna", {"procedura": "123-2034"}),
    ("Bologna", {"numero_pubblicazione": "7"}),
    ("Bologna", {"codice_asta": "123"}),
    ("Bologna", {"data_asta_da": "12/06/2051"}),
    ("Bologna", {"con_foto": False}),
    ("Bologna", {"professionista": ""}),
    ("Bologna", {"giudice": "Esempio"}),
    ("Bologna", {"ordinamento": "prezzo"}),
    ("Bologna", {"mappa_area": "44.4,11.3"}),
    ("Bologna", {"pagina": 0}),
    ("Bologna", {"contratto": "affitto"}),
    ("Provincia di ", {}),
])
def test_valori_non_ammessi(comune, kw):
    with pytest.raises(ValueError):
        Client(Api()).cerca(comune, **kw)


def test_risposta_inattesa():
    class Rotta(Api):
        def post(self, percorso, corpo, intestazioni=None):
            return Risposta(200, '{"errore": 1}', percorso)
    with pytest.raises(ErroreStruttura):
        Client(Rotta()).cerca("Bologna")


def test_blocco():
    with pytest.raises(Bloccato):
        _controlla(Risposta(403, "Forbidden", "x"))
