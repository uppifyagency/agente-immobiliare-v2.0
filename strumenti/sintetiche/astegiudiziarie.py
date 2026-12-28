"""Risposte dell'API di astegiudiziarie (search/map e search/Data) e la scheda di un lotto, che è una pagina HTML."""
from __future__ import annotations

import datetime

from .catalogo import CAP, COMUNE, SIGLA, Casa, Catalogo, compatto, migliaia

SITO = "https://www.astegiudiziarie.it"
TRIBUNALE = COMUNE
# Codici enumerati del portale: idTipologiaVendita, idModalitaVendita e idTipologiaProcedura stanno in
# plugin/motore/filtri/astegiudiziarie.json; esito e tipologiaUfficio sono fissi per ogni lotto di un tribunale.
VENDITE = {1: "Con incanto", 3: "Senza incanto", 14: "Competitiva", 21: "Vendita diretta"}
TELEMATICHE = {2: "Sincrona telematica", 3: "Sincrona mista", 4: "Asincrona telematica"}
IN_PRESENZA = {1: "Presso il venditore", 6: "Raccolta offerte"}
MODALITA = TELEMATICHE | IN_PRESENZA
PROCEDURE = (("EI", 1), ("FALL", 2), ("CP", 3), ("LG", 40), ("LC", 45))  # sigla nel ruolo, idTipologiaProcedura
APERTA = {"ID": 0, "Descrizione": "Sconosciuto", "Sigla": "NO"}
AGGIUDICATA = {"ID": 1, "Descrizione": "Aggiudicata"}
UFFICIO_TRIBUNALE = 1
RIDUZIONE = 25  # l'offerta minima sta sotto il prezzo base al massimo di un quarto (art. 571 c.p.c.)
DOPO_LE_PUBBLICAZIONI, FINE_ANNO = 307, 364  # giorni del catalogo: le case si pubblicano entro il 300, le udienze dopo
UN_BENE = 1  # la scheda descrive un bene solo
RESIDENZIALE, COMMERCIALE, INDUSTRIALE = (1, "RESIDENZIALE"), (2, "COMMERCIALE"), (3, "INDUSTRIALE")
BENI = (("ABITAZIONE DI TIPO CIVILE", RESIDENZIALE), ("ABITAZIONE DI TIPO POPOLARE", RESIDENZIALE),
        ("ABITAZIONE DI TIPO RURALE", RESIDENZIALE), ("ABITAZIONE IN VILLINI", RESIDENZIALE), ("VILLA", RESIDENZIALE),
        ("FABBRICATO", RESIDENZIALE), ("LABORATORIO ARTIGIANO", COMMERCIALE), ("MAGAZZINO", COMMERCIALE), ("UFFICIO", COMMERCIALE),
        ("OPIFICIO INDUSTRIALE", INDUSTRIALE))
# Le voci che nella scheda possono valere "-", cioè dato assente. La certificazione manca sempre: è il caso che il test controlla.
CERTIFICAZIONE = "Certificazione energetica"
FACOLTATIVE = ("Valore di stima", "Bagni", "Vani", "Luogo presentazione offerte", "Rialzo minimo in caso di gara",
               "Dati catastali", "Deposito cauzionale", "Deposito in conto spese")
DISPONIBILITA = ("LIBERO", "OCCUPATO DAL DEBITORE", "OCCUPATO DA TERZI")


def euro(importo: float) -> str:
    """131242.5 -> '131.242,50'"""
    intero, centesimi = f"{importo:.2f}".split(".")
    return f"{migliaia(int(intero))},{centesimi}"


def indirizzo_di(c: Catalogo, casa: Casa) -> str:
    """L'indirizzo come lo dà il geocodificatore del sito, oppure scritto a mano."""
    return c.scelta((f"{casa.indirizzo}, {CAP} {casa.comune} {SIGLA}, Italia", f"{casa.via}, {CAP} {casa.comune} {SIGLA}, Italia",
                     f"{casa.via} n. {casa.civico}", f"{casa.via} {casa.civico}"))


def slug(testo: str) -> str:
    return "-".join(testo.lower().replace(",", " ").replace(".", " ").split())


def istante(d: datetime.datetime) -> str:
    return d.isoformat()


def estratti(c: Catalogo, valori, quanti: int) -> list:
    """Tanti valori diversi, in ordine sparso: servono a decidere quale annuncio porta un caso limite."""
    resto = list(valori)
    return [resto.pop(c.intero(0, len(resto) - 1)) for _ in range(quanti)]


def lotto(c: Catalogo, casa: Casa, esito: dict = APERTA, telematica: bool = True, centesimi: bool = False,
          foto: bool = True, planimetrie: bool = True) -> dict:
    """Un elemento di search/Data. Bene, procedura, tipo di vendita e modalità si estraggono ognuno per conto suo."""
    (categoria, genere), (registro, procedura) = c.scelta(BENI), c.scelta(PROCEDURE)
    vendita, modalita = c.scelta(list(VENDITE)), c.scelta(list(TELEMATICHE if telematica else IN_PRESENZA))
    numero, indirizzo = c.scelta(("LOTTO UNICO", str(c.intero(1, 9)))), indirizzo_di(c, casa)
    anno, prezzo = c.data().year - c.intero(2, 20), casa.prezzo + (c.decimale(.61, .89) if centesimi else 0)
    id_, asta, ruolo = int(c.cifre(7)), int(c.cifre(7)), c.cifre(3)
    udienza = c.data(DOPO_LE_PUBBLICAZIONI, FINE_ANNO)
    sigla = f"{SIGLA}-{registro}-{ruolo}-{anno}"
    return {
        "idLotto": id_, "idAsta": asta, "numeroLotto": numero, "prezzoBase": round(float(prezzo), 2),
        "esito": esito, "descrizione": casa.descrizione, "indirizzo": indirizzo, "comune": casa.comune, "provincia": SIGLA,
        "categoria": categoria, "idTipologia": genere[0], "tipologia": f"IMMOBILI-IMMOBILE {genere[1]}", "ruolo": sigla,
        "tribunale": TRIBUNALE, "tipologiaUfficio": UFFICIO_TRIBUNALE, "numeroProcedura": ruolo, "annoProcedura": anno, "dataVendita": None,
        "dataInizioGara": None, "dataFineGara": None, "dataInizioPubblicazione": istante(casa.pubblicato),
        "dataFinePubblicazione": istante(udienza), "dataUdienza": istante(udienza),
        "urlPhoto": f"/Allegato/foto-{sigla.lower()}-{c.intero(1, 9)}.jpg/{id_}" if foto else None,
        "urlSchedaDettagliata": f"/vendita-asta-{slug(categoria)}-{casa.comune.lower()}-{slug(indirizzo)}-l{id_}-p{c.cifre(7)}",
        "venditaTelematica": telematica, "idTipologiaVendita": vendita, "idModalitaVendita": modalita,
        "idTipologiaProcedura": procedura, "hasFoto": foto, "hasPlanimetrie": planimetrie, "hasVirtualTour": False,
        "hasMovie": False, "note": None, "latitudine": None, "longitudine": None, "vetrina": c.intero(0, 1) == 1}


def marcatore(c: Catalogo, casa: Casa, d: dict) -> dict:
    """Lo stesso lotto in search/map: qui ci sono le coordinate, che search/Data lascia vuote."""
    def con_millesimi(d: datetime.datetime) -> str:
        return (d + datetime.timedelta(milliseconds=c.intero(1, 999))).isoformat(timespec="milliseconds")

    return {"idLotto": d["idLotto"], "latitudine": casa.lat, "longitudine": casa.lon, "idTipologia": d["idTipologia"],
            "dataPubblicazione": con_millesimi(casa.pubblicato),
            "dataUltimoAggiornamento": con_millesimi(casa.aggiornato), "geolocalizzato": True,
            "prezzoBase": d["prezzoBase"]}


def voce(etichetta: str, valore: str, attributi: str = "") -> str:
    return (f'                        <div class="col-md-4 dettagliLotto__item"{attributi}>\n                            <p>\n'
            f"                                <strong>{etichetta}</strong>\n                                <br />\n"
            f"                                {valore}\n                            </p>\n"
            "                            <hr />\n                        </div>\n")


def riquadro(titolo: str, *pezzi: str) -> str:
    return (f'<div class="accordion mt-4">\n    <h2 class="accordion-header">{titolo}</h2>\n    <div class="accordion-body">\n'
            + "".join(pezzi) + "    </div>\n</div>\n")


def dettagli(*voci: str) -> str:
    return '                <div class="dettagliLotto mt-3 pt-3">\n                    <div class="row">\n' + "".join(voci) \
        + "                    </div>\n                </div>\n"


def riga_soggetto(ruolo: str, nome: str, telefono: str) -> str:
    """Nomi e recapiti del delegato: stanno in tableDettagli__item, che il lettore non deve leggere."""
    def cella(etichetta: str, valore: str) -> str:
        return (f'<div class="col-md-4 tableDettagli__item">\n<p>\n<strong>{etichetta}</strong>\n<br />\n{valore}\n</p>\n</div>\n')
    return ('<div class="row" data-pvp-soggetto="">\n' + cella(ruolo, f'<span data-pvp-soggetto-cognome="">{nome}</span>')
            + cella("Recapiti", f'Tel. <span data-pvp-soggetto-telefono="">{telefono}</span><br />')
            + cella("Email", f'<span data-pvp-soggetto-email="">{nome.lower()}@example.org</span>') + "</div>\n")


def scheda(c: Catalogo, casa: Casa, d: dict) -> str:
    udienza = datetime.datetime.fromisoformat(d["dataUdienza"])
    termine = udienza - datetime.timedelta(days=c.intero(1, 5), minutes=c.intero(1, 600))
    ora = "%d/%m/%Y ore %H:%M"
    base, categoria = d["prezzoBase"], d["categoria"].capitalize()
    genere = d["tipologia"].split("-")[1].capitalize()
    mancano = [CERTIFICAZIONE, *estratti(c, FACOLTATIVE, 2)]

    def se_c_e(etichetta: str, valore: str) -> str:
        return voce(etichetta, "-" if etichetta in mancano else valore)

    def euro_in(campo: str, importo: float) -> str:
        return f'<span data-pvp-datiVendita-{campo}="">€ {euro(importo)}</span>'

    def indirizzo(parte: str) -> str:
        # Lo stesso indirizzo sta nei dati del lotto e in quelli del bene, con attributi diversi: il testo è identico.
        return (f'<span data-pvp-{parte}-indirizzo="">{d["indirizzo"]}</span>,\n'
                f'                                <span data-pvp-{parte}-citta="">{casa.comune}</span> ({SIGLA})')

    del_lotto = dettagli(
        voce("Indirizzo", indirizzo("lotto")), voce("Codice asta", str(d["idAsta"])),
        voce("Lotto", f'<span data-pvp-lotto-codice="">{d["numeroLotto"].capitalize()}</span>'), voce("Numero beni", str(UN_BENE)),
        voce("Genere", '<span data-pvp-lotto-genere="">Immobili</span>'),
        voce("Categoria", '<span data-pvp-lotto-categoria="">' + genere + "</span>"),
        se_c_e("Valore di stima", f"€ {euro(casa.prezzo_prima)}"))
    del_bene = (
        f'<p class="titoloBene" data-pvp-bene-categoria="">\n        {categoria}\n    </p>\n'
        f'    <p data-pvp-bene-descrizioneIT="">\n        {casa.descrizione}</p>\n'
        '    <input type="hidden" data-pvp-bene-descrizioneDE="" />\n' + dettagli(
            voce("Indirizzo", indirizzo("bene-ubicazione")), voce("Piano", str(casa.piano)),
            voce("Disponibilità", f"    <span>{c.scelta(DISPONIBILITA)}</span>"),
            se_c_e("Vani", f"    <span>{euro(casa.locali + c.intero(0, 1) / 2)}</span>"), se_c_e("Bagni", str(casa.bagni)),
            voce("Metri quadri", f"    <span>{euro(casa.mq)}</span>"), se_c_e(CERTIFICAZIONE, casa.classe),
            se_c_e("Dati catastali", f"Foglio: {c.intero(1, 99)}, Particella: {c.cifre(3)}")))
    della_vendita = dettagli(
        voce("\nData udienza                                ", udienza.strftime(ora),
             f' data-pvp-datiVendita-dataOraVendita="{istante(udienza)}"'),
        voce("Tipo di vendita", '<span data-pvp-datiVendita-tipologiaVendita="">' + VENDITE[d["idTipologiaVendita"]] + "</span>"),
        voce("Modalità di vendita", '<span data-pvp-datiVendita-modalitaVendita="">' + MODALITA[d["idModalitaVendita"]] + "</span>"),
        se_c_e("Luogo presentazione offerte", casa.comune),
        voce("Termine presentazione offerte", termine.strftime(ora),
             f' data-pvp-datiVendita-terminePresentazioneOfferte="{istante(termine)}"'),
        voce("Prezzo base", euro_in("prezzoValoreBase", base)),
        voce("Offerta minima", euro_in("offertaMinima", base - base * c.intero(3, RIDUZIONE) / 100)),
        se_c_e("Rialzo minimo in caso di gara", euro_in("rialzoMinimo", c.intero(10, 50) * 100)),
        se_c_e("Deposito cauzionale", f"{c.intero(10, 25)}% del prezzo offerto"),
        se_c_e("Deposito in conto spese", f"{c.intero(5, 20)}% del prezzo offerto"))
    procedura = (
        f'<div class="row">\n<div class="col-md-4 tableDettagli__item">\n<p>\n<strong>Tribunale</strong>\n<br />\n{TRIBUNALE}'
        '                            </p>\n</div>\n<div class="col-md-4 tableDettagli__item">\n<p>\n<strong>Ruolo</strong>\n<br />\n'
        f'<span data-pvp-numeroProcedura="">{d["numeroProcedura"]}</span>/<span data-pvp-annoProcedura="">{d["annoProcedura"]}</span>\n'
        "</p>\n</div>\n</div>\n" + "".join(riga_soggetto(r, c.parola().capitalize(), "000" + c.cifre(7)) for r in (
            "Delegato alla vendita", "Custode")))
    return (
        '<!DOCTYPE html>\n<html lang="it-it">\n<head>\n'
        f'        <link rel="canonical" href="{SITO}{d["urlSchedaDettagliata"]}" />\n'
        f'    <title>Vendita all&#39;asta A{d["idAsta"]} - {d["categoria"]} - {TRIBUNALE}</title>\n</head>\n<body>\n'
        '<div class="box-servizi p-3">\n    <h3 class="h5 noAfter">Vuoi presentare la tua offerta?</h3>\n    <p>\n'
        "        Ti aiutiamo passo dopo passo.\n    </p>\n</div>\n<ul class=\"list-group\">\n"
        f'    <li class="list-group-item"><a href="/allegato/avviso-{d["ruolo"].lower()}-{c.intero(1, 9)}.pdf/{d["idAsta"]}">Avviso</a></li>\n'
        f'</ul>\n<input type="hidden" id="lat" value={casa.lat} />\n<input type="hidden" id="lng" value={casa.lon} />\n'
        + riquadro("Dati del lotto", f"                <p>\n                    {casa.descrizione}</p>\n", del_lotto)
        + riquadro("Dati dei beni", del_bene) + riquadro("Dati della vendita", della_vendita)
        + riquadro("Dettaglio della procedura e contatti", procedura) + "</body>\n</html>\n")


def genera(c: Catalogo) -> dict[str, str]:
    case = c.case(8)
    # l'asta senza foto, planimetrie e vendita telematica; la base d'asta con i centesimi; le aggiudicate, tra cui questa
    spoglia, centesimi, *altri = estratti(c, range(len(case)), len(case))
    aggiudicate, senza_planimetrie = {centesimi, *estratti(c, altri, 1)}, {spoglia, *estratti(c, altri, 2)}
    lotti = [lotto(c, casa, esito=AGGIUDICATA if n in aggiudicate else APERTA, telematica=n != spoglia, centesimi=n == centesimi,
                   foto=n != spoglia, planimetrie=n not in senza_planimetrie) for n, casa in enumerate(case)]
    aperto = c.scelta(altri)  # il lotto di cui c'è anche la scheda
    return {"scoperta/astegiudiziarie/map-bologna.json": compatto([marcatore(c, k, d) for k, d in zip(case, lotti)]),
            "scoperta/astegiudiziarie/data-bologna.json": compatto(lotti),
            "dettaglio/astegiudiziarie.html": scheda(c, case[aperto], lotti[aperto])}
