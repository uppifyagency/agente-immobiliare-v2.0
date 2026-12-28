"""Risposte di Subito.it: la pagina di ricerca (__NEXT_DATA__) e gli elenchi di valori di hades.subito.it.

Casi forzati, non lasciati al seme (che sceglie solo quale annuncio li porta): ascensore sì, no e assente; annuncio senza
prezzo; senza superficie né locali; senza foto; privato, anche con un nome di negozio da ignorare; negozio senza nome; quartiere
al posto del comune; mappa con e senza indirizzo o assente; caratteristica senza valori e con due valori; testo con a capo,
virgolette e segni che la pagina scrive come \\u003c; una voce che non è un annuncio.
"""
from __future__ import annotations

import json

from .catalogo import CAP, COMUNE, PROVINCIA, REGIONE, SIGLA, Casa, Catalogo, compatto, har, voce

BASE = "/annunci-emilia-romagna/vendita/appartamenti/bologna/bologna/"

# Costanti del portale, uguali per ogni catalogo.
ANNUNCI_PER_PAGINA = 30                                                     # dimensione fissa della pagina
CATEGORIA = {"id": "7", "label": "Appartamenti", "parentId": "6", "friendlyName": "appartamenti"}
STATI = (("10", "Nuova costruzione"), ("20", "Ottimo - ristrutturato"),     # codici enumerati dei filtri
         ("30", "Buono - abitabile"), ("40", "Da ristrutturare"))
RISCALDAMENTI = (("1", "Centralizzato"), ("2", "Autonomo"))
PARCHEGGI = (("1", "Box privato"), ("2", "Posto auto riservato"), ("3", "Posto auto libero"))
CLASSI = {"G": "1200", "F": "1100", "E": "1000", "D": "900", "C": "800", "B": "700", "A": "600"}
LOCALI = [*((str(n), str(n)) for n in range(1, 11)), ("11", "Più di 10")]   # l'elenco del filtro Locali
BAGNI = [("1", "1"), ("2", "2"), ("3", "3"), ("4", "Più di 3")]
# I casi unici, ciascuno su un annuncio diverso.
CASI = ("testo con segni", "due posti", "nessun posto", "privato con negozio", "negozio senza nome", "senza prezzo",
        "senza ascensore", "senza misure", "senza foto")


def estratti(c: Catalogo, valori, quanti: int) -> list:
    """Tanti valori diversi, in ordine sparso: servono a decidere quale annuncio porta un caso limite."""
    resto = list(valori)
    return [resto.pop(c.intero(0, len(resto) - 1)) for _ in range(quanti)]


def codice_piano(piano: int) -> tuple[str, str]:
    """I codici partono da 1 = interrato: 4 è il piano terra, 12 è oltre il settimo."""
    return (str(piano + 4), str(piano)) if piano <= 7 else ("12", "Oltre il 7°")


def caratteristica(uri: str, etichetta: str, tipo: str, *valori: tuple[str, str]) -> dict:
    return {uri: {"type": tipo, "uri": uri, "label": etichetta, "values": [{"key": k, "value": v} for k, v in valori]}}


def si_no(uri: str, etichetta: str, vero: bool) -> dict:
    return caratteristica(uri, etichetta, "bool", ("1", "Sì") if vero else ("0", "No"))


def assegna(c: Catalogo) -> list[dict]:
    """Le proprietà di ogni annuncio: ogni valore compare, ma l'annuncio che lo porta è estratto. I casi unici stanno separati."""
    def mazzo(*valori) -> list:
        return [valori[k % len(valori)] for k in estratti(c, range(ANNUNCI_PER_PAGINA), ANNUNCI_PER_PAGINA)]

    colonne = {"balcone": mazzo(True, False), "ascensore": mazzo(True, False), "giardino": mazzo(True, False, False),
               "mappa": mazzo("", "punto", "", "via"), "zona": mazzo(True, False, False, False),
               "privato": mazzo(True, False, False, False, False)}
    righe = [{k: v[n] for k, v in colonne.items()} | {"caso": ""} for n in range(ANNUNCI_PER_PAGINA)]
    for caso, n in zip(CASI, estratti(c, range(ANNUNCI_PER_PAGINA), len(CASI))):
        righe[n]["caso"] = caso
    return righe


def caratteristiche(casa: Casa, p: dict) -> dict:
    s, caso, f = casa.sorte, p["caso"], {}
    if caso != "senza misure":
        f |= caratteristica("/size", "Superficie", "number", (str(casa.mq), f"{casa.mq} mq"))
        f |= caratteristica("/room", "Locali", "list", (str(casa.locali), str(casa.locali)))
    f |= si_no("/balcony", "Balcone", p["balcone"])
    if caso != "senza prezzo":
        f |= caratteristica("/price", "Prezzo", "number", (str(casa.prezzo), f"{casa.prezzo} €"))
    if caso != "senza ascensore":
        f |= si_no("/elevator", "Ascensore", p["ascensore"])
    f |= caratteristica("/floor", "Piano", "list", codice_piano(casa.piano))
    f |= caratteristica("/heating", "Riscaldamento", "list", s.scelta(RISCALDAMENTI))
    f |= caratteristica("/building_condition", "Stato", "list", s.scelta(STATI))
    f |= caratteristica("/bathrooms", "Bagni", "list", (str(casa.bagni), str(casa.bagni)))
    f |= si_no("/garden", "Giardino", p["giardino"])
    posti = estratti(s, PARCHEGGI, {"due posti": 2, "nessun posto": 0}.get(caso, 1))
    f |= caratteristica("/parking", "Parcheggio", "list", *posti)
    return f | caratteristica("/energy_class", "Classe energetica", "list", (CLASSI[casa.classe], casa.classe))


def luogo(casa: Casa, p: dict, codici: dict[str, str]) -> dict:
    g = {"uri": "/geo", "type": "geo", "label": "Comune",
         "region": {"uri": "/geo/region", "id": codici["regione"], "value": REGIONE, "friendlyName": "emilia-romagna",
                    "label": "Regione", "level": 0},
         "city": {"uri": "/geo/city", "id": codici["provincia"], "value": PROVINCIA, "label": "Provincia", "level": 1,
                  "friendlyName": "bologna", "shortName": SIGLA, "regionId": codici["regione"]},
         "town": {"uri": "/geo/town", "id": codici["comune"], "value": COMUNE, "label": "Comune", "level": 2,
                  "friendlyName": "bologna", "istat": codici["comune"], "cityId": codici["provincia"], "hasZone": True}}
    if p["zona"]:
        g["zone"] = {"uri": "/geo/zone", "id": f"{codici['comune']}-{casa.sorte.intero(1, 9)}", "value": casa.quartiere,
                     "label": "Zona", "level": 3}
    if p["mappa"]:
        g["map"] = {"latitude": str(casa.lat), "longitude": str(casa.lon)}
        if p["mappa"] == "via":
            g["map"]["address"] = f"{casa.via},{casa.civico},{CAP} {COMUNE} {SIGLA}, Italia"
    return g


def inserzionista(casa: Casa, p: dict) -> dict:
    s, caso = casa.sorte, p["caso"]
    chi = {"name": "", "type": 1, "phone": "000" + s.cifre(8), "userId": s.cifre(7), "company": True}
    if caso == "privato con negozio" or p["privato"] and caso != "negozio senza nome":
        return chi | {"type": 0, "company": False} | ({"shopName": casa.agenzia.nome} if caso == "privato con negozio" else {})
    return chi | {"shopId": s.cifre(6), "shopName": "" if caso == "negozio senza nome" else casa.agenzia.nome}


def annuncio(casa: Casa, p: dict, codici: dict[str, str]) -> dict:
    s, numero = casa.sorte, casa.sorte.cifre(9)
    testo = casa.descrizione
    if p["caso"] == "testo con segni":
        testo = testo.replace(". ", ".\n", 1) + ' Detta "la casa <b>finta</b> & bella".'
    quante = 0 if p["caso"] == "senza foto" else s.intero(1, 3)
    foto = [{"cdnBaseUrl": f"https://images.example.org/api/v1/images/{s.esadecimale(2)}/{s.uuid()}"} for _ in range(quante)]
    return {"kind": "AdItem", "urn": f"id:ad:{s.uuid()}:list:{numero}", "type": {"key": "s", "value": "In vendita"},
            "category": CATEGORIA, "subject": casa.titolo, "body": testo, "date": f"{casa.pubblicato:%Y-%m-%d %H:%M:%S}",
            "images": foto, "features": caratteristiche(casa, p), "advertiser": inserzionista(casa, p),
            "geo": luogo(casa, p, codici),
            "urls": {"default": f"https://www.subito.it/appartamenti/{casa.via.lower().replace(' ', '-')}-{numero}.htm"}}


def ricerca(c: Catalogo) -> str:
    codici = {"regione": c.cifre(2), "provincia": c.cifre(3), "comune": c.cifre(6)}
    annunci = [annuncio(x, p, codici) for x, p in zip(c.case(ANNUNCI_PER_PAGINA), assegna(c))]
    totale = c.intero(130, 290)
    sponsor = {"kind": "BannerItem", "urn": f"id:banner:{c.uuid()}", "subject": "Spazio pubblicitario"}
    con_foto = [x for x in annunci if x["images"]]
    posto = c.intero(1, ANNUNCI_PER_PAGINA - 1)
    dati = {"props": {"pageProps": {"initialState": {"items": {
        "total": totale, "totalPages": -(-totale // ANNUNCI_PER_PAGINA), "hasError": False,
        "originalList": [*annunci[:posto], sponsor, *annunci[posto:]]}}}}}
    # Next.js scrive questi segni come escape, così il testo non può chiudere lo script
    interno = compatto(dati).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    immagini = compatto({"@context": "https://schema.org", "@graph": [
        {"@type": "ImageObject", "contentUrl": x["images"][0]["cdnBaseUrl"], "name": x["subject"]} for x in con_foto[:2]]})
    # il numero del titolo viene dalla configurazione SEO e non è il totale della ricerca
    return (f'<!DOCTYPE html><html lang="it"><head><title>{totale + c.intero(200, 600)} Appartamenti in vendita {COMUNE} - Subito.it'
            f'</title><link rel="canonical" href="https://www.subito.it{BASE}"><script type="application/ld+json">{immagini}</script>'
            f'</head><body><div id="__next"><p class="caption total-ads">{totale} risultati</p>'
            f'<h1>Appartamenti in vendita a {COMUNE}</h1></div>'
            f'<script id="__NEXT_DATA__" type="application/json">{interno}</script></body></html>')


def valori(voci) -> str:
    return compatto({"values": [{"key": k, "value": v} for k, v in voci]})


def genera(c: Catalogo) -> dict[str, str]:
    hades = "https://hades.subito.it/v1/values"
    rifiuto = json.dumps({"status": "Bad Request", "errors": [{"info": "bad request"}], "request_id": c.uuid(), "code": 400})
    return {"har/subito.har": har(
        voce(f"https://www.subito.it{BASE}", ricerca(c)),
        voce("https://www.subito.it/hades/v1/search/query?", rifiuto, 400, "application/json"),
        voce(f"{hades}/rooms", valori(LOCALI), tipo="application/json"),
        voce(f"{hades}/bathrooms/types", valori(BAGNI), tipo="application/json"),
        voce(f"{hades}/building_condition/types?category=7", valori(STATI), tipo="application/json"))}
