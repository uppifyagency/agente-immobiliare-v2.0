"""Replay offline: nessuna richiesta di rete. Le risposte sono sintetiche (strumenti/sintetiche/immobiliare.py).

Il HAR contiene la pagina SSR /vendita-case/bologna/?prezzoMassimo=300000&localiMinimo=3 con i 25 annunci nel
__NEXT_DATA__ (query react-query "real-estate-list"), la risposta di /api-next/geography/geography-lists/ e la pagina
della zona centro, che serve solo per la sua queryKey (idMZona).
/api-next/search-list/listings/ non è nel HAR: il trasporto finto la serve con i dati della query deidratata
(stessa forma che l'app Next usa per idratare la lista), dopo aver verificato che i parametri chiesti dal
client coincidano con la queryKey della pagina.
"""
from __future__ import annotations

import json
import pathlib
from urllib.parse import parse_qsl, urlsplit

from motore.clienti.immobiliare import VOCI, Client, Pagina, Risposta, leggi_next_data, query_lista

RADICE = pathlib.Path(__file__).resolve().parents[2]
HAR = RADICE / "tests" / "fixtures" / "har" / "immobiliare.har"
ALTRO_COMUNE = RADICE / "tests" / "fixtures" / "immobiliare-altro-comune.json"
LISTINGS = "/api-next/search-list/listings/"


def pagina_con_chiave(chiave: dict) -> str:
    nd = {"props": {"pageProps": {"dehydratedState": {"queries": [{"queryKey": ["real-estate-list", chiave, "1"]}]}}}}
    return f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(nd)}</script>'


class TrasportoHar:
    def __init__(self, har: pathlib.Path):
        self.per_percorso: dict[str, Risposta] = {}
        for e in json.loads(har.read_text(encoding="utf-8"))["log"]["entries"]:
            url = e["request"]["url"]
            if urlsplit(url).netloc != "www.immobiliare.it":
                continue
            testo = e["response"]["content"].get("text") or ""
            self.per_percorso.setdefault(urlsplit(url).path, Risposta(e["response"]["status"], testo, url))
        # Milano è il comune delle prove che nella città di prova non danno annunci: chiave della pagina e geography-lists.
        self.milano = json.loads(ALTRO_COMUNE.read_text(encoding="utf-8"))
        self.per_percorso["/vendita-case/milano/"] = Risposta(
            200, pagina_con_chiave(self.milano["chiave_pagina"]), "https://www.immobiliare.it/vendita-case/milano/")
        self.query = query_lista(leggi_next_data(self.per_percorso["/vendita-case/bologna/"].testo))
        self.chiamate: list[str] = []

    def get(self, percorso: str, params: dict | None = None, intestazioni: dict | None = None) -> Risposta:
        assert params is None, "il client mette la query nel percorso"
        self.chiamate.append(percorso)
        parti = urlsplit(percorso)
        if parti.path == LISTINGS:
            return Risposta(200, json.dumps(self.query["state"]["data"]), "https://www.immobiliare.it" + percorso)
        if f"id={self.milano['chiave_pagina']['idComune']}&" in parti.query and parti.path.endswith("/geography-lists/"):
            return Risposta(200, json.dumps(self.milano["geography_lists"]), "https://www.immobiliare.it" + percorso)
        if parti.path in self.per_percorso:
            return self.per_percorso[parti.path]
        return Risposta(404, "", "https://www.immobiliare.it" + percorso)


def coppie(percorso: str) -> list[tuple[str, str]]:
    return parse_qsl(urlsplit(percorso).query)


def quota(annunci, campo) -> float:
    return sum(1 for a in annunci if getattr(a, campo) not in (None, "", [])) / len(annunci)


def deve_fallire(c: Client, **kwargs) -> None:
    try:
        c.richiesta("Bologna", **kwargs)
    except ValueError:
        return
    raise AssertionError(f"ValueError atteso per {kwargs}")


def prima_prova(voce: dict) -> dict:
    p = voce["prova"]
    return p[0] if isinstance(p, list) else p


def main() -> None:
    t = TrasportoHar(HAR)
    c = Client(t)

    # la ricerca della pagina nel HAR: stessi parametri della queryKey, stessa pagina
    pag = c.cerca("Bologna", prezzo_max=300000, locali_min=3, pagina=1)
    inviati = dict(coppie(t.chiamate[-1]))
    for k, v in t.query["queryKey"][1].items():
        assert inviati.get(k) == str(v), f"parametro {k}: atteso {v!r}, inviato {inviati.get(k)!r}"
    assert inviati["path"] == "/vendita-case/bologna/" and inviati["pag"] == t.query["queryKey"][2], inviati
    assert isinstance(pag, Pagina)
    assert len(pag.annunci) == 25, len(pag.annunci)
    assert pag.totale == 555, pag.totale
    assert pag.pagine == 23, pag.pagine
    for campo in ("id", "url", "prezzo"):
        q = quota(pag.annunci, campo)
        assert q >= 0.8, f"{campo} riempito solo per {q:.0%}"
    assert len({a.id for a in pag.annunci}) == 25
    # i progetti (più unità) mostrano l'unità che rispetta il filtro: la ricerca è localiMinimo=3 e prezzoMassimo=300000,
    # il progetto 272085352 ha l'unità principale "2 - 4" locali, unità da 2, una più grande troppo cara e poi quella giusta
    sotto = [(a.id, a.locali) for a in pag.annunci if a.locali and int(str(a.locali)[0]) < 3]
    assert not sotto, f"annunci sotto localiMinimo=3: {sotto}"
    # I casi limite si cercano per id: le posizioni nella pagina le estrae il generatore.
    per_id = {a.id: a for a in pag.annunci}
    progetto = per_id["272085352"]
    assert (progetto.mq, progetto.locali, progetto.prezzo) == (162, "3", 191766), "prezzo e mq della stessa unità"
    primo, ribassato, su_due_piani = pag.annunci[0], per_id["949994278"], per_id["763820800"]
    assert (primo.id, primo.prezzo, primo.mq, primo.locali, primo.bagni, primo.piano) == (
        "679244752", 68005, 134, "5", "2", "Ammezzato, con ascensore"), primo
    assert (primo.indirizzo, primo.zona, primo.lat, primo.lon) == (
        "Via Gobezope", "Savena", 44.51459, 11.3903), primo
    assert primo.agenzia == "Agenzia Sefirena" and primo.url == "https://www.immobiliare.it/annunci/679244752/", primo
    assert primo.foto == "https://pwm.im-cdn.it/image/9332542483/grande.jpg", primo.foto
    assert primo.descrizione.endswith('\nSeconda riga, con "virgolette" e una barra \\.'), "JSON con escape"
    assert (ribassato.prezzo, ribassato.ribasso_pct) == (289048, 7.3), ribassato
    assert {a.id: a.ribasso_pct for a in pag.annunci if a.ribasso_pct is not None} == {"949994278": 7.3, "381605917": 16.4}
    assert su_due_piani.piano == "2 piani: Piano terra, 4°, con ascensore", su_due_piani.piano
    assert per_id["381605917"].piano == "Piano terra, con ascensore"
    assert [a.id for a in pag.annunci if a.piano is None] == ["226186438"]
    assert (su_due_piani.vista, su_due_piani.distanza_mare) == (["panoramica", "verde"], "6.771 m"), su_due_piani
    assert su_due_piani.caratteristiche == ["Balcone", "Terrazzo", "Solo Cucina Arredata"], su_due_piani
    assert [a.id for a in pag.annunci if a.bagni is None] == ["494208068"]
    assert all(a.portale == "immobiliare" and a.letto_il for a in pag.annunci)
    assert [urlsplit(p).path for p in t.chiamate] == ["/vendita-case/bologna/", "/api-next/geography/geography-lists/",
                                                      LISTINGS], t.chiamate
    geo = c.geo("bologna")
    assert (geo.id_comune, geo.id_provincia, geo.id_regione, geo.id_nazione) == ("9106", "BO", "emi", "IT"), geo

    # la risoluzione del comune è in cache: una seconda ricerca fa una sola richiesta
    n = len(t.chiamate)
    c.cerca("Bologna", prezzo_max=300000, locali_min=3)
    assert len(t.chiamate) == n + 1

    # ogni filtro della mappa, con il valore della sua prova, cambia la richiesta rispetto a quella senza filtro
    assert Client.FILTRI == set(VOCI) - {"comune", "contratto", "pagina"}
    for chiave in sorted(Client.FILTRI):
        p = prima_prova(VOCI[chiave])
        contratto = p.get("contratto", "vendita")
        senza = c.richiesta("Bologna", contratto)
        con = c.richiesta("Bologna", contratto, **{chiave: p["valore"]})
        assert con != senza, f"filtro {chiave}={p['valore']!r}: richiesta uguale a quella senza filtro"
    for p in VOCI["contratto"]["prova"]:
        base = c.richiesta("Bologna", p.get("base_contratto", "vendita"))
        assert c.richiesta("Bologna", p["valore"]) != base, p

    # forma dei parametri, come la costruisce la pagina
    q = coppie(c.richiesta("Bologna", bagni_min=2, box_auto=["1", "4"]))
    assert [v for k, v in q if k == "bathrooms[]"] == ["2", "3", "4"], q
    assert [v for k, v in q if k == "boxAuto[]"] == ["1", "4"], q
    q = coppie(c.richiesta("Bologna", nuda_proprieta=True, a_reddito=True))  # misurati in E: ammessi insieme
    assert [v for k, v in q if k == "ownershipTypes[]"] == ["5", "aReddito"], q
    q = dict(coppie(c.richiesta("Bologna", "affitto", tipo_stanza="1")))
    assert (q["idContratto"], q["idCategoria"], q["idTipologia[]"], q["tipologiaStanza[]"]) == ("2", "4", "2", "1"), q
    q = dict(coppie(c.richiesta("Bologna", "vendita-negozi", tipo_attivita=["93"])))
    assert (q["idCategoria"], q["idTipologia[]"], q["fkLicenza[]"]) == ("26", "2", "93"), q
    q = dict(coppie(c.richiesta("Bologna", ordinamento="criterio=prezzo&ordine=desc", raggio="44.49,11.34,1000")))
    assert (q["criterio"], q["ordine"], q["raggio"], q["centro"]) == ("prezzo", "desc", "1000", "44.49,11.34"), q
    q = dict(coppie(c.richiesta("Bologna", zona="centro", tipologia=["1_4"], classe_energetica="5")))
    assert (q["idMZona[]"], q["idTipologia[]"], q["classeEnergetica"]) == ("17656", "4", "5"), q
    assert "vrt=44.4,11.3;44.5,11.3;44.5,11.4" in c.richiesta("Bologna", mappa_area="44.4,11.3;44.5,11.3;44.5,11.4")
    q = coppie(c.richiesta("Bologna", parola_chiave="terrazzo, camino"))
    assert [(k, v) for k, v in q if k.startswith("keyword")] == [("keyword[0]", "terrazzo"), ("keyword[1]", "camino")], q

    # filtri e input non validi: ValueError che li nomina, mai ignorati
    for kwargs in ({"contratto": "permuta"}, {"pagina": 0}, {"prezzo_max": "300k"}, {"prezzo_max": True},
                   {"filtro_inventato": 1}, {"classe_energetica": "A"}, {"bagni_min": 7}, {"bagni_min": 0},
                   {"bagni_min": ["2"]}, {"bagni_min": "2"},
                   {"ascensore": False}, {"tipologia": ["4"]}, {"raggio": "44.4,11.3"},
                   {"mappa_area": "44.4,11.3;44.5,11.3"}, {"parola_chiave": " "}, {"parola_chiave": "terrazzo,,camino"},
                   {"da_privato": True},                                   # in assenti: il portale non lo filtra
                   {"tipo_stanza": "1"},                                   # stanze solo in affitto
                   {"contratto": "affitto", "nuova_costruzione": True},    # nuove costruzioni solo in vendita
                   {"contratto": "vendita-negozi", "tipologia": ["1_4"]},  # due categorie
                   {"contratto": "affitto", "tipologia": ["4_1"], "tipo_stanza": "1"},  # posto letto, non stanza
                   {"categoria": "22", "uso_edificio": ["1"]}):
        deve_fallire(c, **kwargs)
    # chiavi sullo stesso parametro che il portale unisce in O: insieme vorrebbero dire E, quindi ValueError
    for kwargs in ({"balcone": True, "terrazzo": True}, {"riscaldamento": ["1"], "aria_condizionata": True},
                   {"box_auto": ["1"], "posto_auto": True}):
        try:
            c.richiesta("Bologna", **kwargs)
        except ValueError as e:
            assert " O " in str(e) and all(k in str(e) for k in kwargs), e
        else:
            raise AssertionError(f"ValueError atteso per {kwargs}: il portale li unisce in O")
    try:
        c.richiesta("Bologna", zona="atlantide")
    except ValueError:
        pass
    else:
        raise AssertionError("ValueError atteso per zona sconosciuta")
    try:
        c.cerca("Comune Inesistente")
    except ValueError:
        pass
    else:
        raise AssertionError("ValueError atteso per comune sconosciuto")

    a = pag.annunci[0]
    print(f"OK: {len(pag.annunci)} annunci, totale={pag.totale}, pagine={pag.pagine}, {len(Client.FILTRI)} filtri")
    for campo in ("id", "url", "prezzo", "mq", "locali", "zona", "foto", "agenzia", "lat"):
        print(f"  {campo:8s} {quota(pag.annunci, campo):4.0%}")
    print(f"  es.: {a.id} {a.prezzo} {a.mq}mq {a.locali} loc, {a.zona}, {a.url}")


def test_immobiliare() -> None:
    main()


def test_un_comune_diverso_da_bologna_si_risolve_con_i_suoi_id():
    geo = Client(TrasportoHar(HAR)).geo("Milano")
    assert (geo.id_comune, geo.id_provincia, geo.id_regione, geo.id_nazione) == ("2334", "MI", "lom", "IT"), geo


def test_ascensore_assente_dalla_lista_caratteristiche() -> None:
    # Nella pagina 8 annunci su 25 non hanno "elevator" ma dicono "No Ascensore" tra le caratteristiche.
    pag = Client(TrasportoHar(HAR)).cerca("Bologna", prezzo_max=300000, locali_min=3)
    ascensori = [a.ascensore for a in pag.annunci]
    assert (ascensori.count(True), ascensori.count(False), ascensori.count(None)) == (14, 8, 3), ascensori
