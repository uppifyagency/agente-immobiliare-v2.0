"""Pagine di bakeca.it: elenco delle vendite (HAR), elenco degli affitti, ricerca vuota e pagina di un annuncio.

Casi che ci sono sempre, su annunci estratti. Vendite: una casa premium ripetuta più in basso senza etichetta, "Cinque e più
locali", tipologie senza numero di locali, prezzo solo nella card, trattativa riservata di un privato con nome, altri
privati, id solo in identifier, comune col doppio nome, superficie oltre i mille.
Affitti: trattativa riservata, card senza superficie, card "cerco casa" senza JSON-LD (da scartare), totale oltre i mille.
"""
from __future__ import annotations

import json
from dataclasses import replace

from .catalogo import COMUNE, VICINI, Casa, Catalogo, har, migliaia, voce

ORIGINE = f"https://{COMUNE.lower()}.bakeca.it"
VENDITA, AFFITTO, CERCO = "vendita-case", "offro-casa", "cerco-casa"  # categorie del percorso

# Costanti del portale, uguali per ogni catalogo.
ANNUNCI_PER_PAGINA = 25  # dimensione fissa della pagina degli affitti
INSERZIONISTI = (("Privato", "1_2182"), ("Agenzia", "2_2183"))  # value delle caselle del form, codici del parser
TIPOLOGIE = (("Monolocale", "monolocale_50"), ("Bilocale", "bilocale_52"), ("Trilocale", "trilocale_54"),
             ("Quadrilocale", "quadrilocale_56"), ("Cinque e più locali", "cinque-o-piu-locali_62"),
             ("Attico", "attico_64"), ("Mansarda", "mansarda_66"), ("Villa", "villa_68"), ("Altro", "20_70"))
DOPPIO_NOME = "San Candido - Innichen"  # luogo pubblico con due lingue


def estrai(c: Catalogo, quanti: int, tra) -> list:
    """Valori diversi tra loro, a caso."""
    resto = list(tra)
    return [resto.pop(c.intero(0, len(resto) - 1)) for _ in range(quanti)]


def tipo(casa: Casa) -> str:
    return TIPOLOGIE[min(casa.locali, 5) - 1][0]


def euro(n: int, segno: str = "€") -> str:
    return f"\n    {migliaia(n)} {segno}\n  "


def slug(testo: str) -> str:
    return "-".join("".join(x if x.isalnum() else " " for x in testo.lower()).split())


def ld(dati: dict) -> str:
    return f'<script type="application/ld+json">{json.dumps(dati, ensure_ascii=False)}</script>'


def prodotto(casa: Casa, pid: str, categoria: str, prezzo: int | None, privato: str | None = None) -> dict:
    """Il JSON-LD di una card; privato è il nome dell'inserzionista che non è un'agenzia."""
    offerta = {"price": str(prezzo)} if prezzo else {}
    offerta["seller"] = {"@type": "Person", "name": privato} if privato else {"@type": "RealEstateAgent",
                                                                            "name": casa.agenzia.nome}
    return {"url": f"{ORIGINE}/dettaglio/{categoria}/{slug(casa.titolo)}-{pid}",
            "description": casa.descrizione[:150] + "…", "name": casa.titolo, "productID": pid,
            "image": f"https://static.bakeca.it/immagini/{casa.sorte.cifre(3)}/{slug(casa.titolo)}-"
                     f"{casa.sorte.esadecimale(12)}.jpg",
            "offers": offerta, "address": {"addressLocality": casa.comune},
            "geo": {"latitude": casa.lat, "longitude": casa.lon}}


def figura(d: dict, foto: int) -> str:
    return (f'<picture class="block w-full relative bg-white"><img loading="lazy" src="{d["image"]}" alt="{d["name"]}">'
            f'<span class="absolute text-white text-sm"><svg></svg><span>{foto}</span></span></picture>')


def salva(pid: str, categoria: str) -> str:
    return (f'<button title="Salva nei preferiti" data-sezione="case" data-categoria="{categoria}" data-uuid="{pid}" '
            'data-toggle-class="text--section" class="ml-auto bg-white"><svg></svg></button>')


def card(casa: Casa, d: dict | None, pid: str, categoria: str, prezzo: str, riga: str, premium: bool = False,
         strong: str = "<strong>") -> str:
    """La card normale. Senza d è un annuncio "cerco casa": niente JSON-LD e niente foto."""
    titolo = d["name"] if d else tipo(casa)
    url = d["url"] if d else f"{ORIGINE}/dettaglio/{categoria}/{slug(titolo)}-{pid}"
    etichetta = ('<span class="uppercase text-sm text--section font-semibold">Premium</span>' if premium
                 else f'<span class="uppercase text-sm">{casa.pubblicato:%d/%m/%Y}</span>')
    agenzia = (f'<span class="block text-sm truncate">Agenzia: <span class="font-normal">{casa.agenzia.nome}</span></span>'
               if premium else "")
    return (f'<div data-id="{pid}" class="cursor-pointer border-b relative p-3 annuncio-in-elenco bg-white">{ld(d) if d else ""}'
            f'<a href="{url}{"?from-premium" if premium else ""}" class="flex items-start relative">'
            f'<div class="flex-none text-center border">{figura(d, casa.foto) if d else "<picture></picture>"}</div>'
            f'<div class="pl-3 relative"><h2 class="mb-1 text-sm font-semibold">{titolo}</h2>'
            f'<strong class="text--section text-base block">{prezzo}</strong>'
            f'<span class="text-sm font-semibold">{riga}</span>'
            f'<p class="text-sm mt-2 hidden">{casa.descrizione[:150]}…</p>{agenzia}</div></a>'
            f'<div class="px-3 py-2 relative flex items-center"><div class="text-center">{etichetta}</div>'
            f'<div class="flex"><span class="text-sm text-slate-700 truncate block px-3">{strong}{casa.comune}</strong></span>'
            f'{salva(pid, categoria)}</div></div></div>')


def card_grande(casa: Casa, d: dict, prezzo: str, riga: str) -> str:
    """La card degli affitti con la foto grande: la riga di superficie e tipologia è testo libero dopo il comune."""
    return (f'<section data-id="{d["productID"]}"\n         class="annuncio-foto-grande relative px-4 py-4 annuncio-in-elenco '
            f'rounded bg-white"><a href="{d["url"]}" data-ref="product" class="flex flex-wrap items-start">{ld(d)}'
            f'<div class="relative border bg-white w-full block">{figura(d, casa.foto)}</div>'
            f'<div class="text-sm mt-4 w-full relative"><span class="uppercase text-sm">{casa.pubblicato:%d/%m/%Y}</span>'
            f'<h2 class="text-heading-5 my-1">{d["name"]}</h2>'
            f'<strong class="text--section text-base block">{prezzo}</strong>'
            f'<span class="text-sm truncate block"><strong >{casa.comune}</strong></span>\n{riga}  '
            f'<p class="text-sm mt-2 hidden">{d["description"]}</p></div></a>'
            f'<div class="flex relative">{salva(d["productID"], AFFITTO)}</div></section>')


PUBBLICITA = ('<div class="bg-white text-center border rounded my-4"><h3>Vuoi più contatti dai tuoi annunci?</h3>'
              '<a class="px-4 py-2 rounded bg-white border--section text--section border" '
              'href="https://www.bakeca.it/info/business/">\n      Scopri come\n    </a></div>')


def form(totale: int, categoria: str) -> str:
    """Il form dei filtri: le caselle hanno anche loro un data-id, che non è un annuncio."""
    gruppi = "".join(
        f'<div class="facet-group"><h3 class="facet-group--title">{titolo}</h3>' + "".join(
            f'<label title="{testo}"><input data-id="{nome}_{i}" name="{nome}[]" value="{valore}" type="checkbox" '
            f'class="facet-group--checkbox"><span class="facet-group--label">{testo}</span></label>'
            for i, (testo, valore) in enumerate(voci)) + "</div>"
        for titolo, nome, voci in (("Inserzionista", "inserzionistacase", INSERZIONISTI),
                                   ("Tipologia Immobile", "tipoimmobile", TIPOLOGIE)))
    return (f'<form x-data="FacetSearchComponent({{ insertions: \'{migliaia(totale)} annunci\' }})" id="filterForm" '
            f'class="filter__form" action="" method="post"><input type="hidden" name="link_categoria" value="{categoria}">'
            f'<input type="hidden" name="luogo" value="">{gruppi}'
            f'<button type="submit">{migliaia(totale)} annunci</button></form>')


def pagina(titolo: str, corpo: str, luoghi: list[str]) -> str:
    sito = ld({"@context": "http://schema.org", "@type": "Organization", "name": "Bakeca", "url": "https://www.bakeca.it/"})
    in_fondo = "".join(f'<a class="text--section__hover" href="{ORIGINE}/annunci/{VENDITA}/luogo/{x.lower().replace(" ", "+")}/" '
                       f'title="{x}">{x}</a>' for x in luoghi)
    return (f'<!DOCTYPE html><html lang="it" class="case"><head><base href="/"><title>{titolo}</title>{sito}</head>'
            f'<body class="case" data-component="app"><div id="advLeaderboard" class="b-adv"></div>{corpo}'
            f'<footer>{in_fondo}<span class="font-semibold text--section capitalize">case in vendita</span></footer>'
            '</body></html>')


def elenco(totale: int, categoria: str, card_: list[str], luoghi: list[str]) -> str:
    """Il form compare due volte, a lato e nel pannello per i telefoni."""
    corpo = (f'<article class="container"><aside>{form(totale, categoria)}</aside><div class="annuncio-elenco">'
             f'{"".join(card_[:4])}{PUBBLICITA}{"".join(card_[4:])}</div></article><div class="modal">{form(totale, categoria)}</div>')
    return pagina(f"Annunci {categoria} a {COMUNE} su Bakeca", corpo, luoghi)


def vendite(c: Catalogo) -> str:
    case = c.case(c.intero(14, 20))
    posti = range(len(case))
    premium, solo_card, riservata, in_identifier = estrai(c, 4, posti)
    grande, altro_comune, cinque = estrai(c, 3, posti)
    forzate = {grande: {"comune": DOPPIO_NOME, "mq": c.intero(1_010, 2_400)}, altro_comune: {"comune": c.scelta(VICINI)},
               cinque: {"locali": c.intero(5, 9)}}
    senza_locali = dict(zip(estrai(c, 3, [n for n in posti if n != cinque]), estrai(c, 3, ("Villa", "Mansarda", "Attico", "Altro"))))
    privati = {riservata, *estrai(c, c.intero(2, 6), posti)}
    card_, ripetuta = [], ""
    for casa in (replace(x, **forzate.get(x.n, {})) for x in case):
        n, pid = casa.n, c.esadecimale(13) if c.intero(0, 1) else c.cifre(13)
        d = prodotto(casa, pid, VENDITA, None if n in (solo_card, riservata) else casa.prezzo,
                     c.parola().capitalize() if n in privati else None)
        if n == in_identifier:
            d["identifier"] = {"@type": "PropertyValue", "name": "Bakeca", "value": d.pop("productID")}
        prezzo = "Trattativa riservata" if n == riservata else euro(casa.prezzo)
        riga = f"{migliaia(casa.mq)} mq . {senza_locali.get(n) or tipo(casa)}"
        card_.append(card(casa, d, pid, VENDITA, prezzo, riga, premium=n == premium))
        if n == premium:
            ripetuta = card(casa, d, pid, VENDITA, prezzo, riga)
    card_.insert(c.intero(premium + 1, len(card_)), ripetuta)
    return elenco(len(case), VENDITA, card_, [COMUNE, *VICINI, DOPPIO_NOME])


def affitti(c: Catalogo) -> str:
    riservati = estrai(c, c.intero(1, 4), range(ANNUNCI_PER_PAGINA))
    senza_mq = estrai(c, c.intero(2, 4), range(ANNUNCI_PER_PAGINA))
    card_ = []
    for casa in c.case(ANNUNCI_PER_PAGINA, mq=(28, 130), locali=(1, 4)):
        riservata = casa.n in riservati
        d = prodotto(casa, c.esadecimale(13), AFFITTO, None if riservata else casa.canone,
                     c.parola().capitalize() if riservata else None)
        riga = tipo(casa) if casa.n in senza_mq else f"{casa.mq} mq . {tipo(casa)}"
        card_.append(card_grande(casa, d, "Trattativa riservata" if riservata else euro(casa.canone, "&euro;"), riga))
    card_.insert(c.intero(0, ANNUNCI_PER_PAGINA), cerco(c, ANNUNCI_PER_PAGINA))
    return elenco(c.intero(1_100, 2_900), AFFITTO, card_, [COMUNE])


def cerco(c: Catalogo, n: int) -> str:
    casa = c.casa(n, locali=(1, 1))
    return card(casa, None, c.esadecimale(13), CERCO, euro(casa.canone, "&euro;"), "", strong="<strong >")


def vuota(c: Catalogo) -> str:
    """La risposta 404 di una ricerca senza risultati: annunci suggeriti di altre categorie, nessun form dei filtri."""
    card_ = []
    for n in range(1, c.intero(2, 5)):
        casa = c.casa(n, mq=(28, 60), locali=(1, 1))
        d = prodotto(casa, c.esadecimale(13), AFFITTO, casa.canone)
        card_.append(card(casa, d, d["productID"], AFFITTO, euro(casa.canone, "&euro;"), f"{casa.mq} mq . {tipo(casa)}",
                          strong="<strong >"))
    card_.insert(c.intero(0, len(card_)), cerco(c, 0))
    corpo = ('<section class="pt-4"><h3 class="font-normal">Nessun risultato disponibile</h3></section>'
             '<div class="b-elenco-ricerca"><h2>Ti potrebbero interessare questi\n                annunci</h2>'
             f'{"".join(card_)}</div>')
    return pagina(f"Annunci di monolocale in vendita a {COMUNE} su Bakeca", corpo, [COMUNE])


def dettaglio(c: Catalogo) -> str:
    casa = c.casa(5, comune=c.scelta((COMUNE, *VICINI)))
    d = prodotto(casa, c.cifre(13), VENDITA, casa.prezzo)
    # nel JSON-LD del portale il testo intero porta le entità HTML
    d["description"] = casa.descrizione.replace("'", "&#039;").replace("à", "&agrave;")
    d["address"] = {"@type": "PostalAddress", "streetAddress": casa.indirizzo, "addressLocality": casa.comune}
    d["amenityFeature"] = [{"@type": "LocationFeatureSpecification", "name": n, "value": v} for n, v in (
        ("Tipo immobile", tipo(casa).title()), ("Metri quadri (m2)", casa.mq), ("Classe energetica", casa.classe),
        (c.scelta(("Arredato", "Ascensore", "Riscaldamento")), ""))]  # le voci vuote si saltano
    percorso = ld({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i, "item": {"@id": f"{ORIGINE}{p}", "name": nome}}
        for i, (p, nome) in enumerate((("", f"Bakeca {COMUNE}"), (f"/annunci/{VENDITA}/", "Case in vendita")), 1)]})
    corpo = (f"{ld(d)}{percorso}<article id='articleMainContent'><h1 class='page__title'>{casa.titolo}</h1>"
             f"<div class='page__subtitle'>{migliaia(casa.prezzo)} &euro;</div>"
             f'<div id="annuncio_foto"><span id="current_position">1</span> di {casa.foto}<img src="{d["image"]}"></div>'
             f'<div id="annuncio_descrizione">{casa.descrizione}</div></article>')
    return pagina(f"{casa.titolo} - Annunci {COMUNE}", corpo, [COMUNE])


def genera(c: Catalogo) -> dict[str, str]:
    return {"har/bakeca.har": har(voce(f"{ORIGINE}/annunci/{VENDITA}/", vendite(c))),
            "scoperta/bakeca/offro-casa.html": affitti(c),
            "scoperta/bakeca/vendita-monolocale.html": vuota(c),
            "dettaglio/bakeca.html": dettaglio(c)}
