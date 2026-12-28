"""Replay offline di risposte sintetiche: nessuna richiesta di rete.

Il trasporto dell'HAR serve le risposte per percorso + numero di pagina (`page`, assente = 1): nell'HAR la ricerca
ha tutti i filtri a "no", mentre Client.cerca manda sempre il contratto, per questo i parametri inviati si
controllano a parte.
"""
from __future__ import annotations

import json
import pathlib
from urllib.parse import parse_qsl, urlsplit

import pytest

from motore.clienti.tuttocasa import CONTRATTI, TIPOLOGIE, Client, Pagina
from motore.trasporto import Risposta, _controlla

RADICE = pathlib.Path(__file__).resolve().parents[2]
HAR = RADICE / "tests" / "fixtures" / "har" / "tuttocasa.har"
SCOPERTA = RADICE / "tests" / "fixtures" / "scoperta" / "tuttocasa"
MAPPA = json.loads((RADICE / "plugin" / "motore" / "filtri" / "tuttocasa.json").read_text(encoding="utf-8"))


class TrasportoHar:
    def __init__(self, har: pathlib.Path):
        self.risposte: dict[tuple[str, str], Risposta] = {}
        self.chiamate: list[tuple[str, dict]] = []
        for e in json.loads(har.read_text(encoding="utf-8"))["log"]["entries"]:
            u = urlsplit(e["request"]["url"])
            chiave = (u.path or "/", dict(parse_qsl(u.query)).get("page", "1"))
            self.risposte[chiave] = Risposta(e["response"]["status"], e["response"]["content"].get("text") or "",
                                             e["request"]["url"])

    def get(self, percorso, params=None, intestazioni=None):
        params = params or {}
        self.chiamate.append((percorso, dict(params)))
        return _controlla(self.risposte[(percorso, params.get("page", "1"))])


class Salvata:
    """Serve sempre la stessa pagina sintetica e ricorda i parametri ricevuti."""

    def __init__(self, nome: str = "bologna-base"):
        self.testo = (SCOPERTA / f"{nome}.html").read_text(encoding="utf-8")
        self.params: dict | None = None

    def get(self, percorso, params=None, intestazioni=None):
        self.params = dict(params or {})
        return Risposta(200, self.testo, percorso)


def prove(voce: dict) -> list[dict]:
    return voce["prova"] if isinstance(voce["prova"], list) else [voce["prova"]]


def test_replay_har_pagina_1_e_2():
    t = TrasportoHar(HAR)
    c = Client(t)
    p1 = c.cerca("bologna")
    assert isinstance(p1, Pagina) and len(p1.annunci) == 10
    assert p1.totale == 432 and p1.pagine == 44, (p1.totale, p1.pagine)
    primo = p1.annunci[0]
    assert (primo.id, primo.prezzo, primo.mq, primo.locali) == ("3374453", 213188, 144, "3"), primo
    assert primo.agenzia == "Agenzia Samimato" and primo.zona == "Bologna (BO)"
    assert primo.foto == "https://foto.example.org/26340fa37f4e.jpg"
    assert primo.titolo == "Villa in vendita a Bologna (BO)" and primo.descrizione.endswith("...")
    assert primo.caratteristiche == ["Villa", "vendita", "inserito il 29/05/2051"]
    assert [a.id for a in p1.annunci if a.prezzo is None] == ["3997925"]  # Tr. Riservata
    assert [a.id for a in p1.annunci if a.agenzia is None] == ["5900098"]  # un privato
    assert [a.id for a in p1.annunci if a.locali is None] == ["1067639"]  # un box non ha vani
    assert [a.prezzo for a in p1.annunci if "affitto" in a.caratteristiche] == [1987, 755, 1032, 1409]
    for a in p1.annunci:
        assert a.portale == "tuttocasa" and a.url == f"https://tuttocasa.it/dettagli/{a.id}"

    p2 = c.cerca("bologna", pagina=2)
    assert len(p2.annunci) == 10 and p2.totale == 432 and p2.pagine == 44
    assert not {a.id for a in p1.annunci} & {a.id for a in p2.annunci}, "pagine sovrapposte"
    altrove = {a.id: a.comune for a in p1.annunci + p2.annunci if a.comune != "Bologna"}
    assert altrove == {"3275583": "San Felice del Molise-Štifilić", "5501517": "San Lazzaro di Savena"}, altrove

    perc, par = t.chiamate[0]
    assert perc == "/" and par["act"] == "annunci" and par["key"] == "bologna" and "page" not in par
    assert par["contratto"] == "1" and par["tipologia"] == par["prezzoda"] == par["privati"] == "no"
    assert t.chiamate[1][1]["page"] == "2"


def test_pagina_iniziale_con_un_altro_totale():
    p = Client(Salvata()).cerca("bologna")
    assert p.totale == 780 and len(p.annunci) == 10 and p.pagine == 78, (p.totale, p.pagine)
    # Nell'HTML l'indirizzo della foto ha &amp;: qui deve arrivare &.
    assert p.annunci[3].foto == "https://foto.example.org/5612e5a80d33.jpg?a=8576&b=1832"


def test_nessun_annuncio_vale_zero():
    p = Client(Salvata("key-navile")).cerca("navile")
    assert (p.totale, p.pagine, p.annunci) == (0, 0, [])


def test_parametri_come_il_form():
    par = Client(Salvata()).parametri("Bologna", "affitto", pagina=3, prezzo_min=300, prezzo_max=900, mq_min=50,
                                      mq_max=120, locali_min=2, locali_max=4, tipologia="36", da_privato=True,
                                      agenzia=205363)
    assert list(par) == ["act", "key", "contratto", "tipologia", "prezzoda", "prezzoa", "mqda", "mqa", "vanida",
                         "vania", "agenzia", "privati", "page"]
    assert par == {"act": "annunci", "key": "bologna", "contratto": "2", "tipologia": "36", "prezzoda": "300",
                   "prezzoa": "900", "mqda": "50", "mqa": "120", "vanida": "2", "vania": "4", "agenzia": "205363",
                   "privati": "1", "page": "3"}


def test_mappa_e_client_dicono_gli_stessi_valori():
    voci = {v["chiave"]: v for v in MAPPA["filtri"]}
    assert set(voci) - {"comune", "contratto", "pagina"} == set(Client.FILTRI)
    assert [x["valore"] for x in voci["contratto"]["valori"]] == list(CONTRATTI)
    assert {x["valore"]: x["etichetta"] for x in voci["tipologia"]["valori"]} == TIPOLOGIE
    assert [p["valore"] for p in prove(voci["tipologia"])] == list(TIPOLOGIE)
    assert [p["valore"] for p in prove(voci["contratto"])] == ["affitto", "affitto-vacanze", "vendita"]


@pytest.mark.parametrize("voce", [v for v in MAPPA["filtri"] if v["chiave"] not in ("comune", "contratto", "pagina")],
                         ids=lambda v: v["chiave"])
def test_ogni_filtro_cambia_la_richiesta(voce):
    for pr in prove(voce):
        comune, contratto = pr.get("comune", "Bologna"), pr.get("contratto", "vendita")
        con, senza = Salvata(), Salvata()
        Client(con).cerca(comune, contratto, **{voce["chiave"]: pr["valore"]})
        Client(senza).cerca(comune, contratto)
        assert con.params != senza.params, (voce["chiave"], pr)
        assert con.params[voce["parametro"]] != "no", (voce["chiave"], con.params)


def test_posizionali_cambiano_la_richiesta():
    base = Client(Salvata()).parametri("Bologna")
    assert Client(Salvata()).parametri("Milano")["key"] != base["key"]
    for contratto in CONTRATTI:
        assert Client(Salvata()).parametri("Bologna", contratto)["contratto"] == CONTRATTI[contratto]
    assert Client(Salvata()).parametri("Bologna", pagina=2)["page"] == "2" and "page" not in base


@pytest.mark.parametrize("comune,contratto,kw", [
    ("bo", "vendita", {}),
    ("Bologna", "asta", {}),
    ("Bologna", "vendita", {"pagina": 0}),
    ("Bologna", "vendita", {"balcone": True}),
    ("Bologna", "vendita", {"zona": "Navile"}),
    ("Bologna", "vendita", {"tipologia": "Appartamento"}),
    ("Bologna", "vendita", {"tipologia": 1}),
    ("Bologna", "vendita", {"tipologia": "57"}),
    ("Bologna", "vendita", {"prezzo_max": "300000"}),
    ("Bologna", "vendita", {"mq_min": -10}),
    ("Bologna", "vendita", {"locali_min": 2.5}),
    ("Bologna", "vendita", {"agenzia": 0}),
    ("Bologna", "vendita", {"da_privato": "si"}),
])
def test_valori_non_ammessi(comune, contratto, kw):
    with pytest.raises(ValueError):
        Client(Salvata()).parametri(comune, contratto, **kw)


def test_il_trattino_nel_nome_del_comune_diventa_spazio():
    assert Client(None).parametri("Casalecchio-di-Reno")["key"] == "casalecchio di reno"
