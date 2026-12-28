"""Le pagine di tuttocasa.it usate dai test: la lista dei risultati (dieci schede a pagina) e la pagina dell'annuncio."""
from __future__ import annotations

from dataclasses import replace

from .catalogo import COMUNE, FINE, FRASI, PROVINCIA, QUARTIERI, SIGLA, VICINI, Casa, Catalogo, har, migliaia, voce

# Costanti del portale, uguali in ogni risposta: non dipendono dagli annunci.
PER_PAGINA = 10       # schede per pagina, fisse
LUNGHEZZA_TESTO = 90  # la lista taglia la descrizione e aggiunge "..."
FONTE = 6             # da dove arriva l'annuncio: codice enumerato
CONTRATTI = {"1": "Vendita", "2": "Affitto", "3": "Affitto vacanze"}
# Una parte della <select name="tipologia">: gruppo -> codice -> etichetta. I codici sono gli stessi del client.
TIPOLOGIE = {
    "Residenziali": {"1": "Appartamento", "3": "Attico", "6": "Casa indipendente", "12": "Villa",
                     "22": "Garage/box/posto auto"},
    "Uffici-Fondi commerciali": {"29": "Ufficio", "36": "Negozio"},
    "Attivita'": {"46": "Bar"},
    "Terreni": {"50": "Terreno edificabile"},
}
FILTRI_VUOTI = "&tipologia=no&prezzoda=no&prezzoa=no&mqda=no&mqa=no&vanida=no&vania=no&agenzia=no&privati=no"
IN_CITTA = f"{COMUNE} ({SIGLA})"
SENZA_VANI = ("Garage/box/posto auto", "Terreno edificabile")
CON_VANI = tuple(v for voci in TIPOLOGIE.values() for v in voci.values() if v not in SENZA_VANI)
CLASSI = ("Esente", "In attesa di certificazione", *"ABCDEFG")
BILINGUE = "San Felice del Molise-Štifilić (CB)"  # il nome doppio, con il trattino e una lettera non latina


def _testa(titolo: str) -> str:
    return f"""<!doctype html>
<html lang="it">
    <head>
        <title>TuttoCasa | {titolo}</title>
    </head>
    <body>
        <header>
            <a href="/" class="logo" title="TuttoCasa"><img src="/assets/images/logo.png" alt="TuttoCasa" title="TuttoCasa"></a>
            <ul>
                <li><a href="/" title="Home">Home</a></li>
                <li ><a href="/agenzie" title="Agenzie">Agenzie</a></li>
            </ul>
        </header>
"""


PIEDE = """        <footer>
            <p class="text-center"><strong>Tuttocasa.it</strong></p>
        </footer>
        <script src="/assets/js/scripts.js"></script>
        <script src="/assets/js/custom.js"></script>
    </body>
</html>
"""


def _modulo(chiave: str) -> str:
    contratti = "".join(f'<option value="{k}" >{v}</option>' for k, v in CONTRATTI.items())
    tipologie = "".join(
        f'<optgroup label="{gruppo}">' + "".join(f'<option label="{v}" value="{k}" >{v}</option>' for k, v in voci.items())
        + "</optgroup>" for gruppo, voci in TIPOLOGIE.items())
    numeri = "".join(f'\n        <input type="number"  name="{nome}" placeholder="{testo}" title="{testo}">'
                     for nome, testo in (("prezzoda", "Prezzo da"), ("prezzoa", "Prezzo a"), ("mqda", "Superficie da"),
                                         ("mqa", "Superficie a"), ("vanida", "Vani da"), ("vania", "Vani a")))
    return f"""<section class="search-bar index list-search">
    <form action="/index.php" method="get">
        <input type="hidden" name="act" value="annunci"/>
        <input type="hidden" name="agenzia" value="no"/>
        <input type="text" id="location" name="key" minlength="3" pattern=".{{3,}}" value="{chiave}" placeholder="Cerca per provincia, città o zona" required="required">
        <select id="contratto" name="contratto">{contratti}</select>
        <select id="tipologia" name="tipologia">{tipologie}</select>{numeri}
        <label>Solo <strong>Annunci di Privati</strong> <input type="checkbox" name="privati" value="1" ></label>
        <button type="submit"><span><i class="fa fa-search"></i> Cerca</span></button>
    </form>
</section>
"""


def estratti(c: Catalogo, valori, quanti: int) -> list:
    """Tanti valori diversi, in ordine sparso: servono a decidere quale annuncio porta un caso limite."""
    resto = list(valori)
    return [resto.pop(c.intero(0, len(resto) - 1)) for _ in range(quanti)]


def _scheda(casa: Casa, luogo: str = IN_CITTA, contratto: str = "vendita",
            prezzo: bool = True, vani: bool = True, privato: bool = False, foto: str = "") -> str:
    """Una scheda della lista. Gli annunci dei privati non hanno il link all'agenzia; box e terreni non hanno i vani."""
    s = casa.sorte
    id_, tipologia = s.cifre(7), s.scelta(CON_VANI if vani else SENZA_VANI)
    titolo = f"{tipologia} in {contratto} a {luogo}"
    importo = casa.prezzo if contratto == "vendita" else casa.canone
    cifra = f"€ {migliaia(importo)}" if prezzo else "Tr. Riservata"
    foto = foto or f"https://foto.example.org/{s.esadecimale(12)}.jpg"
    righe = (f"<li>{casa.locali} Vani</li>\n" if vani else "") + f"<li>{casa.mq} M<sup>2</sup></li>"
    agenzia = "" if privato else f"""
                    <a href="/?act=annunci&agenzia={casa.agenzia.id}" class="font1 text-uppercase" title="{casa.agenzia.nome}">
                        <span>{casa.agenzia.nome}</span>
                    </a>"""
    giorno = f"{casa.pubblicato:%d/%m/%Y}"
    return f"""
<div class="col-md-12 col-sm-12 col-xs-12">
    <div class="property-list">
        <div class="row">
            <figure>
                <a href="/dettagli/{id_}" title="{titolo}">
                    <img src="{foto}" title="{titolo}" alt="{titolo}" class="annunci_img">
                    <span class="rent z0e">{contratto}</span>
                </a>
            </figure>
            <div class="property-list-detail">
                <div class="property-title">
                    <h5>
                        <a href="/dettagli/{id_}" title="{titolo}">{tipologia}</a>
                        <small>{luogo}</small>
                    </h5>
                    <h6><strong>{cifra}</strong></h6>
                </div>
                <p>{casa.descrizione[:LUNGHEZZA_TESTO]}...</p>
                <ul>
                    {righe}
                </ul>
                <div>{agenzia}
                    <a href="/dettagli/{id_}" class="font1 text-uppercase" title="{titolo}">
                        <span>Dettagli</span>
                    </a>
                </div>
                <a href="javascript:void(0);" data-id="{id_}"><i class="fa fa-plus"></i></a>
                <ul>
                    <li><i class="fa fa-calendar-plus-o"></i> <strong title="Inserito il {giorno}">{giorno}</strong></li>
                </ul>
            </div>
        </div>
    </div>
</div>"""


def _paginazione(ricerca: str, pagina: int, ultima: int) -> str:
    """Prima, precedente, i numeri vicini, successiva e ultima: il totale delle pagine sta solo in "Ultima"."""
    def link(testo: str, n: int, nome: str = "") -> str:
        return f'<li><a {f"""aria-label="{nome}" """ if nome else ""}href="/{ricerca}&page={n}">{testo}</a></li>'
    numeri = [f'<li class="active"><a href="javascript:void(0);">{n}</a></li>' if n == pagina else link(str(n), n)
              for n in range(max(pagina - 2, 1), min(pagina + 2, ultima) + 1)]
    voci = [link("«", 1, "Prima"), *([link("‹", pagina - 1, "Precedente")] if pagina > 1 else []), *numeri,
            link("›", pagina + 1, "Successiva"), link("»", ultima, "Ultima")]
    return '<nav aria-label="Paginazione"><ul class="pagination">\n' + "\n".join(voci) + "\n</ul></nav>"


def _lista(chiave: str, schede: list[str], totale: int = 0, contratto: str = "no", pagina: int = 1) -> str:
    if schede:
        ricerca = f"?act=annunci&key={chiave}&contratto={contratto}{FILTRI_VUOTI}"
        corpo = (f'<h3 class="text-left">{migliaia(totale)} annunci trovati</h3>' + "".join(schede) + "\n"
                 + _paginazione(ricerca, pagina, -(-totale // PER_PAGINA)))
    else:
        corpo = '<h3 class="text-left">Nessun annuncio trovato per questa ricerca</h3>'
    return (_testa("Immobili") + _modulo(chiave) + f"""<section class="text-center index">
    <h2 class="main-title">Immobili <br/> <small>"{chiave}"</small></h2>
    {corpo}
</section>
<section class="subscribe-wrapper index">
    <p>Vuoi pubblicare anche tu un annuncio?</p>
</section>
""" + PIEDE)


def _dal_browser(pagina: str) -> str:
    """Nell'HAR c'è la pagina riscritta dal browser, che negli indirizzi mette &amp; al posto di &."""
    return pagina.replace("&agenzia=", "&amp;agenzia=").replace("&", "&amp;").replace("&amp;amp;", "&amp;")


def _pagina_mista(c: Catalogo, altrove: str) -> list[str]:
    """Dieci schede con tutti i casi: un prezzo riservato, un privato, un annuncio senza vani, un altro comune, più affitti."""
    riservato, privato, senza_vani, fuori, *altri = estratti(c, range(PER_PAGINA), PER_PAGINA)
    affitti = altri[:c.intero(2, 4)]
    return [_scheda(casa, luogo=altrove if casa.n == fuori else IN_CITTA, contratto="affitto" if casa.n in affitti else "vendita",
                    prezzo=casa.n != riservato, vani=casa.n != senza_vani, privato=casa.n == privato)
            for casa in c.case(PER_PAGINA)]


def _dettaglio(c: Catalogo) -> str:
    casa = c.casa(0, comune=c.scelta((COMUNE, *VICINI)))
    id_, utente, telefono = c.cifre(7), c.cifre(4), f"000{c.cifre(7)}"
    luogo, tipologia, agenzia = f"{casa.comune} ({SIGLA})", c.scelta(CON_VANI + SENZA_VANI), casa.agenzia
    contratto, classe = c.scelta(("Vendita", "Affitto")), c.scelta(CLASSI)
    importo = casa.prezzo if contratto == "Vendita" else casa.canone
    titolo, foto = f"{tipologia} in {contratto.lower()} a {luogo}", f"https://foto.example.org/{c.esadecimale(12)}.jpg"
    giorno = f"{casa.pubblicato:%d/%m/%Y}"
    voci = "".join(f"""
<div class="col-md-6">
    <ul>
        <li>
            <div class="title">
                <p>{etichetta}</p>
            </div>
            <div class="title-content">
                <p><strong>{valore}</strong></p>
            </div>
        </li>
    </ul>
</div>""" for etichetta, valore in (
        ("Riferimento", casa.riferimento), ("Tipologia", tipologia), ("Contratto", contratto), ("Provincia", PROVINCIA),
        ("Comune", casa.comune), ("Superficie", f"{casa.mq} M<sup>2</sup>"), ("Classe energetica", classe),
        ("Data inserimento", giorno)))
    return (_testa(titolo) + f"""<section class="properties-single index">
<div class="property-title">
    <h2>{tipologia} in {contratto.lower()} <small>{luogo}</small></h2>
    <h3>€ {migliaia(importo)}</h3>
</div>
<img src="{foto}" title="{titolo}" alt="{titolo}"/>
<div class="property-detail-wrapper ">
<h4 class="property-single-detail-title">Dettagli</h4>
<div class="row">{voci}
</div>
</div>
<div class="property-description-wrapper">
    <h4 class="property-single-detail-title">Descrizione</h4>
    <p>{" ".join([*FRASI, FINE])}</p>
</div>
<div class="side-bar">
    <h6 class="text-left"><i class="fa fa-envelope"></i> Contatta agenzia</h6>
    <div class="alert" role="alert"><strong>Messaggio inviato!</strong><br/>Risposta da <strong>{agenzia.nome}</strong></div>
    <form id="richiesta_info" name="richiesta_info" method="post" action="">
        <input type="hidden" name="fonte_id" value="{FONTE}">
        <input type="hidden" name="annuncio_id" value="{id_}">
        <input type="hidden" name="user_id" value="{utente}">
        <input type="text" name="nome" placeholder="Nome" value="" required="required">
        <textarea name="messaggio" id="messaggio" placeholder="Messaggio"></textarea>
    </form>
    <div class="side-bar-agent-detail-wrapper">
        <h6 class="text-left"><i class="fa fa-info"></i> Informazioni annuncio</h6>
        <div class="side-bar-agent-detail">
            <ul>
                <li><i class="fa fa-calendar-plus-o"></i> Inserito il <strong>{giorno}</strong></li>
            </ul>
        </div>
    </div>
    <div class="side-bar-agent-detail-wrapper">
        <h6 class="text-left"><i class="fa fa-info"></i> Informazioni utente</h6>
        <div class="side-bar-agent-detail">
            <h6 class="text-center">{agenzia.nome}</h6>
            <ul>
                <li><i class="fa fa-home"></i> Agenzia</li>
                <li><i class="fa fa-map-marker"></i> {casa.via} {casa.civico}</li>
                <li><i class="fa fa-building"></i> {IN_CITTA}</li>
                <li><i class="fa fa-envelope"></i> {agenzia.slug}@example.org</li>
                <a href="javascript:void(0);" class="mostra_tel" data-fonte="{FONTE}" data-user="{utente}" data-annuncio="{id_}" data-tel="{telefono}"><span><i class="fa fa-phone"></i> Mostra telefono 1</span></a>
            </ul>
            <a href="/?act=annunci&agenzia={agenzia.id}" title="Vedi tutti gli annunci"><span>Vedi tutti gli annunci</span></a>
        </div>
    </div>
</div>
</section>
""" + PIEDE)


def genera(c: Catalogo) -> dict[str, str]:
    citta = COMUNE.lower()
    frazione = c.parola().capitalize()
    totale, altro_totale, tanti = c.intero(121, 489), c.intero(501, 899), c.intero(1_021, 6_989)
    prima = _pagina_mista(c, f"{frazione}, {BILINGUE}")
    seconda = _pagina_mista(c, f"{c.scelta(VICINI)} ({SIGLA})")
    url = f"https://tuttocasa.it/?act=annunci&key={citta}&contratto=no{FILTRI_VUOTI}"
    # Ricerca per testo: la chiave trova anche gli altri comuni della provincia. In città ne restano quattro.
    dentro = estratti(c, range(PER_PAGINA), 4)
    sparse = [IN_CITTA if n in dentro else f"{c.scelta(VICINI)} ({SIGLA})" for n in range(PER_PAGINA)]
    # Un indirizzo della foto con due parametri, scritto con &amp; come vuole l'HTML.
    foto = f"https://foto.example.org/{c.esadecimale(12)}.jpg?a={c.cifre(4)}&amp;b={c.cifre(4)}"
    con_foto = c.intero(0, PER_PAGINA - 1)
    base = [_scheda(casa, foto=foto if casa.n == con_foto else "", contratto=c.scelta(("vendita", "affitto")))
            for casa in c.case(PER_PAGINA)]
    quartiere = QUARTIERI[0].lower()
    return {
        "har/tuttocasa.har": har(voce(url, _dal_browser(_lista(citta, prima, totale))),
                                 voce(f"{url}&page=2", _dal_browser(_lista(citta, seconda, totale, pagina=2)))),
        f"scoperta/tuttocasa/{citta}-base.html": _lista(citta, base, altro_totale),
        f"scoperta/tuttocasa/key-{quartiere}.html": _lista(quartiere, []),
        "tuttocasa-diagnosi-http.txt": _lista(citta, [_scheda(casa, luogo=luogo) for casa, luogo in
                                                      zip(c.case(PER_PAGINA), sparse)], tanti, contratto="1"),
        "dettaglio/tuttocasa.html": _dettaglio(c),
    }
