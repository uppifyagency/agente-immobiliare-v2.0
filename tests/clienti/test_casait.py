"""Replay offline: nessuna richiesta di rete.

Le risposte sono sintetiche: le scrive strumenti/sintetiche/casait.py, i valori attesi qui sono letterali.

1. Un trasporto finto serve le risposte dell'HAR (Bologna, vendita, prezzo max 300000, pagine 1 e 2).
2. Per ogni chiave di Client.FILTRI, con il valore di `prova` della mappa, la richiesta costruita è diversa da quella
   senza filtro.
3. Comune risolto da una pagina SEO finta; chiavi e valori non ammessi sollevano ValueError.
4. Raggio e area disegnata: il corpo delle due POST della mappa è quello che manda la pagina (scoperta/casait/mappa)
   e la risposta si legge bene.
"""
from __future__ import annotations

import json
import math
import pathlib
from urllib.parse import parse_qsl, urlencode, urlsplit

from motore.clienti.casait import GEO, Client, Luogo, Pagina, _q_object, slug
from motore.trasporto import Bloccato, Risposta, _controlla

RADICE = pathlib.Path(__file__).resolve().parents[2]
HAR = RADICE / "tests" / "fixtures" / "har" / "casait.har"
MAPPA = RADICE / "plugin" / "motore" / "filtri" / "casait.json"
SCOPERTA = RADICE / "tests" / "fixtures" / "scoperta" / "casait"

# Città d'esempio. Le zone sono quelle del menu «Scegli la zona» della sua pagina
# (search.breadcrumbData.dropdown.items): il client le legge dal sito, qui le serve la pagina finta.
ZONE_BOLOGNA = {
    "navile": "ae1bd074", "savena": "b227e121", "santo-stefano": "ece6cbd9", "porto-saragozza": "9e79c6a4",
    "san-donato-san-vitale": "6f06bd7a", "borgo-panigale-reno": "ee7eeb29",
}
BOLOGNA = Luogo("Bologna", "135cd372", (44.4949, 11.3426), tuple(ZONE_BOLOGNA.items()))


def con_bologna(c: Client) -> Client:
    """Il luogo d'esempio già risolto, come dopo la prima richiesta alla pagina del comune."""
    c._luoghi["bologna"] = BOLOGNA
    return c


def _chiave(url: str) -> tuple[str, tuple]:
    u = urlsplit(url)
    return u.path, tuple(sorted(parse_qsl(u.query, keep_blank_values=True)))


def _url(origine, percorso, params):
    url = origine + percorso
    return url + "?" + urlencode({k: v for k, v in params.items() if v is not None}) if params else url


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
        url = _url(self.origine, percorso, params)
        self.richieste.append(url)
        r = self._risposte.get(_chiave(url))
        if r is None:
            raise KeyError(f"richiesta non presente nell'HAR: {url}")
        return _controlla(r)


def pagina_finta(stato: dict) -> str:
    return f"<script>window.__INITIAL_STATE__ = JSON.parse({json.dumps(json.dumps(stato))});</script>"


class TrasportoFinto:
    """Registra gli URL; risponde con una SRP vuota o con la pagina SEO di un comune."""
    COMUNI = {"milano": ("Milano", "9f6485c2", 45.4642, 9.19), "imola": ("Imola", "1a2b3c4d", 44.4, 11.7),
              "roma": ("Roma", "a0d22860", 41.89, 12.48), "bologna": ("Bologna", "135cd372", 44.4949, 11.3426)}

    def __init__(self, origine: str):
        self.origine = origine
        self.richieste: list[str] = []

    def post(self, percorso, corpo, intestazioni=None):
        self.richieste.append(f"POST {percorso} {json.dumps(corpo, sort_keys=True)}")
        if percorso.endswith("/apireq"):
            lista = {"page": 1, "size": 20, "query": [{"where": [{"geo": {}}]}]}
            risposta = {"apireq": {"apireqList": lista, "queryFilters": corpo["qObject"]}, "uri": "/srp/map/?x", "queryParameters": {}}
        else:
            risposta = {"list": [], "total": 0, "paginator": {}}
        return Risposta(200, json.dumps(risposta), self.origine + percorso)

    def get(self, percorso, params=None, intestazioni=None):
        url = _url(self.origine, percorso, params)
        self.richieste.append(url)
        path = urlsplit(url).path
        if path.startswith("/vendita/residenziale/"):
            s = path.strip("/").split("/")[-1]
            if s == "paesedelnulla":
                return Risposta(404, "", url)
            nome, h, lat, lon = self.COMUNI.get(s, (s.capitalize(), "0000beef", 40.0, 15.0))
            luogo = {"name": nome, "hkey": h, "level": 9, "lat": lat, "lon": lon}
            zone = [{"value": z, "slug": z, "hkey": k, "count": "1"} for z, k in ZONE_BOLOGNA.items()] if s == "bologna" else []
            stato = {"search": {"resolvedLocations": [luogo], "list": [], "breadcrumbData": {"dropdown": {"items": zone}}}}
            return Risposta(200, pagina_finta(stato), url)
        return Risposta(200, pagina_finta({"search": {"list": [], "total": 0, "paginator": {}}}), url)


def _verifica(p: Pagina, pagina: int) -> None:
    n = len(p.annunci)
    print(f"pagina {pagina}: totale={p.totale} pagine={p.pagine} annunci={n}")
    assert n == 20, n
    assert p.totale == 264, p.totale
    assert p.pagine == 14, p.pagine
    pieni = sum(1 for a in p.annunci if a.id and a.url.startswith(Client.ORIGINE + "/immobili/") and a.prezzo)
    assert pieni >= 0.8 * n, f"solo {pieni}/{n} annunci con id/url/prezzo"
    for a in p.annunci:
        assert a.portale == "casa" and a.letto_il.endswith("Z")
        assert a.prezzo is None or a.prezzo <= 300000, (a.id, a.prezzo)


def deve_fallire(c: Client, *arg, **kw) -> None:
    try:
        c.cerca(*arg, **kw)
    except ValueError as e:
        print("ok ValueError:", str(e)[:110])
    else:
        raise AssertionError(f"{arg} {kw} doveva sollevare ValueError")


def casi_limite(annunci: list) -> None:
    """La seconda pagina ha i dati che nella lista possono mancare, e gli escape che JavaScript accetta e JSON no."""
    # Si cercano per id: quali annunci portano i casi lo estrae il generatore.
    per_id = {a.id: a for a in annunci}
    solo_testo, riservata, vuoto, via_nascosta, senza_titolo, senza_foto, asta, terra = (per_id[x] for x in (
        "58380337", "49298098", "94474890", "64373033", "11961568", "55991424", "98035701", "98954283"))
    assert solo_testo.descrizione.startswith("Casa inventata per i test, in una località di esempio."), solo_testo
    assert "C'è un balcone" in riservata.descrizione, riservata
    assert solo_testo.prezzo == 128519, solo_testo  # il prezzo c'è solo come "128.519"
    assert riservata.prezzo is None, riservata
    assert riservata.condizione == "RISTRUTTURATO", riservata
    assert riservata.caratteristiche == ["RISTRUTTURATO", "classe energetica E", "affittato"], riservata
    assert (vuoto.mq, vuoto.locali, vuoto.bagni, vuoto.piano, vuoto.condizione) == (None,) * 5, vuoto
    assert via_nascosta.indirizzo is None and via_nascosta.lat == 44.48608, via_nascosta
    assert senza_titolo.titolo == "L'AGENZIA PROPONE", senza_titolo
    assert senza_foto.foto is None and asta.foto == "https://images-1.casa.it/800x600/listing/0/94/18/32/162235374.jpg", asta
    assert "asta" in asta.caratteristiche and "asta" not in terra.caratteristiche, asta
    assert terra.piano == "piano terra", terra


def replay_har() -> None:
    t = TrasportoHar(Client.ORIGINE)
    c = con_bologna(Client(t))
    p1 = c.cerca("Bologna", "vendita", prezzo_max=300000)
    _verifica(p1, 1)
    a = p1.annunci[0]
    assert (a.id, a.prezzo, a.mq, a.locali, a.zona) == ("39472072", 117414, 147, "4", "Santo Stefano"), a
    assert (a.bagni, a.piano, a.indirizzo, a.lat, a.lon) == ("3", "7° piano", "Via Rarevene 45", 44.48576, 11.3949), a
    assert a.titolo == "Quadrilocale in Via Rarevene 45" and a.url == "https://www.casa.it/immobili/39472072/", a
    assert a.descrizione.endswith("Qui finisce la descrizione inventata.") and "C'è un balcone" in a.descrizione, a
    assert a.agenzia == "Agenzia Zozoteri" and a.lat and a.lon and a.foto.startswith("https://images-1.casa.it/")
    p2 = c.cerca("bologna", prezzo_max=300000, pagina=2)
    _verifica(p2, 2)
    assert not {x.id for x in p1.annunci} & {x.id for x in p2.annunci}, "pagine sovrapposte"
    casi_limite(p2.annunci)
    assert t.richieste[0] == "https://www.casa.it/srp?tr=vendita&propertyTypeGroup=casa&q=135cd372&price=-300000", t.richieste[0]
    assert t.richieste[1].endswith("&price=-300000&page=2"), t.richieste[1]


def ogni_filtro_cambia_la_richiesta() -> None:
    mappa = json.loads(MAPPA.read_text(encoding="utf-8"))
    chiavi = {v["chiave"] for v in mappa["filtri"]} - {"comune", "contratto", "pagina"}
    assert Client.FILTRI == chiavi, (sorted(Client.FILTRI - chiavi), sorted(chiavi - Client.FILTRI))
    for voce in mappa["filtri"]:
        if voce["chiave"] not in Client.FILTRI:
            continue
        for prova in voce["prova"] if isinstance(voce["prova"], list) else [voce["prova"]]:
            t = TrasportoFinto(Client.ORIGINE)
            c = Client(t)
            comune, contratto = prova.get("comune", "Bologna"), prova.get("contratto", "vendita")
            base = prova.get("base_filtri", {})
            c.cerca(comune, contratto, **base)
            c.cerca(comune, contratto, **{**base, voce["chiave"]: prova["valore"]})
            senza, con = t.richieste[-2], t.richieste[-1]
            if voce["chiave"] in GEO:
                con = t.richieste[-2]  # la POST ad apireq: porta il qObject con la forma
                assert con.startswith("POST /portal-srp/api/v1/apireq ") and f'"{voce["parametro"]}"' in con, con
                assert t.richieste[-1].startswith("POST /portal-srp/api/v1/search-map "), t.richieste[-1]
                continue
            assert senza != con, (voce["chiave"], prova, con)
            assert urlsplit(con).path == "/srp", con
            assert voce["parametro"] + "=" in con or voce["parametro"] == "lift", (voce["chiave"], con)
    print(f"ok {len(Client.FILTRI)} filtri: ogni prova cambia la richiesta ({sorted(GEO)} con le POST della mappa)")


def forme_degli_uri() -> None:
    """Gli uri che la pagina riceve da apireq (archivio delle prove), ricostruiti dal client."""
    c = Client(TrasportoFinto(Client.ORIGINE))
    attesi = [
        (dict(contratto="affitto", tipo_affitto="residential", piano="terra", ascensore="2", solo_trattative_riservate=True,
              asta="solo", nuda_proprieta=True, stato_immobile="abitabile", arredato=["no", "parzialmente"],
              ordinamento="surface-desc"),
         "/srp?tr=affitto&propertyTypeGroup=casa&q=9f6485c2&condition=abitabile&furniture=no,parzialmente"
         "&rentType=residential&availability=nuda-proprieta&level=0&liftIfAtLeast=2&isPrivateNegotiation=true"
         "&isAuction=true&sortType=surface-desc"),
        (dict(contratto="affitto-breve", piano="3", ascensore="no", pubblicato_da="agenzie", ordinamento="date-asc"),
         "/srp?tr=affitto-breve&propertyTypeGroup=case-vacanza&q=9f6485c2&publisher=agenzie&level=3&lift=false&sortType=date-asc"),
        (dict(nuova_costruzione=True, piano="intermedio", ascensore="3"),
         "/srp?tr=vendita&propertyTypeGroup=nuova-costruzione&q=9f6485c2&level=999&liftIfAtLeast=3"),
    ]
    for kw, uri in attesi:
        contratto = kw.pop("contratto", "vendita")
        assert c.url("Milano", contratto, **kw) == uri, (c.url("Milano", contratto, **kw), uri)
    a = c.url("Milano", tipologia=["appartamento", "attico-mansarda"], prezzo_min=100000, prezzo_max=300000,
              prezzo_mq_min=1000, prezzo_mq_max=3000, rata_mutuo_max=800, mq_min=50, mq_max=120, locali_min=2,
              locali_max=4, bagni_min=2, box_auto=1, anno_costruzione_min=1990,
              stato_immobile=["nuovo-ristrutturato", "da-ristrutturare"], riscaldamento="autonomo", giardino="privato",
              balcone_o_terrazzo=True, arredato="completamente", data_pubblicazione="7d", da_privato=True,
              libero=True, classe_energetica="C", piano="ultimo", ascensore="si", con_foto=True, aria_condizionata=True,
              piscina=True, portineria=True, con_virtual_tour=True, immobili_di_prestigio=True,
              escludi_in_costruzione=True, escludi_trattative_riservate=True, asta="escludi", ordinamento="price-asc")
    assert a == ("/srp?tr=vendita&propertyTypeGroup=casa&propertyTypes=appartamento,attico-mansarda&q=9f6485c2"
                 "&price=100000-300000&mqPrice=1000-3000&payment=-800&mq=50-120&rooms=2-4&bathrooms=2-&parkingSpaces=1-"
                 "&constructionYear=1990-&condition=nuovo,ristrutturato,da-ristrutturare&heating=autonomo&garden=privato"
                 "&balconyTerrace=balcone,terrazzo&furniture=completamente&publicationDt=7d&publisher=privati"
                 "&availability=libero&energyClass=C&level=1000&lift=true&hasPhoto=true&hasAC=true&hasSwimmingPool=true"
                 "&hasReception=true&hasVirtualTour=true&isLux=true&isUnderConstruction=false&isPrivateNegotiation=false"
                 "&isAuction=false&sortType=price-asc"), a
    print("ok uri uguali a quelli di apireq")


def comuni_e_errori() -> None:
    t = TrasportoFinto(Client.ORIGINE)
    c = Client(t)
    c.cerca("Milano")
    c.cerca("milano", "affitto")
    assert [u for u in t.richieste if "/vendita/residenziale/" in u] == ["https://www.casa.it/vendita/residenziale/milano/"]
    assert t.richieste[-1].endswith("/srp?tr=affitto&propertyTypeGroup=casa&q=9f6485c2"), t.richieste[-1]
    assert c.url("Imola").endswith("q=1a2b3c4d")
    assert slug("Città di Castello") == "citta-di-castello" and slug("San Lazzaro di Savena") == "san-lazzaro-di-savena"
    assert slug("San Candido - Innichen") == "san-candido-innichen"
    assert slug("Borgo di Prova-Prüf Dorf") == "borgo-di-prova-pruf-dorf"
    deve_fallire(c, "Paesedelnulla")
    for kw in ({"filtro_inventato": 1}, {"contratto": "asta"}, {"locali_min": "tre"}, {"bagni_min": 7},
               {"con_foto": False}, {"piano": "attico"}, {"tipologia": ["villa", "terreno-agricolo"]},
               {"pubblicato_da": "agenzie", "da_privato": True}, {"libero": True, "occupato": True},
               {"tipo_affitto": "residential"}, {"tipologia_gruppo": "ufficio", "tipologia": "villa"},
               {"zona": "savena", "comune": "Milano"}, {"balcone": True}, {"terrazzo": True}, {"raggio": 0},
               {"raggio": "1km"}, {"mappa_area": "44,11;44,12"}, {"mappa_area": "44,11;44,x;45,12"},
               {"raggio": 500, "mappa_area": "44,11;44,12;45,12"}, {"raggio": 500, "zona": "savena"},
               {"raggio": 500, "comune": "135cd372"}, {"pagina": 0}):
        kw = dict(kw)
        comune = kw.pop("comune", "Bologna")
        deve_fallire(c, comune, **kw)
    class Vuoto(TrasportoFinto):
        def get(self, percorso, params=None, intestazioni=None):
            stato = {"search": {"list": [], "total": 0, "paginator": {}, "noResults404": True}}
            return Risposta(404, pagina_finta(stato), percorso)
    vuota = con_bologna(Client(Vuoto(Client.ORIGINE))).cerca("Bologna", tipologia="loft")
    assert vuota.annunci == [] and vuota.totale == 0, vuota
    print("ok 404 con noResults404 = pagina vuota")
    try:
        _controlla(Risposta(403, '<script src="https://ct.captcha-delivery.com/c.js"></script>', "x"))
    except Bloccato:
        print("ok Bloccato su pagina DataDome")


def _metri(a, b) -> float:
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(b[1] - a[1]) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(h))


def _dentro(punto, poligono) -> bool:
    y, x = punto
    dentro = False
    for (y1, x1), (y2, x2) in zip(poligono, poligono[-1:] + poligono[:-1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            dentro = not dentro
    return dentro


class TrasportoMappa:
    """Serve le due risposte della mappa per una forma e registra i corpi delle POST."""

    def __init__(self, nome: str):
        self.apireq = json.loads((SCOPERTA / "mappa" / f"{nome}-apireq.json").read_text(encoding="utf-8"))
        self.search = json.loads((SCOPERTA / "mappa" / f"{nome}-searchmap.json").read_text(encoding="utf-8"))
        self.corpi: list = []

    def post(self, percorso, corpo, intestazioni=None):
        self.corpi.append(corpo)
        r = self.apireq if percorso.endswith("/apireq") else self.search
        return Risposta(r["s"], r["t"], Client.ORIGINE + percorso)

    def get(self, *a, **kw):
        raise AssertionError("la ricerca sulla mappa non deve fare GET")


def forme_sulla_mappa() -> None:
    poligono = "44.519,11.312;44.519,11.386;44.473,11.382;44.472,11.304"
    for nome, filtri, totale in (("cerchio", {"raggio": 762}, 23), ("poligono", {"mappa_area": poligono}, 303)):
        t = TrasportoMappa(nome)
        p = con_bologna(Client(t)).cerca("Bologna", **filtri)
        assert t.corpi == [t.apireq["corpo"], t.search["corpo"]], (nome, t.corpi[0])
        assert p.totale == totale and len(p.annunci) == 20, (p.totale, len(p.annunci))
        if nome == "cerchio":
            fuori = [a.id for a in p.annunci if _metri(BOLOGNA.centro, (a.lat, a.lon)) > 762]
        else:
            fuori = [a.id for a in p.annunci if not _dentro((a.lat, a.lon), [
                [44.519, 11.312], [44.519, 11.386], [44.473, 11.382], [44.472, 11.304]])]
        assert not fuori, (nome, fuori)
        print(f"ok {nome}: stessi corpi delle POST della pagina, totale {p.totale}, 20 annunci tutti dentro la forma")
    t = TrasportoFinto(Client.ORIGINE)
    Client(t).cerca("Milano", "affitto", 2, raggio=500, prezzo_max=900, ordinamento="price-asc")
    apireq, search = (json.loads(x.split(" ", 2)[2]) for x in t.richieste[-2:])
    assert apireq["qObject"] == {"tr": "affitto", "propertyTypeGroup": "casa", "price": "-900",
                                 "geocircle": [{"circle": {"center": [45.4642, 9.19], "radius": 500}}]}, apireq["qObject"]
    assert apireq["parameters"] == {"sortType": "price-asc"} and search["apireqList"]["page"] == 2, (apireq, search)
    salvato = json.loads((SCOPERTA / "apireq" / "A.json").read_text(encoding="utf-8"))
    a, uri = salvato["qObject"], salvato["uri"].replace("&includesPropertyOwnership=true", "")
    a.pop("includesPropertyOwnership")  # filtro solo commerciale, non mappato
    c = Client(TrasportoFinto(Client.ORIGINE))
    kw = dict(tipologia=["appartamento", "attico-mansarda"], prezzo_min=138107, prezzo_max=270018, prezzo_mq_min=1584,
              prezzo_mq_max=3594, rata_mutuo_max=618, mq_min=72, mq_max=129, locali_min=3, locali_max=5, bagni_min=5,
              box_auto=1, anno_costruzione_min=1988, stato_immobile=["nuovo-ristrutturato", "da-ristrutturare"],
              riscaldamento="autonomo", giardino="privato", balcone_o_terrazzo=True, arredato="completamente",
              data_pubblicazione="7d", da_privato=True, libero=True, classe_energetica="C", piano="ultimo",
              ascensore="si", con_foto=True, aria_condizionata=True, piscina=True, portineria=True,
              con_virtual_tour=True, immobili_di_prestigio=True, escludi_in_costruzione=True,
              escludi_trattative_riservate=True, asta="escludi", ordinamento="price-asc")
    assert _q_object(c._parametri("Bologna", "vendita", 1, kw)) == a, _q_object(c._parametri("Bologna", "vendita", 1, kw))
    assert c.url("Bologna", **kw) == uri, (c.url("Bologna", **kw), uri)
    print("ok qObject dei filtri uguale a quello della pagina (apireq/A.json)")


def zone_dalla_pagina_del_comune() -> None:
    t = TrasportoFinto(Client.ORIGINE)
    c = Client(t)
    luogo = c.luogo("Bologna")
    assert dict(luogo.zone) == ZONE_BOLOGNA and luogo.hkey == "135cd372", luogo
    assert c.url("Bologna", zona=["savena", "navile"]).endswith("q=b227e121,ae1bd074"), c.url("Bologna", zona=["savena", "navile"])
    assert [u for u in t.richieste if "/vendita/residenziale/" in u] == ["https://www.casa.it/vendita/residenziale/bologna/"]
    deve_fallire(c, "Bologna", zona="zona-che-non-c-e")
    deve_fallire(c, "Milano", zona="savena")  # Milano nella pagina finta non ha zone
    dall_har = Client(TrasportoHar(Client.ORIGINE)).luogo("Bologna")  # la pagina ha anche la provincia e «Tutta Bologna»
    assert dall_har == BOLOGNA, dall_har
    print("ok zone lette dalla pagina del comune")


def main() -> None:
    zone_dalla_pagina_del_comune()
    replay_har()
    forme_sulla_mappa()
    forme_degli_uri()
    ogni_filtro_cambia_la_richiesta()
    comuni_e_errori()
    print("TUTTO OK")


def test_casait(monkeypatch) -> None:
    monkeypatch.setattr(Client, "PAUSA_RISOLUZIONE", 0)
    main()
