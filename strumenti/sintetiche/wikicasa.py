"""wikicasa.it: pagina Nuxt 3 con i dati nel payload __NUXT_DATA__ (formato devalue)."""
from __future__ import annotations

import dataclasses
import re

from .catalogo import (CENTRO, COMUNE, PROVINCIA, QUARTIERI, REGIONE, SIGLA, VICINI, Casa, Catalogo, compatto, har,
                       migliaia, voce)

ORIGINE = "https://www.wikicasa.it"
# Costanti del portale o della forma dei dati: non descrivono un annuncio, quindi non dipendono dal catalogo.
PER_PAGINA = 25                # annunci per pagina, fisso sul portale
PAGINE_NEL_MENU = range(2, 6)  # il menu mostra le prime pagine e l'ultima
ORIGINALE, MEDIA, PICCOLA, GRANDE, ENORME = range(5)  # codici `format` delle foto: il client cerca GRANDE, poi MEDIA
NON_DEFINITO = -1              # l'indice con cui devalue scrive undefined
FOTO_SCRITTE = 2               # quante foto per annuncio finiscono nel file, per tenerlo corto
CONDIZIONI = ("NEW", "REFURBISHED", "GOOD_CONDITION", "TO_REFURBISH")  # valori enumerati del portale
GRUPPI = {"Appartamento": "APPARTAMENTI", "Attico": "ATTICI", "Villa": "VILLE"}
# Una modifica per ogni caso limite: l'annuncio che la porta si estrae.
CASI = {
    "riservato": lambda a, x: {"reservedPrice": True},
    "ribassato": lambda a, x: {"originalPrice": a.prezzo_prima},
    "senza locali": lambda a, x: {"rooms": None},
    "senza mappa": lambda a, x: {"publishMap": False},
    "senza foto": lambda a, x: {"reImages": [], "reImagesSize": 0},
    "senza foto grande": lambda a, x: {"reImages": [
        {**x["reImages"][0], "images": [f for f in x["reImages"][0]["images"] if f["format"] != GRANDE]}, *x["reImages"][1:]]},
    "senza zona": lambda a, x: {"zoneName": None, "agency": Indefinito},
    "html nel testo": lambda a, x: {"description": f"<p>{nome(a)} &amp; cantina</p><br />{a.descrizione}"},
    "nuovo": lambda a, x: {"conditionType": "NEW"},
    "da ristrutturare": lambda a, x: {"conditionType": "TO_REFURBISH"},
    "nuda proprietà": lambda a, x: {"bareOwnership": True},
    "senza bagni": lambda a, x: {"bathrooms": 0},
    "url assente": lambda a, x: {"url": None},
}


@dataclasses.dataclass(frozen=True)
class Tipo:
    """Un valore che devalue scrive come ["Nome", ...]: Ref, Reactive, Set, EmptyRef."""
    nome: str
    valori: tuple


def tipo(nome: str, *valori) -> Tipo:
    return Tipo(nome, valori)


class Indefinito:
    """undefined di JavaScript."""


def devalue(radice) -> str:
    """L'array piatto di devalue: ogni valore sta una volta sola, oggetti e liste contengono indici."""
    piatto: list = []
    visti: dict = {}

    def metti(v) -> int:
        if v is Indefinito:
            return NON_DEFINITO
        semplice = v is None or isinstance(v, (bool, int, float, str))
        if semplice and (chiave := (type(v).__name__, v)) in visti:
            return visti[chiave]
        i = len(piatto)
        piatto.append(None)
        if semplice:
            visti[chiave] = i
            piatto[i] = v
        elif isinstance(v, Tipo):
            piatto[i] = [v.nome, *(metti(x) for x in v.valori)]
        elif isinstance(v, dict):
            piatto[i] = {k: metti(x) for k, x in v.items()}
        else:
            piatto[i] = [metti(x) for x in v]
        return i

    metti(radice)
    return compatto(piatto).replace("<", chr(92) + "u003C")


def estrai(c: Catalogo, quanti: int, tra) -> list:
    """Valori diversi tra loro, a caso."""
    resto = list(tra)
    return [resto.pop(c.intero(0, len(resto) - 1)) for _ in range(quanti)]


def vero(c: Catalogo) -> bool:
    return c.intero(0, 1) == 1


def slug(nome: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", nome.lower()).strip("-")


def nome(a: Casa) -> str:
    return a.titolo.split(" in ")[0]


def immagine(c: Catalogo, posto: int) -> dict:
    base = f"https://images.wk-cdn.it/{c.esadecimale(32)}"
    misure = {MEDIA: f"{c.intero(300, 900)}x{c.intero(200, 700)}", PICCOLA: f"{c.intero(300, 900)}x{c.intero(200, 700)}",
              GRANDE: c.esadecimale(10), ENORME: c.esadecimale(10)}
    return {"realEstatePropertyId": None, "imageId": int(c.cifre(10)), "position": posto, "imageTypeId": None, "title": None,
            "images": [{"format": ORIGINALE, "storagePath": f"{base}//original"},
                       *({"format": f, "storagePath": f"{base}/webp/{m}.webp"} for f, m in misure.items())]}


def agenzia(c: Catalogo, a: Casa) -> dict:
    via = f"Via {c.parola().capitalize()} {c.intero(1, 199)}"
    telefono = f"000{c.cifre(7)}"
    return {"id": int(a.agenzia.id), "latitude": c.decimale(CENTRO[0] - .04, CENTRO[0] + .04, 5),
            "longitude": c.decimale(CENTRO[1] - .06, CENTRO[1] + .06, 5), "address": via, "cityName": COMUNE,
            "companyName": a.agenzia.nome, "name": a.agenzia.nome, "phone": telefono, "displayPhone": telefono,
            "provinceName": PROVINCIA, "url": f"/agenzia-immobiliare/{a.agenzia.slug}-{a.agenzia.id}", "testAgency": False,
            "premium": False}


def annuncio(c: Catalogo, a: Casa, comune: dict) -> dict:
    id_ = int(c.cifre(8))
    return {
        "realEstateID": id_, "agencyID": int(a.agenzia.id), "priceRent": 0, "priceSale": a.prezzo, "rent": False,
        "sale": True, "bareOwnership": False, "sqm": a.mq, "rooms": a.locali, "bathrooms": a.bagni,
        "description": a.descrizione, "cityDto": comune, "typologyID": c.intero(1, 9), "cityName": COMUNE,
        "placeDto": {"cityID": comune["cityId"], "latitude": a.lat, "longitude": a.lon, "placeType": "Z",
                     "provinceID": comune["province"]["provinceId"], "zoneID": int(c.cifre(5))},
        "reservedPrice": False, "title": f"{nome(a)} in {a.via} {a.civico}, {COMUNE}", "publishMap": True,
        "contractType": "SALE", "reImages": [immagine(c, i) for i in range(FOTO_SCRITTE)], "auctionMissingDays": None,
        "address": f"{a.via} {a.civico}", "zoneName": a.quartiere, "agency": agenzia(c, a), "originalPrice": a.prezzo,
        "shortRent": False, "opportunity": False, "energyClass2015": a.classe, "placeId": int(c.cifre(6)),
        "realEstatePropertiesCount": None,
        "date": f"{a.pubblicato:%Y-%m-%dT%H:%M:%S}.000+0000", "luxury": False, "conditionType": c.scelta(CONDIZIONI),
        "balconies": vero(c), "garden": vero(c), "gardenPublic": vero(c), "furnished": vero(c), "reImagesSize": a.foto,
        "url": f"/annuncio/{id_}", "price": a.prezzo,
    }


def elenco(c: Catalogo, case: list[Casa], comune: dict) -> tuple[list[dict], int]:
    """Gli annunci della pagina e la posizione di quello che ha anche la pagina di dettaglio."""
    con_dettaglio, *resto = estrai(c, PER_PAGINA, range(PER_PAGINA))
    casi = dict(zip(resto, CASI))
    con_condizione = {n for n, caso in casi.items() if caso in ("nuovo", "da ristrutturare")}
    # Il portale non scrive i campi che l'agenzia non ha compilato.
    incompleti = estrai(c, c.intero(5, 10), [n for n in resto if n not in con_condizione])
    con_visita = [con_dettaglio, *estrai(c, c.intero(1, 3), resto)]
    annunci = []
    for a in case:
        x = annuncio(c, a, comune)
        if a.n in con_visita:
            x["urlVirtualTour"] = f"https://tour.example.org/{c.esadecimale(11)}"
        if a.n in incompleti:
            for campo in ("energyClass2015", "conditionType", "garden", "gardenPublic"):
                del x[campo]
        annunci.append(x | (CASI[casi[a.n]](a, x) if a.n in casi else {}))
    return annunci, con_dettaglio


def pagina(titolo: str, canonico: str, corpo: str, percorso: str, dati: dict, store: dict) -> str:
    briciole = {"@context": "https://schema.org", "@graph": [{"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "name": COMUNE, "item": canonico, "position": 1}]}]}
    payload = tipo("ShallowReactive", {
        "data": tipo("ShallowReactive", dati),
        "state": tipo("Reactive", {"$ssite-config": {"env": "production", "name": "Wikicasa", "url": ORIGINE}}),
        "once": tipo("Set", "initial-ga-data"), "_errors": tipo("ShallowReactive", {}), "serverRendered": True,
        "path": percorso,
        "pinia": tipo("Reactive", {"gaConfigStoreId": {"gaConfigData": tipo("Ref", tipo("Reactive", {"city": COMUNE}))},
                                   **store, "modalStoreId": {"open": tipo("EmptyRef", "false")}}),
    })
    return (f'<!DOCTYPE html><html lang="it-IT"><head><title>{titolo} • Wikicasa</title>'
            f'<link rel="canonical" href="{canonico}"></head><body><div id="__nuxt">{corpo}</div>'
            f'<script type="application/ld+json" data-nuxt-schema-org="true">{compatto(briciole)}</script>'
            f'<script type="application/json" data-nuxt-data="nuxt-app" data-ssr="true" id="__NUXT_DATA__">'
            f'{devalue(payload)}</script></body></html>')


def card(x: dict) -> str:
    prezzo = "Trattativa riservata" if x["reservedPrice"] else f"€ {migliaia(x['price'])}"
    id_ = x["realEstateID"]
    return (f'<article id="{id_}" data-id="{id_}" data-url="/annuncio/{id_}" data-agency-id="{x["agencyID"]}">'
            f'<a href="/annuncio/{id_}" data-cy="real-estate-link-desktop" aria-label="{x["title"]}"></a>'
            f'<span data-cy="real-estate-price">{prezzo}</span>'
            f'<span data-cy="real-estate-detail-sqm">{x["sqm"]}</span></article>')


def genera(c: Catalogo) -> dict[str, str]:
    case = c.case(PER_PAGINA)
    luogo = {"cityId": int(c.cifre(4)), "cityName": COMUNE, "cityDisplayName": COMUNE, "istatCode": c.cifre(6),
             "longitude": CENTRO[1], "latitude": CENTRO[0], "area": {},
             "province": {"provinceId": int(c.cifre(3)), "region": {}, "provinceName": PROVINCIA}}
    lista, n = elenco(c, case, luogo)
    scelta, breve = case[n], lista[n]  # la casa della pagina di dettaglio e il suo annuncio nella lista
    # Mai un multiplo della pagina: l'ultima pagina è incompleta e il conto delle pagine va arrotondato in su.
    piene = c.intero(8, 30)
    totale = PER_PAGINA * piene + c.intero(1, PER_PAGINA - 1)
    base = f"/vendita-case/{slug(COMUNE)}/"
    zone = [f"zona-{slug(q)}" for q in QUARTIERI]
    voci = "".join(f'<li><a href="{base}{z}/" data-cy="seo-breadcrumb-item-ZONE">{q}</a></li>'
                   for z, q in zip(zone, QUARTIERI))
    # La zona di un altro comune, tra i link vicini: non è una zona di quello cercato.
    vicina = f'<a href="/vendita-case/{slug(VICINI[0])}/zona-{slug(c.parola())}/">{VICINI[0]}</a>'
    menu = f'<li><a href="{base}">1</a></li>' + "".join(
        f'<li><a href="{base}?p={n}">{n}</a></li>' for n in (*PAGINE_NEL_MENU, piene + 1))
    corpo = (f'<nav data-cy="zones"><button><span>Scegli una zona</span></button><ul data-cy="zones_dropdown">{voci}</ul>'
             f'{vicina}</nav><ul data-cy="list-properties">{"".join(f"<li>{card(x)}</li>" for x in lista)}</ul>'
             f'<ul>{menu}</ul>')
    store = {"realEstateListingStoreId": {
        "viewMode": tipo("ShallowRef", "list"), "contractName": tipo("ShallowRef", "SALE"),
        "place": tipo("ShallowRef", {"cityName": COMUNE, "regionName": REGIONE, "displayName": f"{COMUNE} ({SIGLA})",
                                     "urlPathName": slug(COMUNE), "placeType": "C", "zoneName": Indefinito}),
        "listingCount": tipo("ShallowRef", totale), "realEstateList": tipo("ShallowRef", lista),
        "topAgencyList": tipo("EmptyShallowRef", "null"), "listingUrl": tipo("ShallowRef", base),
        "listingSeoFilters": tipo("ShallowRef", [{"url": f"{base}{zone[0]}/"}, {"url": f"{base}vista-mare/"}]),
    }}
    ricerca = pagina(f"Case in vendita a {COMUNE}", ORIGINE + base, corpo, base, {"top-agency-list": []}, store)

    id_ = breve["realEstateID"]
    url = f"/annuncio/{id_}"
    parcheggio, condizione, terrazzo = vero(c), c.intero(1, 4), vero(c)
    immobile = {
        "id": id_, "groupID": None, "description": scelta.descrizione, "publishAddressNumber": str(scelta.civico),
        "publishAddress": False, "publishMap": True, "sale": True, "rent": False, "auction": False, "price": scelta.prezzo,
        "priceRent": 0, "originalPrice": scelta.prezzo, "reservedPrice": False, "date": f"{scelta.pubblicato:%Y-%m-%d}",
        "bathrooms": scelta.bagni, "rooms": scelta.locali, "parking": parcheggio, "cellar": True, "sqM": scelta.mq,
        "hasTerraces": terrazzo, "bedrooms": scelta.camere, "typologyName": scelta.tipologia, "conditionType": str(condizione),
        "floor": str(scelta.piano), "buildingYear": scelta.anno, "latitude": scelta.lat, "longitude": scelta.lon,
        "address": "", "streetName": scelta.via.lower(), "cityName": COMUNE, "cityURL": slug(COMUNE),
        "energyClass2015": scelta.classe, "reImages": breve["reImages"], "provinceName": PROVINCIA,
        "agency": breve["agency"], "hasParking": parcheggio, "luxury": False,
    }
    dati = {"similar-section-link-data": {"similarLinks": [{"listingTypology": GRUPPI[scelta.tipologia],
                                                            "counter": c.intero(2, 90)}]},
            f"re-detail-{id_}--it": {"realEstate": immobile, "listingTypology": GRUPPI[scelta.tipologia],
                                     "similarSearchesData": []}}
    dettaglio = pagina(f"{scelta.tipologia} in vendita, {COMUNE}. {nome(scelta)}, {scelta.mq} mq", ORIGINE + url,
                       f"<main><h1>{nome(scelta)} in Vendita, {COMUNE}</h1></main>", url, dati,
                       {"realEstateDetailsStoreId": {"realEstate": tipo("ShallowRef", immobile)}})
    return {"har/wikicasa.har": har(voce(ORIGINE + base, ricerca)), "dettaglio/wikicasa.html": dettaglio}
