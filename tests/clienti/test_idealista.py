"""Replay offline: un trasporto finto serve per percorso le risposte sintetiche, nessuna richiesta di rete.

Le risposte vengono da strumenti/sintetiche/idealista.py.
"""
from __future__ import annotations

import base64
import json
import pathlib
from urllib.parse import urlencode, urlsplit

from motore.clienti.idealista import Client, Pagina, analizza_pagina
from motore.trasporto import Bloccato, Risposta, _controlla

RADICE = pathlib.Path(__file__).resolve().parents[2]
MAPPA = RADICE / "plugin" / "motore" / "filtri" / "idealista.json"
HAR = RADICE / "tests" / "fixtures" / "har" / "idealista.har"
# Pagina del comune ridotta ai link delle zone: uno doppio, uno di un altro comune e uno di un altro contratto.
PAGINA_COMUNE = ('<a href="/vendita-case/bologna/santo-stefano/">Santo Stefano</a>'
                 '<a href="/vendita-case/bologna/navile/">Navile</a><a href="/vendita-case/bologna/navile/">Navile</a>'
                 '<a href="/vendita-case/imola/centro/">altro comune</a><a href="/affitto-case/bologna/savena/">affitto</a>')


class TrasportoHar:
    def __init__(self, percorso_har: pathlib.Path):
        self.risposte: dict[str, Risposta] = {}
        self.chiesti: list[str] = []
        for e in json.loads(percorso_har.read_text(encoding="utf-8"))["log"]["entries"]:
            if e["request"]["method"] != "GET":
                continue
            u = urlsplit(e["request"]["url"])
            c = e["response"]["content"]
            testo = c.get("text") or ""
            if c.get("encoding") == "base64":
                testo = base64.b64decode(testo).decode("utf-8", "replace")
            chiave = u.path + ("?" + u.query if u.query else "")
            self.risposte[chiave] = Risposta(e["response"]["status"], testo, e["request"]["url"])

    def get(self, percorso, params=None, intestazioni=None):
        chiave = percorso + ("?" + urlencode(params) if params else "")
        self.chiesti.append(chiave)
        if chiave not in self.risposte:
            raise AssertionError(f"percorso non presente nell'HAR: {chiave}")
        return _controlla(self.risposte[chiave])


def _verifica_pagina(p: Pagina, nome: str) -> None:
    assert p.totale == 1471, (nome, p.totale)
    assert p.pagine == 50, (nome, p.pagine)
    assert len(p.annunci) == 30, (nome, len(p.annunci))
    n = len(p.annunci)
    for campo in ("id", "url", "prezzo"):
        pieni = sum(1 for a in p.annunci if getattr(a, campo))
        assert pieni >= 0.8 * n, f"{nome}: {campo} pieno solo in {pieni}/{n}"
    for campo in ("titolo", "mq", "locali", "zona", "foto", "agenzia"):
        pieni = sum(1 for a in p.annunci if getattr(a, campo))
        print(f"  {nome} {campo}: {pieni}/{n}")
    assert len({a.id for a in p.annunci}) == n, f"{nome}: id duplicati"
    assert all(a.portale == "idealista" and a.url.startswith("https://www.idealista.it/immobile/")
               for a in p.annunci)
    assert all(a.prezzo is None or a.prezzo <= 300000 for a in p.annunci), "prezzo oltre il filtro"


class TrasportoFinto:
    """Cattura la richiesta costruita e risponde con una lista vuota."""

    def __init__(self):
        self.chiesti: list[str] = []

    def get(self, percorso, params=None, intestazioni=None):
        self.chiesti.append(percorso + ("?" + urlencode(params) if params else ""))
        return Risposta(200, '<h1 id="h1-container"><span id="h1-container__text">0 case</span></h1>'
                        '<a href="/vendita-case/bologna/navile/">zona</a>', percorso)


def _verifica_filtri() -> None:
    """Per ogni chiave di FILTRI, la richiesta con il valore di `prova` è diversa da quella senza filtro."""
    mappa = json.loads(MAPPA.read_text(encoding="utf-8"))
    voci = {v["chiave"]: v for v in mappa["filtri"]}
    assert Client.FILTRI == set(voci) - {"comune", "contratto", "pagina"}, "FILTRI e mappa divergono"
    for chiave in sorted(Client.FILTRI):
        p = voci[chiave]["prova"]
        for prova in p if isinstance(p, list) else [p]:
            t = TrasportoFinto()
            c = Client(t)
            comune, contratto = prova.get("comune", "Bologna"), prova.get("contratto", "vendita")
            c.cerca(comune, contratto)
            c.cerca(comune, contratto, **{chiave: prova["valore"]})
            assert t.chiesti[0] != t.chiesti[-1], (chiave, t.chiesti)
            print(f"  {chiave:22} {t.chiesti[-1]}")
    t = TrasportoFinto()
    Client(t).cerca("Bologna", prezzo_min=250000, mq_min=80, mq_max=200, tipo_casa=["appartamenti", "ville"],
                    posto_auto="posto-auto-scoperto", pubblicato_entro="mese")
    assert t.chiesti == ["/vendita-case/bologna-bologna/con-prezzo-min_250000,dimensione_80,dimensione-max_200,"
                         "appartamenti,ville,posto-auto-scoperto,pubblicato_ultimo-mese/"], t.chiesti


class TrasportoFisso:
    """Risponde sempre con la stessa Risposta; `url` None vuol dire l'URL chiesto."""

    def __init__(self, status: int, testo: str, url: str | None = None):
        self.status, self.testo, self.url = status, testo, url

    def get(self, percorso, params=None, intestazioni=None):
        return Risposta(self.status, self.testo, self.url or "https://www.idealista.it" + percorso)


SUGGERITO = '<article class="item" data-element-id="123"><a href="/immobile/123/" class="item-link" title="x">x</a>'
ZERO = ('<h1 id="h1-container"><span id="h1-container__text">Non ci sono annunci che corrispondano ai tuoi criteri '
        'a Bologna</span></h1>' + SUGGERITO)


def _verifica_risposte_speciali() -> None:
    # Ricerca valida senza annunci: idealista risponde 404 (prezzo_max 1000). Totale 0, nessun suggerito.
    for status in (404, 200):
        p = Client(TrasportoFisso(status, ZERO)).cerca("Bologna", prezzo_max=1000)
        assert (p.totale, p.annunci) == (0, []), (status, p)
    # Comune non capoluogo senza provincia: /imola-imola/ è un 404 senza h1.
    for t in (TrasportoFisso(404, "<html>pagina non trovata</html>"),
              TrasportoFisso(200, ZERO, "https://www.idealista.it/vendita-case/bologna-bologna/")):
        try:
            Client(t).cerca("Imola")
        except ValueError as e:
            assert "imola-imola" in str(e), e
        else:
            raise AssertionError(f"ValueError atteso: 404 o reindirizzamento ({t.status}, {t.url})")


def _verifica_combinazioni() -> None:
    t = TrasportoFinto()
    for kw in ({"nuda_proprieta": True, "a_reddito": True}, {"libero": True, "a_reddito": True},
               {"box_auto": "garage", "posto_auto": "posto-auto-coperto"},
               {"nuova_costruzione": True, "stato_immobile": "ristrutturare"}):
        try:
            Client(t).cerca("Bologna", **kw)
        except ValueError as e:
            assert " O " in str(e) and all(k in str(e) for k in kw), e
        else:
            raise AssertionError(f"ValueError atteso per {kw}: idealista li unisce in O")
    Client(t).cerca("Bologna", balcone=True, terrazzo=True, ascensore=True, con_planimetria=True)
    assert t.chiesti[-1] == "/vendita-case/bologna-bologna/con-balcone,terrazza,planimetria,ascensori/", t.chiesti


def main() -> None:
    t = TrasportoHar(HAR)
    t.risposte["/vendita-case/bologna-bologna/"] = Risposta(200, PAGINA_COMUNE, "x")
    c = Client(t)
    assert c.zone("Bologna") == ("santo-stefano", "navile") and c.zone("bologna") == ("santo-stefano", "navile")
    assert t.chiesti.count("/vendita-case/bologna-bologna/") == 1, t.chiesti
    assert c.richiesta("Bologna", zona="navile")[0] == "/vendita-case/bologna/navile/"

    p1 = c.cerca("Bologna", prezzo_max=300000)
    assert t.chiesti[-1] == "/vendita-case/bologna-bologna/con-prezzo_300000/", t.chiesti
    _verifica_pagina(p1, "pagina 1")
    a = p1.annunci[0]
    assert (a.id, a.prezzo, a.mq, a.locali, a.ascensore) == ("48327491", 276705, 96, "3", False), a
    assert a.zona == "Porto-Saragozza" and a.indirizzo == "Via Vedaleso, 46", a
    con_frase = p1.annunci[12]
    assert con_frase.agenzia == "Agenzia Fizomiso & Vidamito", con_frase.agenzia
    assert con_frase.descrizione.startswith("Frase inventata in evidenza. Casa inventata per i test"), con_frase
    assert con_frase.foto == ("https://img4.idealista.it/blur/480_360_mq/0/id.pro.it.image.master/a6/b5/19/876057767.jpg"), con_frase
    snc, terra, senza_piano, ristrutturato, ribassato, senza_civico, asta, monolocale = (
        p1.annunci[i] for i in (4, 13, 14, 15, 16, 18, 21, 25))
    assert (senza_civico.indirizzo, senza_civico.zona) == ("Via Paredeta", "Borgo Panigale-Reno"), senza_civico
    assert (ribassato.prezzo, ribassato.ribasso_pct, monolocale.locali) == (274744, 9.0, "1"), (ribassato, monolocale)
    assert [x.id for x in p1.annunci if x.ribasso_pct] == ["52287981", "50660916"]
    assert (terra.piano, terra.ascensore) == ("Piano terra", False), terra
    assert snc.indirizzo == "Via Zoresopa s.n.c", snc
    assert (asta.prezzo, asta.piano, asta.ascensore, asta.caratteristiche) == (142876, "3º piano", True, ["Asta 02/08/51"]), asta
    assert (senza_piano.piano, senza_piano.ascensore) == (None, False), senza_piano
    assert ristrutturato.condizione == "Ristrutturato", ristrutturato

    # Gli id della pagina 1 coincidono con quelli del datalayer JSON nello stesso HAR.
    datalayer = t.risposte["//listing/datalayer"].json()["resultsAdId"]
    assert [x.id for x in p1.annunci] == datalayer, "ordine/id diversi dal datalayer"

    p2 = c.cerca("bologna", prezzo_max=300000, pagina=2)
    assert t.chiesti[-1] == "/vendita-case/bologna-bologna/con-prezzo_300000/lista-2.htm", t.chiesti
    _verifica_pagina(p2, "pagina 2")
    assert not {x.id for x in p1.annunci} & {x.id for x in p2.annunci}, "pagine sovrapposte"
    assert [x.id for x in p2.annunci if x.agenzia is None] == ["10062007", "83894460"], "annunci senza agenzia"
    assert (p2.annunci[1].indirizzo, p2.annunci[1].zona) == (None, None), p2.annunci[1]  # titolo senza la via
    assert (p2.annunci[7].piano, p2.annunci[7].ascensore) == ("Piano rialzato", True), p2.annunci[7]

    assert any(x.ribasso_pct for x in p1.annunci), "nessun ribasso letto"

    for kw, nome in (({"parola_chiave": "mare"}, "parola_chiave"), ({"ascensore": 1}, "ascensore"),
                     ({"tipo_casa": "castello"}, "tipo_casa"), ({"locali_min": 6}, "locali_min"),
                     ({"locali_min": 4, "locali_max": 2}, "locali_min"), ({"arredato": "ammobiliato"}, "arredato"),
                     ({"ordinamento": "a-caso"}, "ordinamento"), ({"zona": "centro"}, "zona"),
                     ({"tipologia": "case"}, "tipologia"), ({"prezzo_min": "100k"}, "prezzo_min"),
                     ({"mappa_area": "4,1;5,2"}, "mappa_area"), ({"contratto": "asta"}, "contratto")):
        try:
            c.cerca("bologna", **kw)
        except ValueError as e:
            assert nome in str(e), (kw, e)
        else:
            raise AssertionError(f"filtro non ammesso accettato: {kw}")

    _verifica_filtri()

    # Una pagina DataDome deve fermare tutto con Bloccato.
    finto = Risposta(403, '<html><script src="https://ct.captcha-delivery.com/c.js"></script>', "x")
    t.risposte["/vendita-case/bologna-bologna/"] = finto
    try:
        c.cerca("bologna")
    except Bloccato:
        pass
    else:
        raise AssertionError("blocco DataDome non riconosciuto")

    assert analizza_pagina('<h1 id="h1-container"><span id="h1-container__text">0 case</span></h1>').annunci == []

    _verifica_risposte_speciali()
    _verifica_combinazioni()

    print(f"OK: pagina1={len(p1.annunci)} pagina2={len(p2.annunci)} totale={p1.totale} pagine={p1.pagine}")
    for x in p1.annunci[:3]:
        print("  ", x.id, x.prezzo, x.mq, x.locali, x.piano, x.ascensore, x.zona, x.caratteristiche, x.ribasso_pct)


def test_idealista() -> None:
    main()


def test_prezzo_con_data_price() -> None:
    # Lo span del prezzo può portare data-price="...": il prezzo è quello, non il prezzo al m² che lo segue.
    # Pagina di trilocali fino a una soglia di prezzo, con ascensore, aste escluse.
    pagina = (RADICE / "tests" / "fixtures" / "idealista-filtri.html").read_text(encoding="utf-8")
    p = analizza_pagina(pagina, Client.ORIGINE)
    assert (p.totale, p.pagine, len(p.annunci)) == (43, 2, 30), p
    prezzi = {a.id: a.prezzo for a in p.annunci}
    assert prezzi["11129975"] == 227773, prezzi["11129975"]  # seguito dal prezzo al m²
    assert prezzi["45517424"] == 143972, prezzi["45517424"]  # con ribasso, senza prezzo al m²
    assert None not in prezzi.values() and min(prezzi.values()) == 68339 and max(prezzi.values()) <= 250000, prezzi
    box = p.annunci[20]  # il prezzo del box sta tra i dettagli e non è né la superficie né il piano
    assert (box.prezzo, box.mq, box.locali, box.piano) == (174335, 40, "3", "2º piano"), box
    assert (p.annunci[8].piano, p.annunci[8].ascensore) == (None, True), p.annunci[8]
