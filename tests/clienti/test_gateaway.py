"""Replay offline dell'HAR: nessuna richiesta di rete.

Un trasporto finto serve le risposte sintetiche dell'HAR (strumenti/sintetiche/gateaway.py) in base a percorso + query,
poi si esegue Client.cerca per la ricerca su Bologna (vendita, pagine 1 e 2) e si controllano i risultati.
"""
from __future__ import annotations

import json
import pathlib
from urllib.parse import parse_qsl, urlencode, urlsplit

from motore.clienti.gateaway import Client, Pagina, percorso_comune
from motore.trasporto import Bloccato, Risposta, _controlla

RADICE = pathlib.Path(__file__).resolve().parents[2]
HAR = RADICE / "tests" / "fixtures" / "har" / "gateaway.har"


def _chiave(url: str) -> tuple[str, tuple]:
    u = urlsplit(url)
    return u.path, tuple(sorted(parse_qsl(u.query, keep_blank_values=True)))


class TrasportoHar:
    def __init__(self, origine: str, har: pathlib.Path = HAR):
        self.origine = origine
        self.richieste: list[str] = []
        self._risposte: dict = {}
        for e in json.loads(har.read_text(encoding="utf-8"))["log"]["entries"]:
            req, res = e["request"], e["response"]
            if req["method"] != "GET" or urlsplit(req["url"]).netloc != urlsplit(origine).netloc:
                continue
            self._risposte[_chiave(req["url"])] = Risposta(res["status"], res["content"].get("text") or "", req["url"])

    def get(self, percorso: str, params: dict | None = None, intestazioni: dict | None = None) -> Risposta:
        url = self.origine + percorso
        if params:
            url += "?" + urlencode({k: v for k, v in params.items() if v is not None})
        self.richieste.append(url)
        r = self._risposte.get(_chiave(url))
        if r is None:
            raise KeyError(f"richiesta non presente nell'HAR: {url}")
        return _controlla(r)


def _verifica(p: Pagina, pagina: int, attesi: int) -> None:
    n = len(p.annunci)
    print(f"pagina {pagina}: totale={p.totale} pagine={p.pagine} annunci={n}")
    assert n == attesi, n
    assert p.totale == 23, p.totale
    assert p.pagine == 2, p.pagine
    pieni = sum(1 for a in p.annunci
                if a.id and a.url == f"{Client.ORIGINE}/id/{a.id}" and a.prezzo)
    assert pieni >= 0.8 * n, f"solo {pieni}/{n} annunci con id/url/prezzo"
    for a in p.annunci:
        assert a.portale == "gate-away" and a.letto_il.endswith("Z")
        assert a.titolo and a.zona == "BOLOGNA", (a.id, a.titolo, a.zona)


def main() -> None:
    t = TrasportoHar(Client.ORIGINE)
    c = Client(t)

    p1 = c.cerca("Bologna")
    _verifica(p1, 1, 12)
    # Ogni caso si cerca per id: le posizioni nella pagina le estrae il generatore.
    per_id = {x.id: x for x in p1.annunci}
    a = per_id["117699"]
    assert (a.id, a.prezzo, a.mq, a.bagni) == ("117699", 108069, 89, "3"), a
    assert a.titolo == "4 Bedrooms Villa for sale in Bologna", a.titolo
    assert a.agenzia == "Agenzia Taribego" and a.condizione == "usato" and (a.lat, a.lon) == (44.51226, 11.39237)
    assert a.foto == ("https://images.gate-away.com/properties2/325590/117699/main/800/"
                      "e3f224f4-7ee2-458d-8960-2b54a9891ed2.jpg"), a.foto
    assert a.caratteristiche == ["4 camere da letto", "terrazzo 79 m²", "video"] and a.locali is None
    assert a.distanza_mare == "67.2 km", a.distanza_mare
    # Prezzo oltre il milione, dotazioni con e senza metri quadri.
    ricca = per_id["239077"]
    assert ricca.prezzo == 1933759 and ricca.caratteristiche == [
        "1 camere da letto", "giardino 615 m²", "terrazzo", "piscina", "terreno 3954 m²"], ricca
    # Locale commerciale: camere e bagni a 0 sono dati mancanti.
    assert per_id["265032"].bagni is None and per_id["265032"].caratteristiche == [], per_id["265032"]
    nuovo = per_id["716300"]
    assert nuovo.condizione == "nuovo" and nuovo.caratteristiche == [
        "3 camere da letto", "terrazzo", "costruttore", "virtual tour", "prezzo: From"], nuovo
    # Prezzo 0 = su richiesta; senza foto, metri e distanza dal mare i campi restano vuoti.
    assert [x.id for x in p1.annunci if x.prezzo is None] == ["397319"]
    vuoto = per_id["674527"]
    assert (vuoto.foto, vuoto.mq, vuoto.distanza_mare) == (None, None, None), vuoto
    assert per_id["251885"].agenzia == 'Agenzia "Tadetebo" & Città', per_id["251885"].agenzia  # virgolette e \u nel JSON
    # PositionType 'F' -> coordinate del centro comune, scartate.
    assert [x.id for x in p1.annunci if x.lat is None and x.lon is None] == ["397319", "537336", "251885"]

    p2 = c.cerca("emilia-romagna/bologna/bologna", pagina=2)
    _verifica(p2, 2, 11)
    assert not {x.id for x in p1.annunci} & {x.id for x in p2.annunci}, "pagine sovrapposte"
    # featured (altri comuni) e additionalResults (comuni vicini) non devono finire tra i risultati.
    testo = t._risposte[_chiave(t.richieste[1])].testo
    for altrui in ("126438", "626315", "576765", "569824"):
        assert f'"IDProperty": {altrui}' in testo and altrui not in {x.id for x in p2.annunci}, altrui

    assert t.richieste[0] == "https://www.gate-away.com/properties/emilia-romagna/bologna/bologna", t.richieste[0]
    assert t.richieste[1] == "https://www.gate-away.com/properties/emilia-romagna/bologna/bologna?pag=2", t.richieste[1]

    # Forma degli URL che la barra degli indirizzi mostra dopo un clic sui filtri.
    r, base = c.richiesta, "/properties/emilia-romagna/bologna/bologna"
    assert r("Bologna", tipologia="apartments") == "/apartments/emilia-romagna/bologna/bologna"
    assert r("Bologna", tipologia=["apartments", "houses"], prezzo_min=100000, prezzo_max=300000,
             stato_immobile="restaurato", camere_min=2, bagni_min=1, box_auto=True, cantina=True, piscina=True,
             terrazzo=True, con_terreno=True, mq_min=60, mq_max=200, terreno_mq_min=500, distanza_sci_max=5) == (
        base + "?cat[]=11&cat[]=1&min_price=100000&max_price=300000&bedrooms=2&bathrooms=1&sqm_min=60&sqm_max=200"
        "&land_sqm=500&conditions[]=1&land=1&garage=1&cellar=1&pool=1&terrace=1&skiresort=5&currency=EUR")
    assert r("Bologna", giardino=True) == base + "?garden=1&currency=EUR"
    assert r("Bologna", ordinamento="priceasc") == base + "?orderby=priceasc"
    assert r("*", regione="tuscany") == "/properties/tuscany"
    assert r("*", provincia="bologna") == "/properties/emilia-romagna/bologna"
    assert r("*", area_turistica="lake-como") == "/properties/lake-como"
    assert r("*", raggio="44.4949,11.3426,5000") == \
        '/properties?circle[]=%7B%22radius%22%3A5000.5%2C%22center_lat%22%3A44.4949%2C%22center_lon%22%3A11.3426%7D'
    assert r("Bologna", terreno_mq_min=500) == base + "?land_sqm=500&land=1&currency=EUR"
    assert r("Bologna", terreno_mq_min=500, giardino=True) == base + "?land_sqm=500&garden=1&currency=EUR"
    assert r("*", raggio="44.51,11.35,1250.5") == \
        '/properties?circle[]=%7B%22radius%22%3A1250.5%2C%22center_lat%22%3A44.51%2C%22center_lon%22%3A11.35%7D'
    assert r("*", mappa_area="44.6 11.3;44.6 11.4;44.5 11.4") == \
        "/properties?polygon[]=[%2244.6%2011.3%22%2C%2244.6%2011.4%22%2C%2244.5%2011.4%22%2C%2244.6%2011.3%22]"
    # Un comune che non e' capoluogo vuole la provincia del client (i capoluoghi bastano da soli).
    rp = Client(t, provincia="Bologna").richiesta
    assert rp("Imola", pagina=3) == "/properties/emilia-romagna/bologna/imola?pag=3"
    assert rp("Castel-Maggiore") == rp("Castel Maggiore") == "/properties/emilia-romagna/bologna/castel-maggiore"
    assert percorso_comune("Borgo di Prova-Prüf Dorf", "Modena") == \
        "emilia-romagna/modena/borgo-di-prova-pruf-dorf"
    assert rp("Bologna") == base
    assert percorso_comune("Carpi", "Modena") == "emilia-romagna/modena/carpi"
    assert percorso_comune("Carpi", "Provincia di Modena") == "emilia-romagna/modena/carpi"
    assert percorso_comune("Firenze") == "tuscany/florence/florence"  # capoluogo: slug inglese della provincia
    assert percorso_comune("Milano", "Milano") == "lombardy/milan/milan"
    assert percorso_comune("properties/marche/ancona/osimo") == "marche/ancona/osimo"
    for comune, provincia in (("Imola", None), ("Carpi", "Atlantide")):
        try:
            percorso_comune(comune, provincia)
        except ValueError as e:
            print("ok ValueError:", e)
        else:
            raise AssertionError(f"{comune} in {provincia} doveva sollevare ValueError")

    # Ogni filtro della mappa, col valore della sua prova, cambia la richiesta rispetto a quella senza filtro.
    mappa = json.loads((RADICE / "plugin" / "motore" / "filtri" / "gateaway.json").read_text(encoding="utf-8"))
    chiavi = {v["chiave"] for v in mappa["filtri"]} - {"comune", "contratto", "pagina"}
    assert chiavi == set(Client.FILTRI), (chiavi ^ set(Client.FILTRI))
    for v in mappa["filtri"]:
        if v["chiave"] not in Client.FILTRI:
            continue
        for pr in v["prova"] if isinstance(v["prova"], list) else [v["prova"]]:
            catturate = []

            class Finto:
                def get(self, percorso, params=None, intestazioni=None):
                    catturate.append((percorso, params))
                    raise KeyError("solo cattura")
            for kw in ({}, {v["chiave"]: pr["valore"]}):
                try:
                    Client(Finto(), provincia="Bologna").cerca(pr.get("comune", "Bologna"), pr.get("contratto", "vendita"), **kw)
                except KeyError:
                    pass
            assert catturate[0] != catturate[1], (v["chiave"], pr, catturate)
    print("ok ogni filtro cambia la richiesta")

    # Chiavi o valori non ammessi, contratto affitto e comuni sconosciuti: ValueError, mai ignorati in silenzio.
    for kw in ({"locali_min": 3}, {"contratto": "affitto"}, {"pagina": 0}, {"tipologia": "castle"},
               {"prezzo_max": "300000"}, {"prezzo_min": 400000, "prezzo_max": 300000}, {"camere_min": 9},
               {"stato_immobile": "bello"}, {"giardino": 1}, {"distanza_mare_max": 7},
               {"distanza_mare_max": 5, "distanza_sci_max": 5}, {"ordinamento": "mostrel"},
               {"regione": "tuscany"}, {"comune": "*", "regione": "tuscany", "provincia": "bologna"},
               {"comune": "*", "raggio": "44,11"}, {"comune": "*", "mappa_area": "44 11;45 11"},
               {"comune": "*", "provincia": "atlantide"}, {"comune": "Atlantide"}):
        kw = dict(kw)
        try:
            c.cerca(kw.pop("comune", "Bologna"), **kw)
        except ValueError as e:
            print("ok ValueError:", e)
        else:
            raise AssertionError(f"{kw} doveva sollevare ValueError")

    # Pagina Cloudflare: il trasporto solleva Bloccato e il client non riprova.
    try:
        _controlla(Risposta(403, "<html><title>Just a moment...</title></html>", "x"))
    except Bloccato:
        print("ok Bloccato su pagina Cloudflare")
    print("TUTTO OK")


def test_gateaway() -> None:
    main()
