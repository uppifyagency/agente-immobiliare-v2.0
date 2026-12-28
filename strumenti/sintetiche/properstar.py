"""properstar.it: due pagine della provincia di Bologna e lo stato della ricerca sul solo comune, da __INITIAL_STATE__."""
from __future__ import annotations

import html
import json
from dataclasses import replace

from .catalogo import CENTRO, COMUNE, VICINI, Casa, Catalogo, compatto, har, migliaia, voce

ORIGINE = "https://www.properstar.it"
AREA = "/italia/provincia-di-bologna/in-vendita/appartamento-casa"
NOME_AREA = "Città metropolitana di Bologna"

# Costanti strutturali: non dipendono dal catalogo perché le fissa il portale o l'unità di misura.
PER_PAGINA = 20           # params.pageSize dello stato
CATEGORIA = 8             # category.id di case e appartamenti
PIEDI_PER_MQ = 10.7639    # la superficie arriva anche in piedi quadrati

METRI, PIEDI = {"id": "SquareMeter", "name": "m²"}, {"id": "SquareFoot", "name": "piedi quadrati"}
TIPI = {  # tipologia del catalogo -> type, subType
    "Appartamento": ({"id": "Apartment", "name": "Appartamento"}, {"id": "Apartment", "name": "Appartamento"}),
    "Attico": ({"id": "Apartment", "name": "Appartamento"}, {"id": "Penthouse", "name": "Attico"}),
    "Villa": ({"id": "House", "name": "Casa"}, {"id": "Villa", "name": "Villa"}),
}


def estratti(c: Catalogo, valori, quanti: int) -> list:
    """Tanti valori diversi, in ordine sparso: servono a decidere quale annuncio porta un caso limite."""
    resto = list(valori)
    return [resto.pop(c.intero(0, len(resto) - 1)) for _ in range(quanti)]


def _annuncio(c: Catalogo, casa: Casa, entita: dict, luogo: str, strada: int) -> dict:
    """Un annuncio di search.results.listings. L'agenzia si trova per una di tre strade."""
    tipo, sottotipo = TIPI[casa.tipologia]
    ufficio, utente, conto = casa.agenzia.id, c.cifre(7), c.cifre(7)
    nome = [{"language": "en", "text": f"Agency {c.parola()}"}, {"language": "it", "text": casa.agenzia.nome}]
    if strada == 0:    # contactAccountId
        conto = ufficio
    if strada < 2:     # contactAccountId oppure relatedAccounts di tipo Office
        entita["account"][ufficio] = {"id": int(ufficio), "type": "Office", "name": nome}
    else:              # l'agenzia dell'utente di contatto
        entita["user"][utente] = {"id": int(utente), "agency": {"accountId": int(ufficio), "name": casa.agenzia.nome}}
    via = casa.via[0].lower() + casa.via[1:]
    foto = [{"url": f"https://files-api.properstar.com/api/v2/files/{c.uuid()}/1", "displayOrder": k} for k in (2, 1, 3)]
    return {
        "category": {"id": CATEGORIA}, "isNearby": False, "categoryId": CATEGORIA,
        "area": {"values": [{"unit": PIEDI, "living": round(casa.mq * PIEDI_PER_MQ, 3)},
                            {"original": True, "unit": METRI, "living": casa.mq}], "unit": METRI, "living": casa.mq},
        "price": {"show": True, "values": [{"currencyId": "EUR", "type": "Original", "value": casa.prezzo}]},
        "numberOf": {"rooms": casa.locali, "bedrooms": casa.camere, "bathrooms": casa.bagni},
        "publicationDate": casa.pubblicato.isoformat(), "class": "PropertyListing",
        "transactionType": {"id": "Sell", "name": "Compra"}, "type": tipo, "subType": sottotipo,
        "originalId": casa.riferimento,
        "location": {"placeId": luogo, "countryISO": "IT", "city": casa.comune, "address1": via, "showAddress": True,
                     "latitude": casa.lat, "longitude": casa.lon},
        "state": {"id": "Published", "name": "Pubblicato"},
        "resources": {"pictures": {"number": casa.foto, "items": foto}}, "showContact": True, "contactAccountId": int(conto),
        "contactUsers": [{"contactId": int(c.cifre(6)), "type": "MainAgencyContact", "firstName": c.parola().capitalize(),
                          "phone": f"000{c.cifre(7)}", "countryISO": "IT", "mainLanguage": "it", "userId": int(utente)}],
        "automaticTitle": f"{tipo['name']} in vendita in {via} ({casa.comune}, Italia)",
        "relatedAccounts": [{"id": int(c.cifre(7)), "type": "Contact", "context": "Import"},
                            {"id": int(ufficio), "type": "Office", "context": "Import"}],
        "id": int(c.cifre(9))}


def _casi_limite(c: Catalogo, case: list[Casa], annunci: list[dict]) -> None:
    """Uno per ramo del lettore, ciascuno su un annuncio diverso estratto a sorte."""
    calato, vuoto, datato, senza_via, coperto, riservato, progetto, titolato = estratti(c, range(PER_PAGINA), 8)
    casa = case[calato]
    calo = {"value": casa.prezzo_prima - casa.prezzo, "currencyId": "EUR", "type": "Original"}
    annunci[calato]["price"]["lastChange"] = {"date": casa.aggiornato.isoformat(), "type": "Drop", "amount": [calo]}
    annunci[vuoto]["numberOf"] = {}
    annunci[datato]["constructionYear"] = case[datato].anno
    del annunci[senza_via]["location"]["address1"]
    annunci[senza_via]["automaticTitle"] = f"{annunci[senza_via]['type']['name']} in vendita in {case[senza_via].comune}, Italia"
    annunci[coperto]["location"]["showAddress"] = False
    annunci[riservato]["price"]["show"] = False
    annunci[progetto]["class"] = "UnitListing"
    del annunci[titolato]["automaticTitle"]
    annunci[titolato]["title"] = [{"language": "en", "text": f"Flat {c.parola()}", "original": True},
                                  {"language": "it", "text": f'Casa "{c.parola()}"\ncon caffè all\'angolo', "original": False}]


def _elenco(c: Catalogo, case: list[Casa], entita: dict, luogo: str) -> list[dict]:
    """Le tre strade per l'agenzia compaiono tutte, sparse tra gli annunci."""
    return [_annuncio(c, casa, entita, luogo, n % 3) for casa, n in zip(case, estratti(c, range(len(case)), len(case)))]


def _luogo(c: Catalogo, pid: str, tipo: str, nome: str, slug: str) -> dict:
    lat, lon = CENTRO
    return {"id": int(c.cifre(7)), "placeId": pid, "countryISO": "IT", "type": tipo,
            "localizations": [{"language": "en", "name": f"{nome} (EN)", "locality": nome, "country": "Italy"},
                              {"language": "it", "name": nome, "locality": nome, "country": "Italia"}],
            "slugs": [{"language": "it", "slug": slug, "isCustom": True}], "latitude": lat, "longitude": lon}


def _filtri(pid: str) -> dict:
    """search.results.params.filters di una ricerca senza filtri."""
    vuoti = ("subTypes", "proximities", "preferredProximities", "amenities", "preferredAmenities", "orientations",
             "viewLandscapes", "preferredViewLandscapes", "viewTypes", "preferredViewTypes", "constructionYear",
             "excludedTypes", "accountId")
    estremi = {"min": None, "max": None}
    return {k: None for k in vuoti} | {
        "location": {"placeId": pid, "polygons": [], "excludedPolygons": [], "exact": True}, "transactionType": "Sell",
        "floors": [], "conditionId": [], "classes": ["PropertyListing", "UnitListing"], "luxury": False, "studios": False,
        "types": ["Apartment", "House"], "price": estremi, "area": {"living": estremi | {"unit": None}},
        "numberOf": {"rooms": estremi, "bedrooms": estremi, "bathrooms": estremi}, "availableFrom": estremi}


def _stato(entita: dict, pid: str, annunci: list[dict], pagina: int, totale: int) -> dict:
    return {"entities": entita, "search": {"results": {
        "params": {"filters": _filtri(pid), "params": {"page": pagina, "sort": None, "pageSize": PER_PAGINA}},
        "listings": annunci, "total": totale, "totalRetrievable": totale}}}


def _carta(x: dict) -> str:
    prezzo = f"{migliaia(x['price']['values'][0]['value'])}&nbsp;€" if x["price"]["show"] else "Prezzo su richiesta"
    nome = html.escape(x.get("automaticTitle") or x["title"][-1]["text"])
    return (f'<article class="item-data"><div class="listing-price-main"><span>{prezzo}</span></div>'
            f'<a class="link listing-title" href="/immobili/{x["id"]}">{nome}</a>'
            f'<div class="item-location">{x["location"]["city"]}</div></article>')


def _pagina(stato: dict, numero: int, totale: int) -> str:
    annunci = stato["search"]["results"]["listings"]
    ld = {"@context": "https://schema.org", "@type": "ItemList", "numberOfItems": totale, "itemListElement": [
        {"@type": "ListItem", "position": i, "item": {"@type": "RealEstateListing", "url": f"{ORIGINE}/immobili/{x['id']}"}}
        for i, x in enumerate(annunci, (numero - 1) * PER_PAGINA + 1)]}
    link = "".join(f'<li class="page-link{" active" if p == numero else ""}"><a href="{AREA}{f"?p={p}" if p > 1 else ""}">{p}'
                   "</a></li>" for p in range(1, -(-totale // PER_PAGINA) + 1))
    return (f'<html lang="it"><head><title>{totale} Case e appartamenti in vendita - {NOME_AREA} | Properstar</title>'
            f'<script type="application/ld+json">{compatto(ld)}</script></head><body><main>'
            f'<div class="items-list-small">{"".join(map(_carta, annunci))}</div>'
            f'<ul class="search-pagination">{link}</ul></main>'
            f"<script>window.__INITIAL_STATE__ = {json.dumps(stato)}</script></body></html>")


def genera(c: Catalogo) -> dict[str, str]:
    area, comune = c.esadecimale(24), c.esadecimale(24)
    totale_comune = c.intero(PER_PAGINA + 1, 2 * PER_PAGINA)
    totale_area = c.intero(2 * PER_PAGINA + 1, 5 * PER_PAGINA)  # la provincia ha sempre più annunci del comune

    case = c.case(2 * PER_PAGINA)
    pagine = []
    for n in (1, 2):
        entita = {"place": {area: _luogo(c, area, "administrative_area_level_2", NOME_AREA, "provincia-di-bologna")},
                  "account": {}, "user": {}}
        # Annunci in un comune vicino: nella provincia entrano, nel comune no.
        fuori = estratti(c, range(PER_PAGINA), c.intero(3, 5))
        gruppo = [replace(x, comune=c.scelta(VICINI)) if k in fuori else x
                  for k, x in enumerate(case[(n - 1) * PER_PAGINA:n * PER_PAGINA])]
        annunci = _elenco(c, gruppo, entita, area)
        if n == 1:
            _casi_limite(c, gruppo, annunci)
        url = ORIGINE + AREA + ("?p=2" if n == 2 else "")
        pagine.append(voce(url, _pagina(_stato(entita, area, annunci, n, totale_area), n, totale_area)))

    citta = _luogo(c, comune, "locality", COMUNE, "bologna-loc")
    entita = {"place": {comune: citta}, "placeLocalization": {comune: citta}, "account": {}, "user": {}}
    annunci = _elenco(c, c.case(PER_PAGINA), entita, comune)
    vicino = _annuncio(c, c.casa(PER_PAGINA, comune=c.scelta(VICINI)), entita, comune, c.intero(0, 2)) | {"isNearby": True}
    annunci.insert(c.intero(1, PER_PAGINA - 1), vicino)
    stato = _stato(entita, comune, annunci, 1, totale_comune)
    return {"har/properstar.har": har(*pagine),
            "scoperta/properstar/stato-bologna-loc-esatto.json": json.dumps(stato, ensure_ascii=False)}
