"""Risposte sintetiche di idealista.it: due pagine di una ricerca con il datalayer, e una pagina con data-price.

L'HTML tiene ciò che il client attraversa o deve scartare: spazi pubblicitari e moduli che sono <article> senza
data-element-id, il prezzo al m², il prezzo prima del ribasso, l'immagine segnaposto della mappa e il logo dell'agenzia.
"""
from __future__ import annotations

import html
from dataclasses import replace

from .catalogo import COMUNE, Casa, Catalogo, compatto, har, migliaia, voce

SITO = "https://www.idealista.it"

# Costanti che non dipendono dal catalogo.
PER_PAGINA = 30  # dimensione di pagina fissa del portale
PREZZO_MASSIMO = 300_000  # il filtro della ricerca di prova, lo stesso che chiede il test
PREZZO_MASSIMO_FILTRI = 250_000  # la soglia della pagina con più filtri, la stessa che controlla il test
PAGINE_NEI_LINK = 6  # quante pagine elenca la barra in fondo
MISURA_FOTO = "480_360_mq"  # cartella del formato nell'indirizzo delle foto
STATO_OK = 200
ETICHETTE = ("Vista mare", "Ristrutturato", "Nuda proprietà", "Luminoso", "Affittata", "In esclusiva")  # valori del portale
# I casi limite di ogni pagina, un annuncio per voce: quale annuncio lo decide il catalogo.
PRIMA = ("frase", "senza civico", "ribasso", "ribasso", "monolocale", "terra", "senza numero", "asta", "senza piano",
         "ristrutturato")
SECONDA = ("senza agenzia", "senza agenzia", "senza via", "rialzato", "asta")
FILTRATA = ("box incluso", "box a parte", "ribasso", "ribasso", "ribasso", "senza piano")


def estratti(c: Catalogo, valori, quanti: int) -> list:
    """Tanti valori diversi, in ordine sparso: servono a decidere quale annuncio porta un caso limite."""
    resto = list(valori)
    return [resto.pop(c.intero(0, len(resto) - 1)) for _ in range(quanti)]


def pubblicita(c: Catalogo) -> str:
    return (f'<article class="adv" aria-label="Spazio pubblicitario">\n<div id="spazio_{c.cifre(5)}" class="idealista-adv">'
            f'<p class="adv_txt"><span>Pubblicità</span></p></div>\n</article>\n')


def salva_ricerca() -> str:
    return ('<article class="save-search-card-module" aria-labelledby="save-search-card-title">\n'
            '<h3 id="save-search-card-title">Salva la ricerca</h3>\n<button type="button">Salva ricerca</button>\n</article>\n')


def titolo_di(casa: Casa, via: str | None) -> str:
    """La forma del portale: nessuno spazio tra la via e il civico."""
    nome = casa.titolo.split(" in ")[0]
    if via is None:
        return f"{nome} a {casa.quartiere}, {casa.comune}"
    return f"{nome} in {via}, {casa.quartiere}, {casa.comune}"


def articolo(c: Catalogo, casa: Casa, *, via: str | None = "", dettagli: list[str] | None = None, piano: str | None = None,
             frase: str = "", ribasso: bool = False, asta: bool = False, agenzia: str | None = "", etichetta: str = "",
             data_price: bool = False, locali: int = 0) -> str:
    casa = replace(casa, locali=locali or casa.locali)
    id_, foto, cartella = c.cifre(8), c.cifre(9), c.esadecimale(6)
    percorso = f"{SITO.replace('www', 'img4')}/blur/{MISURA_FOTO}/0/id.pro.it.image.master"
    percorso += f"/{cartella[:2]}/{cartella[2:4]}/{cartella[4:]}/{foto}"
    titolo = html.escape(titolo_di(casa, f"{casa.via},{casa.civico}" if via == "" else via), quote=False)
    prezzo = migliaia(casa.prezzo)
    righe = [f'<article class="item   item_contains_branding item-multimedia-container " data-element-id="{id_}" '
             f'data-is-invoice-ad="false">',
             '<picture class="item-multimedia ">', '<div class="item-multimedia-pictures__counter">',
             f'<span>1/</span><span>{casa.foto}</span>', '</div>',
             f'<picture><source srcset="{percorso}.webp" type="image/webp">',
             f'<img src="{percorso}.jpg" alt="Prima foto dell\'immobile"></picture>',
             '<img src="https://st1.idealista.it/static/common/img/static-map-placeholder.png" alt="mappa">', '</picture>',
             f'<div class="item-info-container {"item-info-container--auction" if asta else ""}">']
    if agenzia is not None:
        nome = html.escape(agenzia or casa.agenzia.nome)
        # La pagina con data-price scrive l'indirizzo dell'agenzia tra apici semplici.
        q = "'" if data_price else '"'
        righe += ['<picture class="logo-branding">', f'<a href={q}/pro/{casa.agenzia.slug}/{q} title="{nome}">',
                  f'<img src="https://st3.idealista.it/{cartella[4:]}/{cartella[:2]}/{casa.agenzia.slug}.gif" alt="{nome}">',
                  '</a>', '</picture>']
    righe += [f'<a href="/immobile/{id_}/" role="heading" aria-level="2" class="item-link " title="{titolo}">', titolo, '</a>',
              '<div class="price-row">']
    if asta:
        righe.append('<span class="item-price-from">Da</span>')
    attributo = f' data-price="{prezzo} €"' if data_price else ""
    righe.append(f'<span class="item-price h2-simulated"{attributo}>{prezzo}<span class="txt-big">€</span></span>')
    if ribasso:
        calo = max(1, round((casa.prezzo_prima - casa.prezzo) / casa.prezzo_prima * 100))
        righe += ['<span class="pricedown">', '<span class="pricedown_price">', f'{migliaia(casa.prezzo_prima)} €', '</span>',
                  f'<span class="pricedown_icon icon-pricedown">{calo}%</span>', '</span>']
    else:
        righe.append(f'<span class="item-price-by-area">{migliaia(casa.prezzo // casa.mq)} €/m²</span>')
    if piano is None:
        piano = f"{casa.piano}º piano {'con' if casa.ascensore else 'senza'} ascensore"
    voci = [*(dettagli or []), "1 locale" if casa.locali == 1 else f"{casa.locali} locali", f"{casa.mq} m²", piano]
    righe += ['</div>', '<div class="item-detail-char ">', *(f'<span class="item-detail">{v}</span>' for v in voci), '</div>',
              '<div class="item-description description">']
    if frase:
        righe.append(f'<p class="highlight-phrase" title="{frase}">\n{frase}\n</p>')
    righe += [f'<p class="ellipsis">{html.escape(casa.descrizione, quote=False)}</p></div>']
    if asta:
        righe += ['<div class="listing-tags-container">',
                  f'<span class="listing-tags listing-tags-asta">Asta {casa.aggiornato:%d/%m/%y}</span>', '</div>']
    elif etichetta:
        righe += ['<div class="listing-tags-container">', f'<span class="listing-tags ">{etichetta}</span>', '</div>']
    righe += ['<button type="button" class="icon-phone" aria-label="contact phone"><span>Vedi il telefono</span></button>',
              '</div>', '</article>\n']
    return "\n".join(righe)


def barra(percorso: str, numero: int, pagine: int) -> str:
    def indirizzo(n: int) -> str:
        return percorso if n == 1 else f"{percorso}lista-{n}.htm"
    voci = [f'<li class="selected"><span>{n}</span></li>' if n == numero
            else f'<li><a rel="nofollow" class="" href="{indirizzo(n)}">{n}</a></li>'
            for n in range(1, min(pagine, PAGINE_NEI_LINK) + 1)]
    avanti = f'<li class="next"><a rel="nofollow" href="{indirizzo(numero + 1)}"><span>Avanti</span></a></li>'
    return f'<div class="pagination">\n<ul>\n{"".join(voci)}{avanti}\n</ul>\n</div>'


def pagina(c: Catalogo, percorso: str, titolo: str, totale: int, numero: int, articoli: list[str]) -> str:
    # tra gli annunci ci sono altri <article>: due pubblicità e il modulo per salvare la ricerca
    salva, *spazi = estratti(c, range(1, len(articoli)), 3)
    corpo = "".join((pubblicita(c) if i in spazi else salva_ricerca() if i == salva else "") + a for i, a in enumerate(articoli))
    slug = COMUNE.lower()
    return f"""<!DOCTYPE html>
<html lang="it" env="it" username="" class="">
<head>
<title>{titolo} - idealista</title>
<link rel="canonical" href="{SITO}{percorso}"/>
</head>
<body class=" " id="">
<nav class="breadcrumb-list" aria-label="Navigazione per località">
<span class="breadcrumb-info">{migliaia(totale)} con i tuoi criteri di
<a href="/vendita-case/{slug}-{slug}/">{migliaia(totale + c.intero(100, 900))} in {COMUNE}</a></span>
</nav>
<h1 id="h1-container">
<span id="h1-container__text">{migliaia(totale)} {titolo[0].lower()}{titolo[1:]}</span>
</h1>
<main class="listing-items" id="main-content">
<section class="items-container items-list">
{corpo}<p class="items-average-price">Prezzo medio in questa zona {migliaia(c.intero(1_000, 6_000))} eur/m²</p>
{barra(percorso, numero, -(-totale // PER_PAGINA))}
</section>
</main>
</body>
</html>
"""


def annunci(c: Catalogo, casi: tuple, data_price: bool = False, **limiti) -> list[str]:
    """Una pagina di articoli: i casi limite su annunci estratti, gli altri con o senza etichetta."""
    dove = dict(zip(estratti(c, range(PER_PAGINA), len(casi)), casi))
    return [articolo(c, casa if not data_price else replace(casa, ascensore=True), data_price=data_price,
                     **opzioni(c, casa, dove.get(casa.n, ""), data_price)) for casa in c.case(PER_PAGINA, **limiti)]


def opzioni(c: Catalogo, casa: Casa, caso: str, con_ascensore: bool) -> dict:
    """Che cosa cambia nell'articolo di quel caso limite."""
    ascensore = f"{c.scelta(('con', 'senza')) if not con_ascensore else 'con'} ascensore"
    if caso == "frase":
        return {"frase": "Frase inventata in evidenza", "agenzia": f"{casa.agenzia.nome} & {c.parola().capitalize()}"}
    if caso == "box a parte":
        return {"dettagli": [f"Box <span>a parte.</span> {migliaia(c.intero(10_000, 40_000))} € "]}
    casi = {"senza civico": {"via": casa.via}, "senza numero": {"via": f"{casa.via} s.n.c"}, "senza via": {"via": None},
            "ribasso": {"ribasso": True}, "asta": {"asta": True}, "senza agenzia": {"agenzia": None},
            "terra": {"piano": f"Piano terra {ascensore}"}, "rialzato": {"piano": f"Piano rialzato {ascensore}"},
            "senza piano": {"piano": " con ascensore" if con_ascensore else " senza ascensore"}, "monolocale": {"locali": 1},
            "box incluso": {"dettagli": ["Box incluso "]}, "ristrutturato": {"etichetta": "Ristrutturato"}}
    return casi.get(caso) or {"etichetta": c.scelta(ETICHETTE) if c.intero(1, 4) == 1 else ""}


def id_di(articoli: list[str]) -> list[str]:
    return [a.split('data-element-id="', 1)[1].split('"', 1)[0] for a in articoli]


def genera(c: Catalogo) -> dict[str, str]:
    slug = COMUNE.lower()
    ricerca = f"/vendita-case/{slug}-{slug}/con-prezzo_{PREZZO_MASSIMO}/"
    titolo = f"Case fino a {migliaia(PREZZO_MASSIMO)} euro in vendita a {COMUNE}"
    totale = c.intero(1_001, 1_950)  # con il punto delle migliaia
    limiti = {"prezzo": (65_000, PREZZO_MASSIMO - 2_000), "locali": (2, 6)}
    uno = annunci(c, PRIMA, **limiti)
    due = annunci(c, SECONDA, **limiti)
    filtri = f"/vendita-case/{slug}-{slug}/con-prezzo_{PREZZO_MASSIMO_FILTRI},trilocali-3,ascensori,aste_no/"
    tre = annunci(c, FILTRATA, data_price=True, prezzo=(65_000, PREZZO_MASSIMO_FILTRI), locali=(3, 3))
    return {
        "har/idealista.har": har(
            voce(SITO + ricerca, pagina(c, ricerca, titolo, totale, 1, uno), STATO_OK),
            voce(f"{SITO}/menu-api/ensure-session", "", STATO_OK),
            voce(f"{SITO}//listing/datalayer", compatto({"resultsAdId": id_di(uno)}), STATO_OK, "application/json"),
            voce(f"{SITO}{ricerca}lista-2.htm", pagina(c, ricerca, titolo, totale, 2, due), STATO_OK)),
        "idealista-filtri.html": pagina(c, filtri, f"Case a {COMUNE}", c.intero(PER_PAGINA + 1, PER_PAGINA * 2), 1, tre),
    }
