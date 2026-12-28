"""gate-away.com: due pagine di risultati per Bologna, in inglese, con lo stato in preloadedData e nel JSON-LD."""
from __future__ import annotations

import html
import json
from dataclasses import replace

from .catalogo import CENTRO, COMUNE, REGIONE, VICINI, Casa, Catalogo, har, migliaia, voce

ORIGINE = "https://www.gate-away.com"
FOTO = "https://images.gate-away.com/properties2"
LUOGO = "/properties/emilia-romagna/bologna/bologna"

# Costanti strutturali: non dipendono dal catalogo perché le fissa il portale.
PER_PAGINA = 12           # annunci per pagina, la dimensione che il client usa per contare le pagine
LARGHEZZE = (400, 800)    # misure delle foto nello srcset (1x e 2x)
CERCHI_KM = (10, 20)      # titoli del riquadro "Cities near"
NON_TROVATO = 404         # error_code dell'API quando l'annuncio non esiste
TIPO_CARTA = {"evidenza": 4, "risultato": 2}  # data-type delle carte

TIPI = {"Appartamento": "Apartment", "Attico": "Penthouse", "Villa": "Villa"}
NEGOZIO = "Commercial property"
SENZA_DOTAZIONI = {"Garden": 0, "Garden_sqm": 0, "Terrace": 0, "Terrace_sqm": 0, "Pool": 0, "Youtube": ""}


def estrai(c: Catalogo, quanti: int, tra) -> list:
    """Valori diversi tra loro, a caso."""
    resto = list(tra)
    return [resto.pop(c.intero(0, len(resto) - 1)) for _ in range(quanti)]


def dotazioni(c: Catalogo) -> dict:
    """Ognuna per conto suo; i metri quadri del giardino e del terrazzo a volte mancano."""
    giardino, terrazzo = c.intero(0, 1), c.intero(0, 1)
    return {"Premium": int(c.intero(0, 3) == 0), "Garden": giardino, "Garden_sqm": giardino * c.intero(0, 1) * c.intero(40, 900),
            "Terrace": terrazzo, "Terrace_sqm": terrazzo * c.intero(0, 1) * c.intero(6, 80), "Pool": int(c.intero(0, 3) == 0)}


def _nome(casa: Casa) -> str:
    tipo = TIPI.get(casa.tipologia, NEGOZIO)
    camere = {0: "", 1: "1 Bedroom "}.get(casa.camere, f"{casa.camere} Bedrooms ")
    return f"{camere}{tipo}"


def _riga(c: Catalogo, casa: Casa, **altro) -> dict:
    """Un annuncio come sta in searchResults.data."""
    return {
        "IDProperty": int(c.cifre(6)), "IDUser": int(casa.agenzia.id), "IDCity": c.intero(1000, 9999),
        "IDProvince": c.intero(10, 99), "IDRegion": c.intero(1, 20), "Price": casa.prezzo, "Rooms_number": casa.camere,
        "Main_image": f"{c.uuid()}.jpg", "Costruttore": 0, "Premium": 0, "Highlight": 0, "Top": 0, "Youtube": "",
        "VirtualTour": "", "Price_qualifier_id": 1, "Price_qualifier": "", "Sqm": casa.mq, "Land_sqm": 0,
        "Bathrooms": casa.bagni, "Garden": 0, "Garden_sqm": 0, "Pool": 0, "Terrace": 0, "Terrace_sqm": 0, "Tags": [],
        "Coastline_distance": str(c.decimale(61, 94, 1)), "Skiresort_distance": str(c.decimale(35, 80, 1)),
        "Airport_distance": str(c.decimale(3, 28, 3)), "Latitude": str(casa.lat), "Longitude": str(casa.lon),
        "PositionType": "R", "images": {"Slider": [f"{c.uuid()}.jpg" for _ in range(2)], "TotalImageNumber": casa.foto},
        "user": {"Logo": f"/properties/{casa.agenzia.id}/logo.jpg", "Label": casa.agenzia.nome}} | altro


def _voce_ld(posto: int, casa: Casa, riga: dict) -> dict:
    url = f"{ORIGINE}/id/{riga['IDProperty']}"
    nome = f"{_nome(casa)} for sale in {casa.comune} [{riga['IDProperty']}] | Gate-away®"
    stato = "NewCondition" if riga["Costruttore"] else "UsedCondition"
    dove = {"@type": "PostalAddress", "addressCountry": "IT", "addressLocality": casa.comune.upper(), "addressRegion": REGIONE}
    return {"@context": "https://schema.org", "@type": "ListItem", "position": posto, "item": {
        "@context": "https://schema.org", "@type": ["RealEstateListing", "Product"], "@id": url, "name": nome, "url": url,
        "inLanguage": "en_US", "offers": {
            "@type": "Offer", "priceCurrency": "EUR", "price": riga["Price"],
            "itemCondition": f"https://schema.org/{stato}", "itemOffered": {
                "@type": "House" if casa.tipologia == "Villa" else "Apartment", "name": nome, "url": url, "address": dove,
                "floorSize": {"@type": "QuantitativeValue", "value": riga["Sqm"]}, "numberOfRooms": riga["Rooms_number"]}}}}


def _carta(casa: Casa, riga: dict, tipo: str) -> str:
    """La carta visibile: qui il prezzo ha la virgola delle migliaia."""
    n, prezzo = riga["IDProperty"], f"{migliaia(riga['Price'], ',')} €" if riga["Price"] else "Price on request"
    foto = [f"{FOTO}/{riga['IDUser']}/{n}/main/{w}/{riga['Main_image']}" for w in LARGHEZZE]
    img = f'<img src="{foto[0]}" srcset="{foto[0]} 1x, {foto[1]} 2x" alt="">' if riga["Main_image"] else ""
    link = f'{"/properties/" + casa.comune.lower().replace(" ", "-")}/id/{n}'
    return (f'<li class="property-card__container" id="PropertyCard{n}" data-idprop="{n}" data-type="{TIPO_CARTA[tipo]}">'
            f'<a class="property-card__link" href="{link}">{img}<div class="property-card__price"><span class="sr-only">Price:'
            f'</span><span class="property-card__price-primary">{prezzo}</span></div></a>'
            f'<div class="property-card__title">{TIPI.get(casa.tipologia, NEGOZIO)} in {casa.comune}</div>'
            f'<a href="/agency/{riga["IDUser"]}" title="{html.escape(riga["user"]["Label"])}"></a>'
            f'<div class="property-card__area"><span class="details__value">{riga["Sqm"]} m²</span></div></li>')


def _pagina(c: Catalogo, numero: int, annunci: list, evidenza: list, vicini: list, totale: int) -> str:
    pagine = -(-totale // PER_PAGINA)
    primo = (numero - 1) * PER_PAGINA
    dati = {"status": "ok", "data": {
        "searchResults": {"data": [r for _, r in annunci], "count": totale},
        "featured": {"data": [r for _, r in evidenza]}, "additionalResults": {"data": [r for _, r in vicini]}}}
    ld = {"@type": "ItemList", "itemListElement": [_voce_ld(i, *a) for i, a in enumerate(annunci, primo + 1)]}
    link = "".join(f'<li class="page-item active"><span class="page-link">{p}</span></li>' if p == numero else
                   f'<li class="page-item"><a href="{LUOGO}{f"?pag={p}" if p > 1 else ""}" class="page-link">{p}</a></li>'
                   for p in range(1, pagine + 1))
    citta = "".join(f'<h3>Within {km} km</h3><a href="/properties/emilia-romagna/bologna/{v.lower().replace(" ", "-")}">{v}'
                    f'<span class="link-list__count"> ({c.intero(1, 30)})</span></a>' for km, v in zip(CERCHI_KM, VICINI))
    simili = f'<h2>similar properties</h2><ul>{"".join(_carta(*a, "risultato") for a in vicini)}</ul>' if vicini else ""
    return (f'<html lang="en"><head><title>Houses for Sale in {COMUNE}: Italy | Gate-away®</title>'
            f'<link rel="canonical" href="{ORIGINE}{LUOGO}">'
            '<script id="StructuredData_BreadcrumbList" type="application/ld+json">{"@type": "BreadcrumbList"}</script>'
            f'<script id="StructuredData_ItemList" type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>'
            f'</head><body><div id="app"><h1>Properties for sale in {COMUNE}</h1>'
            f'<section class="property-section"><ul>{"".join(_carta(*a, "evidenza") for a in evidenza)}</ul></section>'
            f'<section id="divResults"><ul>{"".join(_carta(*a, "risultato") for a in annunci)}</ul>{simili}'
            f'<ul class="pagination">{link}</ul></section><section><h2>Cities near {COMUNE}</h2>{citta}</section></div>'
            f"<script>var preloadedData = {json.dumps(dati)};</script></body></html>")


def genera(c: Catalogo) -> dict[str, str]:
    totale = c.intero(PER_PAGINA + 6, 2 * PER_PAGINA - 1)  # sempre due pagine, la seconda non piena
    case = c.case(totale)
    # Casi limite: uno per ramo del lettore, su annunci estratti della prima pagina.
    ricca, negozio, nuova, su_richiesta, vuota, accenti, col_video = estrai(c, 7, range(PER_PAGINA))
    case[ricca] = replace(case[ricca], prezzo=c.intero(1_050_000, 1_950_000))
    case[negozio] = replace(case[negozio], tipologia="Negozio", camere=0, bagni=0)
    # Coordinate generiche, del centro del comune: qualche annuncio in tutt'e due le pagine.
    senza_posto = {*estrai(c, c.intero(1, 3), range(PER_PAGINA)), *estrai(c, c.intero(1, 3), range(PER_PAGINA, totale))}
    speciali = {
        ricca: {"Garden": 1, "Garden_sqm": c.intero(120, 900), "Terrace": 1, "Terrace_sqm": 0, "Pool": 1,
                "Land_sqm": c.intero(1_000, 9_000)},
        negozio: SENZA_DOTAZIONI,
        nuova: {"Costruttore": 1, "VirtualTour": f"https://example.org/{c.parola()}", "Price_qualifier": "From"},
        su_richiesta: {"Price": 0},
        vuota: {"Main_image": "", "Sqm": 0, "Coastline_distance": None},
        accenti: {"user": {"Logo": "", "Label": f'Agenzia "{c.parola().capitalize()}" & Città'}},
        col_video: {"Youtube": f"https://example.org/{c.parola()}"},
    }
    righe = []
    for i, casa in enumerate(case):
        riga = _riga(c, casa, **dotazioni(c)) | speciali.get(i, {})
        if i in senza_posto:
            riga |= {"PositionType": "F", "Latitude": str(CENTRO[0]), "Longitude": str(CENTRO[1])}
        righe.append((casa, riga))
    altrove = [[(casa, _riga(c, casa)) for casa in (c.casa(n, comune=v) for n, v in enumerate(VICINI[:3]))] for _ in range(2)]
    evidenza, vicini = altrove
    return {"har/gateaway.har": har(
        voce(ORIGINE + LUOGO, _pagina(c, 1, righe[:PER_PAGINA], evidenza, [], totale)),
        voce(ORIGINE + "/api/properties/tl", json.dumps({"status": "ko", "data": [], "error": [
            {"error_message": "Property not found", "error_code": NON_TROVATO}]}), tipo="application/json"),
        voce(ORIGINE + LUOGO + "?pag=2", _pagina(c, 2, righe[PER_PAGINA:], evidenza, vicini, totale)))}
