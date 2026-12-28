"""Replay offline dell'HAR: nessuna richiesta di rete.

Un trasporto finto serve le risposte sintetiche (strumenti/sintetiche/properstar.py) in base a percorso + query,
poi si esegue Client.cerca per l'area "provincia-di-bologna" (vendita, appartamento-casa, pagine 1 e 2) e si controllano i
risultati. Il comune di Bologna (bologna-loc con exactLocation=true) si serve dallo stato in
fixtures/scoperta/properstar/stato-bologna-loc-esatto.json. Qui il sito finto risolve "bologna" da solo su un omonimo
all'estero: il client riprova con "bologna-loc".
"""
from __future__ import annotations

import json
import pathlib
from urllib.parse import parse_qsl, urlencode, urlsplit

from motore.clienti.properstar import Client, ErroreStruttura, Pagina, _verifica_luogo, estrai_stato
from motore.trasporto import Bloccato, Risposta, _controlla

RADICE = pathlib.Path(__file__).resolve().parents[2]
HAR = RADICE / "tests" / "fixtures" / "har" / "properstar.har"
COMUNE = RADICE / "tests/fixtures/scoperta/properstar/stato-bologna-loc-esatto.json"
URL_COMUNE = "https://www.properstar.it/italia/bologna-loc/in-vendita/appartamento-casa?exactLocation=true"


def pagina_html(stato: dict) -> str:
    return f"<html><script>window.__INITIAL_STATE__ = {json.dumps(stato)}</script></html>"


def _chiave(url: str) -> tuple[str, tuple]:
    u = urlsplit(url)
    return u.path, tuple(sorted(parse_qsl(u.query, keep_blank_values=True)))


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
        self._risposte[_chiave(URL_COMUNE)] = Risposta(200, pagina_html(json.loads(COMUNE.read_text(encoding="utf-8"))), URL_COMUNE)
        estero = json.loads(COMUNE.read_text(encoding="utf-8"))  # lo stesso stato con il luogo all'estero
        pid = estero["search"]["results"]["params"]["filters"]["location"]["placeId"]
        estero["entities"]["place"][pid] = {**estero["entities"]["place"][pid], "countryISO": "FR"}
        url = URL_COMUNE.replace("bologna-loc", "bologna")
        self._risposte[_chiave(url)] = Risposta(200, pagina_html(estero), url)

    def get(self, percorso: str, params: dict | None = None, intestazioni: dict | None = None) -> Risposta:
        url = self.origine + percorso
        if params:
            url += "?" + urlencode({k: v for k, v in params.items() if v is not None})
        self.richieste.append(url)
        r = self._risposte.get(_chiave(url))
        if r is None:
            raise KeyError(f"richiesta non presente nell'HAR: {url}")
        return _controlla(r)


def _verifica(p: Pagina, pagina: int) -> None:
    n = len(p.annunci)
    print(f"pagina {pagina}: totale={p.totale} pagine={p.pagine} annunci={n}")
    assert n == 20, n
    assert p.totale == 93, p.totale
    assert p.pagine == 5, p.pagine
    pieni = sum(1 for a in p.annunci
                if a.id and a.url == f"{Client.ORIGINE}/immobili/{a.id}" and a.prezzo)
    assert pieni >= 0.8 * n, f"solo {pieni}/{n} annunci con id/url/prezzo"
    for a in p.annunci:
        assert a.portale == "properstar" and a.letto_il.endswith("Z")
    con_mq = sum(1 for a in p.annunci if a.mq)
    con_coord = sum(1 for a in p.annunci if a.lat and a.lon)
    con_agenzia = sum(1 for a in p.annunci if a.agenzia)
    print(f"  mq={con_mq}/{n} coordinate={con_coord}/{n} agenzia={con_agenzia}/{n}")
    assert con_coord == n and con_agenzia == n


def _attendi_errore(eccezione, f, *a, **kw) -> None:
    try:
        f(*a, **kw)
    except eccezione as e:
        print(f"ok {eccezione.__name__}:", e)
    else:
        raise AssertionError(f"{a} {kw} doveva sollevare {eccezione.__name__}")


def main() -> None:
    t = TrasportoHar(Client.ORIGINE)
    c = Client(t)

    p1 = c.cerca("area:provincia-di-bologna", "vendita")
    _verifica(p1, 1)
    a = p1.annunci[1]
    assert (a.id, a.prezzo, a.locali, a.bagni, a.indirizzo, a.zona) == (
        "684302047", 292800, "3", "2", "via Bozotato", "Bologna"), a
    # Le tre strade per l'agenzia: conto di contatto, ufficio collegato, agenzia dell'utente di contatto.
    assert a.agenzia == "Agenzia Depasoda", a.agenzia
    assert a.foto == "https://files-api.properstar.com/api/v2/files/69133e59-ab41-48fe-8752-9c8c281ce73d/1", a.foto
    assert p1.annunci[0].mq == 145 and p1.annunci[0].agenzia == "Agenzia Besoteso"
    assert p1.annunci[2].agenzia == "Agenzia Laropaso", p1.annunci[2].agenzia
    assert p1.annunci[5].agenzia == "Agenzia Matebomo", p1.annunci[5].agenzia
    ribassato = next(x for x in p1.annunci if x.id == "679023985")
    assert ribassato.ribasso_pct == round(8111 / (261551 + 8111) * 100, 2), ribassato.ribasso_pct
    assert [x.id for x in p1.annunci if x.ribasso_pct is not None] == ["679023985"]
    # Campi vuoti: numberOf senza chiavi, indirizzo assente o nascosto, prezzo nascosto, titolo solo in title.
    senza = p1.annunci[10]
    assert (senza.locali, senza.bagni, senza.caratteristiche) == (None, None, ["Attico"]), senza
    assert p1.annunci[11].caratteristiche == ["Appartamento", "3 camere da letto", "anno di costruzione 1998"]
    assert p1.annunci[3].indirizzo is None and p1.annunci[17].indirizzo is None
    assert [x.id for x in p1.annunci if x.prezzo is None] == ["508845650"]
    assert "progetto/nuova costruzione" in p1.annunci[13].caratteristiche
    assert p1.annunci[1].titolo == 'Casa "nebafima"\ncon caffè all\'angolo', p1.annunci[1].titolo
    assert any(x.zona == "Castel Maggiore" for x in p1.annunci)

    p2 = c.cerca("area:provincia-di-bologna", pagina=2)
    _verifica(p2, 2)
    assert not {x.id for x in p1.annunci} & {x.id for x in p2.annunci}, "pagine sovrapposte"

    assert t.richieste[0] == "https://www.properstar.it/italia/provincia-di-bologna/in-vendita/appartamento-casa", t.richieste[0]
    assert t.richieste[1] == "https://www.properstar.it/italia/provincia-di-bologna/in-vendita/appartamento-casa?p=2", t.richieste[1]

    # Il comune di Bologna e' il comune, non la provincia: solo annunci con city Bologna, luogo di tipo locality.
    pc = c.cerca("Bologna", "vendita")
    assert t.richieste[-2:] == [URL_COMUNE.replace("bologna-loc", "bologna"), URL_COMUNE], t.richieste[-2:]
    n = len(t.richieste)
    assert len(c.cerca("Bologna", "vendita").annunci) == 20 and t.richieste[n:] == [URL_COMUNE], t.richieste[n:]
    assert (pc.totale, pc.pagine, len(pc.annunci)) == (28, 2, 20), pc
    vicini = [x["id"] for x in json.loads(COMUNE.read_text(encoding="utf-8"))["search"]["results"]["listings"] if x["isNearby"]]
    assert vicini == [204237174] and "204237174" not in {a.id for a in pc.annunci}  # il sito aggiunge un comune vicino
    assert {a.zona for a in pc.annunci} == {"Bologna"}, {a.zona for a in pc.annunci}
    assert p1.totale > pc.totale and any(a.zona == "Castel Maggiore" for a in p1.annunci)

    # Percorsi e query come li costruisce l'interfaccia (generateSearchUrl in app.js).
    assert c.percorso("bologna-loc", "affitto") == "/italia/bologna-loc/affitare/appartamento-casa?exactLocation=true"
    assert c.percorso("BOLOGNA") == c.percorso("Bologna") == "/italia/bologna/in-vendita/appartamento-casa?exactLocation=true"
    assert c.percorso("Reggio nell'Emilia") == "/italia/reggio-nell-emilia/in-vendita/appartamento-casa?exactLocation=true"
    assert c.percorso("area:provincia-di-bologna", "affitto") == "/italia/provincia-di-bologna/affitare/appartamento-casa"
    assert c.percorso("area:Emilia Romagna") == "/italia/emilia-romagna/in-vendita/appartamento-casa"
    assert c.percorso("Italia") == "/italia/in-vendita/appartamento-casa"
    assert c.percorso("Imola") == "/italia/imola/in-vendita/appartamento-casa?exactLocation=true"
    assert c.percorso("Imola", includi_dintorni=True) == "/italia/imola/in-vendita/appartamento-casa"
    assert c.percorso("bologna-loc", pagina=3, prezzo_min=150000, ascensore=True, dotazioni=["Garden", "Lift"],
                      tipologia="casa") == (
        "/italia/bologna-loc/in-vendita/casa?price.min=150000&amenities=Lift&amenities=Garden&p=3&exactLocation=true")
    assert c.percorso("area:provincia-di-bologna", ordinamento="priceAsc", anno_costruzione=["Pre1950s"]) == (
        "/italia/provincia-di-bologna/in-vendita/appartamento-casa?sort=price&constructionYear.0.max=1949")
    assert c.percorso("bologna-loc", balcone_o_affini=True, posto_auto_o_affini=True) == (
        "/italia/bologna-loc/in-vendita/appartamento-casa?amenities=Balcony&amenities=Parking&exactLocation=true")

    # Ogni filtro, col valore della sua prova nella mappa, cambia le richieste rispetto alla ricerca senza filtro.
    class Cattura:
        """GET servite dall'HAR quando ci sono; POST /auth/token con un token finto; la POST a search-api si
        registra e si ferma."""
        def __init__(self):
            self.richieste = []

        def get(self, percorso, params=None, intestazioni=None):
            self.richieste.append(("GET", percorso, None))
            r = t._risposte.get(_chiave(Client.ORIGINE + percorso))
            if r is None:
                raise LookupError("solo cattura")
            return r

        def post(self, percorso, corpo, intestazioni=None):
            self.richieste.append(("POST", percorso, json.dumps(corpo, sort_keys=True)))
            if percorso == "/auth/token":
                return Risposta(200, json.dumps({"token": "finto", "profile": {}}), percorso)
            assert intestazioni["Authorization"] == "Bearer finto", intestazioni
            raise LookupError("solo cattura")

    def richiesta(comune, contratto, **filtri):
        c = Cattura()
        try:
            Client(c).cerca(comune, contratto, **filtri)
        except LookupError:
            pass
        assert c.richieste, "la richiesta non e' partita"
        return c.richieste

    mappa = json.loads((RADICE / "plugin" / "motore" / "filtri" / "properstar.json").read_text(encoding="utf-8"))
    chiavi = {v["chiave"] for v in mappa["filtri"]} - {"comune", "contratto", "pagina"}
    assert chiavi == set(Client.FILTRI), (chiavi ^ set(Client.FILTRI))
    for v in mappa["filtri"]:
        if v["chiave"] not in Client.FILTRI:
            continue
        for prova in (v["prova"] if isinstance(v["prova"], list) else [v["prova"]]):
            comune, contratto = prova.get("comune", "bologna-loc"), prova.get("contratto", "vendita")
            con = richiesta(comune, contratto, **{v["chiave"]: prova["valore"]})
            assert con != richiesta(comune, contratto), (v["chiave"], con)
    print(f"ok {len(Client.FILTRI)} filtri cambiano la richiesta")

    # mappa_area: POST a search-api con i filtri della pagina del server e location.polygons = [rettangolo].
    area = "44.48,11.32,44.51,11.36"
    anello = "11.36 44.51,11.32 44.51,11.32 44.48,11.36 44.48,11.36 44.51"
    passi = richiesta("bologna-loc", "vendita", mappa_area=area)
    assert [x[:2] for x in passi] == [
        ("GET", "/italia/bologna-loc/in-vendita/appartamento-casa?exactLocation=true"), ("POST", "/auth/token"),
        ("POST", "https://search-api.listglobally.com/api/v2/searches?count=20&saveInDb=false&mode=Light")], passi
    corpo = json.loads(passi[2][2])["search"]
    assert corpo["portalId"] == 10262 and corpo["currencyId"] == "EUR", corpo
    loc = corpo["filters"]["listings"]["location"]
    assert loc["polygons"] == [anello] and loc["polygon"] == loc["viewport"] == anello, loc
    assert loc["placeId"] == "7596b942628ab58e93c51a51" and loc["exact"] is True, loc
    assert corpo["filters"]["listings"]["transactionType"] == "Sell"
    pag2 = richiesta("bologna-loc", "vendita", pagina=2, mappa_area=area)
    assert pag2[0][1] == "/italia/bologna-loc/in-vendita/appartamento-casa?exactLocation=true", pag2
    assert pag2[2][1].endswith("&skip=20"), pag2

    # Risposta di search-api: annunci letti, totale dell'API, annunci fuori dal rettangolo rifiutati.
    elenco = estrai_stato(t._risposte[_chiave(t.richieste[0])].testo)["search"]["results"]["listings"]

    class Api(Cattura):
        def __init__(self, annunci, poligoni):
            super().__init__()
            self.annunci, self.poligoni = annunci, poligoni

        def post(self, percorso, corpo, intestazioni=None):
            if percorso == "/auth/token":
                return super().post(percorso, corpo, intestazioni)
            loc = {"placeId": "x", "polygons": self.poligoni, "excludedPolygons": [], "exact": True}
            return Risposta(200, json.dumps({"search": {"filters": {"listings": {"location": loc}}}, "total": 47,
                                             "totalRetrievable": 47, "listings": self.annunci}), percorso)

    dentro = [{**x, "location": {**x["location"], "latitude": 44.5, "longitude": 11.34}} for x in elenco[:3]]
    p = Client(Api(dentro, [anello])).cerca("bologna-loc", mappa_area=area)
    assert (p.totale, p.pagine, len(p.annunci)) == (47, 3, 3), p
    assert p.annunci[0].id == str(elenco[0]["id"]) and p.annunci[0].lat == 44.5 and p.annunci[0].agenzia is None
    fuori = [*dentro, {**elenco[3], "location": {**elenco[3]["location"], "latitude": 44.55, "longitude": 11.34}}]
    _attendi_errore(ErroreStruttura, Client(Api(fuori, [anello])).cerca, "bologna-loc", mappa_area=area)
    _attendi_errore(ErroreStruttura, Client(Api(dentro, [])).cerca, "bologna-loc", mappa_area=area)
    for brutto in ("44,11", "44.6,11.32,44.5,11.36", "a,b,c,d", True):
        _attendi_errore(ValueError, c.cerca, "bologna-loc", mappa_area=brutto)

    # Filtri o valori non ammessi: ValueError che li nomina, mai ignorati in silenzio.
    for kw, nome in (({"cucina": True}, "cucina"), ({"tipologia": "castello"}, "tipologia"),
                     ({"dotazioni": ["Piscina"]}, "dotazioni"), ({"ordinamento": "prezzo"}, "ordinamento"),
                     ({"prezzo_min": "100000"}, "prezzo_min"), ({"ascensore": False}, "ascensore"),
                     ({"anno_costruzione": ["3000s"]}, "anno_costruzione"), ({"disponibile_entro": "domani"}, "disponibile_entro"),
                     ({"mappa_area": "44,11"}, "mappa_area"), ({"contratto": "asta"}, "contratto"), ({"pagina": 0}, "pagina")):
        try:
            c.cerca("bologna-loc", **kw)
        except ValueError as e:
            assert nome in str(e), (kw, e)
        else:
            raise AssertionError(f"{kw} doveva sollevare ValueError")
    _attendi_errore(ValueError, c.cerca, "bologna-loc", "affitto", stato_immobile=["New"])
    _attendi_errore(ValueError, c.cerca, "area:provincia-di-bologna", includi_dintorni=True)

    # balcone e posto_auto: il portale non ha un filtro stretto. ValueError che rimanda alla chiave onesta.
    for kw, onesta in (({"balcone": True}, "balcone_o_affini"), ({"posto_auto": True}, "posto_auto_o_affini"),
                       ({"dotazioni": ["Balcony"]}, "balcone_o_affini"), ({"dotazioni": "Parking"}, "posto_auto_o_affini")):
        try:
            c.percorso("bologna-loc", **kw)
        except ValueError as e:
            assert onesta in str(e) and "stretto" in str(e), (kw, e)
        else:
            raise AssertionError(f"{kw} doveva sollevare ValueError")
    assert not {"balcone", "posto_auto"} & Client.FILTRI

    # Slug risolto fuori Italia (nel sito finto il luogo diventa estero): ValueError.
    stato = estrai_stato(t._risposte[_chiave(t.richieste[0])].testo)
    filtri = stato["search"]["results"]["params"]["filters"]
    pid = filtri["location"]["placeId"]
    _verifica_luogo(stato, filtri, False)
    _attendi_errore(ValueError, _verifica_luogo, stato, filtri, True)  # la provincia chiesta come comune
    stato["entities"]["place"][pid] = {**stato["entities"]["place"][pid], "countryISO": "FR"}
    _attendi_errore(ValueError, _verifica_luogo, stato, filtri, False)

    # Un comune per cui il sito non riporta location.exact: ErroreStruttura, i dintorni non entrano in silenzio.
    largo = json.loads(COMUNE.read_text(encoding="utf-8"))
    largo["search"]["results"]["params"]["filters"]["location"]["exact"] = False

    class Largo:
        def get(self, percorso, params=None, intestazioni=None):
            return Risposta(200, pagina_html(largo), percorso)

    _attendi_errore(ErroreStruttura, Client(Largo()).cerca, "Bologna")
    assert len(Client(Largo()).cerca("Bologna", includi_dintorni=True).annunci) == 20

    # Filtro non applicato dal portale: ErroreStruttura (la pagina HAR e' la ricerca senza filtri).
    par = stato["search"]["results"]["params"]["params"]
    _attendi_errore(ErroreStruttura, Client._verifica_filtri, filtri, par, "vendita", 1, {"prezzo_max": 100000})
    _attendi_errore(ErroreStruttura, Client._verifica_filtri, filtri, par, "affitto", 1, {})
    _attendi_errore(ErroreStruttura, Client._verifica_filtri, filtri, par, "vendita", 1, {"tipologia": "casa"})
    _attendi_errore(ErroreStruttura, Client._verifica_filtri, filtri, par, "vendita", 1, {"ascensore": True})
    Client._verifica_filtri(filtri, par, "vendita", 1, {})

    # Blocco: il trasporto solleva Bloccato su 403 (Azure WAF) e il client non riprova.
    _attendi_errore(Bloccato, _controlla, Risposta(403, "<html>The request is blocked.</html>", "x"))
    _attendi_errore(Bloccato, estrai_stato, "<html><h2>The request is blocked.</h2> Azure Web Application Firewall</html>")
    print("TUTTO OK")


def test_properstar() -> None:
    main()
