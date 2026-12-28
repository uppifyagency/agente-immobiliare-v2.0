"""Risposte sintetiche di immobiliare.it: la pagina della ricerca, la pagina di una zona e gli id geografici.

I campi sono quelli che il client attraversa più quelli vicini che deve ignorare. I nomi dei file delle foto
"piccola" e "grande" sono inventati: conta la chiave (small, medium, large), non il nome.
"""
from __future__ import annotations

import datetime
from dataclasses import dataclass, replace

from .catalogo import COMUNE, PROVINCIA, QUARTIERI, REGIONE, SIGLA, Casa, Catalogo, compatto, har, migliaia, voce

SITO = "https://www.immobiliare.it"

# Costanti che non dipendono dal catalogo.
PER_PAGINA = 25  # dimensione di pagina fissa del portale
PREZZO_MASSIMO, LOCALI_MINIMO = 300_000, 3  # i filtri della ricerca di prova, gli stessi che chiede il test
CONTRATTO, CATEGORIA = "1", "1"  # codici della mappa filtri: vendita, case
LIVELLI = {"italia": -1, "regione": 0, "provincia": 1, "comune": 2}  # codici del portale per il tipo di luogo
VISTE = ({"id": 5, "name": "panoramica"}, {"id": 9, "name": "verde"}, {"id": 1, "name": "mare"},
         {"id": 3, "name": "monti"})  # codici enumerati
STATO_OK = 200
# Il secondo comune delle prove della mappa filtri: luogo pubblico, gli id numerici vengono dal catalogo.
ALTRO_COMUNE, ALTRA_SIGLA, ALTRA_REGIONE = "Milano", "MI", "Lombardia"

ARREDI = ("Arredato", "Parzialmente Arredato", "Solo Cucina Arredata")
PIANI_BASSI = (("T", "Piano terra"), ("S", "Seminterrato"))  # sigla e testo del primo dei due piani


@dataclass(frozen=True)
class Posti:
    """Quale annuncio della pagina porta ogni caso limite. Le posizioni si estraggono: non sono quelle di una pagina."""
    progetto: int
    senza_bagni: int
    su_due_piani: int
    terra: int
    ammezzato: int
    senza_piano: int
    ribassati: tuple[int, ...]
    no_ascensore: tuple[int, ...]      # "No Ascensore" tra le caratteristiche, senza il campo elevator
    ascensore_ignoto: tuple[int, ...]  # né il campo né la caratteristica
    nuovi: tuple[int, ...]
    descritti: tuple[int, ...]         # con la descrizione oltre alla didascalia
    in_vetrina: int                    # i primi della lista


def estrai(c: Catalogo, quanti: int, tra) -> tuple[int, ...]:
    """Posizioni diverse tra loro, a caso."""
    posti = list(tra)
    return tuple(posti.pop(c.intero(0, len(posti) - 1)) for _ in range(quanti))


def posti(c: Catalogo) -> Posti:
    singoli = estrai(c, 6, range(PER_PAGINA))
    altri = [n for n in range(PER_PAGINA) if n != singoli[0]]  # il progetto non ha ascensore, ribasso e descrizione suoi
    senza = estrai(c, c.intero(11, 14), altri)
    ignoti = c.intero(3, 4)
    return Posti(*singoli, ribassati=estrai(c, 2, altri), no_ascensore=senza[ignoti:], ascensore_ignoto=senza[:ignoti],
                 nuovi=estrai(c, c.intero(3, 5), altri), descritti=estrai(c, c.intero(6, 9), altri), in_vetrina=c.intero(5, 8))


def alcuni(c: Catalogo, valori) -> list:
    """Ogni valore c'è o non c'è, a caso, nell'ordine del portale."""
    return [v for v in valori if c.intero(0, 1)]


def codice_regione(regione: str) -> str:
    return regione[:3].lower()


def euro(n: int) -> str:
    return f"€ {migliaia(n)}"


def prezzo(n: int) -> dict:
    return {"visible": True, "value": n, "formattedValue": euro(n)}


def foto(c: Catalogo, tutte: bool = True) -> dict:
    id_ = c.cifre(10)
    base = f"https://pwm.im-cdn.it/image/{id_}"
    urls = {"small": f"{base}/piccola-c.jpg"}
    if tutte:
        urls |= {"medium": f"{base}/m-c.jpg", "large": f"{base}/grande.jpg"}
    return {"id": int(id_), "caption": "Foto inventata.", "urls": urls}


def caratteristiche(casa: Casa, piano: str | None, ascensore: bool | None, bagni: bool = True) -> list[dict]:
    voci = [{"type": "rooms", "label": f"{casa.locali} locali", "compactLabel": str(casa.locali)},
            {"type": "surface", "label": f"{migliaia(casa.mq)} m²"}]
    if bagni:
        voci.append({"type": "bathrooms", "label": "1 bagno" if casa.bagni == 1 else f"{casa.bagni} bagni",
                     "compactLabel": str(casa.bagni)})
    if piano:
        voci.append({"type": "floor", "label": f"Piano {piano}", "compactLabel": piano})
    if ascensore is not None:
        voci.append({"type": "elevator", "label": "Ascensore" if ascensore else "No Ascensore",
                     "compactLabel": "Sì" if ascensore else "No"})
    return voci


def dotazioni(c: Catalogo) -> list[dict]:
    return alcuni(c, ({"type": "balcony", "label": "Balcone"}, {"type": "terrace", "label": "Terrazzo"},
                      {"type": "furniture", "label": c.scelta(ARREDI)}, {"type": "basement", "label": "Cantina"}))


def luogo(casa: Casa) -> dict:
    vicino = QUARTIERI[(QUARTIERI.index(casa.quartiere) + 1) % len(QUARTIERI)]
    return {"address": casa.via, "latitude": casa.lat, "longitude": casa.lon,
            "marker": casa.sorte.scelta(("marker", "marker", "only_area")), "region": REGIONE, "province": PROVINCIA,
            "macrozone": f"{casa.quartiere}, {vicino}", "microzone": casa.quartiere, "city": COMUNE}


def piano_di(casa: Casa, dove: Posti) -> tuple[str | None, str | None]:
    """(sigla, testo) del piano, senza la parte sull'ascensore."""
    if casa.n == dove.senza_piano:
        return None, None
    if casa.n == dove.terra:
        return "T", "Piano terra"
    if casa.n == dove.ammezzato:
        return "R", "Ammezzato"
    if casa.n == dove.su_due_piani:
        sigla, basso = casa.sorte.scelta(PIANI_BASSI)
        return f"{sigla}, {casa.piano}", f"2 piani: {basso}, {casa.piano}°"
    return str(casa.piano), f"{casa.piano}°"


def proprieta(c: Catalogo, casa: Casa, dove: Posti) -> dict:
    ascensore = None if casa.n in dove.ascensore_ignoto else casa.n not in dove.no_ascensore
    bagni = casa.n != dove.senza_bagni
    sigla, testo = piano_di(casa, dove)
    p = {"multimedia": {"virtualTours": [], "hasMultimedia": True}, "isMain": False, "price": prezzo(casa.prezzo),
         "rooms": str(casa.locali), "surface": f"{migliaia(casa.mq)} m²", "typology": {"name": casa.titolo.split(" in ")[0]},
         "category": {"id": int(CATEGORIA), "name": "Residenziale"}, "photo": foto(c), "location": luogo(casa),
         "bedRoomsNumber": str(casa.camere),
         "featureList": caratteristiche(casa, sigla, ascensore, bagni=bagni) + dotazioni(c)}
    if bagni:
        p["bathrooms"] = str(casa.bagni)
    if ascensore:  # senza ascensore il campo manca: non è mai false
        p["elevator"] = True
    if testo:
        p["floor"] = {"value": f"{testo}, con ascensore" if ascensore else testo}
    if c.intero(0, 1):
        p["seaDistanceValue"] = f"{migliaia(c.intero(100, 9_999))} m"
    if viste := alcuni(c, VISTE):
        p["views"] = viste
    if casa.n in dove.descritti:
        p["description"] = f'{casa.descrizione}\nSeconda riga, con "virgolette" e una barra \\.'
    if c.intero(0, 2):
        p["caption"] = f"Didascalia inventata della casa di {casa.via}"
    return p


def progetto(c: Catalogo, casa: Casa, id_: str) -> dict:
    """Più unità: la principale riassume ("2 - 4" locali), quelle che la seguono hanno i loro valori."""
    piccole, grandi = c.intero(2, 4), c.intero(2, 4)
    unita = [c.casa(n, prezzo=(90_000, PREZZO_MASSIMO - 2_000), locali=(2, 2) if n < piccole else (LOCALI_MINIMO, 4))
             for n in range(piccole + grandi)]
    cara = unita[piccole]  # la prima che ha abbastanza locali costa più del massimo
    unita[piccole] = replace(cara, prezzo=PREZZO_MASSIMO + cara.spese)
    # Il bilocale costa meno di tutte: il prezzo del progetto (il minimo) non è mai quello dell'unità giusta.
    unita[0] = replace(unita[0], prezzo=min(u.prezzo for u in unita) - unita[0].spese)
    prezzi = [u.prezzo for u in unita]
    insieme = {"visible": True, "value": min(prezzi), "formattedValue": f"{euro(min(prezzi))} - {euro(max(prezzi))}",
               "minValue": euro(min(prezzi)), "maxValue": euro(max(prezzi))}
    minimo, locali = min(u.mq for u in unita), f"2 - {max(u.locali for u in unita)}"
    principale = {"multimedia": {"virtualTours": [], "hasMultimedia": True}, "isMain": True, "price": insieme,
                  "surface": f"{minimo} m²", "rooms": locali, "typology": {"name": "Progetto"},
                  "category": {"name": "Nuove costruzioni"}, "photo": foto(c), "location": luogo(casa),
                  "description": casa.descrizione, "caption": "Didascalia inventata del progetto",
                  "featureList": [{"type": "rooms", "label": f"{locali} locali", "compactLabel": locali},
                                  {"type": "surface", "label": f"da {minimo} m²"},
                                  {"type": "typologyAmount", "label": f"{len(unita)} tipologie",
                                   "compactLabel": str(len(unita))}]}
    righe = [{"multimedia": None, "bathrooms": str(u.bagni), "isMain": False,
              "floor": {"value": f"{u.piano}° piano, con ascensore"}, "price": prezzo(u.prezzo), "rooms": str(u.locali),
              "elevator": True, "surface": f"{u.mq} m²", "typology": {"name": u.titolo.split(" in ")[0]},
              "matchSearch": u.locali >= LOCALI_MINIMO and u.prezzo <= PREZZO_MASSIMO, "photo": foto(c, tutte=False),
              "url": f"/annunci/{id_}/{c.cifre(8)}/", "featureList": caratteristiche(u, str(u.piano), None)}
             for u in unita]
    return {"price": insieme, "properties": [principale, *righe], "propertiesCount": len(unita),
            "title": f"Appartamenti di nuova costruzione a {COMUNE}", "typology": {"name": "Progetto"},
            "hasMainProperty": True}


def annuncio(c: Catalogo, casa: Casa, dove: Posti) -> dict:
    id_ = c.cifre(9)
    titolo = casa.titolo.replace(f"{casa.via},", f"{casa.via} {casa.civico},")
    if casa.n == dove.progetto:
        parte = progetto(c, casa, id_)
    else:
        parte = {"price": prezzo(casa.prezzo), "properties": [proprieta(c, casa, dove)], "title": titolo,
                 "typology": {"name": titolo.split(" in ")[0]}, "hasMainProperty": False}
    if casa.n in dove.ribassati:
        calo = f"{(casa.prezzo_prima - casa.prezzo) / casa.prezzo_prima * 100:.1f}".replace(".", ",")
        ribasso = {"originalPrice": euro(casa.prezzo_prima), "currentPrice": euro(casa.prezzo),
                   "discountPercentage": calo, "date": f"{casa.aggiornato:%d/%m/%Y}"}
        parte["price"] = parte["price"] | {"loweredPrice": ribasso}
        parte["properties"][0]["price"] = parte["price"]
    ag = casa.agenzia
    inserzionista = {"agency": {"id": int(ag.id), "type": "agency", "label": "agenzia", "displayName": ag.nome,
                                "agencyUrl": f"{SITO}/agenzie-immobiliari/{ag.id}/{ag.slug}/"}}
    if c.intero(0, 1):  # il nome accanto a quello dell'agenzia non è l'agenzia
        inserzionista["agent"] = {"type": "agent", "displayName": f"Agente {c.parola().capitalize()}",
                                  "label": "agente immobiliare"}
    return {"realEstate": {"visibility": "vetrina" if casa.n < dove.in_vetrina else "", "dataType": "list-real-estate",
                           "id": int(id_), "uuid": c.uuid(), "advertiser": inserzionista, "contract": "sale",
                           "isNew": casa.n in dove.nuovi, "luxury": False, "type": "ad", **parte},
            "seo": {"anchor": parte["title"], "url": f"{SITO}/annunci/{id_}/"}}


def pagina(titolo: str, chiave: dict, dati: dict | None, quando: int) -> str:
    """La pagina con lo stato di react-query in __NEXT_DATA__, tra uno script qualunque e i segnaposto delle icone."""
    interrogazione = {"dehydratedAt": quando, "state": {"data": dati, "error": None},
                      "queryKey": ["real-estate-list", chiave, "1", False]}
    stato = compatto({"props": {"pageProps": {"dehydratedState": {"queries": [interrogazione]}}}})
    return (f'<html lang="it"><head><title data-next-head="">{titolo} - Immobiliare.it</title>'
            f'<script id="altro" type="application/json">{{"props":{{}}}}</script></head><body><div id="__next"></div>'
            f'<script id="__NEXT_DATA__" type="application/json">{stato}</script>'
            f'<div style="display: none;"><svg></svg></div></body></html>')


def luoghi(id_: str, comune: str, sigla: str, provincia: str, regione: str) -> dict:
    return {"id": id_, "type": LIVELLI["comune"], "label": comune, "parents": [
        {"id": sigla, "type": LIVELLI["provincia"], "label": provincia},
        {"id": codice_regione(regione), "type": LIVELLI["regione"], "label": regione},
        {"id": "IT", "type": LIVELLI["italia"], "label": "Italia", "center": None}]}


def chiave_di(id_: str, sigla: str, regione: str, **altro) -> dict:
    return {"fkRegione": codice_regione(regione), "idProvincia": sigla, "idComune": id_, **altro, "idNazione": "IT",
            "idContratto": CONTRATTO, "idCategoria": CATEGORIA, "__lang": "it"}


def genera(c: Catalogo) -> dict[str, str]:
    id_comune, id_altro, id_zona = c.cifre(4), c.cifre(4), c.cifre(5)
    slug = COMUNE.lower()
    base = f"{SITO}/vendita-case/{slug}/"
    dove, totale = posti(c), c.intero(PER_PAGINA * 4 + 1, 999)
    case = c.case(PER_PAGINA, prezzo=(65_000, PREZZO_MASSIMO - 2_000), locali=(LOCALI_MINIMO, 5))
    dati = {"count": totale, "totalAds": totale,
            "breadcrumbs": [{"label": "Immobiliare.it", "link": {"url": f"{SITO}/"}, "type": "root", "items": None},
                            {"label": COMUNE, "link": {"url": base}, "type": "city", "items": None}],
            "results": [annuncio(c, casa, dove) for casa in case],
            "seoData": {"title": f"Case in vendita {COMUNE} - Immobiliare.it", "canonical": base, "nextPage": f"{base}?pag=2"},
            "currentPage": 1, "maxPages": -(-totale // PER_PAGINA)}
    quando = int(c.data().replace(tzinfo=datetime.timezone.utc).timestamp()) * 1000
    ricerca = chiave_di(id_comune, SIGLA, REGIONE, prezzoMassimo=str(PREZZO_MASSIMO), localiMinimo=str(LOCALI_MINIMO))
    zona = chiave_di(id_comune, SIGLA, REGIONE, idMZona=[id_zona])
    return {
        "har/immobiliare.har": har(
            voce(f"{base}?prezzoMassimo={PREZZO_MASSIMO}&localiMinimo={LOCALI_MINIMO}",
                 pagina(f"Case in vendita {COMUNE}", ricerca, dati, quando), STATO_OK),
            voce(f"{SITO}/api-next/geography/geography-lists/?id={id_comune}&type=3&__lang=it",
                 compatto(luoghi(id_comune, COMUNE, SIGLA, PROVINCIA, REGIONE)), STATO_OK, "application/json"),
            voce(f"{base}centro/", pagina(f"Case in vendita {COMUNE} Centro", zona, None, quando), STATO_OK)),
        "immobiliare-altro-comune.json": compatto({
            "chiave_pagina": chiave_di(id_altro, ALTRA_SIGLA, ALTRA_REGIONE),
            "geography_lists": luoghi(id_altro, ALTRO_COMUNE, ALTRA_SIGLA, ALTRO_COMUNE, ALTRA_REGIONE)}),
    }
