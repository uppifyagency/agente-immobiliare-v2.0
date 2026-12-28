"""Replay offline dell'HAR sintetico (strumenti/sintetiche/cercacasa.py): nessuna richiesta di rete.

Un trasporto finto serve le risposte dell'HAR in base a percorso + query, poi si esegue Client.cerca per
la ricerca che contiene (provincia di Bologna, vendita, pagina 1) e si controllano i risultati. La ricerca
delle zone (api/zones/search) la serve `zone_finte`, con la forma della risposta del sito ridotta a due zone.
"""
from __future__ import annotations

import json
import pathlib
from urllib.parse import parse_qsl, urlencode, urlsplit

from motore.clienti.cercacasa import URL_API_ZONE, Client, ErroreStruttura, Pagina, zone_da_ricerca
from motore.trasporto import Bloccato, Risposta, _controlla

RADICE = pathlib.Path(__file__).resolve().parents[2]
HAR = RADICE / "tests" / "fixtures" / "har" / "cercacasa.har"
ZONE = [  # la forma della risposta di api/zones/search?query=Bologna
    {"name": "Bologna", "display_name": "Bologna", "type": "Comune", "children": [
        {"name": "Navile Bologna", "display_name": "Navile", "type": "Zona"},
        {"name": "Santo Stefano Bologna", "display_name": "Santo Stefano", "type": "Zona"},
        {"name": "Via Navile", "display_name": "Via Navile", "type": "Via"}]},
    {"name": "Provincia di Bologna", "display_name": "Provincia di Bologna", "type": "Provincia", "children": []},
    {"name": "Bologna", "display_name": "Bologna", "type": "Quartiere", "children": [
        {"name": "Altro Bologna", "display_name": "Altro", "type": "Zona"}]},
]


def zone_finte(params: dict) -> Risposta:
    return Risposta(200, json.dumps(ZONE if params["query"].lower() == "bologna" else []), URL_API_ZONE)


def _chiave(url: str) -> tuple[str, tuple]:
    """L'HAR è senza ordine: l'ordine di base del client (ordine=Più Recenti) non entra nella chiave."""
    u = urlsplit(url)
    q = [(k, v) for k, v in parse_qsl(u.query, keep_blank_values=True) if (k, v) != ("ordine", "Più Recenti")]
    return u.path.rstrip("/"), tuple(sorted(q))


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
        if percorso == URL_API_ZONE:
            return zone_finte(params)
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
    assert n == 15, n
    assert p.totale == 297, p.totale
    assert p.pagine == 20, p.pagine  # ceil(297 / 15)
    pieni = sum(1 for a in p.annunci if a.id and a.url.startswith(Client.ORIGINE + "/") and a.prezzo)
    assert pieni >= 0.8 * n, f"solo {pieni}/{n} annunci con id/url/prezzo"
    assert len({a.id for a in p.annunci}) == n, "id duplicati"
    for a in p.annunci:
        assert a.portale == "cercacasa" and a.letto_il.endswith("Z")
        assert a.titolo and a.agenzia, a.id


def main() -> None:
    t = TrasportoHar(Client.ORIGINE)
    c = Client(t)

    p = c.cerca("Provincia di Bologna")
    _verifica(p)
    assert t.richieste == ["https://cercacasa.it/vendita/provincia-bologna?ordine=Pi%C3%B9+Recenti"], t.richieste

    # Ogni caso si cerca per id: le posizioni nella pagina le estrae il generatore.
    per_id = {x.id: x for x in p.annunci}
    a = per_id["eeac30414e2af6d254530e2c"]  # è anche l'annuncio della pagina di dettaglio
    assert (a.id, a.prezzo, a.mq, a.locali, a.bagni, a.piano, a.ascensore) == (
        "eeac30414e2af6d254530e2c", 291811, 124, "2", "3", "3", True), a
    assert a.indirizzo == "Via Bararolo, 82" and a.agenzia == "Agenzia Sotodate" and a.zona is None
    assert (a.lat, a.lon) == (44.502, 11.29215)
    assert a.foto.startswith("https://cdn.cercacasa.it/listings/eeac30414e2af6d254530e2c/")
    assert a.descrizione.startswith("Casa inventata per i test") and a.condizione == "abitabile"
    assert a.url == "https://cercacasa.it/in-vendita/attici-ripeveto-ea935ca9", a.url
    assert a.caratteristiche == [
        "attici", "garage", "giardino", "taverna", "classe energetica A", "anno 1976", "spese condominio 145 €"]

    riservato = per_id["2731c45b00ff13f78e6edeae"]
    assert riservato.prezzo is None and "trattativa riservata" in riservato.caratteristiche
    assert (riservato.bagni, riservato.piano) == ("1", "9") and riservato.condizione == "nuova costruzione"
    # Senza lat e lng le coordinate vengono da `location`; senza provincia `city` è la zona.
    ridotto = per_id["93223a9aeb0bc5a3855d4d07"]
    assert (ridotto.zona, ridotto.indirizzo, ridotto.locali) == ("Navile", "Via Perenovi, 57", None), ridotto
    assert (ridotto.lat, ridotto.lon, ridotto.ascensore) == (44.46526, 11.29101, None)
    senza_via = per_id["66164c3882cc257798da934e"]  # con la via nascosta l'indirizzo manca
    assert (senza_via.zona, senza_via.indirizzo, senza_via.locali) == (None, None, "4"), senza_via
    posto_auto = per_id["5bd29efdce5df68ba6abc507"]
    assert posto_auto.foto is None and posto_auto.caratteristiche[0] == "posto auto", posto_auto
    senza_mappa = per_id["3507885fc51ddbe9287dac33"]
    assert (senza_mappa.lat, senza_mappa.lon) == (None, None)
    assert per_id["b546b8a7ac986520e502244a"].zona == "Centro citta'"
    assert per_id["387e2b64003855f1d5e924aa"].mq == 93  # la superficie commerciale
    # Il JSON con virgolette, a capo e </script> dentro il testo si legge intero.
    con_html = per_id["e0d00f7c995966410917d45c"].descrizione
    assert con_html.startswith('<b>"Appartamento"</b>\nCasa') and con_html.endswith("</script>"), con_html

    # Percorsi come li costruisce l'interfaccia (bundle Angular, vedi README).
    PR = ("ordine", "Più Recenti")
    assert c.percorso("bologna", pagina=2) == ("/vendita/comune-bologna", [PR, ("pagina", 2)])
    assert c.percorso("Provincia di La Spezia") == ("/vendita/provincia-la-spezia", [PR])
    assert c.percorso("Bologna", "affitto", tipologia="garage") == ("/affitto/comune-bologna/garage", [PR])
    assert c.percorso("Bologna", sottotipologia=["box", "posto-auto", "garage"])[0] == "/vendita/comune-bologna/garage"
    assert c.percorso("Bologna", stato_immobile=["abitabile", "seminuovo"], balcone=True, cantina=True)[1] == [
        ("condizioni", "abitabile"), ("condizioni", "seminuovo"), ("extra", "balcone"), ("extra", "cantina"), PR]
    assert c.percorso("Bologna", rata_min=500)[1] == [("finanziamentoMax", 500), PR]
    assert c.percorso("Bologna", ordinamento="Meno Costosi")[1] == [("ordine", "Meno Costosi")]
    assert c.percorso("*", raggio="44.4949,11.3426,1000") == (
        "/vendita/", [("metodo", 2), ("coords", 11.3426), ("coords", 44.4949), ("raggio", 1000), PR])
    assert c.percorso("*") == ("/vendita/", [PR])
    assert c.percorso("Bologna", nuova_costruzione=True)[0] == "/vendita/comune-bologna/nuove"
    assert c.percorso("Bologna", nuova_costruzione=True, tipologia="nuove")[0] == "/vendita/comune-bologna/nuove"
    assert c.percorso("Roma", posto_auto=True)[0] == "/vendita/comune-roma/posto-auto"
    assert c.percorso("Roma", posto_auto=True, sottotipologia=["posto-auto"])[0] == "/vendita/comune-roma/posto-auto"
    assert c.percorso("Bologna", balcone=True, terrazzo=True)[1] == [("extra", "balcone"), ("extra", "terrazzo"), PR]

    # Ogni filtro della mappa, con il valore della sua prova, cambia la richiesta.
    class Finto:
        def __init__(self):
            self.url = None
        def get(self, percorso, params=None, intestazioni=None):
            if percorso == URL_API_ZONE:
                return zone_finte(params)
            self.url = percorso
            return Risposta(200, "", percorso)
    def richiesta(comune, **kw):
        f = Finto()
        try:
            Client(f).cerca(comune, **kw)
        except ErroreStruttura:
            pass
        return f.url
    mappa = json.loads((RADICE / "plugin" / "motore" / "filtri" / "cercacasa.json").read_text(encoding="utf-8"))
    chiavi = set()
    for voce in mappa["filtri"]:
        if voce["chiave"] in ("comune", "contratto", "pagina"):
            continue
        chiavi.add(voce["chiave"])
        prove = voce["prova"] if isinstance(voce["prova"], list) else [voce["prova"]]
        for pr in prove:
            comune = pr.get("comune", "Bologna")
            u = richiesta(comune, **{voce["chiave"]: pr["valore"]})
            assert u != richiesta(comune), (voce["chiave"], u)
    assert chiavi == set(Client.FILTRI), chiavi ^ set(Client.FILTRI)
    print(f"ok {len(chiavi)} filtri cambiano la richiesta")

    # Chiavi sconosciute, valori non ammessi, combinazioni impossibili: ValueError, mai ignorati.
    for kw in ({"prezzo_maxx": 1}, {"prezzo_max": "300000"}, {"stato_immobile": ["nuovo"]}, {"balcone": False},
               {"tipologia": "case", "sottotipologia": ["attici"]}, {"sottotipologia": ["garage"]},
               {"zona": ["navile-bologna"], "raggio": "44.5,11.3,500"}, {"raggio": "44.5,11.3"},
               {"mappa_area": "44.5,11.3;44.6,11.4"}, {"ordinamento": "prezzo"}, {"contratto": "asta"},
               {"pagina": 0}, {"contratto": "affitto", "rata_max": 500},
               {"raggio": "44.4949,11.3426,1000"}, {"mappa_area": "44.48,11.32;44.48,11.37;44.51,11.37"},
               {"nuova_costruzione": True, "tipologia": "case"}, {"nuova_costruzione": True, "posto_auto": True},
               {"posto_auto": True, "tipologia": "garage"}, {"posto_auto": True, "sottotipologia": ["box", "posto-auto"]},
               {"nuova_costruzione": False}, {"posto_auto": "si"}):
        try:
            c.percorso("Bologna", **kw)
        except ValueError as e:
            print("ok ValueError:", e)
        else:
            raise AssertionError(f"{kw} doveva sollevare ValueError")
    for comune, kw in (("Provincia di Imola", {}), ("Imola", {"zona": ["navile-bologna"]})):
        try:
            c.percorso(comune, **kw)
        except ValueError as e:
            print("ok ValueError:", e)
        else:
            raise AssertionError(f"{comune} {kw} doveva sollevare ValueError")

    # Zone lette dal sito: solo i figli "Zona" del comune cercato, una richiesta per comune.
    assert zone_da_ricerca(ZONE, "bologna") == {"navile-bologna": "Navile", "santo-stefano-bologna": "Santo Stefano"}
    assert zone_da_ricerca(ZONE, "Imola") == {}
    prima = len(t.richieste)
    assert c.percorso("Bologna", zona=["santo-stefano-bologna", "navile-bologna"])[0] == \
        "/vendita/zona-santo-stefano-bologna,navile-bologna"
    assert c.zone("BOLOGNA") is c.zone("bologna") and len(t.richieste) == prima
    for comune, zona in (("Bologna", ["savena-bologna"]), ("Imola", ["centro-imola"])):
        try:
            c.percorso(comune, zona=zona)
        except ValueError as e:
            print("ok ValueError:", e)
        else:
            raise AssertionError(f"{zona} a {comune} doveva sollevare ValueError")

    # Pagina senza TransferState: errore esplicito.
    class Vuoto:
        def get(self, *a, **k):
            return Risposta(200, "<html></html>", "x")
    try:
        Client(Vuoto()).cerca("Bologna")
    except ErroreStruttura as e:
        print("ok ErroreStruttura:", e)
    else:
        raise AssertionError("pagina vuota doveva sollevare ErroreStruttura")

    # Zero risultati: la pagina mostra suggerimenti senza filtri, il client restituisce lo zero vero.
    salvata = RADICE / "tests/fixtures/scoperta/cercacasa/nuove-bologna.html"
    class Salvata:
        def get(self, *a, **k):
            return Risposta(200, salvata.read_text(encoding="utf-8"), "x")
    z = Client(Salvata()).cerca("Bologna", tipologia="nuove")
    assert (z.totale, z.annunci) == (0, []), (z.totale, len(z.annunci))
    print("ok zero risultati senza suggerimenti")

    # Pagina antibot: il trasporto solleva Bloccato e il client non riprova.
    try:
        _controlla(Risposta(403, "<title>Just a moment...</title>", "x"))
    except Bloccato:
        print("ok Bloccato su pagina antibot")
    print("TUTTO OK")


def test_cercacasa() -> None:
    main()
