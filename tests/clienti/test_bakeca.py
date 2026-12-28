"""Le pagine sintetiche di bakeca (strumenti/sintetiche/bakeca.py), senza rete.

Un trasporto finto serve le risposte dell'HAR in base al percorso, poi si esegue Client.cerca per la ricerca
bologna.bakeca.it/annunci/vendita-case/ (tutta l'area, pagina 1) e si controllano i risultati. La ricerca dei luoghi del
sito (lws/comune/suggestion) la serve `suggerimenti`, con la stessa forma della risposta del sito.
"""
from __future__ import annotations

import json
import pathlib
from urllib.parse import urlencode, urlsplit

from motore.clienti.bakeca import SUGGERIMENTI, ErroreStruttura, TUTTA_AREA, Client, Pagina, leggi_pagina
from motore.trasporto import Bloccato, Risposta, _controlla

RADICE = pathlib.Path(__file__).resolve().parents[2]
HAR = RADICE / "tests" / "fixtures" / "har" / "bakeca.har"
BOLOGNA = "https://bologna.bakeca.it"
LUOGHI = [  # (nome, contesto, vhost): comuni con contesto "" o "comune", province con "provincia"
    ("Bologna", "provincia", "bologna"), ("Bologna", "comune", "bologna"), ("Imola", "", "bologna"),
    ("Bolzano", "provincia", "bolzano"), ("San Candido - Innichen", "", "bolzano"), ("Milano", "provincia", "milano"), ("Milano", "comune", "milano"),
    ("Sesto San Giovanni", "", "milano"), ("Torino", "comune", "torino"), ("San Giorgio a Cremano", "", "napoli"),
    ("San Giorgio Canavese", "", "torino"),
]


def suggerimenti(query: str) -> Risposta:
    q = query.lower()
    voci = [{"value": {"name": n, "context": c}, "data": None, "vhost": v, "regione": "", "comune": "" if c == "provincia" else n}
            for n, c, v in LUOGHI if n.lower().startswith(q)]
    return Risposta(200, json.dumps({"query": query, "suggestions": voci}), "x")


def _chiave(url: str) -> tuple[str, str]:
    u = urlsplit(url)
    return u.path, u.query


class TrasportoHar:
    def __init__(self, origine: str, har: pathlib.Path = HAR):
        self.origine = origine
        self.richieste: list[str] = []
        self._risposte: dict = {}
        for e in json.loads(har.read_text(encoding="utf-8"))["log"]["entries"]:
            req, res = e["request"], e["response"]
            if req["method"] != "GET" or urlsplit(req["url"]).netloc != urlsplit(origine).netloc:
                continue
            self._risposte[_chiave(req["url"])] = Risposta(res["status"], res["content"].get("text") or "", req["url"])

    def get(self, percorso: str, params: dict | None = None, intestazioni: dict | None = None) -> Risposta:
        if percorso == SUGGERIMENTI:
            return suggerimenti(params["query"])
        url = self.origine + percorso
        if params:
            url += "?" + urlencode({k: v for k, v in params.items() if v is not None})
        self.richieste.append(url)
        r = self._risposte.get(_chiave(url))
        if r is None:
            raise KeyError(f"richiesta non presente nell'HAR: {url}")
        return _controlla(r)


def _verifica(p: Pagina) -> None:
    n = len(p.annunci)
    print(f"totale={p.totale} pagine={p.pagine} annunci={n}")
    assert n == 20, n  # la casa premium compare due volte: si conta una volta
    assert p.totale == 20, p.totale
    assert p.pagine == 1, p.pagine
    pieni = sum(1 for a in p.annunci
                if a.id and a.url.startswith(BOLOGNA + "/dettaglio/vendita-case/") and a.prezzo)
    assert pieni >= 0.8 * n, f"solo {pieni}/{n} annunci con id/url/prezzo"
    assert len({a.id for a in p.annunci}) == n, "id duplicati"
    for a in p.annunci:
        assert a.portale == "bakeca" and a.letto_il.endswith("Z")
        assert a.url.endswith(a.id), (a.id, a.url)
        assert a.mq and a.zona and a.lat and a.lon, a


def main() -> None:
    t = TrasportoHar(BOLOGNA)
    c = Client(t, provincia="Bologna")

    p = c.cerca(TUTTA_AREA)
    _verifica(p)
    assert t.richieste == ["https://bologna.bakeca.it/annunci/vendita-case/"], t.richieste

    # Ogni caso si cerca per id: le posizioni nella pagina le estrae il generatore.
    per_id = {x.id: x for x in p.annunci}
    a = per_id["5209675518222"]
    assert (a.id, a.prezzo, a.mq, a.locali, a.zona, a.agenzia) == (
        "5209675518222", 259593, 163, None, "Bologna", "Agenzia Boranele"), a
    assert a.titolo == "Attico in Via Modosade, Santo Stefano, Bologna" and a.caratteristiche == ["Attico", "premium"]
    assert sum("premium" in x.caratteristiche for x in p.annunci) == 1
    assert (a.lat, a.lon) == (44.50769, 11.34068), a
    assert a.foto.startswith("https://static.bakeca.it/immagini/") and a.descrizione.endswith("…")
    assert "è" in per_id["888783f438179"].descrizione
    riservata = per_id["2c516c99ac33f"]
    assert riservata.prezzo is None and riservata.agenzia is None, riservata  # privato, anche se ha un nome
    assert (riservata.locali, riservata.caratteristiche) == ("3", ["Trilocale"]), riservata
    doppio_nome = per_id["22c97637f93b9"]
    assert (doppio_nome.prezzo, doppio_nome.mq, doppio_nome.zona) == (250461, 2081, "San Candido - Innichen"), doppio_nome
    assert (doppio_nome.locali, doppio_nome.agenzia, doppio_nome.caratteristiche) == (None, None, ["Altro"]), doppio_nome
    assert per_id["9197d21cfa164"].locali == "5+"
    # il prezzo manca nel JSON-LD e c'è solo nella card; l'id sta solo in identifier
    assert per_id["3751634809391"].prezzo == 266453
    assert per_id["2804336206422"].prezzo == 228527
    assert per_id["c385f9d9935d3"].zona == "San Lazzaro di Savena"

    # Percorsi: la forma che scrive il form del sito.
    r = c.richiesta
    assert r("Bologna") == ("/annunci/vendita-case/luogo/bologna/", None)
    assert r("*", pagina=2)[0] == "/annunci/vendita-case/page/2/"
    assert r("*", tipologia="altro")[0] == "/annunci/vendita-case/tipoimmobile/20/"
    assert r("*", prezzo_max=300000)[0] == "/annunci/vendita-case/prezzoimmobile/0-300000/"
    assert r("*", prezzo_min=100000)[0] == "/annunci/vendita-case/prezzoimmobile/100000-0/"
    assert r("*", mq_min=60)[0] == "/annunci/vendita-case/mqcaseinvendita/60-0/"
    assert r("Bologna", prezzo_max=300000, tipologia="trilocale")[0] == \
        "/annunci/vendita-case/luogo/bologna/prezzoimmobile/0-300000/tipoimmobile/trilocale/"
    assert r("*", pubblicato_da="agenzia", mq_min=40, prezzo_min=100000, tipologia=["trilocale", "bilocale"])[0] == \
        "/annunci/vendita-case/inserzionistacase/agenzia/mqcaseinvendita/40-0/prezzoimmobile/100000-0/tipoimmobile/52,54/"
    assert r("Bologna", prezzo_max=300000, tipologia="trilocale", ordinamento="SBPRICEA")[0] == \
        "/annunci/vendita-case/luogo/bologna/prezzoimmobile/0-300000/tipoimmobile/trilocale/sorting/SBPRICEA/nope/true/"
    assert r("*", "affitto", mq_max=80)[0] == "/annunci/offro-casa/mqoffrocasa/0-80/"
    assert r("*", da_privato=True)[0] == "/annunci/vendita-case/inserzionistacase/privato/"
    assert r("*", nuova_costruzione=True)[0] == "/annunci/nuove-costruzioni/"
    assert r("Bologna", solo_in_evidenza=True)[0] == "/annunci/vendita-case/luogo/bologna/sorting/SBVET/nope/true/"
    assert r("*", parola_chiave="aste") == ("/annunci/vendita-case/", {"keyword": "aste"})
    assert r("Imola", pagina=3)[0] == "/annunci/vendita-case/luogo/imola/page/3/"

    # Un'altra provincia: il sottodominio viene dalla ricerca dei luoghi, il trasporto si sposta lì.
    class Spostabile:
        def __init__(self, origine="https://www.bakeca.it", arrivo=None):
            self.origine, self.arrivo, self.chieste, self.spostamenti = origine, arrivo, [], []
        def sposta(self, origine):
            self.spostamenti.append(origine)
            self.origine = origine
        def get(self, percorso, params=None, intestazioni=None):
            if percorso == SUGGERIMENTI:
                return suggerimenti(params["query"])
            self.chieste.append(self.origine + percorso)
            return Risposta(200, "", self.arrivo or self.origine + percorso)
    # comune col doppio nome: basta il nome italiano, con spazi o trattini
    bz = Client(Spostabile("https://bolzano.bakeca.it"), provincia="Bolzano").richiesta
    assert bz("San Candido")[0] == "/annunci/vendita-case/luogo/san+candido+-+innichen/"
    assert bz("San-Candido")[0] == "/annunci/vendita-case/luogo/san+candido+-+innichen/"
    s = Spostabile()
    rm = Client(s, provincia="Milano").richiesta
    assert rm("Milano") == ("/annunci/vendita-case/luogo/milano/", None) and s.spostamenti == ["https://milano.bakeca.it"]
    assert rm("Sesto San Giovanni", tipologia="attico")[0] == \
        "/annunci/vendita-case/luogo/sesto+san+giovanni/tipoimmobile/attico/"
    assert rm("*", "affitto")[0] == "/annunci/offro-casa/" and s.spostamenti == ["https://milano.bakeca.it"]
    try:
        Client(s).cerca("Torino")  # la risposta finta e' vuota: interessa solo dove va
    except ErroreStruttura:
        pass
    assert s.spostamenti[-1] == "https://torino.bakeca.it" and s.chieste[-1].startswith("https://torino.bakeca.it/")
    # omonimi in province diverse: senza provincia il client chiede la provincia
    for comune, provincia, errore in (("San Giorgio", None, "non trovato"), ("Atlantide", None, "non trovato"),
                                      ("Imola", "Milano", "non trovato"), ("*", None, "provincia")):
        try:
            Client(Spostabile(), provincia=provincia).cerca(comune)
        except ValueError as e:
            assert errore in str(e), e
        else:
            raise AssertionError(f"{comune} in {provincia} doveva sollevare ValueError")
    # il sito rimanda altrove: il comune non e' in quella provincia
    arrivo = "https://torino.bakeca.it/annunci/vendita-case/"
    try:
        Client(Spostabile("https://milano.bakeca.it", arrivo)).cerca("Milano")
    except ValueError as e:
        assert arrivo in str(e), e
    else:
        raise AssertionError(f"redirect a {arrivo} doveva sollevare ValueError")
    print("ok sottodominio risolto dal sito e comune fuori provincia")

    # Ogni filtro della mappa, col valore della sua prova, cambia la richiesta rispetto a quella senza filtro.
    mappa = json.loads((RADICE / "plugin" / "motore" / "filtri" / "bakeca.json").read_text(encoding="utf-8"))
    chiavi = {v["chiave"] for v in mappa["filtri"]} - {"comune", "contratto", "pagina"}
    assert chiavi == set(Client.FILTRI), (chiavi ^ set(Client.FILTRI))
    for v in mappa["filtri"]:
        if v["chiave"] not in Client.FILTRI:
            continue
        for pr in v["prova"] if isinstance(v["prova"], list) else [v["prova"]]:
            com, con = pr.get("comune", "Bologna"), pr.get("contratto", "vendita")
            catturate = []
            class Finto:
                origine = BOLOGNA
                def get(self, percorso, params=None, intestazioni=None):
                    if percorso == SUGGERIMENTI:
                        return suggerimenti(params["query"])
                    catturate.append((percorso, params))
                    raise KeyError("solo cattura")
            for kw in ({}, {v["chiave"]: pr["valore"]}):
                try:
                    Client(Finto(), provincia="Bologna").cerca(com, con, **kw)
                except KeyError:
                    pass
            assert catturate[0] != catturate[1], (v["chiave"], pr, catturate)
    print("ok ogni filtro cambia la richiesta")

    # Le altre pagine: card <section> degli affitti e ricerca vuota (404 con annunci suggeriti).
    scoperta = RADICE / "tests" / "fixtures" / "scoperta" / "bakeca"
    aff = leggi_pagina((scoperta / "offro-casa.html").read_text(encoding="utf-8"))
    # il totale ha il punto delle migliaia; la card "cerco casa" senza JSON-LD si scarta
    assert (aff.totale, aff.pagine, len(aff.annunci)) == (2199, None, 25), (aff.totale, aff.pagine, len(aff.annunci))
    assert sum(1 for a in aff.annunci if a.mq) == 21 and aff.annunci[0].mq == 39, aff.annunci[0]
    assert [a.id for a in aff.annunci if a.prezzo is None] == [
        "14fdd469a39ae", "2039a2c48ff1e", "03ffb0ee9ed7f", "9837f690c7744"]
    assert [a.prezzo for a in aff.annunci[:4]] == [2398, 1935, 2852, 2313]
    assert [a.locali for a in aff.annunci[:4]] == ["1", "4", "3", None] and aff.annunci[3].mq is None
    assert all(a.zona == "Bologna" for a in aff.annunci)

    suggeriti = (scoperta / "vendita-monolocale.html").read_text(encoding="utf-8")
    assert suggeriti.count("annuncio-in-elenco") == 4

    class Vuota:
        origine = BOLOGNA
        def get(self, percorso, params=None, intestazioni=None):
            if percorso == SUGGERIMENTI:
                return suggerimenti(params["query"])
            return Risposta(404, suggeriti, BOLOGNA + percorso)
    vuota = Client(Vuota(), provincia="Bologna").cerca("*", tipologia="monolocale")
    assert (vuota.totale, vuota.annunci) == (0, []), vuota
    print("ok card affitto e ricerca vuota")

    # Richieste senza risposta nell'HAR: il trasporto finto non le inventa.
    try:
        c.cerca("Bologna")
    except KeyError:
        print("ok luogo/bologna/ non presente nell'HAR (atteso)")

    # Chiavi o valori non ammessi: ValueError, mai ignorati in silenzio.
    for kw in ({"locali_min": 3}, {"contratto": "asta"}, {"pagina": 0}, {"tipologia": "castello"},
               {"pubblicato_da": "costruttore"}, {"arredato": "si"}, {"prezzo_max": "300000"},
               {"prezzo_min": 400000, "prezzo_max": 300000}, {"ordinamento": "SBX"}, {"ordinamento": "SBVET"}, {"comune": "Milano"},
               {"solo_in_evidenza": True, "ordinamento": "SBPRICEA"}, {"solo_in_evidenza": False},
               {"categoria_annuncio": "box-garage", "contratto": "affitto"},
               {"categoria_annuncio": "box-garage", "prezzo_max": 1}, {"da_privato": True, "pubblicato_da": "agenzia"},
               {"nuova_costruzione": False}, {"tipologia": ["bilocale", "bilocale"]}):
        kw = dict(kw)
        try:
            c.cerca(kw.pop("comune", "Bologna"), **kw)
        except ValueError as e:
            print("ok ValueError:", e)
        else:
            raise AssertionError(f"{kw} doveva sollevare ValueError")

    # Pagina Cloudflare: il trasporto solleva Bloccato e il client non riprova.
    try:
        _controlla(Risposta(403, "<html><head><title>Just a moment...</title>", "x"))
    except Bloccato:
        print("ok Bloccato su pagina Cloudflare")
    else:
        raise AssertionError("doveva sollevare Bloccato")
    print("TUTTO OK")


def test_bakeca() -> None:
    main()
