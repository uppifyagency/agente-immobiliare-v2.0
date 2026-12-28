"""Pagine di ricerca di astalegale: HTML reso da Nuxt con la risposta di /webapi/Search nel payload __NUXT_DATA__."""
from __future__ import annotations

import datetime
import html
import json
import re

from .catalogo import COMUNE, REGIONE, SIGLA, VICINI, Casa, Catalogo, compatto, migliaia

SITO = "https://www.astalegale.net"
# Costanti del portale o di legge, uguali per qualunque annuncio.
PER_PAGINA = 12              # risultati di una pagina quando la ricerca non chiede limit
DOPO_LE_PUBBLICAZIONI, FINE_ANNO = 301, 364  # giorni del catalogo: le case si pubblicano entro il 300, le aste dopo
PRIMA_PAGINA = 1             # pageIndex della prima pagina
RIDUZIONE = 25               # l'offerta minima sta sotto il prezzo base al massimo di un quarto (art. 571 c.p.c.)
TRIBUNALE = COMUNE
REGIONE_SITO = REGIONE.replace("-", " ")  # il sito scrive le regioni senza trattino
# tipoProcedura, tipoProceduraEsteso, identificativoProcedura: valori enumerati del sito
PROCEDURE = (
    ("E.C.", "Esecuzioni civili", "Esecuzioni Civili Immobiliari"),
    ("E.C.C.", "Esecuzioni Civili Immobiliari / Espropriazione immobiliare (Cartabia)", "Esecuzioni Civili Immobiliari"),
    ("N.C.P.", "Procedure concorsuali / Nuovo concordato preventivo", "Procedure Concorsuali"),
    ("L.G.", "Procedure concorsuali / Liquidazione giudiziale (CCI)", "Procedure Concorsuali"),
    ("F.", "Procedure concorsuali / Fallimentare", "Procedure Concorsuali"),
    ("P.C.", "Procedure concorsuali / Piano del consumatore", "Procedure Concorsuali"))
RESIDENZIALI = ("Abitazione di tipo civile", "Abitazione di tipo economico", "Abitazione di tipo popolare",
                "Abitazione di tipo rurale", "Abitazione in villini", "Appartamento", "Fabbricato", "Villa")
ALTRI_BENI = ("Cantina", "Garage o autorimessa", "Lastrico solare", "Magazzino", "Negozio", "Opificio industriale", "Terreno",
              "Ufficio")
MODALITA = ("SincronaMista", "Asincrona", "AltraModalita")


def euro(importo: float) -> str:
    """131242.5 -> '131.242,50'"""
    intero, centesimi = f"{importo:.2f}".split(".")
    return f"{migliaia(int(intero))},{centesimi}"


def data_sito(d: datetime.datetime) -> str:
    return d.strftime("%d/%m/%Y - %H:%M")


def slug_scheda(*parti: str) -> str:
    """'Via Badelomo, 7' -> 'Via-Badelomo-7'"""
    return "-".join(re.sub(r"[^\w\s-]", "", p).replace(" ", "-") for p in parti if p and p != "-")


INDEFINITO = object()


def devalue(radice) -> str:
    """Il formato di Nuxt: un array piatto in cui ogni contenitore punta agli indici dei suoi valori.

    Valori semplici uguali e contenitori identici si scrivono una volta sola, come fa la libreria. Una tupla è un
    tipo speciale: ("ShallowReactive", valore) punta al valore, ("Date", testo) lo contiene, ("Set",) è vuoto.
    INDEFINITO diventa -1, l'undefined di JavaScript. Uno spazio dopo ogni virgola tiene separati gli indici: "13,17"
    sembrerebbe un numero con i decimali."""
    piatto: list = []
    visti: dict = {}

    def indice(v) -> int:
        if v is INDEFINITO:
            return -1
        chiave = id(v) if isinstance(v, (dict, list, tuple)) else (type(v), v)
        if chiave in visti:
            return visti[chiave]
        n = visti[chiave] = len(piatto)
        piatto.append(None)
        if isinstance(v, tuple):
            piatto[n] = [v[0], *(x if v[0] == "Date" else indice(x) for x in v[1:])]
        elif isinstance(v, dict):
            piatto[n] = {k: indice(x) for k, x in v.items()}
        elif isinstance(v, list):
            piatto[n] = [indice(x) for x in v]
        else:
            piatto[n] = v
        return n

    indice(radice)
    return json.dumps(piatto, ensure_ascii=False)


def estratti(c: Catalogo, valori, quanti: int) -> list:
    """Tanti valori diversi, in ordine sparso: servono a decidere quale annuncio porta un caso limite."""
    resto = list(valori)
    return [resto.pop(c.intero(0, len(resto) - 1)) for _ in range(quanti)]


def asta(c: Catalogo, casa: Casa, beni: tuple, anni: list[int], titolo: str | None = None, fonte: str = "P", tour: bool = False) -> dict:
    """Un risultato. fonte P: dal Portale Vendite Pubbliche. fonte B: pubblicato da astalegale, con la descrizione.
    Bene, procedura, lotto e modalità si estraggono ognuno per conto suo."""
    id_, quando = fonte + c.cifre(7), c.data(DOPO_LE_PUBBLICAZIONI, FINE_ANNO)
    tipologia, procedura, modalita = c.scelta(beni), c.scelta(PROCEDURE), c.scelta(MODALITA)
    lotto = c.scelta(("LOTTO UNICO", str(c.intero(1, 9))))
    anno, offerta = c.scelta(anni), casa.prezzo - casa.prezzo * c.intero(3, RIDUZIONE) // 100
    titolo = casa.indirizzo if titolo is None else titolo
    r = {
        "codiceLotto": lotto, "comune": casa.comune, "dataAsta": data_sito(quando), "descrizione": casa.descrizione,
        "genere": "Immobili", "id": id_, "friendlyId": f"{id_}-{slug_scheda(tipologia, titolo, casa.comune)}",
        "posizione": {"lat": casa.lat, "lng": casa.lon}, "prezzo": f"€ {euro(casa.prezzo)}",
        # chi pubblica direttamente sul sito ha l'offerta minima senza il segno dell'euro
        "offertaMinima": ("€ " if fonte == "P" else "") + euro(offerta), "prezzoNum": casa.prezzo,
        "proceduraNumeroAnno": f"{c.cifre(3)}/{anno}", "provincia": COMUNE,
        "regione": REGIONE_SITO, "terminePropostaAcquisto": None, "tipologia": tipologia, "tipoProcedura": procedura[0],
        "tipoProceduraEsteso": procedura[1], "identificativoProcedura": procedura[2], "titolo": titolo,
        "tribunale": TRIBUNALE, "urlImmaginePrincipale": f"https://documents.astalegale.net/asta/0/{id_}",
        "hasVirtualTour": tour, "dataPubblicazione": casa.pubblicato.isoformat(), "ambito": "VenditaGiudiziaria",
        "modalitaVendita": modalita, "source": "PVP",
        "provenienza": "Portale Vendite Pubbliche" if fonte == "P" else "Astalegale.net", "isPro": False}
    for chiave in ("descrizione",) if fonte == "P" else ("identificativoProcedura", "source"):
        del r[chiave]
    return r


def oscurata(r: dict) -> dict:
    """L'asta che il sito mostra coperta: cifre e testi sono X, e mancano scheda, posizione e prezzo numerico."""
    coperti = ("dataAsta", "prezzo", "offertaMinima", "proceduraNumeroAnno")
    parole = ("codiceLotto", "titolo", "tipologia")
    r = {k: v for k, v in r.items() if k not in ("friendlyId", "posizione", "prezzoNum")}
    return r | {k: re.sub(r"\d", "X", r[k]) for k in coperti} | {k: re.sub(r"\w", "X", r[k]) for k in parole}


def faccetta(nome: str, quanti: int, tipo: str, slug: str, scelta: bool = False) -> dict:
    return {"name": nome, "count": quanti, "selected": scelta, "type": tipo, "slug": slug}


def scheda(r: dict) -> str:
    """La card accanto al payload: ripete i dati, il client non la legge."""
    via = f"/Aste/Detail/{r.get('friendlyId') or r['id']}"
    e = html.escape
    return (f'<div class="card"><span data-pn-detail-url="val" style="display:none;">{SITO}{e(via)}</span>'
            f'<a href="{e(via)}" role="link" aria-label="{e(r["titolo"])}"><img src="/images/placeholder-card.png" '
            f'alt="{e(r["titolo"])}" class="content-img card-img-top"></a><span>{e(r["tipologia"])}</span>'
            f'<span>Tribunale di {e(r["tribunale"])}</span><strong>Data asta: </strong><span>{r["dataAsta"]} </span>'
            f'<span>Prezzo base: </span><span>{r["prezzo"]}</span><span>Offerta minima: </span>'
            f'<span>{r["offertaMinima"]}</span></div>')


def pagina(c: Catalogo, ricerca: dict, percorso: str) -> str:
    """La pagina /Immobili: due script JSON-LD, le card e il payload. Accanto alla ricerca il payload ha altri dati."""
    risultati = ricerca["results"]["currentPage"]
    tribunali = [{"key": n.lower().replace(" ", "-"), "value": n, "counter": c.intero(15, 900)} for n in (COMUNE, "Modena", "Ferrara")]
    dati = {f"_{c.parola()}_it_0": {"metaTags": [{"tagName": "keywords", "content": "aste giudiziarie, aste immobiliari",
                                                  "id": c.esadecimale(24), "blockType": "text"}]},
            f"/webapi/Search_it_0_POST_{c.esadecimale(16)}": ricerca}
    stato = {"$sSiteLanguage": "it", "$sWebAPI_BaseUrl": "https://api.astalegale.net", "$sSite_Host": SITO,
             "$sSiteSettings": {"tribunali": tribunali, "letto": ("Date", c.data().isoformat(timespec="milliseconds") + "Z")},
             "$sLastUserLocation": INDEFINITO, "$sActiveSearch": ricerca["title"]}
    payload = devalue(("ShallowReactive", {"data": ("ShallowReactive", dati), "state": ("Reactive", stato), "once": ("Set",),
                                           "_errors": ("ShallowReactive", dict.fromkeys(dati)), "path": percorso}))
    ld = [{"url": "http://astalegale.net", "@type": "Organization", "email": "info@example.org"},
          {"url": "http://www.astalegale.net", "name": "Astalegale", "@type": "WebSite", "@context": "http://schema.org"}]
    return ('<!DOCTYPE html><html  lang="it" xml:lang="it"><head>\n<title>Astalegale.net - </title>\n'
            + "\n".join(f'<script type="application/ld+json">{compatto(x)}</script>' for x in ld)
            + '</head><body><div id="__nuxt"><h1>' + ricerca["title"]["mainTitle"]
            + '</h1><div class="result-content">' + "".join(map(scheda, risultati)) + "</div></div>\n"
            + f'<script type="application/json" data-nuxt-data="nuxt-app" data-ssr="true" id="__NUXT_DATA__">{payload}'
            + "</script></body></html>\n")


def ricerca(risultati: list[dict], totale: int, tag: list[dict], luoghi: list[dict], titolo: str) -> dict:
    dirette = sum(r["provenienza"] == "Astalegale.net" for r in risultati)
    return {"tags": tag,
            "facets": {"luoghi": luoghi, "luoghiLabel": "Comune", "categorieLabel": "Categorie", "sottocategorie": [],
                       "sottocategorieLabel": "Sottocategorie", "fascieDiPrezzo": [], "fascieDiPrezzoLabel": "Prezzo",
                       "sitiProvenienzaLabel": "Sito provenienza", "sitiProvenienza": [] if not risultati else [
                           faccetta("Astalegale", dirette, "SitoProvenienza", "false"),
                           faccetta("Altri siti", totale - dirette, "SitoProvenienza", "true")]},
            "results": {"currentPage": risultati, "pageIndex": PRIMA_PAGINA, "pageSize": PER_PAGINA, "totalResults": totale},
            "title": {"mainTitle": titolo}}


def genera(c: Catalogo) -> dict[str, str]:
    # le procedure si aprono in pochi anni, da due a venti prima dell'asta
    anni = estratti(c, range(c.data().year - 20, c.data().year - 1), 6)
    comune = {"id": COMUNE.lower(), "description": f"{REGIONE_SITO}: {COMUNE}", "type": "Luogo"}
    case = c.case(6)
    senza_via, visitabile, ripetuta, *dirette = estratti(c, range(len(case)), 5)
    del_comune = [asta(c, casa, RESIDENZIALI + ALTRI_BENI, anni, titolo="-" if n == senza_via else None,
                       fonte="B" if n in dirette else "P", tour=n == visitabile) for n, casa in enumerate(case)]
    # la stessa casa pubblicata due volte, con due id e non di seguito
    originale = del_comune[ripetuta]
    id_doppio = "P" + c.cifre(7)
    lontani = [n for n in range(len(case) + 1) if n not in (ripetuta, ripetuta + 1)]
    del_comune.insert(c.scelta(lontani), {
        **originale, "id": id_doppio, "friendlyId": originale["friendlyId"].replace(originale["id"], id_doppio),
        "urlImmaginePrincipale": originale["urlImmaginePrincipale"].replace(originale["id"], id_doppio)})

    centesimi, solo_testo, coperta, *altri = estratti(c, range(PER_PAGINA), PER_PAGINA)
    dirette, visitabili = altri[:c.intero(2, 5)], estratti(c, altri, 2)
    regionali = [asta(c, c.casa(n, comune=c.scelta((COMUNE, *VICINI))), RESIDENZIALI, anni,
                      fonte="B" if n in dirette else "P", tour=n in visitabili) for n in range(PER_PAGINA)]
    regionali[coperta] = oscurata(regionali[coperta])
    # un prezzo con i centesimi da arrotondare, e uno che c'è solo come testo
    regionali[centesimi]["prezzoNum"] = round(regionali[centesimi]["prezzoNum"] + c.decimale(.61, .89), 2)
    regionali[centesimi]["prezzo"] = "€ " + euro(regionali[centesimi]["prezzoNum"])
    del regionali[solo_testo]["prezzoNum"]
    totale = c.intero(4 * PER_PAGINA + 1, 5 * PER_PAGINA)  # cinque pagine
    a_bologna = c.intero(totale // 2, totale - 5)
    regione_slug = REGIONE.lower()
    categoria = {"id": "residenziali", "description": "Residenziali", "type": "Categoria"}
    appartamento = {"id": "appartamento", "description": "Appartamento", "type": "Tipologia"}
    return {
        "scoperta/astalegale/comune-bologna.html": pagina(c, ricerca(
            del_comune, len(del_comune), [comune], [faccetta(COMUNE, len(del_comune), "Comune", COMUNE.lower(), True)],
            f"Immobili nel comune di {COMUNE.lower()}"), f"/Immobili?comuni={COMUNE.lower()}"),
        "scoperta/astalegale/emilia-romagna-residenziali.html": pagina(c, ricerca(
            regionali, totale, [{"id": regione_slug, "description": f"Regione: {REGIONE_SITO}", "type": "Luogo"}, categoria],
            [faccetta(COMUNE, a_bologna, "Provincia", SIGLA.lower()), faccetta("Modena", totale - a_bologna, "Provincia", "mo")],
            f"Immobili in {REGIONE_SITO.lower()} nella categoria residenziali"),
            f"/Immobili?categories=residenziali&regioni={regione_slug}"),
        "scoperta/astalegale/zero-risultati.json": compatto(ricerca(
            [], 0, [comune, appartamento], [], f"Immobili nel comune di {COMUNE.lower()} nella categoria appartamento")),
    }
