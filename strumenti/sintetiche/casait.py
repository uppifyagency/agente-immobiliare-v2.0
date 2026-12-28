"""casa.it: due pagine di risultati e la pagina del comune (HAR), le due POST della mappa, un apireq, un annuncio."""
from __future__ import annotations

import html
import json
from dataclasses import replace
from urllib.parse import quote

from .catalogo import (CAP, CENTRO, COMUNE, FRASI, PROVINCIA, QUARTIERI, REGIONE, SIGLA, Casa, Catalogo, compatto, har,
                       in_stringa, migliaia, voce)

ORIGINE = "https://www.casa.it"
# Costanti che non dipendono dal catalogo.
PER_PAGINA = 20            # annunci per pagina, fisso nel sito: è anche `size` nelle richieste della mappa
LIVELLO_COMUNE = 9         # codice del comune in resolvedLocations, usato dal client
LIVELLO_PROVINCIA = 7      # un altro livello qualunque: il client deve scartare il luogo con lo stesso nome
PIANO_ULTIMO = 1000        # codice di «ultimo piano» nel parametro level
PREZZO_MASSIMO = 300_000   # il filtro della ricerca salvata, scelto dal test: è nell'URL della richiesta
SOGLIE = {"migliaia": 100_000, "milioni": 1_000_000}  # dove cambia il formato del prezzo sui segnaposto della mappa
METRI_PER_GRADO = 112_000  # di latitudine, arrotondato in su: un punto spostato di tot metri non esce mai dal cerchio
ESAPI = {"esapiSite": "it_casa", "searchResultWithChild": True, "applyFilterToChild": True,
         "searchResultwithCharacteristic": True}
TIPI = {"Appartamento": "appartamento", "Attico": "attico-mansarda", "Villa": "villa"}
# Valori enumerati del portale: ogni annuncio ne estrae uno per campo, senza legami tra i campi.
DISPONIBILITA = ("libero", "occupato", "nuda proprietà", "affittato", None)
CLASSI = (None, "A4", "A2", "A1", "A", "B", "C", "D", "E", "F", "G")
ETICHETTE = ([], [], ["RISTRUTTURATO"], ["LUMINOSO"], ["IN ESCLUSIVA"], ["VISTA PANORAMICA"])
BOX = ("singolo", "doppio", "triplo")
CONDIZIONI = ("nuovo", "ristrutturato", "abitabile", "da ristrutturare")
RISCALDAMENTI, ARIA = ("autonomo", "centralizzato", "assente"), ("presente", "predisposizione", "assente")
ESTERNI = ("balcone", "terrazzo", "giardino condominiale", "giardino privato", "cantina", "piscina")
INCLUSI = ("arredi inclusi", "cantina inclusa", "box incluso")
STANZE = ("Soggiorno", "Cucina", "Camera da letto", "Terrazza", "Vista", "Stanza")


def _estrai(c: Catalogo, quanti: int, tra) -> list:
    """Valori diversi tra loro, a caso."""
    resto = list(tra)
    return [resto.pop(c.intero(0, len(resto) - 1)) for _ in range(quanti)]


def _slug(nome: str) -> str:
    return nome.lower().replace(" ", "-")


def _pagine(totale: int) -> int:
    return -(-totale // PER_PAGINA)


def _segnaposto(prezzo: int) -> dict:
    """Il prezzo in breve: "93,4" k sotto i centomila, "187" k sopra, "1,2" M dal milione."""
    if prezzo >= SOGLIE["milioni"]:
        testo, unita = f"{prezzo / 1_000_000:.1f}", "M"
    elif prezzo >= SOGLIE["migliaia"]:
        testo, unita = str(prezzo // 1000), "k"
    else:
        testo, unita = f"{prezzo / 1000:.1f}", "k"
    return {"price": testo.replace(".", ","), "unit": unita, "originalPrice": prezzo, "hasPriceRange": False}


def _foto(casa: Casa) -> dict:
    cartelle = "/".join(casa.sorte.cifre(9)[i:i + 2] for i in (0, 2, 4))
    return {"uri": f"/listing/0/{cartelle}/{casa.sorte.cifre(9)}.jpg", "alt": casa.sorte.scelta(STANZE)}


def _annuncio(casa: Casa, hkey: str) -> dict:
    """Una voce di search.list. I casi limite li aggiunge chi chiama."""
    c, a = casa.sorte, casa.agenzia
    id_, via_agenzia = c.cifre(8), f"Via {c.parola().capitalize()} {c.intero(1, 199)}"
    prezzo = migliaia(casa.prezzo)
    return {
        "id": int(id_), "refPublisher": casa.riferimento if c.intero(0, 2) else "", "category": "casa",
        "propertyTypeGroup": "case", "propertyType": TIPI[casa.tipologia],
        "features": {
            "mq": casa.mq, "rooms": casa.locali, "bathrooms": casa.bagni, "parkingType": None,
            "price": {"value": prezzo, "min": prezzo, "max": prezzo, "show": True, "marker": _segnaposto(casa.prezzo)},
            "energyClass": c.scelta(CLASSI), "availability": c.scelta(DISPONIBILITA),
            "level": f"{casa.piano}° piano", "includes_property_ownership": None, "rentPrice": None},
        "isProjectProfile": False, "projectData": None, "uri": f"/immobili/{id_}/", "highlight": "",
        "labels": c.scelta(ETICHETTE), "isAuction": False, "description": casa.descrizione, "officeType": "",
        "publisher": {
            "publisherId": int(a.id), "publisherType": "Agency", "publisherName": a.nome, "publisherSlug": a.slug,
            "publisherLogo": f"/{a.id}/logo.jpg",
            "publisherAddress": {"street": via_agenzia, "town": COMUNE, "province": SIGLA, "state": REGIONE,
                                 "country": "IT", "zipCode": CAP, "display": f"{COMUNE}, {via_agenzia}"},
            "publisherPhone": f"000{c.cifre(7)}", "showPhoneNumber": True, "disableAuctions": False,
            "isAgentPro": False, "hasAgents": False, "description": FRASI[0],
            "publisherUrl": f"/agenzie/{a.slug}-{a.id}/"},
        "units": None,
        "geoInfos": {
            "show_address": True, "has_street": True, "street": f"{casa.via} {casa.civico}",
            "district_name": casa.quartiere, "city": COMUNE, "province": SIGLA, "province_full_name": PROVINCIA,
            "region": REGIONE, "lat": casa.lat, "lon": casa.lon, "geo_visibility_level": 1, "hkey": hkey},
        "title": {"main": f"{casa.titolo.split(' in ')[0]} in {casa.via} {casa.civico}", "additional": [casa.quartiere]},
        "media": {"hasVideo": False, "items": [_foto(casa) for _ in range(casa.foto)]},
        "showMqPrice": False,
    }


def _casi_limite(c: Catalogo, annunci: list[dict]) -> None:
    """Dalla seconda pagina: i dati che nella lista possono mancare o avere un'altra forma, su annunci estratti."""
    solo_testo, riservata, vuoto, via_nascosta, senza_titolo, senza_foto, asta, terra = _estrai(c, 8, annunci)
    solo_testo["features"]["price"]["marker"] = None                        # il prezzo resta solo come testo "123.450"
    riservata["features"]["price"]["show"] = False                          # trattativa riservata: il prezzo non si mostra
    vuoto["features"] |= {"mq": None, "rooms": None, "bathrooms": None, "level": None}
    via_nascosta["geoInfos"]["show_address"] = False                        # la via c'è ma il sito non la mostra
    senza_titolo["title"]["main"] = ""
    senza_titolo["highlight"] = "L'AGENZIA PROPONE"
    senza_foto["media"]["items"] = []
    asta["isAuction"] = True
    terra["features"]["level"] = "piano terra"


def _js(testo: str, solo_js: bool) -> str:
    """Il JSON dentro JSON.parse("..."). Con solo_js usa anche gli escape che JavaScript accetta e JSON no: \\' e \\xNN."""
    dentro = in_stringa(testo)
    if solo_js:
        dentro = "".join(f"\\x{ord(x):02x}" if 0xa0 <= ord(x) <= 0xff else x for x in dentro).replace("'", "\\'")
    return f'window.__INITIAL_STATE__ = JSON.parse("{dentro}");'


def _pagina(titolo: str, search: dict, solo_js: bool = False) -> str:
    schede = "".join(
        f'<div role="article" class="is-rel" aria-label="{html.escape(x["title"]["main"])}"><div id="a_{x["id"]}"></div>'
        f'<a href="{x["uri"]}" class="c-bg--w"><p class="tp-s--s">{html.escape(x["highlight"])}</p></a></div>'
        for x in search["list"] if x["id"])
    return (f'<html lang="it"><head><title>{titolo}</title></head><body class="page-search"><div id="root"><div id="app">'
            f'<div class="casait"><div role="region" aria-label="Risultati di ricerca">{schede}</div></div></div></div>\n'
            f'  <script>{_js(compatto({"search": search}), solo_js)}</script>'
            '<script>window.addEventListener("load", function () { console.log("(\\"pronta\\");"); });</script></body></html>')


def _zone(c: Catalogo) -> list[dict]:
    return [{"value": q, "slug": _slug(q), "hkey": c.esadecimale(8), "count": str(c.intero(2, 199))} for q in QUARTIERI]


def _ricerca(c: Catalogo) -> tuple[str, str]:
    """L'HAR e l'hkey del comune, che serve anche agli altri file."""
    hkey = c.esadecimale(8)
    totale = c.intero(201, 399)
    pagine = _pagine(totale)
    prima, seconda = ([_annuncio(x, hkey) for x in c.case(PER_PAGINA, prezzo=(65_000, PREZZO_MASSIMO - 1))] for _ in "12")
    _casi_limite(c, seconda)
    # Il client scarta le voci senza id: una in più non deve diventare un annuncio.
    seconda.insert(c.intero(0, PER_PAGINA), {**_annuncio(c.casa(0), hkey), "id": None, "uri": None})
    luogo = {"name": COMUNE, "lat": CENTRO[0], "lon": CENTRO[1]}
    comune = {
        "total": totale, "list": [],
        "resolvedLocations": [{**luogo, "hkey": c.esadecimale(8), "level": LIVELLO_PROVINCIA},
                              {**luogo, "hkey": hkey, "level": LIVELLO_COMUNE}],
        "breadcrumbData": {"dropdown": {"items": [{"value": f"Tutta {COMUNE}", "slug": "", "hkey": None, "count": ""},
                                                  *_zone(c)]}}}
    url = f"{ORIGINE}/srp?tr=vendita&propertyTypeGroup=casa&price=-{PREZZO_MASSIMO}&q={hkey}"
    titolo = f"Case in vendita a {COMUNE} - Casa.it"
    paginator = {"paginator": {"totalPages": pagine}}
    return har(voce(f"{ORIGINE}/vendita/residenziale/{_slug(COMUNE)}/", _pagina(titolo, comune)),
               voce(url, _pagina(titolo, {"total": totale, **paginator, "list": prima})),
               voce(f"{url}&page=2", _pagina(f"{titolo} - pagina 2", {"total": totale, **paginator, "list": seconda},
                                             solo_js=True))), hkey


def _due_post(c: Catalogo, hkey: str, forma: dict, geo: dict, punti: list[tuple[float, float]], totale: int) -> tuple[str, str]:
    """Le due POST della mappa, corpo mandato e risposta: apireq traduce la forma, search-map dà gli annunci."""
    q = {"tr": "vendita", "propertyTypeGroup": "casa", **forma}
    ((nome, valore),) = forma.items()
    uri = f"/srp/map/?tr=vendita&propertyTypeGroup=casa&{nome}={compatto(valore)}"
    parametri = {"sortType": "relevance", "page": None}
    lista = {"site": "it_casa", "page": 1, "size": PER_PAGINA, "sort": ["relevance"],
             "query": [{"where": [{"geo": geo}], "filters": {"transaction.type": "vendita", "property_type_group": "casa"},
                        "seo": []}]}
    tradotto = {"apireqList": lista, "queryFilters": q, "queryParameters": parametri, "domain": "casa.it", "locale": "it",
                "uri": uri}
    corpo = {"qObject": q, "parameters": {},
             "apireqParams": {"pathname": "/srp/map", "domain": "casa.it", "locale": "it", "esapi": ESAPI,
                              "publisherPage": False, "size": PER_PAGINA},
             "pageType": "searchMap"}
    apireq = {"corpo": corpo, "s": 200,
              "t": compatto({"apireq": tradotto, "uri": uri, "queryFilters": q, "queryParameters": parametri})}
    case = [replace(x, lat=lat, lon=lon) for x, (lat, lon) in zip(c.case(PER_PAGINA, prezzo=(65_000, 1_900_000)), punti)]
    search = {"corpo": {**tradotto, "uri": uri, "queryParameters": parametri}, "s": 200,
              "t": compatto({"total": totale, "paginator": {"totalPages": _pagine(totale)},
                             "list": [_annuncio(x, hkey) for x in case]})}
    return compatto(apireq), compatto(search)


def _cerchio(c: Catalogo, hkey: str) -> tuple[str, str]:
    """Fino a 0,7 raggi per asse: anche l'angolo del quadrato sta nel cerchio, e un grado di longitudine è più corto."""
    raggio = c.intero(700, 1_900)
    punti = [tuple(round(x + raggio * c.decimale(-.7, .7, 4) / METRI_PER_GRADO, 5) for x in CENTRO)
             for _ in range(PER_PAGINA)]
    return _due_post(c, hkey, {"geocircle": [{"circle": {"center": list(CENTRO), "radius": raggio}}]},
                     {"center": list(CENTRO), "distance": raggio}, punti, c.intero(PER_PAGINA + 1, 2 * PER_PAGINA))


def _poligono(c: Catalogo, hkey: str) -> tuple[str, str]:
    """Un vertice per quadrante attorno alla piazza: è sempre convesso, quindi le medie dei vertici cadono dentro."""
    vertici = [[round(CENTRO[0] + su * c.decimale(.02, .03, 3), 3), round(CENTRO[1] + destra * c.decimale(.03, .05, 3), 3)]
               for su, destra in ((1, -1), (1, 1), (-1, 1), (-1, -1))]
    punti = []
    for _ in range(PER_PAGINA):
        pesi = [c.decimale(.1, 1, 4) for _ in vertici]
        punti.append(tuple(round(sum(p * v[i] for p, v in zip(pesi, vertici)) / sum(pesi), 5) for i in (0, 1)))
    return _due_post(c, hkey, {"geopolygon": [{"polygon": vertici}]},
                     {"pathPolygon": [{"lat": lat, "lng": lon} for lat, lon in vertici]}, punti, c.intero(201, 399))


def _apireq(c: Catalogo, hkey: str) -> str:
    """Quasi tutti i filtri insieme: il qObject che la pagina manda e l'uri che riceve."""
    def tra(basso: int, meta: int, alto: int) -> str:
        return f"{c.intero(basso, meta)}-{c.intero(meta + 1, alto)}"
    q = {"tr": "vendita", "propertyTypeGroup": "casa", "propertyTypes": ["appartamento", "attico-mansarda"], "q": [hkey],
         "price": tra(65_000, 150_000, 400_000), "mqPrice": tra(900, 1_900, 4_500), "payment": f"-{c.intero(420, 1_900)}",
         "mq": tra(38, 80, 190), "rooms": tra(1, 3, 6), "bathrooms": f"{c.intero(1, 5)}-",
         "parkingSpaces": f"{c.intero(1, 3)}-", "constructionYear": f"{c.intero(1905, 2015)}-",
         "condition": ["nuovo", "ristrutturato", "da-ristrutturare"], "heating": ["autonomo"], "garden": ["privato"],
         "balconyTerrace": ["balcone", "terrazzo"], "furniture": ["completamente"], "publicationDt": "7d",
         "publisher": ["privati"], "availability": "libero", "energyClass": "C", "level": PIANO_ULTIMO, "lift": True,
         "includesPropertyOwnership": "true", "hasPhoto": True, "hasAC": True, "hasSwimmingPool": True,
         "hasReception": True, "hasVirtualTour": True, "isLux": True, "isUnderConstruction": False,
         "isPrivateNegotiation": False, "isAuction": False}
    def valore(v) -> str:
        return ",".join(v) if isinstance(v, list) else str(v).lower() if isinstance(v, bool) else str(v)
    uri = "/srp?" + "&".join(f"{k}={quote(valore(v), safe=',-')}" for k, v in q.items()) + "&sortType=price-asc"
    return compatto({"s": 200, "qObject": q, "uri": uri})


def _dettaglio(c: Catalogo) -> str:
    casa, id_ = c.casa(0), c.cifre(8)

    def voci(**valori) -> list[dict]:
        return [{"label": k.replace("_", " "), "values": v} for k, v in valori.items()]
    liste = [
        ("Caratteristiche", "features", [
            *voci(Superficie=[{"main": f"{casa.mq} m²", "integrative": []}], Locali=[casa.locali], Bagni=[casa.bagni],
                  Box=[{"main": [{"value": c.scelta(BOX)}, {"value": c.intero(18, 48), "munitAfter": "m²"}]}]),
            {"label": "Altre caratteristiche", "values": _estrai(c, c.intero(2, 4), ESTERNI), "displayType": "tag"}]),
        ("Stato e efficienza energetica", "energyInfos", voci(
            Condizioni_immobile=[c.scelta(CONDIZIONI)], Riscaldamento=[c.scelta(RISCALDAMENTI)],
            Aria_condizionata=[c.scelta(ARIA)],
            Classe_energetica=[{"main": {"value": "non indicata", "customStyle": "ec"}, "integrative": None}])),
        ("Costi", "priceInfos", voci(Prezzo=[{
            "main": {"value": migliaia(casa.prezzo), "munitBefore": "€", "munitAfter": None},
            "integrative": [c.scelta(INCLUSI)]}])),
    ]
    pdp = {"id": int(id_), "floor": {"value": "non indicato"}, "description": {"it": {"text": casa.descrizione}},
           "features": {"featureLists": [{"label": e, "name": n, "order": i, "items": v}
                                         for i, (e, n, v) in enumerate(liste, 1)]},
           "energyClass": {"class": "Non indicata"}}
    sito = {"@context": "http://schema.org/", "@type": "WebSite", "@id": ORIGINE, "name": "Casa.it"}
    return (f'<!DOCTYPE html><html lang="it"><head><title>{casa.tipologia} in Vendita in zona {casa.quartiere} a {COMUNE} - '
            f'{casa.mq}mq - Casa.it</title><link rel="canonical" href="{ORIGINE}/immobili/{id_}/"/></head><body>'
            f'<div id="__next"><h1>{casa.tipologia} in {casa.via}</h1><p>{FRASI[0]}</p></div>'
            f'<script type="application/ld+json">{compatto(sito)}</script>'
            f'<script id="__NEXT_DATA__" type="application/json">{json.dumps({"props": {"pageProps": {"pdp": pdp}}}, ensure_ascii=False)}'
            '</script></body></html>')


def genera(c: Catalogo) -> dict[str, str]:
    ricerca, hkey = _ricerca(c)
    cerchio, poligono = _cerchio(c, hkey), _poligono(c, hkey)
    mappa = "scoperta/casait/mappa"
    return {
        "har/casait.har": ricerca,
        f"{mappa}/cerchio-apireq.json": cerchio[0], f"{mappa}/cerchio-searchmap.json": cerchio[1],
        f"{mappa}/poligono-apireq.json": poligono[0], f"{mappa}/poligono-searchmap.json": poligono[1],
        "scoperta/casait/apireq/A.json": _apireq(c, hkey),
        "dettaglio/casait.html": _dettaglio(c),
    }
