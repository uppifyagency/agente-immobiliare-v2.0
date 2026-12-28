"""cercacasa.it: pagina Angular con i risultati nel TransferState (<script id="serverApp-state">)."""
from __future__ import annotations

from .catalogo import CAP, COMUNE, Casa, Catalogo, compatto, har, migliaia, voce

ORIGINE = "https://cercacasa.it"
API = "https://api.cercacasa.it/api"
# Costanti del portale o della forma dei dati: non descrivono un annuncio, quindi non dipendono dal catalogo.
LIMITE = 15          # annunci per pagina, fisso sul portale
STATO_HTTP = 200     # la risposta dell'API copiata nel TransferState
FOTO_SCRITTE = 2     # quante foto per annuncio finiscono nel file, per tenerlo corto
LINGUE_VUOTE = ("fr", "es", "ge", "ru")  # il portale scrive sempre queste lingue, spesso senza testo
# Valori enumerati del portale.
CONDIZIONI = ("buone-condizioni", "ottime-condizioni", "ristrutturato", "abitabile", "nuova-costruzione")
CUCINE = ("abitabile", "semi-abitabile", "angolo-cottura", "cucinotto")
RISCALDAMENTI = ("autonomo", "centralizzato", "a-pavimento", "")
CONTESTI = ("civile", "medio-signorile", "popolare", "non-indicato")
DOTAZIONI = ("garage", "parking_space", "furnished", "elevator", "garden", "basement", "balcony", "terrace")
ALTRE_DOTAZIONI = ("tavern", "sottotetto", "soppalco", "alarm")  # solo nella lista
TIPOLOGIE = {"Appartamento": "appartamenti", "Attico": "attici", "Villa": "ville"}
# Una modifica per ogni caso limite: l'annuncio che la porta si estrae.
CASI = {
    "riservato": {"private_negotiation": True},
    "senza via": {"address_visible": False},
    "centro": {"city": "Centro citta'"},
    "senza città": {"city": None, "zip_code": None},
    "posto auto": {"typology": "posto-auto", "parking_space": True, "bathrooms": 0, "floors": 0, "images": []},
    "negozio": {"typology": "negozi", "typologyCategory": "commerciale"},
    "senza superficie": {"surface": 0},  # resta la superficie commerciale
    "senza mappa": {"map_visibility": False},
}


def estrai(c: Catalogo, quanti: int, tra) -> list[int]:
    """Posizioni diverse tra loro, a caso."""
    posti = list(tra)
    return [posti.pop(c.intero(0, len(posti) - 1)) for _ in range(quanti)]


def presenti(c: Catalogo, campi) -> dict:
    """Ogni dotazione c'è una volta su tre."""
    return {campo: c.intero(0, 2) == 0 for campo in campi}


def scheda(c: Catalogo, a: Casa) -> dict:
    """I campi che la lista e la pagina dell'annuncio hanno in comune, con le chiavi del portale."""
    return {
        "address": a.indirizzo, "city": COMUNE, "total_rooms": a.locali, "floors": a.piano,
        "kitchen": c.scelta(CUCINE), "heating": c.scelta(RISCALDAMENTI), "conditions": c.scelta(CONDIZIONI),
        "condominium_fees": str(a.spese), "energy_class": a.classe, "construction_year": a.anno,
        **presenti(c, DOTAZIONI),
        "descriptions": [{"language": "en", "string": "Made-up home for tests."},
                         {"language": "it", "string": a.descrizione},
                         *({"language": x, "string": ""} for x in LINGUE_VUOTE)],
    }


def foto(c: Catalogo, id_: str) -> dict:
    return {"url": f"https://cdn.cercacasa.it/listings/{id_}/{c.cifre(13)}.jpg", "description": "", "alt": "foto",
            "type": "image"}


def agenzia(c: Catalogo, a: Casa) -> dict:
    # Solo dati di contatto: gli altri campi del blocco agenzia non servono alla lettura e non si scrivono.
    return {
        "name": a.agenzia.nome, "slug": a.agenzia.slug, "about_description": "", "city": COMUNE.upper(),
        "address": f"Via {c.parola().capitalize()} {c.intero(1, 199)}", "phone_number": f"000{c.cifre(7)}",
        "email": f"info@{a.agenzia.slug}.example.org", "logo_img": f"https://foto.example.org/{c.esadecimale(12)}.png",
        "image_gallery": [], "id": c.esadecimale(24),
    }


def annuncio(c: Catalogo, a: Casa, comuni: dict) -> dict:
    """`comuni` sono i campi di `scheda`."""
    id_ = c.esadecimale(24)
    x = comuni | {
        "ref_code": a.riferimento, "title": a.titolo, "slug": f"{TIPOLOGIE[a.tipologia]}-{c.parola()}-{c.esadecimale(8)}",
        "address_visible": True, "surface": a.mq, "state": COMUNE, "zip_code": CAP, "status": "available",
        "location": {"type": "Point", "coordinates": [a.lon, a.lat]}, "price": a.prezzo, "contract_type": "buy",
        "total_floors": a.piani, "bathrooms": a.bagni, "bedrooms": a.camere, **presenti(c, ALTRE_DOTAZIONI),
        "private_negotiation": False, "map_visibility": True, "context": c.scelta(CONTESTI),
        "typology": TIPOLOGIE[a.tipologia], "typologyCategory": "residenziale", "is_auction": False,
        "images": [foto(c, id_) for _ in range(FOTO_SCRITTE)], "mq_commercial": a.mq, "agentId": c.esadecimale(24),
        "agencyId": c.esadecimale(24), "lat": a.lat, "lng": a.lon, "agency": agenzia(c, a),
        "agent": {"image_gallery": [], "agency_role": "agente"}, "id": id_,
    }
    return x


def ridotto(x: dict, a: Casa) -> dict:
    """L'annuncio senza i campi che il portale spesso non manda. Senza provincia, `city` è il quartiere e non il comune."""
    assenti = ("lat", "lng", "total_rooms", "elevator", "energy_class", "alarm", "sottotetto", "soppalco")
    return {k: v for k, v in x.items() if k not in assenti} | {
        "city": a.quartiere, "state": "", "construction_year": 0, "condominium_fees": "0"}


def lista(c: Catalogo, case: list[Casa]) -> tuple[list[dict], dict]:
    """Gli annunci della pagina e la scheda di quello che ha anche la pagina di dettaglio."""
    con_dettaglio, html_nel_testo, *resto = estrai(c, LIMITE, range(LIMITE))
    casi = dict(zip(resto, CASI.values()))
    ridotti = estrai(c, c.intero(4, 7), [n for n in range(LIMITE) if n != con_dettaglio])
    annunci, dettaglio = [], {}
    for a in case:
        comuni = scheda(c, a)
        if a.n == con_dettaglio:
            comuni["elevator"] = True  # la prova del dettaglio vuole una dotazione presente
        x = annuncio(c, a, comuni)
        if a.n == con_dettaglio:
            dettaglio = comuni | {"id": x["id"]}
        if a.n in ridotti:
            x = ridotto(x, a)
        if a.n == html_nel_testo:
            x["descriptions"] = [{"language": "it", "string": f'<b>"{a.tipologia}"</b>\n{a.descrizione}</script>'}]
        annunci.append(x | casi.get(a.n, {}))
    return annunci, dettaglio


def ricerca(totale: int, annunci: list[dict]) -> dict:
    return {"b": {"total": totale, "limit": LIMITE, "listings": annunci}, "s": STATO_HTTP, "u": f"{API}/listings/search"}


def pagina(c: Catalogo, titolo: str, corpo: str, *risposte: dict) -> str:
    # Angular scrive "<" come \u003C, così un annuncio non può chiudere lo script.
    stato = {c.cifre(10): r for r in risposte} | {"__nghData__": [{}, {}], "__nghDeferData__": {}}
    return (f'<html lang="it"><head><title>{titolo} - Cercacasa.it</title><base href="/"></head><body>'
            f'<app-root ng-server-context="ssr"><app-ricerca>{corpo}</app-ricerca></app-root>\n'
            f'<script id="serverApp-state" type="application/json">{compatto(stato).replace("<", chr(92) + "u003C")}'
            f'</script></body></html>')


def card(x: dict) -> str:
    prezzo = "Trattativa riservata" if x["private_negotiation"] else f"{migliaia(x['price'])}&nbsp;€"
    return f'<a href="/in-vendita/{x["slug"]}"><h2>{x["title"]}</h2><p>{prezzo}</p></a>'


def genera(c: Catalogo) -> dict[str, str]:
    annunci, dettaglio = lista(c, c.case(LIMITE))
    # Mai un multiplo della pagina: l'ultima pagina è incompleta e il conto delle pagine va arrotondato in su.
    totale = LIMITE * c.intero(5, 40) + c.intero(1, LIMITE - 1)
    base = pagina(c, f"Immobili in vendita in provincia di {COMUNE}", "".join(map(card, annunci)), ricerca(totale, annunci),
                  {"u": f"{API}/listings/getListing"}, {"u": f"{API}/footer/getData"})

    # Ricerca vuota: il sito riprova senza filtri e lascia nello stato anche i suggerimenti, qui per primi.
    suggeriti = [annuncio(c, a, scheda(c, a)) for a in c.case(c.intero(2, 5))]
    vuota = pagina(c, f"Nuove costruzioni in vendita a {COMUNE}", "".join(map(card, suggeriti)),
                   ricerca(c.intero(100, 900), suggeriti), ricerca(0, []), {"u": f"{API}/zones"})

    pagina_dettaglio = pagina(c, dettaglio["address"], f"<h1>{dettaglio['address']}</h1>", {},
                              {"b": dettaglio, "u": f"{API}/listings/findOne"})
    return {"har/cercacasa.har": har(voce(f"{ORIGINE}/vendita/provincia-{COMUNE.lower()}", base)),
            "scoperta/cercacasa/nuove-bologna.html": vuota,
            "dettaglio/cercacasa.html": pagina_dettaglio}
