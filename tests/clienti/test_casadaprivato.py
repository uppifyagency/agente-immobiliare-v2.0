"""Replay offline di risposte sintetiche: nessuna richiesta di rete.

Un trasporto finto serve le risposte dell'HAR in base al percorso, poi si esegue
Client.cerca per la ricerca dell'HAR (Bologna, vendita, pagina 1) e si controllano i risultati.
"""
from __future__ import annotations

import json
import pathlib
from urllib.parse import urlencode, urlsplit

from motore.clienti.casadaprivato import Client, Pagina
from motore.trasporto import Bloccato, Risposta, _controlla

RADICE = pathlib.Path(__file__).resolve().parents[2]
HAR = RADICE / "tests" / "fixtures" / "har" / "casadaprivato.har"


def _chiave(url: str) -> str:
    u = urlsplit(url)
    return u.path + ("?" + u.query if u.query else "")


class TrasportoHar:
    def __init__(self, origine: str, har: pathlib.Path = HAR):
        self.origine = origine
        self.richieste: list[str] = []
        self._risposte: dict[str, Risposta] = {}
        for e in json.loads(har.read_text(encoding="utf-8"))["log"]["entries"]:
            req, res = e["request"], e["response"]
            if req["method"] != "GET" or urlsplit(req["url"]).netloc != urlsplit(origine).netloc:
                continue
            self._risposte[_chiave(req["url"])] = Risposta(res["status"], res["content"].get("text") or "", req["url"])

    def get(self, percorso: str, params: dict | None = None, intestazioni: dict | None = None) -> Risposta:
        url = self.origine + percorso
        if params:
            url += "?" + urlencode({k: v for k, v in params.items() if v is not None})
        self.richieste.append(url)
        r = self._risposte.get(_chiave(url))
        if r is None:
            raise KeyError(f"richiesta non presente nell'HAR: {url}")
        return _controlla(r)


class Finto:
    def __init__(self):
        self.url = None

    def get(self, percorso, params=None, intestazioni=None):
        self.url = percorso
        return Risposta(200, 'class="total-properties"><h2><strong>0</strong>', percorso)


def main() -> None:
    t = TrasportoHar(Client.ORIGINE)
    c = Client(t)

    p: Pagina = c.cerca("Bologna")
    n = len(p.annunci)
    print(f"totale={p.totale} pagine={p.pagine} annunci={n}")
    assert t.richieste == ["https://www.casadaprivato.it/annunci-vendita/immobili/bologna-bologna"], t.richieste
    assert n == 15, n
    assert p.totale == 26 and p.pagine == 2, (p.totale, p.pagine)
    pieni = sum(1 for a in p.annunci if a.id and a.url.startswith(Client.ORIGINE + "/") and a.prezzo)
    assert pieni >= 0.8 * n, f"solo {pieni}/{n} annunci con id/url/prezzo"
    assert len({a.id for a in p.annunci}) == n, "id duplicati"
    for a in p.annunci:
        assert a.portale == "casadaprivato" and a.letto_il.endswith("Z") and a.agenzia is None
        assert a.url.endswith("-" + a.id)

    # Ogni caso limite si cerca per id: le posizioni nella pagina le estrae il generatore.
    per_id = {x.id: x for x in p.annunci}
    a = per_id["688823"]
    assert (a.id, a.prezzo, a.mq, a.locali, a.bagni, a.zona, a.indirizzo, a.piano) == (
        "688823", 141391, 81, "2", "2", "Savena", "Via Betazone 71", "Primo piano"), a
    assert a.url == "https://www.casadaprivato.it/appartamenti/annuncio-sorarosa-71-688823"
    assert a.caratteristiche == ["Arredato", "Ascensore", "Primo piano"] and a.ascensore is True
    assert per_id["762645"].foto == "https://static.casadaprivato.it/images/properties/mediumthumbs/762645/3b134a53655c14be.jpg"
    assert per_id["762645"].bagni == "1"  # "1 bagno", al singolare
    assert [x.id for x in p.annunci if x.prezzo is None] == ["723113"]  # Trattativa Riservata
    assert per_id["723113"].condizione == "Nuovo/In costruzione"
    livelli = per_id["381811"]
    assert livelli.locali == "5+" and livelli.ascensore is True and livelli.piano == "Piano su più livelli", livelli
    assert [x.id for x in p.annunci if x.foto is None] == ["711982", "688823"]
    isolata = per_id["437620"]  # il titolo dice solo il comune
    assert (isolata.zona, isolata.indirizzo) == (None, None), isolata
    assert (per_id["583085"].zona, per_id["583085"].indirizzo) == ("Savena", None)  # la frazione senza la via
    terreno = per_id["186733"]
    assert (terreno.mq, terreno.locali, terreno.bagni, terreno.piano) == (139, None, None, None), terreno
    print("primo:", a.id, a.prezzo, a.mq, a.locali, a.zona, a.url)

    # Percorsi come li restituisce /handler/ricerca.ashx (il costruttore del bottone Cerca, vedi README).
    assert c.percorso("Bologna", pagina=2) == "/annunci-vendita/immobili/bologna-bologna/pagina-2"
    assert c.percorso("bologna", "affitto") == "/annunci-affitto/immobili/bologna-bologna"
    assert Client(None, provincia="Bologna").percorso("Imola") == "/annunci-vendita/immobili/bologna-imola"
    assert Client(None, provincia="Bologna").percorso("Bologna") == "/annunci-vendita/immobili/bologna-bologna"
    assert c.percorso("Provincia di Bologna") == "/annunci-vendita/immobili/bologna-provincia"
    assert c.percorso("Milano", zona="Centro Storico") == "/annunci-vendita/immobili/milano-zona-centro_storico"
    assert c.percorso("Bologna", tipologia="attici-mansarde") == "/annunci-vendita/attici-mansarde/bologna-bologna"
    assert c.percorso("Bologna", tipologia=["appartamenti", "attici-mansarde"]) == (
        "/annunci-vendita/immobili/bologna-bologna?tipologie=1%2C2")
    assert c.percorso("Bologna", tipologia="appartamenti", mq_min=100, mq_max=300, prezzo_min=50000, prezzo_max=150000,
                      locali_min=2, locali_max=4) == (
        "/annunci-vendita/appartamenti/bologna-bologna?mqmin=5&mqmax=8&prezzomin=2&prezzomax=5&localimin=2&localimax=4")
    assert c.percorso("Bologna", "affitto", prezzo_max=500) == "/annunci-affitto/immobili/bologna-bologna?prezzomax=3"
    assert c.percorso("Bologna", "affitto", tipo_stanza="doppia") == (
        "/annunci-affitto/stanze-posti-letto/bologna-bologna?tipostanza=2")
    assert c.percorso("Bologna", ordinamento="prezzo") == "/annunci-vendita/immobili/bologna-bologna?sort=prezzo"

    # Ogni filtro della mappa, con il valore della sua prova, cambia la richiesta.
    mappa = json.loads((RADICE / "plugin" / "motore" / "filtri" / "casadaprivato.json").read_text(encoding="utf-8"))
    chiavi = set()
    for voce in mappa["filtri"]:
        if voce["chiave"] in ("comune", "contratto", "pagina"):
            continue
        chiavi.add(voce["chiave"])
        for pr in voce["prova"] if isinstance(voce["prova"], list) else [voce["prova"]]:
            comune, contratto = pr.get("comune", "Bologna"), pr.get("contratto", "vendita")
            f = Finto()
            Client(f).cerca(comune, contratto, **{voce["chiave"]: pr["valore"]})
            g = Finto()
            Client(g).cerca(comune, contratto)
            assert f.url != g.url, (voce["chiave"], f.url)
    assert chiavi == set(Client.FILTRI), chiavi ^ set(Client.FILTRI)
    print(f"ok {len(chiavi)} filtri cambiano la richiesta")

    # Chiavi sconosciute, valori fuori soglia, combinazioni che l'interfaccia non offre: ValueError.
    for comune, kw in (("Bologna", {"prezzo_max": 300000}), ("Bologna", {"mq_min": 70}), ("Bologna", {"locali_min": 6}),
                       ("Bologna", {"balcone": True}), ("Bologna", {"tipologia": "ville"}),
                       ("Bologna", {"tipologia": ["appartamenti", "terreni"]}), ("Bologna", {"tipologia": "case-vacanza"}),
                       ("Bologna", {"tipologia": "terreni", "locali_min": 2}), ("Bologna", {"tipo_stanza": "quadrupla"}),
                       ("Bologna", {"tipologia": "appartamenti", "posti_letto_min": 2}), ("Bologna", {"ordinamento": "prezzo-asc"}),
                       ("Bologna", {"contratto": "asta"}), ("Bologna", {"pagina": 0}), ("Provincia di Bologna", {"zona": "Navile"}),
                       ("Imola", {}), ("Provincia di Atlantide", {})):
        try:
            c.percorso(comune, **kw)
        except ValueError as e:
            print("ok ValueError:", e)
        else:
            raise AssertionError(f"{comune} {kw} doveva sollevare ValueError")
    try:
        Client(None, provincia="Atlantide").percorso("Imola")
    except ValueError as e:
        assert "Atlantide" in str(e), e
    else:
        raise AssertionError("provincia sconosciuta: ValueError atteso")

    # Zero risultati: la pagina mostra "simili nelle vicinanze" (un altro comune); il client restituisce zero.
    salvata = RADICE / "tests/fixtures/scoperta/casadaprivato/rustici-bologna.html"
    class Salvata:
        def get(self, *a, **k):
            return Risposta(200, salvata.read_text(encoding="utf-8"), "x")
    z = Client(Salvata()).cerca("Bologna", tipologia="rustici-casali")
    assert (z.totale, z.annunci) == (0, []), (z.totale, len(z.annunci))
    print("ok zero risultati senza annunci simili")
    due = RADICE / "tests/fixtures/scoperta/casadaprivato/terreni-bologna.html"
    class Due:
        def get(self, *a, **k):
            return Risposta(200, due.read_text(encoding="utf-8"), "x")
    d = Client(Due()).cerca("Bologna", tipologia="terreni")
    ids = [a.id for a in d.annunci]
    assert d.totale == 4 and ids == ["826312", "849931", "951989", "440390"], (d.totale, ids)
    print("ok 4 risultati, il simile di San Candido resta fuori")

    # Pagina di blocco: il trasporto solleva Bloccato e il client non riprova.
    try:
        _controlla(Risposta(429, "Too Many Requests", "x"))
    except Bloccato:
        print("ok Bloccato su 429")
    else:
        raise AssertionError("429 doveva sollevare Bloccato")
    print("TUTTO OK")


def test_casadaprivato() -> None:
    main()
