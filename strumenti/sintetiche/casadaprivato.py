"""Le pagine di casadaprivato.it usate dai test: la lista dei risultati (quindici a pagina) e la pagina dell'annuncio."""
from __future__ import annotations

from dataclasses import replace

from .catalogo import COMUNE, PROVINCIA, VICINI, Casa, Catalogo, compatto, har, migliaia, voce

# Costanti del portale, uguali in ogni risposta: non dipendono dagli annunci.
ORIGINE = "https://www.casadaprivato.it"
PER_PAGINA = 15       # annunci per pagina, fissi
TANTI = "5+"          # oltre i cinque locali la lista non dice quanti
ORDINAMENTI = {"": "Più rilevante", "data-desc": "Più recente", "data": "Meno recente", "prezzo-desc": "Più costoso",
               "prezzo": "Meno costoso", "piace-desc": "Piace di più", "piace": "Piace di meno"}
CONTRATTI = {"2": "Affitto", "1": "Vendita"}  # codici del form
PIANI = ("Piano terra", "Primo piano", "Secondo piano", "Terzo piano", "Quarto piano", "Quinto piano", "Sesto piano",
         "Settimo piano", "Ottavo piano", "Nono piano")
# Valori enumerati dal portale: ogni annuncio ne prende alcuni a caso, nell'ordine in cui la pagina li scrive.
STATI = ("Nuovo/In costruzione", "Ristrutturato", "Da ristrutturare", "Buono stato", "Ottimo stato", "Abitabile")
ARREDI = ("Arredato", "Semi-arredato")
CLIMA, ASCENSORE, PIU_LIVELLI = "Climatizzazione", "Ascensore", "Piano su più livelli"
SPAZI = ("Balcone", "Terrazzo", "Box", "Giardino")
APPARTAMENTI, CASE, VILLE, NEGOZI, TERRENI = ("appartamenti", "case-indipendenti", "ville-singole-e-a-schiera",
                                              "immobili-attivita-commerciali", "terreni")
EDIFICI = ((CASE, "Casa indipendente"), (NEGOZI, "Negozio"), (VILLE, "Villa"), (VILLE, "Villetta a schiera"),
           (APPARTAMENTI, ""), (APPARTAMENTI, ""))  # senza nome: lo dà il numero di locali
SUOLI = ((TERRENI, "Terreno Agricolo"), (TERRENI, "Terreno Edificabile Residenziale"))
CITTA = COMUNE.lower()
LUOGO = f"{CITTA}-{CITTA}"
BILINGUE = "San Candido - Innichen"  # un comune con il nome doppio, lontano dalla città cercata

PUBBLICITA = '<div class="ad-box center"><div class="desktop-InContent"></div></div>\n'


def _estrai(c: Catalogo, quanti: int, tra) -> list[int]:
    """Posizioni diverse tra loro, a caso."""
    posti = list(tra)
    return [posti.pop(c.intero(0, len(posti) - 1)) for _ in range(quanti)]


def _locali(casa: Casa) -> str:
    return TANTI if casa.locali > 5 else str(casa.locali)


def _nome(casa: Casa, nome: str) -> str:
    return nome or {2: "Bilocale", 3: "Trilocale", 4: "Quadrilocale"}.get(casa.locali, "Appartamento")


def _etichette(casa: Casa, *obbligate: str) -> tuple[str, ...]:
    """Zero o più etichette, una per gruppo; quelle obbligate ci sono sempre."""
    c = casa.sorte
    if not obbligate and c.intero(0, 1):
        return ()
    scelte = []
    for gruppo in (STATI, ARREDI, (CLIMA,), (ASCENSORE,), (PIANI[casa.piano], PIU_LIVELLI), SPAZI):
        forzata = [x for x in gruppo if x in obbligate]
        valore, presente = c.scelta(gruppo), c.intero(0, 1)
        scelte += forzata or [valore] * presente
    return tuple(scelte)


def _testa(titolo: str, percorso: str, briciole: list[tuple[str, str]]) -> str:
    voci = [("Home", "/"), *briciole]
    dati = compatto({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": n, "name": nome, "item": ORIGINE + p} for n, (nome, p) in enumerate(voci, 1)]})
    elenco = "".join(f'<li><a href="{ORIGINE}{p}">{nome}</a></li>' for nome, p in voci)
    return f"""<!DOCTYPE html>
<html lang="it">
<head><link rel="canonical" href="{ORIGINE}{percorso}" /><title>
{titolo}
</title>
</head>
<body>
<div id="wrapper">
<header id="header">
<ul id="top-buttons"><li><a href="{ORIGINE}/account/login"> Accedi</a></li></ul>
</header>
<ul class="breadcrumb ellipsis-content">{elenco}</ul>
<script type="application/ld+json">{dati}</script>
"""


PIEDE = f"""<footer id="footer">
<ul class="footer-links-menu"><li><a href="{ORIGINE}/info/contatti">Contatti</a></li></ul>
</footer>
</div>
</body>
</html>
"""


def _item(casa: Casa, tipo: str, segmento: str, luogo: str, prezzo: bool = True, locali: str = "", bagni: bool = False,
          tag: tuple[str, ...] = (), foto: bool = True, testo: bool = True) -> str:
    """Un annuncio della lista. luogo è quello che segue "a" nel titolo: comune, frazione e indirizzo, se ci sono."""
    s = casa.sorte
    id_ = s.cifre(6)
    percorso = f"/{segmento}/annuncio-{s.parola()}-{casa.civico}-{id_}"
    immagine = f"https://static.casadaprivato.it/images/properties/mediumthumbs/{id_}/{s.esadecimale(16)}.jpg" if foto else ""
    cifra = f"&euro; {migliaia(casa.prezzo)}" if prezzo else "<small>Trattativa Riservata</small>"
    dotazioni = ((f'<li><i class="icon-rooms"></i>{locali} locali</li>' if locali else "")
                 + f'<li><i class="icon-area"></i>{casa.mq} mq</li>'
                 + (f'<li><i class="icon-bathrooms"></i>{casa.bagni} {"bagno" if casa.bagni == 1 else "bagni"}</li>'
                    if bagni else ""))
    descrizione = f"<p>{casa.descrizione}</p>\n" if testo else ""
    return f"""<div class="item col-md-12">
<div class="image">
<a href="{percorso}">
<span class="btn btn-default"><i class="fa fa-file-o"></i></span>
</a>
<img class="lazyload" src="/images/no-photo.svg" data-src="{immagine}" alt="{f"{tipo} in vendita a {luogo}" if foto else ""}" />
</div>
<div class="price"><span>{cifra}</span></div>
<div class="info">
<h3>
<a href="{percorso}">{tipo} da Privato a {luogo}</a>
</h3>
<small class="subtitle">Annuncio {casa.riferimento}</small>
{descrizione}<ul class="amenities">{dotazioni}</ul>
<div class="clearfix">
<div class="tags">{" • ".join(tag)}</div>
<div data-target-id="{id_}" data-toggle="tooltip" title="Aggiungi ai preferiti"></div>
</div>
</div>
</div>
"""


def _lista(titolo: str, segmento: str, conteggio: str, corpo: str, avviso: str = "", paginazione: str = "") -> str:
    percorso = f"/annunci-vendita/{segmento}/{LUOGO}"
    briciole = [(f"Provincia di {PROVINCIA}", f"/annunci-vendita/{segmento}/{CITTA}-provincia"), (COMUNE, percorso)]
    ordini = "".join(f'<option value="{k}">{v}</option>' for k, v in ORDINAMENTI.items())
    contratti = "".join(f"<option value='{k}'>{v}</option>" for k, v in CONTRATTI.items())
    return (_testa(f"{titolo} in vendita da Privati a {COMUNE} - CasaDaPrivato.it", percorso, briciole)
            + f"""<h1 class="page-title">{titolo} in vendita da Privati a {COMUNE}</h1>
<div class="main listing-properties col-md-8">
<div class="total-properties clearfix">
<h2>{conteggio}</h2>
</div>
<select id="sort_by" name="sort_by" style="display:none">{ordini}</select>
{avviso}<div id="property-listing" class="list-style clearfix">
<div class="row">
{corpo}</div>
</div>
{paginazione}<section id="ricerche-section"><h3>Altri immobili in vendita da Privati a {COMUNE}</h3>
<ul><li><a href="{ORIGINE}/annunci-vendita/immobili/{LUOGO}"><span>Immobili</span> in vendita da privati a {COMUNE}</a></li></ul></section>
</div>
<form id="frmRicerca">
<select id="cmbContratto" name="cmbContratto">{contratti}</select>
<select id="cmbTipologia" name="cmbTipologia"></select>
</form>
""" + PIEDE)


def _simili(nome: str, item: str) -> str:
    return f'<h2 class="similar-properties section-title">{nome} simili nelle vicinanze di {COMUNE}</h2>\n{item}'


def _prima_pagina(c: Catalogo) -> str:
    """Quindici annunci con tutte le forme che la lista può avere: senza frazione, senza foto, senza prezzo, terreni.

    Tipologia, luogo, foto, prezzo e dotazioni si estraggono ognuno per conto suo: un caso limite non ne porta altri."""
    case = c.case(PER_PAGINA, locali=(2, 8))
    suoli = _estrai(c, c.intero(1, 3), range(PER_PAGINA))
    edifici = [n for n in range(PER_PAGINA) if n not in suoli]
    solo_comune, solo_frazione, senza_civico = _estrai(c, 3, range(PER_PAGINA))
    completo, un_bagno, tanti, con_ascensore, su_livelli, in_costruzione = _estrai(c, 6, edifici)
    (riservato,), senza_foto = _estrai(c, 1, edifici), _estrai(c, c.intero(2, 3), range(PER_PAGINA))
    case[tanti] = replace(case[tanti], locali=c.intero(6, 9))
    case[un_bagno] = replace(case[un_bagno], bagni=1)
    obbligate = {completo: (PIANI[case[completo].piano], c.scelta(ARREDI)), con_ascensore: (ASCENSORE, c.scelta(SPAZI)),
                 su_livelli: (PIU_LIVELLI,), in_costruzione: (STATI[0],)}

    def scrivi(casa: Casa) -> str:
        n, frazione = casa.n, f"{COMUNE}, Frazione {casa.quartiere}"
        luogo = {solo_comune: COMUNE, solo_frazione: frazione, senza_civico: f"{frazione}, {casa.via} sn"}.get(
            n, f"{frazione}, {casa.via} {casa.civico}")
        base = {"prezzo": n != riservato, "foto": n not in senza_foto}
        if n in suoli:
            segmento, nome = c.scelta(SUOLI)
            return _item(casa, nome, segmento, luogo, **base)
        segmento, nome = c.scelta(EDIFICI)
        return _item(casa, _nome(casa, nome), segmento, luogo, locali=_locali(casa),
                     bagni=n in (completo, un_bagno) or c.intero(0, 1) == 1, tag=_etichette(casa, *obbligate.get(n, ())), **base)

    corpo = "".join(scrivi(casa) + (PUBBLICITA if c.intero(0, 2) == 0 else "") for casa in case)
    # Più annunci di quanti ne stanno in una pagina e non più di due pagine, come dice la paginazione.
    totale, seguente = c.intero(PER_PAGINA + 1, 2 * PER_PAGINA - 1), f"{ORIGINE}/annunci-vendita/immobili/{LUOGO}/pagina-2"
    paginazione = (f'<div class="pagination"><ul><li class="active">1</li><li><a href="{seguente}">2</a></li>'
                   f'<li class="next"><a href="{seguente}"><i class="fa fa-chevron-right"></i></a></li></ul></div>\n')
    return _lista("Case", "immobili", f"<strong>{totale}</strong> annunci di case", corpo, paginazione=paginazione)


def _altrove(c: Catalogo, casa: Casa, comune: str) -> str:
    """Il luogo di un annuncio simile: la frazione è inventata, la via non c'è sempre."""
    return f"{comune}, Frazione {c.parola().capitalize()}" + (f", {casa.via} {casa.civico}" if c.intero(0, 1) else "")


def _rustici(c: Catalogo) -> str:
    """Nessun risultato: niente totale e qualche annuncio simile di un altro comune."""
    case, vicino = c.case(c.intero(2, 4), locali=(2, 8)), c.scelta(VICINI)
    avviso = (f'<div class="esito-avviso" role="status">Non ci sono rustici e casali in vendita a {COMUNE}, ma ce ne sono '
              f"{len(case)} a {vicino} ({c.intero(5, 38)} km da {COMUNE}).</div>\n")
    simili = "".join(_item(x, "Rustico/Casale", "rustici-casali", _altrove(c, x, vicino), locali=_locali(x), testo=False)
                     for x in case)
    return _lista("Rustici e Casali", "rustici-casali", "Annunci di rustici e casali", _simili("Rustici/Casali", simili), avviso)


def _terreni(c: Catalogo) -> str:
    """Pochi risultati, poi un annuncio simile di un altro comune, che non fa parte della ricerca."""
    *trovati, altro = c.case(c.intero(4, 6), mq=(1_100, 9_800))
    (senza_via,) = _estrai(c, 1, range(len(trovati)))
    righe = [_item(x, c.scelta(SUOLI)[1], TERRENI, f"{COMUNE}, Frazione {x.quartiere}"
                   + ("" if x.n == senza_via else f", {x.via} {x.civico}")) for x in trovati]
    simile = _item(altro, c.scelta(SUOLI)[1], TERRENI, _altrove(c, altro, BILINGUE), testo=False)
    return _lista("Terreni", "terreni", f"<strong>{len(trovati)}</strong> annunci di terreni",
                  "".join(righe) + PUBBLICITA + _simili("Terreni", simile))


def _dettaglio(c: Catalogo) -> str:
    casa, comune = c.casa(0, locali=(2, 8)), c.scelta(VICINI)
    (segmento, nome), id_ = c.scelta(EDIFICI), c.cifre(6)
    nome, locali = _nome(casa, nome), "Più di 5" if casa.locali > 5 else str(casa.locali)
    luogo = f"{CITTA}-{comune.lower().replace(' ', '-')}"
    percorso, titolo = f"/{segmento}/annuncio-{c.parola()}-{id_}", f"{nome} in vendita a {comune}, {casa.via}"
    foto = f"https://static.casadaprivato.it/images/properties/mediumthumbs/{id_}/{c.esadecimale(16)}.jpg"
    altra = c.casa(1, locali=(2, 8))
    simile = _item(altra, nome, segmento, _altrove(c, altra, c.scelta(VICINI)), locali=_locali(altra), testo=False)

    def riquadro(nome: str, voci: list[tuple[str, str]]) -> str:
        righe = "".join(f'<dt class="col-sm-12 col-md-5">{e}</dt>\n<dd class="col-sm-12 col-md-7">{v}</dd>\n' for e, v in voci)
        return f'<div class="section-data">\n<h2 class="desc-section">{nome}</h2>\n<dl class="row">\n{righe}</dl>\n</div>\n'

    dati = riquadro("DATI PRINCIPALI", [("Riferimento", id_), ("Contratto", "Vendita"), ("Tipologia", nome),
                                        ("Superficie", f"{casa.mq} mq"), ("Locali", locali)])
    costi = riquadro("COSTI", [("Prezzo", f"&euro; {migliaia(casa.prezzo)},00")])
    return (_testa(f"{nome} in vendita da Privato a {comune}, {casa.via} - Rif.{id_}", percorso,
                   [(f"Annunci a {comune}", f"/annunci-vendita/{segmento}/{luogo}"), (titolo, percorso)])
            + f"""<div class="main property-detail col-md-8">
<h1>
{titolo}
</h1>
<span>{casa.via} • {comune} ({PROVINCIA})</span>
<div class="price"><i class="fa fa-home"></i>Privato Vende
<span>&euro; {migliaia(casa.prezzo)}</span>
</div>
<img src="{foto}" alt="{titolo}" />
<ul class="amenities"><li><i class="icon-rooms"></i>{locali} locali</li><li><i class="icon-area"></i>{casa.mq} mq</li></ul>
<div>
<strong>Scopri la rata</strong>
<span>Chiedi il mutuo per questo immobile.</span>
</div>
<div>
<h2 class="desc-section">{nome} in Vendita da Privato a {comune}</h2>
<strong>{casa.titolo}</strong>
<div class="text-justify ">
{casa.descrizione}</div>
</div>
{dati}{costi}<div id="property_location" class="map" data-position-latitude="{casa.lat}" data-position-longitude="{casa.lon}"></div>
<form method="post" id="contatta">
<strong>Contatta l'inserzionista</strong>
<input type="text" id="txtNome" name="txtNome" placeholder="Il tuo nome" value="" />
<textarea id="txtMessaggio" name="txtMessaggio" placeholder="Il tuo messaggio..."></textarea>
<input name="hdImmobile" type="hidden" value="{id_}" />
</form>
<section id="similar-properties-section">
<h2 class="desc-section">Annunci simili</h2>
{simile}</section>
</div>
""" + PIEDE)


def _dal_browser(pagina: str) -> str:
    """Nell'HAR c'è la pagina riscritta dal browser: il segno dell'euro al posto dell'entità, i tag senza barra."""
    return pagina.replace("&euro;", "€").replace(" />", ">")


def genera(c: Catalogo) -> dict[str, str]:
    return {
        "har/casadaprivato.har": har(voce(f"{ORIGINE}/annunci-vendita/immobili/{LUOGO}", _dal_browser(_prima_pagina(c)))),
        f"scoperta/casadaprivato/rustici-{CITTA}.html": _rustici(c),
        f"scoperta/casadaprivato/terreni-{CITTA}.html": _terreni(c),
        "dettaglio/casadaprivato.html": _dettaglio(c),
    }
